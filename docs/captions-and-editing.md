# Captions, the edit, and why a clip ranked

Since v1.19.0, every clip ClipMint makes comes back edited: captions burned
in, dead air cut, a zoom on the line that matters. Each clip also tells you why
it ranked where it did. This guide covers what each of those does, how to
change it, and what to do when it gets something wrong.

1. [Captions](#1-captions)
2. [Pause cuts and punch-ins](#2-pause-cuts-and-punch-ins)
3. [Emoji, B-roll and your logo](#3-emoji-b-roll-and-your-logo)
4. [Music, sound effects and reactions](#4-music-sound-effects-and-reactions)
5. [Copying the look of a video you like](#5-copying-the-look-of-a-video-you-like)
6. [Setting it all in words](#6-setting-it-all-in-words)
7. [Fixing a misheard word, the title, or the webcam](#7-fixing-a-misheard-word-the-title-or-the-webcam)
8. [Why a clip ranked where it did](#8-why-a-clip-ranked-where-it-did)
9. [What it costs, and when it doesn't run](#9-what-it-costs-and-when-it-doesnt-run)

For how the code does all this, see
[HOW_IT_WORKS.md §7.7 and §7.8](../HOW_IT_WORKS.md#77-the-edit--autoeditpy-captionspy-wordspy-brollpy).

---

## 1. Captions

Most Shorts are watched with the sound off, so the captions go on the video
itself: a few words at a time, big, with the word being said lit up as it is
said.

Pick a style under **Render → Edit → Captions**:

<img src="../assets/screenshots/12-edit.png" alt="The Edit box under Render: Comic captions, Luckiest Guy as the font, green for the spoken word, Placement on Middle" width="880">

| Style | Looks like | Words at a time |
|---|---|---|
| **Bold** (default) | Heavy white capitals, the spoken word in yellow and a little larger | 3 |
| **Punch** | Tall condensed capitals, the spoken word in green | 2 |
| **Clean** | Sentence case on a dark box, the spoken word in gold, no bounce | 5 |
| **Comic** | Comic-book capitals with a purple outline, the spoken word in gold | 3 |
| **Off** | No captions | — |

Arabic and Hebrew captions read right to left, with the first word on the
right. A name or number inside the line, like "GTA 6", keeps its own order.
A caption line ends at Arabic and Urdu punctuation (`؟ ، ؛ ۔`) the same way it
does at `? , ;`, so a question and its answer don't share a line (since v1.34.2).

### Font, colour and placement

Since v1.25.0, three things can be changed on top of any style. The style
keeps everything else: its capitals or sentence case, how many words at a
time, the pop, the box.

- **Font.** *Style's own*, or any of ten: Montserrat, Anton, Bebas Neue,
  Poppins, Archivo Black, Lilita One, Luckiest Guy, Bangers, Permanent Marker
  and Bungee. Each chip is written in its own font. A new font is sized to
  fill the same width of line the style was made for, so a narrow font like
  Anton comes out taller and a wide one like Bungee does not run off the
  screen.
- **Spoken word** and **Other words.** Pick a swatch, or the rainbow one for
  any colour at all. *Style* goes back to the style's own colours. Pick dark
  text and the outline turns white, and on Clean the box turns light, so the
  words never end up black on black.
- **Placement.** *Auto* is the layout's own place (below). *Top* sits just
  under the hook line, *Middle* in the centre, and *Bottom* in the low spot
  above the apps' buttons, even on the webcam-over-gameplay layout.
- **Size.** *Small*, *Medium* (the style's own), *Large* or *Huge*. The outline
  and shadow grow with the words, and a bigger size fits fewer words on a line,
  so Huge never runs off the side. Or say *"big captions"* or *"small
  subtitles"*.

Captions are written in the language the whole video was heard in, which the
first transcription records, rather than guessed again from each clip's few
seconds of audio. Most languages other than English get a bigger speech model
(large-v3-turbo, a 1.6 GB download the first time), which makes a third to a
half of the mistakes. Without an NVIDIA GPU, Spanish, Portuguese and Tamil stay
on the small one, where the big one gains little. Hindi gets one of its own,
below. Bengali, Marathi, Tamil and Telugu are still weak: expect to fix words.

All of it is remembered on this PC, like the style. Clips you already made
keep their look until you change them.

The live preview shows the style you picked, in the real typeface, at the
size and in the place it will be on the clip. Left on **Auto**:

- **Webcam-over-gameplay:** on the seam between the two panels, covering
  neither your face nor the game. A clip that was not split in two (no
  webcam found, or your camera fills the frame) has them where the next two
  lines say.
- **Face-following or gameplay-only, 9:16:** at about 70% of the height,
  above the band where TikTok, Reels and Shorts draw their own buttons.
- **Square, 4:5 and 16:9:** a little lower.

**Captions in the wrong place on one clip?** Open it, press **Frame** in the
player (or **R**), and move the **Captions** slider. A dashed line on the clip
shows where they will land. This overrides **Placement** for that one clip.
They can go anywhere from a quarter of the way down
to near the bottom, but not higher: the hook line sits across the top. The
height stays with that clip through a trim or a caption fix, and **Back to
automatic** returns it to the layout's own place.

Lines break where you pause or finish a clause, not only at the word limit.
Japanese, Chinese and Thai are joined without spaces. The fonts ship with the
app, so captions look the same on every PC.

**Hindi is captioned in Hinglish.** Shorts in Hindi are read in Roman script,
the way people type in chats, so the captions come out as *"bhai ye game kya
hai yaar"* rather than *"भाई ये गेम क्या है यार"*. Pick **Hindi or Hinglish**
as the spoken language, and the video and its clips are heard by a speech model trained on
Hinglish, which keeps the English words in a Hindi sentence in English:
*unlock* stays *unlock*. It is a 0.8 GB download the first time, and works on a
GPU or a CPU. If it can't be downloaded, or ClipMint is set to use 2 GB of
memory or a light share of the computer, an ordinary model writes the clip in
Devanagari and your AI provider respells it, or fixed rules do when there is no
provider; those get English words only roughly. Each word keeps its timing, and a word it got wrong can be fixed like
any misheard one ([§7](#7-fixing-a-misheard-word-the-title-or-the-webcam)). A clip made before v1.24.1
switches over the next time it renders again: a trim, a reframe or a caption
fix.

### The hook line

Since v1.20.0, the clip's **on-screen hook**, the short line written for it
alongside its title (you can edit it in Boost), goes across the top of the
clip for its first 2.6 seconds, on a dark box in the caption style's
typeface. It tells a stranger what they are about to see before the moment
arrives, and it never repeats the title. When the clip opens on a replay of its
loudest moment, the line goes over the replay too, so it is on screen from the
first frame. Turning captions **Off** turns the hook line off with them.

Since v1.32.0 you can turn off just the hook line and keep the captions: untick
**Show the hook line over the first seconds** under the edit, or write *"no hook
line"* or *"remove the hook text"* in the prompt.

Since v1.40.1 the hook line is left off a clip when it would only repeat what the captions
are already saying. A hook line you typed yourself always shows.

Also since v1.40.1: to keep the words and lose the dark box behind them, untick **Dark box behind
the hook line, the title and the Clean captions**, or write *"no black box"*.
The letters get an outline instead.

### Captions only

Since v1.38.0, **Captions only** at the bottom of the render panel captions a whole
video and changes nothing else: no cuts, no zooms, no hook line, no clip picking.
Use it for a video you already edited. The style, font, colours, size and placement
above all apply. It renders the full length, so a long video takes a while.

### A title across the top instead

Since v1.29.0, ticking **Keep the clip's title across the top the whole time**
under Render (or writing *"title at the top"*, *"add a title"* or *"title card"*
in the prompt) puts the clip's **title** in that place instead, for the whole
clip. Hashtags are left off, and a long title is cut on a word to two lines.
This one shows with captions off too: you asked for it by name.

The title is burned in when the clip is made. Rename a clip in Boost and the
picture keeps the old one until you change it with **Text** in the player
([§7](#7-fixing-a-misheard-word-the-title-or-the-webcam)).

---

## 2. Pause cuts and punch-ins

**Cut quiet pauses and "um"s** (on by default). A gap between words is cut down
to a short breath only if it is actually quiet: nothing louder than about a
third of your speaking level all the way through. So these are kept:

- a pause with **sound in it**: a laugh, the game going off, music;
- the **quiet beat just before the clip's loudest moment**, because that
  build-up is part of why the clip was picked;
- anything on a **stream** shorter than about a second, because a streamer's
  silence is usually the streamer watching the game.

If you asked for a length ("more than a minute"), cutting pauses never takes a
clip under it. The smallest pauses are put back first.

"Um", "uh", "erm" and "hmm" are cut. "Like" and "you know" aren't: they're
filler half the time and meaning the other half.

The cold open, where the clip opens on its loudest moment, follows the cuts,
so it still opens on the right second. Since v1.29.0 it runs 2.5 seconds and
hands over to the start of the clip through a quick white flash, so it reads as
a preview rather than the video skipping.

**Punch in on emphasis** (on by default). The frame zooms in a little (1.14×)
on lines said with emphasis: a reaction phrase like "no way", a line with an
exclamation mark, or one of the loudest words in the clip. That happens at most
once every eight seconds or so. On the webcam layout the zoom aims at your
face. On a face-following clip, jump cuts also alternate between two framings,
so a cut reads as a new angle rather than a stumble.

**Zooms you place yourself** (since v1.40.0). Punch-ins follow what is said, so gameplay
nobody talks over never gets one. Press **Zoom** in the player (or **Z**),
then **Add a zoom here**: a zoom from the second the player is on, two seconds
long. Choose **1.25×**, **1.5×** or **2×**, set *From* and *Until* (**Now**
takes the player's second), press **Aim** and click the video where it should
zoom toward. **Zoom in again** renders the clip with it: the zoom eases in,
holds, and eases back out. Up to twelve a clip. A zoom placed by hand replaces
any automatic punch-in at the same time, and your captions and text stay
sharp on top of it.

**Zoom in on the action** (since v1.40.0, off by default, under Render). For gameplay with no
webcam, where nobody's words say when to punch in: each clip zooms in gently
(1.25×) toward where the picture moves most in one place, up to one zoom every
seven seconds. A camera pan, a cut or a flash moves the whole frame and is
ignored, as are the HUD along the top and the hands and weapon along the
bottom. It only runs on the gameplay-only layout, so a webcam panel is never
zoomed out of the frame. Say *"follow the action"* or *"zoom in on the
fights"* in the prompt to turn it on. **Find the action** in the Zoom panel
suggests the same zooms for any clip without rendering, so you can keep,
move or drop them first. Taking every zoom off a clip in the panel keeps it
off, even with the switch on.

<img src="../assets/screenshots/19-zoom.png" alt="The clip player with the Zoom panel open: a 1.5x zoom from 6 to 9.5 seconds being aimed, its marker on an open journal in the game, a 1.25x zoom from 14 to 17.5 seconds, and Add a zoom here and Find the action buttons" width="880">

---

## 3. Emoji, B-roll and your logo

**Emoji** (off by default) pop over words like *insane*, *money*, *no way*,
*funny* or *scary*: a few per clip, never the same one twice. The word list is
English only.

**B-roll** (off by default) lays two or three seconds of stock footage over
lines that name something you can film, like *"I moved to Tokyo"* or *"I bought
a new car"*. It needs:

- a **free Pexels key**: *Settings → B-roll → Get a free key*, then paste it and
  **Save key**. A free **Pixabay key**, in the field below it, works too, on
  its own or as a fallback: Pexels is searched first, and Pixabay when there
  is no Pexels key or Pexels finds nothing long enough;
- your AI provider, which reads each clip's lines and picks at most two
  moments, never in the first three seconds or the last two.

It is never used on a stream, where the gameplay is the picture. Most
talking-head clips name nothing concrete enough, and those get no B-roll,
which is the right answer. Footage is downloaded once into `output/b-roll/`
and reused; **Clear space** in Settings deletes it.

<img src="../assets/screenshots/14-logo-and-broll.png" alt="Settings: Your logo with its thumbnail and corner picker, then B-roll with the Pexels key saved" width="880">

**Your logo** goes in the corner of every clip once you upload one: *Settings →
Your logo → Upload a logo*. A PNG with a transparent background looks best. Pick
the corner there. The bottom corners sit above the apps' own buttons, not in
the very corner. It is small (16% of the frame's shorter side) and slightly
see-through. Untick **Put my logo in the corner** under Render to leave it off
a run.

Each **channel profile** (*Settings → Channel profile*) has its own logo and
corner, or none, and its own switches under Render. Switch profile and the
logo switches with it.

---

## 4. Music, sound effects and reactions

Since v1.33.0 two more switches sit under Render, both off by default.

**Music from my music folder.** ClipMint ships no music: nothing it could ship
would be safe from a copyright claim on every platform. Press **Open the music
folder** and drop in MP3, WAV, M4A, OGG or FLAC tracks you have the rights to;
the count beside the button updates when you come back to the app. Each clip
gets one track, chosen by where the clip starts, so neighbouring clips mostly
get different ones and a clip keeps its track when it renders again. Every
track is brought to the same loudness first, then set **Low**, **Medium** or
**High** under the voice, and pushed down further while anyone talks. It
fades in and out with the clip. Music on and the folder empty? The run log
says so and the clip goes out without.

**Voices louder than the game** (since v1.40.0, off by default): **A little** or **A lot**.
For clips where the people talking are drowned out by the game. There is only
one mixed track to work with, so it does what an editor does without separate
tracks: it pulls down the stereo sides, where game sound is spread and a mic
isn't, lifts the band a voice is understood in, and turns the clip up while
someone is talking, easing in and out so it never jumps. A clip recorded in
mono only gets the last two. Say it in the prompt too: *"make my voice
louder"*, *"way louder voices"*, *"hear me over the game"*.

<img src="../assets/screenshots/20-voice-and-action.png" alt="The bottom of the Edit box under Render: Zoom in on the action ticked, Voices louder than the game set to A little, and the Captions only box below it" width="880">

**Sound effects.** Made by the app itself, nothing to download:

| Sound | Plays |
|---|---|
| whoosh | just before each punch-in, so the zoom lands on it |
| pop | on each emoji |
| boom | on the clip's loudest moment |

**Your own sounds** go in the sounds folder (**Open the sounds folder**). A
file plays when its name is said, just after the word: `bruh.mp3` on "bruh",
`no way.wav` on "no way", `lets go.mp3` on "let's go". A file named `whoosh`,
`pop` or `boom` replaces that sound. Your own sounds come first, at most eight
effects a clip, never closer than 1.2 seconds apart, and a sound longer than
four seconds is cut off.

**Reactions from your library** (since v1.34.0, off by default). Press **Open
the reactions folder**: it holds one subfolder per mood, and the subfolder's
name is the mood. `funny`, `scared`, `hype`, `fail` and `shock` are made for
you, and any other name works too (`rage/` listens for "rage" and "raging").
Put meme images (PNG, JPG, WebP or GIF) and sounds in them.

Each clip then gets **at most one** file, on its loudest moment. The mood is
picked from the clip's own words: its title, why it ranked and what is said in
it. A clip whose words fit no mood gets nothing, rather than a meme on the
wrong moment. Images pop up for under two seconds, over the gameplay on a
webcam-over-gameplay clip and small in the top-left corner on a face clip,
never over the face. A sound plays under the clip, and any effect too close to
it gives way.

Press **React** in the player (or **E**) to see what a clip got, preview any
file in the library and **Put it in**, or choose **None** and **Take it off**.
The clip renders again with everything else kept, and what you chose stays
through later renders.

All three folders belong to the channel profile, like the logo. Music alone
does not encode the picture again, so it adds about a second a clip.

---

## 5. Copying the look of a video you like

At the top of the Edit box, paste a link to a Short, a Reel or a TikTok you
like (or **choose a file**) and press **Copy its look**. It takes a minute or
two: the video downloads, then:

- **measured:** its length, how often the picture cuts and how fast it talks.
  A cut every three seconds or quicker turns punch-ins on; fast talk with
  little silence turns pause cuts on.
- **looked at:** five frames go to your AI provider, if it can see images
  (Gemini, OpenAI, Claude, OpenRouter, Groq's vision model or an Ollama model
  that sees). It reads the caption style, font, colours, place and size,
  whether there are emoji, and whether a title stays on top.

Everything it finds lands on the same switches you would flip by hand, listed
under the result, so nothing is hidden and anything can be changed after.
Switches your prompt's words set are left alone and marked *your words win*.
**Make my clips about 24s too** adds the example's length to the prompt.
**Save it** keeps the look by name for this channel profile; it shows as a chip
under the box, one click to put back, **×** to remove.

Without a provider that can see, the pace and length are still copied, and the
result says why the captions were not.

---

## 6. Setting it all in words

Everything above can be said in the prompt, and **the words win** over the
switches. The switch the words decided shows a *set by your words* tag; to
change it, change the words.

| Say | Does |
|---|---|
| `comic captions`, `captions in punch` | that caption style |
| `yellow captions at the top in bebas` | the font, colours and placement (read by your AI model, since v1.26.0) |
| `no captions`, `subtitles off` | no captions |
| `keep the pauses`, `no jump cuts` | no pause cuts |
| `cut the pauses`, `remove the dead air` | pause cuts on |
| `no zooms`, `no punch-ins` | no punch-ins |
| `add emoji` / `no emoji` | emoji on or off |
| `add b-roll` / `no b-roll` | B-roll on or off |
| `add my logo` / `no logo` | your logo on or off |
| `title at the top`, `title card` / `no title on screen` | the clip's title across the top, all the way through, or not |
| `no hook line`, `remove the hook text` | no hook line over the first seconds; captions stay |
| `no black box`, `no caption box` | an outline instead of the dark box behind the text |
| `big captions`, `small subtitles`, `huge captions` | caption size |
| `add background music`, `quiet music`, `loud music` / `no music` | music from your folder, and how loud |
| `sound effects`, `meme sounds`, `sfx` / `no sound effects` | sound effects on or off |
| `louder voice`, `hear me over the game` / `way louder voices` / `no voice boost` | voices lifted over the game a little, a lot, or not |
| `follow the action`, `zoom in on the fights` / `no action zooms` | zooms toward the on-screen action (gameplay alone) |
| `reaction memes`, `memes from my library` / `no reactions` | a reaction from your library on each clip's big moment |

These combine with everything else the prompt understands: *"30 second clips,
follow my face, comic captions, keep the pauses"*.

The switches under Render are remembered on this PC, per channel profile, so
your usual caption style is already picked next time.

---

## 7. Fixing a misheard word, the title, or the webcam

Whisper gets names wrong. Open the clip, press **Captions** in the player's
rail (or **C**), and the box holds the captions as one line of text. Type it as
it should read and press **Burn in again**.

<img src="../assets/screenshots/13-captions.png" alt="The clip player with the Fix the captions panel open" width="880">

- Words you **keep** stay exactly where they were said.
- Words you **change or add** take the time of the words they replace.
- The **cuts don't change**: they follow what was actually said, so deleting
  an "um" from the text doesn't bring back a pause.
- **Reset** puts back what Whisper heard.

The clip is rendered again from the downloaded video, on the same span with
the same edit, so the video it came from has to still be on this PC. Trimming a
clip gives it a new span and new words, so a trim drops any fixes; fix the
captions after the trim, not before. A caption height or a frame you set by
hand is different: a trim keeps both.

The Captions button only appears on clips made with captions on, in v1.19.0 or
later.

**The words across the top.** Press **Text** (or **W**). Choose **Hook line**
(over the first seconds), **Title, whole clip**, or **None**, rewrite the words
if you like, and press **Burn in again**. Captions, frame and trim are kept.

**Your own text** (since v1.40.0). In the same panel, **Add text** puts a box of your own on
the clip: your Twitch name along the bottom, a meme line, a note. Each box has
its own place (top to bottom, left to right), size, font, colour, and the
seconds it is up. **Now** fills in the second the player is on; leave
*Until* empty to keep it up to the end. Up to eight boxes a clip. Tick **Put
this text on every clip in this run** and the run's other clips are made
again in the background with the same boxes. The boxes are drawn even with
captions off.

<img src="../assets/screenshots/18-text.png" alt="The clip player with the Text panel open: the hook line, then two boxes of your own, a Twitch name in purple Bebas Neue along the bottom for the whole clip and NO WAY in huge yellow Bangers low down from 6 to 10 seconds, burned into the clip beside it" width="880">

**The webcam.** On a webcam-over-gameplay clip, press **Frame** (or **R**) and
switch to **Mark the webcam**. Drag a box over your webcam in the source
picture. The clip renders again with exactly that box as the face panel. Tick
**Use this webcam for every clip in this run** and the run's other clips are
made again in the background with it, so a webcam the automatic search keeps
missing is found once, by you. **Back to automatic** goes back to searching.

---

## 8. Why a clip ranked where it did

Every clip card shows up to six bars under its title, and the model's own sentence
on why the moment works:

<img src="../assets/screenshots/03-clips.png" alt="Six clips from a What Remains of Edith Finch stream, five in view: each with its rank and score, the webcam stacked over the game, comic captions and a logo burned in, the Hook, Moment, Look, Energy and Pace bars, and the reason it ranked" width="880">

| Bar | Measures | From |
|---|---|---|
| **Hook** | How hard the first line stops a scroll | the model |
| **Moment** | How strong the moment is as a whole | the model |
| **Look** | How the frames came across to a stranger: the first second, whether the payoff is visible, whether it stands alone | the vision judge |
| **Energy** | How loud its peak is against the rest of the video | the audio |
| **Pace** | How quickly the talking starts | the words |
| **Chat** | How hard the stream's chat reacted, against its usual pace. Only on a YouTube stream whose chat replay was busy enough to read | the chat replay |

These are the app's predictions. Once clips are on your YouTube channel,
**How your Shorts did** at the top of the library says which of them actually
went with views, and every card shows its views.

A bar is only drawn when it was actually measured. A video with no usable
audio has no Energy bar rather than an empty one, and a video with no chat has
no Chat bar.

<img src="../assets/screenshots/05-boost.png" alt="Boost on the #2 clip: a Worth a look scorecard, 69 out of 100, with its reason, the five bars with their numbers, a note and what the edit did, then the game it is filed under and the title options, best first" width="880">

Open **Boost** on a clip for the numbers, a grade, a few plain notes (*"A quiet
beat before the payoff"*, *"Slow first seconds cost it points"*), and a line
saying what the edit did to it:

| Grade | Score |
|---|---|
| Top pick | 85 and up |
| Strong | 70–84 |
| Worth a look | 55–69 |
| Long shot | under 55 |

Read the bars together. **Strong moment, weak hook** means the clip is good but
opens flat: post it with a strong cover line, or trim the start. **Strong hook,
weak moment** opens well and may not hold people to the end.

**Sort** above the grid reorders each run: *Ranked*, *Strongest hook*, *Most
energy* or *Shortest first*.

Clips from exact spans you typed (`cut 14:45 to 15:30`) were never ranked, so
they have no score and no bars. Clips from older runs get their scorecard the
next time the library loads, from the numbers they already carried.

---

## 9. What it costs, and when it doesn't run

Each clip is listened to again, for seconds rather than hours, and encoded
once more. On a CPU that adds roughly the render time again; on an NVIDIA GPU,
very little. Switch captions off and untick the edit under Render and a run
takes exactly as long as it did before v1.19.0. The progress bar shows it as
its own stage, **Captions**.

It is skipped, and the clip keeps its plain render, when:

- the clip has **no speech**: nothing to caption, no pauses to find;
- **faster-whisper isn't installed**, when running from source with only
  `requirements.txt`;
- the **ffmpeg** in use was built without **libass**, the library that draws
  the captions. Every published build is checked for this before release;
  from source, `ffmpeg -filters | grep subtitles` tells you.

Every clip made **before v1.19.0** keeps its original look, even when trimmed.
Only new runs are edited.
