"""Music under a clip, and sound effects on its beats.

Three testers asked for sound: a music bed, the whoosh-and-pop most short-form
edits carry, and their own meme sounds. All of it is mixed into the edit's one
encode (autoedit.build_filter), so it costs no extra pass over the picture.

Music comes from a folder the creator fills -- ClipMint ships no tracks, since
nothing it could ship would be safe from a copyright claim on every platform.
Each clip gets one track, picked from the clip's place in the video so a
re-render keeps the track it had, and the track is pushed down while anyone
speaks (sidechain compression), the way an editor rides a fader.

Effects are made by ffmpeg itself, so there is nothing to download:

  whoosh  on each punch-in, a fraction early, so the zoom lands on it
  pop     on each emoji
  boom    on the clip's loudest moment

A file in the sounds folder named after one of those replaces it. Any other
file there is a meme sound, played when its name is said: "bruh.mp3" goes off
on "bruh", "no way.wav" on "no way", "lets go.mp3" on "let's go".

Both folders belong to the channel profile, like the logo.
"""
from __future__ import annotations

import os
import re
import zlib
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import profiles

AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".opus")

# Every track is first brought to one loudness (-16 LUFS, what most music
# is mastered near), then set this far under it -- so "medium" means the same
# thing for a quiet acoustic track and a brickwalled one. Speech in a clip
# sits around -20, so medium music lands about 10 dB under the voice before
# the ducking takes it lower.
MUSIC_LEVELS = {"low": 0.12, "medium": 0.2, "high": 0.32}
DEFAULT_LEVEL = "medium"
SFX_LEVEL = 0.55
# A meme sound longer than this is cut off: a clip is not a soundboard.
MAX_SOUND_SECONDS = 4.0
# Between two effects, and how many one clip gets at most.
MIN_GAP = 1.2
MAX_EFFECTS = 8

BUILTIN = ("whoosh", "pop", "boom")
_PUNCH_LEAD = 0.12

# (lavfi source, filter after it, seconds) for each built-in effect.
_SYNTH = {
    "whoosh": ("anoisesrc=d=0.5:c=pink:a=0.8:r=48000",
               "highpass=f=500,lowpass=f=6000,afade=t=in:d=0.3:curve=exp,"
               "afade=t=out:st=0.3:d=0.2,volume=0.7", 0.5),
    "pop": ("sine=f=880:d=0.12:r=48000",
            "afade=t=in:d=0.005,afade=t=out:st=0.015:d=0.1,volume=0.8", 0.12),
    "boom": ("sine=f=52:d=0.9:r=48000",
             "afade=t=in:d=0.01,afade=t=out:st=0.05:d=0.85:curve=exp,volume=2.2", 0.9),
}


def music_folder() -> Path:
    path = profiles.folder() / "music"
    path.mkdir(parents=True, exist_ok=True)
    return path


def sounds_folder() -> Path:
    path = profiles.folder() / "sounds"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _audio_files(folder: Path) -> List[Path]:
    try:
        return sorted(p for p in folder.iterdir()
                      if p.is_file() and p.suffix.lower() in AUDIO_EXTS and p.stat().st_size > 0)
    except OSError:
        return []


def tracks() -> List[Path]:
    return _audio_files(music_folder())


def key(text: str) -> str:
    """A file name or a spoken phrase, reduced to what is compared."""
    text = text.lower().replace("'", "").replace("’", "")
    return " ".join(re.findall(r"[a-z0-9]+", text))


def sounds() -> Dict[str, Path]:
    """The creator's own sounds, by the phrase that sets each one off."""
    out: Dict[str, Path] = {}
    for p in _audio_files(sounds_folder()):
        k = key(p.stem)
        if k and k not in out:
            out[k] = p
    return out


def level(name: str) -> float:
    return MUSIC_LEVELS.get((name or "").lower(), MUSIC_LEVELS[DEFAULT_LEVEL])


def normalise_level(name: str) -> str:
    name = (name or "").strip().lower()
    return name if name in MUSIC_LEVELS else DEFAULT_LEVEL


def pick_track(highlight: Dict) -> Optional[Path]:
    """The clip's track: the one it had, else one chosen by where it starts.

    Chosen from the start time rather than at random so the same clip gets
    the same track when it is rendered again, and neighbouring clips of one
    run mostly get different ones.
    """
    found = tracks()
    if not found:
        return None
    had = highlight.get("music_track")
    if had:
        for p in found:
            if p.name == had:
                return p
    seed = f"{highlight.get('start_time')}-{highlight.get('end_time')}"
    return found[zlib.crc32(seed.encode()) % len(found)]


def plan_effects(words: List[Dict], zooms: List[Tuple[float, float, float]], punch_zoom: float,
                 emoji: List[Tuple[float, float, str]], peak: Optional[float],
                 duration: float, builtin: bool) -> List[Tuple[float, str]]:
    """When each effect plays: (seconds into the clip, sound name).

    The creator's own sounds come first, since they were put there on
    purpose; the built-in ones fill in around them, the boom first because a
    clip has one peak and many punch-ins.
    """
    own = sounds()
    wanted: List[Tuple[float, str, int]] = []   # (time, name, priority)
    if own:
        phrases = sorted((k for k in own if k not in BUILTIN), key=lambda k: -len(k.split()))
        said = [key(str(w.get("word", ""))) for w in words]
        for i in range(len(said)):
            for phrase in phrases:
                n = len(phrase.split())
                if " ".join(s for s in said[i:i + n] if s) == phrase:
                    # After the phrase, so it answers the line instead of
                    # drowning it.
                    wanted.append((float(words[min(i + n - 1, len(words) - 1)]["end"]), phrase, 0))
                    break
    if builtin:
        if peak is not None and peak >= 1.0:
            wanted.append((peak, "boom", 1))
        for a, _b, z in zooms:
            if abs(z - punch_zoom) < 1e-6:
                wanted.append((max(0.0, a - _PUNCH_LEAD), "whoosh", 2))
        for a, _b, _name in emoji:
            wanted.append((a, "pop", 3))

    chosen: List[Tuple[float, str]] = []
    for t, name, _p in sorted(wanted, key=lambda x: (x[2], x[0])):
        if t >= duration - 0.2 or len(chosen) >= MAX_EFFECTS:
            continue
        if all(abs(t - c) >= MIN_GAP for c, _ in chosen):
            chosen.append((t, name))
    return sorted(chosen)


def source(name: str) -> Tuple[List[str], str]:
    """(ffmpeg input arguments, filter for that input) for one effect."""
    own = sounds().get(name)
    if own is None and os.path.isabs(name) and os.path.isfile(name):
        # A file given by path: the reaction library's sound (reactions.py).
        own = Path(name)
    if own is not None:
        return (["-i", os.path.abspath(own)],
                f"atrim=0:{MAX_SOUND_SECONDS},afade=t=out:st={MAX_SOUND_SECONDS - 0.3}:d=0.3,"
                f"volume={SFX_LEVEL}")
    src, chain, secs = _SYNTH[name]
    return (["-f", "lavfi", "-t", f"{secs}", "-i", src], f"{chain},volume={SFX_LEVEL}")


_FMT = "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo"

# --- the voice over the game ------------------------------------------------
#
# A tester's players were too quiet next to the game, and turning the clip up
# turned the game up with them (issue #43). There is one mixed track to work
# with, so the voice is lifted the way an editor would without stems:
#
#   * The stereo spread is narrowed. A mic sits in the middle of the mix; game
#     sound is spread wide. Pulling the sides down lowers the game more than
#     the voice. A mono clip has no sides, and this does nothing to it.
#   * The band a voice is understood in, around 3 kHz, is lifted a little.
#   * The clip is turned up while someone talks, ramped in and out over a
#     fraction of a second so it rides like a fader instead of jumping.

VOICE_BOOSTS = ("off", "some", "lots")
# (how far the sides are pulled down, presence lift in dB, dB while talking)
_BOOST = {"some": (0.6, 2.5, 4.0), "lots": (0.35, 4.0, 7.0)}
_RAMP = 0.15


def normalise_voice_boost(value) -> str:
    v = str(value or "").strip().lower()
    v = {"a little": "some", "little": "some", "on": "some", "true": "some",
         "a lot": "lots", "lot": "lots", "more": "lots", "false": "off", "none": "off"}.get(v, v)
    return v if v in VOICE_BOOSTS else "off"


def speech_spans(words: List[Dict], pad: float = 0.12, join: float = 0.6
                 ) -> List[Tuple[float, float]]:
    """When someone is talking, as merged (start, end) spans."""
    spans: List[Tuple[float, float]] = []
    for w in sorted(words or [], key=lambda w: float(w.get("start", 0))):
        try:
            a, b = float(w["start"]) - pad, float(w["end"]) + pad
        except (KeyError, TypeError, ValueError):
            continue
        a = max(0.0, a)
        if spans and a - spans[-1][1] < join:
            spans[-1] = (spans[-1][0], max(spans[-1][1], b))
        else:
            spans.append((a, b))
    return spans


def voice_filter(boost: str, spans: List[Tuple[float, float]]) -> str:
    """The filter chain that lifts the voice, or "" for none."""
    if boost not in _BOOST:
        return ""
    side, presence, talk_db = _BOOST[boost]
    keep, bleed = (1 + side) / 2, (1 - side) / 2
    parts = [_FMT,
             f"pan=stereo|c0={keep:.3f}*c0+{bleed:.3f}*c1|c1={bleed:.3f}*c0+{keep:.3f}*c1",
             f"equalizer=f=3000:t=q:w=1.1:g={presence:.1f}"]
    if spans:
        lift = 10 ** (talk_db / 20) - 1
        # 1 + lift inside a span, ramped at each edge. Spans never overlap,
        # so the sum is at most one of them at a time.
        ramps = "+".join(
            f"clip((t-{a:.2f})/{_RAMP},0,1)*clip(({b:.2f}-t)/{_RAMP},0,1)" for a, b in spans)
        parts.append(f"volume='1+{lift:.3f}*({ramps})':eval=frame")
    parts.append("alimiter=limit=0.95")
    return ",".join(parts)



def mix(chains: List[str], inputs: List[List[str]], idx: int, voice: Optional[str],
        duration: float, track: Optional[Path], music_level: float,
        effects: List[Tuple[float, str]], voice_boost: str = "off",
        speech: Optional[List[Tuple[float, float]]] = None) -> Tuple[Optional[str], int]:
    """Add the music and effects to a filtergraph.

    `voice` is the clip's own audio label ("0:a", "acut") or None for a clip
    with no sound. Appends to `chains` and `inputs`, starting at input `idx`.
    Returns (label of the mixed audio, next input index), or (None, idx) when
    there is nothing to add.
    """
    lift = voice_filter(voice_boost, speech or []) if voice is not None else ""
    if lift:
        chains.append(f"[{voice}]{lift}[snd_lift]")
        voice = "snd_lift"
    if track is None and not effects:
        return (voice, idx) if lift else (None, idx)
    if voice is None:
        inputs.append(["-f", "lavfi", "-t", f"{duration:.3f}",
                       "-i", "anullsrc=r=48000:cl=stereo"])
        voice = f"{idx}:a"
        idx += 1
    parts: List[str] = []
    if track is not None:
        inputs.append(["-stream_loop", "-1", "-i", os.path.abspath(track)])
        fade = min(1.5, duration / 4)
        chains.append(f"[{voice}]{_FMT},asplit=2[snd_v][snd_key]")
        chains.append(
            f"[{idx}:a]atrim=0:{duration:.3f},asetpts=PTS-STARTPTS,"
            f"loudnorm=I=-16:TP=-2:LRA=11,{_FMT},"
            f"volume={music_level:.3f},afade=t=in:d=0.4,"
            f"afade=t=out:st={max(0.0, duration - fade):.3f}:d={fade:.3f}[snd_bed]")
        # The music drops while there is sound over it and comes back in the
        # gaps -- quick to duck, slow to return, so it does not pump. Gently:
        # on a stream the game never stops, and a hard duck would hold the
        # music under for the whole clip.
        chains.append("[snd_bed][snd_key]sidechaincompress=threshold=0.06:ratio=4:"
                      "attack=20:release=500:makeup=1[snd_m]")
        parts += ["[snd_v]", "[snd_m]"]
        idx += 1
    else:
        chains.append(f"[{voice}]{_FMT}[snd_v]")
        parts.append("[snd_v]")
    for i, (t, name) in enumerate(effects):
        args, chain = source(name)
        inputs.append(args)
        ms = int(round(t * 1000))
        chains.append(f"[{idx}:a]{_FMT},{chain},adelay={ms}|{ms}[snd_e{i}]")
        parts.append(f"[snd_e{i}]")
        idx += 1
    chains.append("".join(parts) + f"amix=inputs={len(parts)}:duration=first:normalize=0,"
                  "alimiter=limit=0.95[snd_out]")
    return "snd_out", idx
