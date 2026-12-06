"""A reaction from the creator's own library, at a clip's big moment.

Asked for in issue #21: a folder of the creator's memes, reaction images and
sounds, and ClipMint putting a fitting one into a clip. The hard half is
timing -- a meme a second late, or on a moment the model misread, makes a
clip worse -- so this does the small, checkable version first:

- The library is a folder with one subfolder per mood. The subfolder's name is
  the tag: reactions/funny/, reactions/scared/, reactions/hype/. Files are
  never moved or changed.
- Each clip gets at most one, on its loudest moment (the same peak the cold
  open and the boom use), picked from the tag whose words the clip's text
  matches best. A clip that matches no tag gets nothing rather than a guess.
- It is off by default. The player shows what each clip got, and it can be
  swapped for any other file in the library or taken off, which renders the
  clip again. A clip someone chose for is never re-picked.

Images (PNG, JPG, WebP, GIF) pop up over the picture for a moment; sounds play
under it. Like the music and sounds folders, the library belongs to the
channel profile.
"""
from __future__ import annotations

import re
import zlib
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from . import profiles
from .sound import AUDIO_EXTS

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif")
# How long an image stays up, and how much of the frame's width it takes.
IMAGE_SECONDS = 1.8
IMAGE_WIDTH = 0.42

# Made the first time the folder is opened, so it is obvious what goes where.
STARTER_TAGS = ("funny", "scared", "hype", "fail", "shock")

# Words that point at each common mood. A tag not listed here matches its
# own name ("rage/" matches "rage", "raging"), so any folder name works.
_MOODS: Dict[str, str] = {
    "funny": r"funn|laugh|lol|lmao|hilari|joke|comed|silly|goofy|ridiculous|absurd|troll|prank|meme",
    "scared": r"scar|fright|terrif|horror|creep|spook|jump ?scare|afraid|panic|nervous|tense",
    "hype": r"hype|insane|crazy|clutch|epic|amazing|lets go|let's go|incredible|massive|win|won|victor|goat|fire",
    "fail": r"fail|lost|lose|losing|died|death|dead|mistake|disaster|ruin|wrong|oops|messed up|choke",
    "shock": r"shock|surpris|unexpect|no way|what the|wtf|plot twist|twist|can't believe|cannot believe|wait what|stunn",
    "sad": r"sad|cry|crying|tears|heartbreak|emotional|miss|grief|tragic",
    "angry": r"angry|rage|raging|mad|furious|tilt|frustrat|annoy",
    "cringe": r"cringe|awkward|embarrass|yikes",
    "wholesome": r"wholesome|cute|sweet|heartwarm|kind",
}
_ALIASES = {"rage": "angry", "mad": "angry", "frustrated": "angry", "victory": "hype",
            "win": "hype", "wins": "hype", "defeat": "fail", "fails": "fail",
            "surprise": "shock", "surprised": "shock", "scary": "scared", "fear": "scared",
            "laugh": "funny", "lol": "funny", "memes": "funny", "suspense": "scared"}


def folder() -> Path:
    path = profiles.folder() / "reactions"
    fresh = not path.exists()
    path.mkdir(parents=True, exist_ok=True)
    if fresh:
        for tag in STARTER_TAGS:
            (path / tag).mkdir(exist_ok=True)
    return path


def kind_of(name: str) -> str:
    ext = Path(name).suffix.lower()
    if ext in IMAGE_EXTS:
        return "image"
    if ext in AUDIO_EXTS:
        return "sound"
    return ""


def library() -> Dict[str, List[str]]:
    """{tag: [file, as tag/name]} for every usable file, tags in name order."""
    root = folder()
    out: Dict[str, List[str]] = {}
    try:
        subs = sorted(p for p in root.iterdir() if p.is_dir())
    except OSError:
        return out
    for sub in subs:
        try:
            files = sorted(p.name for p in sub.iterdir()
                           if p.is_file() and kind_of(p.name) and p.stat().st_size > 0)
        except OSError:
            continue
        if files:
            out[sub.name] = [f"{sub.name}/{f}" for f in files]
    return out


def resolve(rel: str) -> Optional[Path]:
    """The file a stored name points at, if it is still in the library.

    Only a "tag/file" inside the library folder: the name comes from the page,
    so anything that would step outside it is refused.
    """
    rel = str(rel or "").replace("\\", "/").strip()
    parts = rel.split("/")
    if len(parts) != 2 or any(not p or p in (".", "..") for p in parts) or not kind_of(rel):
        return None
    root = folder().resolve()
    path = (root / parts[0] / parts[1]).resolve()
    if path.parent.parent != root or not path.is_file():
        return None
    return path


def _pattern(tag: str) -> str:
    t = tag.lower().strip()
    mood = _MOODS.get(t) or _MOODS.get(_ALIASES.get(t, ""))
    if mood:
        return mood
    words = [re.escape(w) for w in re.findall(r"[a-z0-9]+", t.replace("_", " ").replace("-", " "))]
    return "|".join(w for w in words if len(w) >= 3)


def clip_text(highlight: Dict, words: Iterable[Dict] = ()) -> str:
    """What a clip is about, as plain lower-case text: what it was ranked for
    and, when the edit listened to it, what is said in it."""
    seo = highlight.get("seo") or {}
    bits = [highlight.get(k) for k in ("title", "hook_sentence", "first_line", "virality_reason")]
    bits += [seo.get("title"), seo.get("hook_text")]
    bits += [str(w.get("word", "")) for w in words]
    return " ".join(str(b) for b in bits if b).lower()


def suggest(highlight: Dict, words: Iterable[Dict] = ()) -> Optional[str]:
    """The best-fitting file for a clip, or None when nothing fits.

    The tag whose words turn up most in the clip's text wins; within it, the
    file is chosen from the clip's place in the video, so the same clip gets
    the same one when it is rendered again and neighbours mostly differ.
    """
    lib = library()
    if not lib:
        return None
    text = clip_text(highlight, words)
    best, hits = None, 0
    for tag in lib:
        pat = _pattern(tag)
        if not pat:
            continue
        n = len(re.findall(rf"\b(?:{pat})", text))
        if n > hits:
            best, hits = tag, n
    if best is None:
        return None
    files = lib[best]
    seed = f"{highlight.get('start_time')}-{highlight.get('end_time')}"
    return files[zlib.crc32(seed.encode()) % len(files)]


def pick(highlight: Dict, words: Iterable[Dict], wanted: bool) -> Optional[str]:
    """The clip's reaction: the one chosen for it, else a suggestion if the run
    asked for them. An empty string on the clip means someone took it off."""
    chosen = highlight.get("reaction")
    if chosen == "":
        return None
    if chosen:
        if resolve(chosen) is not None:
            return chosen
    if not wanted:
        return None
    return suggest(highlight, words)
