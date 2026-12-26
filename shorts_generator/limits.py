"""How much of the computer a run may take: processor threads and memory.

Left alone, every tool here takes all it can find. Measured on a 24-thread
laptop, 15 seconds of a 1440p clip rendered with x264 held 17 cores and 1.3 GB;
on 8 threads it held 9 cores and 0.7 GB and took 8.4 seconds instead of 6.2.
With an NVIDIA encoder, four threads cost nothing worth measuring (3.7 seconds
against 3.5) and gave back more than half the processor. So a run is capped by
default, and there are two settings for people who want something else:

  POWER         light | balanced (default) | full
  MEMORY_LIMIT  auto (default) | 2 | 4 | 6, in GB

MEMORY_LIMIT is a plan, not a wall. A wall would mean Whisper or ffmpeg being
refused memory partway through and the run dying. Instead the limit picks how
many threads ffmpeg gets (each one holds its own frames), and which model and
precision Whisper loads. What it covers is the work: the window itself is the
system's own web view and is not counted.

Everything is read when it is used, so a change applies from the next step.
"""
from __future__ import annotations

import contextlib
import os
from typing import Dict, List, Optional

POWERS = ("light", "balanced", "full")
MEMORY_CHOICES = ("auto", "2", "4", "6")

# Threads ffmpeg may have under each memory limit, for its decoder, filters
# and x264 alike. Two threads rendered 1440p in 540 MB, four in 583, eight in 687.
_THREADS_FOR_GB = {2: 2, 4: 4, 6: 8}


def _setting(key: str, default: str, allowed) -> str:
    from . import user_config
    value = (user_config.get(key, default) or default).strip().lower()
    return value if value in allowed else default


def power() -> str:
    return _setting("POWER", "balanced", POWERS)


def memory_choice() -> str:
    return _setting("MEMORY_LIMIT", "auto", MEMORY_CHOICES)


def total_memory_gb() -> float:
    """The memory in this computer, or 0 when the system will not say."""
    try:
        if os.name == "nt":
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                    (name, ctypes.c_ulonglong) for name in
                    ("total", "free", "page_total", "page_free",
                     "virtual_total", "virtual_free", "extended")]

            s = Status()
            s.length = ctypes.sizeof(s)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):
                return 0.0
            return s.total / 2 ** 30
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30
    except (AttributeError, OSError, ValueError):
        return 0.0


def memory_gb() -> Optional[int]:
    """The limit to plan for in GB, or None when there is no need for one."""
    choice = memory_choice()
    if choice != "auto":
        return int(choice)
    total = total_memory_gb()
    if not total:
        return None
    # An "8 GB" computer reports a little under 8, and "4 GB" under 4.
    return 2 if total < 6 else 4 if total < 12 else None


def _cores() -> int:
    return os.cpu_count() or 4


def ffmpeg_threads(encodes_on_cpu: bool) -> int:
    """Threads for one ffmpeg command. 0 leaves the choice to ffmpeg."""
    level, cores = power(), _cores()
    if level == "full":
        n = 0
    elif level == "light":
        n = max(1, min(4 if encodes_on_cpu else 2, cores // 4))
    else:
        n = max(1, min(8 if encodes_on_cpu else 4, cores // 2))
    by_memory = _THREADS_FOR_GB.get(memory_gb() or 0)
    if by_memory:
        n = min(n, by_memory) if n else by_memory
    return n


def cap_ffmpeg(cmd: List[str]) -> List[str]:
    """The same ffmpeg command, held to its share of the processor.

    ffmpeg counts threads separately for the filters, for each file it decodes
    and for the encoder, and each defaults to every core. The option goes in
    front of each input for the decoders; the encoder's is an output option and
    goes right after the encoder is named.
    """
    if not isinstance(cmd, (list, tuple)) or not cmd or cmd[0] != "ffmpeg":
        return cmd
    n = ffmpeg_threads("libx264" in cmd)
    if not n or "-i" not in cmd:
        return cmd
    n = str(n)
    out = ["ffmpeg", "-filter_threads", n, "-filter_complex_threads", n]
    for arg in cmd[1:]:
        if arg == "-i":
            out += ["-threads", n]
        out.append(arg)
        if arg == "libx264":
            out += ["-threads", n]
    return out


def whisper_threads() -> int:
    """CPU threads for Whisper. 0 is its own default, which is four."""
    level = power()
    if level == "full":
        return 0
    return max(1, min(2 if level == "light" else 4, _cores() // 2))


def whisper_compute(device: str) -> str:
    """The number format Whisper runs in: smaller on a GPU when asked to be light."""
    if device != "cuda":
        return "int8"
    small = power() == "light" or (memory_gb() or 99) <= 2
    return "int8_float16" if small else "float16"


def big_caption_model_fits() -> bool:
    """Whether there is room for the large model non-English captions prefer."""
    return power() != "light" and (memory_gb() or 99) > 2


# --- giving way to other programs ------------------------------------------

_BELOW_NORMAL = 0x4000
_NORMAL = 0x20


def popen_flags() -> int:
    """Windows creation flags that start a tool behind other programs."""
    return _BELOW_NORMAL if os.name == "nt" and power() != "full" else 0


def step_back(pid: int) -> None:
    """The same for macOS and Linux, once the tool has started."""
    if os.name == "nt" or power() == "full":
        return
    try:
        os.setpriority(os.PRIO_PROCESS, pid, 10)
    except OSError:
        pass        # already finished, or not allowed


def _own_priority(value: int) -> None:
    import ctypes
    k = ctypes.windll.kernel32
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.SetPriorityClass.argtypes = (ctypes.c_void_p, ctypes.c_ulong)
    k.SetPriorityClass(k.GetCurrentProcess(), value)


@contextlib.contextmanager
def during_run():
    """Hold this process to its share for as long as a run lasts.

    Whisper and face tracking run in here rather than in a tool of their own,
    and so does yt-dlp, whose ffmpeg inherits this priority on Windows.
    macOS and Linux do not let a program raise its priority again afterwards,
    so there it stays as it is and only the tools it starts step back.
    """
    level = power()
    lowered = os.name == "nt" and level != "full"
    try:
        if lowered:
            _own_priority(_BELOW_NORMAL)
        import cv2  # type: ignore
        cv2.setNumThreads(-1 if level == "full" else ffmpeg_threads(False))
    except Exception:  # noqa: BLE001 - being polite must never stop a run
        pass
    try:
        yield
    finally:
        if lowered:
            try:
                _own_priority(_NORMAL)
            except Exception:  # noqa: BLE001
                pass


def status() -> Dict:
    return {"power": power(), "memory": memory_choice(),
            "memory_total_gb": round(total_memory_gb()),
            "memory_planned_gb": memory_gb(),
            "threads": ffmpeg_threads(True) or _cores(), "cores": _cores(),
            "power_pinned": bool(os.getenv("POWER", "").strip()),
            "memory_pinned": bool(os.getenv("MEMORY_LIMIT", "").strip())}
