#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# # Renew monthly with Dependabot's uv update: uv lock --script transcribe.py --upgrade
# dependencies = ["mlx-whisper==0.4.3"]
# ///
"""Transcribe a whole talk recording into word onsets for its master project.

Usage:
  uv run --script transcribe.py RECORDING --output WORDS

Runs mlx-whisper (MODEL, word timestamps) on Apple silicon and writes WORDS as
an agentic-camtasia `captions.py set-transcription` spec, schema_version 1:
{"schema_version": 1, "words": [{"text": str, "start": "seconds"}]}. Starts are
millisecond decimal strings, strictly increasing: a word whose onset does not
advance past the previous word moves to one millisecond after it. Empty tokens
are dropped. An existing WORDS file is kept and reported without transcribing
again; delete it to transcribe anew.

Stdout is one JSON object: schema_version 1, owner video-policy-transcribe, ok,
output, words (count), reused and the last onset. Exit 0 on success, 1 on a
refusal with a JSON error on stderr, 2 on usage errors. The first run downloads
the model into the Hugging Face cache.
"""

from __future__ import annotations

import argparse
from decimal import ROUND_HALF_UP, Decimal
import json
from pathlib import Path
import sys
from typing import Any, Callable, Sequence

MODEL = "mlx-community/whisper-large-v3-turbo"
STEP = Decimal("0.001")
OWNER = "video-policy-transcribe"


class Refusal(ValueError):
    """The input cannot be transcribed; the message says what to change."""


def onsets(result: dict[str, Any]) -> list[dict[str, str]]:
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
            if previous is not None and start <= previous:
                start = previous + STEP
            words.append({"text": text, "start": str(start)})
            previous = start
    if not words:
        raise Refusal("the recording produced no words; check that it has speech audio")
    return words


def whisper(recording: Path) -> dict[str, Any]:
    # Imported here so tests and CI run without Apple silicon; uv installs it for the script.
    import mlx_whisper  # pyright: ignore[reportMissingImports]

    return mlx_whisper.transcribe(str(recording), path_or_hf_repo=MODEL, word_timestamps=True)


def run(
    recording: Path, output: Path, recognize: Callable[[Path], dict[str, Any]] = whisper
) -> dict[str, Any]:
    if output.exists():
        try:
            words = json.loads(output.read_text(encoding="utf-8"))["words"]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise Refusal(f"{output} exists but is not a words file; move it away: {exc}") from exc
        reused = True
    else:
        if not recording.is_file():
            raise Refusal(f"no recording at {recording}; pass the talk's video file")
        words = onsets(recognize(recording))
        partial = output.with_name(output.name + ".partial")
        partial.write_text(
            json.dumps({"schema_version": 1, "words": words}, indent=1) + "\n", encoding="utf-8"
        )
        partial.replace(output)
        reused = False
    return {
        "schema_version": 1,
        "owner": OWNER,
        "ok": True,
        "output": str(output),
        "words": len(words),
        "reused": reused,
        "lastStart": words[-1]["start"] if words else None,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("recording", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(run(args.recording, args.output)))
    except (Refusal, OSError) as exc:
        print(json.dumps({"ok": False, "owner": OWNER, "error": str(exc)}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
