"""Where a clip's crop window sits, and putting it somewhere by hand.

Every layout cuts a vertical window out of a wider source. Where that window
goes is decided automatically -- following a face, centring, or nudging the
gameplay away from the webcam -- and automatic is sometimes wrong: the face
follow locks onto the wrong person, the centre crop cuts the action in half,
the gameplay panel shows the empty side of the screen. Every clipping tool's
reviews say the same thing about this, and the fix people ask for is the
obvious one: let me drag the window to where it should be.

A position set by hand is stored on the clip as a fraction of the window's
travel -- 0 is flush left (or top), 1 flush right (or bottom), 0.5 centred --
so it means the same thing whatever resolution the clip is rendered at, and
survives every later re-render of the clip: a trim, a caption fix, a retry.

What the window covers depends on the layout. On the face-follow and centre
layouts it is the whole picture. On the webcam-over-gameplay layout the
webcam panel is found automatically, and the window is the gameplay panel
under it -- which is the part that is usually wrong, because the game's action
is not always in the middle of the screen.
"""
from __future__ import annotations

from typing import Dict, Optional, Tuple

PICTURE = "picture"
GAMEPLAY = "gameplay"

# The caption's height as a fraction of the frame, when it is set by hand.
# Not above a quarter of the way down: the clip's hook line sits across the
# top for its first seconds, and a caption moved up there would sit on it.
CAPTION_Y_MIN = 0.25
CAPTION_Y_MAX = 0.88


def _clamp01(v: float) -> float:
    return 0.0 if v < 0 else (1.0 if v > 1 else float(v))


def normalise(frame) -> Optional[Dict[str, float]]:
    """A stored frame position, cleaned up, or None for "automatic"."""
    if not isinstance(frame, dict):
        return None
    out: Dict[str, float] = {}
    for key in ("x", "y"):
        v = frame.get(key)
        if v is None:
            continue
        try:
            out[key] = round(_clamp01(float(v)), 4)
        except (TypeError, ValueError):
            continue
    return out or None


def caption_y(value) -> Optional[float]:
    """A caption height set by hand, kept clear of the hook line; or None."""
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return round(max(CAPTION_Y_MIN, min(CAPTION_Y_MAX, v)), 4)


def picture_window(src_w: int, src_h: int, out_w: int, out_h: int) -> Tuple[int, int]:
    """The largest window at the output's shape that fits inside the source."""
    target = out_w / out_h
    if target < src_w / src_h:
        h = src_h
        w = int(h * target)
    else:
        w = src_w
        h = int(w / target)
    return max(2, min(src_w, w - w % 2)), max(2, min(src_h, h - h % 2))


def gameplay_window(src_w: int, src_h: int, out_w: int, out_h: int,
                    cam_panel_fraction: float) -> Tuple[int, int]:
    """The window the gameplay panel is cut from, under a webcam.

    The largest one at the panel's shape: full height on an ordinary wide
    recording, less than that when the source is narrower than the panel.
    Keeping the full height there would stretch the picture sideways.
    """
    cam_h = int(out_h * cam_panel_fraction)
    cam_h -= cam_h % 2
    game_h = max(2, out_h - cam_h)
    return picture_window(src_w, src_h, out_w, game_h)


def can_split(src_w: int, src_h: int, out_w: int, out_h: int) -> bool:
    """Whether webcam-over-gameplay makes sense without someone asking for it
    by marking the webcam.

    The layout exists to turn a wide stream into a tall clip. A wide clip cut
    in two has panels 3 to 4 times wider than tall, which no face fits in. An
    upright or square recording is a camera, not a game with a webcam in the
    corner, so a small "face" found in one is a wrong detection.
    """
    return out_w <= out_h and src_w >= src_h * 1.2


def shown_layout(layout: str, info) -> str:
    """The layout a clip really came out with, for placing things on it.

    Webcam-over-gameplay falls back to a single picture when there is no
    webcam to stack. A caption put on the seam then lands across the middle of
    someone's face, because there is no seam.
    """
    if layout != "stacked" or not isinstance(info, dict) or info.get("panel") != PICTURE:
        return layout
    cam = info.get("cam")
    return "facetrack" if isinstance(cam, dict) and cam.get("full_frame") else "center"


def place(frame: Optional[Dict[str, float]], src_w: int, src_h: int,
          win_w: int, win_h: int, default: Tuple[int, int]) -> Tuple[int, int]:
    """The window's top-left corner: from `frame` where it says, else `default`."""
    x, y = default
    frame = normalise(frame) or {}
    if "x" in frame:
        x = int(round(frame["x"] * max(0, src_w - win_w)))
    if "y" in frame:
        y = int(round(frame["y"] * max(0, src_h - win_h)))
    x = max(0, min(max(0, src_w - win_w), x))
    y = max(0, min(max(0, src_h - win_h), y))
    return x & ~1, y & ~1


def fraction(pos: int, src: int, win: int) -> float:
    """A window position in pixels as the stored 0-1 fraction of its travel."""
    travel = src - win
    return round(_clamp01(pos / travel), 4) if travel > 0 else 0.5


def summary(layout_info) -> Optional[Dict]:
    """What a render says about its framing, small enough to keep on the clip.

    `layout_info` is what a renderer returned for the clip. Only what the
    frame editor needs survives: which panel the window was, and where the
    automatic choice put it, as a fraction, when that is a single place.
    """
    if not isinstance(layout_info, dict):
        return None
    out: Dict = {"panel": layout_info.get("panel") or PICTURE}
    for key in ("x", "y"):
        if isinstance(layout_info.get(key), (int, float)):
            out[key] = round(float(layout_info[key]), 4)
    if layout_info.get("manual"):
        out["manual"] = True
    cam = layout_info.get("cam")
    if out["panel"] == GAMEPLAY and isinstance(cam, dict):
        # Where the webcam was found, so the editor can show it is taken care
        # of and only the game underneath is being placed.
        out["cam"] = {k: int(cam[k]) for k in ("x", "y", "w", "h")
                      if isinstance(cam.get(k), (int, float))}
    return out


def normalise_cam(cam) -> Optional[Dict[str, float]]:
    """A webcam rectangle marked by hand, as fractions of the source, or None.

    Fractions rather than pixels, like a frame position: the same mark means
    the same place whatever size the source was downloaded at. Anything too
    small to hold a face, or not a rectangle at all, is no mark.
    """
    if not isinstance(cam, dict):
        return None
    try:
        x, y = _clamp01(float(cam["x"])), _clamp01(float(cam["y"]))
        w, h = float(cam["w"]), float(cam["h"])
    except (KeyError, TypeError, ValueError):
        return None
    w, h = min(w, 1.0 - x), min(h, 1.0 - y)
    if w < 0.03 or h < 0.03:
        return None
    return {"x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4)}


def cam_crop(cam: Dict[str, float], src_w: int, src_h: int,
             panel_aspect: float) -> Dict:
    """The crop of a marked webcam that fills the panel without stretching.

    As much of the marked area as fits at the panel's aspect, centred across
    and held a little high, where the face is in a webcam -- the same anchor
    the automatic search frames on.
    """
    X, Y = cam["x"] * src_w, cam["y"] * src_h
    W, H = cam["w"] * src_w, cam["h"] * src_h
    if W / max(1.0, H) > panel_aspect:
        cw, ch = H * panel_aspect, H
    else:
        cw, ch = W, W / panel_aspect
    cx = X + (W - cw) / 2
    cy = Y + (H - ch) * 0.42
    cw, ch = int(cw) - int(cw) % 2, int(ch) - int(ch) % 2
    cx, cy = int(cx) - int(cx) % 2, int(cy) - int(cy) % 2
    cx, cy = max(0, min(src_w - cw, cx)), max(0, min(src_h - ch, cy))
    mid_x, mid_y = X + W / 2, Y + H / 2
    corner = ("top" if mid_y < src_h / 2 else "bottom") + "-" + (
        "left" if mid_x < src_w / 2 else "right")
    return {"x": cx, "y": cy, "w": max(2, cw), "h": max(2, ch),
            "detections": 0, "samples": 0, "borders": [], "corner": corner,
            "full_frame": False, "marked": True}
