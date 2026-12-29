"""Mac queue entry point. Run inside the job directory with enrolled dependencies.

Input names are fixed by operation. stdout carries one JSON result or refusal.
No caller supplies a script, model path or executable.
"""

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL.with_name(SKILL.name.removesuffix("mac-camtasia") + "talk-shorts") / "scripts"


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
            start, end = args.window
            if not (0 <= start < end and math.isfinite(end)):
                return {
                    "ok": False,
                    "error": "Use finite recording seconds with 0 <= window start < window end.",
                }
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
    if done.returncode:
        if args.action == "verify" and done.stdout:
            result = json.loads(done.stdout)
            if result.get("ok") is False and result.get("failures"):
                return result
        try:
            detail = json.loads(done.stderr).get("error")
        except (AttributeError, ValueError):
            detail = None
        return {
            "ok": False,
            "error": detail[:512]
            if isinstance(detail, str)
            else "Check the enrolled helper and its inputs.",
        }
    result = json.loads(done.stdout)
    if not isinstance(result, dict):
        raise TypeError("invalid-helper-result")
    if args.action == "make-qr" and result.get("output") == "qr.png":
        result["ok"] = True
    if result.get("ok") is not True:
        raise ValueError("invalid-helper-result")
    return result


if __name__ == "__main__":
    try:
        receipt = run(sys.argv[1:])
    except (KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError):
        receipt = {"ok": False, "error": "Check the enrolled helper and its inputs."}
    print(json.dumps(receipt))
    if receipt["ok"] is False:
        print("Mac media preparation failed. See the structured result.", file=sys.stderr)
        raise SystemExit(1)
