"""Reading a subtitle file the person already has, in place of transcribing.

The transcript cache is an .srt beside the video, so an imported file only has
to land there in the shape the cache is read in. Files from other tools are
looser than ours -- commas or dots in the times, hours left out, styling tags,
UTF-16 -- so they are read leniently here and written back out strictly.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional

from .. import user_config

MAX_BYTES = 10 * 1024 * 1024    # a day of speech is well under this

_TIME = r"(?:(\d{1,3}):)?(\d{1,2}):(\d{1,2})(?:[.,](\d{1,3}))?"
_CUE = re.compile(rf"^\s*{_TIME}\s*-+>\s*{_TIME}(?:\s.*)?$")
# <i>, <font color=...> and {\an8} are styling, not speech.
_TAGS = re.compile(r"</?[a-zA-Z][^<>]*>|\{\\[^{}]*\}")

ENDS_EARLY = "This .srt ends well before the video does. Check it's for this video."
RUNS_OVER = "This .srt runs past the end of the video. Check it's for this video."


def _decode(raw: bytes) -> str:
    """The file's text. Raises ValueError when the encoding can't be known.

    Guessing one of the old Windows code pages would turn a Russian or Arabic
    file into nonsense without a word, and the ranking would be done on that.
    """
    try:
        if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            return raw.decode("utf-16")
        return raw.decode("utf-8-sig")
    except UnicodeError:
        raise ValueError("ClipMint can't read this file's text. Open it in Notepad, "
                         "choose Save as with the encoding UTF-8, and add it again.")


def _seconds(h: Optional[str], m: str, s: str, frac: Optional[str]) -> float:
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + int((frac or "0").ljust(3, "0")) / 1000.0


def parse(raw: bytes) -> List[Dict]:
    """The file's lines as transcript segments, in time order.

    Found by their time lines rather than by blank lines, so a file with none
    between its entries, or with some inside them, still reads.
    """
    lines = _decode(raw).replace("\x00", "").splitlines()
    cues = [(i, m) for i, m in ((i, _CUE.match(line)) for i, line in enumerate(lines)) if m]
    out: List[Dict] = []
    for n, (i, m) in enumerate(cues):
        stop = cues[n + 1][0] if n + 1 < len(cues) else len(lines)
        body = [line.strip() for line in lines[i + 1:stop]]
        while body and not body[-1]:
            body.pop()
        # The next entry's number sits on the line above its time.
        if n + 1 < len(cues) and body and body[-1].isdigit() and lines[stop - 1].strip():
            body.pop()
        text = " ".join(_TAGS.sub("", " ".join(body)).split())
        start, end = _seconds(*m.groups()[:4]), _seconds(*m.groups()[4:])
        if text and end > start:
            out.append({"start": start, "end": end, "text": text})
    out.sort(key=lambda s: (s["start"], s["end"]))
    return out


def check(segments: List[Dict], video_seconds: float) -> Dict:
    """The segments that fall inside the video, and a warning if they fit badly."""
    if not segments:
        raise ValueError("No subtitles found in that file. Is it an .srt?")
    if video_seconds <= 0:      # ffprobe could not say
        return {"segments": segments, "warning": ""}
    inside = [dict(s, end=min(s["end"], video_seconds))
              for s in segments if s["start"] < video_seconds]
    if not inside:
        raise ValueError("Every line in that .srt comes after the video ends. "
                         "It's probably for another video.")
    last = max(s["end"] for s in segments)
    warning = ""
    if last > video_seconds + max(10.0, video_seconds * 0.02):
        warning = RUNS_OVER
    elif last < video_seconds * 0.6:
        warning = ENDS_EARLY
    return {"segments": inside, "warning": warning}


def attach(video_path: str, raw: bytes) -> Dict:
    """Make the file the video's transcript. ValueError says what is wrong with it."""
    from .transcriber import _source_seconds, _write_srt_cache

    found = check(parse(raw), _source_seconds(video_path))
    _forget_ranking(video_path)
    # Beside the video, which is looked in first: a transcript left in the
    # clips folder by another video of the same name must not be written over.
    _write_srt_cache(video_path, {"segments": found["segments"]},
                     cache_path=user_config.side_file(video_path, ".srt"))
    return {"lines": len(found["segments"]), "warning": found["warning"]}


def _forget_ranking(video_path: str) -> None:
    # The saved ranking is matched on the video's length, not on its words, so
    # it would answer for a transcript it never read.
    user_config.side_file(video_path, ".highlights.json").unlink(missing_ok=True)


def detach(video_path: str) -> None:
    _forget_ranking(video_path)
    for suffix in (".srt", ".lang"):
        user_config.side_file(video_path, suffix).unlink(missing_ok=True)
