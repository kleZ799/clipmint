"""An anonymous launch count, sent only if the person said yes.

What is sent, and nothing else: a random ID made once on this PC, the app
version, the operating system name, and the time of the request. Not a name,
an address, an account, a video, a clip, a key or a file name. The ID is not
tied to anything the person has typed.

Off by default. Nothing is sent until the person says yes, and nothing is sent
at all while PING_URL in config.py is empty, which is how it ships until the
receiving end exists.
"""
import json
import platform
import threading
import urllib.request
import uuid
from typing import Optional

from . import user_config
from .config import PING_URL
from .version import APP_VERSION

_TIMEOUT_SECONDS = 5


def live() -> bool:
    """Whether there is somewhere to send to. Without it, there is nothing to ask about."""
    return bool(PING_URL.strip())


def consent() -> Optional[bool]:
    """True or False once the person has answered; None if they have not been asked."""
    value = user_config.get("PING_CONSENT", "").strip().lower()
    if value == "yes":
        return True
    if value == "no":
        return False
    return None


def set_consent(allow: bool) -> None:
    user_config.save({"PING_CONSENT": "yes" if allow else "no"})


def install_id() -> str:
    """A random ID, made the first time it is needed and kept on this PC."""
    existing = user_config.get("PING_ID", "").strip()
    if existing:
        return existing
    new_id = uuid.uuid4().hex
    user_config.save({"PING_ID": new_id})
    return new_id


def payload() -> dict:
    return {
        "id": install_id(),
        "version": APP_VERSION,
        "os": platform.system() or "unknown",
        "event": "launch",
    }


def _post(body: dict) -> None:
    request = urllib.request.Request(
        PING_URL, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "ClipMint"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS):
            pass
    except Exception:
        # A count that fails to arrive is not worth an error anyone sees.
        pass


def send_launch() -> None:
    """Send one launch count, in the background, if the person said yes."""
    if not live() or consent() is not True:
        return
    threading.Thread(target=lambda: _post(payload()), name="launch-ping",
                     daemon=True).start()
