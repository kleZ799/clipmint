"""Copy the look of an example video.

Two testers asked for the same thing in different words: "give it an example
video to copy". Describing a caption style in settings is harder than
pointing at a Short and saying "like that".

So this watches one example and turns what it sees into the edit settings
the app already has -- nothing new is invented to match it:

  measured   its length, how often the picture cuts, how fast it talks and
             how much silence is left in
  looked at  five frames, by a model that can see: the caption style, face,
             colours, place and size, emoji, a title across the top, zooms

What is measured needs nothing but ffmpeg and Whisper; what is looked at
needs a provider that takes images, and without one the captions are left
as they are and the result says why.
"""
from __future__ import annotations

import json
import os
import re
from typing import Dict, List, Optional

from . import captions, proc

FRAMES = 5
FRAME_SIDE = 768
# A cut every this many seconds or more often reads as a fast edit, which in
# this app's terms is punch-ins on.
FAST_CUT_SECONDS = 3.0
# Talking at least this fast, with this little silence, is an edit with its
# pauses taken out.
TIGHT_WORDS_PER_MINUTE = 165
TIGHT_GAP_SHARE = 0.12

_PROMPT = """These are {n} frames, in order, from a short vertical video someone
wants their own clips to look like. Describe its on-screen editing style so it
can be copied. Answer with JSON only, no prose:

{{
  "captions": true | false,            // are there burned-in captions of the speech?
  "caption_style": "bold" | "punch" | "clean" | "comic",
      // bold: heavy uppercase, 3 words at a time, the spoken word coloured
      // punch: very tall condensed uppercase, 1-2 words at a time
      // clean: sentence case on a dark box, several words
      // comic: comic-book lettering, coloured outline
  "caption_font": {fonts},
  "caption_color": "RRGGBB",           // colour of the highlighted / spoken word, "" if none
  "caption_text_color": "RRGGBB",      // colour of the other caption words
  "caption_position": "top" | "middle" | "bottom",
  "caption_size": "s" | "m" | "l" | "xl",   // compared with typical Shorts captions
  "emoji": true | false,               // emoji popping up over the video?
  "title_on_screen": true | false,     // a headline or title kept across the top?
  "zooms": true | false,               // does the framing punch in / zoom between frames?
  "summary": "one short sentence describing the look, for the user"
}}
"""


def _duration(path: str) -> float:
    try:
        out = proc.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", path], capture_output=True, text=True).stdout
        return float((out or "0").strip())
    except Exception:
        return 0.0


def count_cuts(path: str) -> int:
    """How many times the picture changes shot, from ffmpeg's scene score."""
    try:
        result = proc.run(
            ["ffmpeg", "-hide_banner", "-i", path, "-an",
             "-vf", "scale=160:-2,select='gt(scene,0.32)',showinfo", "-f", "null", "-"],
            capture_output=True, text=True, errors="replace")
    except Exception:
        return 0
    return len(re.findall(r"pts_time:", (result.stderr or "")))


def measure(path: str, words: Optional[List[Dict]] = None) -> Dict:
    """What can be known without looking: length, cuts, pace, silence."""
    length = _duration(path)
    cuts = count_cuts(path)
    out: Dict = {"seconds": round(length, 1), "cuts": cuts,
                 "seconds_per_cut": round(length / (cuts + 1), 1) if length else None}
    if words:
        spoken = sum(max(0.0, float(w["end"]) - float(w["start"])) for w in words)
        span = float(words[-1]["end"]) - float(words[0]["start"])
        gaps = sum(max(0.0, float(b["start"]) - float(a["end"]))
                   for a, b in zip(words, words[1:]) if float(b["start"]) - float(a["end"]) > 0.35)
        out["words_per_minute"] = round(len(words) / (span / 60), 0) if span > 1 else None
        out["gap_share"] = round(gaps / span, 2) if span > 1 else None
        out["talking"] = spoken > 0.25 * length if length else False
    return out


def _hex(value) -> str:
    v = str(value or "").strip().lstrip("#").upper()
    return v if re.fullmatch(r"[0-9A-F]{6}", v) else ""


def read_look(raw: str) -> Dict:
    """The model's answer, kept only where it names something this app has."""
    from .vision import _parse_json_loose

    data = _parse_json_loose(raw)
    look: Dict = {}
    if data.get("captions") is False:
        look["captions"] = captions.OFF
    elif str(data.get("caption_style", "")).lower() in captions.PRESETS:
        look["captions"] = str(data["caption_style"]).lower()
    font = str(data.get("caption_font", "")).lower()
    if font in captions.FONTS:
        look["caption_font"] = font
    for field in ("caption_color", "caption_text_color"):
        if field in data:
            look[field] = _hex(data.get(field))
    pos = str(data.get("caption_position", "")).lower()
    if pos in captions.POSITIONS:
        look["caption_position"] = pos
    size = str(data.get("caption_size", "")).lower()
    if size in captions.SIZES:
        look["caption_size"] = size
    for field, key in (("emoji", "emoji"), ("title_on_screen", "title_on_screen"),
                       ("zooms", "punch_ins")):
        if isinstance(data.get(field), bool):
            look[key] = data[field]
    summary = re.sub(r"\s+", " ", str(data.get("summary") or "")).strip()[:200]
    return {"look": look, "summary": summary}


def match(path: str, llm_vision=None) -> Dict:
    """Watch `path` and return the settings that copy it.

    {"settings": {...edit fields...}, "clip_seconds": n, "measured": {...},
     "summary": "...", "looked": bool, "why_not": "..."}
    """
    from . import vision, words as words_mod

    length = _duration(path)
    if length <= 0:
        raise ValueError("That video could not be read.")
    print(f"[style] watching the example ({length:.0f}s)", flush=True)
    try:
        heard = words_mod.transcribe_words(path, None)
    except Exception:
        heard = []
    finally:
        words_mod.release()
    measured = measure(path, heard)
    settings: Dict = {}

    spc = measured.get("seconds_per_cut")
    if spc is not None:
        settings["punch_ins"] = spc <= FAST_CUT_SECONDS
    wpm, gaps = measured.get("words_per_minute"), measured.get("gap_share")
    if wpm is not None and gaps is not None:
        settings["cut_pauses"] = wpm >= TIGHT_WORDS_PER_MINUTE or gaps <= TIGHT_GAP_SHARE

    result: Dict = {"measured": measured, "looked": False, "why_not": "", "summary": ""}
    step = length / (FRAMES + 1)
    frames = [f for f in (vision.grab_frame(path, step * (i + 1), FRAME_SIDE)
                          for i in range(FRAMES)) if f]
    if llm_vision is None:
        from .local.llm import call_vision_llm as llm_vision
    if frames:
        fonts = " | ".join(f'"{k}"' for k in captions.FONTS) + ' | ""'
        parts: list = [_PROMPT.format(n=len(frames), fonts=fonts)]
        parts += [(f, "image/jpeg") for f in frames]
        try:
            read = read_look(llm_vision(parts))
            # What the eye saw wins over what the numbers guessed, except for
            # the pauses, which no still frame can show.
            settings.update(read["look"])
            result["summary"] = read["summary"]
            result["looked"] = True
        except Exception as e:  # noqa: BLE001 - the measurements still stand
            first = (str(e).strip().splitlines() or [e.__class__.__name__])[0][:160]
            result["why_not"] = first
            print(f"[style] could not look at the frames ({first}) - "
                  f"copying the pace and length only", flush=True)

    result["settings"] = settings
    result["clip_seconds"] = int(round(length)) if 8 <= length <= 180 else None
    if not result["summary"]:
        bits = [f"{length:.0f}s long"]
        if spc is not None:
            bits.append(f"a cut every {spc:.0f}s" if spc < length else "one shot")
        if wpm:
            bits.append(f"{wpm:.0f} words a minute")
        result["summary"] = ", ".join(bits)
    print(f"[style] {result['summary']} -> " + json.dumps(settings), flush=True)
    return result


def fetch(source: str, folder: str) -> str:
    """A local path for `source`: a file as it is, a link downloaded at 720p."""
    if os.path.isfile(source):
        return source
    from .local.downloader import download_youtube_local
    return download_youtube_local(source, fmt="720", out_dir=folder)
