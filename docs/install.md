# Installing ClipMint

Every download has Python and ffmpeg inside, so there's nothing else to install.

[Windows](#windows) · [Mac](#mac) · [Linux](#linux) · [Where files go](#where-files-go)

| Platform | Download | Size | Status |
|---|---|---|---|
| **Windows** 10 or 11 | [ClipMint.exe](https://github.com/kleZ799/clipmint/releases/latest/download/ClipMint.exe) | 204 MB | Tested. Updates itself |
| **macOS**, Apple Silicon | [ClipMint-macOS-arm64.zip](https://github.com/kleZ799/clipmint/releases/latest/download/ClipMint-macOS-arm64.zip) | 167 MB | Beta, never run on a real Mac |
| **Linux**, x86-64 | [ClipMint-linux-x86_64](https://github.com/kleZ799/clipmint/releases/latest/download/ClipMint-linux-x86_64) | 250 MB | Run by a tester on CachyOS, not by me. Updates itself |

**On first run** it asks for a [free Gemini API key](https://aistudio.google.com/apikey),
which stays on your computer. Prefer no key at all? Pick **Ollama** and it uses a
model on your own machine ([how](guide.md#which-ai-does-the-ranking)). Without
either, **Generate** opens the key box instead of starting a run that would stop
after the download.

---

## Windows

1. Download `ClipMint.exe` and double-click it.
2. Windows shows **"Windows protected your PC"**. Click **More info → Run anyway**.
3. Paste a Gemini key, or pick Ollama.

The first launch is slow: it's one file that unpacks itself each time. After this,
ClipMint updates itself.

**Got an NVIDIA card?** The download encodes video on it straight away.
Transcribing on it, about 5x faster than the CPU, also needs NVIDIA's CUDA
libraries. They are too big to put in a single-file app that unpacks itself on
every launch, so you install them once:

1. Install [CUDA Toolkit 12](https://developer.nvidia.com/cuda-toolkit-archive),
   any 12.x, or run `winget install --id Nvidia.CUDA --version 12.8 --exact`.
   CUDA 13 has different files and does not work, though it can be installed
   beside 12.
2. Restart ClipMint. The Processor box, under the live preview, should now say
   **Transcription: NVIDIA GPU (CUDA)**. If it doesn't, the line below says why.

Nothing has to be copied or added to `PATH`. ClipMint looks in `CUDA_PATH`,
NVIDIA's usual folders under Program Files, its own folder, and `PATH`. If yours
are somewhere else, put `CUDA_DLL_DIR=D:\that\folder` in a file called `.env`
beside `ClipMint.exe`. Copying the files yourself? `cublas64_12.dll` does not
work without `cublasLt64_12.dll` in the same folder.

You don't need cuDNN, or any folder made for it: the transcription engine in the
download no longer uses it. From source, an engine (`ctranslate2`) older than 4.6.3
does, and `pip install -r requirements-nvidia.txt` in the same environment adds it.

### Is it safe?

Windows shows **"Windows protected your PC"** because the exe is not
code-signed. Certificates cost a few hundred dollars a year and this is free
software; SmartScreen is reporting the missing signature, not a finding about
the file. It says the same about most independent software on release day.

What you can check instead of taking that on trust:

- **Every line is public**, and the exe is built from this repository by
  GitHub's own runners — the [build log](https://github.com/kleZ799/clipmint/actions)
  is readable by anyone.
- **Each release publishes a SHA-256** for the exe, and the app verifies it
  when updating itself.
- **Your video stays on your PC** unless you press Upload. ClipMint transcribes and
  renders on your machine. It contacts YouTube to fetch a video, your AI provider
  to rank the transcript and look at a few frames (not with Ollama), and GitHub to
  check for updates. All of it is listed in the [privacy policy](../PRIVACY.md).

### Smart App Control blocked it, and there is no "Run anyway"

That is a different Windows feature from the SmartScreen warning above, and a
stricter one. **Smart App Control** blocks any program that is not code-signed
and that Microsoft's cloud does not already recognise, and it has no exception
for a single app: [Microsoft's own FAQ](https://support.microsoft.com/windows/smart-app-control-faq-285ea03d-fa88-4d56-882e-6698afdb7003)
says there is no way to allow one. So on a PC with it switched on,
`ClipMint.exe` cannot start, and nothing inside the app can change that. It
needs a signature from a certificate Windows trusts, and this project does not
have one yet. Getting one is tracked in [#19](https://github.com/kleZ799/clipmint/issues/19),
and the [code signing policy](code-signing-policy.md) is what it will be signed under.

It usually appears out of nowhere: Windows runs Smart App Control in a silent
evaluation mode on a fresh install, and an update can switch it on.

What you can do until there is a signed build:

- **Run the Linux build inside WSL.** Smart App Control checks Windows
  programs, not Linux ones running in the Windows Subsystem for Linux. Install
  WSL (`wsl --install` in a terminal), then follow the [Linux steps](#linux) inside
  it. The app opens in your Windows browser. It transcribes on the CPU, and I
  have not been able to try this on a PC with Smart App Control on, so tell me
  if it does not work.
- **Turn Smart App Control off**: Windows Security → App & browser control →
  Smart App Control. SmartScreen and Defender stay on. Check one thing first:
  recent Windows 11 updates let you turn it back on afterwards, but older
  builds only allow that by resetting Windows.
- **Wait for the signed build.** Subscribe to [#19](https://github.com/kleZ799/clipmint/issues/19) and it
  will tell you.

Unblocking the file in its Properties does not help; that clears the
"downloaded from the internet" mark, which is not what Smart App Control reads.

---

## Mac

> **This is a beta that has never been run on a real Mac.** I develop on Windows
> and don't own one. GitHub's macOS runners build it, sign it, check its version and
> run its ffmpeg, but no one has double-clicked it. If it doesn't start, that's a
> bug here and not something you did:
> [tell me](https://github.com/kleZ799/clipmint/issues/new/choose).

Apple Silicon only (M1 or later). There is no Intel build.

**Expect step 4 to fail.** That is normal, it happens to every unsigned app,
and it is not the beta part.

**1. Download.** Take `ClipMint-macOS-arm64.zip` from the
[latest release](https://github.com/kleZ799/clipmint/releases/latest).

**2. Unzip.** Double-click the zip. You get a `ClipMint` folder with
the app in it and `READ ME FIRST.txt` beside it — the same steps as these,
for when you come back to this in six months and the tab is long closed.

**3. Drag it to Applications.** It runs from anywhere, but Applications is
where updates and Spotlight expect it.

**4. Double-click it, and let macOS refuse.** It says the app is damaged, or
that Apple cannot check it for malware. Nothing is damaged.

**5. Allow it, once.** **System Settings → Privacy & Security**, scroll down
to the line about ClipMint being blocked, click **Open Anyway**, confirm.
It opens normally every time after this. (Right-click → Open, the old shortcut
for this, stopped working in macOS 15.)

**6. Wait for the first start.** It unpacks and loads the transcription models
before the window appears — the first launch after a reboot is the slowest.
There is no browser and no address bar; it is its own window.

**7. Paste a Gemini key.** It asks on first run.
[Get a free one](https://aistudio.google.com/apikey). It is stored only on your
machine, at `~/Library/Application Support/ClipMint/settings.json`.

**8. Give it a video.** Paste a YouTube URL, or drag a file straight into the
window. Paste a *channel* URL and it lists recent videos to pick from.

**9. Describe the layout in words** — "webcam bottom left, gameplay above it",
"just the speaker, filling the frame" — pick how many clips you want and how
long, and start it. Everything from here runs on your Mac: it downloads,
transcribes, ranks the moments, and cuts them to 9:16.

**10. Find the clips.** They land in `~/Movies/ClipMint/shorts/`, in a
folder named after the video, and the app's **Reveal** button opens Finder
right on them. Sources and transcripts go to `~/Movies/ClipMint/output/`.

**11. Updating.** The app tells you when a new version is out but cannot
install it — download the new zip and replace the app in Applications.

### What is different from the Windows build

- **Transcribing runs on the CPU**, and it is the slow step. There is no CUDA
  on a Mac, and the transcription engine has no Metal backend, so an M-series
  CPU is doing all of it. It works; a long VOD takes a while.
- **Files live in mac places** — `~/Movies/ClipMint` for output,
  `~/Library/Application Support/ClipMint` for settings — instead of
  `Videos` and `%APPDATA%`.
- **No self-update**, as above.
- Everything else is the same app: same ranking, same layouts, same editing,
  same pause button, and ffmpeg is bundled so there is nothing to install.

### If it doesn't open, or opens and does nothing

That part *is* the beta, and it is worth reporting. Three things help:

- A screenshot, if a window opened at all. The bottom-right corner of every
  screen says which version and platform you are on.
- `~/Movies/ClipMint/app.log` — the app writes startup errors here,
  including ones it has no window to show you in.
- Running it from Terminal, so errors print where you can see them:

  ```bash
  /Applications/ClipMint.app/Contents/MacOS/ClipMint
  ```

[Open an issue](https://github.com/kleZ799/clipmint/issues/new/choose) with
either of those and your macOS version. I have no Mac to reproduce it on, so a
paste of the actual error is the whole difference between fixed and not.

**Why macOS blocks it at all.** The app is signed, but not by Apple —
notarising costs $99 a year and this is free software. Gatekeeper is reporting
a missing Apple signature, not a finding about the file. What you can check
instead: every line here is public, the app is built from this repository by
GitHub's own runners with a
[readable build log](https://github.com/kleZ799/clipmint/actions), and
each release publishes a SHA-256 for the file.

---

## Linux

**I haven't run this on a desktop distribution myself.** A tester has. The
first report, from CachyOS, was that buttons which open a website did nothing.
That's fixed since v1.39.1. It is built and exercised under WSL, and the release workflow starts every published build
and fetches the interface out of it — which proves it unpacks, imports,
binds a port and serves. It does not prove a full render works on Fedora, or
that your file manager opens where it should. If something is wrong, that is
a bug here rather than something you did: [say so](https://github.com/kleZ799/clipmint/issues/new/choose),
with a screenshot if you can; its bottom-right corner names the version.

**1. Download.** Take `ClipMint-linux-x86_64` from the
[latest release](https://github.com/kleZ799/clipmint/releases/latest). x86-64 only — there is no ARM build.

`ClipMint-linux-README.txt` is published beside it and says everything
below. A separate file rather than an archive around the binary, because the
updater downloads that binary and swaps it into place — putting it in a
tarball would mean teaching the update path to unwrap one on every release, to
solve what a second file solves for nothing.

**2. Make it executable, and run it.** A download arrives without the execute
bit. That is normal and not something you did:

```bash
chmod +x ClipMint-linux-x86_64
./ClipMint-linux-x86_64
```

**3. Wait for the first start.** It unpacks itself into `/tmp` and loads the
transcription models before anything appears. Every launch unpacks again —
that is the price of being one file that can replace itself.

**4. It opens your browser.** Not a tab you have to go and find: it opens on
its own, at a `127.0.0.1` address that exists only on your machine. If nothing
opens — a server with no desktop, an SSH session — the address is printed in
the terminal and works from any browser on that machine.

**5. Paste a Gemini key.** It asks on first run.
[Get a free one](https://aistudio.google.com/apikey). It is stored at
`~/.config/ClipMint/settings.json` and goes nowhere else.

**6. Give it a video.** Paste a YouTube URL, or drag a file straight in. Paste
a *channel* URL and it lists recent videos to pick from.

**7. Find the clips.** They land in `~/Videos/ClipMint/shorts/`, in a
folder named after the video, and **Reveal** opens your file manager on them.
Sources and transcripts go to `~/Videos/ClipMint/output/`.

**8. Updating.** It notices new releases, checks them, and replaces itself in
place — the same as Windows. The download above is the only one you do by hand.

### What is different from the Windows build

- **It runs in your browser rather than in a window of its own.** pywebview's
  Linux backend is WebKit2GTK, and WebKit2GTK cannot be bundled and carried:
  its typelibs and two hundred shared libraries would all have to come along,
  and even then WebKit renders pages in a separate process it locates by a path
  compiled into the library when *your* distribution built it. A window that
  comes up blank is worse than no window, so the app opens something that
  works. Run it from source with `python3-gi` and `gir1.2-webkit2-4.1`
  installed and you get a real window, because there it uses your system's own.
- **Transcribing runs on the CPU.** The pip CUDA libraries unpack somewhere the
  dynamic linker was never told about, and a process cannot add to its own
  library path once it has started — so bundling them would ship two gigabytes
  that nothing is able to load. Windows can register those directories at
  runtime, which is the whole reason it gets the GPU and this does not.
- **Files live in Linux places** — `~/Videos/ClipMint` for output,
  `~/.config/ClipMint` for settings, instead of `Videos` and `%APPDATA%`.
- **Links, folders and notifications use your desktop's own setup** (since
  v1.39.1). The build points the library path at its own copies, and the
  programs it started inherited that, so Firefox, notify-send and the rest
  could fail to start without a word. They get your system's environment now.
- **Finished-run notifications need `notify-send`.** Most desktops have it
  already, as part of `libnotify-bin`; KDE's `kdialog` is used instead when
  that is what is installed. With neither, the app says so in its log and
  carries on — Windows and macOS both have a notifier that is always there,
  and Linux is the one platform where that cannot be assumed.
- Everything else is the same app: same ranking, same layouts, same editing,
  same pause button. ffmpeg is bundled and statically linked, so it does not
  care what your distribution ships or whether it ships one at all.

### What it needs

glibc 2.35 or newer — Ubuntu 22.04, Debian 12, Fedora 36, and anything after
them. No Python and no ffmpeg: both are inside.

One library, and only one: `libGL.so.1`, which OpenCV wants for the face
tracking. Every desktop already has it, so on a normal installation there is
nothing to do. On a headless box — a server you are running this on over SSH —
`sudo apt install libgl1` (or `dnf install mesa-libGL`) is the whole fix. It is
not bundled because a graphics library belongs to the machine's own driver
stack; shipping one would be shipping the wrong one.

Without it the app still starts, serves and downloads. It fails at the point it
first looks for a face, which is a confusing place to find out, so it is worth
installing up front if you are not on a desktop.

That floor is chosen rather than inherited. The release builds inside an Ubuntu
22.04 container and refuses to publish a build that asks for more, because
PyInstaller does not bundle libc — it links against whatever the build machine
had, and glibc only promises to work forwards.

---

## Where files go

| | Windows | Mac | Linux |
|---|---|---|---|
| Your clips | `Videos\ClipMint\shorts` | `~/Movies/ClipMint/shorts` | `~/Videos/ClipMint/shorts` |
| Downloads and transcripts | `Videos\ClipMint\output` | `~/Movies/ClipMint/output` | `~/Videos/ClipMint/output` |
| Key and settings | `%APPDATA%\ClipMint` | `~/Library/Application Support/ClipMint` | `~/.config/ClipMint` |

You can change the clips folder in **Settings**.
