"""Burned-in captions, one word at a time.

Most short-form video is watched with the sound off, and the captions every
Shorts tool now burns in are not subtitles in the old sense: a few words at a
time, big, in the middle of the frame, with the word being spoken lit up as it
is said. That is what this writes, as an ASS script for libass -- the renderer
ffmpeg's `subtitles` filter already uses -- so it costs no new dependency.

Four looks, each a complete preset rather than a pile of knobs:

  bold   white, heavy, uppercase, the spoken word in yellow and a little larger
  punch  tall condensed type, two words at a time, the spoken word in green
  clean  sentence case on a soft dark box, five words at a time, no bounce
  comic  a comic-book face with a purple outline, the spoken word in gold

Three things can be put over a style without unpicking it: the typeface (any
of FONTS, sized to fill the style's line), the colour of the spoken word and
of the rest of the line, and where the words sit (POSITIONS). The style keeps
everything else -- that is what makes it a look.

The fonts ship with the app (assets/fonts), because a caption style that
depends on what is installed looks different on every PC that renders it.

Left to itself, where the words sit depends on the layout. On the stacked layout they go on
the seam between the webcam and the gameplay -- the one place that covers
neither the face nor the action. Everywhere else they sit in the lower middle,
above the band the apps cover with their own buttons and captions.

The clip's hook line goes across the top for its first couple of seconds, in
the same face on a dark box. The packaging step has always written one per
clip (`hook_text`) and until this nothing put it on screen: a line that tells
a stranger what they are about to see, before the moment has arrived, is the
on-screen text every growth playbook asks for in the first two seconds.
"""
from __future__ import annotations

import difflib
import re
import shutil
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

# How long the hook line stays up, and how long it may run before it is cut.
HOOK_SECONDS = 2.6
HOOK_CHARS = 60
# A title kept up the whole clip may run longer: two lines at the top.
TITLE_CHARS = 90

from .bundled import asset_dir

OFF = "off"
DEFAULT = "bold"

# Sizes are fractions of the shorter side of the frame, so a 1080x1920 Short
# and a 2160x3840 one get the same look rather than the same pixel count.
PRESETS: Dict[str, Dict] = {
    "bold": {
        "label": "Bold",
        "hint": "White, heavy, the spoken word in yellow",
        "font": "Montserrat Black", "file": "Montserrat-Black.ttf",
        "size": 0.084, "outline": 0.0095, "shadow": 0.004, "spacing": 0,
        "primary": "FFFFFF", "active": "FFE14D", "edge": "000000",
        "upper": True, "words": 3, "chars": 18, "pop": True, "box": False,
    },
    "punch": {
        "label": "Punch",
        "hint": "Tall type, two words at a time, the spoken word in green",
        "font": "Anton", "file": "Anton-Regular.ttf",
        "size": 0.112, "outline": 0.0085, "shadow": 0.006, "spacing": 1,
        "primary": "FFFFFF", "active": "4DFF7C", "edge": "000000",
        "upper": True, "words": 2, "chars": 14, "pop": True, "box": False,
    },
    "clean": {
        "label": "Clean",
        "hint": "Sentence case on a soft box, no bounce",
        "font": "Montserrat ExtraBold", "file": "Montserrat-ExtraBold.ttf",
        "size": 0.056, "outline": 0.013, "shadow": 0.0, "spacing": 0,
        "primary": "FFFFFF", "active": "FFD54A", "edge": "000000",
        "upper": False, "words": 5, "chars": 30, "pop": False, "box": True,
    },
    "comic": {
        "label": "Comic",
        "hint": "Comic-book type, purple outline, the spoken word in gold",
        "font": "Bangers", "file": "Bangers-Regular.ttf",
        "size": 0.104, "outline": 0.0095, "shadow": 0.005, "spacing": 2,
        "primary": "FFFFFF", "active": "FFD43B", "edge": "3B1F6E",
        "upper": True, "words": 3, "chars": 18, "pop": True, "box": False,
    },
}

CHOICES = (OFF, *PRESETS)

# Typefaces any style can be drawn in instead of its own. The style still
# decides everything else -- case, words per line, the pop, the box -- so a
# font is a change of face, not of look.
#
# The numbers are measured from libass's own renders, not from the font
# files: libass sizes text by a face's line height, which some faces (Bungee)
# set far taller than their letters, so the same Fontsize draws them at very
# different sizes. `width` is how wide a run of capitals and of lower case
# sets at Fontsize 1, `cap` how tall a capital stands, and `em` the CSS
# font-size that matches Fontsize 1, so the preview draws what the render will.
FONTS: Dict[str, Dict] = {
    "montserrat": {"label": "Montserrat", "font": "Montserrat Black",
                   "file": "Montserrat-Black.ttf",
                   "width": (11.26, 9.51), "cap": 0.47, "em": 0.639},
    "anton": {"label": "Anton", "font": "Anton", "file": "Anton-Regular.ttf",
              "width": (6.50, 6.37), "cap": 0.51, "em": 0.578},
    "bebas": {"label": "Bebas Neue", "font": "Bebas Neue",
              "file": "BebasNeue-Regular.ttf",
              "width": (7.10, 7.10), "cap": 0.56, "em": 0.767},
    "poppins": {"label": "Poppins", "font": "Poppins Black",
                "file": "Poppins-Black.ttf",
                "width": (8.97, 7.94), "cap": 0.41, "em": 0.565},
    "archivo": {"label": "Archivo Black", "font": "Archivo Black",
                "file": "ArchivoBlack-Regular.ttf",
                "width": (13.54, 10.99), "cap": 0.53, "em": 0.739},
    "lilita": {"label": "Lilita One", "font": "Lilita One",
               "file": "LilitaOne-Regular.ttf",
               "width": (12.54, 9.92), "cap": 0.63, "em": 0.872},
    "luckiest": {"label": "Luckiest Guy", "font": "Luckiest Guy",
                 "file": "LuckiestGuy-Regular.ttf",
                 "width": (11.36, 11.32), "cap": 0.60, "em": 0.816},
    "bangers": {"label": "Bangers", "font": "Bangers", "file": "Bangers-Regular.ttf",
                "width": (5.80, 5.79), "cap": 0.44, "em": 0.568},
    "marker": {"label": "Permanent Marker", "font": "Permanent Marker",
               "file": "PermanentMarker-Regular.ttf",
               "width": (11.78, 9.65), "cap": 0.54, "em": 0.698},
    "bungee": {"label": "Bungee", "font": "Bungee", "file": "Bungee-Regular.ttf",
               "width": (6.64, 6.64), "cap": 0.30, "em": 0.386},
}
# Every bundled face by file, the styles' own included, for sizing a swap.
_METRICS = {"Montserrat-ExtraBold.ttf": {"width": (11.12, 9.31), "cap": 0.47, "em": 0.639},
            **{f["file"]: f for f in FONTS.values()}}

# Where the captions sit, when not left to the layout. Top stays below the
# hook line; bottom is the layout's own low place, clear of the apps' UI.
POSITIONS = ("auto", "top", "middle", "bottom")

# How big the words are, over the style's own size. Asked for by testers who
# found Bold too big over a busy game and Clean too small on a phone. The
# style's line is shortened to match, so bigger words wrap onto fewer per
# line rather than running off the sides.
SIZES: Dict[str, float] = {"s": 0.8, "m": 1.0, "l": 1.2, "xl": 1.4}
SIZE_LABELS = {"s": "Small", "m": "Medium", "l": "Large", "xl": "Huge"}
_TOP, _MIDDLE = 0.27, 0.5

# Colours offered for the spoken word and for the rest of the line. Any
# other RRGGBB works too; these are the ones the picker shows.
HIGHLIGHTS = ("FFE14D", "4DFF7C", "FF4D4D", "4DD2FF", "FF5CC8", "FF9A3C", "FFFFFF")
TEXT_COLOURS = ("FFFFFF", "FFE14D", "4DD2FF", "000000")

# A pause this long between two words starts a new caption: the line on
# screen should end when the sentence does, not wait for the next one.
_BREAK_GAP = 0.45
# Hold a caption this long after its last word unless the next one is due.
_HOLD = 0.25
# Closer than this, two captions are joined edge to edge instead of blinking
# off and on again.
_JOIN_GAP = 0.6

# Scripts written without spaces between words. Whisper hands these back one
# character or morpheme at a time, and joining them with spaces is wrong.
_NO_SPACES = re.compile(r"[぀-ヿ㐀-鿿豈-﫿฀-๿]")


def normalise(value: Optional[str]) -> str:
    """A caption style this module knows, or `off`."""
    v = str(value or "").strip().lower()
    if v in ("", "none", "no", "false", "0"):
        return OFF
    return v if v in CHOICES else DEFAULT


def options() -> List[Dict]:
    """The styles, for the interface to offer."""
    return [{"value": OFF, "label": "Off", "hint": "No captions on the video"}] + [
        {"value": k, "label": p["label"], "hint": p["hint"]} for k, p in PRESETS.items()
    ]


def font_options() -> List[Dict]:
    """The faces a style can be swapped to, for the interface to offer."""
    return [{"value": k, "label": f["label"], "file": f["file"],
             "width": f["width"], "cap": f["cap"], "em": f["em"]}
            for k, f in FONTS.items()]


def fit(own_file: str, face: Dict, upper: bool) -> float:
    """How much to scale a style's size by when it is drawn in `face`.

    Enough to set the same width of line the style was tuned for, but never
    so much that a condensed face stands more than a third taller than the
    style's own capitals -- and never so little that the words shrink away.
    """
    own = _METRICS.get(own_file)
    if not own:
        return 1.0
    side = 0 if upper else 1
    wide = own["width"][side] / face["width"][side]
    tall = 1.3 * own["cap"] / face["cap"]
    return round(max(0.75, min(wide, tall, 2.0)), 3)


def normalise_font(value: Optional[str]) -> str:
    """A font this module knows, or "" for the style's own."""
    v = str(value or "").strip().lower()
    return v if v in FONTS else ""


def normalise_colour(value: Optional[str]) -> str:
    """An RRGGBB colour in capitals, or "" for the style's own."""
    v = str(value or "").strip().lstrip("#").upper()
    return v if re.fullmatch(r"[0-9A-F]{6}", v) else ""


def normalise_position(value: Optional[str]) -> str:
    v = str(value or "").strip().lower()
    return v if v in POSITIONS else "auto"


def normalise_size(value: Optional[str]) -> str:
    """One of SIZES, "m" (the style's own) when unset or unknown."""
    v = str(value or "").strip().lower()
    v = {"small": "s", "medium": "m", "normal": "m", "large": "l", "big": "l",
         "huge": "xl", "extra large": "xl", "xxl": "xl"}.get(v, v)
    return v if v in SIZES else "m"


def caption_y(layout: str, aspect_ratio: str, cam_panel_fraction: float,
              position: str = "auto") -> float:
    """Where the middle of the caption goes, as a fraction of frame height."""
    if position == "top":
        return _TOP
    if position == "middle":
        return _MIDDLE
    if layout == "stacked" and position != "bottom":
        # The seam between the two panels.
        return max(0.2, min(0.8, float(cam_panel_fraction)))
    if aspect_ratio == "16:9":
        return 0.82
    if aspect_ratio in ("1:1", "4:5"):
        return 0.78
    # 9:16: above the bottom fifth, where every app puts its own UI.
    return 0.70


def look(style: str, font: str = "", colour: str = "", text_colour: str = "",
         size: str = "m", box: bool = True) -> Dict:
    """A style's preset with the face and colours someone chose put over it.

    `box` off takes the dark box off a boxed style and outlines its letters
    instead, the way the other styles stay readable over a bright picture.

    A swapped face is sized by fit(). Dark text gets a light edge, and
    on the boxed style a light box, so it never sits black on black.
    """
    preset = dict(PRESETS.get(style) or {})
    if not preset:
        return preset
    face = FONTS.get(normalise_font(font))
    if face and face["file"] != preset["file"]:
        preset.update(font=face["font"], file=face["file"],
                      size=round(preset["size"] * fit(preset["file"], face, preset["upper"]), 4))
    colour, text_colour = normalise_colour(colour), normalise_colour(text_colour)
    if colour:
        preset["active"] = colour
    if text_colour:
        preset["primary"] = text_colour
    if _dark(preset["primary"]):
        preset["edge"] = "FFFFFF"
        preset["box_colour"] = "F2F2F2"
    if preset["box"] and not box:
        # On the boxed style "outline" is the box's padding, not a letter edge.
        preset.update(box=False, outline=0.0075, shadow=0.003)
    scale = SIZES[normalise_size(size)]
    if scale != 1.0:
        for k in ("size", "outline", "shadow"):
            preset[k] = round(preset[k] * scale, 4)
        # The same width of line at the new size: fewer letters fit across.
        preset["chars"] = max(8, int(round(preset["chars"] / scale)))
        if scale > 1.0:
            preset["words"] = max(1, min(preset["words"],
                                         int(round(preset["words"] / scale + 0.25))))
    return preset


def _dark(hex_rgb: str) -> bool:
    r, g, b = (int(hex_rgb[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b < 90


def font_file(style: str, font: str = "") -> Optional[Path]:
    """The bundled font file a style is drawn in, if this copy has it."""
    preset = look(style, font)
    folder = asset_dir("fonts")
    if not preset or folder is None:
        return None
    path = folder / preset["file"]
    return path if path.exists() else None


def copy_font(style: str, dest_dir: Path, font: str = "") -> bool:
    """Put a style's font where libass will be told to look. False if absent."""
    src = font_file(style, font)
    if src is None:
        return False
    dest_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest_dir / src.name)
    return True


# --- words into captions ---------------------------------------------------

def _clean(word: str, preset: Dict) -> str:
    text = str(word or "").strip()
    # Nothing in a caption can be allowed to read as an override block or a
    # line break to libass.
    text = text.replace("\\", "/").replace("{", "(").replace("}", ")")
    if preset["upper"]:
        # The big styles read as shouted words, and a trailing comma or full
        # stop on a shouted word only looks like a smudge. ! and ? stay: they
        # are how the line was said.
        text = text.rstrip(",.;:")
        text = text.upper()
    return text


# Hebrew, Arabic (with Syriac, Thaana and the presentation forms), and the
# punctuation those scripts put at a word's end.
_RTL = re.compile(r"[\u0590-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFF]")
_LTR = re.compile(r"[A-Za-z\u00C0-\u024F\u0370-\u03FF\u0400-\u04FF]")
_TRAILING_MARKS = re.compile(r"([.!?,;:\u061F\u060C\u061B\u06D4\u2026]+)$")


def _rtl_line(chunk: List[Dict]) -> bool:
    """Whether a caption line reads right to left: more of its letters do."""
    text = "".join(w["text"] for w in chunk)
    return len(_RTL.findall(text)) > len(_LTR.findall(text))


def _visual_order(chunk: List[Dict]) -> List[int]:
    """The order to lay a right-to-left line's words out in, left to right.

    Each word is its own run of text in the script (the lit word needs its own
    colour), and libass orders the runs left to right whatever the script --
    so Arabic captions came out back to front. The runs are put in reverse
    here instead. A stretch of non-RTL words ("GTA 6") keeps its own order
    inside the line, as it would on the page.
    """
    groups: List[List[int]] = []
    last_rtl = None
    for i, w in enumerate(chunk):
        rtl = bool(_RTL.search(w["text"]))
        if rtl or last_rtl is not False:
            groups.append([i])
        else:
            groups[-1].append(i)
        last_rtl = rtl
    return [i for g in reversed(groups) for i in g]


def _rtl_word(text: str) -> str:
    """An RTL word's closing marks moved to where they show on its left.

    Each word is laid out on its own, left to right, so "!" after Arabic would
    sit on the word's right -- its start, not its end.
    """
    m = _TRAILING_MARKS.search(text)
    if not m or m.start() == 0:
        return text
    return m.group(1) + text[:m.start()]


def _joiner(words: List[Dict]) -> str:
    sample = "".join(str(w.get("word", "")) for w in words[:40])
    if not sample:
        return " "
    return "" if len(_NO_SPACES.findall(sample)) > len(sample) * 0.3 else " "


def chunk_words(words: List[Dict], max_words: int, max_chars: int,
                joiner: str = " ") -> List[List[Dict]]:
    """Group words into the lines shown one at a time.

    A line ends at its word limit, at its width limit, after a word that ends
    a clause, or before a pause -- whichever comes first.
    """
    chunks: List[List[Dict]] = []
    cur: List[Dict] = []
    width = 0
    for w in words:
        text = str(w.get("text", w.get("word", "")))
        if cur:
            gap = float(w["start"]) - float(cur[-1]["end"])
            too_long = width + len(joiner) + len(text) > max_chars
            if len(cur) >= max_words or too_long or gap > _BREAK_GAP:
                chunks.append(cur)
                cur, width = [], 0
        cur.append(w)
        width += (len(joiner) if len(cur) > 1 else 0) + len(text)
        if _TRAILING_MARKS.search(str(w.get("word", ""))):
            chunks.append(cur)
            cur, width = [], 0
    if cur:
        chunks.append(cur)
    return chunks


def _ass_time(t: float) -> str:
    cs = max(0, int(round(t * 100)))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, cs = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _ass_colour(hex_rgb: str, alpha: int = 0) -> str:
    r, g, b = hex_rgb[0:2], hex_rgb[2:4], hex_rgb[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


# --- text of your own -------------------------------------------------------
#
# Words someone puts on a clip that are not the captions or the title: a
# Twitch name along the bottom, a line of meme text, a note (issue #43). Each
# one is a box of its own with a place, a size, a face, a colour and the
# seconds it is up, drawn in the same pass as the captions.

LAYERS_MAX = 8
LAYER_CHARS = 90
# Fractions of the frame's shorter side, like the caption styles.
LAYER_SIZES = {"s": 0.042, "m": 0.06, "l": 0.085, "xl": 0.12}
LAYER_FONT = "montserrat"


def _layer_number(value, low: float, high: float, default: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    if v != v:  # NaN
        return default
    return max(low, min(high, v))


def normalise_layers(layers) -> List[Dict]:
    """The text boxes worth drawing, cleaned up. [] for anything unusable.

    `x` and `y` are the centre of the box as fractions of the frame, `start`
    and `end` seconds on the clip's edited timeline, and `end` None for "until
    the clip ends".
    """
    out: List[Dict] = []
    if not isinstance(layers, list):
        return out
    for raw in layers:
        if not isinstance(raw, dict):
            continue
        text = re.sub(r"\s+", " ", str(raw.get("text") or "")).strip()[:LAYER_CHARS]
        if not text:
            continue
        size = str(raw.get("size") or "m").strip().lower()
        font = normalise_font(raw.get("font")) or LAYER_FONT
        start = _layer_number(raw.get("start"), 0.0, 36000.0, 0.0)
        end = raw.get("end")
        end = None if end in (None, "") else _layer_number(end, 0.0, 36000.0, 0.0)
        if end is not None and end - start < 0.1:
            end = None if end <= 0 else start + 0.1
        out.append({
            "text": text,
            "x": round(_layer_number(raw.get("x"), 0.05, 0.95, 0.5), 4),
            "y": round(_layer_number(raw.get("y"), 0.03, 0.97, 0.9), 4),
            "size": size if size in LAYER_SIZES else "m",
            "font": font,
            "color": normalise_colour(raw.get("color")) or "FFFFFF",
            "start": round(start, 2),
            "end": None if end is None else round(end, 2),
        })
        if len(out) >= LAYERS_MAX:
            break
    return out


def _layer_safe(text: str) -> str:
    """Text libass will draw as typed, not read as its own override codes."""
    return text.replace("\\", "/").replace("{", "(").replace("}", ")")


def layer_events(layers: List[Dict], width: int, height: int, length: float) -> List[str]:
    """ASS events for normalise_layers() output, in the "Txt" style."""
    base = min(width, height)
    events: List[str] = []
    for layer in layers:
        start = float(layer["start"])
        end = length if layer.get("end") is None else min(float(layer["end"]), length)
        if end - start < 0.1:
            continue
        face = FONTS.get(layer["font"]) or FONTS[LAYER_FONT]
        size = max(12, int(round(base * LAYER_SIZES[layer["size"]])))
        x = int(round(width * float(layer["x"])))
        y = int(round(height * float(layer["y"])))
        colour = layer["color"]
        edge = "FFFFFF" if _dark(colour) else "000000"
        bord = round(size * 0.09, 1)
        # A box near a side grows away from it, not off the frame.
        fx = float(layer["x"])
        align = 4 if fx < 0.34 else 6 if fx > 0.66 else 5
        tags = (f"\\an{align}\\pos({x},{y})\\fn{face['font']}\\fs{size}"
                f"\\1c{_ass_colour(colour)}\\3c{_ass_colour(edge)}"
                f"\\bord{bord}\\shad{round(size * 0.04, 1)}\\fad(120,120)")
        events.append(f"Dialogue: 2,{_ass_time(start)},{_ass_time(end)},Txt,,0,0,0,,"
                      f"{{{tags}}}{_layer_safe(layer['text'])}")
    return events


def copy_layer_fonts(layers: List[Dict], dest_dir: Path) -> bool:
    """Put every face the text boxes use where libass will look."""
    copied = False
    for key in {layer["font"] for layer in layers}:
        face = FONTS.get(key)
        if not face:
            continue
        src = font_file(DEFAULT, key)
        if src is None:
            continue
        dest_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest_dir / src.name)
        copied = True
    return copied


def build_ass(words: List[Dict], style: str, width: int, height: int,
              y_frac: float, hook: str = "",
              hook_windows: Sequence[Tuple[float, float]] = (),
              font: str = "", colour: str = "", text_colour: str = "",
              hook_chars: int = HOOK_CHARS, size: str = "m",
              layers: Sequence[Dict] = (), length: float = 0.0,
              box: bool = True) -> str:
    """An ASS script that captions `words` in `style`. "" when there is nothing
    to say.

    `hook` is the clip's on-screen hook line, shown across the top during each
    of `hook_windows` (clip seconds). More than one window when a cold open
    will be put on the front afterwards: the replayed slice has to carry the
    line too, or the viewer's first second would be the one without it.

    `font`, `colour` and `text_colour` swap the style's face, the spoken
    word's colour and the rest of the line's -- see look().
    """
    preset = look(style, font, colour, text_colour, size, box)
    if not preset:
        return ""

    words = [dict(w, text=_clean(w.get("word", ""), preset)) for w in words or []]
    words = [w for w in words if w["text"]]
    hook = re.sub(r"\s+", " ", (hook or "").replace("{", "(").replace("}", ")")
                  .replace("\\", "/")).strip()
    if len(hook) > hook_chars:
        # On a word, not through one.
        hook = hook[:hook_chars].rsplit(" ", 1)[0].rstrip(" ,;:-|")
    windows = [(a, b) for a, b in hook_windows if b - a > 0.2] if hook else []
    extra = layer_events(list(layers), width, height, length) if layers else []
    if not words and not windows and not extra:
        return ""

    base = min(width, height)
    size = max(12, int(round(base * preset["size"])))
    outline = round(base * preset["outline"], 1)
    shadow = round(base * preset["shadow"], 1)
    margin = int(round(width * 0.07))
    primary = _ass_colour(preset["primary"])
    active = _ass_colour(preset["active"])
    edge = _ass_colour(preset["edge"])
    # The box is opaque on purpose. libass draws one per run of text, and the
    # lit word is its own run, so a see-through box shows a darker patch
    # wherever two of them overlap.
    back = (_ass_colour(preset.get("box_colour", "141414"), 0x00) if preset["box"]
            else _ass_colour("000000", 0x80))
    border_style = 3 if preset["box"] else 1

    joiner = _joiner(words)
    chunks = chunk_words(words, preset["words"],
                         max(6, preset["chars"] // (2 if not joiner else 1)), joiner)

    x = width // 2
    y = int(round(height * y_frac))
    pos = f"\\an5\\pos({x},{y})"

    events: List[str] = []
    for n, chunk in enumerate(chunks):
        chunk_end = float(chunk[-1]["end"]) + _HOLD
        if n + 1 < len(chunks):
            nxt = float(chunks[n + 1][0]["start"])
            chunk_end = nxt if nxt - float(chunk[-1]["end"]) < _JOIN_GAP else min(chunk_end, nxt)

        rtl = _rtl_line(chunk)
        order = _visual_order(chunk) if rtl else list(range(len(chunk)))
        for k, w in enumerate(chunk):
            start = float(w["start"]) if k else float(chunk[0]["start"])
            end = float(chunk[k + 1]["start"]) if k + 1 < len(chunk) else chunk_end
            if end - start < 0.02:
                continue
            parts = []
            for j in order:
                other = chunk[j]
                text = _rtl_word(other["text"]) if rtl and _RTL.search(other["text"]) \
                    else other["text"]
                if j == k:
                    lit = f"\\1c{active}"
                    if preset["pop"]:
                        lit += "\\t(0,70,\\fscx116\\fscy116)\\t(70,150,\\fscx108\\fscy108)"
                    parts.append(f"{{{lit}}}{text}{{\\1c{primary}\\fscx100\\fscy100}}")
                elif rtl:
                    # Its own run too, so libass cannot reorder words inside it
                    # on top of the order set here.
                    parts.append(f"{{\\1c{primary}}}{text}")
                else:
                    parts.append(text)
            lead = f"{{{pos}" + ("\\fad(60,0)" if k == 0 else "") + "}"
            events.append(
                f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Cap,,0,0,0,,"
                f"{lead}{joiner.join(parts)}"
            )

    # The hook line: the preset's face, sentence case, on a dark box across
    # the top. Its own layer, so it never trades places with a caption.
    hook_size = max(12, int(round(base * 0.06)))
    for a, b in windows:
        events.append(
            f"Dialogue: 1,{_ass_time(a)},{_ass_time(b)},Hook,,0,0,0,,"
            f"{{\\fad(80,200)}}{hook}"
        )

    events.extend(extra)
    if not events:
        return ""

    # With the box off, the hook line gets a letter edge like the captions'.
    hook_look = (f"3,{round(hook_size * 0.32, 1)},0" if box
                 else f"1,{round(hook_size * 0.14, 1)},{round(hook_size * 0.05, 1)}")
    hook_edge = _ass_colour("141414", 0x30) if box else _ass_colour("000000")

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {width}\n"
        f"PlayResY: {height}\n"
        "WrapStyle: 0\n"
        "ScaledBorderAndShadow: yes\n"
        "YCbCr Matrix: TV.709\n"
        "\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
        "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding\n"
        f"Style: Cap,{preset['font']},{size},{primary},{primary},"
        f"{edge if not preset['box'] else back},{back},0,0,0,0,100,100,"
        f"{preset['spacing']},0,{border_style},{outline},{shadow},5,{margin},{margin},0,1\n"
        f"Style: Hook,{preset['font']},{hook_size},{_ass_colour('FFFFFF')},"
        f"{_ass_colour('FFFFFF')},{hook_edge},{hook_edge},"
        f"0,0,0,0,100,100,0,0,{hook_look},8,{margin},{margin},"
        f"{int(round(height * 0.06))},1\n"
        f"Style: Txt,Montserrat Black,{max(12, int(round(base * 0.06)))},"
        f"{_ass_colour('FFFFFF')},{_ass_colour('FFFFFF')},{_ass_colour('000000')},"
        f"{_ass_colour('000000', 0x80)},0,0,0,0,100,100,0,0,1,2,1,5,0,0,0,1\n"
        "\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    return header + "\n".join(events) + "\n"


# --- fixing the words ---------------------------------------------------------

def _key(word: str) -> str:
    return re.sub(r"[^\w']+", "", str(word or "").lower())


# How far into the clip speech is compared with the hook line. Longer than the
# line is up for, because the sentence it repeats can still be going.
_REPEAT_WITHIN = HOOK_SECONDS + 3.0


def repeats(line: str, said: str) -> bool:
    """Is `line` just the words of `said`? Punctuation and case don't count.

    Most of its words, in order, is enough: a model copying the opening line
    often tidies a word or two on the way.
    """
    a = [k for k in map(_key, (line or "").split()) if k]
    b = [k for k in map(_key, (said or "").split()) if k]
    if not a or not b:
        return False
    if len(a) < 3:
        # One or two words prove little unless they are the whole of both.
        # Languages written without spaces land here as one long "word".
        whole = "".join(a)
        return a == b or (len(whole) >= 6 and not whole.isascii() and whole in "".join(b))
    same = sum(m.size for m in
               difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
    return same / len(a) >= 0.75


def repeats_opening(line: str, words: List[Dict]) -> bool:
    """Would a hook line show the same words as the captions under it?"""
    early = [w for w in words or [] if float(w.get("start") or 0.0) < _REPEAT_WITHIN]
    return repeats(line, plain_text(early)) if early else False


def plain_text(words: List[Dict]) -> str:
    """The words as the person fixing them sees them: one line of text."""
    joiner = _joiner(words)
    return joiner.join(str(w.get("word", "")).strip() for w in words).strip()


def retime(words: List[Dict], text: str) -> List[Dict]:
    """Put corrected text back on the timings Whisper heard it at.

    Whisper gets a name or a word wrong; the person fixing it types the line
    as it should read. The two are aligned word by word: words that did not
    change keep their exact timing (with the new spelling or punctuation),
    and a stretch that was rewritten -- one word for two, a name for a
    mishearing -- has its new words spread evenly over the time the old ones
    took. A deleted word simply drops out.
    """
    if not words:
        return []
    joiner = _joiner(words)
    tokens = list(text.strip()) if not joiner else text.split()
    tokens = [t for t in tokens if t.strip()]
    if not tokens:
        return []

    old = [_key(w.get("word")) for w in words]
    new = [_key(t) for t in tokens]
    out: List[Dict] = []
    matcher = difflib.SequenceMatcher(None, old, new, autojunk=False)
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op == "equal":
            for k in range(i2 - i1):
                out.append({**words[i1 + k], "word": tokens[j1 + k]})
            continue
        if op == "delete" or j2 == j1:
            continue
        if i2 > i1:
            start, end = float(words[i1]["start"]), float(words[i2 - 1]["end"])
        else:
            # Words added where nothing was heard: the gap between neighbours,
            # or a short slot at the edge of the clip.
            start = float(words[i1 - 1]["end"]) if i1 > 0 else max(
                0.0, float(words[0]["start"]) - 0.3)
            end = float(words[i1]["start"]) if i1 < len(words) else start + 0.3 * (j2 - j1)
            if end - start < 0.1 * (j2 - j1):
                end = start + 0.1 * (j2 - j1)
        step = (end - start) / (j2 - j1)
        for k in range(j2 - j1):
            out.append({"start": round(start + k * step, 3),
                        "end": round(start + (k + 1) * step, 3),
                        "word": tokens[j1 + k]})
    out.sort(key=lambda w: w["start"])
    return out
