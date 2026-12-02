"""Posting a clip to TikTok and Instagram: the kit, and a reminder at the time.

Testers asked for "more places to post" and for scheduling. YouTube has both
(youtube_upload.py). TikTok and Instagram cannot be posted to from a desktop
app like this one: TikTok's posting API keeps every post private until the
app passes TikTok's audit, and Instagram's wants a Business account and a
public web address it can fetch the video from, which a program on someone's
PC does not have.

So the app does every part of a post except the press of the button:

  Post it now   copies the caption with its hashtags, shows the file in its
                folder, and opens the platform's upload page -- drag, paste,
                post
  Remind me     a desktop notification at the time picked, so a week of
                clips can be planned in one sitting and posted when each is
                due. Fired while the app is open; one that came due while it
                was closed is announced when it next starts.

Reminders live in the settings folder (post_plan.json), not with any run, so
deleting a run's clips is the only thing that orphans one -- and then it says
the clip is gone rather than failing.
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

from shorts_generator import user_config

PLATFORMS = {
    "tiktok": {"name": "TikTok", "upload": "https://www.tiktok.com/upload"},
    "instagram": {"name": "Instagram", "upload": "https://www.instagram.com/"},
}
CHECK_SECONDS = 30
_lock = threading.Lock()
_started = False


def _path() -> Path:
    return user_config.config_dir() / "post_plan.json"


def _load() -> List[Dict]:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _save(items: List[Dict]) -> None:
    path = _path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=1), encoding="utf-8")
    tmp.replace(path)


def parse_time(value: str) -> datetime:
    try:
        when = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("That time can't be read.")
    if when.tzinfo is None:
        raise ValueError("The time has no time zone.")
    now = datetime.now(timezone.utc)
    if when < now + timedelta(minutes=1):
        raise ValueError("Pick a time in the future.")
    if when > now + timedelta(days=366):
        raise ValueError("Pick a time within a year.")
    return when.astimezone(timezone.utc)


def add(job_id: str, file: str, title: str, platform: str, at: str) -> Dict:
    if platform not in PLATFORMS:
        raise ValueError("Pick TikTok or Instagram.")
    when = parse_time(at)
    item = {"id": uuid.uuid4().hex[:12], "job_id": job_id, "file": file,
            "title": (title or file)[:120], "platform": platform,
            "at": when.strftime("%Y-%m-%dT%H:%M:%SZ"), "told": False}
    with _lock:
        items = _load()
        items.append(item)
        items.sort(key=lambda i: i.get("at", ""))
        _save(items)
    return item


def remove(item_id: str) -> bool:
    with _lock:
        items = _load()
        kept = [i for i in items if i.get("id") != item_id]
        if len(kept) == len(items):
            return False
        _save(kept)
    return True


def listing(job_id: Optional[str] = None, file: Optional[str] = None) -> List[Dict]:
    """Planned posts, soonest first; a week past their time they drop off."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with _lock:
        items = _load()
        fresh = [i for i in items if i.get("at", "") >= cutoff]
        if len(fresh) != len(items):
            _save(fresh)
    return [i for i in fresh
            if (job_id is None or i.get("job_id") == job_id)
            and (file is None or i.get("file") == file)]


def _due() -> List[Dict]:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with _lock:
        items = _load()
        due = [i for i in items if not i.get("told") and i.get("at", "") <= now]
        if due:
            for i in due:
                i["told"] = True
            _save(items)
    return due


def _tell(item: Dict) -> None:
    from webapp import notify
    name = PLATFORMS.get(item.get("platform"), {}).get("name", "it")
    notify.send(f"Time to post on {name}",
                f"{item.get('title') or item.get('file')} - open the clip in ClipMint "
                f"and press Post it now.")


def _watch() -> None:
    while True:
        try:
            for item in _due():
                print(f"[post] reminder: {item.get('title')} on "
                      f"{PLATFORMS.get(item.get('platform'), {}).get('name')}", flush=True)
                _tell(item)
        except Exception as e:  # noqa: BLE001 - a reminder is never worth a crash
            print(f"[post] could not check the posting plan: {e}", flush=True)
        time.sleep(CHECK_SECONDS)


def start() -> None:
    """Begin watching the plan, once per process."""
    global _started
    if _started:
        return
    _started = True
    threading.Thread(target=_watch, name="post-reminders", daemon=True).start()
