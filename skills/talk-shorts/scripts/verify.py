#!/usr/bin/env python3
"""Check a rendered short against its take spec and shownotes link.

Usage:
  verify.py RENDER --spec SPEC --url URL --work DIR

RENDER is short-build's MP4 and SPEC its spec.json (schema_version 1, whose
take sets the expected length). Checks: one video stream of CANVAS pixels, an
audio stream, a duration within DURATION_TOLERANCE seconds of the take plus the
END_CARD seconds short-build's template plays after it, and URL
decoded by vision.swift from the header QR (a frame at the middle of the short)
and from the end-card QR (END_OFFSET seconds before the end). It writes review
frames into DIR as hook.png (HOOK_OFFSET seconds in), middle.png and end.png,
replacing earlier ones.

Stdout is one JSON object with schema_version 1, owner video-policy-verify,
ok, duration, failures (strings naming each failed check) and frames (paths).
Exit 0 when every check passes, 1 when a check fails or the render cannot be
read (a JSON error on stderr), 2 on usage errors. Needs ffmpeg, ffprobe and swift.
"""

from __future__ import annotations

import argparse
from fractions import Fraction
import json
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any, Callable, Sequence

OWNER = "video-policy-verify"
CANVAS = (1080, 1920)
DURATION_TOLERANCE = Fraction(15, 100)
END_CARD = Fraction(5, 2)
HOOK_OFFSET = 1.0
END_OFFSET = 1.0
TOOL_TIMEOUT = 10 * 60
VISION = Path(__file__).resolve().with_name("vision.swift")

Runner = Callable[[list[str]], str]


class Refusal(ValueError):
    """The render cannot be checked; the message says what to change."""


def tool(command: list[str]) -> str:
    if shutil.which(command[0]) is None:
        raise Refusal(f"{command[0]} is not installed; install it and rerun")
    try:
        done = subprocess.run(
            command, capture_output=True, text=True, check=False, timeout=TOOL_TIMEOUT
        )
    except subprocess.TimeoutExpired as exc:
        raise Refusal(f"{command[0]} did not finish in {TOOL_TIMEOUT} seconds") from exc
    if done.returncode != 0:
        raise Refusal(f"{command[0]} failed: {done.stderr.strip()[-600:]}")
    return done.stdout


def take_seconds(spec_path: Path) -> Fraction:
    try:
        take = json.loads(spec_path.read_text(encoding="utf-8"))["take"]
        return Fraction(str(take["end"])) - Fraction(str(take["start"]))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise Refusal(f"cannot read the take from {spec_path}: {exc}") from exc


def probe(render: Path, run: Runner) -> dict[str, Any]:
    out = run(
        [
            "ffprobe", "-v", "error", "-show_entries",
            "format=duration:stream=codec_type,width,height", "-of", "json", str(render),
        ]
    )  # fmt: skip
    try:
        data = json.loads(out)
        return {"streams": data["streams"], "duration": Fraction(data["format"]["duration"])}
    except (ValueError, KeyError, TypeError) as exc:
        raise Refusal(f"ffprobe could not read {render}; re-render it") from exc


def frame(render: Path, at: float, output: Path, run: Runner) -> Path:
    output.unlink(missing_ok=True)
    run(
        [
            "ffmpeg", "-v", "error", "-y", "-ss", f"{max(at, 0):.3f}", "-i", str(render),
            "-frames:v", "1", str(output),
        ]
    )  # fmt: skip
    if not output.is_file():
        raise Refusal(f"ffmpeg wrote no frame at {at:.3f} s of {render}")
    return output


def payloads(images: list[Path], run: Runner) -> dict[str, list[str]]:
    try:
        rows = json.loads(run(["swift", str(VISION), "qr", *map(str, images)]))
        return {row["file"]: row.get("payloads", []) for row in rows}
    except (ValueError, KeyError, TypeError) as exc:
        raise Refusal("vision.swift returned no QR rows; run it by hand to see why") from exc


def verify(args: argparse.Namespace, run: Runner) -> dict[str, Any]:
    if not args.render.is_file():
        raise Refusal(f"no render at {args.render}; run short-build first")
    expected = take_seconds(args.spec) + END_CARD
    facts = probe(args.render, run)
    duration: Fraction = facts["duration"]
    failures: list[str] = []
    videos = [s for s in facts["streams"] if s.get("codec_type") == "video"]
    if len(videos) != 1 or (videos[0].get("width"), videos[0].get("height")) != CANVAS:
        failures.append(f"expected one {CANVAS[0]}x{CANVAS[1]} video stream")
    if not any(s.get("codec_type") == "audio" for s in facts["streams"]):
        failures.append("the render has no audio stream")
    if abs(duration - expected) > DURATION_TOLERANCE:
        failures.append(
            f"duration {float(duration):.3f} s differs from the take and end card's "
            f"{float(expected):.3f} s"
        )
    args.work.mkdir(parents=True, exist_ok=True)
    length = float(duration)
    hook = frame(args.render, HOOK_OFFSET, args.work / "hook.png", run)
    middle = frame(args.render, length / 2, args.work / "middle.png", run)
    end = frame(args.render, length - END_OFFSET, args.work / "end.png", run)
    found = payloads([middle, end], run)
    for name, image in (("header", middle), ("end-card", end)):
        if args.url not in found.get(str(image), []):
            failures.append(f"the {name} QR in {image.name} does not decode to {args.url}")
    return {
        "ok": not failures,
        "duration": round(length, 3),
        "failures": failures,
        "frames": [str(hook), str(middle), str(end)],
    }


def main(argv: Sequence[str] | None = None, run: Runner = tool) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("render", type=Path)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        result = verify(args, run)
    except (Refusal, OSError) as exc:
        print(json.dumps({"ok": False, "owner": OWNER, "error": str(exc)}), file=sys.stderr)
        return 1
    print(json.dumps({"schema_version": 1, "owner": OWNER, **result}))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
