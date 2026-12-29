"""The edit a person would make after the cut: captions, jump cuts, punch-ins.

A rendered clip is a correct span of the source. What the short-form tools add
on top is editing -- the dead air taken out, a zoom on the line that matters,
captions, the odd emoji or cutaway -- and that is what this does, to every
clip, in one extra encode:

  1. Listen to the clip for word timings (words.py).
  2. Plan the cuts: pauses between words that are actually quiet, and filler
     words ("um", "uh"). A pause with something audible in it -- a laugh, an
     explosion in the game -- is not dead air and is left alone, and so is the
     quiet run-up to the clip's loudest moment, which is a build, not a gap.
  3. Move every word onto the new, shorter timeline.
  4. Plan punch-ins on emphasis (a trigger phrase, an exclamation, a word
     said louder than the rest), emoji on words that name a feeling or a
     thing, and B-roll where the model found something concrete.
  5. Build one ffmpeg filtergraph that does all of it, captions last, so the
     words sit on top of everything else.

Each step is optional and each one degrades on its own: no Whisper means no
captions and no cuts, but punch-ins from the audio alone would still be too
blind to trust, so they go too. Nothing here may fail a clip -- polish() hands
back the clip it was given if anything goes wrong.
"""
from __future__ import annotations

import os
import re
import shutil
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from . import accel, captions, framing, proc, reactions, sound
from .bundled import asset_dir

Span = Tuple[float, float]

# Filler words cut out of the audio when pauses are cut. Only sounds that are
# never a word in their own right: "like" and "you know" are fillers half the
# time and meaning the other half, and cutting meaning is worse than leaving
# a filler in.
FILLERS = {"um", "umm", "uh", "uhh", "uhm", "erm", "er", "hmm", "hm", "mm", "mmm",
           "ah", "ahh", "eh"}

# A pause longer than this is dead air. Talking videos run tighter than
# streams, where a beat of silence is usually the streamer watching the game.
_GAP = {"stream": 0.9}
_GAP_DEFAULT = 0.55
# How much of a cut pause is kept either side, so speech still breathes.
_PAD = {"stream": 0.16}
_PAD_DEFAULT = 0.1
_LEAD_KEEP = 0.12       # before the first word
_TAIL_KEEP = 0.45       # after the last word -- room for the reaction
_MIN_CUT = 0.15         # a shorter cut is a stutter, not an edit
_MIN_KEEP = 0.2
_MAX_SEGMENTS = 40
# A pause is quiet when nothing in it is louder than this share of speech.
_QUIET_SHARE = 0.3
# The loudness envelope comes in quarter-second windows, so a pause is only
# listened to from one window in from each edge -- otherwise the window it
# starts in still holds the end of the word before it.
_EDGE = 0.26
# The quiet before the clip's peak is a build-up, not a gap.
_PROTECT_BEFORE_PEAK, _PROTECT_AFTER_PEAK = 3.0, 0.5

# Punch-ins.
_PUNCH_ZOOM = 1.14
_JUMP_ZOOM = 1.06       # alternating zoom that hides a jump cut on a face
_PUNCH_MIN, _PUNCH_MAX = 0.9, 1.8
_PUNCH_SPACING = 3.5

# Emoji.
_EMOJI_SECONDS = 1.1
_EMOJI_SPACING = 3.0

EMOJI_WORDS: Dict[str, Tuple[str, ...]] = {
    "laugh": ("laugh", "laughing", "laughed", "hilarious", "funny", "lol", "lmao",
              "haha", "hahaha", "joke", "joking"),
    "fire": ("fire", "lit", "insane", "flames", "heat"),
    "mindblown": ("crazy", "unbelievable", "mindblowing", "wild", "shocking", "shocked"),
    "scream": ("scary", "scared", "terrifying", "terrified", "horror", "afraid",
               "creepy", "jumpscare"),
    "money": ("money", "cash", "rich", "dollars", "dollar", "paid", "million",
              "millions", "billion", "expensive", "price", "salary", "profit"),
    "heart": ("love", "loved", "lovely", "heart", "adore"),
    "skull": ("dead", "died", "dying", "killed", "rip"),
    "trophy": ("win", "won", "winner", "winning", "champion", "victory", "clutch"),
    "bulb": ("idea", "tip", "trick", "secret", "hack", "lesson", "realised", "realized"),
    "warning": ("mistake", "mistakes", "warning", "careful", "danger", "dangerous", "avoid"),
    "rocket": ("launch", "launched", "skyrocket", "viral", "rocket"),
    "angry": ("angry", "mad", "rage", "furious", "hate", "annoying"),
    "cry": ("sad", "cry", "crying", "cried", "tears", "heartbroken"),
    "hundred": ("exactly", "facts", "perfect", "hundred", "percent"),
    "game": ("gaming", "gamer", "controller"),
    "food": ("food", "pizza", "eat", "eating", "hungry", "delicious", "burger"),
    "party": ("party", "celebrate", "birthday", "congrats", "congratulations"),
    "flushed": ("awkward", "embarrassing", "embarrassed", "cringe"),
    "eyes": ("sus", "suspicious", "secretly", "staring"),
    "thinking": ("wonder", "curious", "confused", "question"),
    "check": ("correct", "success", "solved"),
    "cross": ("wrong", "fail", "failed", "failure", "nope"),
    "cool": ("cool", "chill", "smooth"),
    "pray": ("please", "pray", "grateful", "blessed", "thankful"),
    "muscle": ("strong", "strength", "gym", "workout", "powerful"),
    "goat": ("goat", "legend", "legendary", "greatest"),
    "brain": ("smart", "genius", "brain", "clever", "intelligent"),
    "alarm": ("late", "deadline", "hurry"),
    "chart": ("grow", "growing", "growth", "increase", "subscribers", "followers"),
}
EMOJI_PHRASES = {
    ("no", "way"): "mindblown", ("what", "the"): "mindblown",
    ("oh", "my", "god"): "scream", ("oh", "no"): "scream",
    ("let's", "go"): "trophy", ("i'm", "dead"): "skull",
}
_EMOJI_OF = {w: name for name, ws in EMOJI_WORDS.items() for w in ws}


@dataclass
class Options:
    captions: str = captions.OFF
    # Over the caption style: its face, colours and place (captions.look).
    caption_font: str = ""
    caption_color: str = ""
    caption_text_color: str = ""
    caption_position: str = "auto"
    caption_size: str = "m"
    # The dark box behind the hook line, the title and the Clean style.
    caption_box: bool = True
    cut_pauses: bool = False
    punch_ins: bool = False
    emoji: bool = False
    broll: bool = False
    layout: str = "stacked"
    aspect_ratio: str = "9:16"
    cam_panel_fraction: float = 0.42
    kind: str = "other"
    # The channel's logo (brand.py), and the corner it goes in. None for none.
    logo: Optional[str] = None
    logo_corner: str = "top-right"
    # Whether a cold open goes on the front afterwards (hook_open), so the
    # hook line can be put where the replayed slice will carry it.
    hook_replay: bool = False
    # The clip's title across the top for the whole clip, in place of the
    # hook line for its first seconds. Asked for by a tester who wanted "a
    # sort of title at the front" and found no way to say so.
    title_on_screen: bool = False
    # The hook line over the first seconds; off leaves the captions alone.
    hook_line: bool = True
    # A track from the music folder under the clip, and how loud (sound.py).
    music: bool = False
    music_level: str = "medium"
    # The voice lifted over the game: "off", "some" or "lots" (sound.py).
    voice_boost: str = "off"
    # Zooms toward the on-screen action (action.py), on gameplay alone.
    action_zooms: bool = False
    # Whoosh, pop and boom on the edit's beats, and the creator's own sounds
    # when their names are said.
    sfx: bool = False
    # One image or sound from the creator's reaction library on the clip's
    # big moment (reactions.py).
    reactions: bool = False

    @property
    def needs_words(self) -> bool:
        """Whether anything asked for depends on what is said."""
        return (self.captions != captions.OFF or self.cut_pauses or self.punch_ins
                or self.emoji or self.broll or self.sfx or self.voice_boost != "off")

    @property
    def anything(self) -> bool:
        return (self.needs_words or bool(self.logo) or self.title_on_screen
                or self.music or self.reactions or self.action_zooms)


def options_from_spec(spec, kind: Optional[str] = None) -> Options:
    """The edit a LayoutSpec asks for, for a video of `kind`."""
    from . import brand
    from . import broll as broll_mod

    k = (kind or getattr(spec, "content_kind", "") or "other").lower()
    logo = brand.logo_path() if getattr(spec, "logo", False) else None
    wants_broll = bool(getattr(spec, "broll", False))
    if wants_broll and not broll_mod.available():
        # Said once, here, rather than after every clip has been listened to
        # for nothing.
        print("[broll] skipped - add a free Pexels or Pixabay key in Settings "
              "to use B-roll", flush=True)
        wants_broll = False
    wants_music = bool(getattr(spec, "music", False))
    if wants_music and not sound.tracks():
        print(f"[music] skipped - the music folder is empty. Put tracks you have the "
              f"rights to in {sound.music_folder()}", flush=True)
        wants_music = False
    wants_reactions = bool(getattr(spec, "reactions", False))
    if wants_reactions and not reactions.library():
        print(f"[reaction] skipped - the reactions folder is empty. Put images or sounds "
              f"in a subfolder per mood (funny, scared, hype...) in {reactions.folder()}",
              flush=True)
        wants_reactions = False
    return Options(
        captions=captions.normalise(getattr(spec, "captions", captions.OFF)),
        caption_font=captions.normalise_font(getattr(spec, "caption_font", "")),
        caption_color=captions.normalise_colour(getattr(spec, "caption_color", "")),
        caption_text_color=captions.normalise_colour(getattr(spec, "caption_text_color", "")),
        caption_position=captions.normalise_position(getattr(spec, "caption_position", "auto")),
        caption_size=captions.normalise_size(getattr(spec, "caption_size", "m")),
        caption_box=bool(getattr(spec, "caption_box", True)),
        cut_pauses=bool(getattr(spec, "cut_pauses", False)),
        punch_ins=bool(getattr(spec, "punch_ins", False)),
        emoji=bool(getattr(spec, "emoji", False)),
        # Never over gameplay: on a stream the game is the picture.
        broll=wants_broll and k != "stream",
        layout=getattr(spec, "layout", "stacked"),
        aspect_ratio=getattr(spec, "aspect_ratio", "9:16"),
        cam_panel_fraction=float(getattr(spec, "cam_panel_fraction", 0.42)),
        kind=k,
        logo=str(logo) if logo else None,
        logo_corner=brand.corner(),
        hook_replay=bool(getattr(spec, "hook_replay", False)),
        title_on_screen=bool(getattr(spec, "title_on_screen", False)),
        hook_line=bool(getattr(spec, "hook_line", True)),
        music=wants_music,
        music_level=sound.normalise_level(getattr(spec, "music_level", "medium")),
        voice_boost=sound.normalise_voice_boost(getattr(spec, "voice_boost", "off")),
        # A zoom would push a webcam panel or a followed face out of frame.
        action_zooms=(bool(getattr(spec, "action_zooms", False))
                      and getattr(spec, "layout", "stacked") == "center"),
        sfx=bool(getattr(spec, "sfx", False)),
        reactions=wants_reactions,
    )


@dataclass
class Plan:
    """Everything decided about one clip before anything is encoded."""
    path: str
    duration: float
    width: int
    height: int
    has_audio: bool
    words: List[Dict] = field(default_factory=list)          # on the new timeline
    # What the captions say, on the new timeline. The same as `words` unless
    # someone corrected the text (captions.retime), in which case the cuts
    # and punch-ins still follow what was heard and only the captions change.
    caption_words: List[Dict] = field(default_factory=list)
    # What Whisper heard, on the clip's own uncut timeline -- kept on the clip
    # so a caption fix re-renders from the same words without listening again.
    heard: List[Dict] = field(default_factory=list)
    keeps: List[Span] = field(default_factory=list)
    zooms: List[Tuple[float, float, float]] = field(default_factory=list)
    emoji: List[Tuple[float, float, str]] = field(default_factory=list)
    broll: List[Dict] = field(default_factory=list)
    # The clip's on-screen hook line, and where its loudest moment lands on
    # the new timeline -- which is where a cold open will replay from.
    hook: str = ""
    peak: Optional[float] = None
    # The reaction from the library: its "tag/file" name, the file, and when
    # it lands on the new timeline.
    reaction: Optional[str] = None
    reaction_path: Optional[str] = None
    reaction_at: float = 0.0
    # Whether `hook` is the clip's title, kept up for the whole clip, rather
    # than the hook line for its first seconds.
    hook_is_title: bool = False
    # Where someone moved the captions to, as a fraction of the frame's
    # height (framing.caption_y), or None for the layout's own place.
    caption_y: Optional[float] = None
    # The music under the clip (a path), and the effects: (seconds, name).
    music: Optional[str] = None
    effects: List[Tuple[float, str]] = field(default_factory=list)
    # Text boxes of the creator's own (captions.normalise_layers).
    text_layers: List[Dict] = field(default_factory=list)
    # Zooms placed by hand (normalise_zooms), and the clip's frame rate.
    manual_zooms: List[Dict] = field(default_factory=list)
    fps: float = 30.0
    # How many of manual_zooms were found from the action rather than placed.
    action_found: int = 0

    def caption_height(self, opts: "Options") -> float:
        """Where the middle of the caption goes, as a fraction of the height."""
        if self.caption_y is not None:
            return self.caption_y
        return captions.caption_y(opts.layout, opts.aspect_ratio, opts.cam_panel_fraction,
                                  opts.caption_position)

    @property
    def new_duration(self) -> float:
        return sum(b - a for a, b in self.keeps) if self.keeps else self.duration

    @property
    def cut(self) -> bool:
        return bool(self.keeps) and not (
            len(self.keeps) == 1 and self.keeps[0][0] <= 0.001
            and self.keeps[0][1] >= self.duration - 0.001)


# --- probing ----------------------------------------------------------------

def _probe(path: str) -> Tuple[float, int, int, bool]:
    out = proc.run_checked(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,width,height,avg_frame_rate", "-of", "json", path],
        what="ffprobe (clip for editing)", capture_stdout=True,
    ).stdout
    import json
    data = json.loads(out or "{}")
    duration = float((data.get("format") or {}).get("duration") or 0)
    width = height = 0
    has_audio = False
    for s in data.get("streams") or []:
        if s.get("codec_type") == "video" and not width:
            width, height = int(s.get("width") or 0), int(s.get("height") or 0)
            _FPS[path] = _rate(s.get("avg_frame_rate"))
        elif s.get("codec_type") == "audio":
            has_audio = True
    return duration, width, height, has_audio


# Frame rate by clip path, kept by _probe for the zooms that need it, so the
# probe's return shape stays what its callers expect.
_FPS: Dict[str, float] = {}


def _rate(value) -> float:
    try:
        a, _, b = str(value or "").partition("/")
        fps = float(a) / float(b or 1)
    except (TypeError, ValueError, ZeroDivisionError):
        return 30.0
    return fps if 5 <= fps <= 240 else 30.0


def _norm(word: str) -> str:
    return re.sub(r"[^\w']+", "", str(word or "").lower())


# --- cutting ----------------------------------------------------------------

def _speech_level(words: List[Dict], track) -> float:
    if not track:
        return 0.0
    levels = sorted(track.peak(float(w["start"]), float(w["end"])) for w in words)
    return levels[len(levels) // 2] if levels else 0.0


def plan_cuts(words: List[Dict], duration: float, track=None, kind: str = "other",
              protect: Optional[Span] = None, floor: float = 0.0) -> List[Span]:
    """The spans of the clip to keep, in order. [(0, duration)] means no cut.

    `track` is the clip's own loudness envelope (signals.AudioTrack). Without
    one, a pause cannot be heard to be empty; on a stream that means nothing
    is cut, because the pauses there are usually full of game.
    """
    whole = [(0.0, duration)]
    if not words or duration <= 0:
        return whole

    gap_limit = _GAP.get(kind, _GAP_DEFAULT)
    pad = _PAD.get(kind, _PAD_DEFAULT)
    level = _speech_level(words, track)
    threshold = level * _QUIET_SHARE

    def quiet(a: float, b: float) -> bool:
        """Is nothing audible between two moments that bound a pause?"""
        if not track or level <= 0:
            return kind != "stream"
        a, b = a + _EDGE, b - _EDGE
        if b <= a:
            # Too short to hear inside without touching the words. Listen to
            # the one window in the middle; if that still holds speech, the
            # pause stays -- a missed cut costs less than a clipped word.
            a = b = (a + b) / 2
            return track.peak(a, a + 0.001) <= threshold
        return track.peak(a, b) <= threshold

    cuts: List[Span] = []
    first = float(words[0]["start"])
    if first > _LEAD_KEEP + _MIN_CUT and quiet(-_EDGE, first):
        cuts.append((0.0, first - _LEAD_KEEP))

    for prev, nxt in zip(words, words[1:]):
        a, b = float(prev["end"]), float(nxt["start"])
        if b - a > gap_limit and quiet(a, b):
            cuts.append((a + pad, b - pad))

    for w in words:
        if _norm(w.get("word")) in FILLERS:
            cuts.append((max(0.0, float(w["start"]) - 0.02),
                         min(duration, float(w["end"]) + 0.02)))

    last = float(words[-1]["end"])
    if duration - last > _TAIL_KEEP + _MIN_CUT and quiet(last, duration + _EDGE):
        cuts.append((last + _TAIL_KEEP, duration))

    if protect:
        pa, pb = protect
        cuts = [(a, b) for a, b in cuts if b <= pa or a >= pb]

    cuts = _merge([(max(0.0, a), min(duration, b)) for a, b in cuts if b - a >= _MIN_CUT])
    if not cuts:
        return whole

    keeps = _complement(cuts, duration)
    # A sliver of clip between two cuts is a flash frame unless a word is in it.
    spoken = [(float(w["start"]), float(w["end"])) for w in words
              if _norm(w.get("word")) not in FILLERS]
    keeps = [(a, b) for a, b in keeps
             if b - a >= _MIN_KEEP or any(s < b and e > a for s, e in spoken)]
    # Too many pieces makes a filtergraph nobody should have to run. Put the
    # smallest cuts back until it fits.
    while len(keeps) > _MAX_SEGMENTS:
        gaps = [(keeps[i + 1][0] - keeps[i][1], i) for i in range(len(keeps) - 1)]
        _, i = min(gaps)
        keeps[i:i + 2] = [(keeps[i][0], keeps[i + 1][1])]
    return _keep_at_least(keeps, duration, floor) or whole


def _keep_at_least(keeps: List[Span], duration: float, floor: float) -> List[Span]:
    """Put the smallest cuts back until the clip is at least `floor` long.

    Ranking makes a clip as long as was asked for; cutting its pauses then
    takes seconds back out. A tester who asked for clips over a minute got
    every one under it. The biggest pauses are the ones worth losing, so the
    smallest cuts are the first to go back in.
    """
    keeps = list(keeps)
    floor = min(floor, duration)
    while keeps and sum(b - a for a, b in keeps) < floor - 0.01:
        gaps = [(keeps[i + 1][0] - keeps[i][1], i) for i in range(len(keeps) - 1)]
        if keeps[0][0] > 0:
            gaps.append((keeps[0][0], -1))
        if keeps[-1][1] < duration:
            gaps.append((duration - keeps[-1][1], len(keeps)))
        if not gaps:
            break
        _, i = min(gaps)
        if i == -1:
            keeps[0] = (0.0, keeps[0][1])
        elif i == len(keeps):
            keeps[-1] = (keeps[-1][0], duration)
        else:
            keeps[i:i + 2] = [(keeps[i][0], keeps[i + 1][1])]
    return keeps


def _merge(spans: List[Span]) -> List[Span]:
    out: List[Span] = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1] + 0.01:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _complement(cuts: List[Span], duration: float) -> List[Span]:
    keeps, at = [], 0.0
    for a, b in cuts:
        if a > at:
            keeps.append((at, a))
        at = max(at, b)
    if at < duration:
        keeps.append((at, duration))
    return [(round(a, 3), round(b, 3)) for a, b in keeps if b - a > 0.001]


def remap(t: float, keeps: List[Span]) -> float:
    """A time on the uncut clip, on the cut one. Inside a cut, the next kept frame."""
    done = 0.0
    for a, b in keeps:
        if t < a:
            return done
        if t <= b:
            return done + (t - a)
        done += b - a
    return done


def remap_words(words: List[Dict], keeps: List[Span]) -> List[Dict]:
    out = []
    for w in words:
        s, e = remap(float(w["start"]), keeps), remap(float(w["end"]), keeps)
        if e - s < 0.03:
            continue                  # it was cut
        out.append({**w, "start": round(s, 3), "end": round(e, 3)})
    return out


# --- zooms placed by hand -----------------------------------------------------
#
# The automatic punch-ins follow what is said, which on gameplay with nobody
# talking is nothing (issue #43). These are the creator's own: a window of
# seconds, how far in, and the point to zoom toward, eased in and out.

ZOOM_LEVELS = (1.25, 1.5, 2.0)
ZOOMS_MAX = 12
_ZOOM_EASE = 0.3


def normalise_zooms(zooms) -> List[Dict]:
    """The hand-placed zooms worth doing, cleaned up and in order.

    `start` and `end` are seconds on the clip's edited timeline, `level` one of
    ZOOM_LEVELS, and `x`, `y` the point zoomed toward as fractions of the frame.
    Overlapping windows keep the earlier one.
    """
    out: List[Dict] = []
    if not isinstance(zooms, list):
        return out

    def num(v, low, high, default):
        try:
            f = float(v)
        except (TypeError, ValueError):
            return default
        return default if f != f else max(low, min(high, f))

    for raw in zooms:
        if not isinstance(raw, dict):
            continue
        start = num(raw.get("start"), 0.0, 36000.0, -1.0)
        end = num(raw.get("end"), 0.0, 36000.0, -1.0)
        if start < 0 or end - start < 0.4:
            continue
        level = num(raw.get("level"), 1.0, 3.0, 1.5)
        level = min(ZOOM_LEVELS, key=lambda z: abs(z - level))
        out.append({"start": round(start, 2), "end": round(end, 2), "level": level,
                    "x": round(num(raw.get("x"), 0.0, 1.0, 0.5), 4),
                    "y": round(num(raw.get("y"), 0.0, 1.0, 0.5), 4)})
    out.sort(key=lambda z: z["start"])
    kept: List[Dict] = []
    for z in out:
        if kept and z["start"] < kept[-1]["end"]:
            continue
        kept.append(z)
    return kept[:ZOOMS_MAX]


def _zoom_chain(z: Dict, W: int, H: int, fps: float) -> str:
    """A zoompan over one window, its timestamps put back where it sits."""
    a, b = z["start"], z["end"]
    frames = max(2, int(round((b - a) * fps)))
    ramp = max(1, int(round(min(_ZOOM_EASE, (b - a) / 3) * fps)))
    p = f"min(min(on/{ramp},({frames - 1}-on)/{ramp}),1)"
    ease = f"({p})*({p})*(3-2*({p}))"
    zoom = f"1+{z['level'] - 1:.3f}*{ease}"
    return (f"trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS,"
            f"zoompan=z='{zoom}':x='(iw-iw/zoom)*{z['x']:.4f}':"
            f"y='(ih-ih/zoom)*{z['y']:.4f}':d=1:s={W}x{H}:fps={fps:.3f},"
            f"setsar=1,setpts=PTS+{a:.3f}/TB")


# --- punch-ins ----------------------------------------------------------------

def _anchor(layout: str, cam_panel_fraction: float) -> Tuple[float, float]:
    """The point a punch-in zooms toward, as fractions of the frame."""
    if layout == "stacked":
        return 0.5, max(0.1, min(0.9, cam_panel_fraction / 2))   # the face panel
    if layout == "facetrack":
        return 0.5, 0.42                                          # where a face sits
    return 0.5, 0.5


def plan_punch_ins(words: List[Dict], duration: float, keeps: List[Span],
                   layout: str) -> List[Tuple[float, float, float]]:
    """(start, end, zoom) windows on the new timeline."""
    from .signals import TRIGGER_PHRASES

    if not words:
        return []
    norm = [_norm(w.get("word")) for w in words]
    loud = sorted(float(w.get("loud") or 0) for w in words)
    loud_bar = loud[int(len(loud) * 0.9)] if loud else 0.0

    scored: List[Tuple[float, int]] = []
    for i, w in enumerate(words):
        score = 0.0
        for phrase, weight in TRIGGER_PHRASES.items():
            parts = phrase.split()
            if norm[i:i + len(parts)] == [_norm(p) for p in parts]:
                score = max(score, float(weight))
        if "!" in str(w.get("word", "")):
            score = max(score, 0.6)
        if loud_bar > 0 and float(w.get("loud") or 0) >= loud_bar:
            score = max(score, 0.5)
        if score:
            scored.append((score, i))

    budget = max(1, int(duration // 8))
    chosen: List[Tuple[float, float, float]] = []
    for score, i in sorted(scored, reverse=True):
        start = max(0.0, float(words[i]["start"]) - 0.04)
        end = start + _PUNCH_MAX
        # End on the sentence, not in the middle of the next one.
        for j in range(i + 1, len(words)):
            if float(words[j]["start"]) - float(words[j - 1]["end"]) > 0.35 \
                    or re.search(r"[.!?]$", str(words[j - 1].get("word", ""))):
                end = min(end, float(words[j - 1]["end"]) + 0.15)
                break
        end = min(max(end, start + _PUNCH_MIN), duration)
        if end - start < 0.5:
            continue
        if any(abs(start - a) < _PUNCH_SPACING or (start < b and end > a)
               for a, b, _ in chosen):
            continue
        chosen.append((round(start, 3), round(end, 3), _PUNCH_ZOOM))
        if len(chosen) >= budget:
            break

    # On a face, a jump cut reads as a stumble unless the framing changes with
    # it -- which is why editors alternate between two zooms across cuts.
    if layout == "facetrack" and len(keeps) > 1:
        at = 0.0
        for n, (a, b) in enumerate(keeps):
            seg = b - a
            if n % 2 == 1 and seg >= 0.6:
                chosen.append((round(at, 3), round(at + seg, 3), _JUMP_ZOOM))
            at += seg
    return sorted(chosen)


# --- emoji ------------------------------------------------------------------

def plan_emoji(words: List[Dict], duration: float) -> List[Tuple[float, float, str]]:
    """(start, seconds, name) for each emoji pop."""
    folder = asset_dir("emoji")
    if folder is None or not words:
        return []
    norm = [_norm(w.get("word")) for w in words]
    hits: List[Tuple[float, float, str]] = []
    for i, w in enumerate(words):
        name, strength = None, 0.0
        for phrase, emo in EMOJI_PHRASES.items():
            if tuple(norm[i:i + len(phrase)]) == phrase:
                name, strength = emo, 1.0
                break
        if name is None and norm[i] in _EMOJI_OF:
            name, strength = _EMOJI_OF[norm[i]], 0.7
        if name is None or not (folder / f"{name}.png").exists():
            continue
        if "!" in str(w.get("word", "")):
            strength += 0.2
        hits.append((strength, float(w["start"]), name))

    budget = min(5, 1 + int(duration // 8))
    chosen: List[Tuple[float, float, str]] = []
    for strength, at, name in sorted(hits, key=lambda h: (-h[0], h[1])):
        if at > duration - 0.5:
            continue
        if any(abs(at - t) < _EMOJI_SPACING for t, _, _ in chosen):
            continue
        # The same face twice in one clip reads as a glitch, not a reaction.
        if any(n == name for _, _, n in chosen):
            continue
        chosen.append((round(at, 3), min(_EMOJI_SECONDS, duration - at), name))
        if len(chosen) >= budget:
            break
    return sorted(chosen)


# --- planning ---------------------------------------------------------------

def analyse(path: str, highlight: Dict, opts: Options,
            language: Optional[str] = None,
            llm_fn: Optional[Callable[[str], str]] = None) -> Optional[Plan]:
    """Listen to a rendered clip and decide its edit. None if there is none."""
    from . import words as words_mod
    from .hinglish import words_to_hinglish
    from .signals import analyse_audio

    try:
        duration, width, height, has_audio = _probe(path)
    except Exception as e:  # noqa: BLE001
        print(f"[edit] could not read {os.path.basename(path)} ({e})", flush=True)
        return None
    if duration <= 0 or not width or not height:
        return None

    plan = Plan(path=path, duration=duration, width=width, height=height,
                has_audio=has_audio, keeps=[(0.0, duration)],
                caption_y=framing.caption_y(highlight.get("caption_y")))

    given = highlight.get("heard_words")
    if not opts.needs_words:
        spoken = []
    elif isinstance(given, list) and given:
        spoken = [dict(w) for w in given]
    else:
        spoken = words_mod.transcribe_words(path, language) if has_audio else []
    # Hindi comes back from Whisper in Devanagari; captions for it are read
    # in Hinglish. Words saved by an older version are rewritten the same way.
    spoken = words_to_hinglish(spoken, llm_fn)
    plan.heard = [{"start": w["start"], "end": w["end"], "word": w["word"]} for w in spoken]
    fixed = highlight.get("caption_words")
    shown = (words_to_hinglish([dict(w) for w in fixed], llm_fn)
             if isinstance(fixed, list) and fixed else spoken)
    track = analyse_audio(path, duration) if has_audio and (
        opts.cut_pauses or opts.punch_ins) else None
    if track:
        for w in spoken:
            w["loud"] = track.peak(float(w["start"]), float(w["end"]))

    if opts.cut_pauses and spoken:
        protect = None
        peak = highlight.get("hook_peak")
        start = highlight.get("start_time")
        if peak is not None and start is not None:
            at = float(peak) - float(start)
            if 0 <= at <= duration:
                protect = (at - _PROTECT_BEFORE_PEAK, at + _PROTECT_AFTER_PEAK)
        # The length typed into the prompt, not the cut's target with the
        # cold open's room taken off: the cold open is not always added, and
        # when it is, a clip a little over the floor is no one's complaint.
        asked = highlight.get("duration_asked") or []
        floor = float(asked[0]) if asked else 0.0
        plan.keeps = plan_cuts(spoken, duration, track, opts.kind, protect, floor)

    plan.words = remap_words(spoken, plan.keeps) if plan.cut else spoken
    plan.caption_words = remap_words(shown, plan.keeps) if plan.cut else shown
    if opts.captions != captions.OFF or opts.title_on_screen:
        seo = highlight.get("seo") or {}
        # The hook line rides with the captions; a title asked for by name is
        # shown even with captions off.
        plan.hook = str(seo.get("hook_text") or "").strip() if opts.captions != captions.OFF and opts.hook_line else ""
        # The same words twice on one screen read as a mistake: testers called
        # it "two captions". Words a person typed are theirs to repeat.
        if plan.hook and not seo.get("edited") and captions.repeats_opening(
                plan.hook, plan.caption_words):
            print(f"[edit] no hook line on this clip - \"{plan.hook}\" is what the "
                  f"captions already say", flush=True)
            plan.hook = ""
        if opts.title_on_screen:
            # Hashtags belong in the description, not burned into the picture.
            title = re.sub(r"\s+", " ", re.sub(r"#\w+", "", str(
                seo.get("title") or highlight.get("title") or ""))).strip(" |-")
            if title:
                plan.hook, plan.hook_is_title = title, True
        peak, start = highlight.get("hook_peak"), highlight.get("start_time")
        if peak is not None and start is not None:
            at = float(peak) - float(start)
            if 0 <= at <= duration:
                plan.peak = remap(at, plan.keeps) if plan.cut else at
    _apply_overlay(plan, highlight, opts)
    plan.text_layers = captions.normalise_layers(highlight.get("text_layers"))
    new_duration = plan.new_duration
    plan.fps = _FPS.get(path, 30.0)
    plan.manual_zooms = [dict(z, end=min(z["end"], new_duration))
                         for z in normalise_zooms(highlight.get("zooms"))
                         if z["start"] < new_duration - 0.4]
    # Zooms toward the action, unless the creator has set the clip's zooms
    # (an empty list there means they took them all off on purpose).
    if opts.action_zooms and highlight.get("zooms") is None:
        from . import action
        found = []
        for z in action.find(path):
            a = remap(z["start"], plan.keeps) if plan.cut else z["start"]
            b = remap(z["end"], plan.keeps) if plan.cut else z["end"]
            if b - a >= 0.8:
                found.append(dict(z, start=a, end=min(b, new_duration)))
        plan.manual_zooms = normalise_zooms(found)
        plan.action_found = len(plan.manual_zooms)
    if opts.punch_ins and plan.words:
        plan.zooms = plan_punch_ins(plan.words, new_duration, plan.keeps, opts.layout)
        # A zoom placed by hand wins over an automatic one at the same time.
        plan.zooms = [(a, b, z) for a, b, z in plan.zooms
                      if not any(a < m["end"] and b > m["start"] for m in plan.manual_zooms)]
    if opts.emoji and plan.words:
        plan.emoji = plan_emoji(plan.words, new_duration)
    if opts.music:
        track = sound.pick_track(highlight)
        plan.music = str(track) if track else None
    peak = plan.peak
    if peak is None:
        hp, start = highlight.get("hook_peak"), highlight.get("start_time")
        if hp is not None and start is not None and 0 <= float(hp) - float(start) <= duration:
            at = float(hp) - float(start)
            peak = remap(at, plan.keeps) if plan.cut else at
    if opts.sfx:
        plan.effects = sound.plan_effects(plan.words, plan.zooms, _PUNCH_ZOOM, plan.emoji,
                                          peak, new_duration, builtin=True)
    _plan_reaction(plan, highlight, opts, peak, new_duration)
    return plan


def _plan_reaction(plan: "Plan", highlight: Dict, opts: Options, peak: Optional[float],
                   length: float) -> None:
    """Put the clip's reaction on its big moment (reactions.py)."""
    rel = reactions.pick(highlight, plan.words, opts.reactions)
    path = reactions.resolve(rel) if rel else None
    if path is None or length < 2.0:
        return
    # On the peak when there is one; a third of the way in when there is not,
    # where a clip has usually set up whatever it is reacting to.
    at = peak if peak is not None and peak >= 0.5 else length / 3
    at = round(max(0.3, min(at, length - 1.0)), 3)
    plan.reaction, plan.reaction_path, plan.reaction_at = rel, str(path), at
    if reactions.kind_of(rel) == "sound":
        # It takes the moment: any planned effect too close to it gives way.
        plan.effects = sorted([e for e in plan.effects if abs(e[0] - at) >= sound.MIN_GAP]
                              + [(at, str(path))])


OVERLAY_MODES = ("hook", "title", "off")


def overlay_text(text) -> str:
    """Text someone typed to burn over a clip, made safe to put on screen."""
    return re.sub(r"\s+", " ", str(text or "")).strip()[:captions.TITLE_CHARS]


def _apply_overlay(plan: "Plan", highlight: Dict, opts: Options) -> None:
    """Put the words someone wrote for this clip on screen, over the run's own.

    The hook line and the title are written by the model, and a title burned
    into the picture is the one piece of its writing that cannot be fixed by
    editing a text box afterwards. `overlay_text` is what they wrote instead,
    and `overlay_mode` how it is shown: as the hook line over the first
    seconds, as a title for the whole clip, or not at all.
    """
    if highlight.get("overlay_text") is None and not highlight.get("overlay_mode"):
        return
    mode = str(highlight.get("overlay_mode") or "").lower()
    if mode not in OVERLAY_MODES:
        mode = "title" if opts.title_on_screen else "hook"
    text = overlay_text(highlight.get("overlay_text"))
    if mode == "off" or not text:
        plan.hook, plan.hook_is_title = "", False
        return
    plan.hook = text
    # A hook line rides with the captions. With captions off there is nothing
    # for it to ride with, so it stays up as a title instead of vanishing.
    plan.hook_is_title = mode == "title" or opts.captions == captions.OFF


# --- rendering --------------------------------------------------------------

def _between(spans) -> str:
    return "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in spans)


def build_filter(plan: Plan, opts: Options, ass_name: Optional[str],
                 fonts_dir: Optional[str], first_extra_input: int = 1
                 ) -> Tuple[str, List[List[str]], Optional[str], str]:
    """The filtergraph for a plan: (graph, extra inputs, audio pad, video pad).

    The audio pad is None when the clip's own sound goes through untouched,
    and the video pad is "0:v" when the picture does.

    Extra inputs are argument lists ([-t, 3, -i, path]) in input order,
    starting at input index `first_extra_input`. The graph is "" when the
    plan changes nothing.
    """
    W, H = plan.width, plan.height
    chains: List[str] = []
    inputs: List[List[str]] = []
    n = 0

    def label() -> str:
        nonlocal n
        n += 1
        return f"v{n}"

    cur = "0:v"
    audio_cut = False
    if plan.cut:
        k = len(plan.keeps)
        if k > 1:
            chains.append(f"[0:v]split={k}" + "".join(f"[vs{i}]" for i in range(k)))
            if plan.has_audio:
                chains.append(f"[0:a]asplit={k}" + "".join(f"[as{i}]" for i in range(k)))
        seg = []
        for i, (a, b) in enumerate(plan.keeps):
            src_v = f"vs{i}" if k > 1 else "0:v"
            chains.append(f"[{src_v}]trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS[vt{i}]")
            seg.append(f"[vt{i}]")
            if plan.has_audio:
                src_a = f"as{i}" if k > 1 else "0:a"
                fade = min(0.012, (b - a) / 4)
                chains.append(
                    f"[{src_a}]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS,"
                    f"afade=t=in:st=0:d={fade:.3f},"
                    f"afade=t=out:st={max(0.0, b - a - fade):.3f}:d={fade:.3f}[at{i}]")
                seg.append(f"[at{i}]")
        out = label()
        if plan.has_audio:
            chains.append("".join(seg) + f"concat=n={k}:v=1:a=1[{out}][acut]")
            audio_cut = True
        else:
            chains.append("".join(seg) + f"concat=n={k}:v=1:a=0[{out}]")
        cur = out

    # Punch-ins: one zoomed copy per zoom level, laid over the frame only
    # while it is wanted. Crops are fixed-size, so nothing reconfigures mid-clip.
    ax, ay = _anchor(opts.layout, opts.cam_panel_fraction)
    levels: Dict[float, List[Span]] = {}
    for a, b, z in plan.zooms:
        levels.setdefault(z, []).append((a, b))
    # The smaller zoom first, so an emphasis punch lands on top of it.
    for z in sorted(levels):
        zw = int(-(-W * z // 2) * 2)
        zh = int(-(-H * z // 2) * 2)
        x = max(0, min(zw - W, int(round(W * ax * (z - 1)))))
        y = max(0, min(zh - H, int(round(H * ay * (z - 1)))))
        base, zoom, out = label(), label(), label()
        chains.append(f"[{cur}]split=2[{base}][{zoom}]")
        zoomed = label()
        chains.append(f"[{zoom}]scale={zw}:{zh},crop={W}:{H}:{x}:{y}[{zoomed}]")
        chains.append(f"[{base}][{zoomed}]overlay=0:0:enable='{_between(levels[z])}'[{out}]")
        cur = out

    for z in plan.manual_zooms:
        base, src, zoomed, out = label(), label(), label(), label()
        chains.append(f"[{cur}]split=2[{base}][{src}]")
        chains.append(f"[{src}]{_zoom_chain(z, W, H, plan.fps)}[{zoomed}]")
        chains.append(f"[{base}][{zoomed}]overlay=0:0:eof_action=pass:"
                      f"enable='between(t,{z['start']:.3f},{z['end']:.3f})'[{out}]")
        cur = out

    idx = first_extra_input
    for b in plan.broll:
        at, secs = float(b["at"]), float(b["seconds"])
        inputs.append(["-t", f"{secs + 0.5:.2f}", "-i", os.path.abspath(b["path"])])
        clip, out = label(), label()
        fade = 0.2
        chains.append(
            f"[{idx}:v]trim=duration={secs:.3f},setpts=PTS-STARTPTS+{at:.3f}/TB,"
            f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,"
            f"format=yuva420p,fade=t=in:st={at:.3f}:d={fade}:alpha=1,"
            f"fade=t=out:st={at + secs - fade:.3f}:d={fade}:alpha=1[{clip}]")
        chains.append(f"[{cur}][{clip}]overlay=0:0:eof_action=pass:"
                      f"enable='between(t,{at:.3f},{at + secs:.3f})'[{out}]")
        cur = out
        idx += 1

    folder = asset_dir("emoji")
    if plan.emoji and folder is not None:
        size = int(min(W, H) * 0.15) // 2 * 2
        y_cap = plan.caption_height(opts)
        if opts.layout == "stacked":
            # Beside the caption on the gameplay side, never over the face.
            ex, ey = int(W * 0.78 - size / 2), int(H * y_cap + H * 0.05)
        else:
            ex, ey = int(W / 2 - size / 2), int(H * y_cap - H * 0.08 - size)
        ey = max(0, min(H - size, ey))
        bounce = int(H * 0.035)
        total = plan.new_duration
        for at, secs, name in plan.emoji:
            # Only as long as it is on screen: a looped still is decoded
            # frame by frame for as long as its input lasts.
            inputs.append(["-loop", "1", "-framerate", "30",
                           "-t", f"{min(total, at + secs + 0.1):.3f}",
                           "-i", str((folder / f"{name}.png").resolve())])
            pic, out = label(), label()
            chains.append(
                f"[{idx}:v]scale={size}:{size},format=rgba,"
                f"fade=t=in:st={at:.3f}:d=0.12:alpha=1,"
                f"fade=t=out:st={max(at, at + secs - 0.18):.3f}:d=0.18:alpha=1[{pic}]")
            chains.append(
                f"[{cur}][{pic}]overlay=x={ex}:y='{ey}+{bounce}*max(0,1-(t-{at:.3f})/0.2)':"
                f"eof_action=pass:enable='between(t,{at:.3f},{at + secs:.3f})'[{out}]")
            cur = out
            idx += 1

    if plan.reaction_path and reactions.kind_of(plan.reaction_path) == "image":
        # For a moment, never over the face: on a stacked clip over the
        # gameplay under the captions, like the emoji; on a clip that is all
        # face, small in the top-left corner (the logo's default is the
        # right). It pops in with a little drop and fades out.
        at = plan.reaction_at
        secs = min(reactions.IMAGE_SECONDS, plan.new_duration - at)
        stacked = opts.layout == "stacked"
        box_w = int(W * (reactions.IMAGE_WIDTH if stacked else 0.34)) // 2 * 2
        box_h = int(H * (0.26 if stacked else 0.2)) // 2 * 2
        if stacked:
            top = int(H * plan.caption_height(opts) + H * 0.07)
            x = "(W-w)/2"
        else:
            top = int(H * 0.13)
            x = str(int(W * 0.04))
        top = max(0, min(H - box_h - int(H * 0.18), top))
        if plan.reaction_path.lower().endswith(".gif"):
            src = ["-ignore_loop", "0"]
        else:
            src = ["-loop", "1", "-framerate", "30"]
        inputs.append(src + ["-t", f"{min(plan.new_duration, at + secs + 0.1):.3f}",
                             "-i", os.path.abspath(plan.reaction_path)])
        pic, out = label(), label()
        chains.append(
            f"[{idx}:v]scale={box_w}:{box_h}:force_original_aspect_ratio=decrease,"
            f"format=rgba,setpts=PTS-STARTPTS,"
            f"fade=t=in:st={at:.3f}:d=0.12:alpha=1,"
            f"fade=t=out:st={max(at, at + secs - 0.25):.3f}:d=0.25:alpha=1[{pic}]")
        drop = int(H * 0.03)
        chains.append(
            f"[{cur}][{pic}]overlay=x={x}:y='{top}+({box_h}-h)/2-{drop}*max(0,1-(t-{at:.3f})/0.2)':"
            f"eof_action=pass:enable='between(t,{at:.3f},{at + secs:.3f})'[{out}]")
        cur = out
        idx += 1

    if opts.logo and os.path.exists(opts.logo):
        # Under the captions, over everything else, in the corner asked for.
        # Scaled to a box so a wide wordmark and a square icon both fit.
        box = int(min(W, H) * brand_size()) // 2 * 2
        margin = int(min(W, H) * 0.04)
        right = opts.logo_corner.endswith("right")
        bottom = opts.logo_corner.startswith("bottom")
        x = f"W-w-{margin}" if right else str(margin)
        # Bottom corners sit above the band every app covers with its own UI.
        y = f"H-h-{int(H * 0.2)}" if bottom else str(margin)
        inputs.append(["-loop", "1", "-framerate", "30",
                       "-t", f"{plan.new_duration:.3f}",
                       "-i", os.path.abspath(opts.logo)])
        pic, out = label(), label()
        chains.append(
            f"[{idx}:v]scale={box}:{box}:force_original_aspect_ratio=decrease,"
            f"format=rgba,colorchannelmixer=aa={brand_opacity()}[{pic}]")
        chains.append(f"[{cur}][{pic}]overlay=x={x}:y={y}:eof_action=pass[{out}]")
        cur = out
        idx += 1

    if ass_name:
        out = label()
        opt = f"subtitles={ass_name}" + (f":fontsdir={fonts_dir}" if fonts_dir else "")
        chains.append(f"[{cur}]{opt}[{out}]")
        cur = out

    voice = ("acut" if audio_cut else "0:a") if plan.has_audio else None
    mixed, idx = sound.mix(chains, inputs, idx, voice, plan.new_duration,
                           Path(plan.music) if plan.music else None,
                           sound.level(opts.music_level), plan.effects,
                           opts.voice_boost, sound.speech_spans(plan.words))
    audio = mixed or ("acut" if audio_cut else None)
    if cur == "0:v" and audio is None:
        return "", inputs, None, cur
    return ";".join(chains), inputs, audio, cur


def brand_size() -> float:
    from . import brand
    return brand.SIZE


def brand_opacity() -> float:
    from . import brand
    return brand.OPACITY


def hook_windows(plan: Plan, opts: Options) -> List[Tuple[float, float]]:
    """When the hook line is on screen, in this clip's seconds.

    Always the opening. And when a cold open will be put on the front
    afterwards, also the slice it will replay -- hook_open's own window --
    so the line is up in the viewer's first second, not two seconds in.
    """
    if not plan.hook:
        return []
    from . import hook_open

    length = plan.new_duration
    if plan.hook_is_title:
        # Up the whole time, so a cold open's replayed slice carries it too.
        return [(0.0, length)]
    windows = [(0.0, min(captions.HOOK_SECONDS, length))]
    if opts.hook_replay and plan.peak is not None and plan.peak >= hook_open.ALREADY_UP_FRONT:
        a = max(0.0, plan.peak - hook_open.REPLAY_LEAD)
        b = min(length, a + hook_open.REPLAY_SECONDS)
        if b - a >= 0.8 and a > windows[0][1]:
            windows.append((a, b))
    return windows


def render(plan: Plan, opts: Options) -> Dict:
    """Encode the plan over the clip, in place. Returns what was done.

    Raises on an encode failure; polish() is the caller that keeps that from
    reaching the clip.
    """
    work = tempfile.mkdtemp(prefix="clipmint-edit-")
    try:
        ass_name = fonts = None
        style = opts.captions
        words = plan.caption_words
        if style == captions.OFF and plan.hook_is_title:
            # Captions off but a title asked for: the title alone, in the
            # default style's face.
            style, words = captions.DEFAULT, []
        if style == captions.OFF and plan.text_layers:
            # Captions off, but text of the creator's own to draw.
            style, words = captions.DEFAULT, []
        if style != captions.OFF and (words or plan.hook or plan.text_layers):
            y = plan.caption_height(opts)
            script = captions.build_ass(words, style, plan.width, plan.height, y,
                                        hook=plan.hook, hook_windows=hook_windows(plan, opts),
                                        hook_chars=(captions.TITLE_CHARS if plan.hook_is_title
                                                    else captions.HOOK_CHARS),
                                        font=opts.caption_font, colour=opts.caption_color,
                                        text_colour=opts.caption_text_color,
                                        size=opts.caption_size,
                                        box=opts.caption_box,
                                        layers=plan.text_layers,
                                        length=plan.new_duration)
            if script:
                with open(os.path.join(work, "captions.ass"), "w", encoding="utf-8") as f:
                    f.write(script)
                ass_name = "captions.ass"
                if captions.copy_font(style, Path(work) / "fonts", opts.caption_font):
                    fonts = "fonts"
                if captions.copy_layer_fonts(plan.text_layers, Path(work) / "fonts"):
                    fonts = "fonts"

        graph, extra, audio_pad, video = build_filter(plan, opts, ass_name, fonts)
        if not graph:
            return {}

        # ffmpeg runs inside the work folder, so every path it is handed
        # has to stand on its own.
        src = os.path.abspath(plan.path)
        root, ext = os.path.splitext(src)
        tmp = f"{root}.edit{ext or '.mp4'}"
        if audio_pad:
            audio = ["-map", f"[{audio_pad}]", "-c:a", "aac", "-b:a", "160k"]
        elif plan.has_audio:
            audio = ["-map", "0:a:0", "-c:a", "copy"]
        else:
            audio = []

        def build(enc):
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", src]
            for args in extra:
                cmd += args
            # Sound alone changed: the picture is copied, not encoded again.
            pic = ["-map", "0:v:0", "-c:v", "copy"] if video == "0:v" else ["-map", f"[{video}]", *enc]
            return cmd + ["-filter_complex", graph, *pic, *audio,
                          "-movflags", "+faststart", tmp]

        try:
            accel.run_encode(build, what="ffmpeg (captions and edit)", crf=20, cwd=work)
            os.replace(tmp, src)
        finally:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
    finally:
        shutil.rmtree(work, ignore_errors=True)

    removed = plan.duration - plan.new_duration if plan.cut else 0.0
    return {
        # What the user chose, not the face a title-only script borrowed.
        "captions": opts.captions if ass_name and (plan.caption_words or plan.hook) else captions.OFF,
        "text_layers": len(plan.text_layers) if ass_name else 0,
        "title": bool(ass_name and plan.hook_is_title),
        "cuts": max(0, len(plan.keeps) - 1) if plan.cut else 0,
        "removed_seconds": round(removed, 2),
        "punch_ins": sum(1 for _, _, z in plan.zooms if z == _PUNCH_ZOOM),
        "zooms": len(plan.manual_zooms) - plan.action_found,
        "action_zooms": plan.action_found,
        "emoji": [name for _, _, name in plan.emoji],
        "broll": [b["query"] for b in plan.broll],
        "keeps": [[a, b] for a, b in plan.keeps] if plan.cut else None,
        "logo": bool(opts.logo),
        "music": os.path.basename(plan.music) if plan.music else None,
        "sounds": [os.path.basename(name) for _, name in plan.effects],
        "voice_boost": opts.voice_boost if plan.has_audio else "off",
        "reaction": plan.reaction,
    }


def polish(results: List[Dict], opts: Options, language: Optional[str] = None,
           llm_fn: Optional[Callable[[str], str]] = None) -> None:
    """Edit every rendered clip in `results`, in place.

    Sets `edit` on each result it touched (what was done) and moves
    `hook_peak_offset` onto the new timeline, so the cold open that is added
    afterwards still opens on the right moment. A clip that cannot be edited
    keeps its plain render and says why in the log.
    """
    if not opts.anything and not any(r.get("overlay_text") or r.get("reaction")
                                     or r.get("text_layers") or r.get("zooms")
                                     for r in results):
        return
    from . import words as words_mod

    todo = [r for r in results if r.get("clip_url") and os.path.exists(r["clip_url"])]
    # Two passes over the same clips -- listen to every one, then encode every
    # one -- counted as one run of 2n steps, so the progress bar moves
    # through both instead of filling once and then sitting still.
    steps = 2 * len(todo)
    plans: List[Tuple[Dict, Plan]] = []
    # Each clip by the layout it came out with, not the one asked for: a clip
    # that was not split in two has no seam to put its caption on.
    def shown(r: Dict) -> Options:
        return replace(opts, layout=framing.shown_layout(opts.layout, r.get("layout")))
    try:
        for i, r in enumerate(todo, 1):
            print(f"[edit] {i}/{steps}: listening to "
                  f"{os.path.basename(r['clip_url'])}", flush=True)
            plan = analyse(r["clip_url"], r, shown(r), language, llm_fn)
            if plan is not None:
                plans.append((r, plan))
    finally:
        # Every clip has been listened to; the model is no longer needed and
        # is a few hundred megabytes of memory.
        words_mod.release()

    if opts.broll and llm_fn is not None and plans:
        _plan_broll(plans, llm_fn)

    def edit(i: int, item: Tuple[Dict, Plan]) -> None:
        r, plan = item
        name = os.path.basename(plan.path)
        try:
            print(f"[edit] {len(todo) + i}/{steps}: editing {name}", flush=True)
            info = render(plan, shown(r))
        except Exception as e:  # noqa: BLE001 - a plain clip beats no clip
            first = (str(e).strip().splitlines() or [e.__class__.__name__])[-1][:200]
            print(f"[edit] could not edit {name} ({first}) - keeping the plain cut",
                  flush=True)
            return
        if not info:
            return
        r["edit"] = info
        # Kept with the clip, so its captions can be corrected later and
        # burned again without listening to it a second time.
        if plan.heard:
            r["heard_words"] = plan.heard
        bits = []
        if info["captions"] != captions.OFF:
            bits.append(f"{info['captions']} captions")
        if info.get("title"):
            bits.append("title across the top")
        if info["cuts"]:
            bits.append(f"{info['cuts']} pause(s) cut, {info['removed_seconds']:.1f}s shorter")
        if info["punch_ins"]:
            bits.append(f"{info['punch_ins']} punch-in(s)")
        if info["emoji"]:
            bits.append("emoji " + " ".join(info["emoji"]))
        if info["broll"]:
            bits.append("B-roll: " + ", ".join(info["broll"]))
        if info["logo"]:
            bits.append("logo")
        if info.get("music"):
            bits.append(f"music: {info['music']}")
            r["music_track"] = info["music"]
        if info.get("sounds"):
            bits.append("sounds " + " ".join(info["sounds"]))
        if info.get("zooms"):
            bits.append(f"{info['zooms']} zoom(s) placed by hand")
        if info.get("action_zooms"):
            bits.append(f"{info['action_zooms']} zoom(s) on the action")
        if info.get("voice_boost") not in (None, "off"):
            bits.append(f"voice lifted ({info['voice_boost']})")
        if info.get("text_layers"):
            bits.append(f"{info['text_layers']} text box(es)")
        if info.get("reaction"):
            bits.append(f"reaction {info['reaction']}")
            r["reaction"] = info["reaction"]
        print(f"[edit] {name}: " + ("; ".join(bits) or "nothing to change"), flush=True)
        if plan.cut:
            peak, start = r.get("hook_peak"), r.get("start_time")
            if peak is not None and start is not None:
                r["hook_peak_offset"] = round(remap(float(peak) - float(start),
                                                    plan.keeps), 3)

    accel.each_clip(edit, plans)


def _plan_broll(plans: List[Tuple[Dict, Plan]], llm_fn) -> None:
    from . import broll

    picks = broll.pick_moments(
        [{"words": p.words, "duration": p.new_duration} for _, p in plans], llm_fn)
    used: set = set()
    for i, moments in picks.items():
        plan = plans[i][1]
        for m in moments:
            path = broll.fetch(m["query"], m["seconds"], plan.width, plan.height, used)
            if path:
                plan.broll.append({**m, "path": path})
