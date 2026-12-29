# The ClipMint guide

Everything the app does, in the order you meet it. New here? Start with the
[README](../README.md), or [install it first](install.md). Captions, the edit and
fixing a clip have [a guide of their own](captions-and-editing.md).

**Making clips:** [Asking for what you want](#asking-for-what-you-want) ·
[Kinds of video](#kinds-of-video) · [Captions only](#captions-only) ·
[Your own subtitles](#your-own-subtitles) ·
[Languages](#languages) · [Which AI does the ranking](#which-ai-does-the-ranking) ·
[How long a run takes](#how-long-a-run-takes) · [GPU or CPU](#gpu-or-cpu)

**What comes back:** [How it picks](#how-it-picks) · [Scores](#scores-and-reasons) ·
[Titles that name what is on screen](#titles-that-name-what-is-on-screen) ·
[Fixing a clip](#fixing-a-clip)

**Posting:** [Shorts, Reels and TikTok](#packaged-for-shorts-reels-and-tiktok) ·
[Uploading to YouTube](#uploading-to-youtube) · [How your Shorts did](#how-your-shorts-did) ·
[Several channels](#several-channels)

**When things go wrong:** [Pause, stop, resume](#pause-stop-resume) ·
[YouTube asks if you're a bot](#when-youtube-asks-if-youre-a-bot) ·
[Retries and errors](#retries-and-errors) · [Updates](#updates) · [Feedback](#feedback)

---

## Asking for what you want

**Say what you want, like a message.** Type into **What to make** the way you'd
text a friend who edits for you: *"give me 2 funny ones and 2 where I ask chat a
question, around 30 sec each, 720p is fine"*. Misspelled, in Hinglish, several
requests in one sentence: your AI model reads it, works out every setting it
implies (how many clips, how long, what kind of video, quality, framing,
captions, the edit) and answers under the box with what it's going to make:

> ✦ I'll make 4 clips: 2 funny ones and 2 that ask a question, about 30 seconds each, in 720p.

A mixed request really is mixed: each moment the ranker finds is tagged with
the group it fits, and each group's count is filled from its own moments, so
"2 funny, 2 questions" can't come back as four funny clips. A group the video
can't fill hands its places to the best of the rest.

The live preview redraws as you type — the real frame shape, the real webcam
panel height — so you can see your words land before spending a single second
of render time. These short phrases work instantly, even with no AI key:

| Type this | You get |
|---|---|
| `30 second clips` | the length every clip is cut to — enforced in code, not requested of the model |
| `5 clips, 30s-60s` / `1-2 minutes` | a range of lengths. `5 clips of 0:30-1:00` reads as a length too, since one span can't be five clips |
| `no hook repeat` | turn off the cold open that puts the payoff first |
| `webcam at the top` | the stacked layout |
| `my webcam is bottom right` | which corner to hunt for your overlay. Left out, all four are searched |
| `square, bigger webcam` | 1:1, panel at 55% |
| `gameplay only, no webcam` | plain centre crop. So do `no facecam`, `I don't have a webcam` and `camera off` |
| `follow my face` | face-tracking crop |
| `3 clips` | how many to make, up to 100. Ten if you don't say, or **Auto** above the prompt for about one per 4 minutes of video |
| `cut 14:45 to 15:30` | **exact span, no AI ranking** |
| `my vlog` / `podcast` / `tutorial` / `ufc` | what kind of video it is: decides what counts as a good moment, and frames a vlog or podcast on the face. Naming a sport picks sports |
| `comic captions` / `no captions` | the caption style — bold, punch, clean or comic — or none |
| `keep the pauses` / `cut the pauses` | whether quiet pauses and "um"s are cut |
| `no zooms` | no punch-ins |
| `add emoji` / `add b-roll` | turn on emoji pops or stock B-roll |
| `no logo` | leave your logo off this run |
| `title at the top` / `title card` | keep the clip's title on screen the whole time |
| `720p` / `1080p` / `best quality` | the download and render quality |

Combine them freely — `cut 14:45 to 15:30, gameplay only, square` does all three.

Under the prompt, **Shape** and **Kind of video** do the same jobs with a click, and a click beats the words.
The **Edit** box under Render works the other way round: when the prompt names a
caption style or an edit, the words win, and the box shows it with a *set by
your words* tag.

Clip length can be said the way you'd say it: `30 second clips`, `about a minute`, `2 minutes`, `1.5 minutes`, `20-40s`, `more than a minute` or `1 minute+` (a minimum, so every clip comes out at least that long), `under 45 seconds` or `up to a minute` (a maximum). Cutting pauses never takes a clip below the length you asked for.

While you type, the preview uses a keyword pass that runs in about 70ms and costs no quota. About a second after you stop, the model reads the whole thing; its answer is cached, so starting the run doesn't ask again. Where both read the same setting, your literal words win.

### Naming an exact span

Give it a timecode and it **skips transcription and ranking entirely** and cuts exactly what you asked for. `14:45 to 15:30`, `1:30-2:45`, `00:14:45 - 00:15:28`, `885s to 928s`, or several at once with `14:45-15:30 and 24:55-25:40`.

One span beside a count of two or more (`5 clips of 0:30-1:00`) is a clip length, not a cut: one span can only ever be one clip. Say `from` (`2 clips from 1:00 to 1:30`) to mean the place in the video. The preview says which it read: an exact cut shows an *Exact cuts — no AI ranking* box.

This is the fast path: no Whisper, no LLM, straight to ffmpeg. Seconds instead of minutes, and it costs nothing. Use it when you already know where the moment is — which, after you've watched your own stream, is most of the time.

A prompt worth keeping is one click away next time: **Save this prompt** puts it
under the box, per channel. Until you've saved one, a few example prompts sit there
instead.

## Kinds of video

A stream, a vlog, a podcast and a tutorial are good for different reasons, so
they are not ranked by the same rules. The app works out which one it is looking
at, from the start, middle and end of what is said plus the video's own title
and description, and picks the moments that kind of video is known for:

- **Stream or gaming:** your reaction to the game, never a stretch of game
  narration with you nowhere in it. GTA VI, Fortnite, Minecraft, any game:
  [clipping game streams](gaming-clips.md).
- **Vlog:** the payoff of what happened, a plan falling apart, a first time.
- **Podcast or interview:** the hot take, the confession, the argument while
  it is still heated, opened on the answer rather than the question.
- **Tutorial:** one complete tip, or a common mistake and its fix.
- **Sports or fights:** the knockout, the goal, the buzzer-beater, on screen,
  with the commentary as a clue to where it is rather than the clip itself.

Or tell it: **Kind of video** under the prompt, or just *"my vlog"* in it. A
vlog or podcast is framed on the face from the start.

## Captions only

Already have a finished edit that just needs captions? Tick **Captions only** at
the bottom of the render panel (since v1.38.0). ClipMint captions the whole video
and stops there: nothing is cut, no clips are picked, and the clip count and
length are ignored. Zooms, emoji, B-roll, music, sound effects, reactions, the
hook line and the cold open are off while it's on.

It renders the whole video, so a three-hour stream is a three-hour render. The
title and tags still come from your AI provider, so it still needs a key or Ollama.

## Your own subtitles

Already have an `.srt` for your video? Add the video from your PC, then press
**Add subtitles (.srt)** under it, or drop both files in together. ClipMint picks
the moments from your file instead of transcribing the whole video, which saves
the most time on a PC without an NVIDIA card.

- The times have to match the video. ClipMint warns you if the file ends long
  before the video or runs past its end, and refuses one that doesn't overlap it.
- Captions on the clips still come from listening to each clip, because an `.srt`
  times whole lines and captions need every word. With the spoken language on
  auto, ClipMint listens to a few short parts of the video to find it, so a
  translated `.srt` doesn't put the captions in the wrong language.
- The file has to be saved as UTF-8 or UTF-16. If it isn't, ClipMint tells you
  how to fix it.
- It works for a video file, not a YouTube link. **Captions only** and exact cuts
  don't transcribe the whole video, so they don't use it.

## Languages

The interface ships in English, Hindi, Spanish, Portuguese, French, German,
Japanese and Russian, switchable in Settings. A fresh install is always English, and the
browser's locale is deliberately ignored — a machine set to another language
should not hand a first-run user an interface nobody chose.

Separately, the *spoken* language of the video is pinned to English by default
and changeable per run. Those are two different settings on purpose: you might
run an English interface over a Hindi stream.

Hindi speech is captioned in Hinglish (*"bhai ye game kya hai"*), the Roman
script Hindi Shorts are actually read in. Pick **Hindi or Hinglish** as the
spoken language and the clips are heard by a speech model made for it, so
English words said in Hindi stay in English (0.8 GB, downloaded the first time).

Captions are written in the language the **whole video** was heard in, not
re-guessed from each clip's few seconds, so a Spanish stream is not captioned
in Portuguese because one clip was mostly shouting. Non-English captions also
get a bigger speech model (Hindi has its own, most others get large-v3-turbo,
1.6 GB the first time), since the small ones are weakest outside English.

## Which AI does the ranking

Ranking a long VOD is a dozen calls to one company's servers, and free tiers get
busy. A real run reached chunk 9 of 12 and started getting `503 UNAVAILABLE`,
with an 11.9 GB download and a 29-minute transcription already paid for.

Retrying Google does not fix Google being busy. So there is a fallback ladder:
**Gemini → Groq → OpenRouter → Ollama → Custom → OpenAI → Claude**, free before paid, switching on a spent quota *or* on
the retry budget running out. A [free Groq key](https://console.groq.com) takes a
minute and no card, and is the single best insurance for a long run.
[OpenRouter](https://openrouter.ai/keys) is one key in front of models from every
lab; it defaults to its free router, so it costs nothing either.

Would rather rank with **Claude**? Pick it under **Settings → Model** and paste
an [Anthropic API key](https://platform.claude.com/settings/keys). It is the
one provider here with no free tier: every request is billed to your Anthropic
account, so the picker shows what each model costs. It reads frames as well as
text, so titles written from what is on screen work on it too.

Use another service? **Custom** (since v1.38.0) takes anything that speaks
OpenAI's API, such as DeepSeek or a server of your own. Under **Settings → Model**
or on first run, enter its address, the model's name and your key. Saving sends
one tiny request to check all three, and nothing is saved if one is wrong. It is
asked about text only, so another provider still looks at the frames.

Would rather keep it all on your computer? Install [Ollama](https://ollama.com/download),
pull a model (`ollama pull qwen3:8b`, about 5 GB), and pick **Ollama** under
**Settings → Model**. There is no key and no account, and the transcript and
frames never leave your computer. Settings lists the models you have pulled and
says which can see frames; one that can (`qwen2.5vl:7b`, `gemma3`) checks each
clip's opening shot too. Be realistic about it: a model that fits an 8 GB GPU
picks clips less well than the cloud providers, and a long video takes a while.
A run you start on Ollama stays on Ollama: it never hands your transcript to a
cloud key you saved for something else. If Ollama fails, the run stops and
**Try again** picks it up. If a small model answers "request too large", lower
the piece size under **Settings → Long videos**.

Got more than one Gemini key? Paste the spares under **Settings → Model**, one
per line. Each Google project has its own free day, so when one key's runs out
the run carries on with the next before it ever leaves Gemini.

**Ran out anyway?** A run that stops on a spent quota or a refused key shows a
box for another key right under **Try again**. Paste any key, from another
Google project or from Groq, OpenRouter, OpenAI or Anthropic, and press **Add
it and continue**: the app tells whose it is from how it starts, files it in
the right place (a spare Gemini key, or that provider's key as a fallback) and
carries on from where the run stopped. Nothing downloaded, transcribed or
ranked is done twice.

## Watching a run

<img src="../assets/screenshots/02-progress.png" alt="A run in progress: Fetching, Transcribing and Ranking ticked off, Rendering at 78% with about 2 minutes left, Pause and Stop buttons, a box to shut the computer down when the clips are done, and the log open with the webcam found in each clip" width="880">

Every stage reports itself, and the header shows the time so far and about how
long is left, worked out from how long this run has actually taken:

- **Fetching** shows how much has arrived, how fast, and how long that leaves.
- **Transcribing** counts through the audio: "42% - 14m21s of 34m12s".
- **Ranking**, **Rendering** and **Captions** count their pieces and clips.

## How long a run takes

**Roughly: double the video, double the wait.** Three of the four stages read
the source end to end, so they scale straight off its length. Only rendering
doesn't — that goes by how many clips you asked for, not how long the video was.

Per **hour of source video**, measured here on an RTX 5060 laptop with the
`small` Whisper model:

| Stage | Per hour of source | What moves it |
|---|---|---|
| Fetching the video | 1.6 GB to download — 9 min on 25 Mbps, 2 min on 100 Mbps | your connection |
| Transcribing | **2.4 min** on an NVIDIA GPU, **8.7 min** on the CPU | GPU vs CPU, and the model |
| Finding the moments | a few minutes, growing with the transcript | your AI provider that day |
| Rendering | — *(scales with clip count, not length)* | about 12s per 30s clip |
| Captions and edits | — *(scales with clip count, not length)* | one short Whisper pass and one encode per clip |

So on a 100 Mbps line with GPU transcription, asking for 10 clips:

| Source video | Roughly |
|---|---|
| 1 hour | ~8 minutes |
| 2 hours | ~14 minutes |
| 4 hours | ~26 minutes |

A four-hour stream is not four times a one-hour one — the render is a fixed
cost either way — but it is close enough that you should expect a long VOD to
take a while. The same video is only fetched and transcribed once, so a second
run over it skips straight to the ranking.

On the CPU, transcription becomes the whole story: that 4-hour stream goes
from about 26 minutes to about 50, and nearly all of the difference is the
transcribe stage. If you have an NVIDIA card, the **Processor** box is worth a
look before you start a long one.

Those tables were measured before some later changes, and haven't been re-measured:

- **Captions and the edit** listen to each finished clip and encode it once more.
  That adds about the render time again on a CPU and very little on an NVIDIA GPU.
  Turn them off under **Render** to skip it.
- **Ranking goes three pieces at a time**, and on a CPU Whisper weighs one guess per
  word instead of five. On a three-minute test the `small` model went from 68s to
  21s on the CPU, with the same words.
- **The sound is fetched first** (since v1.36.0) and transcribed while the video
  downloads. For a 105-minute video that was 90 MB in 5 seconds, against 11 and a
  half minutes for the whole 2.3 GB file, so on a slow line the transcription is
  nearly free. The early transcript is kept only when the downloaded video's sound
  matches it sample for sample.
- **A busy AI provider adds the most.** A request that stalls is retried after 2
  minutes instead of 10, but a bad day at Google can still add several minutes.

## GPU or CPU

**Processor**, right under the live preview on the Create page, decides what
does the heavy work: **Automatic** (the
fastest thing this computer really has), **GPU**, or **CPU only**.

On Automatic, video is encoded on the graphics chip — NVIDIA, Intel, AMD or a
Mac's — which roughly halves render time, and transcription uses an NVIDIA GPU
when NVIDIA's CUDA libraries are [installed](install.md#windows).
Each is tested before it is used, so a
driver that claims more than it can do falls back to the CPU instead of
failing, and the panel says in plain words what is being used and why. If a
graphics driver keeps misbehaving, **CPU only** never touches it. The choice
applies from the next clip, even on a paused run.

Two more settings in the same box decide how much of the computer a run takes:

- **How much of this computer to use.** **Balanced** is the default: about half
  the processor, at most, and other programs go first. **Light** uses less
  again and takes longer. **Full speed** removes the caps.
- **Memory limit.** **Automatic** goes by how much memory the computer has. **2**,
  **4** or **6 GB** makes ClipMint pick smaller settings to fit. It covers
  transcribing and rendering, not the app's own window, and it's a target rather
  than a hard stop, so an unusually large video can go past it.

<img src="../assets/screenshots/06-processor.png" alt="The Processor box under the live preview: Automatic selected, how much of the computer to use on Balanced, the memory limit on Automatic, video encoding on the NVIDIA GPU (NVENC), transcription on the NVIDIA GPU (CUDA)" width="880">

## How it picks

A new Short is shown first to a handful of people who have never heard of you.
If they swipe, it stops there. So the ranking asks one question of every
moment: would a stranger, with no idea who you are or what happened earlier,
stay for it?

- **The payoff has to be on screen.** On a stream, a clutch, a physics
  disaster, a famous story twist or a game's own joke with your comeback ranks
  above a reaction to something the clip never shows. Rage with no visible
  cause, swearing on its own and chat talk are pushed down. Measured on a real
  channel, the first kind reached about a thousand viewers each and the second
  kind about eight.
- **It looks before it cuts.** Every candidate's opening is checked straight
  from the video for black screens, dark rooms and frozen frames, and how much
  the picture moves is weighed in. Then the best ~20 candidates are shown to a
  vision model as a stranger would meet them: the first instant, a second and
  a half in, the payoff and the end. Menus, loading screens and stream
  dashboards drop to the bottom before anything is rendered.
- **It reads the chat.** A YouTube stream keeps a replay of its live chat, and
  that is the one test audience a stream ever gets: a few hundred people
  typing "WHAT" at the same second. The app fetches it while the video
  transcribes and finds the bursts, measured against how busy that chat
  usually is at that point in the stream, so a packed finale doesn't drown out
  a big moment in a quiet first half. Hellos, goodbyes and "just subbed"
  floods don't count, and neither does chat answering you: when you say
  *"everybody type W"*, the flood that follows is set aside, because it's your
  request, not a moment. The bursts are marked in the transcript the AI ranks,
  so it finds moments the words never mention, like a clutch played in
  silence or a jump scare answered with a gasp. Every candidate is also
  scored on how hard chat reacted to it. A stream with no chat replay, or a
  chat too quiet to mean anything, is ranked exactly as before.
- **No near-duplicates.** Two clips that share more than a quarter of their
  footage are one clip.

## Scores and reasons

Each card carries its score, the exact span it was cut from, and the reason
behind the score. The score is split into five bars: **Hook** (how hard the
first line stops a scroll), **Moment** (how strong the moment is overall),
**Look** (how the frames came across to the vision check), **Energy** (how
loud its peak is against the rest of the video) and **Pace** (how quickly the
talking starts). A stream whose chat could be read gets a sixth, **Chat**:
how hard the live audience reacted, against its usual pace, and a note saying
so when chat went off. Under the bars is the model's own sentence
on why the moment works. "Strong moment, weak hook" means post it with a
better cover line, not skip it. Open **Boost** on any clip to see the numbers
and a grade: Top pick, Strong, Worth a look or Long shot. The library can sort
each run by its strongest hook or its most energy as well as by rank.

To clear out the ones you don't want, press **Select** on the run, tick the
clips, then **Delete selected** (since v1.44.0). It asks once, and the files
leave your PC.

<img src="../assets/screenshots/03-clips.png" alt="Six clips from a What Remains of Edith Finch stream, five in view: each with its rank and score, the webcam stacked over the game, comic captions and a logo burned in, the Hook, Moment, Look, Energy and Pace bars, and the reason it ranked" width="880">

## Titles that name what is on screen

Every clip comes back with a title, a description, tags and an on-screen hook.
Before any of it is written, the app looks at frames from the clip and works
out what it actually is — which game, or whether it is a podcast, a story told
to camera, a tutorial — so the Firewatch clip from a stream titled after The
Finals is filed under Firewatch. A game is only named when something on screen
or in the clip confirms it. When the app can only guess, the title says "this
horror game" rather than a name that might be wrong, and **What's in this
clip** lets you type the real one.

## Fixing a clip

Click a clip and it opens in a player. Move the in and out points, mute it, save
it, or throw it away. Trimming re-cuts straight from the downloaded source, so
the span can **grow** as well as shrink — something you cannot do by trimming the
rendered file. The new span is captioned and edited the same way the run was.

To change only the words on screen, press **Captions** in the player instead
(or **C**): type the line as it should read and it is burned in again, on the
same span, with the same cuts.

The title or hook burned across the top is fixed the same way: press **Text**
(or **W**), rewrite it, show the hook line or the title instead, or take it
off. Captions, frame and trim are kept. The same panel adds text of your own:
your Twitch name along the bottom or a meme line, each box with its own place,
size, font, colour and timing, on one clip or every clip in the run.

**Zoom in where it matters.** Press **Zoom** (or **Z**), add a zoom at the
second you're on, pick 1.25×, 1.5× or 2×, press **Aim** and click the video
where it should zoom toward. It eases in and out, and it works on gameplay
nobody is talking over, where the automatic punch-ins never fire. **Find the
action** suggests zooms toward where the gameplay moves most, and the **Zoom in
on the action** switch under Render (or *"follow the action"*) does it for
every clip of a gameplay-only run.

<img src="../assets/screenshots/18-text.png" alt="The clip player with the Text panel open: the hook line, then two boxes of your own, a Twitch name in purple Bebas Neue along the bottom for the whole clip and NO WAY in huge yellow Bangers low down from 6 to 10 seconds, burned into the clip beside it" width="880">

<img src="../assets/screenshots/19-zoom.png" alt="The clip player with the Zoom panel open: a 1.5x zoom from 6 to 9.5 seconds being aimed, its marker on an open journal in the game, a 1.25x zoom from 14 to 17.5 seconds, and Add a zoom here and Find the action buttons" width="880">

**Framed wrong? Move it.** Press **Frame** (or **R**) and the whole source
picture opens with the part the Short shows marked on it. Drag the box to
where it should be, and a slider under it moves the captions up or down, with a
line on the clip showing where they will land. It renders again from the
source in a few seconds, and stays put through any later trim or caption fix.
**Back to automatic** undoes it.

- **Face-following and gameplay-only clips:** the box is the whole picture.
- **Webcam-over-gameplay clips:** your webcam is still found for you, shown
  shaded, and the box is the game underneath it, for when the action is off to
  one side.
- **Webcam found wrong, or not at all?** Switch to **Mark the webcam** and drag
  a box over it. That box becomes the face panel, and **Use this webcam for
  every clip in this run** fixes the rest of the run in the background, so a
  webcam the search keeps missing only has to be found once.

<img src="../assets/screenshots/15-frame.png" alt="The clip player with the Frame panel open on Move the picture, beside Mark the webcam: the whole source picture with the webcam marked and the part the Short shows boxed in red, a slider for which moment to look at, and a Captions slider" width="880">

<img src="../assets/screenshots/04-player-trim.png" alt="The clip player on a clip with the webcam over the game and a comic caption, with the trim panel open showing in and out handles" width="880">

## Packaged for Shorts, Reels and TikTok

One clip gets posted to three apps, and they don't reward the same packaging, so
**Boost** has a tab for each:

- **YouTube Shorts:** five titles on different angles — the search phrase, the
  curiosity gap, the reaction, the exact detail, the stakes — plus two
  descriptions, all ranked by score, and scored tags to tap in and out.
- **Instagram Reels:** two captions with the hook and keywords inside the first
  125 characters, where Instagram cuts to "more", one written for search and one
  written to be sent to a friend. Plus hashtags, cover text for the 3:4 grid, and
  alt text.
- **TikTok:** a caption built around what people search, and hashtags without
  the `#fyp` filler.

TikTok and Instagram can't be posted to by an app like this one: TikTok keeps
every post from an unaudited app private, and Instagram needs a Business
account and a public web address to fetch the video from. So each of those tabs
does everything but the last click. **Post it on TikTok** copies the caption
with its hashtags, shows the file in its folder and opens TikTok's upload page:
drag, paste, post. **Remind me then** raises a desktop notification at the time
you pick, so a week of posts can be planned in one sitting. TikTok's own upload
page can also schedule up to 10 days ahead, and the Instagram tab links to Meta
Business Suite, which schedules Reels.

Every option is scored by the AI and checked again by the app, which counts
things a model gets wrong: length, whether the subject is named where people will
see it, and hashtags that don't belong on that app. All of it is editable.
**Save changes** keeps your wording, and the mp4 on your PC is renamed to match
the new title, so what is in the folder is always what goes into YouTube's title
box.

<img src="../assets/screenshots/05-boost.png" alt="Boost on the #2 clip: a Worth a look scorecard, 69 out of 100, with its reason, the five bars with their numbers, a note and what the edit did, then the game it is filed under and the title options, best first" width="880">

<img src="../assets/screenshots/07-reels.png" alt="Boost on the same clip, on the Instagram Reels tab: caption options best first, hashtags, cover text and alt text, then Post it on Instagram, a time picker with Remind me then, and a link to schedule it in Meta Business Suite" width="880">

## Uploading to YouTube

Connect your YouTube channel once in **Settings**, and the YouTube tab in
**Boost** gets an upload button. It sends the clip with the
title, description and tags exactly as they are in the boxes, as public,
unlisted, private, or **scheduled** for a time you pick, with a category and
the made-for-kids answer. A progress bar follows it, and when it lands the clip
shows **Open in Studio**.

**More than one channel?** Press **Connect another channel** in Settings and
pick its account on Google's page. Since v1.35.0, every connected channel is
listed with its picture and name, and the upload box and **Upload all** both
start with a row of them to pick from. The button names the one you picked,
like *Upload to Gaming Clips* or *Schedule on Main Channel*, so the last thing
you read before pressing it is where the clip is going. One channel is the
default, which the form starts on; **Make default** changes it. Up to 10
channels per profile.

A whole run at once? **Upload all**, beside **Rewrite titles**, lists every
clip with the title, description and tags it will go up with. Edit any of them,
untick the ones to skip, and pick a first publish time and a gap (every 3 hours
up to every 2 days). Each clip shows its own publish time before anything is
sent, and then they upload one after another while you carry on.

A title the model never wrote does not go up. When the AI provider runs out
of quota or doesn't answer, a clip falls back to its own first spoken line,
which on a stream can be *"Holy shit | Dying Light"*. Those clips start
unticked with a note, and neither upload button sends one until you use
**Rewrite titles** or type your own. Titles are the last thing a run asks the
AI for, so on a long stream they are the step most likely to meet a free
tier's daily limit. A second provider's key in Settings covers that.

<img src="../assets/screenshots/11-upload-all.png" alt="Upload all on a run of six clips: scheduled, the first at 8 PM and then one a day, Gaming as the category, and each clip listed with its publish time and title, ready to edit" width="880">

<img src="../assets/screenshots/09-youtube-upload.png" alt="Boost scrolled to Post it to your channel: the channel it goes to, who can see it, the category, the made-for-kids question, and the Upload button" width="880">

It goes through **YouTube's official API**. You sign in on Google's own page,
ClipMint never sees your password, and the permission it gets can upload but
can't delete or change anything. **Disconnect**, beside each channel, hands
that channel's permission back. No
bot clicks around YouTube Studio, which would break YouTube's terms and put
your channel at risk.

<img src="../assets/screenshots/10-post-to-channel.png" alt="Settings, Post to your channel: one channel connected, with Disconnect and Connect another channel buttons, and links to YouTube's Terms of Service, Google's Privacy Policy and ClipMint's own" width="880">

**What Google shows when you connect.** You'll see *"Google hasn't verified this
app"*: click **Advanced → Go to ClipMint**. Google won't verify ClipMint while it can
also make clips from YouTube links, so that screen stays for now. Two things follow:

- YouTube *can* keep an upload private and drop its schedule. It doesn't always, and
  the app tells you straight away when it does.
- A channel on a **brand account** may show *"This app is blocked"* with no way past.
  Upload those clips by hand from the clips folder.

[Vote on what ClipMint should keep](https://github.com/kleZ799/clipmint/issues/44):
clips from links, or uploading for you.

[docs/youtube-upload.md](youtube-upload.md) walks through the Google setup
and what Google said, and the
[privacy policy](https://clipmint.dev/privacy.html) says what is
stored and where: on your PC, and nowhere else.

## How your Shorts did

With your channel connected, the library opens with **How your Shorts did**.
ClipMint reads the views, likes and comments of every clip that's on your
channel, including ones you uploaded yourself, which it finds by title. Then it
says what the numbers show:

<img src="../assets/screenshots/16-performance.png" alt="How your Shorts did: 73 clips on YouTube with a median of 8 views, two findings marked Looks real (clips with a title the AI actually wrote got a median of 9 views against 4.5 for the rest), two marked Worth watching, a line listing what has no clear link yet, and a note that nothing is strong enough to move the ranking yet" width="880">

- **Every pattern is tested against chance.** With a few dozen Shorts, most
  differences are noise, and the panel says so: a finding is marked **Looks
  real** only when shuffling the views at random almost never produces one as
  strong. Everything else is listed as *no clear link yet*.
- **Only clips at least two days old count.** A Short gets most of its views in
  its first days, and yesterday's hasn't had them yet.
- **The ranking learns, carefully.** When the loudness, reaction words, motion,
  build-up or chat of a clip really does go with views on your channel, that
  signal counts for more in the next run. It never moves by more than 40%, and
  only once there are a dozen clips to go on. Until then, the ranking stays as
  it is, and the panel tells you why.
- **Every card shows its views**, and **Most views** sorts a run by them.

On the channel this was built with, the one thing that held up was the titles.
Clips whose title the AI actually wrote got **ten times** the views of clips
where it had fallen back to the first thing said. That held within the same
week's uploads too, so it wasn't just older Shorts doing better. By November,
with 37 clips on the channel, it still held (a median of 31 views against 3.5),
and two more patterns had turned up, both the wrong way round: clips with a
higher hook score, and a higher overall score, got *fewer* views. Those are the
model's own judgements rather than a measured signal, so the ranking can't
retune them and nothing was tuned. They are reported so you can see them.

It uses the same YouTube connection as uploading, with no new permission, and
reads every channel you've connected. It checks by itself at most every six hours, or when you press **Check now**. The
numbers stay on your PC and are deleted after 30 days without a refresh, as
YouTube's rules require. Disconnecting deletes them straight away.

## Several channels

The simplest way is to connect them all under **Settings → Post to your channel**
and pick one on each upload. For channels that also want their own look, use
**Settings → Channel profile**: each profile has its own YouTube channels, logo and
corner, views data and edit choices. With more than one, the profile you're on is
named in the top bar, next to **Create**; click it to switch. The API keys and the
clips are shared, and everything set up before you made a profile is the **Main**
profile.

## The growth playbook

The packaging is written by an AI working as a social media strategist, from a
**growth playbook**: what YouTube Shorts, Instagram Reels and TikTok measure
right now (swipe-aways and replays, sends and saves, search) and what to do
about it. The playbook is a plain Markdown file,
[`assets/playbook/short-form-algorithms.md`](../assets/playbook/short-form-algorithms.md).
When a platform changes how it ranks videos, that file is updated here, and
every copy of the app picks up the new version within a day, without a new
download. Keep your own notes instead by putting a `playbook.md` in the app's
settings folder.

## Pause, stop, resume

Rendering is heavy work, even on Balanced. If you need the PC back, **Pause**
suspends the work where it stands — ffmpeg is stopped, not asked politely to
finish the current clip — and the CPU comes back immediately. Resume picks up
where it left off; nothing is lost and nothing is re-done. It holds
transcription and face tracking too, on the CPU or the GPU.

Given up on a run? **Stop** ends it now and keeps what it made, so it can
still be carried on. **Delete** (on the "didn't finish" bar, and on every run
in Your clips) removes the run's clips, its folder and the video it
downloaded, so nothing is left to find and delete by hand. A video you picked
from your own files is never touched.

Going to bed? Tick **Shut down the computer when the clips are done** under
the progress bar (since v1.36.0). Once the last run in the queue is over, the
PC shuts down after a one-minute warning, and **Keep it on** takes it back.
A run you stop yourself never shuts it down, and the box only lasts until
ClipMint is closed.

**Closed the app mid-run, or lost power?** The next launch offers the run back:
**"A run didn't finish… Resume"**. It skips everything already done: the download,
the transcript, and the ranking piece by piece, so it doesn't spend your API
allowance twice. Anything over 45 minutes is transcribed half an hour at a time and
saved as it goes, so a crash loses at most the half hour it was on. That is also
what lets a video of any length through: a 32-hour stream needs about 1.6 GB of
memory.

## When YouTube asks if you're a bot

Sometimes YouTube stops a download and says *"Sign in to confirm you're not a
bot"* — more often on a VPN, a shared connection, or after a lot of downloads.
It isn't a broken link, and it no longer ends the run.

ClipMint first asks again as YouTube's TV app, a phone app and the embedded
player, which YouTube refuses separately — that alone usually gets through, with
nothing for you to set up. Only if none of those work does it use the YouTube
sign-in from a browser on your computer, which is exactly what YouTube is asking
for. Once something works, the rest of that run uses it straight away.

If it still stops, open **Settings → YouTube sign-in**:

<img src="../assets/screenshots/08-youtube-signin.png" alt="Settings, YouTube sign-in section: the fallback set to Work it out, no browser on this PC able to sign in yet, and the note that cookies stay on the computer" width="880">

- **Work it out** (the default) uses any browser that's signed in to YouTube.
  It lists what it found, and says plainly why a browser can't be used.
- **Cookies from a browser** — pick one. On Windows, **Firefox** is the one that
  works: Chrome and Edge lock their cookies so no other program can read them.
  On a Mac, Safari needs ClipMint allowed under *Full Disk Access*.
- **A cookies.txt file** — export one with a browser extension and point at it,
  or skip the settings entirely: **drop the file into
  `%APPDATA%\ClipMint\`** (or your clips folder) and it's picked up on its own.
  The app works from its own copy, so your export is never changed.
- **Never use cookies** — if you'd rather it didn't.

Cookies never leave your computer; they go to YouTube, where they came from.
YouTube does see which account the downloads belong to, so if that matters,
sign a spare account in to one browser and use that.

## Retries and errors

A download that times out, a transcription that runs out of memory once, a
clip whose render trips over a locked file: each stage tries again by itself,
up to three times, before a run gives up. If it still fails, **Try again**
picks up where it stopped — nothing already downloaded, transcribed or ranked
is done twice — and a run that finished with a clip missing offers **Retry
failed clips**, which renders just those. Errors that trying again cannot fix,
like a wrong API key, fail straight away so you are not kept waiting for them.

If the model you chose is busy and the run moves on to another one you set up,
and that one fails too, the error says what happened to each of them, not just
the last. A key pasted under the wrong provider (a Gemini key with OpenAI
selected, say) is caught when you save it, not halfway through a run.

A video whose picture stops before its sound does only gets clips from the
part you can see, and the log says where the picture stops. Before, clips from
the rest came out as a black screen with sound.

Asking for **best** quality when a lower-quality copy is already downloaded
makes the app try for a better one. If YouTube won't serve it, the run now
carries on with the copy you have — along with its transcript — instead of
failing and throwing all of it away.

**Show the log** says why a clip failed in the words of the tool that failed, and
common causes like a full disk are spelled out. Paste it into an
[issue](https://github.com/kleZ799/clipmint/issues/new/choose) and I can usually
work out what happened.

## Your clips folder

Runs are filed under the **title of the video they came from**, with the date,
not a random id. Downloaded sources are named after the video too, with its
YouTube id in brackets so two videos with the same title stay apart.

The app also leaves a short note in that folder explaining what each part is,
which files are safe to delete, and which one to leave alone — because the big
downloads are the thing worth clearing out, and the manifest is the thing worth
keeping.

## Notifications

When a run ends and you're not looking at the app, it raises a desktop
notification: a toast on Windows, Notification Centre on a Mac, and whatever your
desktop uses on Linux. When you are looking at it, it stays quiet. Failed runs say
so too, and name what went wrong.

## Updates

On **Windows and Linux**, ClipMint updates itself. It asks GitHub for the newest
release at launch, every half hour while it's open, and whenever you come back to
the window. When there is one, a banner offers it. The download is checked against
the SHA-256 GitHub publishes, the running file is replaced in place, and the app
opens again on the new version. Same folder, same filename. If the check fails,
nothing is touched.

Since v1.40.3 it reopens by itself whichever version you update from, and since
v1.41.0 the window comes back where you can see it. Clicking the icon while
ClipMint is running brings its window to the front.

> **Updated and can't see the window?** Open Task Manager, end `ClipMint.exe` (or
> `StreamToShorts.exe` if you have the older file name), and open the app again.

On a **Mac** it only tells you a version is out, and you download it. The app is a
bundle of hundreds of files signed as one unit, and replacing that while it runs
leaves a signature macOS refuses to open.

**Check for updates** is in the top bar and the sidebar, and the version you're on
is shown in both. Builds before v1.5.0 can't update themselves and need one manual
download.

## Light and dark

The switch is in the top bar, next to Settings. Until you press it, ClipMint
follows your system, including one that turns light or dark at sunset. After that
it remembers your choice on that computer.

## Feedback

- **After every run**, a card above your clips asks how they came out (since
  v1.41.0). Pick **Something went wrong**, **I have a suggestion** or **They came
  out good**, type it, and the feedback form opens with your words filled in. If a
  run fails, the same card shows under the error with the error already written
  down. An API key in the error is hidden, so it never reaches the form.

<img src="../assets/screenshots/21-feedback.png" alt="The feedback card: How did these come out, with I have a suggestion picked, a box to write in, and a Continue button that opens the form" width="880">

- **Send feedback** in the sidebar has the form, a star rating, GitHub, and a
  one-question poll.
- A star rating also pops up after your 1st, 4th and 10th runs that make clips, and
  stops the first time you answer.

The app sends nothing itself. Everything opens in your browser, where you can read
and change it before you submit. See [PRIVACY.md](../PRIVACY.md).

Every run that makes clips also ends with a card asking you to subscribe to
[my channel](https://www.youtube.com/@ParthBhadana799?sub_confirmation=1). **Not
now** waits for the next run, and **Subscribe** stops it for good. **Support
ClipMint** in the sidebar opens a coffee page. Nothing is locked behind either.
While a run is working, **Watch the video** opens a ClipMint video on
[clipmint.dev](https://clipmint.dev/#watch).
