"""Word-level timing for a rendered clip.

The source transcript is made once, for ranking, and it is made in sentences:
that is all the ranker needs, and asking faster-whisper for word timings over a
four-hour VOD costs time nobody gets back. Captions and jump cuts need the
opposite -- every word, with where it starts and stops -- but only for the
minute or so that actually became a clip.

So each rendered clip is listened to again on its own, with word timestamps
on. That is a Whisper pass over thirty to ninety seconds rather than hours,
and it has one property the source transcript could never have: its times
are the clip's own. A clip that was trimmed, re-cut, or has a cold open in
front of it is transcribed as it is, not as a span of something else that has
to be mapped back.

The model is loaded once and kept for the batch -- loading it is most of the
cost of a short clip -- and let go with release() when the render is done, so
it does not sit in memory between runs.
"""
from __future__ import annotations

import threading
from typing import Dict, List, Optional

from . import proc
from .hinglish import casual

_lock = threading.Lock()
_model = None
_model_device: Optional[str] = None
_model_name: Optional[str] = None
# Models that would not load in this batch, so each clip does not try again.
_unavailable: set = set()

# Whisper's own line for "this segment was not speech". A clip of gameplay
# with nobody talking still comes back with words if nothing filters them,
# and captions of hallucinated words are worse than no captions.
_NO_SPEECH = 0.6
_LOW_LOGPROB = -1.0


# Small models are fine at English and poor at almost everything else, and a
# caption is the one place a wrong word is burned into the video. Captions only
# ever hear the clips -- a minute or so each, not the whole source -- so a
# bigger model costs seconds per clip, not the run.
#
# Measured on two minutes of FLEURS per language: large-v3-turbo made a third to
# a half of the word errors of `small` in most (French 14% to 4%, Polish 21% to
# 3%, Vietnamese 23% to 8%). On a CPU it took 12 seconds for 55 of speech
# against 5, and held 1.0 GB against 0.4. So on a CPU it is used where that buys
# something: Spanish and Portuguese are within four words in a hundred on
# `small`, and Tamil is no better letter for letter on either.
BIG_MODEL = "large-v3-turbo"
_SMALL_WILL_DO = ("es", "pt", "ta")
# What `small` hears as noise, more than half the letters wrong. The whole
# video goes to the big model for these, or there is no picking clips from it.
SMALL_CANNOT_HEAR = ("bn", "mr", "te")
_SMALLER_THAN_SMALL = ("tiny", "tiny.en", "base", "base.en")

# Hindi has a model of its own. Whisper writes the English in a Hindi sentence
# in Devanagari, as it sounded, and nothing downstream can always get the word
# back: "unlock" was captioned "an jaan lok". Oriserve's Hindi2Hinglish-Apex is
# large-v3-turbo trained to write Hinglish directly, English words in English.
# This is its CTranslate2 conversion, half the size of large-v3-turbo and, on a
# CPU, no slower than `small` on the same Hindi, with half the errors. Apache
# 2.0. The revision is pinned so the file every copy of the app downloads is the
# one that was tested.
HINGLISH_MODEL = "abhayhadez/anchor-hinglish-apex-ct2"
REVISIONS = {HINGLISH_MODEL: "e41e8d4018b2db4455e5945ea2384913c6c82029"}


def model_options(name: Optional[str]) -> Dict:
    """What a model needs asked of it beyond the ordinary, for transcribe().

    Over sound that is not speech the Hinglish model writes "nan" until it runs
    out of room, and Whisper then tries again at five more temperatures: 30
    seconds of noise took 290 on a CPU. So the token is ruled out (" nan",
    "nan" and " Nan" in the large-v3 vocabulary) and it gets one second try.
    None at all let an unclear word through as "davadavadava", and forbidding
    repeats outright broke people who do repeat themselves ("haan haan").
    """
    if name != HINGLISH_MODEL:
        return {}
    return {"language": "en", "temperature": [0.0, 0.4], "best_of": 1,
            "suppress_tokens": [-1, 14067, 17622, 18852]}


def caption_model(language: Optional[str], device: str) -> str:
    """Which Whisper model hears a clip's words for its captions.

    CAPTION_WHISPER_MODEL, when set, always wins. Otherwise English (and an
    unknown language) uses the same model as the source transcript, as it
    always has, Hindi gets the Hinglish model, and any other language gets a
    bigger one.
    """
    from . import limits, user_config

    chosen = user_config.get("CAPTION_WHISPER_MODEL", "").strip()
    if chosen:
        return chosen
    if (language or "").strip().lower() == "hi" and limits.big_caption_model_fits():
        return HINGLISH_MODEL
    return _general_model(language, device)


def _general_model(language: Optional[str], device: str) -> str:
    """The model for a language that has none of its own, or whose own won't load."""
    from . import limits
    from .config import LOCAL_WHISPER_MODEL

    lang = (language or "").strip().lower()
    if not lang or lang == "en":
        return LOCAL_WHISPER_MODEL
    if limits.big_caption_model_fits() and (
            device == "cuda" or (lang not in _SMALL_WILL_DO and
                                 LOCAL_WHISPER_MODEL in ("small", *_SMALLER_THAN_SMALL))):
        return BIG_MODEL
    return "small" if LOCAL_WHISPER_MODEL in _SMALLER_THAN_SMALL else LOCAL_WHISPER_MODEL


def _load(device: str, name: Optional[str] = None):
    """The Whisper model on `device`, loaded once for the whole batch."""
    global _model, _model_device, _model_name
    from .config import LOCAL_WHISPER_MODEL
    name = name or LOCAL_WHISPER_MODEL
    # A bigger model is downloaded the first time it is used. Offline, or out
    # of disk, the captions are still worth having from a lesser one.
    tries = [name]
    if name == HINGLISH_MODEL:
        tries.append(_general_model("hi", device))
    tries.append(LOCAL_WHISPER_MODEL)
    tries = [n for n in dict.fromkeys(tries)
             if n not in _unavailable or n == LOCAL_WHISPER_MODEL]
    if _model is not None and _model_device == device and _model_name == tries[0]:
        return _model

    from .local.transcriber import _register_cuda_dlls, whisper_model_class
    _register_cuda_dlls()
    WhisperModel = whisper_model_class()

    from . import limits
    how = {"device": device, "compute_type": limits.whisper_compute(device),
           "cpu_threads": limits.whisper_threads()}
    for i, name in enumerate(tries):
        try:
            _model = WhisperModel(name, revision=REVISIONS.get(name), **how)
            break
        except Exception as e:
            if i == len(tries) - 1:
                raise
            _unavailable.add(name)
            print(f"[words] could not load the {name} model for captions "
                  f"({(str(e).splitlines() or [''])[0][:120]}) - using {tries[i + 1]}",
                  flush=True)
    _model_device, _model_name = device, name
    return _model


def release() -> None:
    """Let go of the model. The next clip loads it again."""
    global _model, _model_device, _model_name
    with _lock:
        _model = None
        _model_device = None
        _model_name = None
        _unavailable.clear()


def _device() -> str:
    from . import accel
    from .local.transcriber import _register_cuda_dlls
    device, _ = accel.whisper_device(_register_cuda_dlls)
    return device


def hear_language(path: str, segments: List[Dict]) -> Optional[str]:
    """The language spoken in a video whose transcript doesn't say, or None.

    An imported .srt names no language, and its text can't be trusted for one:
    subtitles are often a translation. So Whisper listens to half a minute at
    a few places where the transcript says someone is speaking, and the
    language it is surest of across them wins.
    """
    from .local.transcriber import _read_slice

    if not segments:
        return None
    # Spread from the first two on: a clear video is settled by those.
    spots = [round(len(segments) * f) for f in (0.3, 0.7, 0.5, 0.1, 0.9)]
    starts = [float(segments[min(i, len(segments) - 1)]["start"]) for i in spots]
    try:
        sounds = [a for a in (_read_slice(path, s, 30.0) for s in dict.fromkeys(starts))
                  if len(a) >= 16000]
    except RuntimeError as e:
        print(f"[words] could not listen for the language ({e})", flush=True)
        return None
    if not sounds:
        return None
    try:
        first = _device()
    except Exception:
        first = "cpu"
    for device in dict.fromkeys((first, "cpu")):
        votes: Dict[str, float] = {}
        try:
            with _lock:
                model = _load(device)
                for sound in sounds:
                    proc.wait_if_paused()
                    proc.raise_if_cancelled()
                    lang, sure = model.detect_language(sound)[:2]
                    votes[lang] = votes.get(lang, 0.0) + float(sure)
                    if len(votes) == 1 and votes[lang] >= 1.6:
                        break
        except proc.Cancelled:
            raise
        except Exception as e:  # noqa: BLE001 - costs the captions a guess, not the run
            print(f"[words] could not hear the language on {device} "
                  f"({(str(e).splitlines() or [''])[0][:120]})", flush=True)
            if device == "cuda":
                from . import accel
                accel.mark_cuda_failed(e)
            continue
        finally:
            release()
        return max(votes, key=votes.get)
    return None


_announced: set = set()


def _first_time(name: str) -> str:
    size = {HINGLISH_MODEL: "0.8", BIG_MODEL: "1.6"}.get(name)
    return f" ({size} GB, downloaded the first time)" if size else ""


def _listen(audio, language: Optional[str], device: str) -> List[Dict]:
    name = caption_model(language, device)
    if (name, language) not in _announced:
        _announced.add((name, language))
        print(f"[words] captions heard by the {name} model"
              + (f", in {language}" if language else "")
              + _first_time(name),
              flush=True)
    from .config import whisper_beam
    model = _load(device, name)
    # Asked of the model that loaded, not the one wanted: the Hinglish model
    # was trained under the English tag, and any other Whisper given that tag
    # translates Hindi instead of writing it down.
    hinglish = _model_name == HINGLISH_MODEL
    segments, _info = model.transcribe(audio, **{
        "language": language,
        "beam_size": whisper_beam(device, _model_name),
        "word_timestamps": True,
        "condition_on_previous_text": False,
        **model_options(_model_name)})
    words: List[Dict] = []
    for seg in segments:
        # Held between segments, the same way the source transcription is:
        # Pause cannot suspend a model running inside this process, but it
        # can stop it being asked for the next window.
        proc.wait_if_paused()
        if (float(getattr(seg, "no_speech_prob", 0.0) or 0.0) > _NO_SPEECH
                and float(getattr(seg, "avg_logprob", 0.0) or 0.0) < _LOW_LOGPROB):
            continue
        first = len(words)
        for w in getattr(seg, "words", None) or []:
            raw = str(getattr(w, "word", "") or "")
            text = raw.strip()
            # "l" and "'utilisation" are one written word; so are "jaise" and
            # "-jaise". Whisper says so by leaving out the space.
            if len(words) > first and len(text) > 1 and raw[0] in "'’-":
                words[-1]["word"] += text
                words[-1]["end"] = max(words[-1]["end"], round(float(w.end), 3))
                continue
            if hinglish:
                text = casual(text, words[-1]["word"] if words else "")
            if not text:
                continue
            start, end = float(w.start), float(w.end)
            if end <= start:
                end = start + 0.05
            words.append({"start": round(start, 3), "end": round(end, 3), "word": text,
                          "p": round(float(getattr(w, "probability", 1.0) or 0.0), 3)})
    return words


def transcribe_words(path: str, language: Optional[str] = None) -> List[Dict]:
    """Every spoken word in `path`: [{start, end, word, p}], in clip seconds.

    Returns [] when faster-whisper is not installed, when the clip has no
    speech, or when listening fails -- captions and cuts are garnish on a
    finished clip, and losing the clip over them would be the wrong trade.
    A GPU that fails partway is marked broken and the clip is done again on
    the CPU, the same way the source transcription behaves.
    """
    lang = (language or "").strip().lower() or None
    if lang == "auto":
        lang = None

    from .local.transcriber import read_audio
    with _lock:
        # Read before the GPU is tried, so a clip with no sound, or a run
        # stopped here, is not taken for a GPU that failed.
        try:
            audio = read_audio(path)
        except proc.Cancelled:
            raise
        except Exception as e:
            print(f"[words] could not listen to the clip ({str(e).splitlines()[0][:140]})",
                  flush=True)
            return []
        try:
            device = _device()
        except Exception:
            device = "cpu"
        try:
            return _listen(audio, lang, device)
        except ImportError:
            print("[words] faster-whisper is not installed - no captions or cuts",
                  flush=True)
            return []
        except Exception as e:
            if device != "cuda":
                print(f"[words] could not listen to the clip ({str(e).splitlines()[0][:140]})",
                      flush=True)
                return []
            from . import accel
            accel.mark_cuda_failed(e)
            print(f"[words] the GPU stopped ({str(e).splitlines()[0][:120]}) - "
                  f"listening on the CPU instead", flush=True)
        try:
            return _listen(audio, lang, "cpu")
        except Exception as e:
            print(f"[words] could not listen to the clip ({str(e).splitlines()[0][:140]})",
                  flush=True)
            return []
