"""Where the action is on screen, for zooms that follow gameplay.

Punch-ins follow speech, and a clip of gameplay nobody talks over has none to
follow (issue #43). What it does have is motion: a fight in one corner, a car
crossing the screen, the cursor dragging a box. This finds the moments where
the picture changes a lot *in one place*, and where that place is, so a zoom
can go toward it.

Some things are not action. Two are filtered out by how concentrated the
change is rather than how much of it there is:

  * A camera pan or a cut moves every pixel at once. Lots of change, spread
    evenly, so it scores low.
  * A static scene, a menu, a loading screen: little change anywhere.

And two by where it is. In a shooter the hands and the gun at the bottom of
the frame move all the time, and the scoreboard along the top ticks; neither
is where anything happens. Those bands are left out, and the aim is pulled
toward the middle, where the crosshair is.

The picture is read small (about 96 pixels across) a few times a second. A
30-second clip takes a couple of seconds, most of it decoding.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

# Samples per second. Enough to catch a burst that lasts half a second.
_RATE = 6.0
# The grid the frame is scored on, and the block a burst has to fit in.
_COLS, _ROWS = 5, 8
_BLOCK = 2
# Pixel change below this is compression noise and grain, not motion.
_NOISE = 10
# How concentrated a moment has to be (the share of all change inside the
# busiest block) and how strong (against the clip's own busy moments).
_MIN_SHARE = 0.3
_MIN_SCORE = 0.3
# Less change than this, per pixel of the small frame, is a blinking icon or
# a timer ticking, not something happening.
_MIN_CHANGE = 0.4
# A zoom per this many seconds at most, and never closer than this.
_EVERY = 7.0
_SPACING = 4.0
_MAX = 4
# How a zoom sits around the burst it follows, and how far in. Gentler than
# a zoom placed by hand: a guess should not take over the frame.
_LEAD, _HOLD = 0.5, 1.6
_LEVEL = 1.25
# The bands read for action, as fractions of the height: the HUD along the
# top and the weapon and hands along the bottom are left out.
_TOP, _BOTTOM = 0.08, 0.72
# How far the aim is pulled from the action toward the middle of the frame.
_TO_MIDDLE = 0.4


def _samples(path: str) -> Tuple[List[Tuple[float, float, float, float, float]], float]:
    """(time, change, share, x, y) a few times a second, and the duration."""
    import cv2  # type: ignore
    import numpy as np

    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        return [], 0.0
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    if not 5 <= fps <= 240:
        fps = 30.0
    step = max(1, int(round(fps / _RATE)))
    out: List[Tuple[float, float, float, float, float]] = []
    prev = None
    n = 0
    try:
        while True:
            if not cap.grab():
                break
            if n % step:
                n += 1
                continue
            ok, frame = cap.retrieve()
            t = n / fps
            n += 1
            if not ok or frame is None:
                continue
            h, w = frame.shape[:2]
            sw = 96
            sh = max(_ROWS, int(round(sw * h / max(1, w))))
            small = cv2.cvtColor(cv2.resize(frame, (sw, sh), interpolation=cv2.INTER_AREA),
                                 cv2.COLOR_BGR2GRAY)
            small = cv2.GaussianBlur(small, (3, 3), 0)
            if prev is None:
                prev = small
                continue
            diff = cv2.absdiff(small, prev).astype(np.float32)
            prev = small
            diff[diff < _NOISE] = 0
            diff[:int(sh * _TOP)] = 0
            diff[int(sh * _BOTTOM):] = 0
            total = float(diff.sum())
            if total <= 0:
                out.append((t, 0.0, 0.0, 0.5, 0.5))
                continue
            # Cell sums on the grid, then the busiest block of cells.
            ys = np.linspace(int(sh * _TOP), int(sh * _BOTTOM), _ROWS + 1).astype(int)
            xs = np.linspace(0, sw, _COLS + 1).astype(int)
            cells = np.array([[diff[ys[r]:ys[r + 1], xs[c]:xs[c + 1]].sum()
                               for c in range(_COLS)] for r in range(_ROWS)])
            best, at = -1.0, (0, 0)
            for r in range(_ROWS - _BLOCK + 1):
                for c in range(_COLS - _BLOCK + 1):
                    s = float(cells[r:r + _BLOCK, c:c + _BLOCK].sum())
                    if s > best:
                        best, at = s, (r, c)
            r, c = at
            block = diff[ys[r]:ys[r + _BLOCK], xs[c]:xs[c + _BLOCK]]
            # Where in the block, weighted by how much changed there.
            wy, wx = np.indices(block.shape)
            mass = float(block.sum()) or 1.0
            cx = (xs[c] + float((wx * block).sum()) / mass) / sw
            cy = (ys[r] + float((wy * block).sum()) / mass) / sh
            out.append((t, total / (sw * sh), best / total, float(cx), float(cy)))
    finally:
        cap.release()
    return out, n / fps


def find(path: str, max_zooms: Optional[int] = None) -> List[Dict]:
    """Zooms toward the action in a clip, on its own timeline.

    Each is {"start", "end", "level", "x", "y"} like autoedit.normalise_zooms.
    [] when nothing in the clip stands out, or the picture cannot be read.
    """
    try:
        samples, duration = _samples(path)
    except Exception as e:  # noqa: BLE001 -- a zoom is never worth failing a clip
        print(f"[action] could not read the picture ({e})", flush=True)
        return []
    if len(samples) < 4 or duration <= 1.5:
        return []

    # Measured against the clip's own concentrated moments only: a pan or a
    # flash changes a hundred times more and would make everything else look
    # still.
    changes = sorted(s[1] for s in samples if s[2] >= _MIN_SHARE and s[1] >= _MIN_CHANGE)
    if not changes:
        return []
    busy = changes[int(len(changes) * 0.9)] or changes[-1]
    # Strength against the clip's own busy moments, times how concentrated.
    scored = []
    for i, (t, change, share, x, y) in enumerate(samples):
        # A burst that holds counts for more than one frame of it: average
        # over the neighbours on each side.
        near = samples[max(0, i - 1):i + 2]
        strength = min(1.0, sum(s[1] for s in near) / len(near) / busy)
        conc = sum(s[2] for s in near) / len(near)
        if conc < _MIN_SHARE or change < _MIN_CHANGE:
            continue
        scored.append((strength * conc * 2, t, x, y))

    budget = max_zooms if max_zooms is not None else min(_MAX, max(1, int(duration // _EVERY)))
    picked: List[Tuple[float, float, float]] = []
    for score, t, x, y in sorted(scored, reverse=True):
        if score < _MIN_SCORE or len(picked) >= budget:
            break
        if any(abs(t - p[0]) < _SPACING for p in picked):
            continue
        # Aim at where the burst sat around this moment, not one frame of it.
        around = [(s[3], s[4]) for s in samples if abs(s[0] - t) <= 0.5 and s[2] >= _MIN_SHARE]
        if around:
            x = sorted(a[0] for a in around)[len(around) // 2]
            y = sorted(a[1] for a in around)[len(around) // 2]
        picked.append((t, x, y))

    zooms = []
    for t, x, y in sorted(picked):
        start = max(0.0, t - _LEAD)
        end = min(duration, t + _HOLD)
        if end - start < 0.8:
            continue
        x = 0.5 + (x - 0.5) * (1 - _TO_MIDDLE)
        y = 0.5 + (y - 0.5) * (1 - _TO_MIDDLE)
        zooms.append({"start": round(start, 2), "end": round(end, 2), "level": _LEVEL,
                      "x": round(float(min(1.0, max(0.0, x))), 3),
                      "y": round(float(min(1.0, max(0.0, y))), 3)})
    return zooms
