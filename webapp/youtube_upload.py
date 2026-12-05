"""Uploading a finished clip straight to the user's YouTube channel.

This goes through YouTube's official Data API, and only that. The obvious
shortcut -- drive YouTube Studio's upload page with a scripted browser -- is
against YouTube's terms, breaks whenever Studio moves a button, and puts the
channel at risk. An API upload is the thing YouTube built for exactly this.

How the pieces fit:

  Signing in.  The user clicks Connect, their real browser opens Google's own
  consent page, and Google redirects back to this app's local server with a
  one-time code. The app never sees a password. What it keeps is a refresh
  token, in the per-user config folder beside the API keys, which can upload
  and read the channel's name and nothing else -- no deleting, no editing, no
  comments. The user can withdraw it at myaccount.google.com at any time.
  A profile can hold several of these, one per channel, each shown with the
  channel's name and picture; every upload names the one it goes to.

  The client.  Google identifies an app by an OAuth client ID. A release
  build carries ClipMint's own, or the user pastes the JSON for one they made
  themselves. ClipMint's is never in this repository: YouTube's developer
  policies (III.D.1) forbid embedding API credentials in open source projects,
  so the release workflow writes it into the build from a GitHub secret. See
  build_exe.py and docs/youtube-upload.md.

  The policies.  Uploads happen only when the person presses Upload, with the
  words they can see in the boxes, and those words are never trimmed or
  rewritten on the way (III.C.3) -- anything YouTube would reject is refused
  here with the reason instead. Channel details are refreshed or dropped after
  30 days, and disconnecting forgets everything YouTube handed back (III.E.4).

  Uploading.  Google's resumable protocol: announce the file and its metadata,
  then send it in chunks, asking where to resume after anything goes wrong. A
  dropped connection halfway through a 200 MB clip costs one chunk, not the
  whole upload.

The one thing no code here can fix: a Google Cloud project that has not passed
YouTube's API audit has every upload locked to private, whatever was asked for.
The upload still succeeds, so after it finishes the app reads the video back
and says plainly when YouTube kept it private.
"""
import base64
import hashlib
import json
import os
import re
import secrets
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional
from urllib.parse import urlencode

import requests

from shorts_generator import user_config
from shorts_generator.version import APP_VERSION

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
API_URL = "https://www.googleapis.com/youtube/v3"

# The least that does the job. upload is the whole point; readonly is there so
# the app can say which channel is connected -- someone with a brand channel
# and a personal one needs to see that before a clip lands on the wrong one --
# so it can read a finished upload back to see whether YouTube kept it
# private, and so it can read how the channel's ClipMint clips did
# (youtube_stats.py).
SCOPE_UPLOAD = "https://www.googleapis.com/auth/youtube.upload"
SCOPE_READ = "https://www.googleapis.com/auth/youtube.readonly"
SCOPES = [SCOPE_UPLOAD, SCOPE_READ]

# Where a build keeps ClipMint's own Google client. Written by build_exe.py from
# the CLIPMINT_YOUTUBE_CLIENT secret and ignored by git; absent from a source
# checkout unless someone puts their own there.
BUILTIN_CLIENT_FILE = "youtube_client.json"

# How long anything YouTube handed back may be kept before it is refreshed or
# dropped. YouTube API Services Developer Policies, III.E.4.
KEEP_DAYS = 30

PRIVACY = ("public", "unlisted", "private")

# YouTube's categories that a Short plausibly belongs in, by the id the API
# wants. The full list varies by region; these exist everywhere.
CATEGORIES = {
    "20": "Gaming",
    "22": "People & Blogs",
    "24": "Entertainment",
    "23": "Comedy",
    "27": "Education",
    "26": "Howto & Style",
    "28": "Science & Technology",
    "17": "Sports",
    "10": "Music",
    "25": "News & Politics",
}

TITLE_LIMIT = 100
DESCRIPTION_BYTES = 5000
TAGS_TOTAL = 500

# 8 MiB. Resumable chunks must be a multiple of 256 KiB, and this is big enough
# that a normal clip goes in a handful of requests but small enough that a
# failed one is cheap to resend.
CHUNK = 8 * 1024 * 1024
RETRIES = 8

HTTP_TIMEOUT = 60

_lock = threading.RLock()


class NotConnected(Exception):
    """No usable YouTube sign-in: never connected, withdrawn, or expired."""


class UploadError(Exception):
    """An upload YouTube refused, with a message a person can act on."""

    def __init__(self, message: str, reason: str = "") -> None:
        super().__init__(message)
        self.reason = reason


# Refusals that will refuse every upload after this one too, today. When one
# arrives, whatever is still waiting in the queue is stopped with the same
# explanation instead of each clip being sent to find out for itself.
_HALTING = ("quotaExceeded", "uploadLimitExceeded", "youtubeSignupRequired",
            "accessNotConfigured", "SERVICE_DISABLED", "insufficientPermissions")
# Of those, the ones about the Google project rather than one channel.
_PROJECT_WIDE = ("quotaExceeded", "accessNotConfigured", "SERVICE_DISABLED")


# --- the client -----------------------------------------------------------

def _builtin() -> Optional[Dict]:
    bundle = getattr(sys, "_MEIPASS", None)
    here = Path(bundle) / "webapp" if bundle else Path(__file__).parent
    path = here / BUILTIN_CLIENT_FILE
    if not path.is_file():
        return None
    try:
        return parse_client(str(path))
    except ValueError as e:
        print(f"[youtube] ignoring the bundled client ({e})", flush=True)
        return None


def client() -> Optional[Dict]:
    """The Google OAuth client to sign in with: the user's own, else the built-in."""
    cid = user_config.get("YOUTUBE_CLIENT_ID")
    secret = user_config.get("YOUTUBE_CLIENT_SECRET")
    if cid and secret:
        return {"id": cid, "secret": secret, "source": "yours"}
    built = _builtin()
    if built:
        return {**built, "source": "builtin"}
    return None


def parse_client(text: str) -> Dict:
    """Read a client from the JSON Google hands out, pasted or as a path to the file.

    Google's download is {"installed": {...}} for a Desktop app client. A Web
    application client looks almost the same and fails much later, at the
    redirect, with an error that names neither -- so it is caught here, where
    the fix can be spelled out.
    """
    raw = (text or "").strip().strip('"')
    if not raw:
        raise ValueError("Paste the client JSON, or the path to the file.")
    if not raw.startswith("{"):
        path = Path(raw).expanduser()
        if not path.is_file():
            raise ValueError(f"There's no file at {path}.")
        try:
            raw = path.read_text(encoding="utf-8-sig")
        except OSError as e:
            raise ValueError(f"Couldn't read {path} ({e.strerror or e}).")
    try:
        data = json.loads(raw)
    except ValueError:
        raise ValueError("That isn't the JSON file Google gave you — it doesn't parse.")
    if not isinstance(data, dict):
        raise ValueError("That isn't the JSON file Google gave you.")
    if "web" in data and "installed" not in data:
        raise ValueError("That is a \"Web application\" client. ClipMint needs one of type "
                         "\"Desktop app\" — create another in Google Cloud, under "
                         "APIs & Services, Credentials.")
    inner = data.get("installed", data)
    cid = str(inner.get("client_id") or "").strip()
    secret = str(inner.get("client_secret") or "").strip()
    if not cid.endswith(".apps.googleusercontent.com") or not secret:
        raise ValueError("That JSON has no Desktop app client ID and secret in it.")
    return {"id": cid, "secret": secret}


def set_client(text: str) -> Dict:
    """Save the user's own client, or clear it with an empty string.

    A sign-in belongs to the client that issued it. Swapping clients leaves a
    refresh token the new one cannot use, so the old sign-in goes with it.
    """
    if (text or "").strip():
        c = parse_client(text)
        values = {"YOUTUBE_CLIENT_ID": c["id"], "YOUTUBE_CLIENT_SECRET": c["secret"]}
    else:
        values = {"YOUTUBE_CLIENT_ID": "", "YOUTUBE_CLIENT_SECRET": ""}
    user_config.save(values)

    now = client()
    for tok in _accounts():
        if not now or tok.get("client_id") != now["id"]:
            disconnect(tok["id"])
    return status()


# --- the stored sign-ins --------------------------------------------------
#
# A profile can hold several YouTube accounts -- a main channel and a clips
# channel, a personal one and a brand one -- and each upload names the one it
# goes to. One of them is the default: it is what the upload form starts on,
# and what the views check falls back to for records made before there could
# be more than one.

ACCOUNTS_FILE = "youtube_accounts.json"
LEGACY_TOKEN_FILE = "youtube_token.json"      # one sign-in, before v1.35.0
MAX_ACCOUNTS = 10
AVATAR_BYTES = 200 * 1024


def _accounts_path() -> Path:
    from shorts_generator import profiles
    return profiles.folder() / ACCOUNTS_FILE


def _write_private(path: Path, data: object) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)       # it can upload to someone's channel
    except OSError:
        pass
    os.replace(tmp, path)


def _account_id(tok: Dict) -> str:
    # The channel is what a person picks between, so it is the key: signing in
    # to the same channel again replaces its sign-in rather than adding a twin.
    return tok.get("channel_id") or tok.get("id") or "acct-" + secrets.token_hex(4)


def _load_all() -> Dict:
    """{"default": id, "accounts": [sign-in, ...]} for the active profile."""
    path = _accounts_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    if not isinstance(data, dict):
        data = {"default": "", "accounts": []}
        # The single sign-in from before accounts became a list is the first.
        legacy = path.parent / LEGACY_TOKEN_FILE
        try:
            old = json.loads(legacy.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            old = None
        if isinstance(old, dict) and old.get("refresh_token"):
            old["id"] = _account_id(old)
            data = {"default": old["id"], "accounts": [old]}
            _write_private(path, data)
            try:
                legacy.unlink()
            except OSError:
                pass
    accounts = [a for a in data.get("accounts") or []
                if isinstance(a, dict) and a.get("refresh_token") and a.get("id")]
    default = data.get("default") or ""
    if not any(a["id"] == default for a in accounts):
        default = accounts[0]["id"] if accounts else ""
    return {"default": default, "accounts": accounts}


def _save_all(data: Dict) -> None:
    path = _accounts_path()
    if not data["accounts"]:
        try:
            path.unlink()
        except OSError:
            pass
        return
    _write_private(path, data)


def _accounts() -> List[Dict]:
    with _lock:
        return _load_all()["accounts"]


def _load_token(account: str = "") -> Optional[Dict]:
    """One stored sign-in: the one asked for, else the default."""
    with _lock:
        data = _load_all()
        want = account or data["default"]
        return next((a for a in data["accounts"] if a["id"] == want), None)


def _save_token(tok: Dict) -> None:
    """Add a sign-in, or replace the stored one with the same id."""
    with _lock:
        data = _load_all()
        accounts = data["accounts"]
        at = next((i for i, a in enumerate(accounts) if a["id"] == tok["id"]), None)
        if at is None:
            accounts.append(tok)
        else:
            accounts[at] = tok
        if not data["default"]:
            data["default"] = tok["id"]
        _save_all(data)


def _forget_token(account: str) -> None:
    with _lock:
        data = _load_all()
        data["accounts"] = [a for a in data["accounts"] if a["id"] != account]
        if data["default"] == account:
            data["default"] = data["accounts"][0]["id"] if data["accounts"] else ""
        _save_all(data)


def set_default(account: str) -> Dict:
    with _lock:
        data = _load_all()
        if not any(a["id"] == account for a in data["accounts"]):
            raise ValueError("That channel isn't connected.")
        data["default"] = account
        _save_all(data)
    return status()


def _google_error(r: requests.Response) -> Dict:
    """The reason and message out of a Google error body, whichever shape it has."""
    try:
        body = r.json()
    except ValueError:
        return {"reason": "", "message": r.text[:300]}
    err = body.get("error")
    if isinstance(err, str):            # the OAuth endpoints
        return {"reason": err, "message": body.get("error_description") or err}
    err = err or {}
    items = err.get("errors") or [{}]
    reason = items[0].get("reason") or ""
    for d in err.get("details") or []:
        reason = reason or d.get("reason") or ""
    return {"reason": reason, "message": err.get("message") or ""}


def _access_token(force: bool = False, account: str = "") -> str:
    """A live access token for one sign-in, refreshed when it is due."""
    with _lock:
        tok = _load_token(account)
        if not tok:
            if account and _accounts():
                raise NotConnected("That channel isn't connected any more. Pick another, "
                                   "or connect it again in Settings.")
            raise NotConnected("YouTube isn't connected. Connect it in Settings.")
        if not force and tok.get("access_token") and tok.get("expires_at", 0) > time.time() + 90:
            return tok["access_token"]

        c = client()
        if not c or c["id"] != tok.get("client_id"):
            _forget_token(tok["id"])
            raise NotConnected("The Google client changed since YouTube was connected. "
                               "Connect again.")
        try:
            r = requests.post(TOKEN_URL, data={
                "client_id": c["id"],
                "client_secret": c["secret"],
                "refresh_token": tok["refresh_token"],
                "grant_type": "refresh_token",
            }, timeout=HTTP_TIMEOUT)
        except requests.RequestException as e:
            raise UploadError(f"Couldn't reach Google to renew the sign-in ({e}).")

        if r.status_code in (400, 401):
            err = _google_error(r)
            if err["reason"] in ("invalid_grant", "unauthorized_client", "invalid_client"):
                _forget_token(tok["id"])
                who = tok.get("channel_title") or "this channel"
                raise NotConnected(
                    f"YouTube's permission for {who} was withdrawn or has expired. Connect again. "
                    "If this keeps happening every week, your Google project is still in "
                    "Testing — publish it to Production (see the setup guide).")
            raise UploadError(f"Google refused to renew the sign-in: {err['message']}")
        if not r.ok:
            raise UploadError(f"Google refused to renew the sign-in ({r.status_code}).")

        data = r.json()
        tok["access_token"] = data["access_token"]
        tok["expires_at"] = time.time() + int(data.get("expires_in", 3600))
        _save_token(tok)
        return tok["access_token"]


def _headers(token: str) -> Dict:
    return {"Authorization": f"Bearer {token}", "User-Agent": f"ClipMint/{APP_VERSION}"}


# --- connecting -----------------------------------------------------------

# Sign-ins that have been started and not yet come back, by their state value.
_pending: Dict[str, Dict] = {}
_connect = {"state": "idle", "error": ""}


def begin_connect(redirect_uri: str) -> str:
    """Start a sign-in and return the Google page to send the user to.

    PKCE, so a code intercepted on the way back to the loopback address is
    useless to anyone without the verifier held here; and a random state, so a
    callback this app did not ask for is thrown away.
    """
    c = client()
    if not c:
        raise NotConnected("No Google client is set up yet. Add yours under "
                           "\"Use your own Google client\" — the setup guide shows how.")
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)

    with _lock:
        now = time.time()
        for k in [k for k, v in _pending.items() if now - v["started"] > 900]:
            _pending.pop(k, None)
        _pending[state] = {"verifier": verifier, "redirect_uri": redirect_uri,
                           "client": c, "started": now}
        _connect.update(state="waiting", error="", title="")

    return AUTH_URL + "?" + urlencode({
        "client_id": c["id"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        # offline + consent is what makes Google hand over a refresh token
        # every time, rather than only on the very first sign-in. And
        # select_account, so connecting a second channel asks which account
        # rather than quietly signing in to the one the browser already has.
        "access_type": "offline",
        "prompt": "select_account consent",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })


def _fail_connect(message: str) -> str:
    with _lock:
        _connect.update(state="error", error=message)
    return message


def finish_connect(state: str, code: str, error: str) -> Optional[str]:
    """Complete a sign-in from Google's redirect. Returns an error message, or None."""
    with _lock:
        pending = _pending.pop(state or "", None)
    if not pending:
        return _fail_connect("That sign-in link is stale. Click Connect in ClipMint again.")
    if error:
        if error == "access_denied":
            return _fail_connect("Sign-in was cancelled, so nothing was connected.")
        return _fail_connect(f"Google stopped the sign-in: {error}.")
    c = pending["client"]

    try:
        r = requests.post(TOKEN_URL, data={
            "code": code,
            "client_id": c["id"],
            "client_secret": c["secret"],
            "redirect_uri": pending["redirect_uri"],
            "grant_type": "authorization_code",
            "code_verifier": pending["verifier"],
        }, timeout=HTTP_TIMEOUT)
    except requests.RequestException as e:
        return _fail_connect(f"Couldn't reach Google to finish signing in ({e}).")
    if not r.ok:
        return _fail_connect(f"Google refused the sign-in: {_google_error(r)['message']}")
    data = r.json()

    granted = set((data.get("scope") or "").split())
    if SCOPE_UPLOAD not in granted:
        # Google's consent page lets people untick individual permissions.
        return _fail_connect("Google was not given permission to upload videos. Connect "
                             "again and leave the \"upload\" box ticked.")
    if not data.get("refresh_token"):
        return _fail_connect("Google didn't hand over a lasting sign-in. Remove ClipMint at "
                             "myaccount.google.com/permissions, then connect again.")

    tok = {
        "client_id": c["id"],
        "refresh_token": data["refresh_token"],
        "access_token": data["access_token"],
        "expires_at": time.time() + int(data.get("expires_in", 3600)),
        "scopes": sorted(granted),
        "connected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }

    if SCOPE_READ in granted:
        try:
            tok.update(_fetch_channel(data["access_token"]))
        except UploadError as e:
            return _fail_connect(str(e))
        except requests.RequestException:
            pass        # the name is a nicety; the sign-in itself worked
    tok["id"] = _account_id(tok)

    with _lock:
        if (not any(a["id"] == tok["id"] for a in _accounts())
                and len(_accounts()) >= MAX_ACCOUNTS):
            return _fail_connect(f"ClipMint holds up to {MAX_ACCOUNTS} channels per profile. "
                                 "Disconnect one first, or make another profile.")
        _save_token(tok)
        _connect.update(state="connected", error="", title=tok.get("channel_title", ""))
    return None


def _fetch_avatar(snippet: Dict) -> str:
    """The channel's picture as a data: URL, so the page shows it offline and
    never has to reach Google itself. Empty when there isn't a usable one."""
    thumbs = snippet.get("thumbnails") or {}
    url = ((thumbs.get("default") or thumbs.get("medium") or {}).get("url") or "")
    if not url.startswith("https://"):
        return ""
    try:
        r = requests.get(url, timeout=15, headers={"User-Agent": f"ClipMint/{APP_VERSION}"})
    except requests.RequestException:
        return ""
    kind = (r.headers.get("Content-Type") or "").split(";")[0].strip()
    if not r.ok or kind not in ("image/jpeg", "image/png", "image/webp", "image/gif") \
            or len(r.content) > AVATAR_BYTES:
        return ""
    return f"data:{kind};base64," + base64.b64encode(r.content).decode()


def _fetch_channel(access_token: str) -> Dict:
    """The connected channel's id, name and picture, stamped with when they were read."""
    r = requests.get(f"{API_URL}/channels", params={"part": "snippet", "mine": "true"},
                     headers=_headers(access_token), timeout=HTTP_TIMEOUT)
    if not r.ok:
        if _google_error(r)["reason"] in ("accessNotConfigured", "SERVICE_DISABLED"):
            raise UploadError(_API_OFF)
        return {}
    items = r.json().get("items") or []
    if not items:
        raise UploadError("That Google account has no YouTube channel. Create one at "
                          "youtube.com, then connect again.")
    snippet = items[0].get("snippet") or {}
    return {"channel_id": items[0]["id"],
            "channel_title": snippet.get("title", ""),
            "channel_handle": snippet.get("customUrl", ""),
            "channel_avatar": _fetch_avatar(snippet),
            "channel_read_at": time.time()}


# The parts of a sign-in that YouTube handed back, and so may be kept 30 days.
# The channel id stays: it is the account's key, and is read again with the rest.
_CHANNEL_FIELDS = ("channel_title", "channel_handle", "channel_avatar", "channel_read_at")


def _stale(tok: Dict) -> bool:
    return ("channel_title" in tok
            and time.time() - tok.get("channel_read_at", 0) >= KEEP_DAYS * 86400)


_refreshing: set = set()


def _refresh_channel(account: str) -> None:
    """Re-read a channel's name and picture once the copy on disk is 30 days old,
    dropping the old copy first so it is gone even if the re-read fails."""
    with _lock:
        tok = _load_token(account)
        if not tok or not _stale(tok) or account in _refreshing:
            return
        _refreshing.add(account)
        for k in _CHANNEL_FIELDS:
            tok.pop(k, None)
        _save_token(tok)
    try:
        fresh = _fetch_channel(_access_token(account=account))
    except (NotConnected, UploadError, requests.RequestException):
        return
    finally:
        with _lock:
            _refreshing.discard(account)
    with _lock:
        tok = _load_token(account)
        if tok and fresh.get("channel_id", tok.get("channel_id")) == tok.get("channel_id"):
            tok.update(fresh)
            _save_token(tok)


def expired(record: Optional[Dict]) -> bool:
    """Is an upload record kept on a clip older than YouTube lets it be kept?"""
    if not record:
        return False
    try:
        when = datetime.fromisoformat(record.get("uploaded_at", ""))
    except ValueError:
        return True
    return datetime.now(timezone.utc) - when > timedelta(days=KEEP_DAYS)


def disconnect(account: str = "") -> Dict:
    """Withdraw one sign-in at Google, then forget it here. No account: all of them."""
    with _lock:
        toks = [t for t in _accounts() if not account or t["id"] == account]
        for t in toks:
            _forget_token(t["id"])
        _connect.update(state="idle", error="", title="")
    for tok in toks:
        try:
            requests.post(REVOKE_URL, data={"token": tok["refresh_token"]},
                          timeout=15)
        except requests.RequestException:
            pass        # forgotten locally either way; Google expires unused ones
    return status()


def accounts() -> List[Dict]:
    """The usable sign-ins, as the page shows them: default first."""
    c = client()
    with _lock:
        data = _load_all()
    out = []
    for tok in data["accounts"]:
        # A sign-in is only usable with the client that issued it. With that
        # client gone, listing it would offer an Upload button that fails.
        if not c or tok.get("client_id") != c["id"]:
            continue
        if _stale(tok):
            threading.Thread(target=_refresh_channel, args=(tok["id"],), daemon=True).start()
            tok = {k: v for k, v in tok.items() if k not in _CHANNEL_FIELDS}
        out.append({
            "id": tok["id"],
            "channel_id": tok.get("channel_id", ""),
            "channel_title": tok.get("channel_title", ""),
            "channel_handle": tok.get("channel_handle", ""),
            "avatar": tok.get("channel_avatar", ""),
            "connected_at": tok.get("connected_at", ""),
            "default": tok["id"] == data["default"],
        })
    out.sort(key=lambda a: not a["default"])
    return out


def status() -> Dict:
    c = client()
    accts = accounts()
    main = accts[0] if accts else {}
    return {
        "client": c["source"] if c else None,
        "client_id": c["id"] if c else "",
        "builtin_available": _builtin() is not None,
        "connected": bool(accts),
        "accounts": accts,
        "max_accounts": MAX_ACCOUNTS,
        # The default channel's, for everything that only needs one.
        "default_account": main.get("id", ""),
        "channel_title": main.get("channel_title", ""),
        "channel_id": main.get("channel_id", ""),
        "connected_at": main.get("connected_at", ""),
        "connect_state": _connect["state"],
        "connect_error": _connect["error"],
        "connected_title": _connect.get("title", ""),
        "pinned": bool(os.getenv("YOUTUBE_CLIENT_ID", "").strip()),
        # A list, not the dict: a browser orders numeric-looking keys by number,
        # which would sort Music above Gaming.
        "categories": list(CATEGORIES.items()),
    }


# --- metadata -------------------------------------------------------------

def _check_angles(text: str, what: str) -> None:
    # YouTube rejects < and > anywhere in a title, description or tag, outright.
    if "<" in text or ">" in text:
        raise ValueError(f"YouTube doesn't allow < or > in a {what}. Take them out and "
                         f"try again.")


def build_metadata(title: str, description: str, tags: object, privacy: str,
                   publish_at: Optional[str], made_for_kids: bool,
                   category: str) -> Dict:
    """The body of a videos.insert call, held to YouTube's own limits.

    Everything YouTube would reject is refused here, with the reason, so a clip
    does not upload for two minutes and then bounce. Nothing is trimmed or
    rewritten to make it fit: YouTube's policies (III.C.3) say what the person
    typed is what gets sent, so a title that is too long is theirs to shorten.
    Only whitespace around the ends, which nobody can see, is dropped.
    """
    title = str(title or "").strip()
    if not title:
        raise ValueError("A video needs a title.")
    if len(title) > TITLE_LIMIT:
        raise ValueError(f"YouTube titles are {TITLE_LIMIT} characters at most — "
                         f"that one is {len(title)}.")
    _check_angles(title, "title")

    desc = str(description or "").strip()
    size = len(desc.encode("utf-8"))
    if size > DESCRIPTION_BYTES:
        raise ValueError(f"The description is too long for YouTube: {size} bytes, and "
                         f"the limit is {DESCRIPTION_BYTES}.")
    _check_angles(desc, "description")

    # The tag box is comma-separated, so splitting on commas is reading it,
    # not changing it.
    items = tags if isinstance(tags, list) else str(tags or "").split(",")
    clean: List[str] = [str(t).strip() for t in items if str(t).strip()]
    for t in clean:
        _check_angles(t, "tag")
    # YouTube counts a tag with a space in it as if it were quoted, and the
    # commas between tags, against its 500.
    total = sum(len(t) + (2 if " " in t else 0) for t in clean) + max(0, len(clean) - 1)
    if total > TAGS_TOTAL:
        raise ValueError(f"The tags come to {total} characters the way YouTube counts "
                         f"them, and the limit is {TAGS_TOTAL}. Remove a few.")

    privacy = (privacy or "public").lower()
    status: Dict = {"selfDeclaredMadeForKids": bool(made_for_kids)}
    if publish_at:
        try:
            when = datetime.fromisoformat(publish_at.replace("Z", "+00:00"))
        except ValueError:
            raise ValueError("That schedule time can't be read.")
        if when.tzinfo is None:
            raise ValueError("The schedule time has no time zone.")
        if when < datetime.now(timezone.utc) + timedelta(minutes=10):
            raise ValueError("Pick a time at least 10 minutes from now.")
        if when > datetime.now(timezone.utc) + timedelta(days=365 * 2):
            raise ValueError("That schedule time is too far away.")
        # YouTube only schedules a private video: it flips it public at the time.
        status["privacyStatus"] = "private"
        status["publishAt"] = when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    else:
        if privacy not in PRIVACY:
            raise ValueError("Pick public, unlisted, private or a schedule.")
        status["privacyStatus"] = privacy

    category = str(category or "22")
    if category not in CATEGORIES:
        raise ValueError("Pick a category from the list.")

    return {
        "snippet": {"title": title, "description": desc, "tags": clean,
                    "categoryId": category},
        "status": status,
    }


# --- uploading ------------------------------------------------------------

_uploads: Dict[str, Dict] = {}


def _explain(r: requests.Response) -> str:
    err = _google_error(r)
    reason, message = err["reason"], err["message"]
    known = {
        "quotaExceeded": "This Google project has used up today's YouTube allowance. It "
                         "resets at midnight Pacific time.",
        "rateLimitExceeded": "YouTube asked to slow down. Wait a minute and try again.",
        "uploadLimitExceeded": "YouTube says this channel has uploaded as much as it can for "
                               "today. Try again in 24 hours.",
        "youtubeSignupRequired": "That Google account has no YouTube channel. Create one at "
                                 "youtube.com first.",
        "invalidTitle": "YouTube didn't accept the title.",
        "invalidDescription": "YouTube didn't accept the description.",
        "invalidTags": "YouTube didn't accept the tags. Try fewer or shorter ones.",
        "invalidCategoryId": "YouTube didn't accept that category.",
        "invalidPublishAt": "YouTube didn't accept the schedule time.",
        "forbidden": "YouTube refused the upload for this account.",
        "insufficientPermissions": "ClipMint wasn't given permission to upload. Disconnect "
                                   "and connect again, leaving the upload box ticked.",
        "accessNotConfigured": _API_OFF,
        "SERVICE_DISABLED": _API_OFF,
    }
    if reason in known:
        return known[reason]
    return f"YouTube refused the upload ({r.status_code}): {message or reason or 'no reason given'}"


_API_OFF = ("The YouTube Data API v3 isn't turned on in your Google Cloud project. Turn it on "
            "under APIs & Services, Library, wait a minute, and try again.")


def _resume_offset(session: str, size: int, account: str) -> Optional[int]:
    """Ask the upload session how much of the file it already has."""
    r = requests.put(session, headers={**_headers(_access_token(account=account)),
                                       "Content-Length": "0",
                                       "Content-Range": f"bytes */{size}"},
                     timeout=HTTP_TIMEOUT)
    if r.status_code in (200, 201):
        return None                         # already complete
    if r.status_code == 308:
        rng = r.headers.get("Range", "")
        m = re.match(r"bytes=0-(\d+)", rng)
        return int(m.group(1)) + 1 if m else 0
    raise UploadError(_explain(r), _google_error(r)["reason"])


def _run(uid: str, path: Path, meta: Dict, on_done: Optional[Callable[[Dict], None]],
         account: str) -> None:
    st = _uploads[uid]

    def token(force: bool = False) -> str:
        return _access_token(force=force, account=account)

    try:
        size = path.stat().st_size
        st.update(size=size, state="starting")
        mime = "video/mp4" if path.suffix.lower() in (".mp4", ".m4v") else "application/octet-stream"
        init_headers = {"Content-Type": "application/json; charset=UTF-8",
                        "X-Upload-Content-Length": str(size),
                        "X-Upload-Content-Type": mime}
        params = {"uploadType": "resumable", "part": "snippet,status"}

        r = requests.post(UPLOAD_URL, params=params, json=meta,
                          headers={**_headers(token()), **init_headers},
                          timeout=HTTP_TIMEOUT)
        if r.status_code == 401:
            r = requests.post(UPLOAD_URL, params=params, json=meta,
                              headers={**_headers(token(force=True)), **init_headers},
                              timeout=HTTP_TIMEOUT)
        if not r.ok or "Location" not in r.headers:
            raise UploadError(_explain(r), _google_error(r)["reason"])
        session = r.headers["Location"]

        st["state"] = "uploading"
        offset, failures, video = 0, 0, None
        with open(path, "rb") as f:
            while video is None:
                f.seek(offset)
                chunk = f.read(CHUNK)
                end = offset + len(chunk) - 1
                try:
                    r = requests.put(session, data=chunk, headers={
                        **_headers(token()),
                        "Content-Length": str(len(chunk)),
                        "Content-Range": f"bytes {offset}-{end}/{size}",
                    }, timeout=HTTP_TIMEOUT * 3)
                except requests.RequestException:
                    r = None

                if r is not None and r.status_code in (200, 201):
                    video = r.json()
                    st["sent"] = size
                    break
                if r is not None and r.status_code == 308:
                    m = re.match(r"bytes=0-(\d+)", r.headers.get("Range", ""))
                    offset = int(m.group(1)) + 1 if m else 0
                    st["sent"] = offset
                    failures = 0
                    continue
                if r is not None and r.status_code == 401 and failures < 2:
                    failures += 1
                    token(force=True)
                    continue
                if r is not None and r.status_code == 404:
                    raise UploadError("YouTube dropped the upload session. Start the upload again.")
                if r is not None and r.status_code < 500:
                    raise UploadError(_explain(r), _google_error(r)["reason"])

                # A 5xx or a dropped connection: back off, then ask where to resume.
                failures += 1
                if failures > RETRIES:
                    raise UploadError("The connection to YouTube kept failing. Check your "
                                      "internet and try again.")
                st["note"] = f"Connection trouble — retrying ({failures}/{RETRIES})"
                time.sleep(min(60, 2 ** failures))
                try:
                    resumed = _resume_offset(session, size, account)
                except requests.RequestException:
                    continue
                if resumed is None:
                    # Complete already; the response carrying the video was lost.
                    raise UploadError("The upload finished but YouTube's reply was lost. "
                                      "Check YouTube Studio before uploading again.")
                offset = resumed
                st["sent"] = offset
                st["note"] = ""

        video_id = video["id"]
        st.update(state="checking", video_id=video_id, note="")
        asked = meta["status"]
        result = {
            "video_id": video_id,
            "url": f"https://youtube.com/shorts/{video_id}",
            "uploaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "privacy": asked.get("privacyStatus"),
            "publish_at": asked.get("publishAt", ""),
            "channel_title": (video.get("snippet") or {}).get("channelTitle", ""),
            # Which channel, so disconnecting one forgets only its uploads.
            "channel_id": (video.get("snippet") or {}).get("channelId", "") or st.get("channel_id", ""),
            "account": account,
            "kept_private": False,
        }

        # An unaudited Google project gets its uploads locked private. The upload
        # response does not always say so, so read the video back.
        wanted_public = asked.get("privacyStatus") != "private" or asked.get("publishAt")
        if wanted_public:
            got = (video.get("status") or {})
            try:
                vr = requests.get(f"{API_URL}/videos", params={"part": "status", "id": video_id},
                                  headers=_headers(token()), timeout=HTTP_TIMEOUT)
                if vr.ok and vr.json().get("items"):
                    got = vr.json()["items"][0].get("status") or got
            except (requests.RequestException, NotConnected, UploadError):
                pass
            lost_schedule = bool(asked.get("publishAt")) and not got.get("publishAt")
            went_private = (asked.get("privacyStatus") != "private"
                            and got.get("privacyStatus") == "private")
            if lost_schedule or went_private:
                result["kept_private"] = True
                result["privacy"] = "private"

        st.update(state="done", result=result)
        if on_done:
            try:
                on_done(result)
            except Exception as e:      # the upload itself succeeded regardless
                print(f"[youtube] could not record the upload on the clip ({e})", flush=True)

    except NotConnected as e:
        st.update(state="error", error=str(e), reconnect=True)
        _stop_waiting(str(e), account)
    except UploadError as e:
        st.update(state="error", error=str(e))
        if e.reason in _HALTING:
            # A spent project allowance stops every channel; the rest are
            # about this channel alone.
            _stop_waiting(str(e), None if e.reason in _PROJECT_WIDE else account)
    except ValueError as e:
        st.update(state="error", error=str(e))
    except requests.RequestException as e:
        st.update(state="error", error=f"Couldn't reach YouTube ({e}).")
    except OSError as e:
        st.update(state="error", error=f"Couldn't read the clip file ({e.strerror or e}).")
    except Exception as e:
        st.update(state="error", error=f"The upload failed: {e}")
    finally:
        st["finished"] = time.time()


# Uploads run one at a time, in the order they were asked for. Several at once
# would not finish sooner on a home connection -- they share the same upload
# bandwidth -- and a queue means "Upload all" on twenty clips is twenty items
# waiting their turn, each of which can be seen, rather than twenty threads.
_queue: List[tuple] = []
_queue_ready = threading.Condition(_lock)
_worker: Optional[threading.Thread] = None


def _stop_waiting(message: str, account: Optional[str] = None) -> None:
    """Cancel what is still queued -- for one channel, or all of them -- with
    the reason the last upload failed."""
    with _lock:
        keep = []
        for item in _queue:
            uid, _path, _meta, _done, acct = item
            if account is None or acct == account:
                _uploads[uid].update(state="error", error=f"Not uploaded: {message}",
                                     finished=time.time())
            else:
                keep.append(item)
        _queue[:] = keep


def _work() -> None:
    while True:
        with _queue_ready:
            while not _queue:
                _queue_ready.wait()
            uid, path, meta, on_done, account = _queue.pop(0)
        _run(uid, path, meta, on_done, account)


def start_upload(key: str, path: Path, meta: Dict,
                 on_done: Optional[Callable[[Dict], None]] = None,
                 account: str = "") -> str:
    """Queue an upload to one connected channel (the default when not named).

    `key` names the clip, so it is not sent twice at once to the same channel;
    the same clip going to two channels is two uploads.
    """
    global _worker
    tok = _load_token(account)
    if not tok or tok["id"] not in {a["id"] for a in accounts()}:
        if account and _accounts():
            raise NotConnected("That channel isn't connected any more. Pick another, "
                               "or connect it again in Settings.")
        raise NotConnected("YouTube isn't connected. Connect it in Settings.")
    account = tok["id"]
    with _queue_ready:
        for uid, st in _uploads.items():
            if (st["key"] == key and st.get("account") == account
                    and st["state"] not in ("done", "error")):
                return uid
        now = time.time()
        for uid in [u for u, s in _uploads.items() if s.get("finished") and now - s["finished"] > 3600]:
            _uploads.pop(uid, None)
        uid = uuid.uuid4().hex
        _uploads[uid] = {"id": uid, "key": key, "state": "queued", "sent": 0, "size": 0,
                         "note": "", "error": "", "result": None, "started": now,
                         "account": account, "channel_id": tok.get("channel_id", ""),
                         "channel_title": tok.get("channel_title", "")}
        _queue.append((uid, path, meta, on_done, account))
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work, name="youtube-uploads", daemon=True)
            _worker.start()
        _queue_ready.notify()
    return uid


def upload_status(uid: str) -> Optional[Dict]:
    with _lock:
        st = _uploads.get(uid)
        if not st:
            return None
        out = dict(st)
        # How many are ahead of it, so a queued clip can say "3rd in line"
        # rather than looking stuck.
        out["ahead"] = next((n for n, item in enumerate(_queue) if item[0] == uid), None)
        return out


def busy(account: Optional[str] = None) -> bool:
    """Whether any upload is queued or going -- to one channel, or at all. A
    profile switch or a disconnect waits for it: the sign-in an upload was
    started under must not change under it."""
    with _lock:
        return any(st["state"] not in ("done", "error")
                   and (account is None or st.get("account") == account)
                   for st in _uploads.values())


def active_for(key: str) -> Optional[Dict]:
    for st in _uploads.values():
        if st["key"] == key and st["state"] not in ("done", "error"):
            return dict(st)
    return None
