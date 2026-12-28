"""Local transcription via faster-whisper.

Reads a local media file and returns the same shape the highlight generator
expects: {duration, segments[start, end, text]}.
"""
import json
import math
import os
import re
import time
from pathlib import Path
from typing import Dict, List, Optional

import sys

from .. import proc, user_config
from ..config import LOCAL_OUTPUT_DIR, LOCAL_WHISPER_DEVICE, LOCAL_WHISPER_MODEL


def _register_cuda_dlls() -> None:
    """Put the pip-installed CUDA libraries on Windows' DLL search path.

    nvidia-cublas-cu12 and nvidia-cudnn-cu12 drop their DLLs under
    site-packages/nvidia/*/bin, which Python 3.8+ does NOT search -- and
    CTranslate2, unlike torch, never registers them. The result is a GPU that
    is present, a model that constructs, and an inference call that dies on
    "cublas64_12.dll is not found". Registering the directories is the whole
    fix; without it, installing the wheels changes nothing at all.

    Frozen builds keep the same layout under the unpack root, so both are
    checked. Missing directories are ordinary: a CPU-only install has none,
    and the caller falls back on its own.
    """
    if os.name != "nt" or not hasattr(os, "add_dll_directory"):
        return

    roots = []
    try:
        import nvidia  # type: ignore
        roots.extend(Path(p) for p in nvidia.__path__)
    except ImportError:
        pass
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        roots.append(Path(bundled) / "nvidia")

    for root in roots:
        for lib in ("cublas", "cudnn", "cuda_nvrtc", "cuda_runtime"):
            d = root / lib / "bin"
            if d.is_dir():
                try:
                    os.add_dll_directory(str(d))
                except OSError:
                    pass    # already registered, or gone between check and use


def _cache_candidates(media_path: str) -> List[Path]:
    """Every place this file's transcript could live, best first.

    The cache used to be built from LOCAL_OUTPUT_DIR alone, which is relative
    and therefore resolves against the *current working directory* — while the
    video it belongs to is written under OUTPUT_ROOT. Those are the same folder
    by default and diverge the moment someone moves their save location, at
    which point the transcript is written somewhere the lookup never checks and
    every video re-transcribes from scratch. Twenty minutes, silently, again.

    So the cache follows the video. The older locations are still *read*, so an
    existing transcript is never orphaned by this change.
    """
    media = Path(media_path)
    name = media.stem + ".srt"

    if user_config.is_picked(media):
        return [user_config.side_file(media, ".srt")]
    candidates = [media.with_suffix(".srt")]
    try:
        candidates.append(user_config.source_dir() / name)
    except OSError:
        pass                        # unreadable config dir is not fatal here
    candidates.append(Path(LOCAL_OUTPUT_DIR) / name)

    out: List[Path] = []
    seen = set()
    for path in candidates:
        try:
            key = path.resolve()
        except OSError:
            key = path
        if key in seen:
            continue
        seen.add(key)
        out.append(path)
    return out


def _find_cached_transcript(media_path: str) -> Optional[Path]:
    """An existing .srt for this media file, wherever an older run left it."""
    for path in _cache_candidates(media_path):
        if path.exists():
            return path
    return None


def _transcript_cache_path(media_path: str) -> Path:
    """Where to write this media file's .srt cache.

    Prefers the folder holding the video, so the pair stays together. Falls
    back through the configured folders when that directory cannot be written
    to — a read-only share or a mounted drive must cost the cache, not the run.
    """
    existing = _find_cached_transcript(media_path)
    if existing:
        return existing

    candidates = _cache_candidates(media_path)
    for path in candidates:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            probe = path.parent / ".clipmint-write-test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            return path
        except OSError:
            continue
    return candidates[0]


def _format_srt_timestamp(seconds: float) -> str:
    total_ms = max(0, int(round(seconds * 1000)))
    ms = total_ms % 1000
    total_s = total_ms // 1000
    s = total_s % 60
    total_m = total_s // 60
    m = total_m % 60
    h = total_m // 60
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _parse_srt_timestamp(value: str) -> float:
    match = re.fullmatch(r"(\d{2}):(\d{2}):(\d{2}),(\d{3})", value.strip())
    if not match:
        raise ValueError(f"Invalid SRT timestamp: {value!r}")
    hours, minutes, seconds, millis = map(int, match.groups())
    return hours * 3600 + minutes * 60 + seconds + (millis / 1000.0)


def _write_srt_cache(media_path: str, transcript: Dict,
                     cache_path: Optional[Path] = None) -> Path:
    cache_path = cache_path or _transcript_cache_path(media_path)
    lines = []
    for idx, segment in enumerate(transcript.get("segments", []), start=1):
        start = _format_srt_timestamp(float(segment["start"]))
        end = _format_srt_timestamp(float(segment["end"]))
        text = str(segment.get("text", "")).strip().replace("\r", "").replace("\n", " ")
        lines.append(str(idx))
        lines.append(f"{start} --> {end}")
        lines.append(text)
        lines.append("")

    cache_path.write_text("\n".join(lines), encoding="utf-8")
    _write_language(cache_path, transcript.get("language"))
    return cache_path


def _language_path(cache_path: Path) -> Path:
    return cache_path.with_suffix(".lang")


def _write_language(cache_path: Path, language: Optional[str]) -> None:
    """Keep the language Whisper heard beside the .srt it came from.

    An .srt has nowhere to say it, and the captions need it: left to guess
    from thirty seconds of game audio, each clip can come back in a language
    the stream was never in. A note beside the cache survives a reuse.
    """
    try:
        if language:
            _language_path(cache_path).write_text(str(language), encoding="utf-8")
        else:
            # What an earlier transcript heard says nothing about this one.
            _language_path(cache_path).unlink(missing_ok=True)
    except OSError:
        pass        # costs the captions a guess, not the run


def remember_language(media_path: str, language: Optional[str]) -> None:
    """Note the language heard in a video whose transcript came without one."""
    cache_path = _find_cached_transcript(media_path)
    if cache_path is not None and language:
        _write_language(cache_path, language)


def _read_language(cache_path: Path) -> Optional[str]:
    try:
        v = _language_path(cache_path).read_text(encoding="utf-8").strip().lower()
        return v if re.fullmatch(r"[a-z]{2,3}(?:-[a-z]+)?", v) else None
    except OSError:
        return None


def _load_srt_cache(cache_path: Path) -> Dict:
    content = cache_path.read_text(encoding="utf-8-sig").strip()
    if not content:
        return {"duration": 0.0, "segments": []}

    segments = []
    for block in re.split(r"\n\s*\n", content):
        lines = [line.strip("\ufeff") for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        if "-->" not in lines[0] and len(lines) > 1 and "-->" in lines[1]:
            lines = lines[1:]
        if not lines or "-->" not in lines[0]:
            continue
        start_raw, end_raw = [part.strip() for part in lines[0].split("-->", 1)]
        text = "\n".join(lines[1:]).strip()
        segments.append(
            {
                "start": _parse_srt_timestamp(start_raw),
                "end": _parse_srt_timestamp(end_raw),
                "text": text,
            }
        )

    duration = segments[-1]["end"] if segments else 0.0
    return {"duration": duration, "segments": segments}


def _mmss(seconds: float) -> str:
    """Seconds as 34m12s / 12s, for progress lines."""
    s = int(float(seconds or 0))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}h{m:02d}m" if h else (f"{m}m{sec:02d}s" if m else f"{sec}s")


def _resolve_device() -> str:
    """Where transcription runs, under the Processor setting -- see accel.py.

    The old check asked CTranslate2 whether it could *count* a GPU, which it
    can on any NVIDIA machine, and then the run died looking for cuBLAS on
    every copy of the app that ships without it. accel also checks that the
    libraries load, so a missing one is a sentence here instead of a crash
    halfway through the first minute of audio.
    """
    from .. import accel
    device, why = accel.whisper_device(_register_cuda_dlls)
    print(f"[transcribe/local] transcribing on the {'GPU' if device == 'cuda' else 'CPU'}"
          f" - {why}", flush=True)
    return device


# Whisper turns the whole audio into one spectrogram before it decodes a word:
# 201 complex64 values per 10 ms, about 0.58 GB an hour on top of the samples
# themselves. A 32-hour stream asked for 17.3 GB in a single array and died
# with ArrayMemoryError, then again on every retry. So a long source goes
# through in slices, each read by ffmpeg straight to 16 kHz mono, and memory
# stays at what one slice needs however long the video is.
#
# Ten minutes, not the thirty it used to be: measured with the small model,
# thirty peaked at 2.0 GB and ten at 1.0. Shorter saves nothing more, because
# by then the model itself is what is left.
SLICE_SECONDS = 600


def whisper_model_class():
    """faster-whisper's WhisperModel, imported without PyAV.

    faster-whisper imports PyAV (`av`) as it loads, and uses it only to open a
    file it is given by name. PyAV's wheels carry x264 and x265, which are GPL
    and cannot ship inside this app under its licence, so the builds leave it
    out. Every caller hands Whisper samples decoded by ffmpeg instead
    (read_audio), and an empty module stands in for the import. It stands in
    when running from source too, so both read sound the same way.
    """
    import types
    sys.modules.setdefault("av", types.ModuleType("av"))
    from faster_whisper import WhisperModel  # type: ignore
    return WhisperModel


def read_audio(media_path: str):
    """The whole first audio track, as Whisper's float32 16 kHz mono."""
    import numpy as np
    r = proc.run(["ffmpeg", "-nostdin", "-v", "error", "-i", media_path,
                  "-map", "0:a:0", "-vn",
                  "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                 capture_output=True)
    if r.returncode != 0:
        said = (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        raise RuntimeError(f"ffmpeg could not read the audio: "
                           f"{said[-1] if said else f'exit status {r.returncode}'}")
    return np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32) / 32768.0


def _source_seconds(media_path: str) -> float:
    """How long the source is, or 0 when ffprobe cannot say.

    Read as bytes: ffprobe's messages quote the file name, and decoding a name
    like "GTA 6 ⧸ 【PS5 PRO】" in the Windows code page crashed the reader.
    """
    try:
        r = proc.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                      "-of", "csv=p=0", media_path], capture_output=True)
        return float((r.stdout or b"").decode("ascii", "replace").strip() or 0)
    except (ValueError, OSError):
        return 0.0


def _read_slice(media_path: str, start: float, length: float):
    """One slice of the first audio track, as Whisper's float32 16 kHz mono."""
    import numpy as np
    # Decoding starts a few seconds early and the lead is cut off after the
    # decoder. Seeking straight to `start` hands the decoder a cold start
    # wherever the container's index lands it, and that differs between
    # containers holding the very same track: measured, the Opus track of a
    # 105-minute video read 120 samples short at 30:00 from its .mkv and not
    # from the .webm, and AAC differed by a few hundred samples after any seek.
    # With five seconds to settle, both read the same samples -- which is what
    # lets the audio-first download stand in for the video (same_sound).
    lead = min(start, 5.0)
    r = proc.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{start - lead:.3f}",
                  "-i", media_path, "-ss", f"{lead:.3f}", "-t", f"{length:.3f}",
                  "-map", "0:a:0", "-vn",
                  "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                 capture_output=True)
    if r.returncode != 0:
        said = (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        raise RuntimeError(f"ffmpeg could not read the audio at {_mmss(start)}: "
                           f"{said[-1] if said else f'exit status {r.returncode}'}")
    return np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32) / 32768.0


def _sound_digest(media_path: str, total: float) -> Optional[str]:
    """A digest of exactly the samples transcription would read from this file.

    Not a sample of it: the reads themselves. A long source is read a slice at
    a time with ffmpeg seeking to each slice (_read_slice), a short one is
    decoded whole (read_audio), and the two can disagree
    where a plain decode would not -- a seek into AAC lands a few hundred
    samples differently in an .m4a than in the same track inside an .mp4,
    though decoded from the start the two are identical.
    """
    import hashlib
    h = hashlib.sha256()
    try:
        if total > SLICE_SECONDS * 1.5:
            for i in range(math.ceil(total / SLICE_SECONDS)):
                start = i * SLICE_SECONDS
                proc.raise_if_cancelled()
                h.update(_read_slice(media_path, start,
                                     min(SLICE_SECONDS, total - start)).tobytes())
        else:
            h.update(read_audio(media_path).tobytes())
    except proc.Cancelled:
        raise
    except Exception:
        return None
    return h.hexdigest()


def same_sound(audio_path: str, video_path: str) -> bool:
    """Would transcribing the video have read exactly the sound transcribed?

    The audio-first download transcribes a separately fetched copy of the
    stream the video merges in. That transcript stands for the video only if
    Whisper was given the very same input: both files must be the same length,
    and every sample transcription reads from one, read the same way, must
    equal the other's. Anything less and the caller transcribes the video
    itself, as it always did.
    """
    a_len, v_len = _source_seconds(audio_path), _source_seconds(video_path)
    if a_len <= 0 or v_len <= 0 or abs(a_len - v_len) > 0.05:
        return False
    if (a_len > SLICE_SECONDS * 1.5) != (v_len > SLICE_SECONDS * 1.5):
        return False
    a = _sound_digest(audio_path, a_len)
    return a is not None and a == _sound_digest(video_path, v_len)


def adopt_transcript(audio_path: str, video_path: str, transcript: Dict) -> Dict:
    """Make a transcript of the audio-first download the video's own.

    Only after same_sound() said yes. The one figure that came from the file
    rather than from the samples is the length a sliced transcript reports,
    which a run over the video reads from the video; it is set to that. Then
    the transcript is cached beside the video, as a run over it would have
    left it, and the audio download and its own transcript files go.
    """
    out = dict(transcript)
    total = _source_seconds(video_path)
    if total > SLICE_SECONDS * 1.5:
        out["duration"] = total
    cache_path = _write_srt_cache(video_path, out)
    print(f"[transcribe/local] the video's sound matches what was transcribed - "
          f"wrote cache: {cache_path}", flush=True)
    drop_audio_first(audio_path)
    return out


def drop_audio_first(audio_path: str) -> None:
    """Delete an audio-first download and the transcript files kept beside it."""
    stem = os.path.splitext(audio_path)[0]
    for leftover in (audio_path, stem + ".srt", stem + ".lang", stem + ".partial.json"):
        try:
            os.remove(leftover)
        except OSError:
            pass


def _partial_path(media_path: str) -> Path:
    """Where finished slices are kept until the whole transcript is written."""
    return _transcript_cache_path(media_path).with_suffix(".partial.json")


def source_model(language: Optional[str]) -> str:
    """Which Whisper model hears the whole video.

    `small`, except where it hears too badly to choose clips from. Hindi gets
    the model its captions use, which costs about the same, and the languages
    in SMALL_CANNOT_HEAR get the big one. A LOCAL_WHISPER_MODEL other than that
    default always wins. The model is fetched here, so that one that cannot be is known before
    any slice is written under its name.
    """
    from .. import limits
    from ..words import BIG_MODEL, HINGLISH_MODEL, REVISIONS, SMALL_CANNOT_HEAR
    lang = (language or "").strip().lower()
    name = (HINGLISH_MODEL if lang == "hi" else
            BIG_MODEL if lang in SMALL_CANNOT_HEAR else "")
    if (not name or LOCAL_WHISPER_MODEL != "small"
            or not limits.big_caption_model_fits()):
        return LOCAL_WHISPER_MODEL
    try:
        whisper_model_class()
        from faster_whisper.utils import download_model  # type: ignore
        download_model(name, revision=REVISIONS.get(name))
        return name
    except Exception as e:  # noqa: BLE001 - offline: the ordinary model still works
        print(f"[transcribe/local] could not get the {name} model "
              f"({(str(e).splitlines() or [''])[0][:120]}) - using {LOCAL_WHISPER_MODEL}",
              flush=True)
        return LOCAL_WHISPER_MODEL


def _line(text: Optional[str], name: str) -> str:
    """A segment's text, in the app's spelling when the Hinglish model wrote it."""
    from ..hinglish import casual_line
    from ..words import HINGLISH_MODEL
    text = (text or "").strip()
    return casual_line(text) if name == HINGLISH_MODEL else text


# A line of transcript when the model marks none: where a sentence ends, where
# the speaker stops this long, or at this length whatever is being said.
_LINE_PAUSE = 0.6
_LINE_SECONDS = 8.0


def _lines(segment, name: str) -> List[Dict]:
    """A segment as the lines of the transcript it makes: [{start, end, text}].

    One each, except from the Hinglish model. It was not trained to write
    timestamps, so it hands back half a minute as one piece, and a clip can
    only start or end where a line does. Its words are timed, so they are
    broken into lines here.
    """
    from ..words import HINGLISH_MODEL
    words = getattr(segment, "words", None) if name == HINGLISH_MODEL else None
    if not words:
        text = _line(segment.text, name)
        return [{"start": float(segment.start), "end": float(segment.end),
                 "text": text}] if text else []
    groups: List[list] = []
    for w in words:
        last = groups[-1] if groups else None
        if (last is None or last[-1].word.rstrip().endswith((".", "?", "!", "।"))
                or float(w.start) - float(last[-1].end) >= _LINE_PAUSE
                or float(w.end) - float(last[0].start) > _LINE_SECONDS):
            groups.append([w])
        else:
            last.append(w)
    out = []
    for g in groups:
        text = _line("".join(w.word for w in g), name)
        if text:
            out.append({"start": float(g[0].start), "end": float(g[-1].end), "text": text})
    return out


def _load_partial(path: Path, total: float, name: str) -> Dict:
    """Slices an earlier attempt finished, if they were cut the same way."""
    fresh = {"slice": SLICE_SECONDS, "total": total, "model": name,
             "language": None, "done": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fresh
    if (data.get("slice") != SLICE_SECONDS or data.get("model") != name
            or abs(float(data.get("total", 0)) - total) > 1
            or not isinstance(data.get("done"), dict)):
        return fresh
    return data


def _transcribe_in_slices(media_path: str, total: float, kwargs: Dict,
                          device: str, compute_type: str, name: str) -> Dict:
    """Transcribe a long source ten minutes at a time, saving each slice.

    Each finished slice is written beside the transcript cache, so a crash, a
    stop or a closed app hours into a long stream resumes at the next slice
    instead of at the start. The language heard in the first slice is kept for
    the rest when Whisper is sure of it, so one quiet slice of music cannot
    switch a stream's transcript into another language halfway through.
    """
    from .. import limits
    from ..config import whisper_beam
    from ..words import REVISIONS, model_options
    WhisperModel = whisper_model_class()

    partial = _partial_path(media_path)
    state = _load_partial(partial, total, name)
    done = state["done"]
    count = math.ceil(total / SLICE_SECONDS)
    print(f"[transcribe/local] {_mmss(total)} of audio - transcribing it in {count} "
          f"slices of {SLICE_SECONDS // 60} minutes, so memory stays at what one "
          f"slice needs", flush=True)
    if done:
        print(f"[transcribe/local] resuming: {len(done)} of {count} slices were "
              f"already transcribed", flush=True)

    model = None
    last_said = 0.0
    for i in range(count):
        if str(i) in done:
            continue
        start = i * SLICE_SECONDS
        audio = _read_slice(media_path, start, min(SLICE_SECONDS, total - start))
        while True:
            if model is None:
                model = WhisperModel(name, device=device, revision=REVISIONS.get(name),
                                     compute_type=compute_type,
                                     cpu_threads=limits.whisper_threads())
            try:
                segments_iter, info = model.transcribe(
                    **dict(kwargs, audio=audio, beam_size=whisper_beam(device, name),
                           **{"language": kwargs.get("language") or state.get("language"),
                              **model_options(name)}))
                out = []
                for s in segments_iter:
                    proc.wait_if_paused()
                    at = start + float(s.end)
                    now = time.time()
                    if now - last_said >= 2.5:
                        last_said = now
                        print(f"[transcribe/local] {min(99, int(100 * at / total))}% "
                              f"- {_mmss(at)} of {_mmss(total)}", flush=True)
                    for line in _lines(s, name):
                        out.append({"start": start + line["start"],
                                    "end": start + line["end"], "text": line["text"]})
                break
            except Exception as e:
                if device != "cuda":
                    raise
                from .. import accel
                accel.mark_cuda_failed()
                print(f"[transcribe/local] the GPU stopped partway "
                      f"({str(e).splitlines()[0][:120]}) - finishing on the CPU",
                      flush=True)
                device, compute_type, model = "cpu", "int8", None
        if (not state.get("language") and not kwargs.get("language")
                and float(getattr(info, "language_probability", 0) or 0) >= 0.8):
            state["language"] = getattr(info, "language", None)
        done[str(i)] = out
        try:
            partial.write_text(json.dumps(state), encoding="utf-8")
        except OSError:
            pass    # costs the resume, not the run

    segments = [seg for i in range(count) for seg in done.get(str(i), [])]
    return {"duration": total, "segments": segments,
            "language": kwargs.get("language") or state.get("language")}


def transcribe_local(media_path: str, language: Optional[str] = None) -> Dict:
    """Run faster-whisper on a local file path, caching the result as .srt."""
    cache_path = _find_cached_transcript(media_path)
    if cache_path is not None:
        source_mtime = os.path.getmtime(media_path)
        cache_mtime = cache_path.stat().st_mtime
        if cache_mtime >= source_mtime:
            print(f"[transcribe/local] reusing cached transcript: {cache_path}", flush=True)
            cached = _load_srt_cache(cache_path)
            # Treat empty cache as invalid (likely from a failed/partial run) — delete and re-transcribe
            if not cached["segments"] or cached["duration"] <= 0.0:
                print(f"[transcribe/local] cache is empty/invalid, deleting: {cache_path}", flush=True)
                cache_path.unlink(missing_ok=True)
            else:
                print(
                    f"[transcribe/local] {len(cached['segments'])} cached segments, "
                    f"{cached['duration']:.0f}s of audio",
                    flush=True,
                )
                cached["language"] = language or _read_language(cache_path)
                return cached

    try:
        _register_cuda_dlls()   # the import itself resolves CUDA libraries
        WhisperModel = whisper_model_class()
    except ImportError as e:
        raise RuntimeError(
            "faster-whisper is required for --mode local. Install it with:\n"
            "    pip install -r requirements-local.txt"
        ) from e

    device = _resolve_device()
    from .. import limits
    compute_type = limits.whisper_compute(device)
    from ..words import HINGLISH_MODEL, REVISIONS, model_options
    name = source_model(language)
    print(f"[transcribe/local] faster-whisper model={name} device={device}", flush=True)

    from ..config import LOCAL_WHISPER_VAD_FILTER, LOCAL_WHISPER_VAD_PARAMETERS, whisper_beam

    transcribe_kwargs = {
        "audio": media_path,
        "language": language,
        "beam_size": whisper_beam(device),
        "condition_on_previous_text": False,
        "word_timestamps": name == HINGLISH_MODEL,      # see _lines()
    }
    if LOCAL_WHISPER_VAD_FILTER:
        transcribe_kwargs["vad_filter"] = True
        transcribe_kwargs["vad_parameters"] = LOCAL_WHISPER_VAD_PARAMETERS
    else:
        transcribe_kwargs["vad_filter"] = False

    total_seconds = _source_seconds(media_path)
    if total_seconds > SLICE_SECONDS * 1.5:
        transcript = _transcribe_in_slices(media_path, total_seconds, transcribe_kwargs,
                                           device, compute_type, name)
        print(f"[transcribe/local] {len(transcript['segments'])} segments, "
              f"{total_seconds:.0f}s of audio", flush=True)
        cache_path = _write_srt_cache(media_path, transcript)
        print(f"[transcribe/local] wrote cache: {cache_path}", flush=True)
        try:
            _partial_path(media_path).unlink(missing_ok=True)
        except OSError:
            pass
        return transcript

    # Read before the GPU is tried: a file ffmpeg cannot open is not the
    # GPU's fault, and must not mark it broken.
    transcribe_kwargs["audio"] = read_audio(media_path)

    def _run(dev: str, ct: str):
        """Transcribe end to end on one device, returning finished segments.

        The whole loop lives in here because CTranslate2 does not fail where
        you would expect. A CUDA device can count, and a model can construct
        on it, and the run still dies on the first encode with "Library
        cublas64_12.dll is not found" -- the GPU is present, the maths library
        behind it is not. Only draining the generator proves the device works,
        so the retry has to be able to redo the whole thing.
        """
        model = WhisperModel(name, device=dev, compute_type=ct, revision=REVISIONS.get(name),
                             cpu_threads=limits.whisper_threads())
        segments_iter, info = model.transcribe(**dict(
            transcribe_kwargs, beam_size=whisper_beam(dev, name), **model_options(name)))
        # The longest stage by far, and until now it said nothing at all
        # between "transcribing on the CPU" and its result -- half an hour of
        # an app that looks stuck. The segments arrive in order, so each one
        # says how far in we are.
        total = float(getattr(info, "duration", 0.0) or 0.0)
        last_said = 0.0
        out = []
        for s in segments_iter:
            # Transcription runs inside this process, so Pause cannot suspend
            # it the way it suspends ffmpeg. The generator is lazy, though:
            # holding here stops the model decoding the next window, on the
            # CPU or the GPU alike, until the run is resumed.
            proc.wait_if_paused()
            now = time.time()
            if total and now - last_said >= 2.5:
                last_said = now
                print(f"[transcribe/local] {min(99, int(100 * float(s.end) / total))}% "
                      f"- {_mmss(s.end)} of {_mmss(total)}", flush=True)
            out.extend(_lines(s, name))
        return out, info

    try:
        segments, info = _run(device, compute_type)
    except Exception as e:
        # The run has already paid for a download. Finish it slowly on the
        # CPU rather than not at all.
        if device != "cuda":
            raise
        from .. import accel
        accel.mark_cuda_failed()
        print(f"[transcribe/local] the GPU stopped partway "
              f"({str(e).splitlines()[0][:120]}) - finishing on the CPU. If this "
              f"keeps happening, set Processor to CPU only, under the live "
              f"preview", flush=True)
        device, compute_type = "cpu", "int8"
        segments, info = _run(device, compute_type)

    duration = float(getattr(info, "duration", 0.0)) or (segments[-1]["end"] if segments else 0.0)
    print(f"[transcribe/local] {len(segments)} segments, {duration:.0f}s of audio", flush=True)
    heard = language or (getattr(info, "language", None)
                         if float(getattr(info, "language_probability", 0) or 0) >= 0.6
                         else None)
    transcript = {"duration": duration, "segments": segments, "language": heard}
    cache_path = _write_srt_cache(media_path, transcript)
    print(f"[transcribe/local] wrote cache: {cache_path}", flush=True)
    return transcript
