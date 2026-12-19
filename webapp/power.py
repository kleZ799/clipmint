"""Shut the computer down once the clips are made, and take it back.

Asked for by the person who leaves a two-hour video running at night: the
clips are on disk by 2am and the PC has nothing more to do until morning.

The shutdown is never immediate. Windows is given a 60-second countdown, so its
own "you're about to be signed out" notice appears first, and `cancel()` (the
app's "Keep it on" button) or `shutdown /a` takes it back. macOS and Linux get
the same minute from the app itself, which waits before asking the system.
"""
from __future__ import annotations

import subprocess
import sys
import threading
from typing import Optional

from shorts_generator import proc

GRACE_SECONDS = 60

_lock = threading.Lock()
_timer: Optional[threading.Timer] = None
_pending = False


def _run(cmd) -> None:
    from webapp import opener
    proc.run(cmd, capture_output=True, env=opener.host_env())


def _power_off_now() -> None:
    global _pending
    with _lock:
        if not _pending:
            return
        _pending = False
    try:
        if sys.platform == "darwin":
            _run(["osascript", "-e", 'tell application "System Events" to shut down'])
        else:
            _run(["systemctl", "poweroff"])
    except Exception as e:  # noqa: BLE001 - nothing to do but say so
        print(f"[power] could not shut down ({e})", flush=True)


def shut_down_soon(reason: str) -> bool:
    """Start the countdown. True if the system accepted it."""
    global _timer, _pending
    with _lock:
        if _pending:
            return True
        try:
            if sys.platform == "win32":
                done = proc.run(["shutdown", "/s", "/t", str(GRACE_SECONDS),
                                 "/c", reason[:500]], capture_output=True)
                if done.returncode != 0:
                    said = (done.stderr or done.stdout or b"").decode("utf-8", "replace").strip()
                    print(f"[power] Windows refused the shutdown: {said[:200]}", flush=True)
                    return False
            else:
                _timer = threading.Timer(GRACE_SECONDS, _power_off_now)
                _timer.daemon = True
                _timer.start()
        except Exception as e:  # noqa: BLE001
            print(f"[power] could not schedule a shutdown ({e})", flush=True)
            return False
        _pending = True
    print(f"[power] shutting down in {GRACE_SECONDS}s - {reason}", flush=True)
    return True


def cancel() -> bool:
    """Take back a countdown. True if there was one to take back."""
    global _timer, _pending
    with _lock:
        was = _pending
        _pending = False
        if _timer is not None:
            _timer.cancel()
            _timer = None
    if sys.platform == "win32":
        try:
            # Harmless when nothing is scheduled; it only says so.
            subprocess.run(["shutdown", "/a"], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            pass
    if was:
        print("[power] shutdown cancelled", flush=True)
    return was


def pending() -> bool:
    with _lock:
        return _pending
