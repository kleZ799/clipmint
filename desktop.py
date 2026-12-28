"""Desktop entry point — ClipMint as an app window, not a website.

Starts the local server on a free port in a background thread, then opens it
in a native window (Edge WebView2 on Windows, WebKit elsewhere) so there is no
address bar, no browser tab, and nothing for the user to "visit".

If a native webview isn't available it falls back to the default browser
rather than failing, because a working browser window beats no app at all.

Run from source:   python desktop.py
Packaged:          ClipMint.exe, ClipMint.app on a Mac, or a bare
                   ClipMint binary on Linux
"""
import io
import os
import socket
import sys
import threading
import time
import traceback
from contextlib import closing
from typing import Optional

APP_NAME = "ClipMint"


def _resource_root() -> str:
    """Directory holding bundled data — differs under PyInstaller."""
    return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))


def _bundled_bin() -> Optional[str]:
    """Where this build put ffmpeg, if it shipped one.

    On Windows the bundle is one flat directory, so this is just bin/ beside
    everything else. A mac .app splits itself in two — code in
    Contents/Frameworks, data files in Contents/Resources — and _MEIPASS
    points at the code half. PyInstaller does symlink between them, but
    "usually there is a symlink" is a thin thing to rest the whole
    ffmpeg-is-included promise on, so the other half is checked as well.
    """
    root = _resource_root()
    for path in (os.path.join(root, "bin"),
                 os.path.join(os.path.dirname(root), "Resources", "bin")):
        if os.path.isdir(path):
            return path
    return None


def _media_dir_name() -> str:
    """The folder this platform actually keeps video in.

    macOS has no Videos folder. Inventing one would put every clip somewhere
    Finder never suggests and the user never thinks to look.
    """
    return "Movies" if sys.platform == "darwin" else "Videos"


def _prepare_environment() -> None:
    """Make the app behave the same whether run from source or a bundle."""
    # Bundled ffmpeg/ffprobe, if the build shipped them, take priority.
    bundled_bin = _bundled_bin()
    if bundled_bin:
        os.environ["PATH"] = bundled_bin + os.pathsep + os.environ.get("PATH", "")

    # A packaged app must not write clips inside itself (often Program Files,
    # often read-only; on a Mac, inside the .app bundle, where the next update
    # would take them with it). Work in the user's video folder instead.
    if getattr(sys, "frozen", False):
        home = os.path.expanduser("~")
        base = os.path.join(home, _media_dir_name(), "ClipMint")
        _adopt_legacy_media_dir(base)
        for sub in ("", "output", "webapp_output", "webapp_uploads"):
            os.makedirs(os.path.join(base, sub), exist_ok=True)
        os.chdir(base)
        os.environ.setdefault("LOCAL_OUTPUT_DIR", "output")


# What the media folder was called before the rename to ClipMint.
LEGACY_MEDIA_DIR_NAME = "StreamToShorts"


def _adopt_legacy_media_dir(base: str) -> None:
    """Move a pre-rename Videos/StreamToShorts folder to the new name, once.

    This folder holds finished clips and the downloaded sources behind them --
    tens of gigabytes after a few streams. Copying it the way the settings
    folder is copied would stall the first launch and double the disk use, so
    this renames the directory instead, which is instant on the same volume.

    Only when there is nothing at the new name yet, so a user who has already
    made clips under ClipMint never has that folder disturbed. If the rename
    fails -- another process holding a file open, the two paths landing on
    different volumes -- the app simply starts with a fresh folder and the old
    clips stay readable where they are. Losing the app to a startup crash
    would be the worse outcome.
    """
    old = os.path.join(os.path.dirname(base), LEGACY_MEDIA_DIR_NAME)
    if os.path.exists(base) or not os.path.isdir(old):
        return
    try:
        os.rename(old, base)
        print(f"[setup] moved your clips from {old} to {base}", flush=True)
    except OSError as e:
        print(f"[setup] left old clips in {old} ({e})", flush=True)


LOG_FILENAME = "app.log"


def _stream_is_usable(stream) -> bool:
    """Whether something can be treated as a real output stream."""
    try:
        stream.isatty()
        return True
    except Exception:
        return False


class _KeylessLog(io.BufferedWriter):
    """app.log, with API keys cut down to how they start.

    Libraries print here directly: yt-dlp quotes a link it could not open, and
    people paste keys into the link box. This is the file they are asked to
    send when something breaks.

    The bytes going into the file, not the text on the way there: yt-dlp
    writes to `sys.stderr.buffer`, which a text stream never sees.
    """

    def write(self, data) -> int:
        data = bytes(data)
        try:
            # Here rather than at the top, so starting up does not wait for it.
            from shorts_generator.config import hide_keys
            text = data.decode("utf-8", "surrogateescape")
            super().write(hide_keys(text).encode("utf-8", "surrogateescape"))
        except ImportError:
            super().write(data)
        return len(data)


def _attach_streams() -> None:
    """Give the app real stdout/stderr, because a windowed build has none.

    Launched from Explorer or the taskbar there is no console, so PyInstaller
    leaves sys.stdout and sys.stderr as None. print() tolerates that, but any
    library reaching for a stream does not: uvicorn's log config calls
    sys.stdout.isatty() and reports the AttributeError as "Unable to configure
    formatter 'default'", which killed the engine thread before it could bind
    a port -- an icon that spun and then did nothing.

    Pointing both at a log file fixes the crash and leaves something to read
    after a launch goes wrong. Redirected runs already have real streams and
    are left alone, which is exactly why this never showed up in testing.
    """
    if _stream_is_usable(sys.stdout) and _stream_is_usable(sys.stderr):
        return

    try:
        raw = open(os.path.join(os.getcwd(), LOG_FILENAME), "ab", buffering=0)
        log = io.TextIOWrapper(_KeylessLog(raw), encoding="utf-8", line_buffering=True)
        log.write(f"\n--- {APP_NAME} started {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
    except OSError:
        log = open(os.devnull, "w")

    if not _stream_is_usable(sys.stdout):
        sys.stdout = log
    if not _stream_is_usable(sys.stderr):
        sys.stderr = log


def _alert(message: str, *, error: bool = True) -> None:
    """Tell the user something, even with no console to tell them through.

    The packaged build is windowed, so stderr goes nowhere a user will ever
    look. Anything worth printing on the way out is worth a dialog box.

    Windows and macOS each have one that is always there. Linux has neither,
    so the two most widely installed are tried and the absence of both is not
    treated as a problem: the message has already reached app.log, and a
    missing dialog costs the user a file to go and find, not the information.
    """
    print(message, file=sys.stderr if error else sys.stdout, flush=True)

    if sys.platform == "darwin":
        try:
            import subprocess

            # AppleScript's only string escapes are these three, and osascript
            # will not take a literal newline inside a quoted string.
            body = (message.replace("\\", "\\\\").replace('"', '\\"')
                           .replace("\n", "\\n"))
            subprocess.run(
                ["osascript", "-e",
                 f'display dialog "{body}" with title "{APP_NAME}" '
                 f'buttons {{"OK"}} default button "OK" '
                 f'with icon {"stop" if error else "note"}'],
                timeout=300,
            )
        except Exception:
            pass    # a missing dialog must not become the reason we can't exit
        return

    if sys.platform.startswith("linux"):
        import shutil
        import subprocess

        for tool, args in (
            ("zenity", ["--error" if error else "--info",
                        f"--title={APP_NAME}", f"--text={message}"]),
            ("kdialog", ["--title", APP_NAME,
                         "--error" if error else "--msgbox", message]),
        ):
            path = shutil.which(tool)
            if not path:
                continue
            try:
                from webapp import opener
                subprocess.run([path, *args], timeout=300, env=opener.host_env())
            except Exception:
                pass    # a missing dialog must not become the reason we can't exit
            return
        return

    if sys.platform != "win32":
        return
    try:
        import ctypes

        MB_ICONERROR, MB_ICONINFORMATION = 0x10, 0x40
        ctypes.windll.user32.MessageBoxW(
            None, message, APP_NAME, MB_ICONERROR if error else MB_ICONINFORMATION
        )
    except Exception:
        pass    # a missing dialog must not become the reason we can't exit


def _free_port() -> int:
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


# The page keeps its settings (theme, language, the edit boxes, the channel
# profile) in localStorage, and localStorage belongs to an origin, port
# included. A new random port each launch was a new origin each launch, so a
# tester found "all settings reset every time". These sit below the range
# Windows hands out and reserves for Hyper-V, WSL2 and Docker; a random port
# is only the last resort.
_STEADY_PORTS = (37211, 37212, 41711, 41712)


def _steady_port() -> int:
    for port in _STEADY_PORTS:
        with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
        return port
    return _free_port()


def _webview_storage() -> Optional[str]:
    """Where the window keeps localStorage between launches."""
    try:
        from shorts_generator.user_config import config_dir
        path = config_dir() / "webview"
        path.mkdir(parents=True, exist_ok=True)
        return str(path)
    except Exception:
        return None


# On Windows the lock is a named mutex, which belongs to the login session and
# depends on nothing else on the machine. It used to be a port, and Windows
# reserves blocks of ports for Hyper-V, WSL2 and Docker -- on a machine where
# the reserved block held this one, the bind was refused and every launch said
# "already running" with no copy running at all.
LOCK_MUTEX_NAME = "Local\\ClipMint-single-instance"
ERROR_ALREADY_EXISTS = 183

# Elsewhere, a fixed port bound for the lifetime of the process. The second
# bind is refused with "address in use", and that refusal is the lock.
LOCK_PORT = 50507

# Returned when the lock could not be taken for a reason that says nothing
# about another copy. Truthy, so main() carries on.
_NO_LOCK = object()


def _claim_single_instance() -> Optional[object]:
    """Return something to hold for the process lifetime, or None if this app
    is already running.

    A slow start looks exactly like a dead one, so the natural reaction is to
    click the icon again. Four copies each unpacking themselves and loading
    the same models is how a slow start becomes a failed one -- so only the
    first copy gets to run.

    Only proof of another copy stops a launch. When the lock itself cannot be
    taken, the app runs without it: a second copy is a nuisance, an app that
    refuses to open is a dead end.
    """
    if sys.platform == "win32":
        return _claim_windows_mutex()
    return _claim_lock_port()


# How long a copy started by an update waits for the old one to leave. The old
# one exits about 1.5 seconds after starting it; the rest is for a slow PC.
UPDATE_HANDOVER_SECONDS = 30.0


def _claim_after_update(timeout: float = UPDATE_HANDOVER_SECONDS) -> Optional[object]:
    """Claim the lock, waiting for the outgoing copy if an update started us."""
    # The name is webapp.updater.AFTER_UPDATE_ENV, spelled out because nothing
    # from webapp is imported before the lock is held. Popped so that nothing
    # this app starts inherits it.
    #
    # Versions up to 1.40.1 set no such name, but leave PyInstaller's stock
    # one behind. This build uses its own instead (build_exe.py), so finding
    # the stock one means an old version started us.
    updated = os.environ.pop("CLIPMINT_AFTER_UPDATE", None)
    updated = os.environ.pop("_PYI_ARCHIVE_FILE", None) or updated
    lock = _claim_single_instance()
    deadline = time.monotonic() + timeout
    while lock is None and updated and time.monotonic() < deadline:
        time.sleep(0.25)
        lock = _claim_single_instance()
    return lock


def _app_windows(pid: Optional[int] = None) -> list:
    """Handles of ClipMint's main window, hidden or not (Windows only).

    Matched on the window class as well as the title, because an Explorer
    window open on the Videos/ClipMint folder has the same title.
    """
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def look(hwnd, _):
        title = ctypes.create_unicode_buffer(256)
        kind = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(wintypes.HWND(hwnd), title, 256)
        user32.GetClassNameW(wintypes.HWND(hwnd), kind, 256)
        if title.value == APP_NAME and kind.value.startswith("WindowsForms10.Window"):
            owner = wintypes.DWORD()
            user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(owner))
            if pid is None or owner.value == pid:
                found.append(hwnd)
        return True

    user32.EnumWindows(look, 0)
    return found


def _reveal_window(pid: Optional[int] = None) -> bool:
    """Bring ClipMint's window to the front. False if there is none to bring.

    With a pid, only that process's window; without, whichever copy is running.
    """
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        SW_SHOW, SW_RESTORE = 5, 9
        shown = False
        for handle in _app_windows(pid):
            hwnd = wintypes.HWND(handle)
            # Async, so a busy copy cannot hang the one asking.
            user32.ShowWindowAsync(
                hwnd, SW_RESTORE if user32.IsIconic(hwnd) else SW_SHOW)
            user32.SetForegroundWindow(hwnd)
            shown = True
        return shown
    except Exception as e:
        print(f"[{APP_NAME}] could not bring the window up ({e})", flush=True)
        return False


def _claim_windows_mutex() -> Optional[object]:
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL,
                                          wintypes.LPCWSTR)
        handle = kernel32.CreateMutexW(None, False, LOCK_MUTEX_NAME)
        last_error = ctypes.get_last_error()
    except Exception as e:
        print(f"[{APP_NAME}] single-instance lock unavailable ({e}); "
              f"starting anyway", flush=True)
        return _NO_LOCK

    if not handle:
        print(f"[{APP_NAME}] single-instance lock unavailable (Windows error "
              f"{last_error}); starting anyway", flush=True)
        return _NO_LOCK
    if last_error == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return None
    # Never closed: Windows releases it when this process exits, however it
    # exits, which is the whole point.
    return handle


def _claim_lock_port() -> Optional[object]:
    import errno

    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", LOCK_PORT))
        s.listen(1)
    except OSError as e:
        s.close()
        if e.errno == errno.EADDRINUSE:
            return None
        print(f"[{APP_NAME}] could not take port {LOCK_PORT} as the "
              f"single-instance lock ({e}); starting anyway", flush=True)
        return _NO_LOCK
    return s


# A cold start pays for imports of faster-whisper, ctranslate2, cv2 and the
# Google client, read off disk while the virus scanner reads them too. Sixty
# seconds was enough warm and not enough cold, which showed up as a taskbar
# click that spun and then did nothing at all. The engine thread is watched
# separately, so a genuine failure still reports in seconds -- this ceiling
# only has to outlast a slow machine having a bad morning.
STARTUP_TIMEOUT_SECONDS = 300.0


def _wait_until_up(port: int, engine: threading.Thread,
                   timeout: float = STARTUP_TIMEOUT_SECONDS) -> bool:
    """Block until the server accepts connections, or give up.

    Watches the engine thread too: if it died on an import or a bind error
    there is nothing left to wait for, and spending the full timeout on a
    corpse just turns a clear error into a hang.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as s:
            s.settimeout(0.4)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return True
        if not engine.is_alive():
            return False
        time.sleep(0.2)
    return False


# Set by the engine thread when it dies, so main() can say *why* rather than
# reporting a bare timeout. A daemon thread's traceback goes to a stderr the
# windowed build does not have, so it has to be handed back deliberately.
_engine_error: Optional[BaseException] = None


def _serve(port: int) -> None:
    global _engine_error
    try:
        import uvicorn
        from webapp.server import app

        uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
    except BaseException as e:  # noqa: BLE001 - last chance to report anything
        _engine_error = e
        traceback.print_exc()


class PageApi:
    """What the page can ask of the window it is in."""

    def __init__(self):
        # pywebview only notes where files are while something listens for them.
        from webview.dom import _dnd_state
        self._seen = _dnd_state
        self._seen["num_listeners"] += 1

    def use_in_place(self, name: str, size: int) -> Optional[dict]:
        """The video just picked or dropped, used where it is, or None to copy it."""
        paths = [path for _, path in self._seen["paths"]]
        self._seen["paths"].clear()
        try:
            from webapp.server import use_in_place
            for path in reversed(paths):
                if os.path.basename(path) == name and os.path.getsize(path) == size:
                    return use_in_place(path)
        except Exception as e:  # noqa: BLE001 - copying it still works
            print(f"[upload] could not use the video where it is ({e})", flush=True)
        return None


def _page_api() -> Optional[PageApi]:
    try:
        return PageApi()
    except Exception as e:  # noqa: BLE001 - a pywebview that keeps this elsewhere
        print(f"[upload] videos will be copied in ({e})", flush=True)
        return None


def _quit(code: int = 0) -> None:
    """End the process now, whatever is still running in it.

    Returning from main() is not enough. Python waits for its worker threads
    before it exits, and yt-dlp downloads a stream's fragments on a thread
    pool that does not give up when asked -- it finishes every fragment it
    was handed first. Closing the window mid-download left a process with no
    window downloading the whole stream, holding the single-instance lock,
    so every click on the icon said "already running" and showed nothing.
    Closing the window is quitting: the children go, then the process does.
    """
    try:
        from shorts_generator import proc
        proc.cancel()       # ffmpeg and friends, which os._exit would orphan
    except Exception:
        pass
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:
        pass
    os._exit(code)


def main() -> int:
    _prepare_environment()
    _attach_streams()   # after the chdir, so the log lands in the app's folder

    lock = _claim_after_update()
    if lock is None:
        # Clicking the icon means "show me the app", so show it.
        if _reveal_window():
            return 0
        _alert(f"{APP_NAME} is already running.\n\n"
               f"Look for its window — if you just clicked the icon, the "
               f"first start can take a moment.", error=False)
        return 0

    # Before anything spawns a child. A windowed build has no console, so
    # every ffmpeg call Windows starts on its behalf gets a brand new one --
    # black windows blinking open and shut for the length of a render, which
    # is what makes a legitimate unsigned exe look like something that should
    # not be trusted.
    try:
        from shorts_generator.proc import silence_console_windows
        silence_console_windows()
    except Exception:
        pass        # cosmetic; never a reason to fail to start

    # An update renames the old exe aside rather than deleting it, because it
    # is still running at that moment. This is the first launch where nothing
    # holds it, so this is where it goes.
    try:
        from webapp.updater import cleanup_previous
        cleanup_previous()
    except Exception:
        pass        # a leftover file is not a reason to fail to start

    port = _steady_port()
    url = f"http://127.0.0.1:{port}"

    print(f"[{APP_NAME}] starting engine on {url}", flush=True)
    print(f"[{APP_NAME}] working directory: {os.getcwd()}", flush=True)

    engine = threading.Thread(target=_serve, args=(port,), daemon=True)
    engine.start()

    if not _wait_until_up(port, engine):
        if _engine_error is not None:
            _alert(f"{APP_NAME} could not start its engine:\n\n{_engine_error}")
        else:
            _alert(f"{APP_NAME}'s engine did not start in time.\n\n"
                   f"Try launching it again — the first start after a reboot "
                   f"is the slowest.")
        return 1

    try:
        import webview  # type: ignore
    except ImportError:
        webview = None

    if webview is not None:
        try:
            window = webview.create_window(APP_NAME, url, width=1280,
                                           height=900, min_size=(900, 640),
                                           js_api=_page_api())
            # Versions up to 1.40.4 start their replacement hidden, and they
            # are the ones doing the restarting. Windows only applies that to
            # the first show, so asking a second time brings the window up.
            window.events.shown += lambda: _reveal_window(os.getpid())
            # http_server=False: we already run our own server. pywebview's
            # default private mode throws localStorage away on exit.
            storage = _webview_storage()
            webview.start(private_mode=storage is None, storage_path=storage)
            _quit(0)
        except Exception as e:
            print(f"Native window unavailable ({e}); opening your browser instead.",
                  flush=True)

    from webapp import opener
    print(f"\n  {APP_NAME} is running at {url}\n  Close this window to quit.\n", flush=True)
    opener.open_url(url)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
