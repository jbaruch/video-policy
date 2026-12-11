#!/usr/bin/env python3
"""Read and correct a talk's word onsets for take selection and captions.

Usage:
  words.py lines WORDS [--start SECONDS --end SECONDS]
  words.py take WORDS --start SECONDS --end SECONDS
  words.py correct WORDS --spec EDITS --output NEW_WORDS

WORDS is the `captions.py set-transcription` spec transcribe.py writes:
{"schema_version": 1, "words": [{"text", "start"}]}, starts in seconds.

lines prints the transcript as timed lines for reading: each line ends after a
sentence-ending word, before a pause of at least PAUSE seconds, or at LINE_WORDS
words. Rows are {first, start, end, text}: first is the index of the line's
first word and end is the next word's onset (the last word gets TAIL seconds).
--start/--end keep lines overlapping that window.

take prints every word whose onset lies in [start, end) as {index, start, end,
text}, end being the next onset, for placing take boundaries and choosing
caption edits. A take that opens on word i starts at its start; one that ends
after word j ends at word j's end.

correct applies EDITS, schema_version 1 {"edits": [{"index", "expected",
"text"}]}: expected must equal the word's current text, text replaces it, and an
empty text deletes the word. Indices refer to WORDS and must be unique. NEW_WORDS
must differ from WORDS; an identical existing file is a no-op and a different
one refuses.

Stdout is one JSON object with schema_version 1, owner video-policy-words and
ok. Exit 0 on success, 1 on a refusal with a JSON error on stderr, 2 on usage
errors.
"""

from __future__ import annotations

import argparse
from fractions import Fraction
import json
from pathlib import Path
import sys
from typing import Any, Sequence

OWNER = "video-policy-words"
PAUSE = Fraction(6, 5)
LINE_WORDS = 30
TAIL = Fraction(1, 2)
SENTENCE_ENDS = (".", "?", "!")


class Refusal(ValueError):
    """The request cannot be met; the message says what to change."""


def load(path: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Refusal(f"cannot read the words file {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise Refusal(f"{path} is not a schema_version 1 words file; run transcribe.py")
    words = data.get("words")
    if data.get("schema_version") != 1 or not isinstance(words, list) or not words:
        raise Refusal(f"{path} is not a schema_version 1 words file; run transcribe.py")
    for word in words:
        if not isinstance(word, dict) or set(word) != {"text", "start"}:
            raise Refusal(f"{path} has a word without exactly text and start")
    return words


def seconds(value: Any) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise Refusal(f"expected seconds, got {value!r}")
    try:
        return Fraction(str(value))
    except ValueError as exc:
        raise Refusal(f"expected seconds, got {value!r}") from exc


def shown(value: Fraction) -> float:
    return round(float(value), 3)


def timed(words: list[dict[str, Any]]) -> list[tuple[int, Fraction, Fraction, str]]:
    starts = [seconds(word["start"]) for word in words]
    ends = starts[1:] + [starts[-1] + TAIL]
    return [(i, starts[i], ends[i], words[i]["text"]) for i in range(len(words))]


def lines(words: list[dict[str, Any]], start: Fraction | None, end: Fraction | None) -> list:
    rows: list[dict[str, Any]] = []
    current: list[tuple[int, Fraction, Fraction, str]] = []
    entries = timed(words)
    for position, entry in enumerate(entries):
        current.append(entry)
        following = entries[position + 1] if position + 1 < len(entries) else None
        closes = (
            following is None
            or entry[3].endswith(SENTENCE_ENDS)
            or following[1] - entry[1] >= PAUSE
            or len(current) >= LINE_WORDS
        )
        if closes:
            line_start, line_end = current[0][1], current[-1][2]
            if (start is None or line_end > start) and (end is None or line_start < end):
                rows.append(
                    {
                        "first": current[0][0],
                        "start": shown(line_start),
                        "end": shown(line_end),
                        "text": " ".join(item[3] for item in current),
                    }
                )
            current = []
    return rows


def take(words: list[dict[str, Any]], start: Fraction, end: Fraction) -> list[dict[str, Any]]:
    if end <= start:
        raise Refusal("the take must end after it starts")
    return [
        {"index": i, "start": shown(s), "end": shown(e), "text": text}
        for i, s, e, text in timed(words)
        if start <= s < end
    ]


def correct(words: list[dict[str, Any]], spec: Any) -> tuple[list[dict[str, Any]], list]:
    edits = spec.get("edits") if isinstance(spec, dict) else None
    if not isinstance(spec, dict) or spec.get("schema_version") != 1 or not isinstance(edits, list):
        raise Refusal("the edits spec must be schema_version 1 with an edits list")
    if not edits:
        raise Refusal("the edits list is empty; there is nothing to correct")
    result: list[dict[str, Any] | None] = [dict(word) for word in words]
    seen: set[int] = set()
    applied = []
    for edit in edits:
        if not isinstance(edit, dict) or set(edit) != {"index", "expected", "text"}:
            raise Refusal("each edit needs exactly index, expected and text")
        index, expected, text = edit["index"], edit["expected"], edit["text"]
        if type(index) is not int or not 0 <= index < len(words) or index in seen:
            raise Refusal(f"edit index {index!r} must be a unique word index from words.py take")
        if not isinstance(text, str) or any(c in text for c in "\r\n\x00"):
            raise Refusal(f"edit {index} needs single-line replacement text")
        current = words[index]["text"]
        if expected != current:
            raise Refusal(f"word {index} is {current!r}, not {expected!r}; read it again")
        seen.add(index)
        cleaned = " ".join(text.split())
        result[index] = {"text": cleaned, "start": words[index]["start"]} if cleaned else None
        applied.append({"index": index, "from": current, "to": cleaned})
    kept = [word for word in result if word is not None]
    if not kept:
        raise Refusal("the edits delete every word")
    return kept, applied


def write_new(path: Path, data: dict[str, Any], source: Path) -> None:
    text = json.dumps(data, indent=1) + "\n"
    if path.resolve() == source.resolve():
        raise Refusal("write the corrected words to a new file, not over WORDS")
    if path.exists():
        if path.read_text(encoding="utf-8") == text:
            return
        raise Refusal(f"{path} exists with other content; choose a new output path")
    path.write_text(text, encoding="utf-8")


def run(args: argparse.Namespace) -> dict[str, Any]:
    words = load(args.words)
    result: dict[str, Any] = {"schema_version": 1, "owner": OWNER, "ok": True}
    if args.command == "lines":
        start = None if args.start is None else seconds(args.start)
        end = None if args.end is None else seconds(args.end)
        result["lines"] = lines(words, start, end)
    elif args.command == "take":
        result["words"] = take(words, seconds(args.start), seconds(args.end))
    else:
        try:
            spec = json.loads(args.spec.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise Refusal(f"cannot read the edits spec {args.spec}: {exc}") from exc
        kept, applied = correct(words, spec)
        write_new(args.output, {"schema_version": 1, "words": kept}, args.words)
        result.update(output=str(args.output), edits=applied, words=len(kept))
    return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    show = commands.add_parser("lines")
    show.add_argument("words", type=Path)
    show.add_argument("--start")
    show.add_argument("--end")
    window = commands.add_parser("take")
    window.add_argument("words", type=Path)
    window.add_argument("--start", required=True)
    window.add_argument("--end", required=True)
    fix = commands.add_parser("correct")
    fix.add_argument("words", type=Path)
    fix.add_argument("--spec", type=Path, required=True)
    fix.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(run(args)))
    except (Refusal, OSError) as exc:
        print(json.dumps({"ok": False, "owner": OWNER, "error": str(exc)}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
