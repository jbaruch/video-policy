from __future__ import annotations

import base64
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/camtasia-feature-check/scripts"))
import feature_check  # noqa: E402

CHANGELOG = """# Changelog

## 0.75.0 — 2026-12-20

### Added

- Automatic dynamic-caption fitting.

## 0.74.0 — 2026-12-15

### Fixed

- Something small.

## 0.73.0 — 2026-12-10

- Baseline.
"""


def wishlist(**changes) -> dict:
    data = {
        "schema_version": 1,
        "source": "jbaruch/agentic-camtasia",
        "checkedThrough": "0.73.0",
        "items": [
            {"id": "caption-auto-fit", "want": "Auto fit", "status": "wanted"},
            {"id": "slide-zoom", "want": "Zoom", "status": "available"},
            {"id": "done", "want": "Done", "status": "adopted"},
        ],
    }
    data.update(changes)
    return data


def fake_gh(release_tags, issues=()):
    calls = []

    def run(command, **_):
        calls.append(command)
        path = next(arg for arg in command if arg.startswith("repos/"))
        if "/releases" in path:
            page = [
                {"tag_name": tag, "draft": tag == "v9.9.9", "prerelease": tag.endswith("-rc1")}
                for tag in release_tags
            ]
            payload = [page]
        elif "/contents/CHANGELOG.md" in path:
            payload = {"content": base64.b64encode(CHANGELOG.encode()).decode()}
        else:
            payload = list(issues)
        return subprocess.CompletedProcess(command, 0, json.dumps(payload), "")

    return run, calls


class FeatureCheckTests(unittest.TestCase):
    def test_new_releases_carry_their_changelog_sections_in_order(self) -> None:
        issues = [
            {"number": 8, "title": "Mattes", "html_url": "https://x/8"},
            {"number": 9, "title": "A PR", "html_url": "https://x/9", "pull_request": {}},
        ]
        run, calls = fake_gh(
            ["v0.72.0", "v0.73.0", "v0.75.0", "v0.74.0", "v9.9.9", "v1.0.0-rc1"], issues
        )
        with patch.object(feature_check.subprocess, "run", side_effect=run):
            report = feature_check.check(wishlist())
        self.assertTrue(report["wake_agent"])
        self.assertEqual(report["latest"], "0.75.0")
        self.assertEqual([r["version"] for r in report["newReleases"]], ["0.74.0", "0.75.0"])
        self.assertIn("Automatic dynamic-caption fitting.", report["newReleases"][1]["notes"])
        self.assertNotIn("Baseline", report["newReleases"][1]["notes"])
        self.assertEqual(
            report["openEnhancements"], [{"number": 8, "title": "Mattes", "url": "https://x/8"}]
        )
        self.assertEqual(report["wanted"], [{"id": "caption-auto-fit", "want": "Auto fit"}])
        self.assertEqual(report["available"], [{"id": "slide-zoom", "want": "Zoom"}])
        changelog_call = next(c for c in calls if any("CHANGELOG" in a for a in c))
        self.assertTrue(any(a.endswith("?ref=v0.75.0") for a in changelog_call))

    def test_nothing_new_skips_the_changelog_and_does_not_wake(self) -> None:
        run, calls = fake_gh(["v0.72.0", "v0.73.0"])
        with patch.object(feature_check.subprocess, "run", side_effect=run):
            report = feature_check.check(wishlist())
        self.assertFalse(report["wake_agent"])
        self.assertEqual(report["newReleases"], [])
        self.assertEqual(report["latest"], "0.73.0")
        self.assertFalse(any(any("CHANGELOG" in a for a in c) for c in calls))

    def test_invalid_wishlists_refuse(self) -> None:
        cases = [
            wishlist(schema_version=2),
            wishlist(checkedThrough="latest"),
            wishlist(items=[{"id": "a", "want": "A", "status": "maybe"}]),
            wishlist(items=[{"id": "a", "want": "A", "status": "wanted"}] * 2),
            wishlist(items=[{"id": "a", "want": "A"}]),
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "wishlist.json"
            for data in cases:
                path.write_text(json.dumps(data))
                with self.subTest(data=data), self.assertRaises(ValueError):
                    feature_check.read_wishlist(path)

    def test_shipped_wishlist_is_valid(self) -> None:
        data = feature_check.read_wishlist(feature_check.DEFAULT_WISHLIST)
        self.assertEqual(data["source"], "jbaruch/agentic-camtasia")

    def test_cli_reports_gh_failures_as_json(self) -> None:
        failure = subprocess.CalledProcessError(1, ["gh"], "", "HTTP 401: Bad credentials")
        stderr = io.StringIO()
        with (
            patch.object(feature_check.subprocess, "run", side_effect=failure),
            contextlib.redirect_stderr(stderr),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(feature_check.main([]), 1)
        self.assertIn("Bad credentials", json.loads(stderr.getvalue())["error"])
        with patch.object(feature_check.subprocess, "run", side_effect=FileNotFoundError):
            with contextlib.redirect_stderr(io.StringIO()) as missing:
                self.assertEqual(feature_check.main([]), 1)
        self.assertIn("install and authenticate", missing.getvalue())


if __name__ == "__main__":
    unittest.main()
