"""Finds NVIDIA's CUDA libraries on Windows and loads them for CTranslate2.

They can come from pip, from a build that bundles them, or from NVIDIA's own
installers, and being on PATH is not enough for any of them:

  - ctypes has not searched PATH since Python 3.8, so a check by bare name
    reports a library that `where.exe` finds as missing.
  - CTranslate2 opens cuBLAS with a plain LoadLibrary, which ignores the
    folders given to os.add_dll_directory. Registering a folder satisfies a
    check here and still fails on the first window of audio.

What satisfies both is loading the file by its full path. Windows then hands
that loaded copy to anyone who asks for it by name.

cuDNN is only checked for engines that use it. CTranslate2 dropped it in 4.6.3;
before that, a cuDNN with a part missing ends the whole process, too abruptly
for the fallback to the CPU to run.
"""
from __future__ import annotations

import ctypes
import os
import re
import sys
from typing import Dict, List, Tuple

WINDOWS = os.name == "nt"

CUBLAS = "cublas64_12.dll"
CUDNN = "cudnn64_9.dll"

# What each library cannot work without, which NVIDIA ships in the same folder.
_PARTS = {
    CUBLAS: ("cublasLt64_12.dll",),
    CUDNN: ("cudnn_ops64_9.dll", "cudnn_cnn64_9.dll"),
}
_ANY_VERSION = {CUBLAS: r"cublas64_\d+\.dll", CUDNN: r"cudnn64_\d+\.dll"}
_NEEDS = {CUBLAS: "CUDA 12", CUDNN: "cuDNN 9"}

# Both live as long as the process: closing a handle takes its folder back off
# the search path.
_registered: Dict[str, object] = {}
_loaded: Dict[str, List[object]] = {}


def _version(name: str) -> Tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", name))


def _listdir(folder: str) -> List[str]:
    try:
        return os.listdir(folder)
    except OSError:
        return []


def _newest_first(folder: str) -> List[str]:
    return [os.path.join(folder, n)
            for n in sorted(_listdir(folder), key=_version, reverse=True)]


def _packaged() -> List[str]:
    """Folders of the pip wheels, which a build that bundles CUDA keeps too."""
    roots = []
    try:
        import nvidia  # type: ignore
        roots.extend(nvidia.__path__)
    except ImportError:
        pass
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        roots.append(os.path.join(bundled, "nvidia"))
    return [os.path.join(root, lib, "bin") for root in roots
            for lib in ("cublas", "cudnn", "cuda_nvrtc", "cuda_runtime")]


def _installed() -> List[str]:
    """Folders NVIDIA's own installers use, whatever version is in them."""
    versioned = sorted((k for k in os.environ if k.upper().startswith("CUDA_PATH_V12_")),
                       key=_version, reverse=True)
    toolkits = [os.environ.get(k, "") for k in ("CUDA_PATH", *versioned)]
    cudnns: List[str] = []
    for base in dict.fromkeys(os.environ.get(k, "") for k in ("ProgramW6432", "ProgramFiles")):
        if base:
            toolkits += _newest_first(
                os.path.join(base, "NVIDIA GPU Computing Toolkit", "CUDA"))
            cudnns += _newest_first(os.path.join(base, "NVIDIA", "CUDNN"))

    out = [os.path.join(root, "bin") for root in toolkits if root]
    for root in cudnns:
        # The installer adds a folder per CUDA version, bin\12.9 or bin\12.9\x64.
        # The builds for other versions have the same file names.
        top = os.path.join(root, "bin")
        out.append(top)
        for sub in _newest_first(top):
            if _version(os.path.basename(sub))[:1] == (12,):
                out += [sub, os.path.join(sub, "x64")]
    return out


def folders() -> List[str]:
    """Every folder worth looking in, best first."""
    chosen = os.environ.get("CUDA_DLL_DIR", "").split(os.pathsep)
    beside = [os.path.dirname(sys.executable),
              os.path.join(os.environ.get("SystemRoot", ""), "System32")]
    path = os.environ.get("PATH", "").split(os.pathsep)
    out = []
    for folder in (*chosen, *_packaged(), *_installed(), *beside, *path):
        folder = folder.strip().strip('"')
        # A relative entry would mean whatever folder the app happens to be in.
        if os.path.isabs(folder) and os.path.isdir(folder):
            out.append(os.path.normpath(folder))
    return list(dict.fromkeys(out))


def _has(folder: str, name: str) -> bool:
    return os.path.isfile(os.path.join(folder, name))


def _absent(folder: str, name: str) -> List[str]:
    return [part for part in _PARTS[name] if not _has(folder, part)]


def register() -> None:
    """Let the libraries find each other when they are in different folders."""
    if not WINDOWS:
        return
    packaged = {os.path.normpath(f) for f in _packaged()}
    files = [f for name, parts in _PARTS.items() for f in (name, *parts)]
    for folder in folders():
        if folder in _registered:
            continue
        if folder in packaged or any(_has(folder, f) for f in files):
            try:
                _registered[folder] = os.add_dll_directory(folder)
            except OSError:
                pass    # gone, or not ours to read


def _why(error: BaseException, absent: List[str]) -> str:
    """Windows' reason for refusing a library, in words someone can act on."""
    # PyInstaller wraps the error in one that has lost the code.
    while error.__cause__ is not None:
        error = error.__cause__
    code = getattr(error, "winerror", None)
    if code == 126 or isinstance(error, FileNotFoundError):
        return "a file it needs is missing" + (
            f" ({', '.join(absent)} should be in the same folder)" if absent else "")
    if code in (127, 182):
        return "it does not match the other NVIDIA files here, which are another version"
    if code == 193:
        return "the file is damaged, or is not the 64-bit version"
    if code == 5 or isinstance(error, PermissionError):
        return "Windows denied access to it"
    return (str(error).splitlines() or [type(error).__name__])[0][:160]


def _load_from(folder: str, name: str) -> str:
    absent = _absent(folder, name)
    files = [name]
    if name == CUDNN:
        # cudnn64_9.dll loads on its own and looks for the rest, by name, once
        # there is work for it. That is too late to find one missing.
        if absent:
            return (f"{name} in {folder} cannot be used: "
                    f"{_why(FileNotFoundError(), absent)}")
        files += sorted(f for f in _listdir(folder)
                        if re.fullmatch(r"cudnn_\w+64_9\.dll", f, re.I))
    current = name
    try:
        libs = []
        for current in files:
            libs.append(ctypes.WinDLL(os.path.join(folder, current)))
    except OSError as e:
        return f"Windows could not load {current} from {folder}: {_why(e, absent)}"
    _loaded[name] = libs
    return ""


def _load(name: str) -> str:
    """Load one library from the first folder that works, or say what is wrong."""
    if name in _loaded:
        return ""
    look = folders()
    # A whole set before a copy someone moved without the files it needs.
    found = sorted((f for f in look if _has(f, name)), key=lambda f: bool(_absent(f, name)))
    problems = []
    for folder in found:
        problem = _load_from(folder, name)
        if not problem:
            return ""
        problems.append(problem)
    if problems:
        return problems[0]
    others = sorted({f.lower() for folder in look for f in _listdir(folder)
                     if re.fullmatch(_ANY_VERSION[name], f, re.I)})
    if others:
        return (f"the version installed does not fit: transcription needs {_NEEDS[name]} "
                f"({name}), and this computer has {', '.join(others)}")
    return (f"NVIDIA's {_NEEDS[name]} libraries were not found ({name}) - the download "
            "leaves them out to stay small, and NVIDIA's own installer adds them")


def _uses_cudnn(engine: str) -> bool:
    version = _version(engine)[:3]
    return not version or version < (4, 6, 3)


def problem(engine: str) -> str:
    """Why this version of CTranslate2 cannot run on CUDA here; "" if it can."""
    register()
    for name in (CUBLAS, CUDNN) if _uses_cudnn(engine) else (CUBLAS,):
        said = _load(name)
        if said:
            return said
    return ""
