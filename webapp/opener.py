"""Open a web page or a folder with the system's own handler.

On Linux a PyInstaller build points LD_LIBRARY_PATH at its own unpacked
libraries. Every program it starts inherits that, so xdg-open launches
Firefox against ClipMint's copies of libraries Firefox wasn't built for, and
the browser dies before it shows a window. Python's webbrowser module reports
success anyway. That's issue #42: every link button on Linux did nothing.

PyInstaller keeps the value from before the build changed it in
LD_LIBRARY_PATH_ORIG. Handing outside programs that value, or none at all if
there was none, gives them the environment they would have had without
ClipMint in between.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Mapping, Optional

# The variables PyInstaller's Linux bootloader changes, each with the copy of
# the value from before the change.
_RESTORED = ("LD_LIBRARY_PATH",)


def host_env(environ: Optional[Mapping[str, str]] = None,
             frozen: Optional[bool] = None,
             linux: Optional[bool] = None) -> dict:
    """The environment an outside program should get.

    From source, and on Windows and macOS, this is the environment unchanged.
    From a Linux build, each variable the build changed goes back to its value
    from before, and is removed if there wasn't one.

    The same leak reaches every desktop program the Linux build starts, not
    only the browser: notify-send, kdialog, zenity and systemctl get this too.
    """
    env = dict(os.environ if environ is None else environ)
    if frozen is None:
        frozen = bool(getattr(sys, "frozen", False))
    if linux is None:
        linux = sys.platform.startswith("linux")
    if not (frozen and linux):
        return env
    for name in _RESTORED:
        orig = env.pop(f"{name}_ORIG", None)
        if orig is not None:
            env[name] = orig
        else:
            env.pop(name, None)
    return env


def _linux_open(target: str) -> bool:
    """xdg-open `target` with the host's environment. False if it can't run."""
    exe = shutil.which("xdg-open")
    if exe is None:
        return False
    try:
        # Not waited on: xdg-open can block until the browser exits.
        subprocess.Popen([exe, target], env=host_env(),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as e:
        print(f"[open] xdg-open failed for {target}: {e}", flush=True)
        return False
    return True


def open_url(url: str) -> bool:
    """Open `url` in the default browser. True if something was started."""
    if sys.platform.startswith("linux") and _linux_open(url):
        return True
    import webbrowser
    return webbrowser.open(url)


def open_folder(path: Path) -> None:
    """Open a folder in the Linux file manager, raising if that can't be done."""
    exe = shutil.which("xdg-open")
    if exe is None:
        raise FileNotFoundError("xdg-open is not installed")
    subprocess.run([exe, str(path)], check=True, env=host_env())
