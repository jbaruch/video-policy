"""Mac queue entry point. Run inside the job directory with enrolled dependencies.

Input names are fixed by operation. stdout carries one JSON result or refusal.
No caller supplies a script, model path or executable.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "talk-shorts" / "scripts"


def run(argv: list[str]) -> dict:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("transcribe").add_argument("--window", nargs=2, type=float)
    for action in ("faces", "sheet"):
        p = actions.add_parser(action)
        p.add_argument("start", type=float)
        p.add_argument("end", type=float)
        if action == "faces":
            p.add_argument("--within")
    for action in ("make-qr", "verify"):
        actions.add_parser(action).add_argument("url")
    args = parser.parse_args(argv)
    python = [sys.executable, "-E", "-s", "-B"]
    if args.action == "transcribe":
        cmd = [*python, str(SCRIPTS / "transcribe.py"), "video.mp4", "--output", "words.json"]
        if args.window:
            cmd.extend(["--window", *map(str, args.window)])
    elif args.action in ("faces", "sheet"):
        cmd = [
            *python,
            str(SCRIPTS / "measure.py"),
            args.action,
            "video.mp4",
            "--start",
            str(args.start),
            "--end",
            str(args.end),
        ]
        if args.action == "faces":
            cmd.extend(["--work", "measure"])
            if args.within:
                cmd.extend(["--within", args.within])
        else:
            cmd.extend(["--spec", "regions.json", "--output", "sheet.jpg"])
    elif args.action == "make-qr":
        cmd = ["swift", str(SCRIPTS / "vision.swift"), "make-qr", args.url, "qr.png"]
    else:
        cmd = [
            *python,
            str(SCRIPTS / "verify.py"),
            "video.mp4",
            "--spec",
            "spec.json",
            "--url",
            args.url,
            "--work",
            "review",
        ]
    done = subprocess.run(cmd, check=False, capture_output=True, text=True)
    # verify returns structured failed checks on stdout even on exit 1.
    if done.returncode and args.action != "verify":
        raise ValueError("video-helper-failed")
    result = json.loads(done.stdout)
    if not isinstance(result, dict):
        raise TypeError("invalid-helper-result")
    if done.returncode and not result.get("failures"):
        raise ValueError("video-helper-failed")
    return result


if __name__ == "__main__":
    try:
        print(json.dumps(run(sys.argv[1:])))
    except (KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError):
        print(json.dumps({"ok": False, "code": "video-preparation-failed"}))
