# Running and building ClipMint from source

You only need this to change how ClipMint works. To use it, [download the app](install.md).

[Quickstart](#quickstart) · [Running the app](#running-the-app) ·
[Building it](#building-the-app-yourself) · [The workflow I use](#the-workflow-i-actually-use) ·
[Tuning](#tuning) · [Two command-line modes](#two-modes) · [Upstream](#staying-in-sync-with-upstream)

How the code is put together is in [HOW_IT_WORKS.md](../HOW_IT_WORKS.md). The
[licence](../LICENSE) lets you change and share it, but not offer a competing product
built from it.

## Quickstart

**Prerequisites:** Python 3.10+, `ffmpeg` on your PATH, and a [free Gemini API key](https://aistudio.google.com/apikey).

```bash
git clone https://github.com/kleZ799/clipmint.git
cd clipmint
python -m venv venv
venv\Scripts\activate
pip install -r requirements-local.txt
```

On macOS or Linux, activate with `source venv/bin/activate` instead. That is the
command-line tool; for the app itself, use your platform's file below.

### Which requirements file

| You want | Install |
|---|---|
| The app from source, on **Windows** | `requirements-windows.txt` |
| The app from source, on **macOS** | `requirements-mac.txt` |
| The app from source, on **Linux** | `requirements-linux.txt` |
| Transcription on an **NVIDIA GPU** (Windows, Linux) | add `requirements-nvidia.txt` |
| To **build** the app with PyInstaller | add `requirements-build.txt` |
| The command-line tool only, `--mode local` | `requirements-local.txt` |
| The command-line tool only, `--mode api` | `requirements.txt` |

Add-ons go on the same line: `pip install -r requirements-windows.txt -r requirements-nvidia.txt`.
Each platform file also lists, at the top, what pip cannot install for you:
ffmpeg everywhere, the WebView2 runtime on older Windows 10, GTK and WebKit for a
native window on Linux, and `libGL` on a Linux server with no desktop.

Copy `.env.example` to `.env` and fill it in:

```ini
LLM_PROVIDER=gemini
GEMINI_API_KEY=your_key_here
GEMINI_MODEL=gemini-3.5-flash
LOCAL_WHISPER_MODEL=small
LOCAL_WHISPER_DEVICE=auto
LOCAL_OUTPUT_DIR=output
LOCAL_OUTPUT_RESOLUTION=1080x1920
```

Then point it at a VOD:

```bash
python main.py "https://www.youtube.com/watch?v=YOUR_VOD" --mode local --num-clips 5 --format 1080 --output-json result.json
```

Or run it against a file you already have:

```bash
python main.py "D:/streams/session-14.mp4" --mode local --num-clips 5
```

Clips land in `output/` as `short_01.mp4` … `short_05.mp4`, alongside a `result.json` holding the full transcript, every candidate considered, and the winning picks.

---

## Running the app

```bash
pip install -r requirements-windows.txt     # or requirements-mac.txt / requirements-linux.txt
python desktop.py
```

Prefer it in a browser instead? `python -m webapp` serves it at http://127.0.0.1:8000.

## Building the app yourself

```bash
pip install -r requirements-windows.txt -r requirements-build.txt
python build_exe.py --onefile --clean
```

Put `ffmpeg.exe` and `ffprobe.exe` in a `./bin` folder first and they get bundled,
which is how the published build needs nothing installed. That's what makes it
about 204 MB, of which ffmpeg is roughly 67 MB; without them ffmpeg has to be
on the user's PATH. The YuNet face model in `assets/models`, the growth playbook
in `assets/playbook`, and the caption fonts and emoji in `assets/fonts` and
`assets/emoji` are bundled either way. Drop
`--onefile` for a folder build that starts faster but has to be zipped to share.

On a Mac the same command without `--onefile` produces `dist/ClipMint.app`:
the icon is rendered from `assets/icon.png`, the version is written into
Info.plist, and the bundle is signed ad-hoc so Apple Silicon will run it at all.
Put static `ffmpeg` and `ffprobe` binaries in `./bin` — a Homebrew ffmpeg links
against dylibs in `/opt/homebrew` and would only work on your own machine.
PyInstaller cannot cross-compile, so the published mac build is made on a macOS
runner by [the release workflow](../.github/workflows/release.yml), which is also
where those two download URLs live.

The release builds install with `-c constraints.txt`, which pins every package
to the version the last good release shipped; add it to your own `pip install`
to build exactly what the downloads contain. Without it pip takes the newest
version each requirement allows — that is how v1.24.1 picked up PyAV 19 and
failed every transcription.

On Linux the same `--onefile` command produces `dist/ClipMint`, with no
extension. Put static `ffmpeg` and `ffprobe` in `./bin` — a distribution's own
ffmpeg links against that distribution's libraries and would only run on your
own machine, the same trap as Homebrew on a Mac. No webview backend is bundled,
so the built app opens a browser; `python desktop.py` from source with
`python3-gi` installed opens a real window instead.

---

## The workflow I actually use

Ranking and rendering are separate on purpose, because they fail for different reasons and cost different amounts.

**First pass** — transcribe, rank, render. Slow, once per VOD.

**Then read the picks.** They're plain JSON with timestamps. Nudge a start time back three seconds, drop the one that didn't land, retitle the good ones.

**Re-render from the edited list** — with no LLM calls at all. On Gemini's free tier this matters: re-ranking a long VOD burns quota, and once you've hand-picked five timestamps, re-ranking is pure waste. The rate-limit handler parses the `retry in Xs` hint out of a 429 and honours it rather than dropping the whole run — but the best fix is not making the call.

One trick worth stealing: **transcribe from the 720p download, render from a 1440p one.** Whisper doesn't care about resolution and CPU transcription is the bottleneck, so you get cheap transcription and a sharp render out of the same session.

---

## Tuning

The knobs that change output quality most, in order:

| Knob | Where | What it does |
|---|---|---|
| Kind of video | The picker under the prompt, or `--kind` on the CLI | Stream, vlog, podcast, tutorial, sports or other. **The single biggest lever** — each kind is ranked by its own rules. Leave it on *Work it out* and the app decides |
| `CRITERIA_BY_KIND` | `shorts_generator/highlights.py` | The rules each kind of video is ranked by. Edit one to change what the app thinks is worth clipping in that kind of video |
| Growth playbook | `assets/playbook/short-form-algorithms.md`, or your own `playbook.md` in the settings folder | What the packaging writer knows about how Shorts, Reels and TikTok rank videos. Raise the `reviewed:` date when you change it |
| `DESCRIPTION_OPTIONS` / `CAPTION_OPTIONS` | `shorts_generator/seo.py` | Descriptions and Reels captions written per clip to choose from, `2` each |
| `corner` | `local/gaming_layout.py` | Which corner your webcam overlay sits in. `auto` by default: all four are searched and the face that keeps coming back wins |
| `CAM_PANEL_FRACTION` | `local/gaming_layout.py` | Webcam panel height, `0.42` by default |
| `FACE_CONTEXT_MULTIPLE` | `local/gaming_layout.py` | Webcam zoom. Lower is tighter on your face |
| `MAX_CLIP_SECONDS` | `shorts_generator/highlights.py` | Hard reject above 90s. The prompt separately targets 18–35s, because the completion bar gets stricter the longer a clip runs |
| `MODEL_WEIGHT` | `shorts_generator/signals.py` | How much of the rank is the model's opinion versus the measured audio. `0.62` by default — lower it if the ranking keeps picking moments that read well and land flat |
| `TRIGGER_PHRASES` | `shorts_generator/signals.py` | The reaction phrases that score as a hook, weighted. Add the ones **you** actually say |
| `SPIKE_RATIO` / `REACTION_LAG` | `shorts_generator/chat.py` | How far over its usual pace chat has to jump to count as a reaction (`2×`), and how long after a moment its reaction is still counted (`12s`) |
| `MIN_MESSAGES` / `MIN_PER_MINUTE` | `shorts_generator/chat.py` | How busy a chat has to be before it is used at all: `150` messages and `3` a minute. Below that, a burst is three people saying hello at once |
| `TARGET_BY_KIND` | `shorts_generator/boundaries.py` | Clip length per content type, when the prompt names no length of its own |
| `REPLAY_SECONDS` / `FLASH_OUT` / `FLASH_IN` | `shorts_generator/hook_open.py` | How long the hook cold open runs (`2.5s`), and the white flash it hands over to the clip through (`0.12s` out, `0.2s` in) |
| `MAX_CLIPS` / `AUTO_MINUTES_PER_CLIP` | `shorts_generator/layout_spec.py` | The most clips one run may be asked for, `100`, and how many minutes of video make one clip on **Auto**, `4`. The default stays `10` |
| `PRESETS` | `shorts_generator/captions.py` | The four caption styles: font, size, colours, words per line. Add a fifth by adding an entry and its font to `assets/fonts` |
| `FONTS` / `HIGHLIGHTS` | `shorts_generator/captions.py` | The fonts any style can be swapped to, and the colour swatches offered. A new font needs its file in `assets/fonts` and its widths measured from a libass render, not from the font file |
| `_GAP` / `_QUIET_SHARE` | `shorts_generator/autoedit.py` | How long a pause has to be before it is cut (`0.55s`, `0.9s` on a stream), and how quiet it has to be (under `30%` of speech level) |
| `_PUNCH_ZOOM` | `shorts_generator/autoedit.py` | How far a punch-in zooms, `1.14×` |
| `EMOJI_WORDS` | `shorts_generator/autoedit.py` | Which words pop which emoji. English only |
| `SIZE` / `OPACITY` | `shorts_generator/brand.py` | Your logo's size (`16%` of the frame's shorter side) and how solid it is (`0.85`) |
| `MAX_PER_CLIP` | `shorts_generator/broll.py` | Most B-roll cutaways per clip, `2` |
| `CONTEXT_SECONDS` | `local/gaming_layout.py` | How far either side of a clip to look when locating your webcam overlay, `240s` by default. Lower it if your layout changes often mid-stream |
| `DEAD_ZONE` / `EASE_SECONDS` | `local/clipper.py` | Face-follow: how far you can move before the frame follows (`12%` of it), and how gently it eases after you (`0.45s`) |
| `SETTLE_ZONE` / `SETTLE_SECONDS` | `local/clipper.py` | Face-follow: a face that stays more than `3%` to one side for `1.5s` is centred again |
| `SWITCH_MARGIN` / `MIN_SHOT_SECONDS` | `local/speaker.py` | Two people in shot: how much more one has to be talking before the frame cuts to them (`1.15×`), and the shortest a shot may be (`2s`). Raise either for fewer cuts |
| `FRAMES_PER_CLIP` | `shorts_generator/vision.py` | Frames shown to the vision model per clip, `4` by default |
| `TITLE_OPTIONS` | `shorts_generator/seo.py` | Titles written per clip for you to choose from, `5` by default |
| `STAGE_ATTEMPTS` / `CLIP_ATTEMPTS` | `webapp/jobs.py` | How many times a stage, or one clip's render, is tried before a run gives up, `3` each |
| Processor | Under the live preview, or `PROCESSOR` in `.env` | `auto` (default), `gpu` or `cpu` — what encodes video and runs transcription. `LOCAL_WHISPER_DEVICE`, if set, still pins transcription |
| `CUDA_DLL_DIR` | `.env` | Windows: a folder to look for NVIDIA's CUDA libraries in first. Only needed when they are somewhere unusual ([where it looks](install.md#windows)) |
| How much of the computer to use | Processor box, or `POWER` in `.env` | `balanced` (default), `light` or `full` — ffmpeg, Whisper and OpenCV threads, and whether other programs go first |
| Memory limit | Processor box, or `MEMORY_LIMIT` in `.env` | `auto` (default), `2`, `4` or `6` GB. A target the run plans for, not a hard cap |
| `SCORE_THRESHOLD` | `shorts_generator/faces.py` | How sure YuNet must be to count a face, `0.7`. Raise it if a crop keeps catching faces in the game |
| Provider | Settings | Gemini, Groq, OpenRouter, OpenAI, Claude, a custom OpenAI-style service, or Ollama on your own computer with no key. Add a **free Groq key** as a fallback so a busy Gemini cannot end a run, and spare Gemini keys to use in turn |
| YouTube channels | Settings → Post to your channel | Every channel uploads can go to, picked on each upload. **Make default** sets the one the form starts on. Up to 10 per profile (`MAX_ACCOUNTS` in `webapp/youtube_upload.py`) |
| Channel profile | Settings | Which channels, logo and edit choices are in use. Add one when a channel needs its own look |
| `LOCAL_WHISPER_MODEL` | `.env` | `small` by default: it reads better and hallucinates less than `base`, and on a GPU it is *faster*. `base` still works on a slow CPU. `LOCAL_WHISPER_BEAM` sets how many guesses it weighs per word; empty means 5 on a GPU and 1 on a CPU, where 5 doubles the time, and always 1 for the large models. Left at `small`, Hindi, Bengali, Marathi and Telugu videos still get a model that can hear them |
| Spoken language | Render panel | English by default. Pinning it is the fix for whisper inventing text in another language |
| Interface language | Settings | English, Hindi, Spanish, Portuguese, French, German, Japanese, Russian |
| Captions and the edit | Render panel, or the prompt | Caption style, font, colours, size and placement, pause cuts, punch-ins, emoji, B-roll, music, sound effects, your logo and an on-screen title, per run. Remembered per profile, and saved looks with them |
| `CAPTION_WHISPER_MODEL` | `.env` | The speech model for the per-clip caption pass. Empty picks one by language: your `LOCAL_WHISPER_MODEL` for English, [Hindi2Hinglish-Apex](https://huggingface.co/Oriserve/Whisper-Hindi2Hinglish-Apex) for Hindi, `large-v3-turbo` for the rest, except Spanish, Portuguese and Tamil on a CPU, which stay on `small` |
| `RANK_PARALLEL` | `.env` | How many requests go to the model at once: pieces of a long video being ranked, and batches of frames being judged and described. `3` by default (1 to 6). Ollama always takes one at a time |
| Music and sounds | Render panel → Open the music folder / sounds folder | Your tracks and meme sounds, per channel profile. `MUSIC_LEVELS` in `shorts_generator/sound.py` sets what Low, Medium and High mean |
| Reactions | Render panel → Open the reactions folder | Your meme images and sounds, one subfolder per mood, per channel profile. `_MOODS` in `shorts_generator/reactions.py` lists the words each common mood listens for; any other folder name matches its own words |

---

## Two modes

| | `--mode local` | `--mode api` |
|---|---|---|
| **Download** | yt-dlp | MuAPI |
| **Transcription** | faster-whisper, on your machine | MuAPI Whisper |
| **Ranking** | Any provider in Settings, your key, or Ollama with none | MuAPI |
| **Cropping** | ffmpeg + OpenCV, your machine | MuAPI auto-crop |
| **VODs leave your machine?** | Only the transcript text | Yes, the whole video |
| **Cost** | Free tier covers a lot | Per-call |

Local mode is what this repo is built around. API mode is inherited from upstream and still works if you'd rather not run anything locally.

---

## Staying in sync with upstream

This repo is standalone, but it keeps a link back to the project it grew out of, so upstream fixes can be pulled in whenever they're worth having.

One-time setup after cloning:

```bash
git remote add upstream https://github.com/Anil-matcha/AI-Youtube-Shorts-Generator.git
```

Then, whenever you want upstream's changes:

```bash
git fetch upstream
git merge upstream/main
```

Conflicts, when they happen, land almost entirely in `highlights.py` — upstream edits the generic virality prompt while this repo runs the stream-aware one. **Keep `CRITERIA_BY_KIND` routing each kind to its own criteria** and take upstream's changes everywhere else. `local/gaming_layout.py` doesn't exist upstream, so it never conflicts.
