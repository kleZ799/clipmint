"""FastAPI app behind the Shorts UI.

Requests never block on the pipeline — POST /api/jobs enqueues and returns
immediately, and the browser follows progress over SSE.

Run it with:
    python -m webapp
"""
import asyncio
import contextlib
import copy
import errno
import json
import os
import re
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from python_multipart.multipart import MultipartParser, parse_options_header

from shorts_generator import captions as caption_styles
from shorts_generator import framing
from shorts_generator.version import SITE_URL
from shorts_generator.layout_spec import (
    ASPECT_PRESETS, EDIT_FIELDS, LayoutSpec, parse_layout_prompt,
)
from . import notify, updater, youtube_stats
from .jobs import STORE, caption_language, clip_length, job_kind, regenerate_seo, rename_to_title

STATIC_DIR = Path(__file__).parent / "static"
UPLOAD_DIR = Path("webapp_uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

VIDEO_SUFFIXES = {".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v", ".ts", ".flv"}

app = FastAPI(title="ClipMint")


@app.on_event("startup")
async def _check_views() -> None:
    """Read how the channel's Shorts did, when the last look is stale.

    In the background, after the runs on disk are known, so the numbers land
    on the clips they belong to. See webapp/youtube_stats.py.
    """
    def run():
        try:
            STORE.restore()
            youtube_stats.maybe_check_at_launch(STORE)
        except Exception as e:  # noqa: BLE001 - a missed check waits for the next launch
            print(f"[youtube] could not check views at launch: {e}", flush=True)
    import threading
    threading.Thread(target=run, name="views-at-launch", daemon=True).start()


@app.on_event("startup")
async def _check_playbook() -> None:
    """Look for a newer growth playbook, once a day, without holding anything up.

    See shorts_generator/playbook.py. The titles written in the meantime use the
    copy already on disk.
    """
    from shorts_generator import playbook
    playbook.refresh_in_background()


@app.on_event("startup")
async def _watch_post_plan() -> None:
    """Raise the TikTok and Instagram reminders when they come due."""
    from webapp import post_plan
    post_plan.start()


@app.on_event("startup")
async def _count_launch() -> None:
    """One anonymous launch count, only if the person said yes. See shorts_generator/ping.py."""
    from shorts_generator import ping
    ping.send_launch()


class PingChoice(BaseModel):
    allow: bool


@app.get("/api/ping")
async def ping_state() -> dict:
    from shorts_generator import ping
    answer = ping.consent()
    return {"live": ping.live(), "asked": answer is not None, "allowed": bool(answer)}


@app.post("/api/ping")
async def ping_choose(req: PingChoice) -> dict:
    from shorts_generator import ping
    ping.set_consent(req.allow)
    if req.allow:
        ping.send_launch()
    return {"allowed": bool(req.allow)}


# --- request models -------------------------------------------------------

class ResolveRequest(BaseModel):
    url: str


class EditChoice(BaseModel):
    """The edit controls under Render: captions and the auto-edit switches.

    None means "not sent", which leaves the default -- how a client that
    predates these controls still behaves.
    """
    captions: Optional[str] = None
    caption_font: Optional[str] = None
    caption_color: Optional[str] = None
    caption_text_color: Optional[str] = None
    caption_position: Optional[str] = None
    caption_size: Optional[str] = None
    caption_box: Optional[bool] = None
    cut_pauses: Optional[bool] = None
    punch_ins: Optional[bool] = None
    emoji: Optional[bool] = None
    broll: Optional[bool] = None
    title_on_screen: Optional[bool] = None
    hook_line: Optional[bool] = None
    music: Optional[bool] = None
    music_level: Optional[str] = None
    voice_boost: Optional[str] = None
    action_zooms: Optional[bool] = None
    sfx: Optional[bool] = None
    reactions: Optional[bool] = None


class CountChoice(BaseModel):
    # The clip-count control: a number, or "Auto" to let it follow the
    # video's length. Both None means a client that predates the control.
    num_clips: Optional[int] = None
    auto_clips: Optional[bool] = None


class LayoutPreviewRequest(EditChoice, CountChoice):
    prompt: str = ""
    use_llm: bool = True
    # An explicit pick from the UI toggle. None means "whatever the words say",
    # which is how this worked before the toggle existed.
    aspect_ratio: Optional[str] = None
    content_kind: Optional[str] = None


class JobRequest(EditChoice, CountChoice):
    source: str
    prompt: str = ""
    download_format: str = "best"
    # English rather than None. Left to auto-detect, whisper drifts on game
    # audio and music beds and starts emitting fluent nonsense in whatever
    # language it guessed -- a 3h47m English stream came back 703 of 1097
    # cues in Korean. "auto" is still available for genuinely mixed sources.
    language: Optional[str] = "en"
    use_llm: bool = True
    aspect_ratio: Optional[str] = None
    # The checkbox in the render panel. None means "whatever the prompt said",
    # which is how a client that predates the toggle still behaves.
    hook_replay: Optional[bool] = None
    # The "Kind of video" picker. None or "auto" leaves it to the prompt's own
    # words, and then to the ranker.
    content_kind: Optional[str] = None
    # "Captions only": the whole video, captioned, nothing cut and nothing
    # ranked. The clip count and length do not apply to it.
    captions_only: bool = False


# --- routes ---------------------------------------------------------------

# The page's own stylesheet, written into it rather than linked. A link is a
# second request, and when that one request fails the window has nothing to
# retry it with: the app opened as bare black-on-white HTML, the sidebar
# lying over the page, until it was closed and opened again. One response
# either has the styles or does not arrive at all.
STYLESHEET_LINK = '<link rel="stylesheet" href="/static/style.css">'


def _page() -> str:
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    css = (STATIC_DIR / "style.css").read_text(encoding="utf-8")
    return html.replace(STYLESHEET_LINK, f"<style>\n{css}\n</style>", 1)


@app.get("/", response_class=HTMLResponse)
async def index() -> HTMLResponse:
    return HTMLResponse(
        _page(),
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/api/options")
async def options() -> dict:
    """What the UI needs to render its controls."""
    return {
        "aspect_ratios": [
            {"value": k, "width": v[0], "height": v[1]} for k, v in ASPECT_PRESETS.items()
        ],
        "layouts": [
            {"value": "stacked", "label": "Webcam on top",
             "hint": "Your camera above, gameplay below. Best for streams."},
            {"value": "facetrack", "label": "Follow the face",
             "hint": "One frame, crop tracks the speaker. Best for talking heads."},
            {"value": "center", "label": "Gameplay only",
             "hint": "Plain centre crop, no webcam panel."},
        ],
        "corners": ["bottom-left", "bottom-right", "top-left", "top-right"],
        "captions": caption_styles.options(),
        "caption_fonts": caption_styles.font_options(),
        "caption_positions": list(caption_styles.POSITIONS),
        "caption_highlights": list(caption_styles.HIGHLIGHTS),
        "caption_text_colours": list(caption_styles.TEXT_COLOURS),
    }


class SettingsRequest(BaseModel):
    provider: str = "gemini"
    api_key: str = ""
    model: Optional[str] = None
    # The address of a custom provider (DeepSeek, a self-hosted server). Only
    # read for provider "custom".
    base_url: Optional[str] = None
    # Store the key but keep the current provider — this is how an OpenAI key
    # gets saved as the thing that takes over when Gemini's day runs out,
    # rather than as a switch away from Gemini.
    as_fallback: bool = False
    # A self-imposed daily request cap, so a provider that bills instead of
    # cutting you off still has a line to draw a meter against. "" clears it.
    daily_limit: Optional[str] = None
    # Ollama only: where its server is, if not this computer's default port.
    host: Optional[str] = None


def _gemini_model_options() -> list:
    """Models to offer, asked of the API and annotated with known limits.

    The available list has to come from the account: a hardcoded one went
    stale and offered a retired model, which 404'd in the middle of a run.
    The free-tier numbers stay local because the API does not report them —
    so a model we have no number for is offered with none, rather than a
    guess dressed up as fact.
    """
    from shorts_generator import usage
    from shorts_generator.local.llm import list_gemini_models

    known = usage.FREE_TIER_DAILY_LIMITS
    names = list_gemini_models() or list(known)
    opts = [{"value": n, "daily_free": known.get(n)} for n in names]
    # Ones with a confirmed allowance first, biggest first — that is the
    # number someone picking a model is actually shopping for.
    opts.sort(key=lambda o: (o["daily_free"] is None, -(o["daily_free"] or 0), o["value"]))
    return opts


# Groq's own /models endpoint needs a key, and the UI has to render this
# panel before one exists. The free-tier line-up is short and stable enough
# to state, and an unknown model typed into settings.json still works --
# this list is a convenience, not a whitelist.
GROQ_MODEL_OPTIONS = [
    {"value": "openai/gpt-oss-120b", "note": "120B — best judgement, the default"},
    {"value": "qwen/qwen3.8-27b", "note": "27B — strongest at holding a JSON schema"},
    {"value": "qwen/qwen3.6-27b", "note": "27B — previous Qwen"},
    {"value": "openai/gpt-oss-20b", "note": "20B — fastest, weakest ranking"},
]

# OpenRouter's free line-up changes month to month, so the first entry is its
# own router across whichever free models are up today. Any model ID from
# openrouter.ai/models can be typed in instead, paid ones included.
OPENROUTER_MODEL_OPTIONS = [
    {"value": "openrouter/free", "note": "picks a free model for you, the default"},
    {"value": "google/gemma-4-31b-it:free", "note": "Google's open model, can see images"},
    {"value": "nvidia/nemotron-3-ultra-550b-a55b:free", "note": "the biggest free model, text only"},
    {"value": "openrouter/auto", "note": "paid, the best model for each request"},
]

# Claude has no free tier, so the note beside each is what it costs: dollars
# per million tokens in, then out. A long video is a few hundred thousand in.
ANTHROPIC_MODEL_OPTIONS = [
    {"value": "claude-opus-5-5", "note": "best judgement, the default ($4 in, $20 out)"},
    {"value": "claude-sonnet-5-5", "note": "faster, half the price ($2 in, $10 out)"},
    {"value": "claude-haiku-5-5", "note": "fastest and cheapest ($0.10 in, $0.50 out)"},
    {"value": "claude-fable-5-2", "note": "most capable, most expensive ($8 in, $40 out)"},
]

# What to suggest pulling when Ollama is running but empty, and which pulled
# model to start on: the first of these that is there, else the biggest.
# Sized for the 8 GB GPUs most people asking for this have.
OLLAMA_SUGGESTED = ["qwen3:8b", "qwen2.5vl:7b", "gemma3:12b", "llama3.1:8b"]


def _ollama_model_options() -> Optional[list]:
    """Pulled models, with size and whether each can see. None if Ollama is down."""
    from shorts_generator.local.llm import OllamaError, list_ollama_models
    try:
        models = list_ollama_models()
    except OllamaError:
        return None
    out = []
    for m in models:
        bits = [m["params"] or f"{m['size'] / 1e9:.1f} GB"]
        bits.append("can see frames" if m["vision"] else "text only")
        out.append({"value": m["value"], "note": ", ".join(bits)})
    return out


def _check_custom(base_url: str, key: str, model: str) -> None:
    """One tiny request to the address, key and model given. Raises if any is wrong.

    Run before anything is saved, so a typo in the address or the model name is
    caught here rather than in the middle of a run. The key is never echoed back.
    """
    from openai import OpenAI  # type: ignore
    client = OpenAI(api_key=key, base_url=base_url, timeout=30)
    client.chat.completions.create(
        model=model, max_tokens=16,
        messages=[{"role": "user", "content": "Reply with the word OK."}],
    )


def _custom_error(e: Exception, key: str) -> str:
    text = str(e).strip().splitlines()[0][:200] if str(e).strip() else e.__class__.__name__
    return text.replace(key, "••••") if key else text


def _check_ollama(model: str) -> str:
    """Ollama is up and has something to rank with. Returns the model to use.

    Raises HTTPException with what to do next, because "could not connect"
    on its own does not tell someone who has never used Ollama much.
    """
    from shorts_generator.local.llm import OllamaError, list_ollama_models
    try:
        models = [m["value"] for m in list_ollama_models()]
    except OllamaError as e:
        raise HTTPException(400, str(e))
    if not models:
        raise HTTPException(400, "Ollama is running but has no models yet. In a terminal, "
                                 f"run: ollama pull {OLLAMA_SUGGESTED[0]}  (about 5 GB), "
                                 "then save again.")
    if model:
        # "qwen3" and "qwen3:latest" are the same model to Ollama.
        tagged = model if ":" in model else model + ":latest"
        if model not in models and tagged not in models:
            raise HTTPException(400, f"{model} isn't pulled into Ollama. Run: ollama pull {model}")
        return model
    return next((m for m in OLLAMA_SUGGESTED if m in models), models[0])


@app.get("/api/settings")
async def get_settings() -> dict:
    """What the UI needs to decide whether to show first-run setup.

    Never returns the key itself — only whether one is present, and where
    it came from, so the user knows which knob actually controls it.
    """
    from shorts_generator import usage, user_config
    from shorts_generator.config import current_model, current_provider

    from shorts_generator.config import gemini_keys

    provider = current_provider()
    from_env = bool(os.getenv("GEMINI_API_KEY") or os.getenv("OPENAI_API_KEY")
                    or os.getenv("GROQ_API_KEY") or os.getenv("OPENROUTER_API_KEY")
                    or os.getenv("ANTHROPIC_API_KEY"))
    return {
        "has_key": user_config.has_llm_key(),
        "provider": provider,
        "model": current_model(provider),
        "source": "environment" if from_env else "settings file",
        "config_path": str(user_config.config_path()),
        "ffmpeg": shutil.which("ffmpeg") is not None,
        # Which providers are already set up, so the UI can offer a switch
        # rather than asking for a key that is on disk already.
        "keys": {
            "gemini": bool(user_config.get("GEMINI_API_KEY")),
            "groq": bool(user_config.get("GROQ_API_KEY")),
            "openrouter": bool(user_config.get("OPENROUTER_API_KEY")),
            "openai": bool(user_config.get("OPENAI_API_KEY")),
            "anthropic": bool(user_config.get("ANTHROPIC_API_KEY")),
            # Set up when an address, a model and a key are all saved.
            "custom": bool(user_config.get("CUSTOM_API_KEY")
                           and user_config.get("CUSTOM_BASE_URL")
                           and user_config.get("CUSTOM_MODEL")),
            # No key: a chosen model is what "set up" means for Ollama.
            "ollama": bool(user_config.get("OLLAMA_MODEL")),
            # Not a model: the stock-footage library B-roll is drawn from.
            "pexels": bool(user_config.get("PEXELS_API_KEY")),
            # B-roll's fallback library, searched when Pexels can't help.
            "pixabay": bool(user_config.get("PIXABAY_API_KEY")),
        },
        "daily_limits": {
            "gemini": user_config.get("GEMINI_DAILY_LIMIT"),
            "openai": user_config.get("OPENAI_DAILY_LIMIT"),
        },
        # An env var (or a .env beside the source) outranks the settings file
        # by design. Saying so is the difference between a switch that looks
        # broken and one that explains itself.
        "provider_pinned": bool(os.getenv("LLM_PROVIDER", "").strip()),
        # The free allowance differs enormously between Gemini models — 20 a
        # day on one, hundreds on another — and picking the wrong one is the
        # difference between a working afternoon and a paid API. Offered here
        # so the choice is made with the number in view.
        "gemini_models": _gemini_model_options(),
        "groq_models": GROQ_MODEL_OPTIONS,
        "openrouter_models": OPENROUTER_MODEL_OPTIONS,
        "anthropic_models": ANTHROPIC_MODEL_OPTIONS,
        # Asked of the server, and only when it is the one in use: probing a
        # port nobody is listening on would slow every settings load.
        # None means not answering, [] means answering with nothing pulled.
        "ollama_models": _ollama_model_options() if provider == "ollama" else [],
        "ollama_host": user_config.get("OLLAMA_HOST", ""),
        # The address is not a secret, so the form can show what is saved.
        "custom_base_url": user_config.get("CUSTOM_BASE_URL", ""),
        "model_pinned": bool(os.getenv(f"{provider.upper()}_MODEL", "").strip()),
        # Spare Gemini keys, counted rather than shown: a key is a secret.
        "gemini_spare_keys": max(0, len(gemini_keys()) - 1),
        "gemini_spares_pinned": bool(os.getenv("GEMINI_EXTRA_KEYS", "").strip()),
    }


@app.get("/api/usage")
async def get_usage() -> dict:
    """Today's API spend, so the daily cap is visible before it bites."""
    from shorts_generator import usage, user_config
    from shorts_generator.config import current_model, current_provider

    # Report each provider against the model actually selected for it.
    snap = usage.snapshot({"gemini": current_model("gemini"),
                           "openai": current_model("openai")})
    provider = current_provider()
    snap["provider"] = provider
    snap["model"] = current_model(provider)
    # Whether a spent Gemini day would actually be survivable, and on what:
    # the first configured provider in the order the fallback ladder tries.
    fallback = next((name for ident, name, key in (
        ("gemini", "Gemini", "GEMINI_API_KEY"),
        ("groq", "Groq", "GROQ_API_KEY"),
        ("openrouter", "OpenRouter", "OPENROUTER_API_KEY"),
        ("openai", "OpenAI", "OPENAI_API_KEY"),
        ("ollama", "Ollama", "OLLAMA_MODEL"),
        ("anthropic", "Claude", "ANTHROPIC_API_KEY"),
        ("custom", "Custom", "CUSTOM_API_KEY"),
    ) if ident != provider and user_config.get(key)), None)
    snap["fallback_ready"] = bool(fallback)
    snap["fallback_to"] = fallback

    # A provider that is set up but unused today still has a budget worth
    # showing — the whole point of a meter is to read it *before* spending.
    for name, key in (("gemini", "GEMINI_API_KEY"), ("openai", "OPENAI_API_KEY")):
        if name in snap["providers"] or not user_config.get(key):
            continue
        model = current_model(name)
        limit = usage.daily_limit(name, model)
        snap["providers"][name] = {
            "used": 0, "model": model, "limit": limit or None,
            "remaining": limit or None, "exhausted": False,
        }
    return snap


@app.post("/api/settings")
async def set_settings(req: SettingsRequest) -> dict:
    from shorts_generator import user_config

    provider = (req.provider or "gemini").strip().lower()
    # A mapping rather than a chain of two-way ternaries: with three providers
    # the "gemini or else openai" shape silently files Groq's key under
    # OpenAI's name, which is the kind of bug that only shows up as a
    # confusing auth failure much later.
    prefixes = {"gemini": "GEMINI", "openai": "OPENAI", "groq": "GROQ",
                "openrouter": "OPENROUTER", "anthropic": "ANTHROPIC", "ollama": "OLLAMA",
                "custom": "CUSTOM"}
    if provider not in prefixes:
        raise HTTPException(400, "Provider must be 'gemini', 'groq', 'openrouter', "
                                 "'openai', 'anthropic', 'ollama' or 'custom'.")
    prefix = prefixes[provider]

    if provider == "ollama":
        # No key to store. Saving means: the server answers, and a model is
        # chosen -- the one asked for, the one already saved, or a sensible
        # pick from what is pulled.
        # The address has to be saved for the check to use it, and put back
        # if the check fails, or a typo would stay behind as the setting.
        before = str(user_config.load().get("OLLAMA_HOST") or "")
        if req.host is not None:
            user_config.save({"OLLAMA_HOST": req.host.strip()})
        wanted = (req.model or "").strip() or user_config.get("OLLAMA_MODEL", "")
        try:
            model = await asyncio.to_thread(_check_ollama, wanted)
        except HTTPException:
            if req.host is not None:
                user_config.save({"OLLAMA_HOST": before})
            raise
        values = {"OLLAMA_MODEL": model}
        if not req.as_fallback:
            values["LLM_PROVIDER"] = "ollama"
        path = user_config.save(values)
        return {"saved": True, "config_path": str(path), "model": model,
                "has_key": user_config.has_llm_key()}

    if provider == "custom":
        # Three things are needed, and each can be kept from before: the
        # address, the model name and the key. All three are checked with one
        # request before anything is written.
        from shorts_generator import user_config as uc
        base = (req.base_url if req.base_url is not None
                else uc.get("CUSTOM_BASE_URL", "") or "").strip().rstrip("/")
        if not base.lower().startswith(("https://", "http://")):
            raise HTTPException(400, "Enter the service's address, starting with https://, "
                                     "for example https://api.deepseek.com/v1.")
        model = (req.model if req.model is not None
                 else uc.get("CUSTOM_MODEL", "") or "").strip()
        if not model:
            raise HTTPException(400, "Enter the model name your provider gives you, "
                                     "for example deepseek-chat.")
        key = (req.api_key or "").strip() or uc.get("CUSTOM_API_KEY", "")
        if not key:
            raise HTTPException(400, "Paste an API key first.")
        try:
            await asyncio.to_thread(_check_custom, base, key, model)
        except Exception as e:
            raise HTTPException(400, "That did not work: "
                                     f"{_custom_error(e, key)}. Check the address, the key "
                                     "and the model name, then save again.")
        values = {"CUSTOM_BASE_URL": base, "CUSTOM_MODEL": model, "CUSTOM_API_KEY": key}
        if not req.as_fallback:
            values["LLM_PROVIDER"] = "custom"
        path = uc.save(values)
        return {"saved": True, "config_path": str(path), "model": model,
                "has_key": uc.has_llm_key()}

    key = (req.api_key or "").strip()
    key_name = f"{prefix}_API_KEY"
    # Switching to a provider whose key is already stored must not demand the
    # key again — retyping a secret you already saved is not a security step,
    # it is just a reason to keep the wrong provider selected.
    if not key and not user_config.get(key_name):
        raise HTTPException(400, "Paste an API key first.")
    # A key saved under the wrong provider is accepted without complaint and
    # only fails mid-run, as a 401 naming a provider the person may never have
    # chosen. Two people hit exactly that with a Gemini key filed as OpenAI's.
    from shorts_generator.config import PROVIDER_LABELS, misplaced_key
    owner = misplaced_key(provider, key) if key else None
    if owner:
        raise HTTPException(400, f"That key is from {PROVIDER_LABELS[owner]}, not "
                                 f"{PROVIDER_LABELS[provider]}. Choose "
                                 f"{PROVIDER_LABELS[owner]} as the provider, then "
                                 f"paste it again.")

    values = {} if req.as_fallback else {"LLM_PROVIDER": provider}
    if key:
        values[key_name] = key
    if req.model:
        model = req.model.strip()
        if provider == "gemini":
            # Prove it works before storing it, so a dead model is caught here
            # rather than partway through a render that already cost a
            # download and a transcription.
            from shorts_generator.local.llm import check_gemini_model
            problem = await asyncio.to_thread(check_gemini_model, model)
            if problem:
                raise HTTPException(400, problem)
        values[f"{prefix}_MODEL"] = model
    if req.daily_limit is not None:
        cap = req.daily_limit.strip()
        if cap and not cap.isdigit():
            raise HTTPException(400, "The daily cap must be a whole number of requests.")
        values[f"{prefix}_DAILY_LIMIT"] = cap

    new_gemini_key = (provider == "gemini" and key
                      and key != user_config.get("GEMINI_API_KEY"))
    path = user_config.save(values)
    if new_gemini_key:
        # "Spent for today" was said of the old key, not this one.
        from shorts_generator import usage
        usage.forget("gemini")
    return {"saved": True, "config_path": str(path),
            "has_key": user_config.has_llm_key()}


class GeminiSparesRequest(BaseModel):
    # One key per line (or comma-separated). Empty removes them all.
    keys: str = ""


@app.post("/api/settings/gemini-spares")
async def set_gemini_spares(req: GeminiSparesRequest) -> dict:
    """Spare Gemini keys, tried in order when the main key's day runs out.

    Replaces the whole list rather than adding to it: the keys are never sent
    back to the page, so there is no list there to edit one entry of.
    """
    from shorts_generator import user_config
    from shorts_generator.config import gemini_keys, misplaced_key

    keys = [k for k in re.split(r"[\s,;]+", req.keys or "") if k]
    # Dots too: Google's newer keys start "AQ.".
    bad = [k for k in keys if not re.fullmatch(r"[A-Za-z0-9_.\-]{20,120}", k)
           or misplaced_key("gemini", k)]
    if bad:
        raise HTTPException(400, "That doesn't look like a list of Gemini keys. Paste one "
                                 "key per line, each from aistudio.google.com/apikey.")
    if keys and not user_config.get("GEMINI_API_KEY"):
        raise HTTPException(400, "Save a main Gemini key first. These are spares for it.")
    user_config.save({"GEMINI_EXTRA_KEYS": "\n".join(dict.fromkeys(keys))})
    return {"saved": True, "spares": max(0, len(gemini_keys()) - 1)}


class AnyKeyRequest(BaseModel):
    key: str = ""


@app.post("/api/settings/any-key")
async def add_any_key(req: AnyKeyRequest) -> dict:
    """Take a key from any provider and file it where it helps.

    A tester whose free quota ran out spent ages working out where a second
    key goes. Keys say whose they are by how they start, so the person only
    pastes and the app decides:

      Gemini, first key       the main key (a fallback, when another
                              provider is the chosen one)
      Gemini, another one     a spare, tried when the others' day is spent
      another provider's      that provider's key, a fallback once the
                              chosen one runs out (or the provider, when no
                              model key is saved at all)
      "sk-..." or unknown,    the custom provider's new key, while that is the
                              chosen one: DeepSeek's keys start like OpenAI's
    """
    from shorts_generator import user_config
    from shorts_generator.config import (PROVIDER_LABELS, current_provider,
                                         gemini_keys, key_owner)

    key = (req.key or "").strip()
    if not key:
        raise HTTPException(400, "Paste a key first.")
    if not re.fullmatch(r"[A-Za-z0-9_.\-]{20,200}", key):
        raise HTTPException(400, "That doesn't look like an API key. Copy it again, "
                                 "without spaces or quotes.")
    owner = key_owner(key)
    # OpenAI's own keys now say so (sk-proj-, sk-svcacct-). A plain "sk-" one
    # pasted while a custom provider is chosen is that provider's.
    if (current_provider() == "custom" and user_config.get("CUSTOM_BASE_URL")
            and (owner is None or (owner == "openai" and not key.startswith(
                ("sk-proj-", "sk-svcacct-", "sk-admin-"))))):
        owner = "custom"
    if owner is None:
        raise HTTPException(400, "Can't tell which service that key is from. Open "
                                 "Settings, choose the provider, and paste it there.")
    label = PROVIDER_LABELS[owner]
    had_any = user_config.has_llm_key()

    if owner == "gemini":
        keys = gemini_keys()
        if key in keys:
            return {"provider": owner, "label": label, "role": "already",
                    "spares": max(0, len(keys) - 1)}
        if not keys:
            values = {"GEMINI_API_KEY": key}
            if not had_any:
                values["LLM_PROVIDER"] = "gemini"
            user_config.save(values)
            from shorts_generator import usage
            usage.forget("gemini")
            # With another provider chosen, it takes over when that one fails.
            role = "fallback" if had_any else "main"
        else:
            extra = [k for k in re.split(r"[\s,;]+", user_config.get("GEMINI_EXTRA_KEYS", "") or "") if k]
            user_config.save({"GEMINI_EXTRA_KEYS": "\n".join(dict.fromkeys(extra + [key]))})
            role = "spare"
        return {"provider": owner, "label": label, "role": role,
                "spares": max(0, len(gemini_keys()) - 1)}

    name = f"{owner.upper()}_API_KEY"
    old = user_config.get(name, "")
    if old == key:
        return {"provider": owner, "label": label, "role": "already", "spares": 0}
    values = {name: key}
    if not had_any:
        values["LLM_PROVIDER"] = owner
    user_config.save(values)
    return {"provider": owner, "label": label,
            "role": "replaced" if old else ("main" if not had_any else "fallback"),
            "spares": 0}


@app.get("/api/fonts/{name}")
async def caption_font(name: str) -> FileResponse:
    """A caption font, so the style picker and the preview show the real type.

    Only the files a caption style names are served -- the name is checked
    against that list, never joined onto a path as given.
    """
    from shorts_generator.bundled import asset_dir

    allowed = {p["file"] for p in caption_styles.PRESETS.values()}
    allowed |= {f["file"] for f in caption_styles.FONTS.values()}
    folder = asset_dir("fonts")
    if folder is None or name not in allowed or not (folder / name).exists():
        raise HTTPException(404, "No such font")
    return FileResponse(folder / name, media_type="font/ttf",
                        headers={"Cache-Control": "max-age=86400"})


class PixabayRequest(BaseModel):
    # Empty removes the stored key.
    api_key: str = ""


@app.post("/api/settings/pixabay")
async def set_pixabay(req: PixabayRequest) -> dict:
    """Store the key for B-roll's fallback library, apart from Pexels and the
    model keys. Whether one is on file comes back with the other keys."""
    from shorts_generator import user_config

    key = (req.api_key or "").strip()
    if key and not re.fullmatch(r"[A-Za-z0-9-]{20,100}", key):
        raise HTTPException(400, "That doesn't look like a Pixabay API key. It is a "
                                 "string of numbers, a dash, then letters and numbers, "
                                 "from pixabay.com/api/docs.")
    user_config.save({"PIXABAY_API_KEY": key})
    return {"saved": True, "pixabay": bool(key)}


class PexelsRequest(BaseModel):
    # Empty removes the stored key.
    api_key: str = ""


@app.post("/api/settings/pexels")
async def set_pexels(req: PexelsRequest) -> dict:
    """Store the key B-roll is fetched with. Kept apart from the model keys:
    it chooses no provider and nothing about ranking depends on it."""
    from shorts_generator import user_config

    key = (req.api_key or "").strip()
    if key and not re.fullmatch(r"[A-Za-z0-9]{20,100}", key):
        raise HTTPException(400, "That doesn't look like a Pexels API key. It is a single "
                                 "string of letters and numbers from pexels.com/api.")
    user_config.save({"PEXELS_API_KEY": key})
    return {"saved": True, "pexels": bool(key)}


# --- channel profiles -----------------------------------------------------

class ProfileRequest(BaseModel):
    name: str = ""


def _profiles_state() -> dict:
    from shorts_generator import profiles
    return {"profiles": profiles.all_profiles(), "active": profiles.active_id()}


def _switch_guard() -> None:
    """A switch changes the sign-in and the logo underneath whatever is using
    them, so it waits until nothing is."""
    from . import youtube_upload
    if any(j["status"] in ("queued", "running") for j in STORE.list()):
        raise HTTPException(409, "A run is going. Switch profile when it has finished, "
                                 "so its clips all get the same logo.")
    if youtube_upload.busy():
        raise HTTPException(409, "Clips are still uploading to this profile's channel. "
                                 "Switch when they have gone.")


@app.get("/api/profiles")
async def list_profiles() -> dict:
    return _profiles_state()


@app.post("/api/profiles")
async def create_profile(req: ProfileRequest) -> dict:
    """A new profile, switched to straight away: it is made to be set up."""
    from shorts_generator import profiles
    _switch_guard()
    try:
        p = profiles.create(req.name)
        profiles.switch(p["id"])
    except ValueError as e:
        raise HTTPException(400, str(e))
    youtube_stats.reset()
    return _profiles_state()


@app.post("/api/profiles/{pid}/switch")
async def switch_profile(pid: str) -> dict:
    from shorts_generator import profiles
    _switch_guard()
    try:
        profiles.switch(pid)
    except ValueError as e:
        raise HTTPException(404, str(e))
    youtube_stats.reset()
    return _profiles_state()


@app.put("/api/profiles/{pid}")
async def rename_profile(pid: str, req: ProfileRequest) -> dict:
    from shorts_generator import profiles
    try:
        profiles.rename(pid, req.name)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return _profiles_state()


@app.delete("/api/profiles/{pid}")
async def delete_profile(pid: str) -> dict:
    """Remove a profile: its YouTube sign-in is withdrawn at Google first, and
    its records go with it, exactly as disconnecting would."""
    from shorts_generator import profiles
    if pid == profiles.MAIN:
        raise HTTPException(400, "Main is the profile everything else falls back to, so it stays.")
    if not any(p["id"] == pid for p in profiles.all_profiles()):
        raise HTTPException(404, "No such profile.")
    _switch_guard()
    was = profiles.active_id()
    profiles.switch(pid)
    try:
        await youtube_disconnect()
    finally:
        profiles.switch(was if was != pid else profiles.MAIN)
    profiles.remove(pid)
    youtube_stats.reset()
    return _profiles_state()


# --- the channel's logo ---------------------------------------------------

@app.get("/api/brand")
async def get_brand() -> dict:
    from shorts_generator import brand
    return {"logo": brand.logo_path() is not None, "corner": brand.corner(),
            "corners": list(brand.CORNERS)}


@app.get("/api/brand/logo")
async def brand_logo() -> FileResponse:
    """The stored logo, for the Settings thumbnail and the live preview."""
    from shorts_generator import brand
    path = brand.logo_path()
    if path is None:
        raise HTTPException(404, "No logo")
    media = "image/png" if path.suffix == ".png" else "image/jpeg"
    return FileResponse(path, media_type=media, headers={"Cache-Control": "no-cache"})


@app.post("/api/brand/logo")
async def upload_brand_logo(file: UploadFile = File(...)) -> dict:
    from shorts_generator import brand
    data = await file.read(brand.MAX_BYTES + 1)
    try:
        await asyncio.to_thread(brand.save_logo, data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"logo": True, "corner": brand.corner()}


@app.delete("/api/brand/logo")
async def delete_brand_logo() -> dict:
    from shorts_generator import brand
    await asyncio.to_thread(brand.remove_logo)
    return {"logo": False, "corner": brand.corner()}


# --- copying the look of an example (shorts_generator/style_match.py) ----------

class StyleRequest(BaseModel):
    # A link to the example, or the path /api/upload returned for its file.
    source: str


@app.post("/api/style/match")
async def match_style(req: StyleRequest) -> dict:
    """Watch an example video and answer with the edit settings that copy it.

    A local path is only accepted from the upload folder, where /api/upload
    puts a chosen file: this reads the file and shows frames of it to a
    model, so it must not be pointed at anything else on the machine.
    """
    from shorts_generator import style_match

    source = (req.source or "").strip()
    if not source:
        raise HTTPException(400, "Paste a link to a video, or choose its file.")
    if re.match(r"https?://", source, re.I):
        pass
    else:
        if not _chosen_here(Path(source)):
            raise HTTPException(400, "Paste a link to a video, or choose its file.")
        if not Path(source).is_file():
            raise HTTPException(404, "That file is gone. Choose it again.")

    def work() -> dict:
        path = style_match.fetch(source, str(UPLOAD_DIR / "examples"))
        return style_match.match(path)

    try:
        return await asyncio.to_thread(work)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:  # noqa: BLE001 - a download or a decode, said plainly
        first = (str(e).strip().splitlines() or [e.__class__.__name__])[-1][:200]
        raise HTTPException(502, f"Could not watch that video: {first}")


# --- posting to TikTok and Instagram (webapp/post_plan.py) --------------------

class PostKitRequest(BaseModel):
    file: str
    platform: str


@app.post("/api/jobs/{job_id}/post-kit")
async def post_kit(job_id: str, req: PostKitRequest) -> dict:
    """Show the clip's file and open the platform's upload page.

    The caption is copied by the page itself, which owns the clipboard. The
    page to open is looked up by platform name, never received.
    """
    from webapp import opener
    from webapp import post_plan

    platform = post_plan.PLATFORMS.get(req.platform)
    if platform is None:
        raise HTTPException(400, "Pick TikTok or Instagram.")
    job = _job_or_404(job_id)
    safe = os.path.basename(req.file or "")
    if STORE.clip(job, safe) is None:
        raise HTTPException(404, "No such clip")
    target = _clip_path(job, safe)
    if not target.exists():
        raise HTTPException(404, "That clip's file is missing — it may have been moved.")
    try:
        await asyncio.to_thread(_open_in_file_manager, target)
    except Exception as e:  # noqa: BLE001 - the upload page still helps
        print(f"[post] could not show {safe}: {e}", flush=True)
    await asyncio.to_thread(opener.open_url, platform["upload"])
    return {"opened": platform["upload"], "file": str(target)}


class PlanRequest(BaseModel):
    file: str
    platform: str
    # An ISO time with its zone.
    at: str


@app.get("/api/post-plan")
async def get_post_plan(job: Optional[str] = None, file: Optional[str] = None) -> dict:
    from webapp import post_plan
    return {"items": await asyncio.to_thread(post_plan.listing, job, file)}


@app.post("/api/jobs/{job_id}/post-plan")
async def add_post_plan(job_id: str, req: PlanRequest) -> dict:
    from webapp import post_plan
    job = _job_or_404(job_id)
    safe = os.path.basename(req.file or "")
    clip = STORE.clip(job, safe)
    if clip is None:
        raise HTTPException(404, "No such clip")
    title = ((clip.get("seo") or {}).get("title") or clip.get("title") or safe)
    try:
        item = await asyncio.to_thread(post_plan.add, job_id, safe, title, req.platform, req.at)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"item": item, "items": await asyncio.to_thread(post_plan.listing, job_id, safe)}


@app.delete("/api/post-plan/{item_id}")
async def remove_post_plan(item_id: str) -> dict:
    from webapp import post_plan
    if not await asyncio.to_thread(post_plan.remove, item_id):
        raise HTTPException(404, "That reminder is already gone.")
    return {"removed": item_id}


# --- music and sound effects (shorts_generator/sound.py) -----------------------

def _sound_state() -> dict:
    from shorts_generator import sound
    return {"music": [p.name for p in sound.tracks()],
            "sounds": sorted(k for k in sound.sounds() if k not in sound.BUILTIN),
            "replaced": sorted(k for k in sound.sounds() if k in sound.BUILTIN),
            "music_folder": str(sound.music_folder()),
            "sounds_folder": str(sound.sounds_folder())}


@app.get("/api/sound")
async def get_sound() -> dict:
    """What is in the channel's music and sounds folders."""
    return await asyncio.to_thread(_sound_state)


def _reaction_state() -> dict:
    from shorts_generator import reactions
    lib = reactions.library()
    return {"tags": [{"tag": t, "files": [{"name": f, "kind": reactions.kind_of(f)} for f in fs]}
                     for t, fs in lib.items()],
            "count": sum(len(fs) for fs in lib.values()),
            "folder": str(reactions.folder())}


@app.get("/api/reactions")
async def get_reactions() -> dict:
    """The channel's reaction library: each mood folder and what is in it."""
    return await asyncio.to_thread(_reaction_state)


@app.post("/api/reactions/open")
async def open_reactions_folder() -> dict:
    """Open the reaction library, so files can be dropped into its folders."""
    from shorts_generator import reactions
    try:
        await asyncio.to_thread(_open_in_file_manager, reactions.folder())
    except Exception as e:
        raise HTTPException(500, f"Could not open the folder: {e}")
    return await asyncio.to_thread(_reaction_state)


@app.get("/api/reactions/file")
async def reaction_file(name: str):
    """One file from the library, for the player's preview of it."""
    from shorts_generator import reactions
    path = await asyncio.to_thread(reactions.resolve, name)
    if path is None:
        raise HTTPException(404, "That file isn't in the reactions folder.")
    return FileResponse(str(path))


class SoundFolderRequest(BaseModel):
    which: str = "music"


@app.post("/api/sound/open")
async def open_sound_folder(req: SoundFolderRequest) -> dict:
    """Open the music or sounds folder, so files can be dropped into it.

    Only these two folders: the name picks one, no path is received.
    """
    from shorts_generator import sound
    if req.which not in ("music", "sounds"):
        raise HTTPException(400, "Unknown folder.")
    folder = sound.music_folder() if req.which == "music" else sound.sounds_folder()
    try:
        await asyncio.to_thread(_open_in_file_manager, folder)
    except Exception as e:
        raise HTTPException(500, f"Could not open the folder: {e}")
    return await asyncio.to_thread(_sound_state)


class BrandCornerRequest(BaseModel):
    corner: str


@app.post("/api/brand/corner")
async def set_brand_corner(req: BrandCornerRequest) -> dict:
    from shorts_generator import brand
    try:
        corner = brand.set_corner(req.corner)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"logo": brand.logo_path() is not None, "corner": corner}


class ProcessorRequest(BaseModel):
    # Only what is sent is changed.
    mode: Optional[str] = None
    power: Optional[str] = None
    memory: Optional[str] = None


@app.get("/api/processor")
async def get_processor(recheck: bool = False) -> dict:
    """What transcription and video encoding will run on, and why.

    Finding the video encoder runs a one-second test encode, so it is done in
    a thread and remembered; `recheck` forgets the answer and looks again,
    for someone who has just installed a driver.
    """
    from shorts_generator import accel, limits
    if recheck:
        await asyncio.to_thread(accel.probe_video, True)
    state = await asyncio.to_thread(accel.status)
    state["pinned"] = bool(os.getenv("PROCESSOR", "").strip())
    state["limits"] = limits.status()
    return state


@app.post("/api/processor")
async def set_processor(req: ProcessorRequest) -> dict:
    """What does the work, and how much of the computer it may take.

    Applies from the next clip, even mid-run.
    """
    from shorts_generator import accel, limits, user_config
    changed = {}
    for key, value, allowed, problem in (
            ("PROCESSOR", req.mode, accel.MODES, "Processor must be auto, gpu or cpu."),
            ("POWER", req.power, limits.POWERS, "Power must be light, balanced or full."),
            ("MEMORY_LIMIT", req.memory, limits.MEMORY_CHOICES,
             "The memory limit must be auto, 2, 4 or 6.")):
        if value is None:
            continue
        value = value.strip().lower()
        if value not in allowed:
            raise HTTPException(400, problem)
        changed[key] = value
    if not changed:
        raise HTTPException(400, "Nothing to change.")
    user_config.save(changed)
    return await get_processor()


class PowerOffRequest(BaseModel):
    on: bool = False


@app.get("/api/power-off")
async def get_power_off() -> dict:
    """Whether the PC shuts down after the queued runs, and whether it is about to."""
    from . import power
    return {"when_done": STORE.power_off_when_done, "pending": power.pending(),
            "grace": power.GRACE_SECONDS}


@app.post("/api/power-off")
async def set_power_off(req: PowerOffRequest) -> dict:
    """Tick or untick "shut down when done". Not saved: it lasts this session."""
    STORE.power_off_when_done = bool(req.on)
    return await get_power_off()


@app.post("/api/power-off/cancel")
async def cancel_power_off() -> dict:
    """Keep it on: take back a shutdown that is counting down."""
    from . import power
    await asyncio.to_thread(power.cancel)
    STORE.power_off_when_done = False
    return await get_power_off()


class ChunkingRequest(BaseModel):
    minutes: int
    overlap: int


@app.get("/api/chunking")
async def get_chunking() -> dict:
    """How much of a long video the model reads per request."""
    from shorts_generator import config
    return {
        "minutes": config.chunk_seconds() // 60,
        "overlap": config.chunk_overlap_seconds(),
        "default_minutes": config.CHUNK_MINUTES_DEFAULT,
        "default_overlap": config.CHUNK_OVERLAP_DEFAULT,
        "minutes_range": config.CHUNK_MINUTES_RANGE,
        "overlap_range": config.CHUNK_OVERLAP_RANGE,
        "pinned": bool(os.getenv("CHUNK_MINUTES", "").strip()
                       or os.getenv("CHUNK_OVERLAP_SECONDS", "").strip()),
    }


@app.post("/api/chunking")
async def set_chunking(req: ChunkingRequest) -> dict:
    """Smaller chunks suit small local models and free-tier request limits."""
    from shorts_generator import config, user_config
    lo, hi = config.CHUNK_MINUTES_RANGE
    olo, ohi = config.CHUNK_OVERLAP_RANGE
    if not lo <= req.minutes <= hi:
        raise HTTPException(400, f"Chunk length must be {lo}-{hi} minutes.")
    if not olo <= req.overlap <= ohi:
        raise HTTPException(400, f"Overlap must be {olo}-{ohi} seconds.")
    if req.overlap > req.minutes * 20:
        raise HTTPException(400, "Overlap can be at most a third of the chunk length.")
    user_config.save({"CHUNK_MINUTES": str(req.minutes),
                      "CHUNK_OVERLAP_SECONDS": str(req.overlap)})
    return await get_chunking()


class YoutubeAccessRequest(BaseModel):
    mode: str = "auto"
    browser: str = ""
    file: str = ""


@app.get("/api/youtube-access")
async def get_youtube_access(recheck: bool = False) -> dict:
    """How the app gets past YouTube's "confirm you're not a bot" gate.

    Probing a browser reads its whole cookie database, so the answers are
    cached; `recheck` throws them away and looks again, for someone who has
    just signed in to a browser or dropped a cookies.txt into the folder.
    """
    from shorts_generator.local import yt_access

    if recheck:
        await asyncio.to_thread(yt_access.forget_probes)

    cfg = yt_access.settings()
    browsers = await asyncio.to_thread(yt_access.working_browsers)
    discovered = await asyncio.to_thread(yt_access.discovered_cookie_file)

    # The configured file is checked; a merely discovered one is not, because
    # the check parses the whole jar and nobody asked about that file yet.
    chosen = cfg["file"]
    check = await asyncio.to_thread(yt_access.check_file, chosen) if chosen else None

    return {
        "mode": cfg["mode"],
        "browser": cfg["browser"],
        "file": chosen,
        "file_check": check,
        "browsers": browsers,
        "discovered": discovered,
        "drop_folder": (yt_access.cookie_file_places() or [""])[0],
        # An env var outranks the settings file, exactly as it does for API
        # keys, and the UI needs to say so rather than let someone change a
        # setting that is being overridden.
        "pinned": bool(os.getenv("YTDLP_COOKIES", "").strip()),
    }


@app.post("/api/youtube-access")
async def set_youtube_access(req: YoutubeAccessRequest) -> dict:
    """Choose how to answer the gate, proving the choice works before saving it.

    Everything here is validated up front. Somebody setting this is already
    dealing with a failed download; storing a browser that cannot be read, or a
    file that turns out to be the wrong format, would hand them the same
    failure again twenty minutes later with nothing new to go on.
    """
    from shorts_generator import user_config
    from shorts_generator.local import yt_access

    mode = (req.mode or "auto").strip().lower()
    if mode not in yt_access.MODES:
        raise HTTPException(400, "Mode must be auto, off, browser or file.")

    values = {"YOUTUBE_COOKIES_MODE": mode}

    if mode == "browser":
        browser = (req.browser or "").strip()
        if not browser:
            raise HTTPException(400, "Pick a browser first.")
        await asyncio.to_thread(yt_access.forget_probes)
        found = await asyncio.to_thread(yt_access.probe, browser.partition(":")[0])
        if not found["ok"]:
            raise HTTPException(400, found["reason"] or
                                f"No YouTube cookies could be read from {browser}.")
        values["YOUTUBE_COOKIES_BROWSER"] = browser

    elif mode == "file":
        check = await asyncio.to_thread(yt_access.check_file, req.file or "")
        if not check["ok"]:
            raise HTTPException(400, check["reason"] or "That file can't be used.")
        values["YOUTUBE_COOKIES_FILE"] = check["path"]

    await asyncio.to_thread(user_config.save, values)
    # The next request should start from the new setting, not from whatever
    # rung happened to work before it was changed.
    await asyncio.to_thread(yt_access.reset)
    return await get_youtube_access()


class LocationRequest(BaseModel):
    path: str


class RevealRequest(BaseModel):
    path: str


@app.get("/api/locations")
async def get_locations() -> dict:
    from shorts_generator import user_config

    return {
        "root": str(user_config.output_root()),
        "source": str(user_config.source_dir()),
        "shorts": str(user_config.shorts_dir()),
    }


@app.post("/api/locations")
async def set_location(req: LocationRequest) -> dict:
    """Move where future videos are saved. Existing files stay put."""
    from shorts_generator import user_config

    path = (req.path or "").strip().strip('"')
    if not path:
        raise HTTPException(400, "Enter a folder path.")
    try:
        root = await asyncio.to_thread(user_config.set_output_root, path)
    except ValueError as e:
        raise HTTPException(400, str(e))

    return {
        "saved": True,
        "root": str(root),
        "source": str(user_config.source_dir()),
        "shorts": str(user_config.shorts_dir()),
    }


# Downloaded sources are the only big thing the app leaves behind: a two-hour
# stream is several GB, and it is dead weight once the clips are rendered.
_CLEANABLE_MEDIA = {".mp4", ".mkv", ".webm", ".mov", ".m4a", ".wav", ".aac"}
_CLEANABLE_PARTIAL = {".part", ".ytdl", ".temp"}


def _cleanup_scan() -> list:
    """Reclaimable files in the source folder.

    Deliberately narrow: the downloaded videos and half-finished downloads,
    nothing else. Rendered clips live in a different folder and are the whole
    point of the app. Transcripts stay too — a .srt is a few hundred KB and
    saves re-transcribing hours of audio on the next run.
    """
    from shorts_generator import user_config

    src = user_config.source_dir().resolve()
    items = []
    # Stock footage fetched for B-roll is a cache like the downloads: every
    # file in it can be fetched again the next time a clip asks for it.
    broll = src / "b-roll"
    if broll.is_dir():
        for f in sorted(broll.iterdir()):
            if f.is_file() and f.suffix.lower() in _CLEANABLE_MEDIA:
                try:
                    items.append({"name": f.name, "path": str(f),
                                  "bytes": f.stat().st_size, "kind": "broll"})
                except OSError:
                    continue
    for f in sorted(src.iterdir()):
        if not f.is_file():
            continue
        name = f.name.lower()
        if f.suffix.lower() in _CLEANABLE_PARTIAL or name.endswith(".mp4.part"):
            kind = "partial"
        elif f.suffix.lower() in _CLEANABLE_MEDIA:
            kind = "source"
        else:
            continue
        try:
            size = f.stat().st_size
        except OSError:
            continue
        items.append({"name": f.name, "path": str(f), "bytes": size, "kind": kind})
    return items


@app.get("/api/cleanup")
async def cleanup_scan() -> dict:
    """What a cleanup would remove, so the UI can show it before asking."""
    from shorts_generator import user_config

    items = await asyncio.to_thread(_cleanup_scan)
    return {
        "items": items,
        "count": len(items),
        "bytes": sum(i["bytes"] for i in items),
        "folder": str(user_config.source_dir()),
    }


@app.post("/api/cleanup")
async def cleanup_run() -> dict:
    """Delete those files. Refuses while a job is in flight, since the source
    it is reading from is exactly what would be removed."""
    busy = [j for j in STORE.list() if j["status"] in ("queued", "running")]
    if busy:
        raise HTTPException(409, "A job is still running — wait for it to finish, then clear space.")

    items = await asyncio.to_thread(_cleanup_scan)
    freed = 0
    removed, failed = [], []
    for it in items:
        try:
            Path(it["path"]).unlink()
        except OSError as e:
            failed.append(f"{it['name']}: {e.strerror or e}")
            continue
        freed += it["bytes"]
        removed.append(it["name"])
    return {"freed": freed, "removed": removed, "failed": failed, "count": len(removed)}


def _select_in_explorer(target: Path) -> bool:
    """Select one file in Explorer through the shell API. True if it worked.

    Not `explorer /select,<path>`. That form hands Explorer a command line it
    parses itself, splitting on the comma that introduces the argument — so
    the moment a filename contains a comma, Explorer takes everything after it
    as a separate argument and opens Documents instead. Clips are named after
    their own titles now, and titles are full of commas, apostrophes and
    ampersands; the button stopped landing on the file the day that shipped.

    SHOpenFolderAndSelectItems is what Explorer uses internally. It takes the
    path as data rather than as text to be re-parsed, so no character in a
    filename can change what it means.
    """
    import ctypes
    from ctypes import wintypes

    shell32 = ctypes.windll.shell32
    ole32 = ctypes.windll.ole32

    shell32.ILCreateFromPathW.restype = ctypes.c_void_p
    shell32.ILCreateFromPathW.argtypes = [wintypes.LPCWSTR]
    shell32.SHOpenFolderAndSelectItems.argtypes = [
        ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p, wintypes.DWORD,
    ]
    # The id list comes from the COM task allocator, so that is what frees it.
    # (shell32 exports ILFree too, but not on every Windows build.)
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]

    # Explorer is a COM apartment; the call needs one on this thread too.
    ole32.CoInitialize(None)
    item = shell32.ILCreateFromPathW(str(target))
    if not item:
        return False
    try:
        return shell32.SHOpenFolderAndSelectItems(item, 0, None, 0) == 0
    finally:
        ole32.CoTaskMemFree(item)


def _open_in_file_manager(target: Path) -> None:
    """Show `target` in the OS file manager.

    A file gets *selected* in its folder rather than opened — the point is to
    land on it, not to launch it in a video player.
    """
    import subprocess
    import sys as _sys

    is_file = target.is_file()
    if os.name == "nt":
        if is_file:
            try:
                if _select_in_explorer(target):
                    return
            except Exception as e:
                print(f"[reveal] could not select {target.name} ({e}); "
                      f"opening its folder instead", flush=True)
            # Whatever went wrong, landing in the right folder still answers
            # "where is this on my PC" — which is the whole question.
            os.startfile(str(target.parent))    # noqa: S606 - local desktop app
        else:
            os.startfile(str(target))       # noqa: S606 - local desktop app
    elif _sys.platform == "darwin":
        subprocess.run(["open", "-R", str(target)] if is_file else ["open", str(target)],
                       check=True)
    else:
        # No portable "select this file" on Linux; the containing folder is
        # the next best thing.
        from webapp import opener
        opener.open_folder(target if not is_file else target.parent)


class AttentionRequest(BaseModel):
    watching: bool = False


@app.post("/api/attention")
async def attention(req: AttentionRequest) -> dict:
    """The page reporting whether anybody is actually looking at it.

    A heartbeat rather than a switch. It arrives every twenty seconds while the
    app is on screen and focused, and immediately when that stops being true.

    A run that finishes raises a desktop notification only when these have gone
    quiet, or last said no — which is also exactly what a closed window looks
    like from in here, because a page that is gone stops reporting. That is the
    point: there is no other way for the server to tell the difference between
    somebody watching a render and somebody who left an hour ago.
    """
    notify.mark_watching(req.watching)
    return {"ok": True}


@app.post("/api/reveal")
async def reveal(req: RevealRequest) -> dict:
    """Open a folder in the OS file manager.

    Only paths inside the configured save location are allowed — this runs a
    local command, so it must never be steerable to an arbitrary path.
    """
    from shorts_generator import user_config

    target = Path(req.path or "").expanduser()
    if not target.exists():
        raise HTTPException(404, "That folder doesn't exist yet.")
    if target.is_file():
        target = target.parent

    root = user_config.output_root().resolve()
    try:
        target.resolve().relative_to(root)
    except ValueError:
        raise HTTPException(403, "That folder is outside your save location.")

    try:
        await asyncio.to_thread(_open_in_file_manager, target)
    except Exception as e:
        raise HTTPException(500, f"Could not open the folder: {e}")
    return {"opened": str(target)}


class ShowRequest(BaseModel):
    file: Optional[str] = None


@app.post("/api/jobs/{job_id}/reveal")
async def reveal_clip(job_id: str, req: ShowRequest) -> dict:
    """Show one clip (or its run's folder) in the file manager.

    Addressed by job and filename rather than by a path from the browser: the
    server already knows where a job's clips live, so nothing the page sends
    can point this at somewhere else on the disk. It also means a run made
    before the save location moved still opens where its files actually are.
    """
    job = _job_or_404(job_id)

    if req.file:
        safe = os.path.basename(req.file)
        if STORE.clip(job, safe) is None:
            raise HTTPException(404, "No such clip")
        target = _clip_path(job, safe)
        if not target.exists():
            raise HTTPException(404, "That clip's file is missing — it may have been moved.")
    else:
        target = Path(job.out_dir)
        if not target.exists():
            raise HTTPException(404, "That run's folder is gone.")

    try:
        await asyncio.to_thread(_open_in_file_manager, target)
    except Exception as e:
        raise HTTPException(500, f"Could not show that file: {e}")
    return {"opened": str(target), "folder": str(target.parent if req.file else target)}


# Every external page this app will open, chosen by name. The page sends a
# key, never a URL: a browser-supplied address here would let anything
# rendered in the webview open an arbitrary site in the user's real browser.
EXTERNAL_LINKS = {
    "upload": "https://www.youtube.com/upload",
    "author-youtube": "https://www.youtube.com/@ParthBhadana799",
    # The follow strip's button: the same channel with YouTube's subscribe
    # prompt already open, one click from done.
    "author-subscribe": "https://www.youtube.com/@ParthBhadana799?sub_confirmation=1",
    "author-github": "https://github.com/kleZ799",
    "author-linkedin": "https://www.linkedin.com/in/parth-bhadana-530014202/",
    "author-discord": "https://discord.gg/jnMrGbBz3m",
    "repo": "https://github.com/kleZ799/clipmint",
    "donate": "https://buymeacoffee.com/parthbhadana",
    "releases": "https://github.com/kleZ799/clipmint/releases/latest",
    # Feedback: a form for people without a GitHub account, and the issue
    # chooser (review / bug / idea templates) for people with one.
    "feedback-form": "https://docs.google.com/forms/d/e/1FAIpQLSeKlnIdlDfNkQfgL9-qewYUmEx48OT7G8rERA9k3Sa9QHqp_g/viewform",
    "feedback-github": "https://github.com/kleZ799/clipmint/issues/new/choose",
    # A one-question poll: reply A, B or C on the issue. Opens in the browser.
    "poll": "https://github.com/kleZ799/clipmint/issues/44",
    # Uploading to YouTube. The API policies require the app to link each of
    # these (YouTube API Services Developer Policies, III.A.1 and III.A.2).
    "youtube-terms": "https://www.youtube.com/t/terms",
    "google-privacy": "https://policies.google.com/privacy",
    "privacy": SITE_URL + "privacy.html",
    # ClipMint's own site: downloads, screenshots, the comparison page.
    "site": SITE_URL,
    # The video offered while a run is working. It opens the site's Watch
    # section, not a video, so a newer one can go there without a release.
    "watch": SITE_URL + "#watch",
    "google-permissions": "https://security.google.com/settings/security/permissions",
    # A free key for the stock footage B-roll is drawn from.
    "pexels-key": "https://www.pexels.com/api/",
    # The fallback library's free key (shown once signed in).
    "pixabay-key": "https://pixabay.com/api/docs/",
    # Where Instagram posts can be scheduled, since the app cannot post there.
    "meta-planner": "https://business.facebook.com/latest/content_calendar",
}


@app.post("/api/open-upload")
async def open_upload(what: str = "upload") -> dict:
    """Open one of a known set of pages in the user's real browser.

    The URL is looked up, never received. This opens a page outside the app's
    own window, so it must not be steerable by anything the page sends.
    """
    from webapp import opener

    url = EXTERNAL_LINKS.get(what)
    if url is None:
        raise HTTPException(400, "Unknown link.")
    ok = await asyncio.to_thread(opener.open_url, url)
    return {"opened": ok, "url": url}


# The feedback form's question IDs, for opening it with answers already in.
# They come from the published form: delete a question and Google simply
# ignores its stale ID, so a mismatch costs the pre-fill, nothing more.
FEEDBACK_RATING_FIELD = "entry.1388483266"
FEEDBACK_OS_FIELD = "entry.873151512"
# What someone typed in the app goes into the question it answers.
FEEDBACK_TEXT_FIELDS = {
    "good": "entry.406212668",      # What worked?
    "wrong": "entry.441834072",     # What broke, annoyed you or got in the way?
    "idea": "entry.1253016224",     # One thing you'd add or change
}
# Windows stops opening links a little past 2,000 characters.
FEEDBACK_URL_MAX = 2000


def feedback_url(rating: int = 0, kind: str = "", text: str = "") -> str:
    """The feedback form, with what the app already knows filled in."""
    import sys
    from urllib.parse import urlencode

    from shorts_generator.config import hide_keys
    from shorts_generator.version import APP_VERSION

    params = {"usp": "pp_url"}
    if 1 <= rating <= 5:
        params[FEEDBACK_RATING_FIELD] = str(rating)
    params[FEEDBACK_OS_FIELD] = {"win32": "Windows", "darwin": "Mac"}.get(sys.platform, "Linux")
    base = EXTERNAL_LINKS["feedback-form"] + "?"
    field = FEEDBACK_TEXT_FIELDS.get(kind)
    # The last stop before the text leaves the app: a key never goes with it.
    text = hide_keys(text.strip())
    if not field or not text:
        return base + urlencode(params)

    # A report about a fault is hard to act on without the version.
    tail = f"\n(ClipMint {APP_VERSION})" if kind == "wrong" else ""

    def build(length: int) -> str:
        cut = text if length >= len(text) else text[:length] + "…"
        return base + urlencode({**params, field: cut + tail})

    # Hindi or Japanese takes nine characters of link per letter, so the
    # length that fits has to be measured, not guessed.
    if len(build(len(text))) <= FEEDBACK_URL_MAX:
        return build(len(text))
    low, high = 0, len(text) - 1
    while low < high:
        mid = (low + high + 1) // 2
        if len(build(mid)) <= FEEDBACK_URL_MAX:
            low = mid
        else:
            high = mid - 1
    return build(low)


class FeedbackNote(BaseModel):
    kind: str = Field("", max_length=10)
    text: str = Field("", max_length=1000)


@app.post("/api/open-feedback")
async def open_feedback(note: FeedbackNote, rating: int = 0) -> dict:
    """Open the feedback form with the star the user tapped already chosen.

    The page sends a number and the user's own words, never a URL, so this is
    as unsteerable as open-upload. The app sends nothing anywhere itself: the form opens in the
    browser and the person presses Submit, or doesn't.
    """
    from webapp import opener

    from urllib.parse import parse_qs, urlsplit

    from shorts_generator.config import hide_keys

    text = hide_keys(note.text.strip())
    url = feedback_url(rating, note.kind, text)
    ok = await asyncio.to_thread(opener.open_url, url)
    field = FEEDBACK_TEXT_FIELDS.get(note.kind)
    filled = parse_qs(urlsplit(url).query).get(field, [""])[0] if field else ""
    # `text` is what the page copies when it did not all fit, keys hidden.
    return {"opened": ok, "url": url, "text": text,
            "shortened": bool(field) and text not in filled}


# --- uploading to YouTube -------------------------------------------------
#
# Through YouTube's own API, signed in on Google's own page. See
# webapp/youtube_upload.py for why it is done this way and no other.

class YoutubeClientRequest(BaseModel):
    # The JSON Google hands out for a Desktop app client, pasted or as a path.
    # Empty goes back to the client the build carries.
    client: str = ""


class YoutubeUploadRequest(BaseModel):
    title: str
    description: str = ""
    tags: Optional[object] = None
    privacy: str = "public"
    # An ISO time with its zone. Set means scheduled, whatever privacy says.
    publish_at: Optional[str] = None
    made_for_kids: bool = False
    category: str = "22"
    # Which connected channel it goes to. Empty means the default one.
    account: str = ""


class YoutubeAccountRequest(BaseModel):
    account: str = ""


class YoutubeOpenRequest(BaseModel):
    video_id: str
    where: str = "studio"


@app.get("/api/youtube")
async def youtube_status() -> dict:
    from . import youtube_upload
    return await asyncio.to_thread(youtube_upload.status)


@app.post("/api/youtube/client")
async def youtube_client(req: YoutubeClientRequest) -> dict:
    from . import youtube_upload
    try:
        return await asyncio.to_thread(youtube_upload.set_client, req.client)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))


@app.post("/api/youtube/connect")
async def youtube_connect(request: Request) -> dict:
    """Open Google's consent page in the user's real browser.

    Google turns sign-ins away inside embedded webviews, so this is never the
    app window. The redirect comes back to this same local server, on the
    loopback address Google allows for desktop apps.
    """
    from webapp import opener
    from . import youtube_upload

    port = request.url.port or 80
    redirect = f"http://127.0.0.1:{port}/api/youtube/callback"
    try:
        url = await asyncio.to_thread(youtube_upload.begin_connect, redirect)
    except youtube_upload.NotConnected as e:
        raise HTTPException(400, str(e))
    await asyncio.to_thread(opener.open_url, url)
    return await asyncio.to_thread(youtube_upload.status)


@app.get("/api/youtube/callback", response_class=HTMLResponse)
async def youtube_callback(state: str = "", code: str = "", error: str = "") -> HTMLResponse:
    """Where Google sends the browser after the consent page."""
    import html
    from . import youtube_upload

    problem = await asyncio.to_thread(youtube_upload.finish_connect, state, code, error)
    avatar = handle = ""
    if problem:
        head, text = "YouTube wasn't connected", problem
    else:
        st = youtube_upload.status()
        who = st.get("connected_title")
        acct = next((a for a in st.get("accounts", []) if a.get("channel_title") == who), {})
        avatar, handle = acct.get("avatar", ""), acct.get("channel_handle", "")
        head = f"Connected to {who}" if who else "YouTube is connected"
        text = ("ClipMint can now upload your Shorts to this channel. "
                "You can close this tab and go back to the app.")
    ok = not problem
    if avatar.startswith("data:image/"):
        face = f'<img class="av" src="{html.escape(avatar)}" alt="">'
    else:
        face = f'<div class="av ph">{html.escape((head.split(" ", 2)[-1][:1] or "Y").upper())}</div>'
    badge = ('<path d="M5 12.5l4.5 4.5L19 7.5"/>' if ok
             else '<path d="M7 7l10 10M17 7L7 17"/>')
    links = "".join(
        f'<a class="lk {cls}" href="{html.escape(EXTERNAL_LINKS[key])}" target="_blank" rel="noopener">'
        f'<b>{label}</b><i>{sub}</i></a>'
        for key, cls, label, sub in (
            ("author-subscribe", "yt", "Subscribe", "YouTube"),
            ("author-github", "gh", "Star", "GitHub"),
            ("author-linkedin", "li", "Connect", "LinkedIn"),
            ("author-discord", "dc", "Join", "Discord"),
        ))
    quote = ("the best clip in your video is already there. "
             "you just haven't cut it yet." if ok else
             "nothing broke for good. hit connect again and it'll go through.")
    page = f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{"Connected" if ok else "Not connected"} · ClipMint</title>
<style>
:root{{--bg:#0f0f0f;--card:#181818;--raised:#212121;--line:#303030;--text:#f1f1f1;--t2:#aaa;--t3:#717171;
--red:#ff0033;--good:#2ba640;--bad:#ff4e45}}
*{{box-sizing:border-box}}
body{{font:15px/1.55 "Roboto",system-ui,sans-serif;color:var(--text);margin:0;padding:24px;min-height:100vh;
display:grid;place-items:center;background:var(--bg);
background-image:radial-gradient(600px 320px at 50% -60px,rgba(255,0,51,.22),transparent 70%)}}
.card{{width:100%;max-width:440px;background:var(--card);border:1px solid var(--line);border-radius:18px;
overflow:hidden;box-shadow:0 24px 70px #000a;animation:in .4s ease-out}}
@keyframes in{{from{{opacity:0;transform:translateY(10px) scale(.98)}}}}
.strip{{height:4px;background:linear-gradient(90deg,var(--red),#ff5577,var(--red))}}
.top{{padding:32px 30px 24px;text-align:center}}
.who{{position:relative;width:84px;height:84px;margin:0 auto 18px}}
.av{{width:84px;height:84px;border-radius:50%;object-fit:cover;display:block;border:2px solid var(--line)}}
.ph{{display:grid;place-items:center;background:var(--raised);font-size:34px;font-weight:600;color:var(--t2)}}
.badge{{position:absolute;right:-4px;bottom:-4px;width:30px;height:30px;border-radius:50%;
background:var(--{"good" if ok else "bad"});border:3px solid var(--card);display:grid;place-items:center;
animation:pop .45s .2s both cubic-bezier(.3,1.6,.6,1)}}
@keyframes pop{{from{{transform:scale(0)}}}}
.badge svg{{width:16px;height:16px;fill:none;stroke:#fff;stroke-width:3;stroke-linecap:round;stroke-linejoin:round}}
h1{{font-size:21px;font-weight:600;margin:0 0 4px;word-break:break-word}}
.handle{{color:var(--t3);font-size:13px;margin:0 0 12px}}
p{{color:var(--t2);margin:0}}
.quote{{margin:20px 0 0;padding:14px 16px;border-left:3px solid var(--red);background:var(--raised);
border-radius:0 10px 10px 0;text-align:left;color:var(--text);font-style:italic;font-size:14px}}
.quote span{{display:block;margin-top:6px;font-style:normal;color:var(--t3);font-size:12px}}
.about{{border-top:1px solid var(--line);padding:22px 30px 26px;background:#141414}}
.me{{display:flex;gap:12px;align-items:center;margin-bottom:12px}}
.me-av{{width:42px;height:42px;border-radius:50%;object-fit:cover;border:2px solid var(--red);background:var(--red);display:grid;place-items:center;
font-weight:700;font-size:18px;color:#fff;flex:none}}
.me b{{display:block;font-weight:600}}.me i{{font-style:normal;color:var(--t3);font-size:12.5px}}
.ask{{font-size:13.5px;margin-bottom:16px}}
.links{{display:grid;grid-template-columns:1fr 1fr;gap:8px}}
.lk{{display:flex;flex-direction:column;padding:10px 12px;border-radius:10px;background:var(--raised);
border:1px solid var(--line);color:var(--text);text-decoration:none;transition:.15s}}
.lk:hover{{border-color:var(--red);transform:translateY(-1px)}}
.lk b{{font-weight:600;font-size:13.5px}}.lk i{{font-style:normal;color:var(--t3);font-size:12px}}
.lk.yt{{background:var(--red);border-color:var(--red)}}.lk.yt i{{color:#ffd6de}}
.lk.yt:hover{{background:#e6002e}}
.foot{{display:flex;justify-content:space-between;align-items:center;margin-top:18px;font-size:12.5px;color:var(--t3)}}
.brand{{display:flex;gap:7px;align-items:center}}.brand b{{color:var(--text)}}
.mark{{width:20px;height:14px;background:var(--red);border-radius:4px;display:grid;place-items:center}}
.mark::after{{content:"";border-left:6px solid #fff;border-top:3.5px solid transparent;border-bottom:3.5px solid transparent;margin-left:1px}}
.close{{font:inherit;color:var(--t2);background:none;border:0;cursor:pointer;padding:0}}.close:hover{{color:var(--text)}}
</style>
<main class="card"><div class="strip"></div>
<section class="top">
<div class="who">{face}<span class="badge"><svg viewBox="0 0 24 24">{badge}</svg></span></div>
<h1>{html.escape(head)}</h1>
{f'<p class="handle">{html.escape(handle)}</p>' if handle else ''}
<p>{html.escape(text)}</p>
<p class="quote">&ldquo;{html.escape(quote)}&rdquo;<span>&mdash; parth</span></p>
</section>
<section class="about">
<div class="me"><img class="me-av" src="/static/author.jpg" alt="Parth Bhadana"><span><b>Hey, I&rsquo;m Parth</b><i>I build ClipMint, alone, for free</i></span></div>
<p class="ask">Welcome in. If ClipMint saves you hours of editing, following along is the one thing I ask. It keeps this going.</p>
<div class="links">{links}</div>
<div class="foot"><span class="brand"><span class="mark"></span><span>Clip<b>Mint</b></span></span>
<button class="close" onclick="window.close()">Close tab &rarr;</button></div>
</section>
</main>"""
    return HTMLResponse(page, status_code=200 if not problem else 400)


@app.get("/api/performance")
async def performance_summary() -> dict:
    """How the channel's Shorts did, and what that says about the ranking.

    The numbers are the ones already on the clips (youtube_stats.py); this
    only reads and analyses them, so it is cheap to ask as often as the
    library is shown.
    """
    from shorts_generator import performance
    from . import youtube_upload

    def build():
        clips = [c for j in STORE.jobs() for c in j.clips]
        return {
            "connected": bool(youtube_upload.status().get("connected")),
            "check": youtube_stats.status(),
            "analysis": performance.analyse(clips),
        }
    return await asyncio.to_thread(build)


@app.post("/api/performance/check")
async def performance_check() -> dict:
    """Read the channel's numbers again now, in the background."""
    from . import youtube_upload
    if not (await asyncio.to_thread(youtube_upload.status)).get("connected"):
        raise HTTPException(409, "Connect your YouTube channel in Settings first.")
    return await asyncio.to_thread(youtube_stats.check_in_background, STORE)


@app.post("/api/youtube/default")
async def youtube_default(req: YoutubeAccountRequest) -> dict:
    """Which connected channel the upload form starts on."""
    from . import youtube_upload
    try:
        return await asyncio.to_thread(youtube_upload.set_default, req.account)
    except ValueError as e:
        raise HTTPException(404, str(e))


@app.post("/api/youtube/disconnect")
async def youtube_disconnect(req: Optional[YoutubeAccountRequest] = None) -> dict:
    """Give one channel's permission back -- or every channel's, with no
    account named -- and forget the upload records that came with it."""
    from shorts_generator import profiles
    from . import youtube_upload
    account = (req.account if req else "") or ""
    st = await asyncio.to_thread(youtube_upload.status)
    going = [a for a in st["accounts"] if not account or a["id"] == account]
    if account and not going:
        raise HTTPException(404, "That channel isn't connected.")
    if any(youtube_upload.busy(a["id"]) for a in going):
        raise HTTPException(409, "Clips are still uploading to that channel. Disconnect it "
                                 "when they have finished.")
    everything = len(going) == len(st["accounts"])
    if everything and len(profiles.all_profiles()) == 1:
        # The only channel anywhere: every record was made through it.
        await asyncio.to_thread(STORE.forget_youtube, False, None, True)
    else:
        # Only these channels' records go: the others are still connected,
        # and theirs are still allowed to be kept. Records from before they
        # named their channel were made on Main's default one.
        legacy_owner = profiles.active_id() == profiles.MAIN
        for a in going:
            await asyncio.to_thread(STORE.forget_youtube, False, a["channel_id"] or "-",
                                    legacy_owner and a["default"])
    if everything:
        youtube_stats.forget()
    return await asyncio.to_thread(youtube_upload.disconnect, account)


@app.post("/api/jobs/{job_id}/clips/{filename}/youtube")
async def youtube_upload_clip(job_id: str, filename: str, req: YoutubeUploadRequest) -> dict:
    """Send one clip to a connected channel, in the background.

    The metadata is whatever is in the boxes when Upload is pressed, not what
    was last saved -- what the person can see is what goes to YouTube.
    """
    from . import youtube_upload

    job = _job_or_404(job_id)
    safe = os.path.basename(filename)
    if STORE.clip(job, safe) is None:
        raise HTTPException(404, "No such clip")
    path = _clip_path(job, safe)
    if not path.exists():
        raise HTTPException(404, "That clip's file is missing — it may have been moved.")

    try:
        meta = youtube_upload.build_metadata(
            req.title, req.description, req.tags, req.privacy, req.publish_at,
            req.made_for_kids, req.category)
    except ValueError as e:
        raise HTTPException(400, str(e))

    def record(result: dict) -> None:
        # By file name as it is now: a title saved mid-upload renames the file.
        name = safe if STORE.clip(job, safe) else next(
            (c.get("file") for c in job.clips
             if (c.get("seo") or {}).get("title") == meta["snippet"]["title"]), None)
        if name:
            STORE.replace_clip(job, name, {"youtube": result})

    try:
        uid = youtube_upload.start_upload(f"{job.id}/{safe}", path, meta, record,
                                          account=req.account)
    except youtube_upload.NotConnected as e:
        raise HTTPException(409, str(e))
    return youtube_upload.upload_status(uid) or {"id": uid}


@app.get("/api/youtube/uploads/{upload_id}")
async def youtube_upload_progress(upload_id: str) -> dict:
    from . import youtube_upload
    st = youtube_upload.upload_status(upload_id)
    if not st:
        raise HTTPException(404, "No such upload")
    return st


@app.post("/api/youtube/open")
async def youtube_open(req: YoutubeOpenRequest) -> dict:
    """Open an uploaded video in the user's browser, by its id only."""
    from webapp import opener

    if not re.fullmatch(r"[A-Za-z0-9_-]{6,20}", req.video_id or ""):
        raise HTTPException(400, "That isn't a YouTube video id.")
    url = (f"https://studio.youtube.com/video/{req.video_id}/edit" if req.where == "studio"
           else f"https://youtube.com/shorts/{req.video_id}")
    ok = await asyncio.to_thread(opener.open_url, url)
    return {"opened": ok, "url": url}


def _override_aspect(spec: LayoutSpec, aspect_ratio: Optional[str]) -> None:
    """Let an explicit UI pick beat whatever the prompt implied.

    A toggle the user clicked is a clearer statement of intent than a word the
    parser inferred, so it wins. An unknown ratio is ignored rather than
    clamped to 9:16, so a stale client cannot silently change the shape of
    someone's clips.
    """
    if aspect_ratio and aspect_ratio in ASPECT_PRESETS:
        spec.aspect_ratio = aspect_ratio
        spec.validate()


def _override_kind(spec: LayoutSpec, kind: Optional[str]) -> None:
    """Let the picker say what kind of video this is, over the prompt's words.

    "Automatic" is not an override: it leaves whatever the words said, the
    same way "From my words" does for the shape.
    """
    from shorts_generator import content_kinds

    kind = content_kinds.normalise(kind)
    if kind == content_kinds.AUTO:
        return
    spec.content_kind = kind
    if spec.apply_kind():
        spec.notes.append(f"framing → follows the face, for a {content_kinds.LABELS[kind]}")
    spec.validate()


def _override_count(spec: LayoutSpec, req: CountChoice) -> None:
    """Apply the clip-count control, unless the words named a count.

    "Give me 15" was typed, so it is as deliberate as the control and more
    specific than "Auto" -- the same rule every other setting follows.
    """
    if spec.count_from_words or spec.time_ranges:
        return
    if req.auto_clips:
        spec.auto_clips = True
    elif req.num_clips:
        spec.auto_clips = False
        spec.num_clips = int(req.num_clips)
    spec.validate()


def _override_edit(spec: LayoutSpec, req: EditChoice) -> None:
    """Apply the edit controls, except where the prompt's words said otherwise.

    The prompt is this app's main control, and a phrase like "no captions" is
    as deliberate as a click -- more so, since it had to be typed. So the words
    win for whatever they name, the controls decide the rest, and the preview
    hands `edit_from_words` back so the controls can show which is which.
    """
    said = set(spec.edit_from_words or [])
    for name in EDIT_FIELDS:
        value = getattr(req, name, None)
        if value is None or name in said:
            continue
        setattr(spec, name, value)
    spec.validate()


# How long a request waits for the model to read a prompt. Gemini retries a
# busy spell for minutes on its own; the preview should not sit that long, so
# it answers with what the keywords found and says the model is still on it.
# The read carries on in the background and lands in the cache for next time.
PREVIEW_READ_SECONDS = 15.0
JOB_READ_SECONDS = 60.0

# Model reads get their own two threads. On the shared pool a busy Gemini
# filled every thread with reads of the same prompt -- one per retry, one per
# control click -- and then everything else queued behind them, the keyword
# fallback included, so the whole app froze (issue #16).
_MODEL_READS = ThreadPoolExecutor(max_workers=2, thread_name_prefix="prompt-read")
# The read in flight for each prompt, so asking again waits on that one
# instead of starting another.
_reading: dict = {}


def _model_read(prompt: str) -> "asyncio.Future":
    key = prompt.strip()
    reading = _reading.get(key)
    if reading is None:
        reading = asyncio.get_running_loop().run_in_executor(
            _MODEL_READS, parse_layout_prompt, prompt, None, True)
        _reading[key] = reading
        reading.add_done_callback(lambda _f: _reading.pop(key, None))
    return reading


async def _read_prompt(prompt: str, use_llm: bool, wait: float):
    """The spec a prompt asks for, and whether the model is still reading it.

    Never waits longer than `wait` for the model: past that, the keyword
    reading is returned and the model's carries on into the cache.
    """
    if not use_llm or not (prompt or "").strip():
        return await asyncio.to_thread(parse_layout_prompt, prompt, None, False), False
    reading = _model_read(prompt)
    done, _ = await asyncio.wait({reading}, timeout=wait)
    if done:
        # Several requests can share one read; each gets its own copy to change.
        return copy.deepcopy(reading.result()), False
    print(f"[prompt] the model is taking a while to read it; going on with the "
          f"keywords for now", flush=True)
    return await asyncio.to_thread(parse_layout_prompt, prompt, None, False), True


@app.post("/api/layout/preview")
async def layout_preview(req: LayoutPreviewRequest) -> dict:
    """Parse a layout prompt without running anything, so the UI can show
    the user what their words actually did before they commit to a render.

    `use_llm` false is the quick keyword reading the preview shows while
    someone is still typing; true is the model's, once they stop. `reading`
    says the model has not answered yet and is worth asking again.
    """
    spec, reading = await _read_prompt(req.prompt, req.use_llm, PREVIEW_READ_SECONDS)
    _override_aspect(spec, req.aspect_ratio)
    _override_kind(spec, req.content_kind)
    _override_edit(spec, req)
    _override_count(spec, req)
    return {"spec": spec.to_dict(), "summary": spec.describe(),
            "notes": spec.notes, "warning": spec.warning(),
            "reply": spec.reply, "reading": reading}


def _refuse_a_key(source: str) -> None:
    """An API key in the video box is a mix-up, and a run would only quote it."""
    from shorts_generator.config import is_a_key

    if is_a_key(source):
        raise HTTPException(400, "That's an API key, not a video link. Add it in "
                                 "Settings, under Model, and paste a video link here.")


@app.post("/api/resolve")
async def resolve(req: ResolveRequest) -> dict:
    """Classify a pasted link: single video, or a channel to pick from."""
    from shorts_generator.local.downloader import is_channel_or_playlist, list_channel_videos

    url = req.url.strip()
    if not url:
        raise HTTPException(400, "No URL given")
    _refuse_a_key(url)

    if not is_channel_or_playlist(url):
        return {"type": "video", "source": url}

    try:
        videos = await asyncio.to_thread(list_channel_videos, url, 12)
    except Exception as e:
        raise HTTPException(400, f"Could not read that channel: {e}")
    if not videos:
        raise HTTPException(400, "No videos found at that link.")
    return {"type": "channel", "videos": videos}


def _disk_error(e: OSError, size: int = 0) -> str:
    """What to tell someone whose video could not be saved."""
    if e.errno == errno.ENOSPC or getattr(e, "winerror", None) in (39, 112):
        need = f" This video needs {size / 1e9:.1f} GB." if size >= 1e8 else ""
        return ("There isn't enough free space on the disk ClipMint saves to."
                f"{need} Free some up, then add the video again.")
    return f"The video couldn't be saved to {UPLOAD_DIR.resolve()}: {e.strerror or e}"


def use_in_place(path: str) -> dict:
    """Run from a video where it is, answering as /api/upload does.

    Called by the app's own window, never over HTTP: a web page must not get to
    choose which files on this computer are read.
    """
    from shorts_generator import user_config

    video = Path(path).resolve()
    if video.suffix.lower() not in VIDEO_SUFFIXES or not video.is_file():
        raise ValueError("not a video")
    user_config.pick(video)
    return {"type": "video", "source": str(video), "name": video.name,
            "size": video.stat().st_size}


def _chosen_here(path: Path) -> bool:
    """Whether a file came from the person choosing it: copied in, or picked."""
    from shorts_generator import user_config

    path = path.resolve()
    return path.is_relative_to(UPLOAD_DIR.resolve()) or user_config.is_picked(path)


async def _video_in_form(request: Request):
    """Yield the bytes of the one file in an upload form, as they arrive.

    Letting FastAPI read the form would write the whole video to the system's
    temp folder first, and a long one would need twice its size free.
    """
    broken = HTTPException(400, "The video didn't arrive whole. Add it again.")
    kind, options = parse_options_header(request.headers.get("content-type"))
    boundary = options.get(b"boundary")
    if kind != b"multipart/form-data" or not boundary:
        raise HTTPException(400, "No video was sent.")

    ready, files, finished = [], [], []
    parser = MultipartParser(boundary, {
        "on_part_begin": lambda: files.append(1),
        "on_part_data": lambda data, start, end: ready.append(data[start:end]),
        "on_end": lambda: finished.append(1),
    })
    async for chunk in request.stream():
        try:
            parser.write(chunk)
        except ValueError as e:     # what the parser raises for a malformed form
            raise broken from e
        if len(files) > 1:          # two files would be saved as one, joined
            raise HTTPException(400, "Add one video at a time.")
        for piece in ready:
            yield piece
        ready.clear()
    if not finished:
        raise broken


@app.post("/api/upload")
async def upload(request: Request, name: str) -> dict:
    """Save a dropped video file and return the path to run it from."""
    name = os.path.basename(name.replace("\\", "/")) or "upload.mp4"
    if Path(name).suffix.lower() not in VIDEO_SUFFIXES:
        raise HTTPException(400, f"{Path(name).suffix or 'That file type'} isn't a video format I can read.")

    length = request.headers.get("content-length", "")
    size = int(length) if length.isdigit() else 0
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    dest = UPLOAD_DIR / safe
    made = False
    try:
        if size > shutil.disk_usage(UPLOAD_DIR).free:
            raise OSError(errno.ENOSPC, "No space left on device")
        n = 1
        while True:
            try:
                out = dest.open("xb")   # two uploads at once never share a file
                break
            except FileExistsError:
                dest = UPLOAD_DIR / f"{Path(safe).stem}_{n}{Path(safe).suffix}"
                n += 1
        made = True
        with out:
            async for chunk in _video_in_form(request):
                await asyncio.to_thread(out.write, chunk)
    except BaseException as e:
        # Half a video is no use to anyone, and it takes up the space.
        if made:
            with contextlib.suppress(OSError):
                dest.unlink()
        if isinstance(e, OSError):
            print(f"[upload] could not save {size} bytes: {e}", flush=True)
            raise HTTPException(507, _disk_error(e, size)) from e
        raise

    return {"type": "video", "source": str(dest.resolve()), "name": dest.name,
            "size": dest.stat().st_size}


def _uploaded_video(source: str) -> Path:
    """The chosen video a subtitle file is for. Nothing else on the computer."""
    path = Path(source).resolve()
    if not _chosen_here(path) or path.suffix.lower() not in VIDEO_SUFFIXES or not path.is_file():
        raise HTTPException(400, "Add the video file first, then its .srt.")
    if any(j["status"] in ("queued", "running") and j["source"] == str(path)
           for j in STORE.list()):
        raise HTTPException(409, "This video is being worked on. Wait for it to finish.")
    return path


@app.post("/api/upload-srt")
async def upload_srt(source: str = Form(...), file: UploadFile = File(...)) -> dict:
    """Use a subtitle file as an uploaded video's transcript, so none is made."""
    from shorts_generator.local import srt_import

    video = _uploaded_video(source)
    if Path(file.filename or "").suffix.lower() != ".srt":
        raise HTTPException(400, "That isn't an .srt file.")
    raw = await file.read(srt_import.MAX_BYTES + 1)
    if len(raw) > srt_import.MAX_BYTES:
        raise HTTPException(400, "That .srt is too big to be subtitles.")
    try:
        said = await asyncio.to_thread(srt_import.attach, str(video), raw)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"name": os.path.basename(file.filename or ""), **said}


@app.delete("/api/upload-srt")
async def remove_srt(source: str) -> dict:
    from shorts_generator.local import srt_import

    await asyncio.to_thread(srt_import.detach, str(_uploaded_video(source)))
    return {"removed": True}


# Ranking is the first stage that needs the LLM, and it comes after the
# download and the transcription -- many minutes into a long video. Without a
# key a run can only fail there, so it is refused before any of that work.
# A status of its own, so the page can open the key setup on the code rather
# than by matching these words.
NO_KEY_STATUS = 428
NO_KEY_MESSAGE = ("Add a free API key first. Picking the best moments needs one, "
                  "so without it the run would stop after the download.")


def _require_llm_key() -> None:
    from shorts_generator import user_config
    if not user_config.has_llm_key():
        raise HTTPException(NO_KEY_STATUS, NO_KEY_MESSAGE)


@app.post("/api/jobs")
async def create_job(req: JobRequest) -> dict:
    source = req.source.strip()
    if not source:
        raise HTTPException(400, "No source given")
    _refuse_a_key(source)
    _require_llm_key()

    spec, _ = await _read_prompt(req.prompt, req.use_llm, JOB_READ_SECONDS)
    _override_aspect(spec, req.aspect_ratio)
    _override_kind(spec, req.content_kind)
    # Set before the edit controls: validate() inside _override_edit is what
    # switches the other edits off for a captions-only run.
    spec.captions_only = bool(req.captions_only)
    _override_edit(spec, req)
    if req.hook_replay is not None and not spec.captions_only:
        spec.hook_replay = bool(req.hook_replay)
    _override_count(spec, req)

    # A quality named in the words ("720 is fine") wins over the control, the
    # same way every other setting the words name does.
    job = STORE.create(source, spec, download_format=spec.quality or req.download_format,
                       language=req.language)
    return job.snapshot()


@app.get("/api/jobs")
async def list_jobs() -> dict:
    return {"jobs": STORE.list()}


@app.get("/api/library")
async def library() -> dict:
    """Every clip this app has ever made that is still on disk.

    Rescans the folder first, so clips rendered by an earlier session — or by
    a copy of the app that was closed and reopened — come back rather than
    disappearing with the process that made them.
    """
    def look():
        STORE.restore()
        return [(snap, STORE.on_disk(job)) for snap in STORE.list()
                if (job := STORE.get(snap["id"]))]

    runs = []
    for snap, clips in await asyncio.to_thread(look):
        if not clips:
            continue
        runs.append({
            "id": snap["id"],
            "created_at": snap["created_at"],
            "source": snap["source"],
            "source_title": snap["source_title"],
            "shorts_dir": snap["shorts_dir"],
            "restored": snap["restored"],
            "status": snap["status"],
            "clips": clips,
        })
    return {"runs": runs, "count": sum(len(r["clips"]) for r in runs)}


@app.post("/api/jobs/{job_id}/seo")
async def write_seo(job_id: str, force: bool = False, only: Optional[str] = None) -> dict:
    """Write (or rewrite) the upload metadata for a job's clips.

    Runs on demand rather than at listing time: it costs an LLM call, and for
    clips old enough to have no transcript on record it costs a short
    transcription too. `only` names one clip's file to rewrite on its own.
    """
    job = _job_or_404(job_id)
    if not job.clips:
        raise HTTPException(409, "This run has no clips to write metadata for.")
    if only is not None:
        only = os.path.basename(only)
        if STORE.clip(job, only) is None:
            raise HTTPException(404, "No such clip")
    try:
        written = await asyncio.to_thread(regenerate_seo, STORE, job, force or bool(only),
                                          only)
    except Exception as e:
        raise HTTPException(500, f"Could not write the metadata: {e}")
    return {"written": written, "clips": job.clips}


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str) -> dict:
    job = STORE.get(job_id)
    if not job:
        raise HTTPException(404, "No such job")
    return job.snapshot()


@app.get("/api/jobs/{job_id}/stream")
async def stream_job(job_id: str) -> StreamingResponse:
    """Server-sent events: one message per state change, then close."""
    job = STORE.get(job_id)
    if not job:
        raise HTTPException(404, "No such job")

    async def gen():
        last = -1
        idle = 0
        while True:
            snap = job.snapshot()
            if snap["version"] != last:
                last = snap["version"]
                idle = 0
                yield f"data: {json.dumps(snap)}\n\n"
            else:
                idle += 1
                if idle % 30 == 0:      # keep-alive comment every ~15s
                    yield ": ping\n\n"
            if snap["status"] in ("done", "error"):
                break
            await asyncio.sleep(0.5)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    })


@app.get("/api/jobs/{job_id}/clips/{filename}")
async def get_clip(job_id: str, filename: str) -> FileResponse:
    job = STORE.get(job_id)
    if not job:
        raise HTTPException(404, "No such job")

    # Never let a filename escape the job's own directory. _clip_path is the
    # one containment check in this file: comparing resolved paths as strings
    # treats a sibling folder whose name merely starts with this one's as being
    # inside it, which is the classic way a prefix check lets something through.
    safe = os.path.basename(filename)
    path = _clip_path(job, safe)
    if not path.exists():
        raise HTTPException(404, "No such clip")

    return FileResponse(path, media_type="video/mp4", filename=safe)


# --- clip editing ---------------------------------------------------------
#
# Everything below works on clips a finished job already produced, so the user
# can fix a cut without re-running the whole pipeline.

# The longest span the trim editor will re-cut. Deliberately not the same
# number as highlights.MAX_CLIP_SECONDS, which caps what the *ranker* may
# hand back -- a hand-driven trim is allowed to be longer than anything the
# model is trusted to propose.
MAX_TRIM_SECONDS = 300


class TrimRequest(BaseModel):
    start: float
    end: float
    mute: bool = False


class SaveClipRequest(BaseModel):
    name: Optional[str] = None


def _job_or_404(job_id: str):
    job = STORE.get(job_id)
    if not job:
        raise HTTPException(404, "No such job")
    return job


def _clip_path(job, filename: str) -> Path:
    """Resolve a clip filename inside its job directory, and nowhere else."""
    safe = os.path.basename(filename)
    root = Path(job.out_dir).resolve()
    path = (root / safe).resolve()
    try:
        path.relative_to(root)
    except ValueError:
        raise HTTPException(403, "That file is outside the job folder.")
    return path


def _strip_audio(path: Path) -> None:
    """Rewrite a clip without its audio track, in place."""
    import subprocess

    tmp = path.with_name(path.stem + "_muted" + path.suffix)
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(path),
         "-c", "copy", "-an", "-movflags", "+faststart", str(tmp)],
        check=True,
    )
    os.replace(tmp, path)


async def _rerender(job, clip: dict, highlight: dict, mute: bool, what: str):
    """Render one clip again from the source and put it where the old one was.

    Returns (render result, new filename). Shared by trimming and by caption
    fixes: both re-render rather than patch the file, so the layout and the
    edit stay exactly what the run was made with.
    """
    from shorts_generator.local.llm import call_local_llm
    from shorts_generator.render import render_highlights

    old_path = _clip_path(job, clip["file"])
    prefix = f"edit_{clip.get('index', 1):02d}_{int(time.time())}"
    # A frame or a caption height someone set by hand belongs to the clip, not
    # to one render of it: a trim or a caption fix afterwards keeps it.
    highlight.setdefault("frame", clip.get("frame"))
    highlight.setdefault("caption_y", clip.get("caption_y"))
    highlight.setdefault("cam_mark", clip.get("cam_mark"))
    highlight.setdefault("overlay_text", clip.get("overlay_text"))
    highlight.setdefault("overlay_mode", clip.get("overlay_mode"))
    highlight.setdefault("text_layers", clip.get("text_layers"))
    highlight.setdefault("zooms", clip.get("zooms"))
    highlight.setdefault("music_track", clip.get("music_track"))
    highlight.setdefault("reaction", clip.get("reaction"))
    # The hook line comes from the clip's packaging, so a clip re-rendered
    # for any reason keeps the words it was written with.
    highlight.setdefault("seo", clip.get("seo"))

    def _render():
        out = render_highlights(job.source_path, [highlight], job.spec,
                                out_dir=job.out_dir, name_prefix=prefix,
                                language=caption_language(job), kind=job_kind(job),
                                llm_fn=call_local_llm)
        return out[0] if out else {}

    try:
        result = await asyncio.to_thread(_render)
    except Exception as e:
        raise HTTPException(500, f"Could not {what} that clip: {e}")

    new_path = result.get("clip_url")
    if not new_path or not os.path.exists(new_path):
        raise HTTPException(500, result.get("error") or f"The {what} produced no file.")

    if mute:
        try:
            await asyncio.to_thread(_strip_audio, Path(new_path))
        except Exception as e:
            raise HTTPException(500, f"Could not mute that clip: {e}")

    # The old render is dead weight once the new one exists, and clearing it
    # first frees its name: a re-cut of "My Title.mp4" should be called
    # "My Title.mp4" again, not pushed to "My Title_2.mp4" by its own predecessor.
    if old_path.name != os.path.basename(new_path):
        with contextlib.suppress(OSError):
            old_path.unlink()

    seo = clip.get("seo") or {}
    new_name = rename_to_title(Path(job.out_dir), os.path.basename(new_path),
                               seo.get("title") or clip.get("title") or "")
    return result, new_name


class CaptionFixRequest(BaseModel):
    # The whole caption text as it should read.
    text: str


@app.put("/api/jobs/{job_id}/clips/{filename}/captions")
async def fix_captions(job_id: str, filename: str, req: CaptionFixRequest) -> dict:
    """Burn a clip's captions again with the words corrected.

    The corrected text is laid back onto the timings Whisper heard
    (captions.retime), and the clip is rendered again from the same span with
    the same edit. The cuts and punch-ins still follow what was actually said;
    only the words on screen change.
    """
    from shorts_generator import captions as caps

    job = _job_or_404(job_id)
    clip = STORE.clip(job, os.path.basename(filename))
    if clip is None:
        raise HTTPException(404, "No such clip")
    heard = clip.get("heard_words")
    if not heard or clip.get("start_time") is None:
        raise HTTPException(409, "This clip has no captions to fix. It was made before "
                                 "captions existed, or with them off.")
    if not job.source_path or not os.path.exists(job.source_path):
        raise HTTPException(409, "The source video for this job is gone — re-run it to edit.")
    text = (req.text or "").strip()
    if not text:
        raise HTTPException(400, "The captions can't be empty. Turn captions off for "
                                 "the run instead.")
    if len(text) > 5000:
        raise HTTPException(400, "That is far longer than the clip.")

    words = caps.retime(heard, text)
    highlight = {
        "title": clip.get("title") or "Clip",
        "start_time": float(clip["start_time"]),
        "end_time": float(clip["end_time"]),
        "score": clip.get("score"),
        "heard_words": heard,
        "caption_words": words,
    }
    # Only a clip that opened on a replay the first time gets one again.
    if clip.get("hook_replay_seconds") and clip.get("hook_peak") is not None:
        highlight["hook_peak"] = clip["hook_peak"]
    result, new_name = await _rerender(job, clip, highlight, bool(clip.get("muted")),
                                       "re-caption")
    updated = STORE.replace_clip(job, clip["file"], {
        "file": new_name,
        "url": f"/api/jobs/{job.id}/clips/{new_name}",
        "duration": clip_length({**result, "start_time": clip["start_time"],
                                 "end_time": clip["end_time"]}),
        "hook_replay_seconds": result.get("hook_replay_seconds"),
        "edit": result.get("edit"),
        "music_track": result.get("music_track"),
        "reaction": result.get("reaction"),
        "caption_words": words,
        "framing": framing.summary(result.get("layout")),
    })
    return updated or {}


@app.post("/api/jobs/{job_id}/clips/{filename}/trim")
async def trim_clip(job_id: str, filename: str, req: TrimRequest) -> dict:
    """Re-cut one clip at new timestamps, straight from the downloaded source.

    Re-rendering (rather than trimming the rendered file) means the span can
    grow as well as shrink, and the layout stays exactly what the user asked
    for the first time round.
    """
    job = _job_or_404(job_id)
    clip = STORE.clip(job, os.path.basename(filename))
    if clip is None:
        raise HTTPException(404, "No such clip")
    if not job.source_path or not os.path.exists(job.source_path):
        raise HTTPException(409, "The source video for this job is gone — re-run it to edit.")

    start, end = float(req.start), float(req.end)
    if start < 0:
        raise HTTPException(400, "Start can't be before the beginning of the video.")
    if end - start < 1.0:
        raise HTTPException(400, "A clip needs to be at least a second long.")
    if end - start > MAX_TRIM_SECONDS:
        raise HTTPException(400, f"Keep clips under {MAX_TRIM_SECONDS // 60} minutes.")

    highlight = {
        "title": clip.get("title") or "Clip",
        "start_time": start,
        "end_time": end,
        "score": clip.get("score"),
        "hook_sentence": clip.get("hook_sentence") or "",
        "virality_reason": clip.get("virality_reason") or "",
    }
    result, new_name = await _rerender(job, clip, highlight, req.mute, "re-cut")

    updated = STORE.replace_clip(job, clip["file"], {
        "file": new_name,
        "url": f"/api/jobs/{job.id}/clips/{new_name}",
        "start_time": start,
        "end_time": end,
        "duration": clip_length({**result, "start_time": start, "end_time": end}),
        "hook_replay_seconds": result.get("hook_replay_seconds"),
        "edit": result.get("edit"),
        "music_track": result.get("music_track"),
        "reaction": result.get("reaction"),
        # A new span is new words: whatever was heard and corrected before
        # belongs to the old one.
        "heard_words": result.get("heard_words"),
        "caption_words": None,
        "muted": bool(req.mute),
        "edited": True,
        "framing": framing.summary(result.get("layout")),
    })

    return updated or {}


def _output_size(job, src_w: int, src_h: int):
    """The size this job's clips are rendered at, the way render_highlights
    works it out -- so the window drawn in the editor is the one rendered."""
    from shorts_generator.layout_spec import pick_output_size

    spec = job.spec
    if spec.match_source_quality:
        try:
            return pick_output_size(src_w, src_h, spec.aspect_ratio, spec.layout)
        except Exception:  # noqa: BLE001 - the spec's own size is a fine answer
            pass
    return spec.width, spec.height


def _frame_geometry(job, clip: dict) -> dict:
    """What the frame editor draws: the source, the window, and where it is."""
    from shorts_generator.local.gaming_layout import _probe_dimensions, locate_webcam

    src_w, src_h = _probe_dimensions(job.source_path)
    out_w, out_h = _output_size(job, src_w, src_h)
    spec = job.spec
    saved = clip.get("framing") or {}
    panel = saved.get("panel")
    cam = saved.get("cam")
    # Whether the automatic framing followed a face around, so has no single
    # place to show. The face-follow layout does; so does a stacked clip
    # whose camera turned out to be the whole picture.
    follows = spec.layout == "facetrack" or (
        spec.layout == "stacked" and panel == framing.PICTURE and saved.get("x") is None)
    if spec.layout == "stacked" and not panel:
        # A clip rendered before its framing was kept: find the webcam again,
        # the same way the render did, to know which window it cut.
        if framing.can_split(src_w, src_h, out_w, out_h):
            found = locate_webcam(job.source_path, float(clip["start_time"]),
                                  float(clip["end_time"]), corner=spec.webcam_corner,
                                  face_context_multiple=spec.face_zoom,
                                  panel_aspect=out_w / max(2, int(out_h * spec.cam_panel_fraction)))
        else:
            found = {"full_frame": True}
        panel = framing.GAMEPLAY if found and not found.get("full_frame") else framing.PICTURE
        if panel == framing.GAMEPLAY:
            cam = {k: int(found[k]) for k in ("x", "y", "w", "h")}
        follows = bool(found and found.get("full_frame"))
    panel = panel or framing.PICTURE
    mark = framing.normalise_cam(clip.get("cam_mark")) or spec.cam_mark

    if panel == framing.GAMEPLAY:
        win_w, win_h = framing.gameplay_window(src_w, src_h, out_w, out_h,
                                               spec.cam_panel_fraction)
    else:
        win_w, win_h = framing.picture_window(src_w, src_h, out_w, out_h)

    chosen = framing.normalise(clip.get("frame")) or {}
    x = chosen.get("x", saved.get("x"))
    y = chosen.get("y", saved.get("y"))
    shown = framing.shown_layout(spec.layout, {"panel": panel})
    default_caption = caption_styles.caption_y(shown, spec.aspect_ratio,
                                               spec.cam_panel_fraction,
                                               spec.caption_position)
    return {
        "panel": panel,
        "layout": spec.layout,
        "src_w": src_w, "src_h": src_h,
        "win_w": win_w, "win_h": win_h,
        "out_w": out_w, "out_h": out_h,
        "x": 0.5 if x is None else x,
        "y": 0.5 if y is None else y,
        # Set by hand, or placed automatically. "moving" is automatic framing
        # that followed someone, so it has no one place to show.
        "manual": bool(chosen),
        "moving": not chosen and x is None and follows,
        "cam": cam,
        # Webcam-over-gameplay was asked for and this clip is the game alone:
        # no face kept turning up in a corner, so there was no panel to make.
        # Said in the editor, because otherwise it only ever reached the log.
        "no_webcam": spec.layout == "stacked" and panel == framing.PICTURE and not follows,
        "caption_y": clip.get("caption_y") if clip.get("caption_y") is not None
        else default_caption,
        "caption_default": default_caption,
        "caption_set": clip.get("caption_y") is not None,
        "caption_min": framing.CAPTION_Y_MIN,
        "caption_max": framing.CAPTION_Y_MAX,
        "has_captions": bool(clip.get("heard_words")),
        # The webcam marked by hand -- on this clip, or for the whole run --
        # as fractions of the source. Only the stacked layout has a webcam.
        "can_mark_cam": spec.layout == "stacked",
        "cam_mark": mark,
        "cam_mark_run": bool(spec.cam_mark),
        "start": float(clip["start_time"]),
        "end": float(clip["end_time"]),
    }


def _editable_clip(job_id: str, filename: str):
    job = _job_or_404(job_id)
    clip = STORE.clip(job, os.path.basename(filename))
    if clip is None:
        raise HTTPException(404, "No such clip")
    if clip.get("start_time") is None or clip.get("end_time") is None:
        raise HTTPException(409, "This clip has no span in the source to reframe.")
    if not job.source_path or not os.path.exists(job.source_path):
        raise HTTPException(409, "The source video for this job is gone — re-run it to edit.")
    return job, clip


@app.get("/api/jobs/{job_id}/clips/{filename}/frame")
async def frame_info(job_id: str, filename: str) -> dict:
    """Where a clip's window sits in its source, for the frame editor."""
    job, clip = _editable_clip(job_id, filename)
    try:
        return await asyncio.to_thread(_frame_geometry, job, clip)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"Could not read this clip's framing: {e}")


@app.get("/api/jobs/{job_id}/clips/{filename}/still")
async def frame_still(job_id: str, filename: str, t: Optional[float] = None) -> Response:
    """One full source frame from inside the clip, to place the window on.

    The whole source, not the clip: the point is to see what the crop left
    out. `t` is seconds into the source, kept inside the clip's span.
    """
    import subprocess

    job, clip = _editable_clip(job_id, filename)
    start, end = float(clip["start_time"]), float(clip["end_time"])
    at = (start + end) / 2 if t is None else max(start, min(end, float(t)))

    def grab() -> bytes:
        return subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", f"{at:.3f}", "-i", job.source_path,
             "-frames:v", "1", "-vf", "scale='min(960,iw)':-2", "-q:v", "4",
             "-f", "image2pipe", "-vcodec", "mjpeg", "-"],
            capture_output=True, timeout=60,
        ).stdout

    try:
        data = await asyncio.to_thread(grab)
    except Exception as e:
        raise HTTPException(500, f"Could not read that frame: {e}")
    if not data:
        raise HTTPException(500, "Could not read that frame from the source.")
    return Response(content=data, media_type="image/jpeg",
                    headers={"Cache-Control": "private, max-age=3600"})


class FrameRequest(BaseModel):
    # Where the window goes, 0-1 across its travel each way. None, or
    # auto=True, hands the framing back to the app.
    x: Optional[float] = None
    y: Optional[float] = None
    auto: bool = False
    # Where the captions go, as a fraction of the frame's height. None keeps
    # the layout's own place.
    caption_y: Optional[float] = None
    caption_auto: bool = False
    # A webcam rectangle marked by hand, as fractions of the source
    # ({x, y, w, h}), or cam_auto=True to find it automatically again.
    cam: Optional[dict] = None
    cam_auto: bool = False
    # Use the marked webcam for every clip in the run, not only this one.
    # The others are rendered again in the background.
    cam_all: bool = False


@app.put("/api/jobs/{job_id}/clips/{filename}/frame")
async def set_frame(job_id: str, filename: str, req: FrameRequest) -> dict:
    """Put the window, and the captions, where someone chose; render again.

    Rendered from the same span with the same edit, and with the words that
    were already heard -- and corrected, if they were -- so nothing but the
    framing and the caption height changes.
    """
    job, clip = _editable_clip(job_id, filename)

    frame = None if req.auto else framing.normalise({"x": req.x, "y": req.y})
    cap_y = None if req.caption_auto else framing.caption_y(req.caption_y)
    if cap_y is None and not req.caption_auto:
        cap_y = clip.get("caption_y")
    if req.cam is not None and job.spec.layout != "stacked":
        raise HTTPException(400, "Only the webcam-over-gameplay layout has a webcam to mark.")
    mark = framing.normalise_cam(req.cam) if req.cam is not None else None
    if req.cam is not None and not mark:
        raise HTTPException(400, "Draw a box around the webcam, a little bigger than the face.")
    if req.cam_auto:
        cam_mark = None
        if req.cam_all:
            job.spec.cam_mark = None
    else:
        cam_mark = mark or clip.get("cam_mark")
    if mark and req.cam_all:
        job.spec.cam_mark = mark
        job.spec.validate()

    highlight = {
        "title": clip.get("title") or "Clip",
        "start_time": float(clip["start_time"]),
        "end_time": float(clip["end_time"]),
        "score": clip.get("score"),
        "frame": frame,
        "caption_y": cap_y,
        "cam_mark": cam_mark,
        "overlay_text": clip.get("overlay_text"),
        "overlay_mode": clip.get("overlay_mode"),
    }
    if clip.get("heard_words"):
        highlight["heard_words"] = clip["heard_words"]
    if clip.get("caption_words"):
        highlight["caption_words"] = clip["caption_words"]
    if clip.get("hook_replay_seconds") and clip.get("hook_peak") is not None:
        highlight["hook_peak"] = clip["hook_peak"]

    result, new_name = await _rerender(job, clip, highlight, bool(clip.get("muted")),
                                       "reframe")
    updated = STORE.replace_clip(job, clip["file"], {
        "file": new_name,
        "url": f"/api/jobs/{job.id}/clips/{new_name}",
        "duration": clip_length({**result, "start_time": clip["start_time"],
                                 "end_time": clip["end_time"]}),
        "hook_replay_seconds": result.get("hook_replay_seconds"),
        "edit": result.get("edit"),
        "music_track": result.get("music_track"),
        "reaction": result.get("reaction"),
        "frame": frame,
        "caption_y": cap_y,
        "cam_mark": cam_mark,
        "framing": framing.summary(result.get("layout")),
        "edited": True,
    })
    if req.cam_all and (mark or req.cam_auto):
        # Every other clip in the run, with the same webcam. Queued like a
        # retry, so it shows on the run's card and can be stopped.
        STORE._persist(job)
        others = [c["file"] for c in job.clips
                  if c.get("url") and c.get("file") != (updated or {}).get("file")]
        for name in others:
            STORE.replace_clip(job, name, {"cam_mark": None})
        if others:
            try:
                STORE.rerender_clips(job, others, "with the webcam where you marked it"
                                     if mark else "finding the webcam automatically")
            except ValueError as e:
                print(f"[frame] could not re-render the other clips ({e})", flush=True)
        if updated is not None:
            updated = dict(updated, rerendering=len(others))
    return updated or {}


class OverlayRequest(BaseModel):
    # What to burn over the clip, and how: "hook" over its first seconds,
    # "title" for the whole clip, or "off" for nothing.
    text: str = ""
    mode: str = "hook"
    # Text boxes of the creator's own (issue #43): captions.normalise_layers.
    # None leaves the clip's as they are.
    layers: Optional[list] = None
    # Put the same boxes on every other clip of the run, too.
    layers_all: bool = False


@app.put("/api/jobs/{job_id}/clips/{filename}/text")
async def set_overlay(job_id: str, filename: str, req: OverlayRequest) -> dict:
    """Burn different words over a clip: its hook line or its title.

    The model writes both, and once they are burned into the picture the
    upload's title box cannot fix them. Rendered again from the same span,
    with the same frame and the same corrected captions, so only the text
    on screen changes.
    """
    from shorts_generator.autoedit import OVERLAY_MODES, overlay_text
    from shorts_generator.captions import normalise_layers

    job, clip = _editable_clip(job_id, filename)
    layers = (normalise_layers(req.layers) if req.layers is not None
              else normalise_layers(clip.get("text_layers")))
    mode = (req.mode or "").strip().lower()
    if mode not in OVERLAY_MODES:
        raise HTTPException(400, "Show it as the hook line, as a title, or not at all.")
    text = overlay_text(req.text)
    if mode != "off" and not text:
        raise HTTPException(400, "Type the words to show, or choose not to show any.")

    highlight = {
        "title": clip.get("title") or "Clip",
        "start_time": float(clip["start_time"]),
        "end_time": float(clip["end_time"]),
        "score": clip.get("score"),
        "overlay_text": text,
        "overlay_mode": mode,
        "text_layers": layers,
    }
    for key in ("heard_words", "caption_words"):
        if clip.get(key):
            highlight[key] = clip[key]
    if clip.get("hook_replay_seconds") and clip.get("hook_peak") is not None:
        highlight["hook_peak"] = clip["hook_peak"]

    result, new_name = await _rerender(job, clip, highlight, bool(clip.get("muted")),
                                       "re-title")
    updated = STORE.replace_clip(job, clip["file"], {
        "file": new_name,
        "url": f"/api/jobs/{job.id}/clips/{new_name}",
        "duration": clip_length({**result, "start_time": clip["start_time"],
                                 "end_time": clip["end_time"]}),
        "hook_replay_seconds": result.get("hook_replay_seconds"),
        "edit": result.get("edit"),
        "music_track": result.get("music_track"),
        "reaction": result.get("reaction"),
        "overlay_text": text,
        "overlay_mode": mode,
        "text_layers": layers,
        "framing": framing.summary(result.get("layout")),
        "edited": True,
    })
    if req.layers_all and updated is not None:
        # The same boxes on the run's other clips, rendered again in the
        # background like a webcam marked for the whole run. Timing is kept
        # as typed; a box timed past a shorter clip's end just ends with it.
        STORE._persist(job)
        others = [c["file"] for c in job.clips
                  if c.get("url") and c.get("file") != updated.get("file")]
        for name in others:
            STORE.replace_clip(job, name, {"text_layers": layers})
        if others:
            try:
                STORE.rerender_clips(job, others, "with your text on it")
            except ValueError as e:
                print(f"[text] could not re-render the other clips ({e})", flush=True)
        updated = dict(updated, rerendering=len(others))
    return updated or {}


class ReactionRequest(BaseModel):
    # A file from the library as "tag/name", or "" to take the reaction off.
    name: str = ""


@app.put("/api/jobs/{job_id}/clips/{filename}/reaction")
async def set_reaction(job_id: str, filename: str, req: ReactionRequest) -> dict:
    """Swap a clip's reaction for another file in the library, or take it off.

    Rendered again from the same span with everything else kept, like a new
    title. A clip someone chose for keeps that choice through later renders.
    """
    from shorts_generator import reactions

    job, clip = _editable_clip(job_id, filename)
    name = (req.name or "").replace("\\", "/").strip()
    if name and await asyncio.to_thread(reactions.resolve, name) is None:
        raise HTTPException(400, "That file isn't in the reactions folder any more.")

    highlight = {
        "title": clip.get("title") or "Clip",
        "start_time": float(clip["start_time"]),
        "end_time": float(clip["end_time"]),
        "score": clip.get("score"),
        "reaction": name,
    }
    for key in ("heard_words", "caption_words", "hook_sentence", "virality_reason"):
        if clip.get(key):
            highlight[key] = clip[key]
    if clip.get("hook_peak") is not None:
        highlight["hook_peak"] = clip["hook_peak"]

    result, new_name = await _rerender(job, clip, highlight, bool(clip.get("muted")),
                                       "reaction")
    updated = STORE.replace_clip(job, clip["file"], {
        "file": new_name,
        "url": f"/api/jobs/{job.id}/clips/{new_name}",
        "duration": clip_length({**result, "start_time": clip["start_time"],
                                 "end_time": clip["end_time"]}),
        "hook_replay_seconds": result.get("hook_replay_seconds"),
        "edit": result.get("edit"),
        "music_track": result.get("music_track"),
        "reaction": name,
        "framing": framing.summary(result.get("layout")),
        "edited": True,
    })
    return updated or {}


@app.get("/api/jobs/{job_id}/clips/{filename}/action")
async def find_action(job_id: str, filename: str) -> dict:
    """Zooms toward the on-screen action in a clip as it is now, to start from.

    Nothing is rendered: the Zoom panel shows them to adjust or drop, and
    "Zoom in again" puts them in. Times are the clip file's own, which is
    what the player shows.
    """
    from shorts_generator import action

    job, clip = _editable_clip(job_id, filename)
    path = _clip_path(job, clip["file"])
    if not path.exists():
        raise HTTPException(404, "That clip's file is gone.")
    return {"zooms": await asyncio.to_thread(action.find, str(path))}


class ZoomRequest(BaseModel):
    # Zooms placed by hand (autoedit.normalise_zooms); [] takes them all off.
    zooms: list = []


@app.put("/api/jobs/{job_id}/clips/{filename}/zooms")
async def set_zooms(job_id: str, filename: str, req: ZoomRequest) -> dict:
    """Zoom in where the creator says, toward the point they picked (#43).

    The automatic punch-ins follow speech, so on gameplay nobody talks over
    they never come. Rendered again from the same span with everything else
    kept; a zoom placed here replaces any automatic one at the same time.
    """
    from shorts_generator.autoedit import normalise_zooms

    job, clip = _editable_clip(job_id, filename)
    zooms = normalise_zooms(req.zooms)
    highlight = {
        "title": clip.get("title") or "Clip",
        "start_time": float(clip["start_time"]),
        "end_time": float(clip["end_time"]),
        "score": clip.get("score"),
        "zooms": zooms,
    }
    for key in ("heard_words", "caption_words", "hook_sentence", "virality_reason"):
        if clip.get(key):
            highlight[key] = clip[key]
    if clip.get("hook_peak") is not None:
        highlight["hook_peak"] = clip["hook_peak"]

    result, new_name = await _rerender(job, clip, highlight, bool(clip.get("muted")),
                                       "zoom")
    updated = STORE.replace_clip(job, clip["file"], {
        "file": new_name,
        "url": f"/api/jobs/{job.id}/clips/{new_name}",
        "duration": clip_length({**result, "start_time": clip["start_time"],
                                 "end_time": clip["end_time"]}),
        "hook_replay_seconds": result.get("hook_replay_seconds"),
        "edit": result.get("edit"),
        "music_track": result.get("music_track"),
        "reaction": result.get("reaction"),
        "zooms": zooms,
        "framing": framing.summary(result.get("layout")),
        "edited": True,
    })
    return updated or {}


class SeoEditRequest(BaseModel):
    """A clip's upload metadata as the user typed it.

    Every field is optional and only what is sent gets changed, so the title
    box alone can be saved without the description riding along behind it.
    """
    title: Optional[str] = None
    description: Optional[str] = None
    # Accepted as the comma-separated string the tag box actually contains,
    # or as a list, so both the UI and a script can post here.
    tags: Optional[object] = None
    hook_text: Optional[str] = None
    # Instagram Reels and TikTok, as typed. Hashtags arrive as the one line
    # the box shows ("#a #b") or as a list.
    reels_caption: Optional[str] = None
    reels_hashtags: Optional[object] = None
    reels_cover_text: Optional[str] = None
    reels_alt_text: Optional[str] = None
    tiktok_caption: Optional[str] = None
    tiktok_hashtags: Optional[object] = None
    # What the clip is actually about, when the app got it wrong -- "Fear to
    # Fathom", not the game it guessed. Saved on the clip, not in the text,
    # and every rewrite after this files the clip under it. Empty clears it.
    subject: Optional[str] = None


@app.put("/api/jobs/{job_id}/clips/{filename}/seo")
async def edit_seo(job_id: str, filename: str, req: SeoEditRequest) -> dict:
    """Save metadata the user wrote themselves.

    The generated title is a starting point, not a verdict — nobody knows
    their own channel better than the person running it. Saving one renames
    the file too, exactly as a rewrite does, so what is on disk keeps matching
    what will be typed into YouTube.
    """
    from shorts_generator.seo import apply_edit

    job = _job_or_404(job_id)
    safe = os.path.basename(filename)
    clip = STORE.clip(job, safe)
    if clip is None:
        raise HTTPException(404, "No such clip")

    edit = {k: v for k, v in req.model_dump().items() if v is not None}
    if not edit:
        raise HTTPException(400, "Nothing to save.")

    subject = edit.pop("subject", None)
    seo = clip.get("seo") or {}
    if edit:
        try:
            seo = apply_edit(clip.get("seo"), edit)
        except ValueError as e:
            raise HTTPException(400, str(e))
        STORE.set_seo(job, safe, seo)
    if subject is not None:
        STORE.replace_clip(job, safe, {
            "subject_override": re.sub(r"\s+", " ", subject).strip()[:80]})

    updated = STORE.clip(job, safe)
    if "title" in edit:
        new_name = await asyncio.to_thread(
            rename_to_title, Path(job.out_dir), safe, seo.get("title") or "")
        if new_name != safe:
            updated = STORE.replace_clip(job, safe, {
                "file": new_name,
                "url": f"/api/jobs/{job.id}/clips/{new_name}",
            })
    return updated or {}


@app.delete("/api/jobs/{job_id}/clips/{filename}")
async def delete_clip(job_id: str, filename: str) -> dict:
    """Throw a clip away — file and all."""
    job = _job_or_404(job_id)
    safe = os.path.basename(filename)
    if STORE.clip(job, safe) is None:
        raise HTTPException(404, "No such clip")

    path = _clip_path(job, safe)
    # Windows locks a file while the page still has it open, and it takes the
    # server a moment to notice the page let go. Dropping the clip from the
    # list with its file still there would claim space that was never freed.
    for wait in (0.1, 0.2, 0.4, 0.8, None):
        try:
            path.unlink(missing_ok=True)
            break
        except OSError:
            if wait is None:
                raise HTTPException(409, f"{safe} is open in another program. "
                                         "Close it and delete the clip again.")
            await asyncio.sleep(wait)
    STORE.remove_clip(job, safe)
    return {"deleted": safe, "remaining": len(job.clips)}


@app.post("/api/jobs/{job_id}/clips/{filename}/save")
async def save_clip(job_id: str, filename: str, req: SaveClipRequest) -> dict:
    """Copy a clip out of the job folder into the user's save location.

    Job folders are working space; this is how a clip the user actually wants
    ends up somewhere they'll find it later.
    """
    from shorts_generator import user_config

    job = _job_or_404(job_id)
    safe = os.path.basename(filename)
    if STORE.clip(job, safe) is None:
        raise HTTPException(404, "No such clip")

    src = _clip_path(job, safe)
    if not src.exists():
        raise HTTPException(404, "That clip's file is missing.")

    stem = re.sub(r"[^A-Za-z0-9 ._-]", "", (req.name or Path(safe).stem)).strip() or "short"
    dest_dir = user_config.shorts_dir()
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{stem}.mp4"
    n = 1
    while dest.exists():
        dest = dest_dir / f"{stem}_{n}.mp4"
        n += 1

    await asyncio.to_thread(shutil.copy2, src, dest)
    STORE.replace_clip(job, safe, {"saved_to": str(dest)})
    return {"saved": True, "path": str(dest), "folder": str(dest_dir)}



# --- trying again ---------------------------------------------------------

@app.post("/api/jobs/{job_id}/continue")
async def continue_job(job_id: str) -> dict:
    """Carry on a run the app never finished.

    Distinct from /resume, which lifts a pause. This one is for a run that
    was going when the app closed: it goes back on the queue and skips
    everything already cached on disk.
    """
    job = _job_or_404(job_id)
    _require_llm_key()
    try:
        job = STORE.carry_on(job)
    except ValueError as e:
        raise HTTPException(409, str(e))
    return job.snapshot()


@app.post("/api/jobs/{job_id}/retry")
async def retry_job(job_id: str, clips_only: bool = False) -> dict:
    """Run a failed job again, or only the clips in a finished one that failed.

    Every stage already retries itself before giving up, so reaching here
    means something failed three times -- often something that has since been
    put right (a key fixed, a connection back, disk space freed). The caches
    make the second go start where the first stopped.
    """
    job = _job_or_404(job_id)
    if not clips_only:      # re-rendering clips already ranked needs no ranking
        _require_llm_key()
    try:
        job = STORE.retry_clips(job) if clips_only else STORE.retry(job)
    except ValueError as e:
        raise HTTPException(409, str(e))
    return job.snapshot()


# --- pausing a run --------------------------------------------------------

@app.post("/api/jobs/{job_id}/pause")
async def pause_job(job_id: str) -> dict:
    """Suspend the work, rather than just declining to start more of it.

    Rendering pins every core it can, and someone whose machine has become
    unusable needs it back now — not after the current clip finishes.
    """
    job = STORE.get(job_id)
    if not job:
        raise HTTPException(404, "No such job")
    if job.status != "running":
        raise HTTPException(400, "That run is not going.")
    from shorts_generator import proc
    proc.pause()
    return {"paused": True}


@app.post("/api/jobs/{job_id}/resume")
async def resume_job(job_id: str) -> dict:
    job = STORE.get(job_id)
    if not job:
        raise HTTPException(404, "No such job")
    from shorts_generator import proc
    proc.resume()
    return {"paused": False}


@app.post("/api/jobs/{job_id}/stop")
async def stop_job(job_id: str) -> dict:
    """End a run now. What it made so far stays, to resume or delete later."""
    job = _job_or_404(job_id)
    try:
        STORE.stop(job)
    except ValueError as e:
        raise HTTPException(409, str(e))
    return job.snapshot()


@app.delete("/api/jobs/{job_id}")
async def delete_job(job_id: str) -> dict:
    """Delete a whole run: its clips, its folder and the video it downloaded.

    The video the user picked from their own disk is never touched; only a
    download in the app's own folder that no other run was made from.
    """
    job = _job_or_404(job_id)
    try:
        return await asyncio.to_thread(STORE.delete, job)
    except ValueError as e:
        raise HTTPException(409, str(e))


# --- updates --------------------------------------------------------------
#
# The page never supplies a URL. It asks "is there an update", and asks the
# server to install "the update" -- which the server resolves for itself from
# the repository compiled into the build. Anything rendered in the window is
# therefore unable to point the updater at a file of its choosing.

def _public(state: dict) -> dict:
    """Drop the internal download fields before the state reaches the page."""
    return {k: v for k, v in state.items() if not k.startswith("_")}


@app.get("/api/version")
async def app_version() -> dict:
    """The running build's version. Local only -- no network, never fails.

    The platform rides along so a screenshot of the corner watermark says
    which of the two builds it came from, not just which number."""
    platform = "mac" if updater.MAC else "linux" if updater.LINUX else "windows"
    return {"version": updater.APP_VERSION, "platform": platform,
            "can_self_update": updater.can_self_update()}


@app.get("/api/update/check")
async def update_check() -> dict:
    return _public(await asyncio.to_thread(updater.check))


@app.post("/api/update/install")
async def update_install() -> dict:
    state = await asyncio.to_thread(updater.check)
    # "ahead" is the way back from a pulled release (see updater.check). This
    # used to test for "rollback", a status check() has never returned, so the
    # page offered "Go back to 1.x" and the server refused it every time.
    if state["status"] not in ("update", "ahead") or not state["can_install"]:
        raise HTTPException(400, state["reason"] or "There is nothing to install.")
    if not updater.INSTALL.start(state["_url"], state["_digest"]):
        raise HTTPException(409, "An update is already downloading.")
    return {"started": True, "version": state["latest"], "size": state["size"]}


@app.get("/api/update/progress")
async def update_progress() -> dict:
    return updater.INSTALL.snapshot()


@app.post("/api/update/apply")
async def update_apply() -> dict:
    """Swap in the verified build and relaunch. The app exits right after."""
    try:
        await asyncio.to_thread(updater.INSTALL.apply_and_restart)
    except Exception as e:
        raise HTTPException(400, str(e))
    return {"restarting": True}


class RevalidatingStatic(StaticFiles):
    """StaticFiles that makes the browser check before reusing a file.

    Without a Cache-Control header a browser is free to invent its own
    freshness window, and it does. That is harmless for a website that gets
    reloaded, and wrong for this app: the packaged build keeps its WebView2
    cache across an upgrade, so someone moving from one version to the next
    can keep running the old UI out of cache and never see what changed --
    with no reload button anywhere in the window to break the tie.

    "no-cache" is not "do not store". The file stays cached; the browser just
    has to ask whether it is still current, and StaticFiles answers a matching
    ETag with an empty 304. The cost is one conditional request per file per
    launch, against a server on the same machine.
    """

    def file_response(self, *args, **kwargs) -> Response:
        resp = super().file_response(*args, **kwargs)
        resp.headers["Cache-Control"] = "no-cache"
        return resp


app.mount("/static", RevalidatingStatic(directory=str(STATIC_DIR)), name="static")
