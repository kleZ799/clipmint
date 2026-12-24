"""How many times ClipMint has been downloaded, from GitHub's own counts.

    python site/downloads.py

The site build writes this number into the home page, and pages.yml rebuilds on
a schedule so it keeps up. Reading it here rather than in the visitor's browser
means the page still makes no request to GitHub.
"""
import json
import os
import re
import urllib.request

API = "https://api.github.com/repos/kleZ799/clipmint/releases?per_page=100&page={page}"


def total_downloads() -> int | None:
    """Every release's app files added up, or None when GitHub can't say."""
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "site-build"}
    if token := os.environ.get("GITHUB_TOKEN"):   # CI shares its address, so it needs the higher limit
        headers["Authorization"] = f"Bearer {token}"
    total = 0
    try:
        for page in range(1, 51):
            request = urllib.request.Request(API.format(page=page), headers=headers)
            with urllib.request.urlopen(request, timeout=30) as response:
                releases = json.load(response)
            # The README text files that ship beside the app are not downloads of it.
            total += sum(asset["download_count"] for release in releases for asset in release["assets"]
                         if not asset["name"].endswith(".txt"))
            if len(releases) < 100:
                break
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return total or None


def fill(page: str, total: int | None) -> str:
    """Puts the count into every data-downloads number. None keeps what is written there."""
    if not total:
        return page
    return re.sub(r"(<b[^>]*\bdata-downloads\b[^>]*>)[\d,]+", lambda m: f"{m[1]}{total:,}", page)


if __name__ == "__main__":
    print(total_downloads())
