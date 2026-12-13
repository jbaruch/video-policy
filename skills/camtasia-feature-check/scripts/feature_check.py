#!/usr/bin/env python3
"""Report agentic-camtasia releases and open enhancements newer than the wishlist.

Usage: feature_check.py [--wishlist PATH]

PATH defaults to ../references/wishlist.json beside this script. The wishlist is
JSON schema_version 1: {"schema_version": 1, "source": "<owner>/<repo>",
"checkedThrough": "<semver>", "items": [{"id", "want", "status"}]}. Status is
"wanted" (the source cannot do it yet), "available" (the source supports it and
the shorts pipeline has not adopted it) or "adopted". This plugin owns the file; it changes only through a
reviewed video-policy PR.

The script reads the source repository with the authenticated `gh` CLI: stable
vX.Y.Z GitHub releases, CHANGELOG.md at the newest such tag, and open issues
labelled enhancement. It writes nothing.

Stdout is one JSON object: schema_version 1, owner video-policy-feature-check,
ok, source, checkedThrough, latest, newReleases [{version, notes}] (ascending,
notes are that version's CHANGELOG section), openEnhancements [{number, title,
url}], wanted and available [{id, want}] and wake_agent (true when newReleases is nonempty).
Exit 0 on success; 1 when gh fails, the wishlist is invalid or the changelog is
unreadable, with a JSON error on stderr; 2 on usage errors.
"""

from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

DEFAULT_WISHLIST = Path(__file__).resolve().parent.parent / "references" / "wishlist.json"
STATUSES = frozenset({"wanted", "available", "adopted"})
TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
SECTION = re.compile(r"^## (\d+\.\d+\.\d+)\b.*$", re.MULTILINE)
GH_TIMEOUT = 60


def version(text: str, pattern: re.Pattern[str] = SEMVER) -> tuple[int, int, int] | None:
    match = pattern.match(text)
    return (int(match[1]), int(match[2]), int(match[3])) if match else None


def read_wishlist(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    items = data.get("items") if isinstance(data, dict) else None
    if (
        not isinstance(data, dict)
        or data.get("schema_version") != 1
        or not isinstance(data.get("source"), str)
        or version(str(data.get("checkedThrough", ""))) is None
        or not isinstance(items, list)
    ):
        raise ValueError(
            f"{path}: expected wishlist schema_version 1 with source and checkedThrough"
        )
    ids = set()
    for item in items:
        if (
            not isinstance(item, dict)
            or set(item) != {"id", "want", "status"}
            or item["status"] not in STATUSES
            or item["id"] in ids
        ):
            raise ValueError(
                f"{path}: each item needs a unique id, want and status in {sorted(STATUSES)}"
            )
        ids.add(item["id"])
    return data


def gh(*args: str) -> Any:
    try:
        result = subprocess.run(
            ["gh", "api", *args],
            capture_output=True,
            text=True,
            check=True,
            timeout=GH_TIMEOUT,
        )
    except FileNotFoundError as exc:
        raise ValueError("install and authenticate the gh CLI") from exc
    except subprocess.CalledProcessError as exc:
        raise ValueError(f"gh api {args[0]} failed: {exc.stderr.strip()}") from exc
    return json.loads(result.stdout)


def releases(source: str) -> list[tuple[tuple[int, int, int], str]]:
    pages = gh("--paginate", "--slurp", f"repos/{source}/releases?per_page=100")
    found = []
    for page in pages:
        for release in page:
            parsed = version(release.get("tag_name", ""), TAG)
            if parsed and not release.get("draft") and not release.get("prerelease"):
                found.append((parsed, release["tag_name"]))
    return sorted(found)


def changelog_sections(text: str) -> dict[str, str]:
    marks = list(SECTION.finditer(text))
    return {
        mark[1]: text[
            mark.end() : marks[i + 1].start() if i + 1 < len(marks) else len(text)
        ].strip()
        for i, mark in enumerate(marks)
    }


def check(wishlist: dict[str, Any]) -> dict[str, Any]:
    source = wishlist["source"]
    baseline = version(wishlist["checkedThrough"]) or (0, 0, 0)
    tags = releases(source)
    newer = [(parsed, tag) for parsed, tag in tags if parsed > baseline]
    notes: dict[str, str] = {}
    if newer:
        content = gh(f"repos/{source}/contents/CHANGELOG.md?ref={newer[-1][1]}")
        notes = changelog_sections(base64.b64decode(content["content"]).decode("utf-8"))
    issues = gh(f"repos/{source}/issues?state=open&labels=enhancement&per_page=100")
    latest = tags[-1][1][1:] if tags else None
    return {
        "schema_version": 1,
        "owner": "video-policy-feature-check",
        "ok": True,
        "source": source,
        "checkedThrough": wishlist["checkedThrough"],
        "latest": latest,
        "newReleases": [{"version": tag[1:], "notes": notes.get(tag[1:], "")} for _, tag in newer],
        "openEnhancements": [
            {"number": issue["number"], "title": issue["title"], "url": issue["html_url"]}
            for issue in issues
            if "pull_request" not in issue
        ],
        **{
            status: [
                {"id": item["id"], "want": item["want"]}
                for item in wishlist["items"]
                if item["status"] == status
            ]
            for status in ("wanted", "available")
        },
        "wake_agent": bool(newer),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--wishlist", type=Path, default=DEFAULT_WISHLIST)
    args = parser.parse_args(argv)
    try:
        report = check(read_wishlist(args.wishlist))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
