"""Build ClipMint's GitHub Pages site into _site/.

    pip install markdown
    python site/build.py

The home page is written by hand. The privacy page is rendered from PRIVACY.md
at the repo root, so the policy Google's consent screen links to can never
drift from the one in the repo -- there is only one copy of the words. The
comparison page and the engineering case study are rendered from docs/ the same
way, so GitHub and the site always say the same thing.

It also writes robots.txt, sitemap.xml and llms.txt, the files search engines
and AI assistants read first.

Google's OAuth consent screen and YouTube's API audit both link to these pages,
which is why they live on clipmint.dev rather than github.com: Google only
accepts links on a domain the app's owner has verified, and it refused
github.io as a third-party host.
"""
import html
import re
import runpy
import shutil
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
OUT = ROOT / "_site"

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{description}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="article">
<meta property="og:site_name" content="ClipMint">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{description}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{base}og.png">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="icon.png">
<link rel="stylesheet" href="style.css">
</head>
<body>
<header class="top">
  <div class="wrap bar">
    <a class="brand" href="./"><img src="icon.png" alt="" width="28" height="28">ClipMint</a>
    <nav class="links" aria-label="Pages">
      <a href="./#features">Features</a>
      <a href="compare.html">Compare</a>
      <a href="gaming-clips.html">Game streams</a>
      <a href="case-study.html">Case study</a>
      <a href="privacy.html">Privacy</a>
    </nav>
    <!-- The same header as the home page. -->
    <div class="bar-end">
      <a class="maker-chip" href="./#maker" title="Built by Parth Bhadana"><img src="avatar.jpg" alt="" width="26" height="26"><span>Parth Bhadana</span></a>
      <a class="icon-btn" href="https://github.com/kleZ799/clipmint" aria-label="ClipMint on GitHub"><svg aria-hidden="true"><use href="icons.svg#github"/></svg></a>
      <a class="btn primary sm" href="./#download">Download</a>
    </div>
  </div>
</header>
<main class="wrap">
<article class="doc">
{body}
</article>
</main>
<footer>
  <div class="wrap foot">
    <span class="brand small"><img src="icon.png" alt="" width="20" height="20">ClipMint</span>
    <nav aria-label="Footer">
      <a href="./">Home</a>
      <a href="privacy.html">Privacy policy</a>
      <a href="https://www.youtube.com/t/terms">YouTube Terms of Service</a>
      <a href="https://github.com/kleZ799/clipmint/blob/main/{source}">This page on GitHub</a>
    </nav>
    <span class="copy">© Parth Bhadana · PolyForm Shield licence</span>
  </div>
</footer>
<!-- Visitor counts: GoatCounter, no cookies, counts only. See privacy.html. -->
<script data-goatcounter="https://clipmint.goatcounter.com/count" async src="//gc.zgo.at/count.js"></script>
</body>
</html>
"""


# The site's address comes from the app's version.py, so the app's privacy link
# and the site can't disagree. Read by path: importing the package would pull in
# the whole pipeline, and this runs in CI with only `markdown` installed.
BASE = runpy.run_path(str(ROOT / "shorts_generator" / "version.py"))["SITE_URL"]

# Pages rendered from markdown in the repo: (output, source, title, description).
DOCS = [
    ("privacy.html", "PRIVACY.md", "Privacy policy — ClipMint",
     "How ClipMint handles your data, including the YouTube data it uses to upload clips."),
    ("compare.html", "docs/compare.md", "ClipMint vs Opus Clip, Klap and Vizard — free AI clip generators compared",
     "An honest comparison of AI clip generators for YouTube Shorts, Reels and TikTok: price, "
     "free-plan limits, privacy and public source code, including where other tools do more."),
    ("case-study.html", "docs/case-study.md", "How ClipMint is built — an engineering case study by Parth Bhadana",
     "Architecture, the hard problems and the measured results behind ClipMint, a desktop AI video "
     "clipper built with Python, FastAPI, Whisper, OpenCV, ffmpeg and LLMs."),
    ("gaming-clips.html", "docs/gaming-clips.md", "Turn GTA 6 streams into YouTube Shorts, free — ClipMint",
     "A free clip maker for GTA VI and other game streams: finds your best reactions, "
     "stacks your webcam over gameplay at 9:16, burns in captions and uploads to YouTube. No watermark."),
]

# Screenshots the home page shows: (published name, file in assets/screenshots).
SHOTS = {
    "shot-create.webp": "01-create.png",
    "shot-clips.webp": "03-clips.png",
    "shot-performance.webp": "16-performance.png",
    "shot-frame.webp": "15-frame.png",
    "shot-upload-all.webp": "11-upload-all.png",
    "shot-upload.webp": "09-youtube-upload.png",
    "shot-connected.webp": "17-connected.png",
    "shot-progress.webp": "02-progress.png",
    "shot-trim.webp": "04-player-trim.png",
    "shot-boost.webp": "05-boost.png",
    "shot-reels.webp": "07-reels.png",
    "shot-edit.webp": "12-edit.png",
    "shot-fixcap.webp": "13-captions.png",
    "shot-broll.webp": "14-logo-and-broll.png",
    "shot-text.webp": "18-text.png",
    "shot-zoom.webp": "19-zoom.png",
}

LLMS = """# ClipMint

> ClipMint is a free, source-available (PolyForm Shield) desktop app for Windows, macOS and Linux that turns
> long videos (podcasts, interviews, vlogs, tutorials, gaming videos and stream VODs) into
> captioned vertical YouTube Shorts, Instagram Reels and TikToks on the user's own PC. It is a
> free alternative to Opus Clip, Klap and Vizard with no subscription, no credits, no watermark
> and no account. Built by Parth Bhadana.

Transcription runs locally with faster-whisper; the video never leaves the computer unless the
user presses Upload. An LLM (Gemini, Groq, OpenRouter, OpenAI or Claude, on the user's own key) ranks moments by
rules for each kind of video, a vision model checks the best ones, and ffmpeg renders 9:16 clips
with word-by-word captions, dead air cut and a crop that follows whoever is talking. It writes
titles and tags, uploads to YouTube on a schedule, and reads how the user's own Shorts did to tune its
ranking when a permutation test says the pattern is real.

## Pages

- [Home and download]({base}): what it does, screenshots, downloads for all three platforms
- [Comparison]({base}compare.html): ClipMint vs Opus Clip, Klap, Vizard and open-source clippers
- [Clipping game streams]({base}gaming-clips.html): GTA VI and other game streams into Shorts, webcam over gameplay
- [Engineering case study]({base}case-study.html): architecture, hard problems, measured results
- [Privacy policy]({base}privacy.html)

## Video

- [ClipMint in 60 seconds](https://www.youtube.com/watch?v=1VNC4W-8ls8): "Free Opus Clip Alternative That Runs on Your PC", a stream turned into ranked, captioned vertical clips

## Source

- [GitHub repository](https://github.com/kleZ799/clipmint): code, and a README with every feature
- [HOW_IT_WORKS.md](https://github.com/kleZ799/clipmint/blob/main/HOW_IT_WORKS.md): module-by-module walkthrough
- [Latest release](https://github.com/kleZ799/clipmint/releases/latest)

## Author

- Parth Bhadana: [GitHub](https://github.com/kleZ799), [LinkedIn](https://www.linkedin.com/in/parth-bhadana-530014202/), parthbhadana57@gmail.com
"""


def render_doc(source: str) -> str:
    text = (ROOT / source).read_text(encoding="utf-8")
    body = markdown.markdown(text, extensions=["tables", "fenced_code"])
    # Tables are wider than a phone; let them scroll inside the page instead of
    # making the whole page scroll sideways.
    body = re.sub(r"<table>", '<div class="table-scroll"><table>', body)
    body = body.replace("</table>", "</table></div>")
    # The docs link to each other as .md so the links work on GitHub; here they
    # are .html pages beside this one.
    for out, src, _, _ in DOCS:
        body = body.replace(f'href="{Path(src).name}"', f'href="{out}"')
    return body


def main() -> None:
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir()

    for name in ("style.css", "home.css", "home.js", "icons.svg"):
        shutil.copy2(SITE / name, OUT / name)
    # The home page's absolute links (canonical, share card, structured data)
    # are written as {base} so they follow SITE_URL.
    index = (SITE / "index.html").read_text(encoding="utf-8")
    (OUT / "index.html").write_text(index.replace("{base}", BASE), encoding="utf-8")
    shutil.copy2(ROOT / "assets" / "icon.png", OUT / "icon.png")
    shutil.copy2(ROOT / "assets" / "screenshots" / "01-create.png", OUT / "screenshot.png")
    shutil.copy2(ROOT / "assets" / "screenshots" / "09-youtube-upload.png", OUT / "upload.png")
    shutil.copy2(ROOT / "assets" / "screenshots" / "15-frame.png", OUT / "frame.png")
    # The home page shows the app's screenshots at most ~1200px wide; the 2880px
    # originals would make it a 15 MB page, so it gets 1600px WebP copies.
    from PIL import Image
    for out, name in SHOTS.items():
        with Image.open(ROOT / "assets" / "screenshots" / name) as im:
            im = im.convert("RGB")
            if im.width > 1600:
                im = im.resize((1600, round(im.height * 1600 / im.width)), Image.LANCZOS)
            im.save(OUT / out, "WEBP", quality=82, method=6)
    for name in ("avatar.jpg", "hero-short.jpg"):
        shutil.copy2(SITE / name, OUT / name)
    # The poster for the YouTube video on the home page, so nothing loads from YouTube until play.
    shutil.copy2(ROOT / "assets" / "showcase" / "promo-thumb.jpg", OUT / "promo-thumb.jpg")
    shutil.copy2(ROOT / "assets" / "showcase" / "clipmint-showcase.mp4", OUT / "showcase.mp4")
    shutil.copy2(ROOT / "assets" / "showcase" / "clipmint-showcase-poster.jpg", OUT / "showcase.jpg")
    # The hero slider's animated feature demos, a 7-second loop and its poster each.
    for demo in (ROOT / "assets" / "showcase" / "slides").iterdir():
        shutil.copy2(demo, OUT / demo.name)    # The caption samples on the home page use the fonts the app burns in.
    (OUT / "fonts").mkdir()
    for font in (ROOT / "assets" / "fonts").iterdir():   # the fonts and their OFL licences
        shutil.copy2(font, OUT / "fonts" / font.name)

    # The card shown when a link to the site is shared.
    shutil.copy2(ROOT / "assets" / "social-preview.png", OUT / "og.png")

    for out, source, title, description in DOCS:
        page = PAGE
        for key, value in (("{title}", html.escape(title)), ("{description}", html.escape(description)),
                           ("{url}", BASE + out), ("{base}", BASE), ("{source}", source)):
            page = page.replace(key, value)
        (OUT / out).write_text(page.replace("{body}", render_doc(source)), encoding="utf-8")

    (OUT / "llms.txt").write_text(LLMS.replace("{base}", BASE), encoding="utf-8")
    # Every crawler is welcome, AI ones included: being read is the point.
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {BASE}sitemap.xml\n", encoding="utf-8")
    urls = [BASE] + [BASE + out for out, *_ in DOCS]
    (OUT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"  <url><loc>{u}</loc></url>\n" for u in urls)
        + "</urlset>\n", encoding="utf-8")

    # Serve the files as they are; nothing here is a Jekyll site.
    (OUT / ".nojekyll").write_text("", encoding="utf-8")

    for f in sorted(OUT.iterdir()):
        print(f"  {f.name}")
    print(f"built {OUT}")


if __name__ == "__main__":
    main()
