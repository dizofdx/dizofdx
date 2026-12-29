#!/usr/bin/env python3
"""Update the Latest Releases & Activity block in README.md from public GitHub API data."""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

OWNER = os.environ.get("GITHUB_REPOSITORY_OWNER", "dizofdx")
README_PATH = Path("README.md")
START_MARKER = "<!-- RELEASES:START -->"
END_MARKER = "<!-- RELEASES:END -->"
MAX_RELEASES = 8


def api_get(url: str) -> object:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{OWNER}-profile-updater",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def has_readme(owner: str, repo: str) -> bool:
    try:
        api_get(f"https://api.github.com/repos/{owner}/{repo}/readme")
        return True
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return False
        raise


def sanitize_line(text: str, limit: int = 120) -> str:
    clean = " ".join((text or "").replace("\r", " ").replace("\n", " ").split())
    clean = clean.replace("|", "\\|")
    if len(clean) > limit:
        clean = clean[: limit - 1].rstrip() + "…"
    return clean


def fetch_updates() -> tuple[list[dict], list[dict]]:
    repos = api_get(
        f"https://api.github.com/users/{OWNER}/repos?per_page=100&sort=pushed&type=owner"
    )
    if not isinstance(repos, list):
        raise RuntimeError("Unexpected repos API payload")

    releases: list[dict] = []
    recent_pushes: list[dict] = []

    for repo in repos:
        name = repo.get("name", "")
        if not name or name.lower() == OWNER.lower():
            continue
        if repo.get("private") or repo.get("archived"):
            continue
        if not has_readme(OWNER, name):
            continue

        pushed_at = (repo.get("pushed_at") or "")[:10]
        description = sanitize_line(repo.get("description") or "")
        recent_pushes.append(
            {
                "name": name,
                "url": repo.get("html_url", f"https://github.com/{OWNER}/{name}"),
                "date": pushed_at,
                "description": description,
            }
        )

        try:
            rel = api_get(f"https://api.github.com/repos/{OWNER}/{name}/releases/latest")
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                continue
            raise

        if isinstance(rel, dict) and rel.get("tag_name") and not rel.get("draft"):
            pub = (rel.get("published_at") or "")[:10]
            releases.append(
                {
                    "name": name,
                    "tag": rel["tag_name"],
                    "url": rel.get("html_url", ""),
                    "date": pub,
                    "description": description,
                }
            )

    releases.sort(key=lambda r: (r["date"], r["name"].lower()), reverse=True)
    recent_pushes.sort(key=lambda r: (r["date"], r["name"].lower()), reverse=True)
    return releases[:MAX_RELEASES], recent_pushes[:MAX_RELEASES]


def build_block(releases: list[dict], recent_pushes: list[dict]) -> str:
    lines: list[str] = []
    if releases:
        for rel in releases:
            desc = f" · {rel['description']}" if rel["description"] else ""
            lines.append(
                f"- [{rel['name']} `{rel['tag']}`]({rel['url']}) — `{rel['date']}`{desc}"
            )
    else:
        lines.append("_No published releases yet._")

    if recent_pushes:
        lines.append("")
        lines.append("<details>")
        lines.append("<summary>Recent repository updates</summary>")
        lines.append("")
        for item in recent_pushes:
            desc = f" — {item['description']}" if item["description"] else ""
            lines.append(f"- [`{item['date']}`] [{item['name']}]({item['url']}){desc}")
        lines.append("")
        lines.append("</details>")

    return "\n".join(lines)


def main() -> int:
    if not README_PATH.exists():
        print("README.md not found", file=sys.stderr)
        return 1

    releases, recent_pushes = fetch_updates()
    new_block = f"{START_MARKER}\n{build_block(releases, recent_pushes)}\n{END_MARKER}"

    original = README_PATH.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"{re.escape(START_MARKER)}.*?{re.escape(END_MARKER)}",
        flags=re.DOTALL,
    )
    if not pattern.search(original):
        print("Markers not found in README.md", file=sys.stderr)
        return 1

    updated = pattern.sub(lambda _m: new_block, original, count=1)
    if updated == original:
        print("README.md is already up to date.")
        return 0

    README_PATH.write_text(updated, encoding="utf-8")
    print(f"Updated README.md with {len(releases)} releases and {len(recent_pushes)} repos.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
