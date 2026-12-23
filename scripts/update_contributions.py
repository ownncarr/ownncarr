#!/usr/bin/env python3
"""Refresh the marked README section using GitHub's public issue search."""
import json
import os
import re
import sys
import time
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

START = "<!-- OSS-TRACKER:START -->"
END = "<!-- OSS-TRACKER:END -->"
ROOT = Path(__file__).resolve().parents[1]
USER = os.getenv("PROFILE_USER", "ownncarr")
TOKEN = os.getenv("GH_TOKEN", "")
CUTOFF = date.fromisoformat("2026-12-01")
NAME_PATTERN = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


def api_search(query, page=1):
    params = urlencode({"q": query, "per_page": 100, "page": page,
                        "sort": "created", "order": "asc"})
    headers = {"Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28",
               "User-Agent": "profile-oss-tracker"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    for attempt in range(4):
        try:
            with urlopen(Request("https://api.github.com/search/issues?" + params,
                                 headers=headers), timeout=45) as res:
                data = json.load(res)
            if not data.get("incomplete_results", False):
                return data
            error = RuntimeError("GitHub returned incomplete results")
        except (HTTPError, URLError, TimeoutError) as exc:
            error = exc
            if isinstance(exc, HTTPError) and exc.code not in (403, 429, 500, 502, 503, 504):
                raise
        if attempt < 3:
            time.sleep(5 * (2 ** attempt))
    raise RuntimeError(f"Search failed; existing README preserved: {error}")


def search_all(query, start=date(2008, 1, 1), end=None):
    """Split by creation date when needed to respect the 1,000 result cap."""
    end = end or date.today()
    ranged = f"{query} created:{start.isoformat()}..{end.isoformat()}"
    first = api_search(ranged)
    total = first["total_count"]
    if total > 1000:
        if start == end:
            raise RuntimeError("More than 1,000 results in one day; cannot safely enumerate.")
        middle = start + (end - start) // 2
        return search_all(query, start, middle) + search_all(
            query, middle + timedelta(days=1), end)
    out = list(first["items"])
    for page in range(2, (total + 99) // 100 + 1):
        out.extend(api_search(ranged, page)["items"])
    if len({i["id"] for i in out}) != total:
        raise RuntimeError("Search changed during pagination; retry later.")
    return out


def normalize(item, kind):
    url = item["html_url"]
    p = urlsplit(url)
    parts = p.path.strip("/").split("/")
    if p.scheme != "https" or p.netloc.lower() != "github.com" or len(parts) != 4:
        raise ValueError("Unexpected GitHub item URL")
    repo = "/".join(parts[:2])
    number = int(parts[3])
    if not NAME_PATTERN.fullmatch(repo) or number <= 0:
        raise ValueError("Unexpected repository or item number")
    expected_path = "pull" if kind == "pr" else "issues"
    if parts[2] != expected_path:
        raise ValueError("Unexpected GitHub item type")
    if repo.split("/")[0].lower() == USER.lower():
        return None
    if kind == "pr":
        when = item["pull_request"].get("merged_at") or item.get("closed_at")
    else:
        if item.get("state_reason") not in (None, "completed"):
            return None
        when = item.get("closed_at")
    if not when:
        raise ValueError("Missing contribution completion date; preserving README.")
    if date.fromisoformat(when[:10]) < CUTOFF:
        return None
    return {"repo": repo, "number": number,
            "url": f"https://github.com/{repo}/{expected_path}/{number}",
            "kind": kind, "when": when or ""}


def render(items):
    unique = {(i["repo"].lower(), i["kind"], i["number"]): i
              for i in items if i is not None}
    groups = defaultdict(list)
    for i in unique.values():
        groups[i["repo"]].append(i)
    prs = sum(i["kind"] == "pr" for i in unique.values())
    issues = len(unique) - prs
    if not groups:
        return ""
    rows = ["## Open source contributions", "",
            f"**{len(groups)}** external repositories &nbsp; · &nbsp; "
            f"**{prs}** merged pull requests &nbsp; · &nbsp; "
            f"**{issues}** completed issues", ""]
    if groups:
        rows.extend(["| Repository | Merged PRs | Completed issues | Recent work |",
                     "| :--- | ---: | ---: | :--- |"])
        for repo, entries in sorted(groups.items(),
            key=lambda pair: (-sum(i["kind"] == "pr" for i in pair[1]),
                              -len(pair[1]), pair[0].lower())):
            entries.sort(key=lambda i: (i["when"], i["number"]), reverse=True)
            links = " · ".join(
                f"[{'PR' if i['kind'] == 'pr' else 'Issue'} #{i['number']}]({i['url']})"
                for i in entries[:4])
            pr_count = sum(i["kind"] == "pr" for i in entries)
            rows.append(f"| [{repo}](https://github.com/{repo}) | {pr_count} | "
                        f"{len(entries) - pr_count} | {links} |")
    rows.extend(["", "<sub>Automatically updated daily. Contributions completed since December 1, 2026 (UTC), in public repositories outside my own account only. "
                 "Issues are those I authored or was assigned to and that were closed as completed; "
                 "this does not necessarily mean I personally implemented the fix.</sub>"])
    return "\n".join(rows)


def replace_section(readme, body):
    if readme.count(START) != 1 or readme.count(END) != 1:
        raise ValueError("README must contain exactly one pair of tracker markers.")
    before, rest = readme.split(START, 1)
    if END not in rest:
        raise ValueError("Tracker markers are out of order.")
    _, after = rest.split(END, 1)
    section = body + "\n" if body else ""
    return before + START + "\n" + section + END + after


def main():
    if not re.fullmatch(r"[A-Za-z0-9-]+", USER):
        raise ValueError("Invalid GitHub username.")
    queries = [
        (f"is:pr is:merged is:public author:{USER} merged:>={CUTOFF.isoformat()}", "pr"),
        (f"is:issue is:closed is:public reason:completed author:{USER} closed:>={CUTOFF.isoformat()}", "issue"),
        (f"is:issue is:closed is:public reason:completed assignee:{USER} closed:>={CUTOFF.isoformat()}", "issue"),
    ]
    items = []
    for query, kind in queries:
        items.extend(normalize(i, kind) for i in search_all(query))
    path = ROOT / "README.md"
    original = path.read_text(encoding="utf-8")
    updated = replace_section(original, render(items))
    if updated != original:
        path.write_text(updated, encoding="utf-8")
    print("Contribution section synchronized.")


if __name__ == "__main__":
    main()
