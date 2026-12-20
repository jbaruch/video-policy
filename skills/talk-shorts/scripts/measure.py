#!/usr/bin/env python3
"""Measure a take's framing in the talk recording for short-build's regions.

Usage:
  measure.py faces RECORDING --start SECONDS --end SECONDS --work DIR [--within X,Y,W,H]
  measure.py sheet RECORDING --start SECONDS --end SECONDS --spec SPEC --output JPG

faces samples up to SAMPLES frames evenly across the take into DIR/frames,
detects faces and upper bodies with vision.swift and writes DIR/people.json and
DIR/grid.jpg (the take's middle frame at full size over a grid of tenths, for
reading region edges in pixels). It proposes a band-shaped speaker crop from
the upper-body cluster seen in the most frames (ties favour more detected faces,
then larger bodies). The crop can resize inside the source or --within pane
to clear short-build's name card and captions. Upper-body tops estimate the
head top (including hats), and matched face bottoms estimate the chin. The
card constraint uses samples during its template timing, and the caption
constraint uses the lowest detected chin across the take.

Stdout adds size [width, height], frames, bodyFrames (frames with a clustered
body), speaker [x, y, w, h] or null when nobody was found, and upscale (band
height over window height). Other clusters are listed in others as {frames,
box}. overlayShortfall reports nameCardPx and captionsPx in canvas pixels for
the proposed crop. Zero means clearance, a positive number means the crop
needs manual adjustment, and null means the constraint could not be measured.
When clearance is impossible, speaker is the closest crop found.

sheet draws SPEC's regions (short-build spec schema_version 1) on SHEET_TILES
frames spread across the take, over a grid of tenths of the frame, and tiles
them into JPG: slide region in lime, speaker window in white.

Both commands need ffmpeg and ffprobe; faces also needs swift. Stdout is one
JSON object with schema_version 1, owner video-policy-measure and ok. Exit 0
on success, 1 on a refusal with a JSON error on stderr, 2 on usage errors.
"""

from __future__ import annotations

import argparse
from fractions import Fraction
from itertools import chain
import json
import math
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
from typing import Any, Callable, Iterator, Sequence

# The sibling lookup and Python interface are declared in short-build/scripts/layout.py.
SKILL_ROOT = Path(__file__).resolve().parents[1]
SHORT_BUILD = SKILL_ROOT.with_name(SKILL_ROOT.name.removesuffix("talk-shorts") + "short-build")
sys.path.insert(0, str(SHORT_BUILD / "scripts"))
import layout  # noqa: E402

OWNER = "video-policy-measure"
SAMPLES = 40
CONFIDENCE = 0.5
# Bodies whose centres lie within this share of the frame width of a cluster's
# median centre join that cluster.
CLUSTER_RADIUS = 0.12
BODY_HEIGHTS = 1.6
BODY_MARGIN = 0.5
HEADROOM = 0.15
BAND = (layout.CANVAS[0], layout.SPEAKER_BAND[1] - layout.SPEAKER_BAND[0])
CARD_MARGIN = 4  # Canvas pixels below the card.
TEMPLATE = SHORT_BUILD / "assets/template.json"
SHEET_TILES = (4, 3)
SHEET_TILE_WIDTH = 480
TOOL_TIMEOUT = 15 * 60
VISION = Path(__file__).resolve().with_name("vision.swift")

Runner = Callable[[list[str]], str]


class Refusal(ValueError):
    """The take cannot be measured; the message says what to change."""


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


def seconds(value: str) -> Fraction:
    try:
        return Fraction(value)
    except ValueError as exc:
        raise Refusal(f"expected seconds, got {value!r}") from exc


def frame_size(recording: Path, run: Runner) -> tuple[int, int]:
    out = run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height", "-of", "json", str(recording),
        ]
    )  # fmt: skip
    try:
        stream = json.loads(out)["streams"][0]
        return int(stream["width"]), int(stream["height"])
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise Refusal(f"{recording} has no readable video stream") from exc


def window(start: Fraction, end: Fraction) -> tuple[Fraction, Fraction]:
    if start < 0 or end <= start:
        raise Refusal("the take needs 0 <= start < end")
    return start, end - start


def pixels(box: dict[str, Any], size: tuple[int, int], frame: int) -> dict[str, Any]:
    return {
        "frame": frame,
        "x": box["x"] * size[0],
        "y": box["y"] * size[1],
        "w": box["w"] * size[0],
        "h": box["h"] * size[1],
    }


def centre(item: dict[str, Any]) -> tuple[float, float]:
    return item["x"] + item["w"] / 2, item["y"] + item["h"] / 2


def clusters(
    rows: list[dict[str, Any]], size: tuple[int, int], area: list[int]
) -> list[list[dict[str, Any]]]:
    """Group confident upper bodies centred in area; each body keeps its frame index."""
    groups: list[list[dict[str, Any]]] = []
    for frame, row in enumerate(rows):
        for body in row.get("bodies", []):
            if body.get("confidence", 0) < CONFIDENCE:
                continue
            item = pixels(body, size, frame)
            x, y = centre(item)
            if not (area[0] <= x <= area[0] + area[2] and area[1] <= y <= area[1] + area[3]):
                continue
            for group in groups:
                mx = statistics.median(centre(g)[0] for g in group)
                my = statistics.median(centre(g)[1] for g in group)
                if math.hypot(x - mx, y - my) <= CLUSTER_RADIUS * size[0]:
                    group.append(item)
                    break
            else:
                groups.append([item])
    return groups


def matched_faces(
    group: list[dict[str, Any]], rows: list[dict[str, Any]], size: tuple[int, int]
) -> Iterator[dict[str, Any]]:
    """Detected faces whose centre lies inside one of the group's body boxes."""
    for body in group:
        for face in rows[body["frame"]].get("faces", []):
            item = pixels(face, size, body["frame"])
            cx, cy = centre(item)
            if (
                body["x"] <= cx <= body["x"] + body["w"]
                and body["y"] <= cy <= body["y"] + body["h"]
            ):
                yield item


def bounds(group: list[dict[str, Any]]) -> list[int]:
    left, top = min(g["x"] for g in group), min(g["y"] for g in group)
    right = max(g["x"] + g["w"] for g in group)
    bottom = max(g["y"] + g["h"] for g in group)
    return [round(left), round(top), round(right - left), round(bottom - top)]


def speaker_window(
    group: list[dict[str, Any]],
    area: list[int],
    head: float | None,
    chin: float | None,
    overlays: layout.SpeakerOverlays,
) -> tuple[list[int], dict[str, float | None]]:
    """Fit the sampled head and chin between overlays at the renderer's scale."""
    body_h = statistics.median(g["h"] for g in group)
    body_w = statistics.median(g["w"] for g in group)
    highest_head = min(g["y"] for g in group)
    body_bottom = max(g["y"] + g["h"] for g in group)
    body_left = min(g["x"] for g in group)
    body_right = max(g["x"] + g["w"] for g in group)
    left = body_left - BODY_MARGIN * body_w
    right = body_right + BODY_MARGIN * body_w
    preferred_y = highest_head - HEADROOM * body_h
    band_w, band_h = BAND
    max_height = max(1, min(area[3], area[2] * band_h // band_w))
    first_height = min(
        max_height, max(1, math.ceil(max(BODY_HEIGHTS * body_h, (right - left) * band_h / band_w)))
    )
    card_limit = overlays.card_bottom + CARD_MARGIN
    best_score = math.inf
    best_box: list[int] = []
    shortfall: dict[str, float | None] = {}

    for h in chain(range(first_height, max_height + 1), range(first_height - 1, 0, -1)):
        w = min(area[2], (h * band_w + band_h - 1) // band_h)
        scale = max(band_w / w, band_h / h)
        # layout.cover centres the visible band within the integer source region.
        inset = (h - band_h / scale) / 2
        first_y = area[1]
        last_y = max(first_y, min(area[1] + area[3] - h, math.floor(highest_head - inset)))
        first_x, last_x = area[0], area[0] + area[2] - w
        if h < first_height:
            first_y = max(first_y, math.ceil(body_bottom - h))
            first_x = max(first_x, math.ceil(body_right - w))
            last_x = min(last_x, math.floor(body_left))
            if first_y > last_y or first_x > last_x or highest_head < first_y:
                break
        top_limit = last_y if head is None else head - card_limit / scale - inset
        bottom_limit = area[1] if chin is None else chin - overlays.captions_top / scale - inset
        low = max(first_y, math.ceil(bottom_limit))
        high = min(last_y, math.floor(top_limit))
        if low <= high:
            y = min(max(round(preferred_y), low), high)
        else:
            # Balance the two overlaps when the required positions cross.
            y = min(max(round((top_limit + bottom_limit) / 2), first_y), last_y)
        card = None if head is None else max(0, card_limit - (head - y - inset) * scale)
        captions = (
            None if chin is None else max(0, (chin - y - inset) * scale - overlays.captions_top)
        )
        score = max(card or 0, captions or 0)
        if score < best_score:
            x = min(max(round((left + right - w) / 2), first_x), last_x)
            best_box = [x, y, w, h]
            shortfall = {"nameCardPx": card, "captionsPx": captions}
            best_score = score
        if low <= high:
            break
    return best_box, shortfall


def propose(
    rows: list[dict[str, Any]],
    size: tuple[int, int],
    area: list[int] | None = None,
    *,
    sample_step: Fraction,
) -> dict[str, Any]:
    def frames(group: list[dict[str, Any]]) -> int:
        return len({g["frame"] for g in group})

    area = area or [0, 0, size[0], size[1]]
    groups = sorted(
        clusters(rows, size, area),
        key=lambda g: (
            frames(g),
            sum(1 for _ in matched_faces(g, rows, size)),
            sum(b["w"] * b["h"] for b in g),
        ),
        reverse=True,
    )
    if not groups:
        return {
            "speaker": None,
            "bodyFrames": 0,
            "upscale": None,
            "others": [],
            "overlayShortfall": {"nameCardPx": None, "captionsPx": None},
        }
    try:
        overlays = layout.speaker_overlays(layout.read_project(TEMPLATE))
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        raise Refusal(
            f"cannot read speaker overlays from {TEMPLATE}: {exc}; reinstall video-policy"
        ) from exc
    group = groups[0]
    head = min(
        (
            b["y"]
            for b in group
            if overlays.card_start <= b["frame"] * sample_step < overlays.card_end
        ),
        default=None,
    )
    chin = max((f["y"] + f["h"] for f in matched_faces(group, rows, size)), default=None)
    box, shortfall = speaker_window(group, area, head, chin, overlays)
    return {
        "speaker": box,
        "overlayShortfall": shortfall,
        "bodyFrames": frames(groups[0]),
        "upscale": round(BAND[1] / box[3], 2),
        "others": [{"frames": frames(g), "box": bounds(g)} for g in groups[1:]],
    }


def grid(size: tuple[int, int]) -> str:
    return f"drawgrid=w=iw/10:h=ih/10:t={max(1, size[0] // 480)}:c=red@0.8"


def faces(args: argparse.Namespace, run: Runner) -> dict[str, Any]:
    size = frame_size(args.recording, run)
    area = None if args.within is None else within(args.within, size)
    start, duration = window(seconds(args.start), seconds(args.end))
    frames = args.work / "frames"
    if frames.exists():
        shutil.rmtree(frames)
    frames.mkdir(parents=True)
    rate = Fraction(SAMPLES) / duration
    run(
        [
            "ffmpeg", "-v", "error", "-ss", f"{float(start):.3f}", "-t", f"{float(duration):.3f}",
            "-i", str(args.recording), "-vf", f"fps={rate}:start_time=0:round=up", "-frames:v", str(SAMPLES),
            "-q:v", "3", str(frames / "%04d.jpg"),
        ]
    )  # fmt: skip
    try:
        rows = json.loads(run(["swift", str(VISION), "people", str(frames)]))
    except ValueError as exc:
        raise Refusal("vision.swift returned no JSON; run it by hand to see why") from exc
    if not rows:
        raise Refusal("ffmpeg extracted no frames; check the take lies inside the recording")
    run(
        [
            "ffmpeg", "-v", "error", "-y", "-ss", f"{float(start + duration / 2):.3f}",
            "-i", str(args.recording), "-frames:v", "1", "-vf", grid(size),
            str(args.work / "grid.jpg"),
        ]
    )  # fmt: skip
    (args.work / "people.json").write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")
    return {
        "size": list(size),
        "frames": len(rows),
        **propose(rows, size, area, sample_step=1 / rate),
    }


def within(text: str, size: tuple[int, int]) -> list[int]:
    try:
        box = [int(part) for part in text.split(",")]
    except ValueError as exc:
        raise Refusal("--within must be X,Y,W,H in whole recording pixels") from exc
    return checked(box, "--within", size)


def checked(box: Any, name: str, size: tuple[int, int]) -> list[int]:
    if (
        not isinstance(box, list)
        or len(box) != 4
        or any(type(v) is not int for v in box)
        or box[0] < 0
        or box[1] < 0
        or box[2] <= 0
        or box[3] <= 0
        or box[0] + box[2] > size[0]
        or box[1] + box[3] > size[1]
    ):
        raise Refusal(f"{name} must be integer [x, y, w, h] inside {size[0]}x{size[1]}")
    return box


def region(spec: dict[str, Any], name: str, size: tuple[int, int]) -> list[int]:
    regions = spec.get("regions")
    return checked(
        regions.get(name) if isinstance(regions, dict) else None, f"spec regions.{name}", size
    )


def sheet(args: argparse.Namespace, run: Runner) -> dict[str, Any]:
    size = frame_size(args.recording, run)
    start, duration = window(seconds(args.start), seconds(args.end))
    try:
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Refusal(f"cannot read the spec {args.spec}: {exc}") from exc
    if not isinstance(spec, dict):
        raise Refusal("the spec must be a JSON object")
    slide, speaker = region(spec, "slide", size), region(spec, "speaker", size)
    tiles = SHEET_TILES[0] * SHEET_TILES[1]
    thick = max(2, size[0] // 240)
    filters = [
        f"fps={float(Fraction(tiles) / duration):.6f}",
        grid(size),
        f"drawbox=x={slide[0]}:y={slide[1]}:w={slide[2]}:h={slide[3]}:c=0xDCFF6B:t={thick}",
        f"drawbox=x={speaker[0]}:y={speaker[1]}:w={speaker[2]}:h={speaker[3]}:c=white:t={thick}",
        f"scale={SHEET_TILE_WIDTH}:-2",
        f"tile={SHEET_TILES[0]}x{SHEET_TILES[1]}",
    ]
    if args.output.exists():
        raise Refusal(f"{args.output} exists; choose a new output path")
    run(
        [
            "ffmpeg", "-v", "error", "-ss", f"{float(start):.3f}", "-t", f"{float(duration):.3f}",
            "-i", str(args.recording), "-vf", ",".join(filters), "-frames:v", "1", str(args.output),
        ]
    )  # fmt: skip
    if not args.output.is_file():
        raise Refusal("ffmpeg wrote no sheet; check the take lies inside the recording")
    return {"size": list(size), "output": str(args.output)}


def main(argv: Sequence[str] | None = None, run: Runner = tool) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("faces", "sheet"):
        command = commands.add_parser(name)
        command.add_argument("recording", type=Path)
        command.add_argument("--start", required=True)
        command.add_argument("--end", required=True)
        if name == "faces":
            command.add_argument("--work", type=Path, required=True)
            command.add_argument("--within")
        else:
            command.add_argument("--spec", type=Path, required=True)
            command.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if not args.recording.is_file():
            raise Refusal(f"no recording at {args.recording}")
        measured = faces(args, run) if args.command == "faces" else sheet(args, run)
    except (Refusal, OSError) as exc:
        print(json.dumps({"ok": False, "owner": OWNER, "error": str(exc)}), file=sys.stderr)
        return 1
    print(json.dumps({"schema_version": 1, "owner": OWNER, "ok": True, **measured}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
