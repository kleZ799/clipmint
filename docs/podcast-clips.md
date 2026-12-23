# Turn a podcast into Shorts, Reels and TikToks, free

**ClipMint is a free podcast clip maker for your PC.** Give it an episode. It
finds the lines worth sharing, cuts them to 9:16, keeps whoever is talking in the
frame, burns in captions and writes the titles. There's no limit on episodes and
no watermark, and the recording isn't uploaded, which matters if the episode
isn't out yet.

[Download ClipMint free](https://clipmint.dev/#download) ·
[Watch it work (1 min)](https://www.youtube.com/watch?v=1VNC4W-8ls8) ·
[Source code on GitHub](https://github.com/kleZ799/clipmint)

## How to do it

1. Export the episode as a video file, then drag it into ClipMint.
2. Choose **Podcast or interview** under *Kind of video*, or let it work that out.
3. Say what you want: *"8 clips under 60 seconds"* or *"3 where the guest
   disagrees with me"*.
4. Look through the ranked clips. Trim one, fix a name the captions misheard, or
   leave them as they are.
5. Upload them all to YouTube on a schedule, one a day, or save the files for
   Reels and TikTok.

On a laptop with an NVIDIA RTX 5060, ten clips take roughly 8 minutes from a
one-hour video and 14 from a two-hour one, before captions are added. Without an
NVIDIA card it takes longer.

## What it looks for in a podcast

A good podcast moment isn't a good stream moment, so ClipMint judges each kind of
video by its own rules. On a podcast or interview it looks for the hot take, the
confession and the argument, and what is said counts for more than how loud it
is.

## Two people, one vertical frame

A wide two-shot doesn't fit in 9:16. A simple crop follows the biggest face, which
is whoever sits nearer the camera, even while the other person is talking.
ClipMint watches each person's mouth and cuts to the one speaking.

Tested on two episodes of a two-person podcast, the speaker was in frame **86%**
and **96%** of the time. The biggest-face method managed **73%** and **10%** on
the same episodes. That's a small test on one show, so check your own first few
clips.

There's no split screen with both people at once yet.

## Prompts that work for podcasts

| Type this | You get |
|---|---|
| `8 clips under 60 seconds` | that many, at that length |
| `the most controversial opinions` | hot takes first |
| `2 funny ones and 3 with advice` | both groups filled |
| `cut 14:45 to 15:30` | that exact part, with no ranking |
| `clean captions, no emoji` | a quieter look |

## Where it falls short

- **It needs a video.** An audio-only episode has no picture to crop, so record
  the video or make one first.
- **It posts to YouTube only.** For Reels and TikTok it copies the caption and
  opens the upload page.
- **Windows is the tested build.** The Mac one is a beta, and the Linux one has
  had little testing.
- **Captions mishear names.** Retype the word and it burns them in again.

## Questions

**Is there a free podcast clip generator with no watermark?**
ClipMint is free, adds no watermark and doesn't limit episodes. You bring an AI
key, and a [Gemini key is free](https://aistudio.google.com/apikey), or use a
model on your own PC through [Ollama](https://ollama.com).

**Is my unreleased episode private?**
The recording stays on your computer. The transcript text, and a few still frames
from the chosen clips, go to the AI provider you pick. With Ollama, nothing goes
to a provider.

**How does it compare with the paid tools?**
See [Opus Clip](opus-clip-alternative.md), [Klap](klap-alternative.md),
[Vizard](vizard-alternative.md) and [Submagic](submagic-alternative.md), or
[all of them in one table](compare.md). Each page says when the paid tool is the
better choice.
