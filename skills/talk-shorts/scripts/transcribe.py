#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# # Renew monthly with Dependabot's uv update: uv lock --script transcribe.py --upgrade
# dependencies = ["mlx-whisper==0.4.3"]
# ///
"""Transcribe a whole talk recording into word onsets for its master project.

Usage:
  uv run --script transcribe.py RECORDING --output WORDS [--window START END]

Runs mlx-whisper with word timestamps and previous-text conditioning disabled
on Apple silicon. With --window, transcribes only the given interval in
recording seconds, keeps recording-relative onsets and requires a new output
path. Writes WORDS as
an agentic-camtasia `captions.py set-transcription` spec, schema_version 1:
{"schema_version": 1, "words": [{"text": str, "start": "seconds"}]}. Starts are
millisecond decimal strings, strictly increasing: a word whose onset does not
advance past the previous word moves to one millisecond after it. Empty tokens
are dropped. An existing WORDS file is kept and reported without transcribing
again; delete it to transcribe anew.

Stdout is one JSON object with schema_version 1, owner video-policy-transcribe,
ok, output, words (count), reused, lastStart and suspiciousSpans. Each span
has start and end (seconds, with end estimated as in words.py), first and last
(zero-based inclusive word indices), reason and text. On reuse, only script
changes can be checked. Exit 0 on success, 1 on a
refusal with a JSON error on stderr, 2 on usage errors. The first run downloads
the model into the Hugging Face cache.
"""

from __future__ import annotations

import argparse
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from itertools import groupby
import json
import math
import os
from pathlib import Path
import sys
from typing import Any, Callable, Sequence
import unicodedata

# Keep the distributed skill tree free of bytecode for the sibling import.
sys.dont_write_bytecode = True
from words import Refusal as WordsRefusal, shown, timed  # noqa: E402

MODEL = "mlx-community/whisper-large-v3-turbo"
STEP = Decimal("0.001")
MIN_COLLAPSED_WORDS = 4
DOMINANT_SCRIPT_SHARE = 0.5
SCRIPT_GROUPS = {
    "CJK": "CJK",
    "HANGUL": "CJK",
    "HIRAGANA": "CJK",
    "IDEOGRAPHIC": "CJK",
    "KATAKANA": "CJK",
    "KATAKANA-HIRAGANA": "CJK",
}
OWNER = "video-policy-transcribe"


class Refusal(ValueError):
    """The input cannot be transcribed; the message says what to change."""


def onsets(result: dict[str, Any], collapsed: list[bool] | None = None) -> list[dict[str, str]]:
    """Whisper's segment words as strictly increasing millisecond onsets."""
    words: list[dict[str, str]] = []
    previous: Decimal | None = None
    for segment in result.get("segments", []):
        for word in segment.get("words", []):
            text = " ".join(str(word.get("word", "")).split())
            if not text or text.startswith("%GAP"):
                continue
            start = Decimal(str(word["start"])).quantize(STEP, ROUND_HALF_UP)
            start = max(start, Decimal(0))
            did_collapse = previous is not None and start <= previous
            if previous is not None and did_collapse:
                start = previous + STEP
            if collapsed is not None:
                collapsed.append(did_collapse)
            words.append({"text": text, "start": str(start)})
            previous = start
    if not words:
        raise Refusal("the recording produced no words; check that it has speech audio")
    return words


def letter_script(char: str) -> str | None:
    """Estimate a letter's script from its Unicode name."""
    if not unicodedata.category(char).startswith("L"):
        return None
    name = unicodedata.name(char, "").removeprefix("FULLWIDTH ").removeprefix("HALFWIDTH ")
    prefix = name.partition(" ")[0]
    return SCRIPT_GROUPS.get(prefix, prefix) or None


def suspicious_spans(words: list[dict[str, str]], collapsed: list[bool]) -> list[dict[str, Any]]:
    word_scripts = [
        [script for char in word["text"] if (script := letter_script(char)) is not None]
        for word in words
    ]
    counts = Counter(script for scripts in word_scripts for script in scripts)
    outside_script: list[bool] = []
    if counts:
        dominant, count = counts.most_common(1)[0]
        if count > sum(counts.values()) * DOMINANT_SCRIPT_SHARE:
            outside_script = [
                any(script != dominant for script in scripts) for scripts in word_scripts
            ]

    spans = []
    entries = timed(words) if words else []
    for reason, flags, minimum in (
        ("collapsed_onsets", collapsed, MIN_COLLAPSED_WORDS),
        ("outside_dominant_script", outside_script, 1),
    ):
        for flagged, group in groupby(enumerate(flags), key=lambda entry: entry[1]):
            indices = [index for index, _ in group]
            if flagged and len(indices) >= minimum:
                first, last = indices[0], indices[-1]
                spans.append(
                    {
                        "start": shown(entries[first][1]),
                        "end": shown(entries[last][2]),
                        "first": first,
                        "last": last,
                        "reason": reason,
                        "text": " ".join(word["text"] for word in words[first : last + 1]),
                    }
                )
    return sorted(spans, key=lambda span: span["first"])


def whisper(recording: Path, window: tuple[float, float] | None = None) -> dict[str, Any]:
    # Imported here so tests and CI run without Apple silicon; uv installs it for the script.
    import mlx_whisper  # pyright: ignore[reportMissingImports]

    return mlx_whisper.transcribe(
        str(recording),
        path_or_hf_repo=os.environ.get("CAMTASIA_WHISPER_MODEL", MODEL),
        word_timestamps=True,
        condition_on_previous_text=False,
        clip_timestamps=list(window) if window is not None else "0",
    )


def run(
    recording: Path,
    output: Path,
    recognize: Callable[[Path], dict[str, Any]] | None = None,
    *,
    window: tuple[float, float] | None = None,
) -> dict[str, Any]:
    collapsed: list[bool] = []
    if output.exists():
        if window is not None:
            raise Refusal(f"{output} exists; choose a new --output path for the window")
        try:
            words = json.loads(output.read_text(encoding="utf-8"))["words"]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise Refusal(f"{output} exists but is not a words file; move it away: {exc}") from exc
        reused = True
    else:
        if not recording.is_file():
            raise Refusal(f"no recording at {recording}; pass the talk's video file")
        result = whisper(recording, window) if recognize is None else recognize(recording)
        words = onsets(result, collapsed)
        reused = False
    try:
        spans = suspicious_spans(words, collapsed)
    except (KeyError, TypeError, WordsRefusal) as exc:
        raise Refusal(
            f"cannot inspect the words in {output}; use a new output path: {exc}"
        ) from exc
    if not reused:
        partial = output.with_name(output.name + ".partial")
        partial.write_text(
            json.dumps({"schema_version": 1, "words": words}, indent=1) + "\n", encoding="utf-8"
        )
        partial.replace(output)
    return {
        "schema_version": 1,
        "owner": OWNER,
        "ok": True,
        "output": str(output),
        "words": len(words),
        "reused": reused,
        "lastStart": words[-1]["start"] if words else None,
        "suspiciousSpans": spans,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("recording", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--window", type=float, nargs=2, metavar=("START", "END"))
    args = parser.parse_args(argv)
    window = None
    if args.window is not None:
        start, end = args.window
        if not (0 <= start < end and math.isfinite(end)):
            parser.error("--window requires finite seconds with 0 <= START < END")
        window = (start, end)
    try:
        print(json.dumps(run(args.recording, args.output, window=window)))
    except (Refusal, OSError) as exc:
        print(json.dumps({"ok": False, "owner": OWNER, "error": str(exc)}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
