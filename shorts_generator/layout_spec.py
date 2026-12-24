"""Natural-language layout control.

Turns a free-text instruction ("webcam bigger, top right, make it square")
into a validated LayoutSpec the renderers understand.

Two passes on purpose:

  1. A deterministic keyword pass that handles the phrasings people actually
     type. Costs nothing, works offline, and is what the live preview shows
     while someone is still typing.
  2. The configured LLM, reading the whole thing the way a person would.
     People write the box like a chat message -- "give me 2 funny ones and 2
     where i ask chat something, around 30 sec, 720 is fine" -- in their own
     words, misspelled, in any language, several requests in one sentence.
     No list of phrases covers that, so the model works out every setting
     the words imply, splits a mixed request into groups with their own
     counts (`asks`), and writes back one line saying what it understood.

Where both read the same setting, the keyword pass wins: it came from the
user's literal words. The one exception is the clip count of a mixed
request, which only the model can add up. The model's answer is cached per
prompt, so the preview, the job and a retry pay for one call between them.
"""
from dataclasses import asdict, dataclass, field, fields as dataclass_fields
from typing import Dict, List, Optional
import json
import re

from . import captions as caption_styles
from . import content_kinds

# aspect ratio -> (width, height). Values are the platform-native upload sizes,
# used as the floor. When the source can support more, pick_output_size() moves
# up the ladder for that ratio instead.
ASPECT_PRESETS: Dict[str, tuple] = {
    "9:16": (1080, 1920),   # Shorts / Reels / TikTok
    "4:5": (1080, 1350),    # Instagram feed portrait
    "1:1": (1080, 1080),    # square
    "16:9": (1920, 1080),   # landscape
}

# Standard sizes per ratio, smallest first. We climb these while the source
# still has the pixels to justify it — never past what the crop actually holds.
QUALITY_LADDER: Dict[str, List[tuple]] = {
    "9:16": [(1080, 1920), (1440, 2560), (2160, 3840)],
    "4:5": [(1080, 1350), (1440, 1800), (2160, 2700)],
    "1:1": [(1080, 1080), (1440, 1440), (2160, 2160)],
    "16:9": [(1920, 1080), (2560, 1440), (3840, 2160)],
}


def pick_output_size(src_w: int, src_h: int, aspect_ratio: str,
                     layout: str = "stacked") -> tuple:
    """Largest standard size the source genuinely supports for this ratio.

    Upscaling past what the source holds only inflates the file — it adds no
    detail. So we measure the crop we're actually going to take, then climb the
    ladder as far as that crop's real pixels justify, and no further.
    """
    ladder = QUALITY_LADDER.get(aspect_ratio, QUALITY_LADDER["9:16"])
    if src_w <= 0 or src_h <= 0:
        return ladder[0]

    base_w, base_h = ladder[0]
    target = base_w / base_h

    # The gameplay/centre crop is the panel that carries the detail. In the
    # stacked layout it only occupies the lower portion of the output.
    from_h = src_h
    from_w = min(int(from_h * target), src_w)
    if layout == "stacked":
        # The bottom panel is ~58% of output height but still sourced from the
        # full frame height, so it has proportionally more pixels to give.
        from_w = min(int(src_h * (base_w / (base_h * 0.58))), src_w)

    best = ladder[0]
    for w, h in ladder:
        # Allow a standard size if the crop supplies at least ~85% of its
        # width; below that we would be inventing pixels.
        if from_w >= w * 0.85:
            best = (w, h)
        else:
            break
    return best

LAYOUTS = ("stacked", "facetrack", "center")
# The LayoutSpec fields that describe the edit rather than the framing.
EDIT_FIELDS = ("captions", "caption_font", "caption_color", "caption_text_color",
               "caption_position", "caption_size", "caption_box", "cut_pauses", "punch_ins", "emoji", "broll", "logo",
               "title_on_screen", "hook_line", "music", "music_level", "sfx", "reactions",
               "voice_boost", "action_zooms")


QUALITIES = ("best", "1080", "720")
# Ten is the default (see LayoutSpec.num_clips); this is how many one run
# may be asked for. It was ten, then thirty, and a tester asked three times
# for more: a four-hour stream holds far more than thirty Shorts, and someone
# posting three a day runs through thirty in ten days.
MAX_CLIPS = 100

# "Auto" makes one clip per this many minutes of source, so the count grows
# with the video instead of being the same ten for a 15-minute vlog and a
# 6-hour stream. Four minutes is about how often a lively stream or podcast
# has a moment worth posting; a quiet one simply comes back with fewer.
AUTO_MINUTES_PER_CLIP = 4.0
AUTO_MIN_CLIPS = 3


def clips_for_length(seconds: float) -> int:
    """How many clips "Auto" asks for, for a source this long."""
    n = int(round(max(0.0, float(seconds or 0)) / 60.0 / AUTO_MINUTES_PER_CLIP))
    return max(AUTO_MIN_CLIPS, min(MAX_CLIPS, n))


def _clean_asks(asks) -> List[Dict]:
    """Groups of clips as [{"count", "want"}], or [] for a single kind.

    Counts are whole numbers from 1, and the total is held to MAX_CLIPS by
    taking from the last group first: the first thing asked for is usually
    the thing most wanted.
    """
    out: List[Dict] = []
    for a in asks if isinstance(asks, list) else []:
        if not isinstance(a, dict):
            continue
        want = re.sub(r"\s+", " ", str(a.get("want") or "")).strip()[:160]
        try:
            count = int(a.get("count") or 0)
        except (TypeError, ValueError):
            continue
        if want and count > 0:
            out.append({"count": min(count, MAX_CLIPS), "want": want})
    while sum(a["count"] for a in out) > MAX_CLIPS:
        out[-1]["count"] -= 1
        if out[-1]["count"] == 0:
            out.pop()
    return out if len(out) > 1 else []


def _has_logo() -> bool:
    try:
        from .brand import logo_path
        return logo_path() is not None
    except Exception:
        return False
CORNERS = ("bottom-left", "bottom-right", "top-left", "top-right")
# No corner named: the renderer searches all four (gaming_layout.AUTO).
AUTO_CORNER = "auto"


@dataclass
class LayoutSpec:
    """Everything the renderer needs to know about framing."""

    layout: str = "stacked"
    aspect_ratio: str = "9:16"
    webcam_corner: str = AUTO_CORNER
    cam_panel_fraction: float = 0.42
    face_zoom: float = 5.0
    # The webcam's rectangle in the source, marked by hand for the whole run
    # (framing.normalise_cam), or None to find it automatically per clip.
    cam_mark: Optional[Dict] = None
    # Ten by default: one run should hand back a full week's posting slate,
    # ranked, rather than three clips and another wait. Up to MAX_CLIPS on request.
    num_clips: int = 10
    # Let the count follow the video's length (clips_for_length), worked out
    # once the source's duration is known. Off whenever the words name a count.
    auto_clips: bool = False
    # Whether the prompt's own words named the count, so a control set to
    # "Auto" or a number does not quietly override "give me 15".
    count_from_words: bool = False
    # Render at the best size the source actually supports rather than the
    # platform-minimum preset. Off means always use ASPECT_PRESETS.
    match_source_quality: bool = True
    # Explicit [start, end] spans in seconds. When present, the pipeline cuts
    # exactly these and skips transcription and AI ranking entirely.
    time_ranges: List[List[float]] = field(default_factory=list)
    # How long each clip should run, as [min, max] seconds. None leaves the
    # ranker on its own 30-60s default. This is a request to the model, not a
    # trim: cutting a clip to length afterwards would slice mid-sentence, so
    # the length has to be part of what it is asked to find.
    clip_seconds: Optional[List[float]] = None
    # Open every clip with a second of its own loudest moment before playing
    # it in full. Only does anything when the payoff is genuinely late in the
    # clip -- see hook_open -- so leaving it on costs nothing on the clips
    # that already open on their hook.
    hook_replay: bool = True
    # What KIND of short to look for, in the user's own words — the angle, the
    # hook, the mood. Handed to the ranker verbatim; the renderer never reads
    # it. Kept whole rather than parsed, because the value is in the nuance a
    # keyword pass would throw away.
    brief: str = ""
    # What kind of video this is -- stream, vlog, podcast, tutorial or other,
    # see content_kinds. "auto" leaves it to the ranker to work out; anything
    # else is the user saying so, and decides what counts as a good moment.
    content_kind: str = content_kinds.AUTO
    # Whether the framing came from the user's words, rather than the default.
    # Only a default framing is the kind of video's to change: someone who
    # typed "webcam at the top" over a vlog meant it.
    layout_set: bool = False
    # The edit made after the cut -- see autoedit. Captions burned in, one
    # word lit at a time, in one of captions.PRESETS or "off".
    captions: str = caption_styles.DEFAULT
    # Put over the style: a face from captions.FONTS, the spoken word's colour
    # and the rest of the line's as RRGGBB, and where the words sit
    # (captions.POSITIONS). "" and "auto" leave each to the style and layout.
    caption_font: str = ""
    caption_color: str = ""
    caption_text_color: str = ""
    caption_position: str = "auto"
    # How big the words are over the style's own size (captions.SIZES).
    caption_size: str = "m"
    # The dark box behind the hook line, the title and the Clean style. Off
    # outlines the letters instead; testers asked how to take the box away.
    caption_box: bool = True
    # Take out quiet pauses and "um"s. A pause with sound in it is kept.
    cut_pauses: bool = True
    # Zoom in on the lines said with emphasis.
    punch_ins: bool = True
    # Pop an emoji over words that name a feeling or a thing.
    emoji: bool = False
    # Stock footage over lines that name something filmable. Needs a Pexels
    # or Pixabay key, and never runs on a stream.
    broll: bool = False
    # Put the channel's logo (Settings, brand.py) in a corner. Does nothing
    # until a logo has been uploaded.
    logo: bool = True
    # The clip's title across the top for the whole clip, instead of the hook
    # line for its first seconds. Shown even with captions off.
    title_on_screen: bool = False
    # The short hook line over the first seconds, which rides with the
    # captions. A tester wanted captions without it and found no way to say so.
    hook_line: bool = True
    # A track from the channel's music folder under each clip, ducked under
    # speech, and how loud: "low", "medium" or "high" (sound.py).
    music: bool = False
    music_level: str = "medium"
    # The voice lifted over the game sound: "off", "some" or "lots" (sound.py).
    voice_boost: str = "off"
    # Zooms toward the on-screen action, found from motion (action.py). Only
    # on the gameplay-only layout, where there is no webcam to zoom out of.
    action_zooms: bool = False
    # Whoosh on punch-ins, pop on emoji, boom on the peak, and the channel's
    # own sounds when their names are said.
    sfx: bool = False
    # One image or sound from the channel's reaction library on each clip's
    # big moment, picked by mood (reactions.py).
    reactions: bool = False
    # "Captions only": the whole video with captions burned in, nothing cut,
    # no clip picking. validate() turns every other edit off while it is set,
    # so it cannot quietly cut anything the way a full run would.
    captions_only: bool = False
    # Which of the edit settings above the prompt's own words decided, so the
    # interface can show the words won rather than silently ignoring them.
    edit_from_words: List[str] = field(default_factory=list)
    # A request for different kinds of clip, each with its own count: "2
    # funny, 2 that ask a question" is [{"count": 2, "want": "funny moments"},
    # {"count": 2, "want": "..."}]. Empty for one kind of clip, which the
    # brief already covers. The ranker tags each moment with the group it
    # fits, and each group's count is filled from its own moments first.
    asks: List[Dict] = field(default_factory=list)
    # Download and render quality the words asked for -- "best", "1080" or
    # "720" -- or "" to leave it to the Source quality control.
    quality: str = ""
    # The model's one-line answer to the prompt, shown under the box like a
    # chat reply: what it is going to make. "" when no model read it.
    reply: str = ""
    # Human-readable notes about what the parser understood, shown in the UI
    # so the user can see their prompt was actually applied.
    notes: List[str] = field(default_factory=list)

    @property
    def width(self) -> int:
        return ASPECT_PRESETS.get(self.aspect_ratio, ASPECT_PRESETS["9:16"])[0]

    @property
    def height(self) -> int:
        return ASPECT_PRESETS.get(self.aspect_ratio, ASPECT_PRESETS["9:16"])[1]

    def validate(self) -> "LayoutSpec":
        """Clamp every field into a renderable range. Never raises."""
        if self.layout not in LAYOUTS:
            self.layout = "stacked"
        if self.aspect_ratio not in ASPECT_PRESETS:
            self.aspect_ratio = "9:16"
        if self.webcam_corner not in CORNERS:
            self.webcam_corner = AUTO_CORNER
        # Below ~0.15 the webcam is unreadable; above ~0.75 there's no gameplay left.
        self.cam_panel_fraction = max(0.15, min(0.75, float(self.cam_panel_fraction)))
        # Below 2x the crop is inside the face; above 12x the webcam is a speck.
        self.face_zoom = max(2.0, min(12.0, float(self.face_zoom)))
        from . import framing
        self.cam_mark = framing.normalise_cam(self.cam_mark)
        self.num_clips = max(1, min(MAX_CLIPS, int(self.num_clips)))
        self.content_kind = content_kinds.normalise(self.content_kind)
        self.layout_set = bool(self.layout_set)
        self.count_from_words = bool(self.count_from_words)
        self.auto_clips = bool(self.auto_clips) and not self.count_from_words
        self.captions = caption_styles.normalise(self.captions)
        self.caption_font = caption_styles.normalise_font(self.caption_font)
        self.caption_color = caption_styles.normalise_colour(self.caption_color)
        self.caption_text_color = caption_styles.normalise_colour(self.caption_text_color)
        self.caption_position = caption_styles.normalise_position(self.caption_position)
        self.caption_size = caption_styles.normalise_size(self.caption_size)
        for name in ("cut_pauses", "punch_ins", "emoji", "broll", "logo", "title_on_screen",
                     "hook_line", "music", "sfx", "reactions", "captions_only",
                     "action_zooms", "caption_box"):
            setattr(self, name, bool(getattr(self, name)))
        if self.captions_only:
            # The whole video, captioned and nothing else. Captions cannot be
            # switched off in this mode, because then there would be nothing
            # left to do.
            if self.captions == caption_styles.OFF:
                self.captions = caption_styles.DEFAULT
            self.cut_pauses = self.punch_ins = self.emoji = self.broll = False
            self.title_on_screen = self.hook_line = self.music = self.sfx = False
            self.reactions = self.hook_replay = self.action_zooms = False
            self.voice_boost = "off"
        from . import sound
        self.music_level = sound.normalise_level(self.music_level)
        self.voice_boost = sound.normalise_voice_boost(self.voice_boost)
        self.edit_from_words = [f for f in (self.edit_from_words or [])
                                if f in EDIT_FIELDS]
        self.asks = _clean_asks(self.asks)
        if self.asks:
            self.num_clips = sum(a["count"] for a in self.asks)
        self.quality = str(self.quality or "").strip().lower().rstrip("p")
        if self.quality not in QUALITIES:
            self.quality = ""
        self.reply = re.sub(r"\s+", " ", str(self.reply or "")).strip()[:240]

        # Keep only sane, ordered, non-duplicate spans.
        clean: List[List[float]] = []
        for r in self.time_ranges or []:
            try:
                start, end = float(r[0]), float(r[1])
            except (TypeError, ValueError, IndexError):
                continue
            if end <= start or start < 0:
                continue
            if [start, end] not in clean:
                clean.append([start, end])
        self.time_ranges = sorted(clean, key=lambda r: r[0])
        return self

    def to_dict(self) -> Dict:
        d = asdict(self)
        d["width"] = self.width
        d["height"] = self.height
        return d

    @classmethod
    def from_dict(cls, data: Optional[Dict]) -> "LayoutSpec":
        """Rebuild a spec from its own to_dict output.

        Used when a job is restored from disk, so re-cutting one of its clips
        months later still renders in the layout it was first made with.
        Unknown and missing keys fall back to the defaults; validate() then
        clamps whatever survived.
        """
        spec = cls()
        if not isinstance(data, dict):
            return spec.validate()
        # A run made before the app edited its clips. Re-cutting one of those
        # must give back the plain look it was made with, not a new one.
        if "captions" not in data:
            spec.captions = caption_styles.OFF
            spec.cut_pauses = spec.punch_ins = spec.emoji = spec.broll = False
            spec.logo = False
        fields = {f.name for f in dataclass_fields(cls)}
        for key, value in data.items():
            if key in fields and value is not None:
                setattr(spec, key, value)
        return spec.validate()

    def warning(self) -> Optional[str]:
        """A caveat worth showing before the user commits to a long render."""
        # There used to be one for "follow my face", which rendered many times
        # slower than the others. Most of that turned out to be the clip cut
        # decoding the source from the start instead of seeking to it; with
        # that fixed it renders 30s of 720p60 in ~11s on a GPU and ~17s on a
        # CPU -- the same ballpark as the other layouts -- so warning about it
        # would only put people off the right layout for a face cam.
        return None

    def apply_kind(self, kind: Optional[str] = None) -> Optional[str]:
        """Frame the clips for a kind of video, unless the user chose a framing.

        `kind` defaults to the spec's own. Returns the layout it switched to,
        or None when nothing changed. See content_kinds.default_layout for
        which kinds move and why.
        """
        kind = content_kinds.normalise(kind if kind is not None else self.content_kind)
        wanted = content_kinds.default_layout(kind)
        if not wanted or self.layout_set or self.layout == wanted:
            return None
        self.layout = wanted
        return wanted

    def describe(self) -> str:
        """One-line human summary, for the UI and the logs."""
        if self.time_ranges:
            n = len(self.time_ranges)
            prefix = f"{n} exact cut{'s' if n > 1 else ''} · "
        else:
            # Say the count up front: it is the number of Shorts the run hands
            # back, and the one setting people most often want to change.
            prefix = (f"{self.num_clips} clip{'s' if self.num_clips > 1 else ''} · "
                      if not self.auto_clips else
                      f"clips to suit the length (1 per {AUTO_MINUTES_PER_CLIP:.0f} min) · ")
            if self.asks:
                prefix += " + ".join(f"{a['count']} {a['want']}" for a in self.asks) + " · "
        if self.clip_seconds:
            lo, hi = int(self.clip_seconds[0]), int(self.clip_seconds[1])
            prefix += f"{lo}-{hi}s each · "
        if self.quality:
            prefix += ("best quality · " if self.quality == "best" else f"{self.quality}p · ")
        if self.hook_replay:
            prefix += "hook up front · "
        if self.content_kind != content_kinds.AUTO:
            prefix = f"{content_kinds.LABELS[self.content_kind]} · " + prefix
        edit = self.describe_edit()
        return prefix + self._describe_layout() + (f" · {edit}" if edit else "")

    def describe_edit(self) -> str:
        """The edit made after the cut, in a few words, or "" for none."""
        bits = []
        if self.captions != caption_styles.OFF:
            face = caption_styles.FONTS.get(self.caption_font)
            bits.append(f"{self.captions} captions"
                        + (f" in {face['label']}" if face else "")
                        + (f", {self.caption_position}" if self.caption_position != "auto" else "")
                        + (f", {caption_styles.SIZE_LABELS[self.caption_size].lower()}"
                           if self.caption_size != "m" else ""))
        if self.cut_pauses:
            bits.append("pauses cut")
        if self.punch_ins:
            bits.append("punch-ins")
        if self.emoji:
            bits.append("emoji")
        if self.broll:
            bits.append("B-roll")
        if self.logo and _has_logo():
            bits.append("your logo")
        if self.music:
            bits.append("music" + (f" ({self.music_level})" if self.music_level != "medium" else ""))
        if self.action_zooms:
            bits.append("zooms on the action" if self.layout == "center"
                        else "zooms on the action (only on gameplay alone, not with a webcam)")
        if self.voice_boost != "off":
            bits.append("voice louder" if self.voice_boost == "some" else "voice much louder")
        if self.sfx:
            bits.append("sound effects")
        if self.reactions:
            bits.append("reactions from your library")
        if self.title_on_screen:
            bits.append("title on top")
        elif not self.hook_line:
            bits.append("no hook line")
        if not self.caption_box:
            bits.append("no box behind the text")
        return ", ".join(bits)

    def _describe_layout(self) -> str:
        if self.layout == "stacked" and self.width > self.height and not self.cam_mark:
            return f"{self.aspect_ratio} · single frame, not split (a wide clip has no room for two)"
        if self.layout == "stacked":
            pct = round(self.cam_panel_fraction * 100)
            where = ("whichever corner it is in" if self.webcam_corner == AUTO_CORNER
                     else "the " + self.webcam_corner.replace("-", " "))
            return (
                f"{self.aspect_ratio} · webcam on top at {pct}% height "
                f"(overlay looked for in {where}) · gameplay below"
            )
        if self.layout == "facetrack":
            return f"{self.aspect_ratio} · single frame, crop follows the face"
        return f"{self.aspect_ratio} · single frame, centre crop"


# --- stage 1: deterministic keyword parsing -------------------------------

# Order matters: explicit ratios and unambiguous words are matched before the
# loose platform names. "shorts" means 9:16 in "make it for shorts" but means
# "clips" in "5 shorts" — the clip-count phrase is stripped before we look.
_ASPECT_WORDS = [
    (r"\b16[:\s/]?9\b|\blandscape\b|\bhorizontal\b|\bwidescreen\b", "16:9"),
    (r"\b4[:\s/]?5\b|\binstagram feed\b|\bfeed post\b", "4:5"),
    (r"\b1[:\s/]?1\b|\bsquare\b", "1:1"),
    (r"\b9[:\s/]?16\b|\bvertical\b|\bportrait\b|\breels?\b|\btiktok\b|\bshorts?\b", "9:16"),
]

# Download and render quality. 4K and "high quality" mean the best the
# source has; a request for speed is the 720p download.
_QUALITY_WORDS = [
    (r"\b720\s*p\b|\blow(?:er)? quality\b|\bfast(?:est)? render\b", "720"),
    (r"\b1080\s*p\b|\bfull hd\b|\bfhd\b", "1080"),
    (r"\b(?:best|high(?:est)?|max(?:imum)?|top|full) quality\b|\b4k\b|\b2160\s*p\b"
     r"|\b1440\s*p\b", "best"),
]

# Words that say what kind of video the source is.
_KIND_WORDS = [
    (r"\b(?:live ?)?streams?\b|\bvods?\b|\bgameplay\b|\blet'?s ?plays?\b"
     r"|\bplaythrough\b|\bgaming\b|\btwitch\b"
     # The same thing in the app's other languages: "mis directos", "ao vivo".
     r"|\bdirectos?\b|\ben vivo\b|\bao vivo\b|\ben direct\b|\btransmisi[oó]n(?:es)?\b"
     r"|\btransmiss[aã]o\b|\bстрим\w*|\bтрансляци\w*|配信|ライブ|स्ट्रीम|लाइव",
     content_kinds.STREAM),
    (r"\bvlogs?\b|\birl\b|\bday in (?:the|my) life\b|\btravel video\b", content_kinds.VLOG),
    (r"\bpodcasts?\b|\binterviews?\b|\bdebate\b", content_kinds.PODCAST),
    (r"\btutorials?\b|\bhow[\s-]?to\b|\bexplainer\b|\blecture\b", content_kinds.TUTORIAL),
    # Names of sports only. "fight" and "match" turn up in ordinary prompts
    # ("the bit where they fight", "match the source quality").
    (r"\bsports?\b|\bufc\b|\bmma\b|\bboxing\b|\bfootball\b"
     r"|\bsoccer\b|\bbasketball\b|\bnba\b|\bnfl\b|\bcricket\b|\btennis\b|\bf1\b"
     r"|\bwrestling\b|\bwwe\b", content_kinds.SPORTS),
]

# The framing words, in every language the interface is offered in. The model
# reads any language, but it is not always there to ask: the live preview
# never calls it, and a spent quota or a dropped connection takes it away
# mid-run. Then these were the only reader, they knew English alone, and
# "cámara arriba" set nothing -- so a stream the detector took for a podcast
# was framed on the face with no webcam panel at all. English had the same
# hole one word along: "webcam on top" was read and "camera on top" was not.
def _words(*alternatives: str) -> str:
    return r"(?<!\w)(?:" + "|".join(alternatives) + r")(?!\w)"


# Japanese and Hindi are matched bare: neither puts spaces where \w ends.
_CAM = ("(?:" + _words(r"(?:web[\s-]?|face[\s-]?)?cam(?:era)?s?", r"c[aá]maras?",
                       r"c[aâ]meras?", r"cam[ée]ras?", r"kameras?", r"камер\w*",
                       r"веб[\s-]?к\w*")
        + "|カメラ|कैमर[ाे]|वेबकैम)")
_TOP = ("(?:" + _words("top", "above", "arriba", "encima", "parte superior", "em cima",
                       "no topo", "acima", "en haut", r"au[\s-]dessus", "oben",
                       "сверху", "наверху", "вверху", "upar", "uper")
        + "|上|ऊपर)")
_NEAR = r"[^.;\n]{0,40}?"
_CAM_ON_TOP = rf"{_CAM}{_NEAR}{_TOP}|{_TOP}{_NEAR}{_CAM}"
_NO_CAM = (_words(r"sin (?:la |mi |una )?(?:c[aá]mara|webcam|cam)",
                  r"sem (?:a |minha |uma )?(?:c[aâ]mera|webcam|cam)",
                  r"sans (?:la |ma |une )?(?:cam[ée]ra|webcam|cam)",
                  r"ohne (?:die |meine |eine )?(?:kamera|webcam|cam)",
                  r"без (?:веб[\s-]?)?камеры",
                  r"s[oó]lo (?:el )?(?:juego|gameplay)", r"s[oó] (?:o )?(?:jogo|gameplay)",
                  r"(?:seulement|juste) le (?:jeu|gameplay)", r"nur (?:das )?(?:spiel|gameplay)",
                  r"только (?:игр\w+|геймплей)")
           + "|カメラなし|カメラ無し|बिना कैमर[ाे]")
_FOLLOW_FACE = (_words(r"(?:sigue|seguir|siga) (?:mi |la )?cara",
                       r"(?:segue|seguir|siga) (?:o |meu )?rosto",
                       r"(?:suis|suivre|suivez) (?:mon |le )?visage",
                       r"(?:folge|folgen) (?:meinem |dem )?gesicht", r"gesicht (?:ver)?folgen",
                       r"(?:следи|следить|следуй) за (?:моим )?лицом")
                + "|顔を追|चेहरे को फॉलो")
# "captions at the top" names the top too, and is not about the camera.
_NOT_THE_FRAME = (r"\b(?:captions?|subtitles?|subs|titles?|text|headline)\s+"
                  r"(?:at|on|in|to|across)\s+(?:the\s+)?top\b")


_CORNER_WORDS = [
    (r"bottom[\s-]*left|lower[\s-]*left", "bottom-left"),
    (r"bottom[\s-]*right|lower[\s-]*right", "bottom-right"),
    (r"top[\s-]*left|upper[\s-]*left", "top-left"),
    (r"top[\s-]*right|upper[\s-]*right", "top-right"),
]


def _to_seconds(token: str) -> Optional[float]:
    """'1:30' -> 90, '01:02:03' -> 3723, '90s' -> 90, '90' -> 90."""
    token = re.sub(r"(?:seconds|secs|sec|s)\s*$", "", token.strip()).strip()
    if not token:
        return None
    if ":" in token:
        parts = token.split(":")
        if len(parts) > 3 or any(not p.strip().isdigit() for p in parts):
            return None
        nums = [int(p) for p in parts]
        while len(nums) < 3:
            nums.insert(0, 0)
        h, m, s = nums
        if m > 59 or s > 59:
            return None
        return h * 3600 + m * 60 + s
    try:
        return float(token)
    except ValueError:
        return None


# A timestamp is either clock form (1:30, 00:01:30) or an explicit seconds
# value (90s). Bare numbers are only accepted inside "from X to Y", because
# on their own they collide with everything from percentages to resolutions.
# The trailing \b matters: without it "928 square" parses as "928 s" and eats
# the leading letter of the next word.
_TS = r"(?:\d{1,2}:\d{2}(?::\d{2})?|\d{1,5}\s*(?:s|sec|secs|seconds)\b)"

_RANGE_PATTERNS = [
    # "from 1:30 to 2:45" / "between 90s and 150s" — explicit, so bare numbers are safe here
    rf"\b(?:from|between)\s+({_TS}|\d{{1,5}})\s*(?:to|-|–|—|and|until)\s*({_TS}|\d{{1,5}})",
    # "1:30-2:45", "1:30 to 2:45", "90s - 150s"
    rf"({_TS})\s*(?:to|-|–|—|until)\s*({_TS})",
]


# "cut" followed by a time or a span of numbers: "cut 1:30 to 2:00",
# "cut 90s to 150s", "cut from 90 to 120", "cut between 20 and 40 seconds".
_CUT_SPAN = (rf"\bcut\s+(?:(?:from|between)\s+)?"
             rf"(?:{_TS}|\d{{1,5}}\s*(?:-|–|—|to|and|until)\s*\d)")


def _parse_time_ranges(p: str, spec: LayoutSpec) -> tuple:
    """Pull explicit clip spans out of the prompt.

    Returns (remaining_text, found, placed) — the matched spans are stripped
    so the rest of the parser can't misread "9:16" style leftovers. `placed`
    is whether any span was introduced with "from", which names a place in
    the video rather than a length.
    """
    found = []
    placed = False
    for pattern in _RANGE_PATTERNS:
        spans = []
        for m in re.finditer(pattern, p):
            a, b = _to_seconds(m.group(1)), _to_seconds(m.group(2))
            if a is None or b is None or b <= a:
                continue
            found.append([a, b])
            spans.append((m.start(), m.end()))
            placed = placed or m.group(0).lstrip().startswith("from")
        # Cut from the back. Every match's offsets were measured on the text
        # before anything was removed, so cutting front-to-back shifted each
        # later cut onto the wrong characters -- with five spans it ate
        # "gameplay only" and left digits that read as a 4:5 request.
        for start, end in reversed(spans):
            p = p[:start] + " " + p[end:]
        if found:
            break

    if found:
        spec.time_ranges = found
        for a, b in found:
            spec.notes.append(
                f"exact cut → {_fmt_ts(a)} to {_fmt_ts(b)} ({b - a:.0f}s)"
            )
    return p, bool(found), placed


def _span_is_length(spec: LayoutSpec) -> bool:
    """Turn a lone span beside a clip count into the clip length it meant.

    "5 clips of 0:30-1:00" asks for five clips half a minute to a minute
    long. Read as an exact cut it made one clip, 0:30 to 1:00 -- the intro --
    and skipped ranking, so a run asked for five handed back one. A count of
    two or more with a single span cannot be exact cuts, since there would be
    one clip; a span longer than any clip is left alone, as is one count with
    one span ("1 clip 0:30-1:00"), which is an exact cut.
    """
    if spec.num_clips < 2 or len(spec.time_ranges) != 1:
        return False
    a, b = spec.time_ranges[0]
    if b > 240:
        return False
    # "0:00-1:00" says "up to a minute"; a five-second floor is no clip.
    lo = a if a >= 5 else max(10.0, b * 0.6)
    lo = max(5, min(round(lo), 240))
    hi = max(lo + 1, min(round(b), 240))
    spec.time_ranges = []
    spec.clip_seconds = [float(lo), float(hi)]
    spec.notes = [n for n in spec.notes if not n.startswith("exact cut")]
    spec.notes.append(f"clip length → {lo}-{hi}s (read as a length, since "
                      f"{spec.num_clips} clips were asked for)")
    return True


def _fmt_ts(seconds: float) -> str:
    s = int(round(seconds))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


# Clip length, longest-reaching patterns first so "between 20 and 40 seconds"
# is not eaten by the bare "40 seconds" rule. Each returns (min, max).
_SECS = r"(?:s\b|secs?\b|seconds?\b)"
_MINS = r"(?:m\b|mins?\b|minutes?\b)"

# One amount of time, in any of the ways people write it: "45s", "1.5 minutes",
# "2 min", "a minute", "half a minute", "a minute and a half", "1+ minute".
# _amount() turns the matched text into seconds.
_AMOUNT = (r"(?P<q>half\s+a\s+minute"
           r"|(?:(?:a|one)\s+)?minute\s+and\s+a\s+half"
           r"|(?:a|one|two|three|four)\s+minutes?\b"
           rf"|\d{{1,3}}(?:\.\d+)?\s*\+?\s*(?:{_SECS}|{_MINS}))")
_WORD_NUMBERS = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4}

# "more than", but not "no more than", which is the opposite.
_AT_LEAST = (r"(?:over|above|at\s+least|min(?:imum)?(?:\s+of)?|not\s+(?:less|shorter)\s+than"
             r"|no\s+(?:less|shorter)\s+than|(?<!no )(?<!not )(?:more|longer)\s+than)")
_AT_MOST = (r"(?:under|below|at\s+most|max(?:imum)?(?:\s+of)?|up\s+to|within"
            r"|no\s+(?:more|longer)\s+than|not\s+(?:more|longer)\s+than"
            r"|(?<!no )(?<!not )(?:less|shorter)\s+than)")


def _amount(text: str) -> float:
    t = re.sub(r"\s+", " ", text.lower().replace("+", " ")).strip()
    if t.startswith("half a minute"):
        return 30.0
    if "and a half" in t:
        return 90.0
    m = re.match(r"(a|one|two|three|four) minutes?", t)
    if m:
        return 60.0 * _WORD_NUMBERS[m.group(1)]
    m = re.match(r"(\d{1,3}(?:\.\d+)?)\s*([a-z]+)", t)
    value, unit = float(m.group(1)), m.group(2)
    return value * 60 if unit.startswith("m") else value


def _at_least(v: float) -> tuple:
    # Room above the floor, so the ranker can still choose where to end.
    return v, max(v + 10, v * 1.5)


def _at_most(v: float) -> tuple:
    return max(10.0, v * 0.6), v


def _about(v: float) -> tuple:
    return v * 0.85, v * 1.15


_LENGTH_PATTERNS = [
    # a range: "20-40s", "30s-60s", "between 20 and 40 seconds". The unit on
    # the first number is optional; without it, "30s-60s" read as a flat 30s.
    (rf"\b(?:between\s+)?(\d{{1,3}})\s*{_SECS}?\s*(?:-|–|—|to|and)\s*(\d{{1,3}})\s*{_SECS}",
     lambda m: (float(m.group(1)), float(m.group(2)))),
    # seconds to minutes: "30sec-1min", "45 seconds to 2 minutes"
    (rf"\b(\d{{1,3}})\s*{_SECS}\s*(?:-|–|—|to)\s*(\d)\s*{_MINS}",
     lambda m: (float(m.group(1)), float(m.group(2)) * 60)),
    # minutes: "1-2 minutes", "1 to 3 min"
    (rf"\b(?:between\s+)?(\d)\s*(?:-|–|—|to|and)\s*(\d)\s*{_MINS}",
     lambda m: (float(m.group(1)) * 60, float(m.group(2)) * 60)),
    # a lower bound: "more than a minute", "at least 30 seconds", "over 1 min".
    # Checked before the upper bound, so "not less than a minute" stays a floor.
    # It was missing for minutes: "more than a minute" fell through to "about
    # a minute", 50-70s, and a tester who asked for clips over a minute got
    # every one of them under it.
    (rf"\b{_AT_LEAST}\s+{_AMOUNT}", lambda m: _at_least(_amount(m.group("q")))),
    # an upper bound: "under 45s", "up to a minute", "no more than 2 minutes"
    (rf"\b{_AT_MOST}\s+{_AMOUNT}", lambda m: _at_most(_amount(m.group("q")))),
    # the same, said after the amount: "1 minute+", "60s or more", "1+ min",
    # "30 seconds or less", "a minute max"
    (rf"\b{_AMOUNT}\s*(?:\+|plus\b|or\s+(?:more|longer)\b|and\s+(?:up|above|over)\b)",
     lambda m: _at_least(_amount(m.group("q")))),
    (rf"\b(?P<q>\d{{1,3}}(?:\.\d+)?\s*\+\s*(?:{_SECS}|{_MINS}))",
     lambda m: _at_least(_amount(m.group("q")))),
    (rf"\b{_AMOUNT}\s*(?:or\s+(?:less|shorter)\b|max(?:imum)?\b|tops\b)",
     lambda m: _at_most(_amount(m.group("q")))),
    # a flat target: "about a minute", "30 seconds only", "2 minute clips"
    (rf"\b(?:about\s+|around\s+|roughly\s+|approx(?:imately|\.)?\s+|~\s*)?{_AMOUNT}",
     lambda m: _about(_amount(m.group("q")))),
]


def _about_the_source(p: str, m: "re.Match") -> bool:
    """An amount that is about the video, not the clip: "the first 10 minutes".

    Also anything past the longest clip there is. "within 10 minutes" is not
    a clip length anyone means, and reading it as one gave 4-minute clips.
    """
    before = p[:m.start()].rstrip()
    if re.search(r"\b(?:first|last|opening|final|whole|entire|full)$", before):
        return True
    q = m.groupdict().get("q")
    return bool(q) and _amount(q) > 240


def _parse_clip_length(p: str, spec: LayoutSpec) -> tuple:
    """Read a requested clip length and strip the phrase that said it.

    Runs before the time-range pass, because "between 20 and 40 seconds" is a
    length and reads identically to a span. Getting that order wrong turned a
    request for 20-40s clips into a single exact cut from 0:20 to 0:40, with
    ranking skipped altogether.

    "cut" is this app's explicit span verb, and a prompt using it wants exact
    spans — which bypass ranking, making a clip length meaningless. So "cut"
    straight before a time hands the whole phrase back to the range parser.
    Only straight before one: "cut the boring parts" is a wish about the
    clips, and reading any "cut" as a span request threw away the clip length
    beside it, or turned "30s - 60s" into one exact cut at the start.
    """
    if re.search(_CUT_SPAN, p):
        return p, False

    for pattern, to_range in _LENGTH_PATTERNS:
        m = next((m for m in re.finditer(pattern, p) if not _about_the_source(p, m)), None)
        if not m:
            continue
        lo, hi = to_range(m)
        lo, hi = round(min(lo, hi)), round(max(lo, hi))
        # Under ~5s there is no clip; over MAX_CLIP_SECONDS the ranker's own
        # sanitiser would throw the result away, so promising it is a lie.
        lo = max(5, min(lo, 240))
        hi = max(lo + 1, min(hi, 240))
        spec.clip_seconds = [float(lo), float(hi)]
        spec.notes.append(f"clip length → {lo}-{hi}s")
        return p[:m.start()] + " " + p[m.end():], True
    return p, False


_CAPTION_WORD = r"(?:captions?|subtitles?|subs)"
_STYLE_WORD = "(" + "|".join(caption_styles.PRESETS) + ")"

# Each is (pattern, field, value). Matched first and cut out of the prompt,
# because the phrases are full of words the framing rules also read: "cut the
# pauses" would otherwise switch on the exact-span parser, and "zoom in on
# emphasis" would tighten the webcam crop.
_EDIT_PHRASES = [
    # Before "no captions", which would read "no caption box" as captions off.
    # "Black bars" alone is left out: that usually means the letterbox.
    (rf"\b(?:no|without|remove|hide|drop|turn off) (?:the |a |any |that )?(?:(?:black|dark) )?"
     rf"(?:(?:{_CAPTION_WORD}|text) (?:box(?:es)?|bars?|background)\b"
     rf"|(?:box(?:es)?|bars?|background) (?:behind|around|under) (?:the |my )?(?:{_CAPTION_WORD}|text|words|hook|title)\b)"
     r"|\b(?:no|without|remove|hide|drop) (?:the |a |any |that )?(?:black|dark) box(?:es)?\b",
     "caption_box", False),
    (rf"\b(?:no|without|turn off|remove the|hide the)\s+{_CAPTION_WORD}\b"
     rf"|\b{_CAPTION_WORD}\s+off\b", "captions", caption_styles.OFF),
    (rf"\b{_STYLE_WORD}\s+{_CAPTION_WORD}\b", "captions", None),
    (rf"\b{_CAPTION_WORD}\s+(?:in\s+)?{_STYLE_WORD}\b", "captions", None),
    (rf"\b(?:add|with|burn in|burned in|show)\s+{_CAPTION_WORD}\b", "captions", "on"),
    (rf"\b(small|smaller|tiny|big|bigger|large|larger|huge|giant|massive)\s+{_CAPTION_WORD}\b"
     rf"|\b{_CAPTION_WORD}\s+(?:a bit |a lot |much )?(small|smaller|tiny|big|bigger|large|larger|huge|giant|massive)\b",
     "caption_size", None),
    (r"\bkeep (?:the |my )?(?:pauses|silences?|ums?)\b|\bno jump ?cuts\b"
     r"|\bdon'?t cut (?:the |my )?(?:pauses|silences?)\b", "cut_pauses", False),
    (r"\b(?:cut|remove|trim|take out) (?:the |all the )?(?:pauses|silences?|dead air"
     r"|filler(?: words)?|ums?)\b|\bjump ?cuts\b", "cut_pauses", True),
    (r"\bno (?:zooms?|punch[\s-]?ins?)\b", "punch_ins", False),
    (r"\bpunch[\s-]?ins?\b|\bzoom(?:s|ing)? on (?:the )?emphasis\b", "punch_ins", True),
    (r"\b(?:no|without) emojis?\b", "emoji", False),
    (r"\bemojis?\b", "emoji", True),
    (r"\b(?:quiet|soft|low|subtle|light)\s+(?:background\s+)?music\b"
     r"|\bmusic\s+(?:quiet|soft|low|down)\b", "music_level", "low"),
    (r"\b(?:loud|louder|strong|big)\s+(?:background\s+)?music\b"
     r"|\bmusic\s+(?:loud|louder|up)\b", "music_level", "high"),
    (r"\b(?:no|without) (?:background )?(?:music|songs?|soundtrack)\b", "music", False),
    (r"\b(?:add|with|put|play|some)\s+(?:some\s+)?(?:background\s+)?(?:music|songs?|beats?|soundtrack)\b"
     r"|\bbackground music\b|\bmusic (?:under|behind|in the background)\b", "music", True),
    (r"\b(?:no|without) (?:reactions?|reaction (?:images?|memes?|gifs?)|memes? from my (?:library|folder))\b",
     "reactions", False),
    (r"\breaction (?:images?|memes?|gifs?|pics?)\b|\bmemes? from my (?:library|folder)\b"
     r"|\b(?:add|with|put|use) (?:some |my )?reactions?\b|\bmy reactions? (?:library|folder)\b",
     "reactions", True),
    (r"\b(?:no|without|don'?t) (?:zoom(?:ing|s)? (?:on|in on) )?(?:the )?action(?: zooms?)?\b"
     r"|\bdon'?t (?:follow|track) the action\b", "action_zooms", False),
    (r"\b(?:follow|track|chase)(?:s|ing)? (?:the )?(?:action|fight|fights|gameplay)\b"
     r"|\bzoom(?:s|ing)? (?:in )?(?:on|to|toward|towards) (?:the )?(?:action|fights?|kills?)\b"
     r"|\baction zooms?\b|\bdynamic camera\b", "action_zooms", True),
    (r"\b(?:no|without|don'?t) (?:boost|lift)?\s*(?:the |my )?voice (?:boost|lift)\b",
     "voice_boost", "off"),
    (r"\b(?:way|much|a lot|really) (?:louder|clearer) (?:voices?|mic|vocals|speech|talking)\b"
     r"|\b(?:voices?|mic|vocals) (?:way|much|a lot) louder\b", "voice_boost", "lots"),
    (r"\b(?:louder|clearer|boost(?:ed)?|lift(?:ed)?|raise|turn up)\s+(?:the |my |our |their )?"
     r"(?:voices?|mic|vocals|speech|talking)\b"
     r"|\b(?:voices?|mic|vocals) (?:louder|up|boost(?:ed)?|over the game)\b"
     r"|\bvoice boost\b|\bhear (?:me|us|them) over the game\b", "voice_boost", "some"),
    (r"\b(?:no|without) (?:sound effects|sfx|meme sounds|sounds)\b", "sfx", False),
    (r"\bsound effects?\b|\bsfx\b|\bmeme sounds?\b|\bwhoosh(?:es)?\b"
     r"|\bvine booms?\b", "sfx", True),
    (r"\b(?:no|without) (?:b[\s-]?roll|stock footage)\b", "broll", False),
    (r"\bb[\s-]?roll\b|\bstock footage\b", "broll", True),
    (r"\b(?:no|without|hide) (?:my |the )?(?:logo|watermark)\b", "logo", False),
    (r"\b(?:add|with|put|show) (?:my |the )?(?:logo|watermark)\b", "logo", True),
    (r"\b(?:no|without|hide|remove|drop) (?:the |a )?hook (?:line|text|title)s?\b"
     r"|\bno hooks? on screen\b", "hook_line", False),
    (r"\b(?:no|without|hide) (?:a |the )?titles? (?:on screen|on top|at the top)\b"
     r"|\bno title card\b", "title_on_screen", False),
    (r"\btitles? (?:at|on|across|in) (?:the )?(?:top|front|start|beginning)\b"
     r"|\b(?:add|put|show|with|burn in|keep) (?:a |the )?titles?\b(?! (?:options|ideas))"
     r"|\btitle card\b|\btitle on screen\b|\bheadline (?:at|on|across) (?:the )?top\b",
     "title_on_screen", True),
]


def _parse_edit(p: str, spec: LayoutSpec) -> tuple:
    """Read the edit settings out of the prompt. Returns (rest, fields set)."""
    found = set()
    for pattern, name, value in _EDIT_PHRASES:
        if name in found:
            continue
        m = re.search(pattern, p)
        if not m:
            continue
        if name == "caption_size":
            said = (m.group(1) or m.group(2) or "").lower()
            value = ("s" if said in ("small", "smaller", "tiny") else
                     "xl" if said in ("huge", "giant", "massive") else "l")
            spec.caption_size = value
            spec.notes.append(f"caption size → {caption_styles.SIZE_LABELS[value].lower()}")
            found.add(name)
            p = p[:m.start()] + " " + p[m.end():]
            continue
        if name == "voice_boost":
            spec.voice_boost = value
            spec.notes.append("voice over the game → " + {"off": "as it is", "some": "louder",
                                                          "lots": "much louder"}[value])
            found.add(name)
            p = p[:m.start()] + " " + p[m.end():]
            continue
        if name == "music_level":
            # A loudness for the music is a request for music.
            spec.music_level, spec.music = value, True
            spec.notes.append(f"music → {value}")
            found |= {"music_level", "music"}
            p = p[:m.start()] + " " + p[m.end():]
            continue
        if name == "captions":
            if value is None:
                value = m.group(1)
            elif value == "on":
                value = (spec.captions if spec.captions != caption_styles.OFF
                         else caption_styles.DEFAULT)
            spec.captions = value
            spec.notes.append("captions → off" if value == caption_styles.OFF
                              else f"captions → {value}")
        else:
            setattr(spec, name, value)
            label = {"cut_pauses": "cut pauses and fillers", "punch_ins": "punch-ins",
                     "emoji": "emoji", "broll": "B-roll", "logo": "your logo",
                     "title_on_screen": "title across the top",
                     "music": "background music", "sfx": "sound effects",
                     "reactions": "reactions from your library",
                     "action_zooms": "zooms on the action",
                     "hook_line": "hook line",
                     "caption_box": "box behind the text"}[name]
            spec.notes.append(f"{label} → {'on' if value else 'off'}")
        found.add(name)
        p = p[:m.start()] + " " + p[m.end():]
    spec.edit_from_words = sorted(found)
    return p, found


def _parse_keywords(prompt: str, spec: LayoutSpec) -> set:
    """Apply what we can read directly. Returns the set of fields we resolved."""
    p = prompt.lower()
    resolved = set()

    p, edits = _parse_edit(p, spec)
    resolved |= edits

    # Clip length first — see _parse_clip_length for why it has to beat the
    # time-range pass. It also strips the phrase, so "45 second clips" cannot
    # have its number misread as a clip count.
    p, had_length = _parse_clip_length(p, spec)
    if had_length:
        resolved.add("clip_seconds")

    # Time ranges next: they're stripped from the text so a span like
    # "1:30-2:45" can never be mistaken for an aspect ratio later.
    p, had_ranges, placed = _parse_time_ranges(p, spec)
    if had_ranges:
        resolved.add("time_ranges")

    # Clip count first, and strip the phrase so "5 shorts" can't also be read
    # as a request for 9:16.
    m = re.search(r"\b(\d{1,3})\s*(clips?|shorts?|videos?)\b", p)
    if m and int(m.group(1)) > 0:
        spec.num_clips = min(MAX_CLIPS, int(m.group(1)))
        spec.count_from_words = True
        spec.notes.append(f"clip count → {spec.num_clips}"
                          + (f" (the most one run makes)" if int(m.group(1)) > MAX_CLIPS else ""))
        resolved.add("num_clips")
        p = p[:m.start()] + " " + p[m.end():]
        if had_ranges and not placed and _span_is_length(spec):
            resolved.discard("time_ranges")
            resolved.add("clip_seconds")

    # The cold open is on by default, so the only thing worth reading here is
    # someone asking for it to stop. Both directions are matched anyway: a
    # setting you can turn off in words and not back on again is a trap.
    if re.search(r"\bno hook (repeat|replay|intro)\b|\bdon'?t repeat the hook\b"
                 r"|\bwithout the hook (repeat|replay)\b|\bno cold open\b", p):
        spec.hook_replay = False
        spec.notes.append("hook replay → off, clips start straight in")
        resolved.add("hook_replay")
    elif re.search(r"\brepeat the hook\b|\bhook (first|up front|replay|loop)\b"
                   r"|\bcold open\b|\btease the hook\b", p):
        spec.hook_replay = True
        spec.notes.append("hook replay → on, each clip opens on its own peak")
        resolved.add("hook_replay")

    for pattern, value in _QUALITY_WORDS:
        if re.search(pattern, p):
            spec.quality = value
            spec.notes.append(f"quality → {value if value == 'best' else value + 'p'}")
            resolved.add("quality")
            break

    for pattern, value in _ASPECT_WORDS:
        if re.search(pattern, p):
            spec.aspect_ratio = value
            spec.notes.append(f"aspect ratio → {value}")
            resolved.add("aspect_ratio")
            break

    # Layout intent. Checked most-specific first.
    # "no web cam", "no facecam" and "I don't have a webcam" all used to slip
    # past this, leaving the webcam search to run on every clip of a video
    # that had none: slow, and then a crop the person had asked not to get.
    _cam = r"(?:web[\s-]?|face[\s-]?)?cam(?:era)?s?"
    if re.search(rf"\bno {_cam}\b|\bwithout (?:a |the |my )?{_cam}\b"
                 rf"|\bhide (?:the |my )?{_cam}\b|\b(?:don'?t|do not|doesn'?t) (?:have|use) (?:a |any )?{_cam}\b"
                 rf"|\b{_cam} off\b|\bgameplay only\b|\bjust (the )?gameplay\b|\bno face\b"
                 rf"|{_NO_CAM}", p):
        spec.layout = "center"
        spec.notes.append("layout → gameplay only, no webcam panel")
        resolved.add("layout")
    elif re.search(r"\bfollow (my |the )?face\b|\bface[\s-]*track\w*\b|\btrack (my |the )?face\b"
                   r"|\bkeep (my |the )?face cent\w+\b|\btalking head\b"
                   rf"|{_FOLLOW_FACE}", p):
        spec.layout = "facetrack"
        spec.notes.append("layout → single frame, crop follows the face")
        resolved.add("layout")
    elif re.search(r"\bstack\w*\b|\b(web)?cam (on |at |to )?(the )?top\b|\btop\b.*\b(web)?cam\b"
                   r"|\b(web)?cam above\b|\bsplit\b|\bpicture[\s-]*in[\s-]*picture\b|\bpip\b", p) \
            or re.search(_CAM_ON_TOP, re.sub(_NOT_THE_FRAME, " ", p)):
        spec.layout = "stacked"
        spec.notes.append("layout → webcam on top, gameplay below")
        resolved.add("layout")

    if "layout" in resolved:
        spec.layout_set = True

    # What kind of video it is, when the words say so. Only an unambiguous
    # mention counts: "the interview bit of my stream" names two kinds, and
    # guessing between them would be worse than leaving it to the detector.
    kinds = {kind for pattern, kind in _KIND_WORDS if re.search(pattern, p)}
    if len(kinds) == 1:
        spec.content_kind = kinds.pop()
        spec.notes.append(f"kind of video → {content_kinds.LABELS[spec.content_kind]}")
        resolved.add("content_kind")

    # Where the webcam overlay physically sits in the SOURCE footage.
    for pattern, value in _CORNER_WORDS:
        if re.search(pattern, p):
            # "webcam on top" is a layout instruction, not a corner. Only read a
            # corner when the phrasing is actually about locating the overlay.
            if re.search(r"(web)?cam|overlay|face", p):
                spec.webcam_corner = value
                spec.notes.append(f"looking for the webcam overlay in the {value.replace('-', ' ')}")
                resolved.add("webcam_corner")
            break

    # Panel size.
    if re.search(r"\b(bigger|larger|big|huge|more)\b.*\b(web)?cam\b|\b(web)?cam\b.*\b(bigger|larger|big|huge|more)\b", p):
        spec.cam_panel_fraction = 0.55
        spec.notes.append("webcam panel → larger (55% of height)")
        resolved.add("cam_panel_fraction")
    elif re.search(r"\b(smaller|small|tiny|less|shrink)\b.*\b(web)?cam\b|\b(web)?cam\b.*\b(smaller|small|tiny|less|shrink)\b", p):
        spec.cam_panel_fraction = 0.30
        spec.notes.append("webcam panel → smaller (30% of height)")
        resolved.add("cam_panel_fraction")

    # Explicit percentage, e.g. "webcam 60%".
    m = re.search(r"(\d{2})\s*%", p)
    if m:
        spec.cam_panel_fraction = int(m.group(1)) / 100.0
        spec.notes.append(f"webcam panel → {m.group(1)}% of height")
        resolved.add("cam_panel_fraction")

    # Face framing tightness.
    if re.search(r"\b(zoom|closer|tighter|tight|close up|closeup)\b", p):
        spec.face_zoom = 3.0
        spec.notes.append("webcam framing → tighter on the face")
        resolved.add("face_zoom")
    elif re.search(r"\b(wider|zoom out|pull back|more room|wide)\b", p):
        spec.face_zoom = 7.5
        spec.notes.append("webcam framing → wider")
        resolved.add("face_zoom")

    return resolved


# --- stage 2: the model reads it --------------------------------------------

_LLM_PROMPT = """Someone typed this into ClipMint, an app that cuts a long video into
vertical Shorts. They write it like a chat message: casual, maybe misspelled,
maybe not in English, maybe several requests in one sentence. Work out what
they meant and turn it into settings.

Return ONE JSON object. Include a field only when what they typed says
something about it. Leave everything else out: a field you guess at overrides
a choice they made somewhere else in the app.

- "asks": only when they want DIFFERENT kinds of clip with their own counts,
  e.g. "2 funny shorts and 2 that ask a question" ->
  [{{"count": 2, "want": "funny moments"}}, {{"count": 2, "want": "moments that ask the viewer a question"}}].
  "want" is a short plain-English description of that kind of moment.
- "num_clips": how many clips in total, 1-100 (the sum of "asks" when there are groups)
- "clip_seconds": [min, max] length of each clip in seconds, between 5 and 240.
  "30 sec" is about [25, 35]; "short ones" is about [15, 30]; "about a minute" is [50, 70];
  "more than a minute" is [60, 90] -- never below what they set as the minimum;
  "2 minutes" is about [100, 140]
- "content_kind": what the SOURCE video is, only if they say so:
  "stream" | "vlog" | "podcast" | "tutorial" | "sports" | "other"
- "aspect_ratio": "9:16" | "4:5" | "1:1" | "16:9"
- "layout": "stacked" (webcam panel on top, gameplay below) | "facetrack" (one
  frame, crop follows the speaker's face) | "center" (plain centre crop, no webcam)
- "webcam_corner": where the webcam overlay sits in the ORIGINAL footage, only
  if they say where: "bottom-left" | "bottom-right" | "top-left" | "top-right"
  (left out, the app searches every corner)
- "cam_panel_fraction": 0.15-0.75, how much of the height the webcam panel gets
- "face_zoom": 2.0-12.0, crop width as a multiple of face width (lower = tighter)
- "quality": "best" | "1080" | "720"
- "captions": "off" | "bold" | "punch" | "clean" | "comic"
- "caption_font": {fonts}
- "caption_color": colour of the word being spoken, as RRGGBB
- "caption_text_color": colour of the other caption words, as RRGGBB
- "caption_position": "top" | "middle" | "bottom"
- "caption_size": "s" | "m" | "l" | "xl" (small / normal / big / huge captions)
- "caption_box": false when they want no black/dark box or bar behind the text
- "cut_pauses", "punch_ins", "emoji", "broll": true | false
  (cut silences / zoom on emphasis / pop emoji / stock footage)
- "music": true | false (background music from their music folder)
- "music_level": "low" | "medium" | "high" (how loud the music is)
- "voice_boost": "off" | "some" | "lots" (the voices made louder than the game
  sound: "some" for louder/clearer voices, "lots" for much louder)
- "action_zooms": true | false (zoom toward the on-screen action in gameplay:
  "follow the action", "zoom in on the fights", a dynamic camera)
- "sfx": true | false (sound effects, meme sounds, whooshes)
- "reactions": true | false (a reaction image or meme from their own library on
  each clip's big moment)
- "title_on_screen": true when they want the clip's title shown on the video
  (a title at the top, a title card, a headline); false when they say no title
- "hook_line": false when they want no hook line / hook text on the video
- "reply": ALWAYS include this. One short, friendly sentence in the language
  they wrote in, saying what you are going to make, like a chat reply:
  "4 clips: 2 funny ones and 2 that ask a question, about 30 seconds each, in 720p."
  When they don't say how many, the app makes {default_clips} clips, so say
  {default_clips}. If they only described the mood or kind of moment, say
  that back. Say only what they asked for: "hooks that ask a question" is the
  kind of moment wanted, not a setting.

Respond with ONLY the JSON object. No markdown, no explanation.

What they typed:
{prompt}"""

# Settings the model can set, beyond the edit fields, in the order applied.
_LLM_FIELDS = ("layout", "aspect_ratio", "webcam_corner", "cam_panel_fraction",
               "face_zoom", "num_clips", "clip_seconds", "content_kind", "quality")
# Not "hook_replay": "hooks that ask a question" is a kind of moment, and the
# model read it as the setting. The checkbox under Render decides that one.
# The model's answer per prompt, so the preview, the job made from it and a
# retry of that job pay for one call between them. Small and in memory:
# prompts are typed by one person, and a restart costs one call.
_LLM_CACHE: Dict[str, Dict] = {}
_LLM_CACHE_SIZE = 64


def _ask_llm(prompt: str) -> Dict:
    key = prompt.strip()
    if key in _LLM_CACHE:
        return _LLM_CACHE[key]
    from .local.llm import call_local_llm

    raw = call_local_llm(_LLM_PROMPT.format(
        prompt=key, fonts=" | ".join(f'"{k}"' for k in caption_styles.FONTS),
        default_clips=LayoutSpec.num_clips))
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"no JSON object in LLM reply: {raw[:200]}")
    data = json.loads(text[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("LLM reply was not a JSON object")
    if len(_LLM_CACHE) >= _LLM_CACHE_SIZE:
        _LLM_CACHE.pop(next(iter(_LLM_CACHE)))
    _LLM_CACHE[key] = data
    return data


def _clip_seconds(value) -> Optional[List[float]]:
    try:
        lo, hi = sorted(max(5.0, min(240.0, float(v))) for v in value)
    except (TypeError, ValueError):
        return None
    # 240, the same ceiling the keywords use. At 90, "2 minute clips" -- which
    # the keywords did not read then -- came back as clips of a minute and a half.
    return [lo, hi] if hi - lo >= 1 else [max(5.0, lo - 3), min(240.0, hi + 3)]


def _parse_with_llm(prompt: str, spec: LayoutSpec, already: set) -> None:
    """Apply what the model read in the prompt, under what the keywords did."""
    data = _ask_llm(prompt)

    for key in _LLM_FIELDS:
        value = data.get(key)
        if key in already or value is None:
            continue
        if key == "clip_seconds":
            value = _clip_seconds(value)
            if not value:
                continue
            spec.notes.append(f"clip length → {value[0]:.0f}-{value[1]:.0f}s (understood)")
        elif key == "content_kind":
            value = content_kinds.normalise(value)
            if value == content_kinds.AUTO:
                continue
            spec.notes.append(f"kind of video → {content_kinds.LABELS[value]} (understood)")
        else:
            spec.notes.append(f"{key.replace('_', ' ')} → {value} (understood)")
        setattr(spec, key, value)
        if key == "layout":
            spec.layout_set = True
        if key == "num_clips":
            spec.count_from_words = True

    said = set(spec.edit_from_words or [])
    for key in EDIT_FIELDS:
        value = data.get(key)
        if key in said or value is None or key == "logo":
            continue
        setattr(spec, key, value)
        said.add(key)
        spec.notes.append(f"{key.replace('_', ' ')} → {value} (understood)")
    spec.edit_from_words = sorted(said)

    # A mixed request's count is the model's to add up: the keyword pass
    # would read "2 funny 2 that ask a question" as two clips.
    asks = _clean_asks(data.get("asks"))
    if asks:
        spec.asks = asks
        spec.num_clips = sum(a["count"] for a in asks)
        spec.count_from_words = True
        spec.notes = [n for n in spec.notes
                      if not n.startswith(("clip count →", "num clips →"))]
        spec.notes.append(f"clip count → {spec.num_clips} (understood)")
        for a in asks:
            spec.notes.append(f"{a['count']} × {a['want']}")
    spec.reply = str(data.get("reply") or "")


def parse_layout_prompt(
    prompt: Optional[str],
    base: Optional[LayoutSpec] = None,
    use_llm: bool = True,
) -> LayoutSpec:
    """Build a LayoutSpec from free text. Always returns something renderable.

    Args:
        prompt: free-text instruction. Empty/None returns the defaults.
        base: spec to start from, so UI controls can seed the prompt parse.
        use_llm: consult the LLM for anything keywords missed.
    """
    spec = base or LayoutSpec()
    spec.notes = []

    if not prompt or not prompt.strip():
        spec.notes.append("no layout prompt — using defaults")
        return spec.validate()

    # The whole prompt doubles as editorial direction for the ranker. Framing
    # words in it are harmless noise there, and trying to subtract them would
    # cost the very nuance ("only the rage moments", "hooks that ask a
    # question") that makes the brief worth having.
    spec.brief = prompt.strip()

    resolved = _parse_keywords(prompt, spec)

    # The model reads every prompt, not only the ones the keywords missed:
    # a phrase list cannot tell "2 short funny ones" from "2 shorts", or know
    # that "make it feel chill" is a brief and "720 is fine" a setting. The
    # live preview asks without it while someone is still typing.
    if use_llm:
        try:
            _parse_with_llm(prompt, spec, resolved)
        except Exception as e:
            # A layout prompt is a convenience, never a hard dependency —
            # falling back to the keywords beats failing the whole render.
            # Only worth saying when the keywords got nothing either.
            if not resolved:
                spec.notes.append(f"could not interpret the prompt ({e}); kept defaults")

    if spec.apply_kind():
        spec.notes.append(f"framing → follows the face, for a {content_kinds.LABELS[spec.content_kind]}")

    # A prompt that only describes the moments ("hooks that ask a question")
    # sets nothing, and the reply already says what it understood.
    if not spec.notes and not spec.reply:
        spec.notes.append("nothing recognised in the prompt — using defaults")

    return spec.validate()
