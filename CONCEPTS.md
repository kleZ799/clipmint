# The concepts behind ClipMint

By **Parth Bhadana** — [YouTube](https://www.youtube.com/@ParthBhadana799) · [GitHub](https://github.com/kleZ799) · [LinkedIn](https://www.linkedin.com/in/parth-bhadana-530014202/) · [Discord](https://discord.gg/jnMrGbBz3m) · [Buy me a coffee](https://buymeacoffee.com/parthbhadana)

**What this document is for.** [HOW_IT_WORKS.md](HOW_IT_WORKS.md) explains *this
codebase*. This one explains the *ideas* the codebase is made of — the AI/ML and
computer-science concepts you are actually using — so that when someone asks
"what is this and how does it work", you can answer at whatever depth they push
to.

**How to use it.** Every concept below is anchored to a real file and a real
decision in this repo. That anchoring is the point: "I used a producer–consumer
queue" is a phrase anyone can memorise, but "I used a single-worker queue
because ffmpeg and Whisper are both CPU-saturating, so a second worker would
have made both jobs slower rather than finishing either sooner" is an answer
that survives a follow-up question.

**The honest framing.** You did not invent Whisper or Gemini. What you built is
a *system* around them, and systems work is where almost every interesting
decision in this project lives — caching, failure handling, concurrency,
security boundaries, prompt design, degradation. Say that plainly. It is a
stronger position than pretending otherwise, and it is where your real
engineering is.

---

## Contents

1. [The 60-second answer](#1-the-60-second-answer)
2. [The system in one picture](#2-the-system-in-one-picture)
3. [AI/ML: speech recognition](#3-aiml-speech-recognition)
4. [AI/ML: working with LLMs](#4-aiml-working-with-llms)
5. [AI/ML: computer vision](#5-aiml-computer-vision)
5a. [AI/ML: audio signal processing and feature fusion](#5a-aiml-audio-signal-processing-and-feature-fusion)
5b. [Media: word timing, captions and the edit](#5b-media-word-timing-captions-and-the-edit)
6. [CS: concurrency and the job model](#6-cs-concurrency-and-the-job-model)
7. [CS: the web layer](#7-cs-the-web-layer)
8. [CS: algorithms actually used here](#8-cs-algorithms-actually-used-here)
9. [CS: caching and idempotency](#9-cs-caching-and-idempotency)
10. [CS: reliability and failure design](#10-cs-reliability-and-failure-design)
11. [CS: security boundaries](#11-cs-security-boundaries)
12. [CS: operating systems and packaging](#12-cs-operating-systems-and-packaging)
    - 12a. [Process control, and trust as a UX property](#12a-cs-process-control-and-trust-as-a-ux-property)
    - 12b. [Indirection, and the things it must not reach](#12b-cs-indirection-and-the-things-it-must-not-reach)
    - 12c. [Software distribution and self-update](#12c-cs-software-distribution-and-self-update)
    - 12d. [Absence as a signal](#12d-cs-absence-as-a-signal)
    - 12e. [Feedback, friction and who answers](#12e-product-feedback-friction-and-who-answers)
13. [CS: internationalisation](#13-cs-internationalisation)
14. [Questions you should expect](#14-questions-you-should-expect)
15. [What you would do next](#15-what-you-would-do-next)

---

## 1. The 60-second answer

> It takes a long video — a multi-hour stream VOD, a vlog, a podcast, a
> tutorial — and produces vertical clips packaged for YouTube Shorts, Instagram
> Reels and TikTok. Three stages: transcribe the audio with Whisper, have an LLM
> work out what kind of video it is and rank the transcript for clippable
> moments by that kind's rules (on a stream, with the chat replay marking what
> the live audience reacted to), then cut and re-frame those spans with ffmpeg
> into 9:16: the webcam stacked over the gameplay for a stream, a crop that
> follows the face for a vlog, or whoever is talking on a two-person podcast. Then each clip is edited the way a
> person would: captions burned in word by word, quiet pauses cut, a zoom on
> the line that matters (or, on gameplay nobody talks over, toward wherever the
> picture moves), the voices lifted over the game, music ducked under the voice
> and a whoosh on the cut if you want them, or the whole look copied from a Short you point it at.
> Each clip says why it ranked where it did.
>
> Everything runs locally except the LLM calls. It ships as a desktop app for
> Windows, macOS and Linux — a FastAPI server behind a native webview window,
> or behind the browser on Linux, where that window cannot be bundled and
> carried. Packaged with PyInstaller, and it raises a desktop notification
> when a run finishes and nobody is watching it, or shuts the PC down if asked.
>
> The interesting parts aren't the models, they're everything around them:
> a 3h47m VOD does not fit in a context window, so ranking is chunked and
> checkpointed; the LLM is unreliable, so there's a retry budget and a
> degradation path; transcription is the expensive step, so there are eight
> layers of caching that make every re-rank free, and it starts on the sound
> while the video is still downloading. And when the automatic
> framing is wrong, the fix is a stored parameter and a re-render from the
> source, never an edit of the rendered file. Once clips are posted, their
> view counts come back and are tested against chance before anything in the
> ranking is allowed to move.

If they want less, stop after the first paragraph. If they want more, the
answer to "what was hard?" is in [§14](#14-questions-you-should-expect).

---

## 2. The system in one picture

```
YouTube URL ──yt-dlp──> source.mp4 ──ffmpeg──> 16kHz mono audio
                                                     │
                                          faster-whisper (CTranslate2)
                                                     │
                                              transcript (.srt)  ←── cached
                                                     │
                                    ┌────────────────┴──────────────┐
                                    │  too long for one LLM call    │
                                    │  → chunk into 20-min windows  │
                                    │    with 60s overlap           │
                                    └────────────────┬──────────────┘
                                                     │
                                        LLM ranks each chunk  ←── checkpointed
                                                     │
                                     greedy overlap dedupe → top N
                                                     │
                         vision LLM looks at 4 frames per clip ──> what it shows
                                                     │
                              LLM writes 5 ranked titles, tags, description
                                                     │
                 OpenCV finds the overlay and the face ──> crop geometry
                                                     │
                                    ffmpeg: cut + stack + scale
                                                     │
                   faster-whisper again, per clip ──> word timings
                                                     │
          one filtergraph: pause cuts, punch-ins, captions (libass)
                                                     │
                                            1080×1920 h264 .mp4
                                        + a scorecard: why it ranked
```

The single most important property of this diagram: **cost increases sharply
left to right in time, and the expensive stages are cached.** Downloading is
minutes, transcription is minutes-to-tens-of-minutes, ranking is seconds-to-
minutes of API time, rendering is ~30s per clip. So the caches are placed to
make the *second* run of anything nearly free.

---

## 3. AI/ML: speech recognition

**File:** `shorts_generator/local/transcriber.py`

### What Whisper is

An **encoder–decoder Transformer** trained for **automatic speech recognition
(ASR)**. The encoder consumes a log-Mel spectrogram of 30-second audio windows;
the decoder autoregressively emits text tokens. It is a **sequence-to-sequence**
model, not a classifier — which is exactly why it can hallucinate: nothing
constrains it to have heard anything.

**faster-whisper** is a reimplementation on **CTranslate2**, an inference engine
that applies operator fusion, batching and quantisation. It is not a different
model, it is the same weights executed more efficiently.

### Why a 32-hour video ran out of memory

Before the encoder sees anything, the audio becomes a **spectrogram** through a
short-time Fourier transform (STFT). The audio is cut into overlapping windows
every 10 ms, and each window becomes 201 complex frequency bins (a 400-sample FFT
gives 400/2 + 1). Each bin is a complex64, 8 bytes. That is 100 × 201 × 8 ≈
161 KB per second, or **0.58 GB per hour**, and faster-whisper builds it for the
whole file at once. Memory grows **linearly with length**, with no ceiling. For a
32-hour stream it came to one 17.3 GB array, and the run died.

The fix is the usual one for a linear-memory pass over a stream: **process it in
bounded chunks**. Whisper only ever looks at 30-second windows, so nothing needs
the whole spectrogram at once. Feeding it ten minutes at a time keeps peak
memory constant whatever the length, measured at about 1.0 GB. The cost is a cut
every 10 minutes, which can split a sentence. Saving each finished chunk turns a
long, all-or-nothing job into one that can resume, the same idea as the
per-chunk checkpoints in the ranking.

### Quantisation

The code picks `float16` on GPU and `int8` on CPU.

- **float16** — half-precision floats. GPUs have dedicated hardware for these;
  half the memory bandwidth of fp32 for near-identical accuracy.
- **int8** — 8-bit integers. Weights are mapped to a small integer range with a
  scale factor. Roughly 4x smaller than fp32 and much faster on CPUs with SIMD
  integer instructions, at a small accuracy cost.

This is **post-training quantisation**: the model was trained in higher
precision and is being *executed* in lower precision. No retraining involved.

### Beam search

`beam_size=5`. At each decoding step the decoder keeps the 5 highest-probability
partial sequences rather than committing to the single best token (**greedy
decoding**). This is a **heuristic search over the output space** — it does not
guarantee the globally optimal sequence, it just explores more of it. Cost is
roughly linear in beam width.

### Hallucination, and the bug it caused here

`condition_on_previous_text=False`. Normally Whisper feeds its previous output
back in as context, which improves coherence — and creates a feedback loop where
one hallucinated phrase repeats forward through an entire VOD. Disabling it
limits *propagation*.

It does not prevent *occurrence*, which this project learned the hard way. With
language on auto-detect, Whisper performs **language identification** and
re-decides on unclear audio. On a game stream — music beds, effects, silence —
it drifted, and then generated fluent, confident Korean. A real 3h47m English
VOD returned **703 of 1097 cues in a language nobody spoke.**

Two mitigations, both in the repo now:

1. **Pin the language** (`language="en"`). Removes the decision entirely.
2. **Use a bigger model.** `small` hallucinates less than `base`, and on GPU it
   is also *faster* than `base` — so the accuracy costs nothing.

> **Concept to name in an interview:** this is a **silent failure**. The system
> produced confident, well-formed, completely wrong output and reported success.
> Distinguish it from a crash: crashes are cheap because they are loud.

### Voice activity detection (VAD)

VAD segments audio into speech and non-speech to skip silence. It is **off** by
default here, deliberately: on a stream with game audio under the mic it is too
aggressive and discards real speech. A precision/recall tradeoff resolved
against the default.

---

## 4. AI/ML: working with LLMs

**Files:** `shorts_generator/highlights.py`, `shorts_generator/seo.py`,
`shorts_generator/local/llm.py`

### The context window problem

A 3h47m transcript is far larger than a usable context window, and even where it
fits, attention quality degrades over very long inputs ("lost in the middle").

**Solution: chunking with overlap.** 20-minute windows, 60-second overlap. The
overlap exists because a moment straddling a boundary would otherwise be cut in
half and scored as two weak fragments. Each chunk's timestamps are rebased to
zero, then offset back after ranking — so the model always reasons about a
small, self-consistent timeline.

This is the same **sliding window** idea used in signal processing and in
document chunking for RAG.

### Prompt engineering, concretely

The ranking prompt is not "find good clips". It contains:

- **Role framing** — "elite short-form video editor".
- **Domain knowledge the model lacks** — how to distinguish streamer speech from
  game narration in a single mixed audio track with no speaker labels, by
  register (spoken filler vs written prose).
- **A hard constraint** — every highlight must contain the streamer's own
  speech, because the game's audio is not the channel's content.
- **A ranked rubric** — eight virality signals in priority order.
- **Output-shape enforcement** — exact JSON schema, no prose.

### Classify, then route to a specialised prompt

One prompt cannot be right for every kind of video. The stream rubric's hard
rule, that every clip must contain the streamer talking over the game, is
exactly right for a stream and nonsense for a travel vlog. Rather than one
compromise prompt, the app runs **a cheap classifier first and routes to a
specialised prompt** (`CRITERIA_BY_KIND`) — stream, vlog, podcast, tutorial,
or general. It is the same idea as a router in front of expert models: spend a
small call deciding which expertise applies, then apply it undiluted.

Three details make it hold up:

- **Coarse classes over fine labels.** The classifier distinguishes interview
  from podcast and lecture from tutorial, but the router folds them to five
  kinds. Each extra class is another prompt to keep in step, and classes that
  are good for the *same reasons* would just be copies drifting apart.
- **A human label beats the classifier.** The user's pick or words pin the class;
  the classifier still runs, and a disagreement is logged rather than silently
  resolved. Labels a person gives are ground truth for that run.
- **A classification is state, not a function.** A model can classify the same
  video differently twice. Inside a resumable run that nondeterminism is a bug:
  a different class invalidates every checkpointed chunk. So the first answer
  is persisted and reused — **memoising a nondeterministic call** is what makes
  the pipeline idempotent again.

### Knowledge that goes stale belongs in data, not code

What a model knows about how YouTube or Instagram rank videos is frozen at its
training cutoff, and the platforms change several times a year. So the app
hands the packaging writer a **growth playbook** — a dated Markdown file that
says what each platform measures and how to package for it — instead of baking
that knowledge into the prompt text. This is **grounding**: supplying current
facts in context rather than trusting parametric memory. It is retrieval
without a vector store, because the whole corpus is one short document.

Keeping it in a file turns an algorithm change into **a configuration change,
not a release**. The app looks for a newer copy in the repository once a day,
with three rules taken from how remote configuration is done safely:

- **Monotonic versions.** A fetched copy is used only when its review date is
  newer than the bundled one, so a stale cache can never roll a fresh build
  backwards.
- **Local override wins.** A `playbook.md` the user wrote beats both, which is
  the same precedence as environment variables over config files.
- **Fail static.** Any fetch error leaves the last good copy in charge, and a
  run never waits for the network.

### One content, three targets

A clip goes to three apps that reward different things: a searchable title on
YouTube, the first 125 characters of a caption and shares on Instagram, search
keywords on TikTok. Writing all three in one call would mean one huge JSON
reply, and one failure would take out the part the run cannot do without. So
it is **two passes**. The second is conditioned on the first's decisions (its
chosen title and search phrase), which keeps the three consistent, and it
**degrades independently**: if it fails, the YouTube text is transformed into a
safe fallback (hashtags moved out of the sentence, `#shorts` removed) rather
than the whole step failing.

### Score calibration — a real bug worth telling

The prompt asked for a 0–100 score. Across 96 candidates from one real VOD,
every score landed between **73 and 95**, standard deviation 5.15, nothing below
73.

That is **score inflation**, and it made the ranking useless: the difference
between the clip that shipped 5th and the one that placed 25th was three points,
well inside the model's own run-to-run variance. The top-5 cut was effectively
random from a tie.

**Fix: anchor the scale.** Give explicit bands, state that most moments are a
30–60, and cap the model at one 90+ per chunk. This is **rubric calibration** —
the same reason human graders get a rubric instead of "score it out of 100".

> **Generalisable claim:** an unanchored numeric scale from an LLM is a *ranking
> signal with unknown units*. If you are going to threshold or sort on it, you
> have to pin the scale to something.

### Structured output

`response_mime_type: "application/json"` plus a schema in the prompt, plus a
tolerant parser (`_parse_json_loose`) that survives markdown fences, plus a
retry that re-asks more forcefully on a parse failure. **Defence in depth**: the
model is asked nicely, constrained by the API, and then not trusted anyway.

### The model as a parser, the keywords as its floor

The **What to make** box is free text, and people write it like a chat
message: *"2 short funny 2 shorts that aka quesstion, 720 is fine"*. A list
of phrases cannot read that. It saw "2 short" and made two clips. So the box
is read twice. A **deterministic keyword pass** runs on every pause in
typing: 70ms, free, offline. Then the **LLM reads the whole message once**
and turns it into the same structured settings (JSON, validated and clamped
like everything else). It can also return two things no phrase list could:
the request split into groups with their own counts (`asks`), and a
one-sentence reply that shows the user what was understood before any
render time is spent.

The two are combined by **provenance, not confidence**: where both read the
same setting, the keyword pass wins, because it matched the user's literal
words and the model may be guessing. The model fills the gaps, and its answer
is cached by prompt so one message costs one call. A request that only the
model can understand still degrades gracefully: with no key, or a model that
is slow or down, the keyword reading stands.

**A fallback has to cover what the thing it stands in for covers.** The
keyword pass was written in English, on the reasoning that the model reads
every other language. That holds only while the model answers. A Spanish
speaker who typed "cámara arriba" on a day the quota was spent got the
defaults, and for a stream taken for a podcast the default was the opposite
of what they asked for. A degraded mode that works for one language is not a
degraded mode for the others, it is an outage with no error message. The
framing words are now matched in every language the interface is offered in.

### Filling quotas, not just taking the top N

"2 funny, 2 that ask a question" is a **stratified selection**. Taking the
four highest scores ignores the strata: on a real 33-minute transcript, two of
the top four fit neither group. So the ranker labels each candidate with its
stratum (`ask`), and `pick()` fills each stratum's quota from its own ranked
list first, then gives unfilled places to the best remaining candidates. The
final list is re-sorted by score, so it is still best first. It is the same
idea as stratified sampling in statistics, or a recommender making sure every
category the user follows gets a slot: the overall ranking decides order,
the quotas decide membership.

### Asking for several answers, then ranking them

A model asked for one title returns its first idea. Asked for five on named
angles (search, curiosity, reaction, detail, stakes), it explores the space,
and the best of five beats a single draw — the same reason sampling several
candidates and picking one (best-of-n) works in general.

Ranking them uses two scorers with different blind spots. The model scores
each option on a **rubric** — hook, clarity, searchability, truth — because
judging whether a sentence would stop a stranger scrolling is language work.
The code scores it too (`score_title`), on what language models are
notoriously bad at: counting characters, noticing a required word is missing,
spotting a name that must not be there. The final rank blends them, 70/30, and
an option the model itself rated as not fully true is dropped rather than
down-weighted. A rubric turns "which is best" into several smaller judgements,
each easier to get right and to audit afterwards.

The same pattern ranks descriptions and Instagram captions, each with its own
rubric and check. Tags are scored differently, because a model's tag list has
no rubric to lean on: each tag's score is a **weighted blend of a prior and a
position** — 60% what kind of term it is (the exact subject is worth more than a
format word) and 40% where the model placed it. The prior encodes domain
knowledge, and the position keeps the model's own judgement in the rank.

### Temperature

`0.2`. Low but nonzero. This is a judgement task where you want consistency, not
creativity — but not fully deterministic either, since the retry path benefits
from a genuinely different attempt.

### The degradation path

If the SEO call fails, `attach_seo` falls back to deriving metadata from the
clip's own hook sentence and marks `generated: False`.

**This is graceful degradation, and this project also shows its failure mode.**
When the LLM was unavailable during a real run, the fallback used a *hallucinated
Korean transcript line* as the title — which then became the filename on disk.
Degrading gracefully means the pipeline survives; it does not mean the output is
good. Anything downstream that treats fallback output as equivalent to real
output will propagate the degradation.

---

## 5. AI/ML: computer vision

**Files:** `shorts_generator/local/gaming_layout.py`, `clipper.py`, `speaker.py`, `shorts_generator/faces.py`, `shorts_generator/accel.py`, `shorts_generator/vision.py`

**Haar cascade classifiers** (`cv2.CascadeClassifier` with
`haarcascade_frontalface_default.xml`). This is *classical* CV, not deep
learning, and the distinction is worth being able to draw:

- **Haar features** — sums of pixel intensities in adjacent rectangles, capturing
  edge and line patterns. Computed in constant time using an **integral image**
  (a summed-area table, so any rectangle sum is 4 lookups).
- **AdaBoost** — an ensemble of thousands of these weak classifiers, each barely
  better than chance, combined into a strong one.
- **Cascade** — the classifiers are ordered into stages; a window failing any
  stage is rejected immediately. Since most of an image is not a face, most
  windows die in stage 1. That is where the speed comes from.

**Why Haar was first, and why YuNet replaced it:** Haar runs fast on CPU and
ships as a small XML file inside OpenCV — the right call when the task was
"find the approximate face box in a webcam overlay". It stopped being the
right call once the cost of its misses showed up: a twenty-frame vote to stay
on the streamer, a second cascade for profiles, and faces lost to a turned
head. **YuNet** is a small convolutional network — about 230 KB of ONNX weights
— that OpenCV runs natively, with no deep-learning framework in the bundle. It
is trained on faces at angles and in poor light, returns a confidence per
face, and runs at ~12 ms a frame on a laptop CPU. The deployment cost that once
justified Haar turned out to be one small file. Haar stays as the fallback, so
a missing model degrades detection rather than breaking it.

### Trusting a test over a name

A GPU video encoder is only worth using if it works *on this machine*, and
nothing the system says is proof. ffmpeg lists the encoders it was *built*
with, not the hardware present — this laptop's list includes AMD's encoder with
no AMD GPU in it. CTranslate2 counts an NVIDIA GPU whether or not the CUDA
libraries it needs are installed. Both are capability claims, and both were
wrong often enough to cause real failures.

So `accel.py` treats them as hypotheses to test: a one-second encode per listed
encoder, and a `ctypes` load of each CUDA library, before anything is chosen.
And because a test can pass and the real thing still fail later (a session
limit, a driver fault), the chosen encoder is also allowed to fail at run time,
once, before the clip is redone on the CPU. That is the general shape of
**capability detection**: probe with the real operation, cache the answer, and
keep a fallback for when the probe was not the whole story.

**Sampling:** the face is located from several frames, not one, and the results
are aggregated (`from 14/20 samples` in the logs). One frame can catch a blink, a
turn, or a transition; sampling is cheap variance reduction.

### Consensus instead of "the biggest one"

A face detector answers "where are the faces", not "which one is the
streamer". Taking the largest face in the webcam's corner locked onto a baby's
photo inside a game. The fix is a vote: across ~20 frames spread over eight
minutes, each detection counts how many others sit within one face-width of
it, and the best-supported cluster wins (`_recurring_face`). This is the same
idea as RANSAC or a mode estimate — the true answer is the one most
observations agree on, and an outlier that shows up once cannot outvote it
however large it is.

### Temporal statistics: telling an overlay from a game

In any single frame, the webcam overlay's border is just an edge among
thousands. Across many frames it is special in two ways, and the locator uses
both:

- **Persistence.** The 20th percentile of the gradient magnitude at each pixel,
  across all samples, is high only where an edge exists in ~80% of them. A
  percentile rather than the mean, because the mean is dragged up by one frame
  with a strong edge in it.
- **Change on one side only.** The per-pixel standard deviation over the
  samples is high where the picture keeps changing (the game) and low where it
  does not (the streamer's room). The overlay border is where a persistent edge
  has high change outside and low change inside. A door frame behind the
  streamer is persistent too, but still on both sides, so it scores nothing.

Neither needs a model: it is two reductions over a stack of frames, which is
why it runs in about five seconds per clip.

### Planning a camera path, not chasing a detection

A crop that follows each new detection inherits the detector's noise as camera
shake. The face-following renderer instead treats the detections as a noisy
signal and plans the whole path first — the offline version of what a camera
operator does:

- **Median filter** — removes single-sample spikes (a false positive) without
  delaying real moves, which a moving average would smear.
- **Dead zone with hysteresis** — the window only moves when the face leaves
  the middle 24% of it, so a head nodding in place produces no motion at all.
  On its own that leaves a **steady-state error**: a face that comes to rest
  just inside the zone stays off-centre for good. So there is a second, slower
  rule: an offset that holds to the same side for 1.5 seconds is corrected.
  Noise changes sides and a real offset doesn't, which is how the two are told
  apart. It does the job the integral term does in a PID controller.
- **Zero-phase Gaussian smoothing** — convolving the whole path forward *and*
  centred, possible because the path is known in advance. An online filter
  (like the old exponential blend) always lags behind the face; a centred one
  starts easing *before* the move, which is what makes a pan look intentional.
- **Segmenting at cuts** — smoothing across a hard cut in the source would pan
  through it. Each stretch between cuts is smoothed on its own.

Measured on the same clip: direction reversals fell from 50 to 4.

### Storing an edit as intent, not pixels

The frame editor stores where the window was put as a **fraction of its
travel**, not as a pixel offset. The same clip can be rendered at 480p today,
at 1440p when a better download arrives, and in a different output size after a
settings change, and "flush left" has to stay flush left through all of them.
Pixels are derived at render time from the geometry of *that* render. It is the
same idea as normalised device coordinates in graphics, or storing a crop as a
percentage in a photo editor.

The other half is **non-destructive editing**. Nothing edits the rendered mp4.
Every change (a trim, a caption fix, a frame) is a parameter stored on the
clip, and the clip is rendered again from the original download with all of
them applied. That is why the edits compose: a trim after a reframe keeps the
frame, because the trim's render reads the same stored parameters. The rendered
file is a cache of (source, span, parameters), never the thing being edited.
The cost is that the source has to still be on disk, which is why every edit
route refuses clearly when it is gone.

### Active speaker detection, and evaluating without labels

With two people in a wide shot, *which* face to follow is a classification
problem: who is speaking, per moment. The research version of this is
audio-visual — networks like SyncNet and TalkNet learn whether a mouth matches
the sound. `local/speaker.py` does a cheap visual-only version: the speaker's
mouth moves frame to frame and the listener's mostly does not. Three ideas do
the work:

- **Registration before differencing.** Subtracting two frames measures every
  kind of motion, and a nodding listener moves more than a still talker's lips.
  Aligning the two mouth patches by **phase correlation** (the shift that
  maximises their cross-power spectrum) cancels translation, so what remains
  is the mouth changing shape.
- **Normalisation can destroy the signal.** Dividing each person's activity by
  their own median looks like good hygiene — faces differ in size, beard,
  lighting. Inside a 30-second clip where one person talks throughout, it
  makes both people's normalised activity hover around 1, and the classifier
  guesses. The patches are already z-scored per frame, which handles lighting;
  the per-person step was pure harm. **Test a normalisation in the regime it
  will run in**, not on the longest file you have.
- **Decisions are not measurements.** A per-sample argmax flickers. A centred
  window, a switching margin (hysteresis) and a minimum run length turn a
  noisy score into an edit — the same shape as the camera path above.

The harder problem was **knowing whether it worked**. There were no labels,
so they were manufactured, and each source failed differently:

| Ground truth | What went wrong |
|---|---|
| Pitch (man low, woman high) | Her voice sat at 130–160 Hz, overlapping his; autocorrelation also made octave errors |
| Two-cluster MFCC k-means | Clean on one episode (checked against the editor's singles: 88%), wrong on the other — it called long stretches of him "her" |
| Hand labels from frames | Slow, but the only one that survived inspection |

Every automatic label was checked against something independent before it
was trusted, and one failed that check. Had the algorithm been tuned against
it, it would have been tuned towards a worse answer: the voice labels scored
it at 65% on that episode, the hand labels at 96%.

### Abstaining: when "no answer" beats a guess

A classifier that must always answer will answer badly on inputs that fit no
class. The reaction library (`reactions.py`) matches a clip's words against
each mood folder and, when nothing scores, puts **nothing** in, instead of the
"least bad" file. That is a **reject option**: the cost of a wrong meme (a
joke on a sad moment reads as a glitch, or as mockery) is higher than the cost
of a clip without one, so the decision rule includes "decline". The same idea
runs through the app: the views loop refuses to tune the ranking until a
pattern clears chance, and a webcam search that finds no stable face falls
back to a plain crop. Abstaining is cheap here because a person can always add
one by hand afterwards, and that is the general condition for it: abstain when
a human downstream can fill the gap more cheaply than they can undo a wrong
answer.

### Turning "make it look like that" into parameters

"Copy this example" could have been built as a new kind of edit. It is instead
an **inverse problem** solved into the parameter space the app already has
(`style_match.py`): measure what can be measured without a model (length, cut
rate from ffmpeg's scene-change score, speaking rate and silence from word
timestamps), and ask a vision model only for what needs eyes (caption style,
font, colour, position, size), with the prompt listing **every legal value**
so the answer is a choice, not a description. Anything outside the list is
dropped (`read_look`). The output is a handful of switch positions shown on the
same controls a person would use, so it is inspectable and correctable, and
when no model can see, the measured half still works. Constraining a model to
an enumerated output space is the same move as structured output for ranking.

### Vision-language models, and why confidence is not evidence

`vision.py` sends frames to a multimodal LLM — a model whose input can be
images as well as text — and asks what the clip is. It is good at this, and
wrong in one predictable way: a game that looks like other games gets named
anyway, with full confidence. Model-reported confidence is not calibrated, so
the code does not use it. It asks for the *evidence* instead (`named_by`: text
on screen, speech, the listing, unmistakable) and demotes any name without a
confirming kind to a guess. That turns a probability the system cannot trust
into a category it can check — the same move as asking a witness what they saw
rather than how sure they are.

### Choosing features that survive a nuisance variable

`visual.py` measures whether a clip opens black, and the obvious feature —
mean brightness — failed on the first real footage. A dark room with a bright
webcam box and a black death screen with white text both average about 10 out
of 255: a small very bright region and a large very dark one cancel out in a
mean. The webcam overlay is a *nuisance variable*: present in every frame of a
stream, unrelated to the question, and big enough to move the statistic.

The fix is a different statistic, not a tuned threshold: the **share of pixels
above a level** ("how much of the frame is lit at all"). That is robust to a
small bright region by construction. The readings separate cleanly — 0.02–0.03
for a room where only the webcam shows, 0.08–0.13 for a dim but readable scene,
0.35 and up for a lit one. The general move: when a feature is fooled, ask
which *property of the distribution* the question is about (its mean, its
spread, a quantile, a mass above a level) before reaching for a better cut-off.

A second trap sat underneath: video stored in TV range has black at 16, not 0,
and the grey conversion silently rescales it. Know what range your numbers are
in before you threshold them.

Motion is handled the other way round: it is **ranked within the video**, not
compared to a constant, because a walking sim and a shooter move by very
different amounts. The same idea as normalising audio against the video's own
distribution ([§5a](#normalising-against-the-signals-own-distribution)): compare
like with like.

### A model as a judge, and why it is kept on a short leash

`judge.py` shows the best candidates to a vision-language model and asks it to
play the first audience a new Short meets: would a stranger stop, can they see
the payoff, does it stand alone. This is **LLM-as-a-judge**, the same pattern
used to grade model outputs, applied to a ranking.

A judge with a narrow view is a noisy judge. It sees four stills; the ranker
read the whole transcript around the moment. The first version gave it a free
verdict and 45% of the rank, and on a real stream it cut the one clip that had
already reached 1,500 viewers — a story twist, which four stills cannot show
landing. Two changes fixed that, and they generalise:

- **Constrain the verdict to what the evidence can prove.** `cut` is only
  allowed for a disqualifier visible in the frames (black, a loading screen, a
  menu, nothing happening). "I did not find it exciting" is not something four
  frames can establish, so it is not a reason the judge may give.
- **Blend, don't gate, and weight by how much the judge can see.** Its answer is
  35% of the rank, and how its three scores combine depends on the kind of video
  — on a podcast, where the picture barely matters, "is the payoff visible"
  counts for almost nothing.

This is the same principle as ensembling in ML: a second model with *different
information* (pixels instead of words) adds signal even when it is individually
weaker, as long as its vote is sized to its reliability. And the ranker was made
to state a checkable claim for it — `on_screen`, what should be visible at the
payoff — which turns "does this look good?" into "is this claim true?", a much
easier question.

---

### Saliency from motion: where, not how much

"Zoom in on the action" sounds like a detection problem, but there is no model
for "action" across every game. What there is, is a cheap proxy every video
codec already exploits: **frame differencing**. Subtract one frame from the
last and what's left is what changed. The naive score, *total* change, is
wrong in exactly the cases that matter. A camera pan or a cut changes every
pixel, so it beats any fight. What separates action from those is
**concentration**: the share of all change that sits in one small region.
`action.py` scores each moment by the busiest 2×2 block of a 5×8 grid over the
total, which is near 0.1 for change spread evenly and near 1 for a burst in
one place.

Two lessons came from testing it. First, **normalise against the right
population**: strength was first measured against the clip's 90th percentile
of change, and one flash, a hundred times bigger than anything else, made the
real burst look like nothing. Measuring only against the *concentrated*
moments fixed it. Second, **a prior beats a cleverer detector**: on first-person
footage the most concentrated motion is the player's own hands and gun, which
never leave the bottom of the frame. Masking that band, and the HUD at the top,
and pulling the aim toward the centre, where the crosshair sits, did more than
any change to the scoring would have. It is still a proxy, and the app says
so: the zooms are gentle (1.25×) and editable, because a confident wrong zoom
is worse than none.

## 5a. AI/ML: audio signal processing and feature fusion

**Files:** `shorts_generator/signals.py`, `chat.py`, `boundaries.py`

The ranking model reads a transcript. A transcript is a lossy projection of the
thing you actually care about: it keeps the words and throws away the volume,
the timing, and the silence. Two moments can be identical on the page and
opposite in the room. So a second, cheaper modality is measured directly.

### The envelope: from a waveform to 60,000 numbers

Audio at 48 kHz stereo is far more information than a hook detector needs. What
is wanted is an **amplitude envelope** — how loud, over time — so the signal is
reduced hard before anything looks at it:

1. **Downmix and downsample** to mono 16-bit at 4 kHz. Loudness is a
   low-frequency-of-change property; the Nyquist limit this violates for
   *listening* is irrelevant for *measuring energy*.
2. **Frame** into 0.25s windows and take the **RMS** of each —
   `sqrt(mean(x²))`, the standard energy measure, rather than a peak, because a
   single sample spike is not loudness.
3. **Stream it.** A four-hour VOD is gigabytes of PCM even at 4 kHz. Reading it
   through a pipe in blocks and keeping only the per-window result means memory
   stays flat regardless of source length — the array that survives is one
   float per quarter second.

### Normalising against the signal's own distribution

Comparing raw RMS between videos is meaningless — microphones, mixes and
mastering differ. Comparing against the video's **own** distribution is not.
The naive choice is min/max scaling, and it is wrong here: one clipped frame
sets the maximum and compresses every real moment into a narrow band at the
bottom. **Percentile anchors** (p50 for the "quiet" threshold, p95 for the
spike scale) are robust to exactly that outlier.

This is the same reasoning behind robust statistics elsewhere in the project —
the webcam rectangle is a **median** of several detections, not a mean, so one
bad frame cannot drag the framing off.

### Weighted feature fusion, and the missing-feature problem

Signals, each normalised to 0–1, combined by fixed weights into one score.
One of them (facial reaction) is never measured here, and another (live-chat
velocity) exists only on a stream that kept a busy chat replay. The interesting
question is what to do about a feature that is sometimes missing.

- **Scoring them zero is wrong.** It silently lowers the ceiling: the best clip
  in a video with no chat log could never score above 80, so scores stop being
  comparable across videos — which is the one thing a score has to be.
- **Redistributing their weight** across the available signals keeps the scale
  intact. An 80 means the same thing either way.

But redistribution has a failure mode of its own, and it is worth being able to
name: **it preserves the range while inflating the confidence.** With no audio,
the entire score collapses onto one keyword list, and a clip containing the
words *"no way"* scores a flat 100 — outranking everything the model actually
understood. So a second term is needed:

```python
coverage = measured_weight / obtainable_weight     # 1.0 with audio, 0.385 without
share    = SIGNAL_WEIGHT * coverage
blended  = (1 - share) * model_score + share * measured_score
```

Redistribution fixes the *scale*; coverage fixes the *authority*. Evidence you
could not gather should move your conclusion less, not differently.

### Hard constraints are not features

Dialogue density in the opening two seconds is deliberately **not** in the
weighted sum. It is a disqualifier: below the floor, the blend is scaled down by
up to 35%. A weighted average lets a strong signal buy off a fatal one — a very
loud clip could out-vote the fact that its first two seconds are silence. Some
conditions are not tradeable, and modelling them as weights says the opposite.

The mirror of that: zero words counted when there is *no transcript* means "we
did not look", not "there is silence". A missing measurement and a measurement
of zero must never share a representation.

### A crowd as a noisy label

Every other signal is a proxy for *"would people react to this?"*. A stream's
live chat is not a proxy. It is people reacting, timestamped. In ML terms it is
**weak supervision**: a label that is noisy, delayed and biased, but real, and
much cheaper than anything you could collect yourself. `chat.py` is mostly
about the three ways it is wrong:

- **Noisy.** A flood of *hi* when the stream starts, *bye* at the end and
  *just subbed* after a shout-out looks exactly like a reaction on a rate
  chart. So messages are **weighted by content** before they are counted:
  shouting and *no way* count 1, conversation 0.4, greetings 0. On the test
  stream, without that filter the biggest "moment" was the opening hello wave.
  Content filtering has a limit, though. On a real rage-game stream, three of
  the six biggest bursts were **answers to the streamer**: *"everybody say
  hi"*, *"type P in the chat"*. A requested flood is a real reaction, just not
  to anything on screen: the label is confounded by the thing being measured.
  The fix uses the *other* modality: the transcript says when the streamer
  asked, and the chat for the next 15 seconds is set aside. That is the same
  move as removing a known confounder before reading a correlation.
- **Non-stationary.** A chat's rate drifts across a stream, so a global
  threshold would call every busy stretch a spike. The rate is divided by a
  **rolling median over the surrounding ten minutes**. That is a local
  baseline, the same idea as detrending a time series before looking for
  anomalies, and the median makes it robust to the very spikes it is looking
  for.
- **Delayed.** The stream reaches viewers late and typing takes time, so the
  label lands 2–12 seconds *after* the event. A span is scored on the chat
  during it *and* the 12 seconds after. The model is told the same thing in
  plain words, so it knows the moment is just before the marker.

The label is used twice, and the two uses are different kinds of thing. As a
**feature**, it is one more weighted signal in the blend. As a **retrieval
hint**, its peaks are written into the transcript the model reads, and that
changes *which candidates exist at all*. A reaction to something nobody said
out loud was invisible to a ranker that reads text. No reweighting of the
candidates afterwards could recover a moment that was never proposed. Adding
the crowd to the prompt is what fixes recall; adding it to the score only
changes precision.

And there is a floor. Under 150 messages, or 3 a minute, the "label" is three
people, and the honest move is to treat it as missing: redistribute, as above,
rather than score a spike made of noise.

### Learning from a handful of numbers

Once Shorts are posted, every clip is a labelled example: the features it was
ranked on, and the views it got. The temptation is to fit a model. With a few
dozen examples, that would fit noise, and a ranking tuned to noise is worse
than one that was never tuned. `performance.py` is built around the small-data
problem instead:

- **Rank statistics.** Views are heavy-tailed. One Short at 1,200 views next to
  twenty at 5 makes Pearson's correlation a statement about that one Short.
  **Spearman's ρ** correlates the ranks, so every clip gets one vote.
- **A test against chance.** With 12 features and 20 clips, some feature will
  correlate at 0.4 by accident. A **permutation test** answers "how often does
  shuffling the views across clips produce a correlation this strong?"
  directly, with no assumption about the distribution. Below 5% it's reported
  as real; everything else is listed, honestly, as no clear link.
- **Censoring by age.** A Short published yesterday hasn't had its views yet.
  Counting it would read as "recent clips are bad". Clips under two days old
  are left out and counted as waiting.
- **Shrinkage.** Even a real finding from 12 clips is a noisy estimate. The
  weight moves by `ρ · n/(n+20)`, which is a Bayesian-flavoured pull toward the
  prior, and is capped at 40%. Twelve clips nudge the weight, a hundred move it
  most of the way, and nothing ever flips it.
- **Confounding.** The strongest real finding, model-written titles getting 10×
  the views, could have been time: the older Shorts, from a better period, had
  good titles. Re-running the test inside a single week's uploads still gave
  20 views against 3.5 at p = 0.008. Checking a finding within a slice where
  the suspected confounder is held fixed is the cheapest control there is.

The result on the real channel was that nothing in the ranking moved. That is
the design working: it will change the ranking when the channel's own numbers
say to, and not before.

### Post-hoc enforcement over prompt compliance

The clearest lesson in this part of the system is about the division of labour
between a model and the code around it.

Asked for 30-second clips, an LLM returns 19s, 24s, 47s. This is not
disobedience — it is being asked to do arithmetic over timestamps it half
remembers while simultaneously holding a JSON schema and making an editorial
judgement. Adding *"this is a HARD requirement"* to the prompt buys a little
compliance and no guarantee.

The fix is to split the request by what each side is actually good at:

| Asked of the model | Enforced in code |
|---|---|
| *Which* moment is worth clipping | How long the clip runs |
| *Which line* it should open on | Where that line is in the timeline |
| Why it works, and how to title it | That it does not cut mid-sentence |

The second column is deterministic, testable, and free. The first is the part
only a model can do. Notice too that the model's own answer is used to derive
the timing — `first_line` is quoted accurately even when the timestamp beside it
is wrong, so the code searches the transcript for the line rather than trusting
the number. **Take the part of an answer a model is reliable at, and compute the
rest.**

---

## 5b. Media: word timing, captions and the edit

**Files:** `shorts_generator/words.py`, `captions.py`, `autoedit.py`,
`hinglish.py`

### Beam search, and when it is worth paying for

Whisper decodes text one token at a time. **Greedy** decoding (beam 1) keeps
the single likeliest token at each step; **beam search** (beam 5) keeps the
five likeliest partial transcripts and picks the best complete one, which
recovers when the locally likeliest word leads somewhere worse. It costs
roughly beam-width times the decoder work. On a GPU that work is parallel and
nearly free, so it stays at 5; on a CPU it doubled the time and, on a measured
three-minute clip, changed no word, so it is 1 (`config.whisper_beam`). The
general point: an accuracy knob's price depends on the hardware, so its
default should too.

The same reasoning picks the **model** per job: `small` by default (on a GPU
it is faster than `base`, which spends its time re-decoding where it is
unsure), and for captions in a language other than English a much larger one
on a GPU, because small multilingual models are weakest exactly there. And the
caption pass is told the language the whole video was heard in, instead of
re-detecting from a few seconds of one clip: a prior from more evidence beats
a fresh guess from less.

### Word-level timestamps, and choosing what to run them over

Whisper decodes text in 30-second windows; **word timestamps** come from a
second step, aligning the decoder's cross-attention to the audio frames
(faster-whisper's `word_timestamps=True`). They cost extra decoding work, so
where to pay for them is a design choice. Over a four-hour source they would
be paid for hours nobody clips. Over each finished clip they are seconds each,
and they come out **on the clip's own timeline**, which is the one captions
need. A trimmed or re-cut clip is simply listened to again; nothing has to be
mapped back from the source.

The model is loaded once per batch and released afterwards: loading is most of
the cost of a 30-second transcription, and a few hundred MB of weights should
not sit in memory between runs.

### Captions as a declarative format, not pixels

The captions are not drawn frame by frame in Python. They are written as an
**ASS script**, a subtitle format with styles and inline override tags, and
drawn by **libass** inside ffmpeg's `subtitles` filter. The "karaoke" look is
one event per word: the whole line is on screen, and in each event a different
word is recoloured and scaled with `\t(...)` transforms, which libass
animates itself. Declaring *what* should appear and letting a renderer built
for it decide *how* is the same division of labour as SQL over hand-written
loops. It also means the fonts have to ship with the app, or the same script
renders differently on every machine.

### Bidirectional text, and where it is applied

Arabic and Hebrew are written right to left, and a line can mix them with
left-to-right words and numbers. The **Unicode bidirectional algorithm** turns
the order the text is *stored* in (logical order) into the order it is *drawn*
in (visual order): runs of RTL letters are reversed, numbers and Latin words
inside them keep their own direction. The catch is the unit it runs over. A
renderer applies it to a paragraph, and libass, as ffmpeg drives it, treats each
styled run of text as its own unit and then places the runs left to right. The
karaoke captions make every lit word its own run, so each word was drawn
correctly and the words were in the wrong order. The fix does the paragraph-level
step itself: decide the line's direction from its letters, then emit the words
already in visual order, keeping a left-to-right stretch ("GTA 6") intact inside
it. The general lesson: know which layer applies an algorithm, and over what
unit, before trusting it to.

### Measure the renderer, not the file

Swapping a caption style's font has to keep the line the same width, or a
two-word line in a wide font runs off the screen. The obvious way is to read
each font's letter widths from its file and scale by the ratio. That was tried
first, and Bungee came out at two thirds the size of everything else. The
reason is that **libass does not size text by the em**, the unit the font file
measures in. It sizes it by the font's *line height* (ascender plus descender),
and Bungee declares a line height far taller than its letters. The file was
telling the truth about a unit the renderer does not use.

So the numbers in `captions.FONTS` are **measured from libass itself**: each
font is burned onto a black frame at a known size, and the lit pixels give the
real line width and capital height. A swap then scales to match the style's
line width, capped so a condensed font never stands more than 30% taller than
the style's own capitals (`captions.fit`). The same measurement gives the CSS
size that matches, so the browser preview, which *does* size by the em, draws
what the render will. The general lesson: when two systems interpret the same
number differently, calibrate against the one that produces the output, not
the one that stores the input.

### Silence detection with a relative threshold

"Is this pause silent?" has no absolute answer: a podcast's silence is room
tone, a stream's silence may be a game at full volume. So the threshold is
**relative to the clip's own speech**: the median loudness of the words, times
0.3. A gap is dead air only if nothing in it rises above that. Two refinements
make it correct rather than approximate:

- **Window edges.** The envelope has 0.25s windows, so the window a pause
  starts in still contains the end of the previous word. The check starts one
  full window in from each edge, or it would hear the word and never cut.
- **Protected spans.** The three seconds before the clip's loudest moment are
  never cut, however quiet. That quiet is the build-up the ranker's
  *silence-to-peak* feature rewarded; a later stage must not delete what an
  earlier stage valued.

### Piecewise time remapping

Cutting pauses turns one timeline into another. The kept spans are an ordered
list of intervals (the **complement** of the merged cuts), and a time `t` maps
to `offset(i) + (t − start(i))` for the span `i` holding it, or to the start of
the next kept span if `t` fell inside a cut. That one function moves every word,
the cold open's peak, and every zoom window. A word whose remapped length is
zero was cut, so a filler word disappears from the captions for free.

### A filter graph is a DAG

ffmpeg's `-filter_complex` is a **directed acyclic graph** of filters with
named pads: `split` fans a stream out, `trim`/`concat` cut and rejoin it,
`overlay` merges two streams, and each pad can be consumed exactly once. The
whole edit (cuts, zooms, B-roll, emoji, logo, captions) is compiled into one
graph, so the clip is decoded and encoded once rather than once per effect,
which matters both for speed and for generation loss. The zoom is a fixed-size
`scale`+`crop` copy laid over the frame with `enable='between(t,a,b)'`, rather
than a scale that changes size mid-stream, because a graph whose frame size
changes mid-stream has to reconfigure every filter downstream of it.

### Ducking: one signal controlling another's gain

Music under speech is the oldest trick in broadcast: the music drops while
someone talks and comes back in the gaps. That is **sidechain compression**.
A compressor normally turns a signal down when *it* gets loud; a sidechain
compressor turns it down when a *different* signal (the key) gets loud. In
`sound.py` the music is the signal and the clip's own audio is the key.

Two parameters carry the design. **Attack and release** are asymmetric (20 ms
down, 500 ms back up), so the duck is instant but the return is slow and does
not "pump" between words. **Threshold and ratio** decide how hard it ducks, and
the first setting was tuned for a podcast: it measured 8 to 19 dB of extra
cut on a game stream, because the game is never quiet, so the key never
releases and the music sat inaudible under the whole clip. The fix was a gentler
ratio, which is the general lesson: a control loop tuned on one kind of input
can sit permanently saturated on another.

Before any of that, every track goes through **loudness normalisation**
(`loudnorm`, EBU R128) to -16 LUFS. LUFS measures *perceived* loudness, weighted
the way hearing is, rather than peak amplitude. Without it "medium" would mean
a different thing for a quiet acoustic track and a brickwalled one.

### Mid/side: separating by position when you can't by source

A tester's players were too quiet under the game. The real fix is source
separation, a neural model that splits a mix into voice and everything else,
and it is heavy enough that it isn't shipped. What is cheap is the old
mastering trick of **mid/side** processing. Any stereo pair can be rewritten
as M = (L+R)/2, what both channels share, and S = (L-R)/2, where they differ.
A microphone is mixed to the centre, so it lives almost entirely in M; game
sound is mixed wide, so a lot of it lives in S. Turning S down lowers the game
more than the voice, using nothing but a 2×2 matrix (`pan=stereo|c0=a*c0+b*c1|…`).

It is a separation by *where* a sound sits, not *what* it is, so its limits are
exactly that: anything the game puts in the centre (dialogue, a centred music
bed) is treated as voice, and a mono recording has no S at all. That is why
`voice_filter()` pairs it with two things that don't depend on stereo: a gentle
EQ lift where speech is understood, and a gain that rides up only while the
word timings say someone is talking. The gain is a per-frame expression with
short linear ramps at each edge, which is the difference between a fader and a
switch: a 7 dB step at a word boundary is a click, the same 7 dB over 150ms is
not heard as a change at all.

### Sequence alignment for corrected text

Fixing a misheard name is a **diff** problem. The heard words and the typed
words are two sequences; `difflib.SequenceMatcher` (Ratcliff/Obershelp, the
longest-matching-block recursion) finds what is unchanged. Unchanged words keep
their exact timing; a replaced stretch spreads its new words evenly over the
time the old ones took; an insertion takes the gap between its neighbours.
The cuts are still planned from what was *heard*, because the audio did not
change, only the text on screen.

### Transliteration is not translation

Writing Hindi captions in Hinglish changes the **script**, not the language:
*"क्या"* becomes *"kya"*, not *"what"*. That is **transliteration**, and doing
it word for word is what keeps it cheap here. Each word maps to exactly one
word, so the list keeps its length and every timestamp still points at the
right sound. A translation would reorder and merge words and break the
alignment that captions and cuts depend on.

The interesting part of rule-based Hindi transliteration is **schwa
deletion**. Every Devanagari consonant carries an unwritten "a" (क is *ka*),
and speech drops many of them: करना is *karna*, not *karana*. The rule used
is the standard one from the linguistics literature: drop the final schwa,
and drop a medial one between a vowel and a consonant that has a vowel of its
own, working right to left so that deleting one schwa protects its
neighbour (समझना is *samajhna*, not *samjhna*). It is a heuristic with known
exceptions, which is why the rules are the fallback.

Best is never to need it: Hindi clips are heard by a Whisper fine-tuned to
write Hinglish itself, which hears "unlock" as a word instead of spelling out
its sound. Transliteration is what happens when that model is not available,
and there the LLM comes first, because the hard case is not phonetics but
**code-switching**. A Hinglish speaker drops English words into Hindi
sentences, and the recogniser spells them phonetically in Devanagari: गेम.
Rules turn that into *gem*. Knowing it is the English word *game* needs a
model of both languages, which an LLM has and a lookup table only has for
the words someone thought to list. The LLM's answer is checked against the
same one-for-one contract (same count, no Devanagari left) and anything that
fails it falls back to the rules, word by word. The same pattern runs
through the project: the strong model when it is there, a deterministic floor
when it is not.

---

## 6. CS: concurrency and the job model

**File:** `webapp/jobs.py`

### Producer–consumer with a single worker

A `queue.Queue` of job ids and **one** daemon `threading.Thread` draining it.

Interviewers will ask why not a pool. The answer: **the work is CPU- and
IO-saturating already.** Whisper saturates the CPU (or GPU); ffmpeg saturates
the CPU. Two concurrent jobs would contend for the same resource and both finish
later — no throughput gain, worse latency, and much harder progress reporting.
Serial execution is the right call for this workload.

### Fan-out with ordered reassembly

Ranking a long video is a dozen independent LLM requests. Sending them three at
a time (`highlights.py`, a `ThreadPoolExecutor`) cuts the wall time by about
three without changing the answer, because the results are written into a
slot per chunk index and stitched back **in order** once all are in, so the
output is identical to the sequential version. The number is a deliberate
cap, not "as many as possible": three stays inside every free tier's
per-minute allowance, and on Ollama, where the "server" is this machine's own
GPU, it is one, because concurrent requests to one GPU just share it.

Since v1.36.0 the judge and the vision pass fan out the same way
(`parallel.in_parallel`): their batches of frames are just as independent.
The title writer does not, on purpose. It writes every title in one request
so that no two open alike, and splitting it would change the answer, which is
the one thing a speed-up here is not allowed to do.

Parallelism changes the failure code too. Two threads that hit the same spent
quota at the same moment must switch provider **once**. So the switch is
idempotent on its input: `_next_provider(why, failed)` names the provider that
failed, and under a lock does nothing if the current provider has already
moved past it. That is a compare-and-swap in spirit: act only if the state is
still what you saw.

### Pipelining, and proving the shortcut is exact

Fan-out runs copies of one stage side by side. Pipelining overlaps
*different* stages: the next one starts on what it needs before the previous
one has finished. Download and transcription used to queue, but
transcription needs only the sound, which is about 4% of the bytes. So since
v1.36.0 the sound is fetched first and transcribed while the video downloads.
On a 105-minute video that hides 11.5 minutes of download behind 9 of
transcription.

The catch is that the transcript is now made from a different file than the
one the clips are cut from. "Probably the same audio" is not good enough when
the promise is that the clips do not change, so the substitution is
*checked*, not assumed. When the video arrives, `same_sound()` hashes every
sample transcription would read from each file, read exactly the way it
reads them, and compares the hashes. Spot-checking a few windows was tried
first and was wrong both ways: it passed files whose seeks differ and failed
ones that, read the way transcription reads them, are identical. A match means Whisper was given exactly the input it
would have read from the video. A mismatch falls back to the slow,
known-correct path. It is the same idea as a cache with validation: use the
cheap result only when its input can be shown to equal the expensive one's.

What that does *not* buy is a byte-identical transcript, and testing it
showed why. On a GPU, faster-whisper does not repeat itself: the same 30
minutes of the same file, transcribed twice, came back as 373 segments and
then 369, with most of the wording slightly different (floating-point sums
on a GPU run in no fixed order, and beam search amplifies the last digit
into a different word). So "identical output" was never a promise the old
path kept either. The right claim, and the one tested, is identical
*input*: every sample Whisper reads from the sound alone equals what it
would have read from the video.

### Daemon threads

`daemon=True` means the thread does not keep the process alive at exit. Correct
for a desktop app: closing the window should close the app, not block on a
half-finished render.

It is not the whole story, though. A daemon thread can start threads that are
*not* daemons, and Python waits for those. yt-dlp downloads a stream's
fragments on a `ThreadPoolExecutor`, whose workers are joined at shutdown and
finish every fragment they were handed first. Until v1.35.2, closing the
window mid-download left a process with no window downloading the rest of the
stream, still holding the single-instance lock, so every relaunch said
"already running" and showed nothing. Now the window closing calls `_quit()`
in `desktop.py`: kill the child processes (`proc.cancel()`), flush the log,
then `os._exit()`, which ends the process without waiting on anyone.

### The GIL, and why it does not bite

Python's **Global Interpreter Lock** allows one thread to execute bytecode at a
time, which normally makes threads useless for CPU-bound work. It is not a
problem here because the heavy work happens *outside* the interpreter:
CTranslate2 is C++, ffmpeg is a subprocess, OpenCV is C++. Each releases the GIL
while working. **Threads are fine when the CPU-bound work is not in Python.**

### asyncio and thread offloading

FastAPI handlers are `async`. An async function that blocks stalls the **entire
event loop** — every other request included. So blocking calls are pushed to a
thread pool with `await asyncio.to_thread(...)`.

Know the distinction cold: **`async` is for IO concurrency on one thread;
threads are for not blocking that thread.** They solve different problems and
this codebase uses both.

The catch: `to_thread` uses one shared pool of a few threads, and offloading
moves the block rather than removing it. v1.27.1 fixed a freeze where a slow
model call was started again on every retry and every click until it held
every thread in the pool. Then even instant work had nowhere to run. The fix
has two parts. **Deduplicate in-flight work:** a second request for the same
prompt awaits the future already running. **Isolate slow work:** model reads
get their own small pool, so they can't starve anything else.

**Responses can arrive out of order.** Two requests sent a second apart can
come back in either order, because the first may wait on a model read the
second finds cached. The page used to draw whichever answer came back last.
In v1.39.1 a late answer to an older caption click put that older choice back
on screen. The fix is a **request sequence number**: every preview request
takes the next number, and an answer is drawn only if its number is still the
newest. That's the same idea as the version counter below, applied on the
client side.

### Progress without shared-memory bugs

The worker thread mutates job state under a `threading.Lock`, and every mutation
bumps a `_version` integer. The SSE endpoint polls that version and only emits
when it changes. A **monotonic version counter** is a cheap, correct way to say
"something changed" without diffing state or racing on it.

---

## 7. CS: the web layer

**File:** `webapp/server.py`

### Why a local web server in a desktop app

The UI is HTML/CSS/JS in a native webview (`pywebview`), talking to `127.0.0.1`.
You get browser rendering and devtools without shipping Electron. The tradeoffs
— a bound port, a same-origin story, needing single-instance locking — are the
cost. The same-origin story bit in v1.32.0: `localStorage` is keyed by origin,
port included, so a random port per launch (and pywebview's default private mode)
silently wiped every saved setting. The fix is a steady port and a persistent
webview profile.

### Server-Sent Events (SSE)

`/api/jobs/{id}/stream` returns `text/event-stream`; the client uses
`EventSource`.

Be able to justify it over the alternatives:

| | polling | **SSE** | WebSocket |
|---|---|---|---|
| direction | client pulls | **server → client** | bidirectional |
| complexity | trivial | **low** | higher |
| reconnect | manual | **automatic** | manual |
| fits progress updates | wastefully | **exactly** | overkill |

Progress is strictly one-directional, so SSE is the right size of tool.

**"Automatic" reconnect is only automatic if you leave it alone.** The server
ends the stream when a job finishes, and to `EventSource` a finished stream and
a dropped connection look the same: both fire `onerror`. So the page closes the
stream itself and does one direct read to find out which it was. For a long
time it stopped there, which threw away the reconnect it had been given for
free: a PC that slept mid-render woke to a frozen progress bar. The fix is to
let the direct read decide. A job that is still running gets a new stream; a
finished one doesn't. Whenever you take over error handling from a library, you
also take over whatever it was doing for you on that path.

### HTTP range requests

Clip playback returns **`206 Partial Content`** with `Accept-Ranges: bytes` and
a `Content-Range` header. This is what lets a `<video>` element seek without
downloading a 56 MB file first — the browser requests byte ranges on demand.

### A real bug that taught the failure mode

After a title rewrite renames a clip's file, the frontend used to look its own
clip up **by filename** in the response — but the response already carried the
*new* names. Nothing matched, the update was silently skipped, and the `<video>`
kept a URL pointing at a file that no longer existed. The browser surfaced that
404 as `MEDIA_ERR_SRC_NOT_SUPPORTED` — a black player.

**The concept: never use a mutable field as an identity key.** The fix was to
match on `index`, which a rename does not touch. This is the same reason
databases use surrogate primary keys rather than natural ones.

---

## 8. CS: algorithms actually used here

### Greedy interval scheduling (dedupe)

`dedupe_highlights()` — sort candidates by score descending, then walk the list
keeping a clip only if it shares at most a quarter of the shorter clip's length
(and at most six seconds) with everything already kept. The bar was half until
two clips that shared 14 of their 33 seconds both shipped: a threshold is a
product decision about what counts as "the same clip", and it is measured
against the shorter of the pair so a short clip inside a long one counts.

- **Paradigm:** greedy. Locally optimal choice (take the best remaining), never
  reconsidered.
- **Complexity:** O(n log n) to sort, then O(n·k) for k kept clips. With n≈96
  and k≈5–30 that is trivially fast; an interval tree would be the move if n
  grew by orders of magnitude.
- **Overlap arithmetic:** `max(start₁,start₂)` to `min(end₁,end₂)`, positive
  length means they intersect. Standard interval intersection.
- **Not optimal, and that is fine.** Weighted interval scheduling has an exact
  DP solution. The greedy answer is good enough because the scores are noisy
  estimates anyway — optimising precisely against a noisy objective is false
  precision.

### Sliding window with overlap (chunking)

Covered in [§4](#4-aiml-working-with-llms). Windows of 1200s, stride 1140s.

### Interval complement and merging (pause cuts)

Cuts arrive as overlapping intervals from three sources (pauses, fillers, the
leading and trailing silence). They are sorted and **merged** in one pass,
then the **complement** over `[0, duration]` gives the spans to keep. Slivers
too short to hold a word are dropped, and if more than 40 pieces remain the
smallest cuts are put back one at a time: a bounded graph is worth more than
the last few hundred milliseconds.

### Longest common subsequence, practically (caption fixes)

See [§5b](#5b-media-word-timing-captions-and-the-edit). The same family of
algorithm as `diff`, and chosen for the same reason: it is stable on the parts
that did not change, which is exactly the property timing must have.

### Fingerprint-based cache validation

`_checkpoint_fingerprint()` hashes prompt version, duration, chunk count, clip
count and length constraints into a string. If any input to the computation
changes, the fingerprint changes, and cached results are correctly discarded.

This is **cache invalidation by input identity** — the same principle behind
content-addressed storage and build-system caching. When the ranking rubric was
recalibrated, bumping `PROMPT_VERSION` invalidated every cached chunk, because
results scored under the old scale are not comparable to results under the new
one.

**The opposite failure is just as real: a key too precise to ever match.**
Duration went into the fingerprint to the second, and the same video does not
report the same duration twice. Freshly transcribed, it is the media's length;
read back from the cached `.srt`, it is the last subtitle's end — a few seconds
shorter, by the silence after the last word. So every run after the first
computed a different key, and all fifteen chunks of a four-hour stream were
thrown away and paid for again. The cache had a 0% hit rate on exactly the case
it existed for, and nothing ever failed loudly enough to notice.

The fix was to **quantise the input** — compare duration to the minute. The
general lesson: a cache key should only contain the precision that means
something changed. Floating-point timestamps, file sizes after re-muxing, and
anything measured two different ways are all prone to this. A cache that
silently never hits looks exactly like a cache that works, except slower.

---

## 9. CS: caching and idempotency

Seven layers, each with its own validity rule:

| Layer | Key | Invalidated by |
|---|---|---|
| Words heard per clip | the clip's span, in `job.json` | trimming (a new span means new words) |
| B-roll footage | Pexels or Pixabay video id | never; deleting it is safe, it is fetched again |
| Source video | video id | never (reused across runs) |
| Transcript `.srt` | path beside video | source mtime newer than cache |
| Highlight chunks | fingerprint | any fingerprint input changing |
| Job state | job id | process restart (restored from disk) |
| Rendered clips | filename | explicit re-render |

**Cache invalidation by modification time** is the classic approach (it is what
`make` does). Its weakness is worth knowing: mtime can lie — clock skew, a
restored backup, a file copied with metadata preserved. Content hashing is
correct but requires reading the whole file, which for an 11.9 GB video is
absurd. mtime is the right tradeoff *here*, and you should be able to say why.

**Checkpointing** is what makes long ranking survivable. Each chunk's result is
written the moment it succeeds, so a failure on chunk 10 of 12 costs one chunk,
not eleven. This is the same idea as checkpointing in long ML training runs.

**Idempotency:** re-running a job with the same inputs reuses everything cached
and produces the same output. That property is what makes retrying safe.

---

## 10. CS: reliability and failure design

**File:** `shorts_generator/local/llm.py`

### Exponential backoff

Retry delays of 5s, 10s, 20s, 40s, then capped at 60s. Doubling each time.

**Why exponential rather than fixed:** a service returning 503 is overloaded.
Retrying at a constant rate keeps the load on and can turn a blip into an
outage — the **thundering herd**. Backing off exponentially gives it room to
recover.

**Jitter** — randomising the delay — is the standard companion, to stop many
clients synchronising their retries. Not implemented here; worth naming as a
known gap if asked, since this is a single-user desktop app where the herd is
one.

### Retry budget, sized against reality

Originally 5 attempts ≈ 75 seconds of patience. A real Gemini capacity spike
outlasted it and nearly destroyed a run that had already paid for an 11.9 GB
download and a 29-minute transcription. Raised to 8 attempts ≈ 4.2 minutes.

**The principle: a retry budget should be sized against how long the failure
actually lasts, and against the cost of losing the work in progress.** Not
picked as a round number.

### Classifying errors

The retry loop inverts the usual rule: **give up immediately only on errors
retrying can never fix** (bad API key, malformed request, exhausted daily
quota), and retry everything else. That is the correct default when failure
modes are diverse and do not present uniformly in the error string.

Know the taxonomy: **transient** (retry), **permanent** (fail fast), and
**ambiguous** (the interesting case — did the request actually take effect?).

### Retrying a whole stage, and why it is cheap here

Retries usually live at the network call. This project also retries whole
stages — a download, a transcription, one clip's render — and lets the user
send a failed run round again. That is only affordable because every stage is
**idempotent and resumable**: running it twice produces the same result, and
a second run finds the first one's work in the caches (the download, the
`.srt`, the per-chunk ranking checkpoint) and skips it. So "retry the job" is
just "run the job", with no special recovery code at all. Designing the stages
that way first is what made the retry button a few lines.

The same classification as above decides what gets retried. A transient error
is worth another go; a permanent one (a wrong or missing key, a missing file)
fails immediately, because retrying it only makes someone wait longer to read
the same message.

Failing fast has a stronger form: **check preconditions before the expensive
work**. A missing key used to be discovered at ranking, after the download and
the transcription had already spent many minutes. Now `POST /api/jobs` checks for
a key first and refuses with a status of its own (428), which the page turns into
"here is where the key goes". The rule: if a later stage can only fail because
of something already known at the start, say so at the start.

### Provider fallback, and the ceiling on retrying

Gemini (each spare key in turn) → Groq → OpenRouter → Ollama → Custom → OpenAI → Claude. A **fallback
chain**, with usage accounting to know when to switch. One exception: a run that
*starts* on Ollama never falls over to the cloud, because the person chose Ollama
to keep the transcript local, and a fallback must not break the reason for the choice.

The idea worth carrying away: **retrying has a ceiling.** Exponential backoff
handles a *blip*. It does nothing for a provider that is genuinely saturated —
if Google is still refusing after four minutes, the ninth request to Google is
not more likely to succeed than the eighth. What changes the outcome is asking
somewhere whose capacity is *uncorrelated* with the thing that failed.

That word is the whole point. Two Gemini models share Google's capacity, so
switching between them buys nothing during an outage. Groq is a different
company on different hardware, so its availability is independent. In reliability
terms you are removing a **single point of failure** by adding a path with no
**shared fate**.

The ladder is ordered **free before paid**, so an automatic failover cannot
quietly start spending money — a small design decision that matters a lot the
first time it triggers unattended.

Two implementation details worth being able to defend:

- **Groq speaks the OpenAI API.** So the client is the `openai` package with a
  different `base_url` — no new dependency, no second response parser to keep
  correct. Reusing a *protocol* rather than writing an *integration*.
- **The recursion terminates.** `_next_provider()` returns `None` when no
  configured provider remains, which is what stops the dispatch calling itself
  forever. Any fallback that re-enters its own entry point needs a provable
  base case, and "the list ran out" is that case. Once two free tiers could
  each fail over to the other, "the list ran out" was no longer enough: the
  run now keeps a set of providers it has given up on and never returns to
  one, which turns a possible cycle back into a walk down a finite list.
- **Spare keys are capacity, not a different provider.** Several Gemini keys
  share Google's *capacity*, so they do nothing for a 503, but each project has
  its own *quota*, so they do everything for a per-day 429. The same
  classification as below decides which response applies: a spent key moves to
  the next key, a busy Google moves to another company.
- **A fallback's error hides the error that caused it.** The person sees how
  the *last* rung failed, but the problem started on the first. Two people
  reported "OpenAI: 401 Incorrect API key" while having chosen Gemini: Gemini
  was busy, the ladder reached OpenAI, and the OpenAI slot held a Gemini key
  pasted there by mistake. Every part of that message was true and none of it
  pointed at the cause. Two fixes, both general: the run keeps the reason each
  rung was left and puts that history into the final error (error *context*,
  the same idea as exception chaining), and bad input is refused where it
  enters — the key's prefix says whose it is — instead of where it is first
  used, half an hour into a run. Fail at the boundary, not deep inside.

### Failing over on the right signal

The switch fires on two conditions that look similar and are not:

| | means | retry? |
|---|---|---|
| **429**, per-day quota | allowance gone until reset | no — switch now |
| **503**, after the full retry budget | provider is busy | no — already waited 4 min |

Originally only the quota case was handled, which is exactly why a capacity
spike could still kill a run. **Classifying a failure correctly is what decides
whether the response to it is right** — the same distinction as transient vs
permanent in [the taxonomy above](#10-cs-reliability-and-failure-design).

### Resumable uploads: ask the other side what it has

A 200 MB clip over a home connection can fail partway through. The naive answer
(retry the whole request) turns one dropped packet into a restart, and on a
flaky line it may never finish.

YouTube's **resumable upload protocol** makes the upload a sequence of chunks
against a session URL. The key design choice is **who owns the truth about
progress**: after every chunk, the server answers `308 Resume Incomplete` with a
`Range: bytes=0-n` header, and the client's next offset comes from *that*, never
from its own count of what it sent. After a failure the client sends an empty
request with `Content-Range: bytes */total`, which just asks "how much do you
have?"

That's the same reasoning as TCP's acknowledgements, or a database replica
asking the primary for its log position. **Sent is not received.** The only
reliable progress marker is the receiver's. Combined with exponential backoff,
a failure costs one 8 MB chunk and a short wait.

### A queue that knows when to give up

Uploading twenty clips starts twenty network transfers. Running them together
doesn't make them faster, because they share one connection's upload speed, so
they go through a **single-worker queue** instead, the same producer-consumer
shape as the render queue in section 6.

The interesting part is the failure policy. Most failures belong to one item:
a bad title, a dropped connection. Some belong to the whole queue: YouTube
saying this channel has uploaded all it can today. Retrying the next item
after one of those just collects the same refusal again. So errors are
**classified** (section "Classifying errors") by the reason YouTube gives, and a
queue-wide one **drains the queue**: everything still waiting fails immediately
with that reason. It's the same idea as a circuit breaker, applied to a batch.

### Refuse, don't rewrite

YouTube rejects a title over 100 characters. The app could quietly cut it to
100 and upload, and it doesn't. It refuses with the length and lets the person
fix it.

The general principle is **fail loudly at the boundary, rather than repairing
input into something nobody wrote.** A silently truncated title can end
mid-word on a public video. A silently dropped tag is a tag somebody wanted.
Refusing costs one retry, and the result is exactly what the person meant.
YouTube's policies require it as well: values a user provided must not be
altered without their consent.

It's the mirror image of how model output is handled (section 11). Text from a
model is untrusted and gets clamped. Text from the person is authoritative and
gets checked, never changed.

### A ladder, cheapest rung first

YouTube sometimes refuses a download with "confirm you're not a bot". There are
several ways through, and they are not equal:

| Rung | Cost to the user |
|---|---|
| ask as the website, then the TV app, a phone app, an embedded player | nothing |
| ask with cookies from a signed-in browser | reveals which account is downloading |

So `yt_access.run()` tries them **in order of cost**, and stops at the first that
works. Asking as a different client is free and fixes most refusals, because
YouTube gates each client separately. Cookies are last because they are the only
rung with a price. This is the same shape as a **degradation path** in reverse —
escalate only as far as the failure forces you to.

Three details make a ladder like this behave:

- **Only climb on the right error.** A full disk is not fixed by pretending to
  be a TV. Everything that isn't the gate is raised immediately — the same
  [transient-vs-permanent classification](#classifying-errors) as the retry
  logic, applied to a different decision.
- **Remember the winner.** Once a rung works, it goes first for the rest of the
  run. A channel job asks YouTube a dozen times; re-climbing each time would
  multiply one refusal into minutes of waiting. This is **memoising the outcome
  of a search**, scoped to the run so a stale answer doesn't outlive it.
- **A deliberate choice skips the ladder.** If the user picked a browser in
  settings, they did it because the refusal keeps coming back — so that rung
  moves to the front. The default order is for people who haven't told you
  anything; it should never override people who have.

### Proving a device works

Restructuring the GPU fallback taught something general. A CUDA device that
enumerates, and a model that constructs on it, are **both worthless as proof** —
the failure only appears on the first real inference call. So the fallback has
to wrap the whole operation, not the setup:

```python
try:
    segments, info = _run("cuda", "float16")   # drains the generator
except Exception:
    segments, info = _run("cpu", "int8")       # redo everything
```

> **The concept: a health check that does not exercise the real path is not a
> health check.** This is the same reason a database "connection successful"
> check tells you very little about whether queries will work.

---

### Diagnosability as a reliability property

A failure you cannot explain is worse than one you can, even when they fail
identically. Every clip in a user's run failed, and the whole report was
`returned non-zero exit status 3752568763` — a true statement carrying no
information.

Two separate losses produced that, and they are both general.

**An error channel that goes nowhere.** ffmpeg had written one line explaining
itself, to stderr. A windowed process has no console, so a child that inherits
its handles writes into nothing. Suppressing a subprocess's output is cheap to
write and costs exactly once — the first failure on a machine you cannot reach.
The fix is to capture the stream rather than inherit it, which is also why
`communicate()` matters: it drains both pipes concurrently, where naively
reading one while the other fills its buffer deadlocks the child.

**An error code nobody can read.** ffmpeg does not exit with 1. It exits with an
`AVERROR` — a *namespaced* code, built by packing four ASCII bytes into an
integer and negating it, so `AVERROR_EXTERNAL` is `-MKTAG('E','X','T',' ')`.
Small negative values are reserved for `errno`, so the two namespaces share one
signed integer without colliding. Then the process exit status carries it as
unsigned 32-bit, and the negation wraps into a nine-digit positive number.

> **The concept: an error is only as useful as its decoder.** Compact tagged
> codes — FourCC here, `HRESULT` on Windows, `errno` everywhere — are cheap to
> return and unreadable without the table that interprets them. Ship the table
> with the thing that surfaces the error, or you have logged a checksum of the
> problem rather than the problem.

---

## 11. CS: security boundaries

### Path traversal

Clips are served by filename from a URL. Without containment, `../../` in that
filename reads arbitrary files off the disk — **directory traversal**, one of
the oldest web vulnerabilities there is.

The check in `_clip_path()`:

```python
root = Path(job.out_dir).resolve()
path = (root / safe).resolve()
path.relative_to(root)          # raises ValueError if outside
```

**Both paths are resolved first**, then compared structurally.

The subtlety worth knowing: comparing resolved paths **as strings** with
`startswith` is a classic bug, because `/data/jobs-evil` starts with
`/data/jobs`. `Path.relative_to` compares path *components*, which is why it is
correct. `os.path.basename` strips directory components as a second layer.

### Secrets

API keys live in `%APPDATA%\ClipMint\settings.json`, outside the repo,
never in source. The YouTube sign-in tokens, one per connected channel, sit
beside them in `youtube_accounts.json`. Precedence is environment first, then that file — so CI or a
power user can override without editing anything.

**Known weakness, and say it before they find it:** the file is plaintext.
Proper handling would be the Windows Credential Manager / DPAPI. The mitigation
today is filesystem permissions and the fact that it never leaves the machine.

### Never hand a library the user's only copy

A YouTube `cookies.txt` is a session token. yt-dlp, given one, **writes it back**
as YouTube rotates the session — useful when it works. Measured here, a download
YouTube refused came back with the login cookies *removed* from the file. A user
who exported their cookies once and pointed the app at them would find the
export quietly ruined, with nothing to explain why it stopped working.

The fix is a **defensive copy**: yt-dlp gets `youtube-cookies-in-use.txt` in the
settings folder, never the original. The copy is re-made whenever the original
is newer, so re-exporting still works, and it is created owner-read-only
(`0600`) because it is a credential.

The concept generalises: **a function that may mutate its input should not be
given anything the caller can't afford to lose.** It is the same reasoning as
copying before sorting in place, or opening a file read-only when you only mean
to read it — except here the mutation was a side effect nobody documented.

Browsers themselves defend the same secret. Since Chrome 127, Chromium browsers
on Windows encrypt cookies with **App-Bound Encryption**: a key only that
browser's own signed process can unwrap. It exists to stop malware reading
sessions — and it stops this app just as firmly, which is correct. A Mac guards
Safari's cookies with **Full Disk Access** instead, a permission the user grants
per app. The app's job is not to get around either; it is to say which lock it
hit and what the legitimate way through is.

### Delegated authorisation: OAuth, and PKCE for an app that can't keep a secret

Uploading to someone's channel needs their permission, and asking for their
Google password would be the wrong way to get it. The app would hold a
credential that can do *everything*, forever. **OAuth 2.0** splits it apart:

- The user proves who they are to Google, on Google's page.
- Google hands the app a **token** scoped to exactly what was asked
  (`youtube.upload`, `youtube.readonly`), which the user can revoke without
  changing their password.

A server-side web app keeps a *client secret* to prove the token request is
really from it. A desktop app can't: anything shipped inside a download can be
pulled out of it. So installed apps use **PKCE** (Proof Key for Code Exchange):

1. The app generates a random `code_verifier` and keeps it in memory.
2. It sends Google only `SHA-256(verifier)`, as the `code_challenge`.
3. Google redirects back with a one-time code. To exchange it for a token, the
   app must present the verifier, which hashes to the challenge.

Anything that intercepts the code on its way back (another program listening on
the same machine) can't use it, because the verifier never left memory. It's a
**commitment scheme**: publish the hash now, reveal the preimage later.

The redirect goes to a **loopback address**, `http://127.0.0.1:{port}/...`,
which Google allows for installed apps on any port, so it lands back in the
app's own local server. A random **`state`** value, checked on return, stops a
redirect the app never started from being accepted: that attack is CSRF against
the sign-in.

The **least privilege** part is real too. The app asks for two scopes and
checks which ones were granted, because Google's consent screen lets people
untick them one at a time.

### Rules that apply to the platform, not just the code

Using YouTube's API means agreeing to its developer policies, and several of
them shape the code rather than just the paperwork:

- **Credentials never live in an open-source repo**, so the client arrives at
  build time from a CI secret. That's the same idea as keeping `.env` out of
  git, enforced by a platform instead of good manners.
- **Stored data has a lifetime.** Anything YouTube returns is refreshed or
  dropped within 30 days, and deleted on disconnect. Data retention is a design
  decision with a timer on it, not an afterthought.
- **What the person typed is what gets sent.** See "refuse, don't rewrite" in
  section 10.

### Not trusting the model's output

Every field the LLM returns is coerced, clamped and validated before use —
timestamps bounded to the video duration, clip lengths rejected above
`MAX_CLIP_SECONDS`, scores clamped to 0–100. **Model output is untrusted input.**
It is generated text, not a contract, no matter what the schema said.

---

## 12. CS: operating systems and packaging

### Dynamic linking and the DLL search path

The most instructive bug in this project. `pip install nvidia-cublas-cu12
nvidia-cudnn-cu12` installs DLLs under `site-packages/nvidia/*/bin`. Python 3.8+
**removed `PATH` and the current directory from the DLL search order on Windows**
(a security hardening — it closed a DLL-hijacking vector). Libraries are expected
to call `os.add_dll_directory` explicitly. Torch does. CTranslate2 does not.

That is half of it. The new search order belongs to the *caller*, not to the
process: `ctypes` asks for it, while CTranslate2 calls plain `LoadLibrary`, which
still reads `PATH` and ignores `add_dll_directory`. So the two can disagree about
the same file, in either direction. What they share is that a DLL already loaded
is found by name, which is why `cuda.py` loads it by full path first.

Result: installing the libraries changed **nothing**. The GPU enumerated, the
model constructed, and the first inference died on `cublas64_12.dll is not
found`.

Concepts in play: **dynamic linking**, **shared library resolution order**,
**security hardening breaking implicit behaviour**, and — the meta-lesson — *a
dependency resolved by search path is invisible to any tool that only reads
imports*, which is exactly why PyInstaller also needed to be told about it
explicitly.

### Freezing a Python app

PyInstaller bundles interpreter + libraries + code into a distributable.

- **onedir** — a folder. Starts fast, already unpacked.
- **onefile** — a single exe that extracts its entire payload to a temp
  directory **on every launch**.

That difference drove a real decision here. The CUDA runtime is ~2 GB. In the
onedir build that is disk space and nothing else. In a onefile build it would be
re-extracted on every start, by every user — including the majority with no
NVIDIA card who cannot use it. So the builds deliberately differ: onedir ships
CUDA, onefile does not, behind an explicit `--cuda/--no-cuda` flag.

**`sys._MEIPASS`** is how frozen code finds its bundled data, since paths
relative to `__file__` no longer mean anything.

**A child process inherits its parent's environment.** On Linux the
PyInstaller bootloader sets `LD_LIBRARY_PATH` to the bundle so the frozen app
loads its own libraries, and every program the app starts inherits that too.
Firefox, launched by xdg-open, then loaded ClipMint's copies of libraries it
was never built against, and died without a window. Restoring
`LD_LIBRARY_PATH_ORIG` for outside programs (`webapp/opener.py`) is the fix.
The general idea: what a process sets up for itself has to be undone for the
programs it hands work to.

### Single-instance locking

Two copies would fight over the port, the job store and the output directory. A
lock file / named mutex enforces one. This is **mutual exclusion at process
scope** rather than thread scope.

---

## 12a. CS: process control, and trust as a UX property

**The concept.** A process is something you can start, signal, suspend and
account for — not just something you launch and hope about. Operating systems
differ in what they offer, and the differences leak.

**Where it shows up here.** `shorts_generator/proc.py`.

**Suspension.** Stopping work that is already running is not the same as
declining to start more of it. POSIX has `SIGSTOP` and `SIGCONT`; Windows has
no signals and the equivalent is `NtSuspendProcess`, undocumented but stable
for decades. Knowing that gap exists is the difference between a pause button
that works and one that waits politely for a five-minute encode to finish.

The design point underneath: a pause needs *both* a way to stop what is running
and a gate on what starts next. Either alone leaves half the work going, and
the race between them — a child started in the instant after the gate was
checked — has to be closed deliberately rather than assumed away.

**Cancellation** is the same split again (v1.29.0's Stop). The pre-emptive half
kills the registered children and refuses to start more; the cooperative half
is a check at a point every stage already passes through, the progress update,
which raises a dedicated `Cancelled` exception on the worker thread. Two rules
make it safe: the exception is never retried (a retry layer that treats "stop"
as a transient failure undoes the stop), and anything that surfaces after the
stop was asked for is recorded as a stop, since a stage may wrap the exception
in its own. The result is cooperative cancellation's usual trade: no work is
torn mid-write, at the cost of ending at the next checkpoint rather than at
once.

And suspension only reaches *processes*. Work done inside the app itself — here
Whisper's transcription and the face-tracking pass — has no process to suspend,
so it needs **cooperative** pausing instead: a checkpoint in its loop that
blocks on the same gate. Whisper's generator is lazy, so blocking between
segments stops it decoding the next window, on a CPU or a GPU alike. That is
the general split: pre-emptive control for what the OS owns, cooperative
checkpoints for what your own loop owns, and a pause button is only honest if
it has both.

**Inherited environment.** A GUI process has no console, so the OS creates one
whenever it starts a console program. That is not a bug in either program; it
is what happens when a design assumption (programs have a terminal) meets a
context that breaks it. The general lesson is that a child inherits more from
its parent than its arguments, and packaging changes what it inherits.

**Silence is the same problem.** A stage that says nothing for ten minutes is
indistinguishable from a stage that has hung, and people kill processes they
believe are hung. Two of the four stages here used to be silent — the download
because the library's own progress bar was switched off, transcription because
it only spoke when it finished — so the fix was to make each one narrate: a
percentage, a speed, a position in the audio. The general rule: **work that
takes longer than a few seconds owes the person a signal that is changing**,
and it has to come from the work itself rather than from an animation that
would keep spinning if the work had died.

An estimate is a stronger claim than a heartbeat, so it is made carefully:
elapsed x remaining/done, recomputed every second, shown only past a few
percent, and rounded to "about 7 min" because a guess that says 6m 51s is
lying about its own precision.

**Trust is a user-facing property, not a technical one.** Black windows
appearing and vanishing during a render broke nothing. It also made a
legitimate program look like malware to the people running it, which is a real
failure with a real cost — software that looks untrustworthy does not get run
twice. The same is true of an unsigned binary: the honest response is not to
insist it is fine, but to give people things they can check for themselves —
public source, reproducible builds, published checksums, observable network
behaviour.

**Naming as an interface.** A folder of `0f83f76b5623` directories is correct
and unusable. Identifiers serve the program; names serve the person, and when
output lands somewhere a human will browse, the filesystem *is* part of the
interface. Keeping both — a readable name outside, the id in a manifest inside
— costs nothing and is why the rename did not break anything reading it.

---

## 12b. CS: indirection, and the things it must not reach

**The concept.** A theme is the textbook use of one level of indirection:
name every colour, then swap what the names point at. The interesting part is
not the swap, it is that indirection is only safe where the *meaning* is
stable. Where the name means something different in the two worlds, the
indirection is the bug.

**Where it shows up here.** `webapp/static/style.css`.

Most of it is the easy case. `--text` means "text on the page background", the
page background moves, and so does the text. Twenty faint overlays collapsed
to `rgba(var(--fg-rgb), a)` — one token holding *what sits on the background*,
alphas untouched — which is indirection paying for itself: one line changed,
twenty rules followed.

**The exceptions are where the thinking is.** The duration pill on a video
thumbnail was `var(--text)`. That was never right, it was only *accidentally*
right: black text on a light page, white text on a dark page, and the pill
happens to sit on a video, which is black in both. Flip the theme and it
becomes black on black. The token named a relationship the element did not
have.

The general shape: **a variable is a claim about what something is for.**
`var(--text)` claims "this is text on the page". The pill is text on a video.
While there was one theme, both claims produced the same colour and the wrong
one cost nothing — the second theme is what turns a sloppy name into a defect.
This is the same reason the `--warn` yellow used as a badge on a video needed
a different token from the `--warn` used as a word on the page: one colour,
two jobs, and only one of them changes when the page does.

**Also worth knowing: contrast is not symmetric.** The grey that reads
comfortably on black is too faint on white — same colour, same ratio arithmetic,
different result, because the surround differs. Themes are not inversions.

---

## 12c. CS: software distribution and self-update

**The concept.** Getting software onto a machine and keeping it current are
different problems. Packaging solves the first. The second is only interesting
when there is no package manager underneath you — and a single unsigned .exe
someone downloaded from a GitHub release has nothing underneath it at all.

**Where it shows up here.** `webapp/updater.py`.

**Distribution as a trust problem.** Fetching and executing a binary is the
riskiest thing this app does. Three separate controls, because none is
sufficient alone:

- *Transport* — HTTPS to hosts on a fixed allowlist, checked before the request
  and again after redirects.
- *Integrity* — SHA-256 from the releases API, compared before anything is
  replaced. This proves the bytes match what the API described. It does not
  prove who built them; that needs code signing, which needs a certificate.
  Windows has started asking for exactly that: Smart App Control refuses an
  unsigned program outright, with no "run anyway", so an unsigned build is
  no longer only a warning to click through on those PCs.
- *Authority* — the repository is compiled into the build. The page can ask to
  install "the update" but cannot say what the update is. Anything rendered in
  a webview is untrusted input, and the way to keep it from choosing a download
  target is to never let it name one.

The interview question hiding here is *what does a checksum actually prove?*
If the server that publishes the file and the server that publishes the hash
are the same server, a compromise of that server defeats both. It defends
against corruption and interception, not against the publisher.

**Atomicity under a hostile filesystem.** Windows will not overwrite a running
executable but will rename one. That single fact shapes the design: rename the
running file aside, move the verified download into its name, relaunch. The
ordering gives you the property you want — every failure leaves a working app,
because nothing is disturbed until the hash matches, and a failed second move
puts the original back.

**A child process inherits more than you meant to give it.** Environment
variables pass from parent to child by default. PyInstaller uses that to tell
its own helper processes "you are part of me", and the freshly installed
version, started by the old one, received the same message and acted on it.
The swap was right and the relaunch still died. Starting an independent program
means choosing its environment, not passing on yours.

**Where the same design does not port.** A macOS `.app` is a directory signed
as one unit, so "replace the file" has no single file to replace, and a
half-swapped bundle is worse than no update: its signature no longer matches
its contents, and the app the OS then refuses to open is the one the update was
delivering. The general lesson is that self-update is a property of the
*packaging format*, not of the program — so the mac build keeps the half that
carries most of the value and cannot go wrong (noticing that a version exists)
and drops the half that can (installing it).

**Resource cleanup is where this gets subtle.** The replaced build cannot be
deleted by the process that replaced it: the old process is still exiting and
still holds the file. A naive delete fails, and if you swallow the error you
have silently left a few hundred megabytes on a user's disk. The fix is to
retry until the handover completes rather than to try once at the wrong moment.

A related trap: `os.replace` is a rename, except when the OS decides to satisfy
it by copying, at which point the source survives and you have two copies of a
229 MB file. Not trusting an operation to have the side effect you wanted, and
checking, costs one syscall.

**Version identity.** The updater compares a tag against a version compiled
into the binary, which makes those two numbers a single logical value stored in
three files. Left unenforced, they drift, and the failure is not cosmetic: a
build that misreports its version offers every user an update to the version
they are already running, forever. So the build refuses to run when they
disagree, and CI checks the tag before building and the binary after.

**The bootstrap problem.** No update mechanism can reach the versions that
shipped before it existed. Those installs are unreachable by construction and
need one manual download. Worth stating plainly rather than discovering.

---

## 12d. CS: absence as a signal

**The problem.** A render finishes. Should the app interrupt you about it? Only
if you are not already looking at it — and a server process cannot see its own
window. Worse, the two states it has to distinguish look identical from inside:
somebody watching the progress bar, and somebody who closed the window an hour
ago and went to bed.

**Why a flag does not work.** The obvious design is a boolean the page sets:
`true` when it becomes visible, `false` when it is hidden. It fails on the case
that matters most. A window that is closed, or a tab shut mid-render, never
sends the `false`. It leaves a `true` behind, and the app stays quiet forever at
exactly the moment it should speak.

**Heartbeats.** The fix is to make the signal expire rather than persist. The
page sends its state every twenty seconds whether or not anything changed, and
the server treats a report older than forty-five seconds as no report at all.
Presence has to be continuously renewed; absence is what happens by default,
including when the reporter is no longer able to report anything.

This is a lease. It is the same idea as a TTL on a cache entry, a lock lease in
a distributed system, or TCP keepalive: rather than trusting a peer to announce
that it has gone, assume it has gone unless it keeps saying otherwise. The
reason is always the same — a peer that crashes cannot send its own obituary, so
a system that needs to detect crashes must never ask peers to announce them.

**The same mechanism, pointed both ways.** The SSE stream in section 7 sends a
`: ping` comment every fifteen seconds for the mirror-image purpose: to stop a
proxy concluding from silence that a live connection is dead. One heartbeat
proves liveness; the other detects its absence. Identical machinery — the
difference is entirely in what you do when the beats stop.

**Where it lands in the code.** `webapp/notify.py` holds the lease and the
three platform notifiers; `POST /api/attention` feeds it; the `finally` in
`JobManager._run_forever` asks it one question, once, when a run has ended.

## 12e. Product: feedback, friction and who answers

**The problem.** 2,600 downloads, four GitHub issues. A download counter says
how many people tried the app, not whether it worked for them, and the only
channel back needed a GitHub account. Silence is not a verdict either way.

**Friction is a funnel.** Every step between "I have an opinion" and "it was
sent" loses people: noticing there is a channel, finding it, signing in,
writing something. Response rate falls off with each one, so the design
removes steps rather than adding persuasion. The app asks instead of waiting to
be found; the form needs no account; a star tap opens it with the rating and
OS already answered (a Google Forms *pre-fill* link), leaving one press of
Submit.

**When you ask decides what you hear.** Asking the moment a render finishes
gets an answer about the wait, not the clips. The ask is held until the player
closes, after the user has watched the best clip, so the rating is about the
output. It repeats on the 1st, 4th and 10th run because the people still using
it at run ten know things the first-run crowd cannot.

**Selection bias.** People who answer are not a random sample: the delighted
and the furious answer, the mildly disappointed uninstall quietly. Two
mitigations here. The first ask comes to *everyone* who got clips, not only to
people who go looking for a link, which widens the sample. And the lowest
rating is labelled "didn't get any clips out", so a failure has somewhere
honest to go. What it cannot reach is the person whose first run failed and
never came back. Since v1.41.0 a failed run asks too, under its own error and
with that error already typed, so the person who got nothing has the shortest
path of all.

**Why not force it.** A modal that blocks the app until answered produces
answers, but they are noise, typed to make it go away, and it costs users. A
feedback system's output is only worth what its least-willing respondent puts
in. So every ask can be dismissed, answering once stops the pop-up for good,
and the app itself sends nothing, which keeps the privacy policy's promise
intact. The card above the clips does return with each run, since a new fault
is news even from someone who has answered, but it blocks nothing.

**Where it lands in the code.** `feedbackCountRun()` / `feedbackMaybeAsk()` in
`webapp/static/app.js`; `feedback_url()` and `POST /api/open-feedback` in
`webapp/server.py`; the issue templates in `.github/ISSUE_TEMPLATE/`.

**What the first answers did.** Four came in within a day, and v1.29.0 is all
of them. Two lessons worth keeping. *Small samples still find bugs*: one
answer each was enough to find that the webcam was only ever searched for
bottom-left and that the cold open read as a glitch, because a bug report is an
existence proof, not an estimate. Preferences are the opposite: "more
providers" and "several channels" each came from two of four, which says they
are worth building, not how many people want them. And *a stated need is
sometimes a missing control*: "I wanted a title but the prompt wouldn't allow
it" was not asking for better titles, it was asking for a switch that did not
exist.

## 13. CS: internationalisation

**File:** `webapp/static/i18n.js`

### Keying by source string

Translations are keyed by the **English string itself**, not by an invented key
like `nav.create`.

- **Upside:** markup stays readable, and a missing translation falls back to
  English automatically instead of rendering a raw key at the user.
- **Downside:** editing English copy orphans its translations.

A real tradeoff with a real cost — name both sides.

### Preserving the source

Each translated DOM node keeps the English it was born with, in a `WeakMap`.
Without that, switching Hindi → Japanese would look up *Hindi* text in the
Japanese table, find nothing, and leave the page stuck. **A transformation you
intend to reapply must be applied to the original, not to its own output.**

`WeakMap` specifically because keys are DOM nodes — entries are garbage
collected when the nodes are removed, so it cannot leak.

### Translating what does not exist yet

Most of this UI is rendered dynamically after load. Rather than teaching every
render function to translate, a **`MutationObserver`** watches for inserted
nodes and translates them — the **observer pattern**, with a reentrancy guard,
because the observer's own DOM writes would otherwise retrigger it infinitely.

### Defaulting

English on a fresh install, and the browser locale is deliberately **not**
consulted — a machine set to another language should not hand a first-run user
an interface nobody chose. A **product** decision, not a technical one, and
being able to distinguish those is itself a signal.

---

## 14. Questions you should expect

**"Walk me through what happens when I paste a URL."**
Follow [§2](#2-the-system-in-one-picture) top to bottom. Mention the caches.

**"What does the chat add that the audio doesn't?"**
The audio hears the streamer; the chat hears the audience. A clutch played in
silence has no audio spike and no words, and chat still erupts. More
importantly, chat goes into the *prompt*, not only the score, so it changes
which moments are proposed at all, not just how they are ordered. See
[§5a](#5a-aiml-audio-signal-processing-and-feature-fusion), *A crowd as a noisy
label*.

**"How do you know the speaker-following works?"**
Scored against ground truth inside 30-second clips, the length the app cuts:
86% and 96% on two podcast episodes, against 73% and 10% for following the
biggest face. The interesting part is the ground truth: pitch failed, voice
clustering worked on one episode and silently failed on the other, and the
second episode was labelled by hand. See
[§5](#5-aiml-computer-vision), *Active speaker detection*.

**"Why is it slow?"**
Transcription dominates — it is the only stage proportional to *video length*
rather than clip count. Which is why it is cached, and why the GPU path was
worth fixing (104s → 21s on 900s of audio). Rendering is the rest, and the
Processor setting moves it onto the graphics chip where one really works —
measured 2× on the stacked layout. But the biggest single speed-up was not a
GPU at all: face-follow was decoding the whole stream up to every clip because
of where one `-ss` sat, and moving it made that layout 5× faster. Profile the
stage before buying hardware for it.

**"How do you handle a 4-hour video when the context window is smaller?"**
Chunking with overlap, per-chunk checkpointing, then dedupe across chunks.
Then the honest limitation: independently-scored chunks are not strictly
comparable, so the global top-N is an approximation. See
[§15](#15-what-you-would-do-next).

**"What happens when the API fails?"**
Layered: retry with exponential backoff (8 attempts, ~4 min), then provider
fallback, then graceful degradation to non-LLM metadata, and checkpointing so
partial work survives regardless. Around all of that, each pipeline stage
retries itself, and a run that still fails can be sent round again — which
resumes from its caches, because the stages were built to be idempotent. Then
tell them what degradation *cost* — the Korean title — because that shows you
followed it through.

**"How does one app handle a stream, a vlog and a podcast?"**
It classifies first, then routes: a cheap call reads the start, middle and end
of the transcript plus the video's listing, and picks one of five specialised
ranking prompts. Then the parts that make it reliable: the user's pick beats the
classifier, the classification is saved so a resumed run cannot change its mind,
and only a *chosen* kind changes the framing — a detected one never does, because
getting that wrong on a stream would put a face-follow crop on a webcam overlay.

**"How do you keep the SEO advice current when the algorithms keep changing?"**
It isn't in the prompt. It's a dated playbook file, bundled with every build and
refreshed from the repository at most once a day. A newer review date wins, a
user's own copy wins over both, and every failure keeps the last good copy. So an
algorithm change is an edit and a push, not a release. The honest limit: the
playbook is what the platforms have said publicly, not something measured
against this channel's own retention yet.

**"How does it know which game is in a clip?"**
It looks: four frames per clip go to a vision model. The interesting part is
what it does *not* trust. The model named a Fears to Fathom clip Phasmophobia
at confidence 1.0 — model confidence is not calibrated — so the code asks for
the *evidence* instead (text on screen, speech, the listing) and demotes any
name without it to a guess. An unnamed clip is filed by genre; a misnamed one
is called out in its own comments.

**"What was the hardest bug?"**
The GPU one is the best story: three independent silent failures stacked
(wrong library probed, DLLs unregistered, not bundled), each of which
individually produced "works, but on CPU" with no error. Second best: score
inflation, because it required *noticing that correct-looking output was
meaningless* — the system reported five clips at 94–95 and looked fine.

**"How do the captions work?"**
Each finished clip is listened to again with word timestamps, and the words
become an ASS script for libass: one event per word, with that word recoloured.
Burned in by ffmpeg in the same encode as the cuts and zooms. Then the part
worth telling: cutting pauses changes the timeline, so every word, zoom and the
cold open's peak goes through one piecewise remap, and fixing a misheard name
is a sequence alignment against the heard words, so unchanged words keep their
exact timing.

**"Why not just cut every silence?"**
Because silence is relative. A pause is only cut if it is quiet against the
clip's *own* speech, which keeps a laugh or a game explosion, and the quiet
before the loudest moment is protected, because the ranker scored that build-up
as a feature. A later stage must not delete what an earlier one valued.

**"What would you do differently?"**
See [§15](#15-what-you-would-do-next). Have a real answer; "nothing" is a bad one.

**"Is this just an API wrapper?"**
Meet it head-on. The models are off-the-shelf; the engineering is the system
around them — chunking strategy, checkpointing, cache design, failure taxonomy,
the security boundary on file serving, the packaging tradeoffs. Then give one
concrete example in depth. The score-calibration bug is the strongest, because
it required understanding *why* an LLM's numeric output was untrustworthy rather
than just calling the API.

**"How do you know the clips are actually good?"**
Views on the channel, read back and tested. On the first real run, 19 clips
were old enough to judge, and the honest answer was that none of the ranking's
scores predicted views yet. The one thing that did was whether the AI wrote the
title, at 10×. So the app says that, and tunes nothing. See
[§5a](#5a-aiml-audio-signal-processing-and-feature-fusion), *Learning from a
handful of numbers*.

---

## 15. What you would do next

Ordered by value, with the reasoning that makes each defensible:

1. **A final cross-chunk ranking pass.** Today each 20-minute chunk is scored
   independently, so a 90 in chunk 3 and a 90 in chunk 9 are not really
   comparable — they were assigned by separate calls with separate implicit
   baselines. One final comparison pass over the surviving candidates would make
   the global top-N meaningful rather than approximate.

2. **A local LLM as the last rung.** Built in v1.31.0 with Ollama, after a
   user asked for it. Groq covers the common case — a free provider with
   independent capacity. What it does *not* cover is being offline, or wanting
   the app to work with no API key at all. The tradeoff still holds: on 8 GB of
   VRAM you can run an 8–14B model, and it is genuinely **worse** than the
   cloud providers at nuanced judgement over a long transcript. So it sits on
   the ladder after the free cloud providers, and is a choice for people who
   value privacy or no key over the best picks. The lesson from building it:
   check the context window. Ollama's default is 4k tokens, and a longer prompt
   is cut from the top without an error, which is where the instructions are.

3. **Retention instead of views.** Built since v1.24.0 with views: every
   clip's features were recorded first, the channel's view counts now come back,
   and a permutation-tested correlation pass tunes the signal weights. Views
   are a weak label. They mix "was it shown" with "was it watched", and a small
   channel has few of them. Retention, how much of each Short people watched,
   is what the ranking is really trying to predict. It needs the YouTube
   Analytics API, a new scope, and another pass through Google's review.

4. **Surface degraded output in the UI.** `generated: False` is recorded but a
   degraded run looks identical to a good one until you notice the filenames.

5. **Jitter on the retry backoff**, and Credential Manager for the API key.
   Both small, both known gaps.

6. **Transcription on non-NVIDIA GPUs.** Done since this list was written: a
   learned face detector (YuNet) and GPU video encoding on every vendor. What
   is left is the slowest stage: CTranslate2 only accelerates on NVIDIA, so a
   Mac or an AMD/Intel machine transcribes on the CPU. A Whisper backend on
   Apple's Metal or on DirectML would close that — at the cost of a second
   engine to keep in step with the first.

7. **Rank titles against outcomes too.** Title options are scored by a rubric
   and a code check, both assumed. The same retention data as item 3 would say
   which *angle* actually travels for this channel. The scorecard's parts
   (Hook, Moment, Look, Energy, Chat, Pace) are shown with equal visual weight today; the
   same data would say which of them actually predicts retention.

8. **Word timings from the source transcript.** Each clip is transcribed again
   for its captions, which costs about the render time again on a CPU. Keeping
   word timings from the one source transcription would make that free for
   ranked clips. It would still need the per-clip path for trims and exact
   spans, so it is a speed-up, not a replacement.

9. **Dubbing.** The interface speaks eight languages; the clips speak one.
   Translating the transcript and re-voicing it (ideally in the speaker's own
   voice) is the step after captions, and a large one: a TTS model, a
   voice-cloning model, and lip timing to keep honest.

---

## Related reading

- [HOW_IT_WORKS.md](HOW_IT_WORKS.md) — this codebase, file by file
- [README.md](README.md) — what it does and how to run it

---

## Author

**Parth Bhadana**

[YouTube](https://www.youtube.com/@ParthBhadana799) &middot; [GitHub](https://github.com/kleZ799) &middot; [LinkedIn](https://www.linkedin.com/in/parth-bhadana-530014202/) &middot; [Discord](https://discord.gg/jnMrGbBz3m) &middot; [Buy me a coffee](https://buymeacoffee.com/parthbhadana)

ClipMint is free, and stays free. If it saves you time,
[buy me a coffee](https://buymeacoffee.com/parthbhadana) — it pays for the hours that keep it working.

Built and maintained by me. Use it freely, paid work included. Before you offer a
competing product built from it, [the licence](LICENSE) says to ask me.

Repository: <https://github.com/kleZ799/clipmint>
