# ClipMint privacy policy

_Last updated: 29 December 2026_

ClipMint is a free desktop app that turns long videos into Shorts.
It is made by Parth Bhadana. This policy covers the ClipMint app for Windows,
macOS and Linux, the source code at
[github.com/kleZ799/clipmint](https://github.com/kleZ799/clipmint), and the
website at [clipmint.dev](https://clipmint.dev/).

The short version: **ClipMint has no servers and no accounts.** Everything it
stores stays on your own computer. The developer never receives your videos,
your YouTube data or your sign-in.

## ClipMint uses YouTube API Services

If you choose to connect a YouTube channel, ClipMint uses **YouTube API
Services** to upload your clips to that channel. By connecting, you agree to
the [YouTube Terms of Service](https://www.youtube.com/t/terms). Google's use
of your information is covered by the
[Google Privacy Policy](http://www.google.com/policies/privacy).

Connecting YouTube is optional. ClipMint works fully without it.

## Google user data ClipMint accesses

When you press **Connect YouTube**, your browser opens Google's own sign-in
page. ClipMint never sees your Google password. Google asks you to allow two
permissions, and this is all the Google user data ClipMint can access:

- **An OAuth sign-in token** for each channel you choose to connect, which
  Google issues so the app can act for you within the two permissions below.
  You can connect more than one channel.
- **Each connected channel's name, ID, handle (like @yourname) and profile
  picture.**
- **Your channel's list of uploads**, and the **view, like and comment counts
  and publish date** of the videos on it.
- **The privacy status** of a video ClipMint has just uploaded for you.

The two permissions:

| Permission | What ClipMint does with it |
| --- | --- |
| Manage your YouTube videos (`youtube.upload`) | Uploads a clip when you press **Upload to YouTube**, with the title, description, tags, category, audience setting and schedule you can see and edit in the app. It never uploads anything by itself. |
| View your YouTube account (`youtube.readonly`) | Shows the name, handle and profile picture of each channel you connected, so you can tell them apart and check that clips go to the right one. After an upload, reads back that one video's privacy status to tell you if YouTube kept it private. Reads your channel's list of uploads and the view, like and comment counts of the videos that are your ClipMint clips, so the app can show how each one did and learn which kinds of clip do well on your channel. |

ClipMint does not delete, edit or comment on anything on your channel. It does
not read your watch history, subscriptions, analytics or any other videos.

## How ClipMint uses Google user data

ClipMint uses Google user data only to provide the features you can see in
the app:

- **Uploading:** the sign-in token is used to upload the clips you choose,
  when you press **Upload to YouTube** or confirm **Upload all**.
- **Showing the right channel:** each channel's name, handle and picture are
  shown in Settings and on the upload form, where you pick the channel a clip
  goes to, so you can check where clips will go.
- **Checking an upload:** a new video's privacy status is read back once, to
  tell you if YouTube kept it private.
- **Showing how your clips did:** your list of uploads is matched against
  your ClipMint clips, and their view, like and comment counts are shown on
  each clip and used, on your computer only, to learn which kinds of clip do
  well on your channel.

ClipMint does not use Google user data for advertising, does not sell it, and
does not use it to develop, improve or train AI or machine-learning models.
Google user data is never sent to an AI provider, to the developer or to
anyone else.

ClipMint never offers payment, rewards or any other incentive for watching,
liking, sharing, subscribing to or commenting on YouTube videos, and never
buys, sells or trades views or other engagement. The counts it reads are only
shown to you, about your own clips.

ClipMint's use and transfer of information received from Google APIs adheres
to the [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy),
including the Limited Use requirements.

## How ClipMint protects Google user data

- **It stays on your computer.** ClipMint has no server. The sign-in token
  and everything else it keeps from Google is stored only in ClipMint's
  settings folder on your own computer, inside your user account's profile.
  The developer never receives it.
- **Only your user account can read the token.** It is written to your
  account's private application-data folder, and on macOS and Linux the file
  is set so that only your user account can read it (permissions `600`).
- **Encrypted in transit.** ClipMint only talks to Google over HTTPS (TLS),
  to Google's own sign-in, token and YouTube API addresses.
- **A protected sign-in.** Signing in uses Google's OAuth 2.0 with PKCE, in
  your own browser, and the answer comes back only to ClipMint on your own
  computer (`localhost`). ClipMint never sees or stores your password.
- **The least access needed.** ClipMint asks for upload and read-only access
  only. It cannot delete, edit or comment on anything on your channel.
- **Deleted when you're done.** Disconnecting gives the permission back to
  Google and deletes the token at once; the other data is deleted on the
  schedule below.

## What ClipMint stores, and where

Everything below is stored **only on your computer**, in ClipMint's settings
folder (`%APPDATA%\ClipMint` on Windows, `~/Library/Application Support/ClipMint`
on macOS, `~/.config/ClipMint` on Linux) or beside your clips:

- **Your Google sign-in tokens** (`youtube_accounts.json`), one for each
  channel you connect, which let ClipMint upload without asking you to sign
  in every time. Each stays until you disconnect that channel. If you add
  **channel profiles**, each profile's tokens, logo and
  view-check note are kept in its own folder (`profiles/<id>` in the settings
  folder), and the profile's name in the settings file.
- **Each connected channel's name, ID, handle and profile picture**, kept in
  the same file. The picture is downloaded once, when you connect, and stored
  there so the app can show it without contacting Google each time. ClipMint
  refreshes all of these from YouTube at least every 30 days, or deletes them.
- **A record of each upload**: the video's ID, when it was uploaded and its
  privacy setting and which channel it went to, saved with that clip so the app can show "On YouTube" and
  open it in Studio. ClipMint deletes these once they are 30 days old, the
  next time it starts.
- **How each of your clips did on YouTube**: its video's ID, views, likes,
  comments and publish date, saved with that clip. Clips you uploaded
  yourself are found by matching their title against your channel's list of
  uploads; the list is used for that match and not kept. The numbers are
  refreshed each time the app checks (at most every six hours, or when you
  press **Check now**) and deleted once they are 30 days old without a
  refresh. What the app concludes from them is worked out afresh each time
  from the numbers it has, and never stored.
- **Your upload choices** (privacy, category, made-for-kids), kept in the app
  window's local storage so the form remembers them.
- **Your caption style and edit choices**, kept the same way.
- **Whether to ask you to follow along**: whether you clicked one of the
  follow buttons or hid the strip, and whether you pressed Subscribe on the
  card shown after a run, kept the same way. It never leaves your computer,
  and the app never learns whether you actually subscribed.
- **Whether to ask you for feedback**: how many runs have made clips, and
  whether you have already picked a way to give feedback, kept the same way,
  so the app knows when to ask and when to stop. It never leaves your
  computer.
- **Spare Gemini keys, an OpenRouter key and a Claude key**, if you add them, in the
  settings file beside your other API keys. They stay until you remove them.
- **Which Ollama model to use, and where its server is**, if you choose
  Ollama, in the same settings file.
- **Your Pexels and Pixabay keys**, if you add them for B-roll, in the
  settings file. Each stays until you remove it in Settings.
- **The app window's own storage**, in a `webview` folder inside the settings
  folder: your interface choices (theme, language, the edit boxes, the channel
  profile) and the window's browser cache. It never leaves your computer.
- **What is worked out from a video used where it is**, such as its transcript,
  in the `picked` folder inside the settings folder. The video itself is not
  copied. It stays until you delete that folder.
- **Your logo**, if you upload one, in the settings folder. It stays until
  you remove it in Settings.
- **Your music and sound files**, if you add any, in the `music` and `sounds`
  folders inside the settings folder (or the channel profile's folder). They
  are mixed into your clips on your computer and never uploaded anywhere.
- **Planned TikTok and Instagram posts**, if you press **Remind me**: the
  clip's file name and title, the platform and the time, in `post_plan.json`
  in the settings folder. Each is deleted a week after its time, or when you
  remove it.
- **Saved looks and saved prompts**, if you save any: the edit settings and
  the example's length, and the prompt text, in the app window's local
  storage. They never leave your computer.
- **Your reaction images and sounds**, if you add any, in the `reactions`
  folder inside the settings folder (or the channel profile's folder). They are
  put into your clips on your computer and never uploaded anywhere.
- **Example videos**, if you use **Copy its look** with a link: the video is
  downloaded to the app's upload folder (`examples`), the same way a video you
  give it to clip is.
- **How busy a stream's chat was**, second by second, when the video you gave
  it was a YouTube stream with a public chat replay. ClipMint downloads the
  replay from YouTube the same way it downloads the video, counts how many
  messages arrived each second, and deletes the replay straight away. Only
  those counts are kept, in a small file beside the downloaded video. No
  viewer's name or message is kept, and none is ever sent anywhere, including
  to the AI provider.

ClipMint does not use cookies, and it does not track you. The YouTube sign-in
cookies feature, used only to *download* videos when YouTube asks for proof
you're not a bot, reads cookies on your own computer and passes them only to
YouTube.

**An anonymous launch count, only if you say yes.** ClipMint has no accounts,
so the author cannot otherwise see how many people use it. When this is on, the
app sends one count each time it starts. It carries a random ID made once on
your computer, the app version, your operating system's name and the time. It
does not carry your name, email, address, YouTube or Google details, videos,
clips, API keys, file names, or anything you type. The ID is not tied to
anything you have entered. The receiving code does not store your IP address or log
requests. Like any website, the hosting service sees the connection, and
that is outside this code. The app asks once, the answer is off by default, and
you can change it in Settings at any time. A count is not sent at all until
the author has set up the receiving end; until then the question is not shown.

Why it exists: it is the only way the author can tell whether people use
ClipMint enough to keep building it. Nothing else is measured.

## Who your information is shared with

- **The developer:** nothing, unless you choose to send feedback. ClipMint
  has no server, and the app itself never sends the developer anything.
- **Feedback, only if you choose to give it.** The app asks how your clips
  came out after some runs. If you tap a star or **Quick form**, a Google
  Form opens in your browser with that rating and your operating system
  (Windows, Mac or Linux) already filled in; no answer reaches the developer until you press
  **Submit** there. If you type a message in the card above your clips, or
  under a run that failed, the form opens with that message filled in too. A
  failed run's error is typed there for you, and a report of a problem ends
  with the ClipMint version; you can change or delete any of it first. As with
  any pre-filled form, Google receives what is filled in when the page opens,
  even if you never press Submit. The form is anonymous unless you type an email, and the
  answers go to the developer through Google Forms, under the
  [Google Privacy Policy](https://policies.google.com/privacy). **On GitHub**
  opens GitHub's issue page instead, where what you write is public.
- **Google and YouTube:** your clips and their details go to YouTube when you
  upload, and to Google when you sign in.
- **The AI provider you choose** (Google Gemini, Groq, OpenRouter, OpenAI, Anthropic's Claude, or a custom service you set up, such as DeepSeek), using your
  own API key, or Ollama, which needs no key: the clip's transcript text, a few still frames from each clip,
  the source video's title and description, and what you type in the
  **What to make** box, so it can understand what you asked for, pick moments
  and write titles. The box is read once you stop typing, not on every key.
  If you use **Copy its look**, five still frames of the example video are
  also sent, so it can read the caption style; nothing else about it is. When a clip is spoken in Hindi, its words are also sent so
  the captions can be written in Roman script. Nothing from your Google account or YouTube channel is ever
  sent to an AI provider. OpenRouter passes each request on to the model
  you picked there (by default, whichever of its free models is up), under
  [OpenRouter's privacy policy](https://openrouter.ai/privacy) and that
  model maker's; free models may be run by providers who keep prompts.
  Claude requests go to Anthropic, under
  [Anthropic's privacy policy](https://www.anthropic.com/legal/privacy). If
  Claude declines a request, Anthropic may answer it with another of its own
  models; it does not leave Anthropic.
  A custom service goes to the address you entered in Settings, under that
  service's own privacy policy. ClipMint does not check or know that policy, so
  read it before you use a service for your videos.
  With Ollama, all of this goes to the Ollama server you set, which is normally
  on your own computer, so none of it leaves the computer. If you point it at a
  server on another machine, it goes there.
- **Pexels**, only if you add a Pexels key and tick **B-roll**: a search of
  one to three words for each cutaway (for example "city at night"), sent
  with your own key, and the stock video it finds downloaded to your
  computer. Nothing you said, no frame of your video and nothing from your
  Google account is sent.
- **Pixabay**, only if you add a Pixabay key and tick **B-roll**, and only for
  a cutaway Pexels could not fill (or every cutaway, if you have no Pexels
  key): the same one-to-three-word search, sent with your own key, and the
  stock video it finds downloaded to your computer. Each search is kept on
  your computer for a day, so repeating it sends nothing.
- **GitHub:** the app checks GitHub for updates and for a newer copy of its
  writing guide. These requests carry no personal data.

ClipMint does not sell or rent anything to anyone.

## How to disconnect and delete your data

- **In the app:** Settings → **Post to your channel** → **Disconnect**, beside
  the channel. ClipMint gives that channel's permission back to Google and
  immediately deletes its sign-in token, its details and picture, and its
  upload records and view counts. **Disconnect all** does this for every
  connected channel. With several channels or channel profiles, only the
  disconnected channel's records go. Removing a profile
  (Settings → **Channel profile** → **Remove**) does the same for it first,
  then deletes its folder.
- **At Google:** remove ClipMint at
  [security.google.com/settings/security/permissions](https://security.google.com/settings/security/permissions).
  The next time ClipMint tries to use the permission, it finds it withdrawn and
  deletes the token and channel details. Upload records are deleted once they
  are 30 days old, the next time ClipMint starts.
- **By hand:** delete the ClipMint settings folder listed above. That removes
  everything ClipMint has stored.

Videos you uploaded stay on YouTube until you delete them in YouTube Studio,
because they are yours.

## The website

The website, [clipmint.dev](https://clipmint.dev/), counts its visitors with
[GoatCounter](https://www.goatcounter.com/). It sets no cookies and doesn't
follow you to other sites. For each page view it records totals per hour or
day: which page, the site that linked to it, your browser, your screen width
and your country, worked out from your IP address. The IP address itself is
not kept, and the totals can't be tied back to one person. GoatCounter's own
policy is at [goatcounter.com/help/privacy](https://www.goatcounter.com/help/privacy).

The app has nothing to do with this counter and sends it nothing.

The home page has a one-minute video about ClipMint, hosted on YouTube. Until
you press play it is only a picture served by clipmint.dev itself, so nothing
is loaded from YouTube or Google. When you press play, YouTube's player loads
from youtube-nocookie.com, and from then on Google's
[privacy policy](https://policies.google.com/privacy) applies to it.

## Children

ClipMint is not directed at children under 13. When you upload, the app asks
you to answer YouTube's "made for kids" question for each video.

## Changes

If this policy changes, the new version is published in this file, and the
change is visible in the repository's history.

## Contact

Questions about privacy: **parthbhadana57@gmail.com**, or open an issue at
[github.com/kleZ799/clipmint/issues](https://github.com/kleZ799/clipmint/issues).
