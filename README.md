<div align="center">

<a href="https://clipmint.dev/"><img src="assets/readme/banner.jpg" alt="ClipMint: turn any long video into viral Shorts for free. Free forever, no watermark, no account, runs on your PC. The clipmint.dev home page on a phone, in front of clips ranked best first with their scores" width="880"></a>

# ✂️ ClipMint: free AI clipping tool and Opus Clip alternative

### Turn any long video into Shorts, Reels and TikToks, on your own PC

[![Download for Windows](https://img.shields.io/badge/⬇_Download_for_Windows-209_MB-ff0033?style=for-the-badge)](https://github.com/kleZ799/clipmint/releases/latest/download/ClipMint.exe)
[![Download for Mac](https://img.shields.io/badge/⬇_Mac-beta-f59e0b?style=for-the-badge)](https://github.com/kleZ799/clipmint/releases/latest/download/ClipMint-macOS-arm64.zip)
[![Download for Linux](https://img.shields.io/badge/⬇_Linux-x86--64-3b82f6?style=for-the-badge)](https://github.com/kleZ799/clipmint/releases/latest/download/ClipMint-linux-x86_64)

<!-- These read GitHub live, so there is no version number in this file to go stale. -->
[![Latest version](https://img.shields.io/github/v/release/kleZ799/clipmint?style=flat-square&label=latest&color=ff0033)](https://github.com/kleZ799/clipmint/releases/latest)
[![Released](https://img.shields.io/github/release-date/kleZ799/clipmint?style=flat-square&label=released&color=555)](https://github.com/kleZ799/clipmint/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/kleZ799/clipmint/total?style=flat-square&label=downloads&color=555)](https://github.com/kleZ799/clipmint/releases)
[![Stars](https://img.shields.io/github/stars/kleZ799/clipmint?style=flat-square&label=stars&color=f5c518)](https://github.com/kleZ799/clipmint)
[![License](https://img.shields.io/badge/license-PolyForm_Shield-555?style=flat-square)](LICENSE)

**[🌐 clipmint.dev](https://clipmint.dev/)** &nbsp;·&nbsp;
**[▶ 1-minute video](https://www.youtube.com/watch?v=1VNC4W-8ls8)** &nbsp;·&nbsp;
**[📖 Guide](docs/guide.md)** &nbsp;·&nbsp;
**[💬 Discord](https://discord.gg/jnMrGbBz3m)** &nbsp;·&nbsp;
**[✍️ Feedback](#feedback)**

</div>

ClipMint is a free AI clip generator for **podcasts, interviews, vlogs, tutorials,
sports, gaming videos and stream VODs**. Give it a file or a YouTube link and say what
you want in plain words. It finds the moments worth posting, cuts them to 9:16, burns
in word-by-word captions, cuts the dead air, and writes the titles and hashtags for
**YouTube Shorts, Instagram Reels and TikTok**.

- **Free.** No subscription, no credits, no watermark, no account.
- **On your PC.** Your video isn't uploaded anywhere unless you press Upload.
- **Nothing to set up.** One file, with Python and ffmpeg inside.

<div align="center">

<img src="assets/screenshots/03-clips.png" alt="Six clips from a What Remains of Edith Finch stream, five in view: each with its rank and score, the webcam stacked over the game, comic captions and a logo burned in, the Hook, Moment, Look, Energy and Pace bars, and the reason it ranked" width="880">

<sub>One stream in, ranked clips out. Every score comes with its reason.</sub>

</div>

## Contents

[What it does](#what-it-does) · [See it](#see-it) · [Download](#download) ·
[Your first clips](#your-first-clips) · [How it works](#how-it-works) ·
[Privacy](#privacy) · [Compare](#paying-for-a-clipping-tool) · [Website](#the-website) ·
[Docs](#docs) · [Feedback](#feedback) · [About the code](#about-the-code) · [License](#license)

## What it does

| | |
|---|---|
| **Finds the moments** | Ranks every moment by the rules for its kind of video, then looks at the best ones the way a stranger scrolling past would. On a YouTube stream it reads the chat replay too. Up to 100 clips a run, or **Auto**: about one for every 4 minutes |
| **Explains them** | A score split into Hook, Moment, Look, Energy and Pace, with the reason each clip ranked where it did |
| **Frames them** | Webcam over gameplay, a crop that follows your face (or whoever is talking, when two people share the shot), or a plain centre crop |
| **Captions them** | The spoken word lit up. Four styles, ten fonts, any colour, four sizes, in the video's own language. Hindi comes out in Hinglish, with the English words left in English |
| **Edits them** | Cuts pauses and "um"s, zooms in on emphasis or on the action, and lifts voices over the game. Emoji, B-roll, music, sound effects, reaction memes and your logo if you want them. Or show it a Short you like and it copies the look |
| **Lets you fix them** | Trim, move the frame, fix a caption, add your own text or zooms, and only that clip renders again |
| **Packages them** | Ranked titles, descriptions and tags for Shorts, and captions for Reels and TikTok, all editable |
| **Posts them** | Straight to your YouTube channel, one clip or a whole run, now or on a schedule. TikTok and Instagram get a one-click kit and a reminder |
| **Learns from them** | Reads how each posted clip did, says what works on your channel, and tunes the ranking only when the evidence is strong |
| **Just captions** | **Captions only** takes a video you already edited, captions it, and changes nothing else |

<div align="center">
<!-- Animated WebP cuts of the same demos the site's hero slider plays. -->
<table>
<tr>
<td align="center"><img src="assets/readme/demo-prompt.webp" alt="Plain-words prompt: give me 2 funny ones and 2 where I ask chat a question, around 30 sec, typed like a message and read back as 4 clips, while the live 9:16 preview stacks the webcam over the gameplay" width="280"><br><b>Ask in plain words</b></td>
<td align="center"><img src="assets/readme/demo-run.webp" alt="A live run: Fetching, Transcribing, Ranking and Rendering light up in turn while the log scrolls and the finished clips fill in" width="280"><br><b>Watch it run on your PC</b></td>
<td align="center"><img src="assets/readme/demo-rank.webp" alt="Clips ranked best first, each with a score out of 100 and a breakdown into Hook, Moment, Energy and Pace" width="280"><br><b>Ranked, with the reasons</b></td>
</tr>
<tr>
<td align="center"><img src="assets/readme/demo-captions.webp" alt="Word-by-word captions in four styles, Bold, Punch, Clean and Comic, with the spoken word lit up in colour" width="280"><br><b>Captions that pop</b></td>
<td align="center"><img src="assets/readme/demo-reframe.webp" alt="A 16:9 stream reframed to 9:16: the webcam box is found and stacked over the action, and dragging the frame re-renders from the source" width="280"><br><b>Reframe anything to 9:16</b></td>
<td align="center"><img src="assets/readme/demo-schedule.webp" alt="Upload all to YouTube: five Shorts scheduled one a day at 8 PM, filling the week on the channel calendar" width="280"><br><b>A week of Shorts in one click</b></td>
</tr>
</table>
</div>

## See it

**Say what you want.** Type it like a message. The preview redraws as you type, and
ClipMint tells you what it understood before anything runs.

<img src="assets/screenshots/01-create.png" alt="The Create page: the prompt give me 2 funny ones and 2 where I ask chat a question, around 30 sec each, 720p is fine, the reply saying what it will make, and a live preview listing how each part was understood" width="880">

**Fix anything.** Click a clip to trim it, move the frame, correct a caption or add
your own text. It renders again from the original video, so a clip can grow as well as
shrink.

<img src="assets/screenshots/15-frame.png" alt="The clip player with the Frame panel open on Move the picture, beside Mark the webcam: the whole source picture with the webcam marked and the part the Short shows boxed in red, a slider for which moment to look at, and a Captions slider" width="880">

**Know why, then post it.** Boost shows the score, the reason, and ranked titles for
each app. Upload one clip, or schedule the whole run.

<img src="assets/screenshots/05-boost.png" alt="Boost on the #2 clip: a Worth a look scorecard, 69 out of 100, with its reason, the five bars with their numbers, a note and what the edit did, then the game it is filed under and the title options, best first" width="880">

<img src="assets/screenshots/11-upload-all.png" alt="Upload all on a run of six clips: scheduled, the first at 8 PM and then one a day, Gaming as the category, and each clip listed with its publish time and title, ready to edit" width="880">

More screens, and everything else the app does, are in the **[guide](docs/guide.md)**.

<!-- Old release notes link to #get-it, this section's name before it was Download. -->
<a name="get-it"></a>

## Download

Every link fetches the newest release.

| Platform | Download | Size | Status |
|---|---|---|---|
| **Windows** 10 or 11 | [**⬇ ClipMint.exe**](https://github.com/kleZ799/clipmint/releases/latest/download/ClipMint.exe) | 209 MB | Tested. Updates itself |
| **macOS**, Apple Silicon (M1 or later) | [**⬇ ClipMint-macOS-arm64.zip**](https://github.com/kleZ799/clipmint/releases/latest/download/ClipMint-macOS-arm64.zip) | 167 MB | **Beta.** Never run on a real Mac |
| **Linux**, x86-64 | [**⬇ ClipMint-linux-x86_64**](https://github.com/kleZ799/clipmint/releases/latest/download/ClipMint-linux-x86_64) | 242 MB | Run by a tester, not by me. Updates itself |

- **Windows says "Windows protected your PC".** The app isn't code-signed, because
  certificates cost a few hundred dollars a year. Click **More info → Run anyway**.
  [What you can check first, and what to do about Smart App Control](docs/install.md#is-it-safe).
- **The Mac build is a beta.** I don't own a Mac, so GitHub's Mac runners build and
  check it, and it may not start. macOS blocks it the first time:
  [how to open it](docs/install.md#mac).
- **On Linux**, run `chmod +x` on it first. It opens in your browser instead of its own
  window, and needs glibc 2.35 or newer. [Linux steps](docs/install.md#linux).

If it doesn't start, [tell me what happened](https://github.com/kleZ799/clipmint/issues/new/choose).
Older versions are on the [releases page](https://github.com/kleZ799/clipmint/releases).

## Your first clips

1. **Open ClipMint and give it an AI key.** A [free Gemini key](https://aistudio.google.com/apikey)
   works and stays on your computer. No key? Pick **Ollama** and it uses a model on your
   own machine.
2. **Add a video.** Drag in a file, or paste a YouTube link. A channel link lists its
   recent videos to pick from.
3. **Say what you want** and press **Generate shorts**.

| Type this | You get |
|---|---|
| `2 funny ones and 2 where I ask a question, around 30 sec` | exactly that mix, read by your AI model |
| `5 clips, 30s-60s` | a count and a length, enforced in code |
| `webcam at the top` / `follow my face` / `gameplay only` | the framing |
| `cut 14:45 to 15:30` | that exact span, with no transcribing and no ranking |
| `my podcast` / `tutorial` / `ufc` | the rules for that kind of video |
| `comic captions, keep the pauses, add emoji` | the edit |

[Every phrase it understands](docs/guide.md#asking-for-what-you-want) ·
[Captions and editing](docs/captions-and-editing.md) ·
[New to clipping? Start here](https://clipmint.dev/how-to-start-clipping.html)

**How long does it take?** About 8 minutes for a 1-hour video and 26 for a 4-hour one,
with ten clips, an NVIDIA GPU and a 100 Mbps line. Transcribing on the CPU makes the
4-hour one about 50. A busy AI provider can add more.
[The measurements](docs/guide.md#how-long-a-run-takes).

## How it works

```mermaid
flowchart LR
    A[Your video<br/>file or link] --> B[Transcribe<br/>Whisper, on your PC]
    B --> C[Rank<br/>AI + loudness<br/>+ chat replay]
    C --> D[Look<br/>a vision model checks<br/>the best ones]
    D --> E[Render<br/>9:16, ffmpeg]
    E --> F[Edit<br/>captions, pauses,<br/>zooms]
    F --> G[Post<br/>titles, schedule]
    G -.->|views| C
```

Each slow step is saved as it finishes, so a crash or a spent quota resumes where it
stopped.

**The AI is your choice.** Ranking runs on your own key, and if one provider is busy or
out of quota, the run moves to the next one you've set up:

| Provider | Cost |
|---|---|
| **Gemini** (default), **Groq**, **OpenRouter** | Free tiers |
| **Ollama** | Free, on your own computer, no key |
| **Custom** (DeepSeek, or anything that speaks OpenAI's API) | Whatever that service charges |
| **OpenAI**, **Claude** | Paid |

A [free Groq key](https://console.groq.com) as a backup is the best insurance for a long
run. [More on providers](docs/guide.md#which-ai-does-the-ranking).

## Privacy

Your video stays on your PC. What leaves is the transcript text and a few still frames
per clip, sent to the AI provider you chose. With Ollama, not even that. B-roll, if you
turn it on, sends a few search words to Pexels or Pixabay. Nothing goes to YouTube
until you press Upload.

ClipMint has no servers and no accounts. The full list is in the
[privacy policy](PRIVACY.md).

## Paying for a clipping tool?

Each page has the prices and limits side by side, and says when the paid tool is the
better choice:
[Opus Clip](https://clipmint.dev/opus-clip-alternative.html) ·
[Klap](https://clipmint.dev/klap-alternative.html) ·
[Vizard](https://clipmint.dev/vizard-alternative.html) ·
[Submagic](https://clipmint.dev/submagic-alternative.html) ·
**[all of them in one table](https://clipmint.dev/compare.html)**

ClipMint doesn't do dubbing, and it can't press the last button on TikTok or Instagram
for you.

## The website

**[clipmint.dev](https://clipmint.dev/)** shows it all moving, with downloads, answers
and guides for [podcasts](https://clipmint.dev/podcast-clips.html) and
[game streams](https://clipmint.dev/gaming-clips.html), GTA VI included.

<a href="https://clipmint.dev/"><img src="assets/readme/devices.jpg" alt="The clipmint.dev home page on a laptop and a phone: Turn any long video into viral Shorts for free, over a dotted red sun, with the download button and the tour of the app" width="880"></a>

<a href="https://clipmint.dev/"><img src="assets/readme/wall.jpg" alt="Sections of clipmint.dev side by side: why a moment works, the four steps from a long video to a week of Shorts, the editor, captions, the comparison table, questions and downloads" width="880"></a>

<a href="https://www.youtube.com/watch?v=1VNC4W-8ls8"><img src="assets/showcase/promo-thumb.jpg" alt="Watch on YouTube: Free Opus Clip Alternative That Runs on Your PC (ClipMint), one minute" width="430"></a>
<a href="https://clipmint.dev/#showcase"><img src="assets/showcase/clipmint-showcase-play.jpg" alt="Watch the 58-second tour of ClipMint: a podcast, vlog, tutorial, interview or stream goes in, and ranked Shorts come out, titled and scheduled to YouTube" width="430"></a>

## Docs

| Read this | For |
|---|---|
| [Installing](docs/install.md) | Windows, Mac and Linux, step by step, and what to do when it's blocked |
| [The guide](docs/guide.md) | Every feature, in the order you meet it |
| [Captions and editing](docs/captions-and-editing.md) | Styles, zooms, music, your own text, and fixing a clip |
| [Uploading to YouTube](docs/youtube-upload.md) | Connecting a channel, and what Google shows you |
| [How to start clipping](docs/how-to-start-clipping.md) | Your first clip, what campaigns pay, and which footage you can use |
| [Release notes](https://github.com/kleZ799/clipmint/releases) | What changed in each version |
| [Running from source](docs/from-source.md) | Building it, the command line, and every setting worth tuning |
| [Engineering case study](docs/case-study.md) | The architecture and the hard problems, in five minutes |
| [HOW_IT_WORKS.md](HOW_IT_WORKS.md) · [CONCEPTS.md](CONCEPTS.md) | The code, module by module · the AI and computer science behind it |

## Feedback

Thousands of people have downloaded ClipMint and few have said how it went. Good or bad,
it decides what gets built next.

- **[The feedback form](https://docs.google.com/forms/d/e/1FAIpQLSeKlnIdlDfNkQfgL9-qewYUmEx48OT7G8rERA9k3Sa9QHqp_g/viewform)**:
  two minutes, no account, anonymous unless you leave an email.
- **In the app**: the card above your clips after each run, or **Send feedback** in the
  sidebar.
- **[On GitHub](https://github.com/kleZ799/clipmint/issues/new/choose)**: a review, a bug
  or an idea.

ClipMint is free and stays free. If it saves you time,
[buy me a coffee](https://buymeacoffee.com/parthbhadana) or star the repo.

## About the code

ClipMint began as a fork of
[Anil-matcha/AI-Youtube-Shorts-Generator](https://github.com/Anil-matcha/AI-Youtube-Shorts-Generator),
a command-line script that crops talking-head videos. The desktop app, the job runner,
the interface, the webcam-over-gameplay renderer, the captions and the edit, the ranking
by kind of video, the YouTube uploads and the builds for three platforms came after.

By `git blame` at v1.41.0 (commit `a5e1496`, 24 December 2026), over 64,260 lines of code and docs:

| | Lines | Share |
|---|---:|---:|
| **Parth Bhadana** | 58,644 | 91.3% |
| Commits by Claude, an AI coding tool, for this project | 4,211 | 6.6% |
| Anil Matcha, the original project | 883 | 1.4% |
| Other contributors | 518 | 0.8% |

**Thanks to** [Anil Chandra Naidu Matcha](https://github.com/Anil-matcha) for the original
pipeline and the highlight-ranking idea, [Arael Espinosa](https://github.com/cl8dep) for
the first Gemini support and local caches, LathissKhumar for hardening local mode, and to
Enyer Antonio Mercedes Villegas, Deepak Awasthi and Mohammed Lubbad.

The footage in the screenshots is from my own stream of *What Remains of Edith Finch*
(Giant Sparrow), on
[my channel](https://www.youtube.com/@ParthBhadana799). The clips, scores and titles are
what ClipMint made of them.

## License

[PolyForm Shield 1.0.0](LICENSE), © Parth Bhadana. In short (the licence itself is what
counts):

- **Use ClipMint freely**, monetised channels and paid client work included.
- **Read the source, change it and share it**, as long as you pass on the licence and the
  copyright notice.
- **Don't offer a competing product built from it**, paid or free, without my permission.
  [Ask me first](https://github.com/kleZ799/clipmint/issues/new/choose).

The licence doesn't cover the ClipMint name or logo. ClipMint is source-available, not
open source. v1.40.3 and earlier came out under MIT and stay under it, as do the original
project's code and what others contributed while the project was MIT:
[LICENSE-MIT.txt](LICENSE-MIT.txt).

The downloads also carry ffmpeg and ffprobe as separate programs, under the GPL, not
ClipMint's licence.

---

<div align="center">

<img src="site/avatar.jpg" alt="Parth Bhadana" width="80">

**Built by [Parth Bhadana](https://github.com/kleZ799)**, software engineer and car guy 🏎️

[![GitHub](https://img.shields.io/badge/GitHub-kleZ799-24292f?style=for-the-badge&logo=github&logoColor=white)](https://github.com/kleZ799)
[![LinkedIn](https://img.shields.io/badge/LinkedIn-Connect-0a66c2?style=for-the-badge&logo=linkedin&logoColor=white)](https://www.linkedin.com/in/parth-bhadana-530014202/)
[![YouTube](https://img.shields.io/badge/YouTube-@ParthBhadana799-ff0000?style=for-the-badge&logo=youtube&logoColor=white)](https://www.youtube.com/@ParthBhadana799?sub_confirmation=1)
[![Discord](https://img.shields.io/badge/Discord-Join_the_server-5865f2?style=for-the-badge&logo=discord&logoColor=white)](https://discord.gg/jnMrGbBz3m)
[![Instagram](https://img.shields.io/badge/Instagram-@carvibesverse-e1306c?style=for-the-badge&logo=instagram&logoColor=white)](https://www.instagram.com/carvibesverse/)

</div>
