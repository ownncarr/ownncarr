#!/usr/bin/env python3
"""Generate repository-hosted cards from public GitHub data (standard library only).

Stars and language bytes cover owned, public, non-fork repositories. PRs and
issues are lifetime authored public totals. Commits use GitHub commit search
over the past 365 days, whose indexing differs from the contribution calendar.
Fetch everything before writing so API failures preserve the previous cards.
"""
import json
import os
import re
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
USER = os.getenv("PROFILE_USER", "ownncarr")
COLORS = ["#91a7fa", "#6ed9c2", "#e6b878", "#d1b9ee", "#9dd7f5", "#f2a6b3"]


def api(path, **params):
    url = "https://api.github.com/" + path
    if params:
        url += "?" + urlencode(params)
    headers = {"Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28",
               "User-Agent": "profile-statistics"}
    if os.getenv("GH_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GH_TOKEN']}"
    for attempt in range(4):
        try:
            with urlopen(Request(url, headers=headers), timeout=45) as response:
                data = json.load(response)
            if not isinstance(data, dict) or not data.get("incomplete_results"):
                return data
            error = RuntimeError("Incomplete search results")
        except (HTTPError, URLError, TimeoutError) as exc:
            error = exc
            if isinstance(exc, HTTPError) and exc.code not in (403, 429, 500, 502, 503, 504):
                raise
        if attempt < 3:
            time.sleep(5 * 2 ** attempt)
    raise RuntimeError(f"Statistics refresh failed; previous cards preserved: {error}")


def collect(now):
    repositories = []
    page = 1
    while True:
        batch = api(f"users/{USER}/repos", type="owner", per_page=100, page=page)
        repositories.extend(r for r in batch if not r["fork"] and not r["private"])
        if len(batch) < 100:
            break
        page += 1
    languages = Counter()
    for repo in repositories:
        languages.update(api(f"repos/{repo['full_name']}/languages"))
    since = (now - timedelta(days=365)).date().isoformat()
    stats = [
        ("Stars earned", sum(r["stargazers_count"] for r in repositories)),
        ("Public commits · past 365 days", api("search/commits", q=f"author:{USER} is:public committer-date:>={since}", per_page=1)["total_count"]),
        ("Public pull requests · all time", api("search/issues", q=f"is:pr is:public author:{USER}", per_page=1)["total_count"]),
        ("Public issues · all time", api("search/issues", q=f"is:issue is:public author:{USER}", per_page=1)["total_count"]),
        ("Public repositories · excluding forks", len(repositories)),
    ]
    return stats, languages


def text(x, y, value, size=14, color="#c9d5e5", extra=""):
    return f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" {extra}>{escape(str(value))}</text>'


def card(title, description, content, now):
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="480" height="270" '
            'viewBox="0 0 480 270" role="img" aria-labelledby="title desc">\n'
            f'<title id="title">{escape(title)}</title>\n'
            f'<desc id="desc">{escape(description)}</desc>\n'
            '<rect x="1" y="1" width="478" height="268" rx="14" fill="#111c2c" stroke="#36465e"/>\n'
            '<path d="M22 1H458" stroke="#6ed9c2" stroke-width="2"/>\n'
            '<g font-family="system-ui, -apple-system, Segoe UI, sans-serif">\n'
            + text(24, 38, title, 20, "#91a7fa", 'font-weight="600"') + '\n'
            + content + '\n'
            + text(24, 249, f"Updated {now:%Y-%m-%d %H:%M} UTC", 11, "#8ea5c0")
            + '\n</g>\n</svg>\n')


def render_stats(stats, now):
    content = []
    for index, (label, value) in enumerate(stats):
        y = 78 + index * 32
        content.append(text(24, y, label))
        content.append(text(454, y, f"{value:,}", 16, "#f2f5fc", 'text-anchor="end" font-weight="600"'))
    return card("GitHub statistics", "; ".join(f"{k}: {v}" for k, v in stats), "\n".join(content), now)


def render_languages(languages, now):
    # Show the top six with percentages relative to ALL detected language bytes.
    total = sum(languages.values())
    content = [text(24, 61, "Owned public repositories · excluding forks", 12, "#8ea5c0")]
    for index, (name, count) in enumerate(sorted(languages.items(), key=lambda item: (-item[1], item[0]))[:6]):
        y = 87 + index * 25
        share = count / total if total else 0
        content.append(f'<circle cx="29" cy="{y - 5}" r="4" fill="{COLORS[index]}"/>')
        content.append(text(42, y, name))
        content.append(f'<rect x="220" y="{y - 10}" width="160" height="7" rx="3" fill="#263c50"/>')
        content.append(f'<rect x="220" y="{y - 10}" width="{share * 160:.2f}" height="7" rx="3" fill="{COLORS[index]}"/>')
        content.append(text(454, y, f"{share:.1%}", 13, extra='text-anchor="end"'))
    if not total:
        content.append(text(24, 114, "No language data available yet."))
    description = "Language shares by bytes, including all detected languages in the denominator. "
    description += "; ".join(f"{k}: {v} bytes" for k, v in sorted(languages.items()))
    return card("Repository languages", description, "\n".join(content), now)


def main():
    if not re.fullmatch(r"[A-Za-z0-9-]+", USER):
        raise ValueError("Invalid GitHub username")
    now = datetime.now(timezone.utc)
    stats, languages = collect(now)
    outputs = {"github-stats.svg": render_stats(stats, now),
               "top-languages.svg": render_languages(languages, now)}
    for name, content in outputs.items():
        path = ROOT / "assets" / name
        temporary = path.with_suffix(".tmp")
        temporary.write_text(content, encoding="utf-8")
        temporary.replace(path)
    print("GitHub statistics cards synchronized.")


if __name__ == "__main__":
    main()
