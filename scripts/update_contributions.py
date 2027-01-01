#!/usr/bin/env python3
"""Refresh the marked README section using GitHub's public issue search."""
import json
import os
import re
import sys
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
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
    expected_path = "pull" if kind in ("pr", "open_pr") else "issues"
    if parts[2] != expected_path:
        raise ValueError("Unexpected GitHub item type")
    if repo.split("/")[0].lower() == USER.lower():
        return None
    if kind == "pr":
        when = item["pull_request"].get("merged_at") or item.get("closed_at")
    elif kind == "open_pr":
        if item.get("state") != "open" or item["pull_request"].get("merged_at"):
            return None
        when = item.get("created_at")
    elif kind == "open_issue":
        if item.get("state") != "open":
            return None
        when = item.get("created_at")
    elif kind == "closed_issue":
        if item.get("state") != "closed":
            return None
        when = item.get("closed_at")
    else:
        raise ValueError("Unknown contribution type")
    if not when:
        raise ValueError("Missing contribution date; preserving README.")
    if date.fromisoformat(when[:10]) < CUTOFF:
        return None
    return {"repo": repo, "number": number,
            "url": f"https://github.com/{repo}/{expected_path}/{number}",
            "kind": kind, "when": when or "", "draft": bool(item.get("draft")),
            "state_reason": item.get("state_reason")}


def render(items, checked_at=None):
    # Items can change state during searches. Prefer merged/closed over open.
    unique = {}
    for i in items:
        if i is None:
            continue
        key = (i["repo"].lower(), "issue" if i["kind"] in ("open_issue", "closed_issue") else "pr", i["number"])
        if key not in unique or i["kind"] in ("pr", "closed_issue"):
            unique[key] = i
    groups = defaultdict(list)
    for i in unique.values():
        groups[i["repo"].lower()].append(i)
    checked_at = checked_at or datetime.now(timezone.utc)
    status = (f"<sub>Last checked: {checked_at:%Y-%m-%d %H:%M} UTC · "
              f"Scheduled hourly · [Workflow runs](https://github.com/{USER}/{USER}/actions/workflows/oss-tracker.yml)</sub>")
    opened = sum(i["kind"] == "open_pr" for i in unique.values())
    merged = sum(i["kind"] == "pr" for i in unique.values())
    open_issues = sum(i["kind"] == "open_issue" for i in unique.values())
    closed_issues = sum(i["kind"] == "closed_issue" for i in unique.values())
    rows = ["## Open source contributions", "", status, "",
            f"**{len(groups)}** external repositories &nbsp; · &nbsp; "
            f"**{opened}** open PRs &nbsp; · &nbsp; "
            f"**{merged}** merged PRs &nbsp; · &nbsp; "
            f"**{open_issues}** open issues &nbsp; · &nbsp; "
            f"**{closed_issues}** closed issues", "",
            "| Repository | Open PRs | Merged PRs | Open issues | Closed issues | Recent work |",
            "| :--- | ---: | ---: | ---: | ---: | :--- |"]
    for _, entries in sorted(groups.items(),
        key=lambda pair: (-sum(i["kind"] == "open_pr" for i in pair[1]),
                          -sum(i["kind"] == "open_issue" for i in pair[1]),
                          -sum(i["kind"] == "pr" for i in pair[1]),
                          -len(pair[1]), pair[0])):
        entries.sort(key=lambda i: (i["kind"] in ("open_pr", "open_issue"), i["when"], i["number"]),
                     reverse=True)
        repo = entries[0]["repo"]
        links = []
        for i in entries[:6]:
            if i["kind"] == "open_pr":
                label = "Draft PR" if i.get("draft") else "Open PR"
            elif i["kind"] == "pr":
                label = "Merged PR"
            elif i["kind"] == "open_issue":
                label = "Open issue"
            elif i.get("state_reason") == "completed":
                label = "Completed issue"
            elif i.get("state_reason") == "not_planned":
                label = "Not planned issue"
            elif i.get("state_reason") == "duplicate":
                label = "Duplicate issue"
            else:
                label = "Closed issue"
            links.append(f"[{label} #{i['number']}]({i['url']})")
        open_count = sum(i["kind"] == "open_pr" for i in entries)
        merged_count = sum(i["kind"] == "pr" for i in entries)
        open_issue_count = sum(i["kind"] == "open_issue" for i in entries)
        closed_issue_count = sum(i["kind"] == "closed_issue" for i in entries)
        rows.append(f"| [{repo}](https://github.com/{repo}) | {open_count} | "
                    f"{merged_count} | {open_issue_count} | {closed_issue_count} | {' · '.join(links)} |")
    if not groups:
        rows.extend(["", "No matching public contributions in this reporting period."])
    rows.extend(["", "<sub>Public repositories outside my account; "
                 "open PRs and issues created, PRs merged, or issues closed since December 1, 2026 (UTC). "
                 "Issues are those I authored or was assigned to; closure does not necessarily mean I fixed them.</sub>"])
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
        (f"is:pr is:open is:public author:{USER}", "open_pr"),
        (f"is:pr is:merged is:public author:{USER} merged:>={CUTOFF.isoformat()}", "pr"),
        (f"is:issue is:open is:public author:{USER}", "open_issue"),
        (f"is:issue is:open is:public assignee:{USER}", "open_issue"),
        (f"is:issue is:closed is:public author:{USER} closed:>={CUTOFF.isoformat()}", "closed_issue"),
        (f"is:issue is:closed is:public assignee:{USER} closed:>={CUTOFF.isoformat()}", "closed_issue"),
    ]
    items = []
    for query, kind in queries:
        items.extend(normalize(i, kind) for i in search_all(
            query, start=CUTOFF if kind in ("open_pr", "open_issue") else date(2008, 1, 1)))
    path = ROOT / "README.md"
    original = path.read_text(encoding="utf-8")
    updated = replace_section(original, render(items))
    if updated != original:
        path.write_text(updated, encoding="utf-8")
    print("Contribution section synchronized.")


if __name__ == "__main__":
    main()
