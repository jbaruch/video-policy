#!/usr/bin/env python3
"""Plan and finish one branded 1080x1920 short built from the brand template.

Within the video-policy installation, talk-shorts resolves its sibling
short-build/scripts/layout.py under the same skill parent and ACR prefix
(empty in the source tree). CANVAS gives canvas dimensions and SPEAKER_BAND
gives vertical canvas bounds in pixels. read_project(path) loads the sibling
assets/template.json, and speaker_overlays(project) returns SpeakerOverlays
with card_start/card_end in seconds and card_bottom/captions_top in pixels
relative to the speaker band.

Usage:
  layout.py plan PROJECT --spec SPEC --output PLACE_SPEC
  layout.py finish PROJECT --spec SPEC --output CANDIDATE

PROJECT is a copy of assets/template.json after agentic-camtasia added the
talk source (copy-source from the master project, carrying its transcription)
and the QR image (add-source). SPEC is JSON schema_version 1:

  {"schema_version": 1,
   "talkSourceId": int, "qrSourceId": int,
   "take": {"start": seconds, "end": seconds},
   "regions": {"slide": [x, y, w, h], "speaker": [x, y, w, h]},
   "text": {"<ident>": ["line", ...], ...}}

Seconds are numbers or rational strings in the talk's source clock. Regions are
source pixels inside the frame: the slide area and a speaker window around the
face. Each region is scaled to cover its band (slide band above the divider,
speaker band below) and the band-shaped window at the region's centre is kept. text replaces the lines of template text elements by their ident
(vp-event, vp-hook, vp-name, vp-end-text, ...): one string per template line,
each keeping that line's style.

The short runs for the take and then the template's end card: speaker and
slide video, talk audio and the header QR span the take, and the end card
follows it, so the take's last sentence finishes before the end card covers
the frame.

plan writes an agentic-camtasia `timeline.py place` spec: speaker and slide video,
talk audio, the header QR for the take and the end-card QR after it, on new
lanes above the template. finish retimes the template overlays to the short,
replaces text, and reorders lanes so the background stays at the bottom, the
talk media sit above it under every overlay, and the end-card QR stays on top.
Overlay timing comes from the template: elements spanning the whole template
span the short, elements that end early end the same distance before the
short's end, elements that start late start the same distance before its end,
and the rest keep their template times.

Both commands write a new file (an identical existing file is a no-op, a
different one refuses) and never modify PROJECT. Stdout is one JSON object with
schema_version 1, owner video-policy-layout, ok, output and the take duration.
Exit 0 on success, 1 on refusal with a JSON error on stderr, 2 on usage errors.
"""

from __future__ import annotations

import argparse
import copy
from fractions import Fraction
import json
import math
from pathlib import Path
import re
import sys
from typing import Any, NamedTuple, Sequence

TICKS = 705600000
CANVAS = (1080, 1920)
# Bands in canvas pixels from the top: (top, bottom).
SLIDE_BAND = (410, 1018)
SPEAKER_BAND = (1030, 1920)
# QR squares: (centre x, centre y, side) in canvas pixels from the top-left.
HEADER_QR = (918, 258, 216)
END_QR = (540, 1000, 480)
MEDIA = frozenset({"VMFile", "AMFile", "IMFile"})


class SpeakerOverlays(NamedTuple):
    card_bottom: float
    captions_top: float
    card_start: Fraction
    card_end: Fraction


def speaker_overlays(doc: dict[str, Any]) -> SpeakerOverlays:
    """Overlay bounds from the speaker band top, with card timing in take seconds."""
    clips = {m["attributes"].get("ident"): m for lane in lanes(doc) for m in lane["medias"]}
    card, captions = clips["vp-name-card"], clips["vp-captions"]

    def edge(clip: dict[str, Any], side: int) -> float:
        height = clip["def"]["height"]["defaultValue"]
        centre = CANVAS[1] / 2 - clip["parameters"]["translation1"]
        return centre + side * height / 2 - SPEAKER_BAND[0]

    return SpeakerOverlays(
        edge(card, 1),
        edge(captions, -1),
        Fraction(card["start"], TICKS),
        Fraction(card["start"] + card["duration"], TICKS),
    )


def seconds(value: Any) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError(f"expected seconds, got {value!r}")
    return Fraction(str(value)) if isinstance(value, float) else Fraction(value)


def lanes(doc: dict[str, Any]) -> list[dict[str, Any]]:
    return doc["timeline"]["sceneTrack"]["scenes"][0]["csml"]["tracks"]


def source(doc: dict[str, Any], source_id: int) -> dict[str, Any]:
    for entry in doc.get("sourceBin", []):
        if entry.get("id") == source_id:
            return entry
    raise ValueError(f"no source with ID {source_id}")


def template_length(doc: dict[str, Any]) -> int:
    ends = [m["start"] + m["duration"] for lane in lanes(doc) for m in lane["medias"]]
    if not ends:
        raise ValueError("the project has no template elements")
    return max(ends)


def overlays(doc: dict[str, Any]) -> dict[str, Any]:
    """The template part of a project: its lanes that hold no talk or QR media."""
    tracks = [lane for lane in lanes(doc) if all(m["_type"] not in MEDIA for m in lane["medias"])]
    return {"timeline": {"sceneTrack": {"scenes": [{"csml": {"tracks": tracks}}]}}}


def tail_ticks(doc: dict[str, Any]) -> int:
    """The end card's length: the latest start among elements ending with the template."""
    length = template_length(doc)
    starts = [
        m["start"]
        for lane in lanes(doc)
        for m in lane["medias"]
        if m["_type"] not in MEDIA and m["start"] > 0 and m["start"] + m["duration"] == length
    ]
    if not starts:
        raise ValueError(
            "the template has no end card (elements that start late and run to its end)"
        )
    return length - max(starts)


def read_spec(path: Path) -> dict[str, Any]:
    spec = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(spec, dict) or spec.get("schema_version") != 1:
        raise ValueError(f"{path}: expected spec schema_version 1")
    for key in ("talkSourceId", "qrSourceId"):
        if type(spec.get(key)) is not int:
            raise ValueError(f"{path}: {key} must be an integer source ID")
    take = spec.get("take")
    if (
        not isinstance(take, dict)
        or seconds(take.get("end")) <= seconds(take.get("start"))
        or seconds(take["start"]) < 0
    ):
        raise ValueError(f"{path}: take needs 0 <= start < end")
    regions = spec.get("regions")
    if not isinstance(regions, dict) or set(regions) != {"slide", "speaker"}:
        raise ValueError(f"{path}: regions needs exactly slide and speaker")
    for name, box in regions.items():
        if (
            not isinstance(box, list)
            or len(box) != 4
            or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in box)
            or box[2] <= 0
            or box[3] <= 0
        ):
            raise ValueError(f"{path}: region {name} must be [x, y, w, h] with positive size")
    text = spec.get("text", {})
    if not isinstance(text, dict) or not all(
        isinstance(lines, list)
        and lines
        and all(isinstance(s, str) and s and "\n" not in s for s in lines)
        for lines in text.values()
    ):
        raise ValueError(f"{path}: text maps idents to nonempty lists of single-line strings")
    return spec


def cover(region: Sequence[float], band: tuple[int, int], size: tuple[int, int]) -> dict[str, Any]:
    """Scale a source region to cover a full-width band; return place geometry."""
    width, height = size
    band_h = band[1] - band[0]
    x, y, w, h = region
    if x < 0 or y < 0 or x + w > width or y + h > height:
        raise ValueError(f"region {region} must lie inside the {width}x{height} source")
    scale = max(CANVAS[0] / w, band_h / h)
    win_w, win_h = CANVAS[0] / scale, band_h / scale
    # Covering never makes the window larger than the region, so it stays inside the source.
    cx, cy = x + w / 2, y + h / 2
    # Floor the crops so the visible window never falls short of the band; clamp
    # at zero so float rounding at a source edge cannot produce a negative crop.
    crop = [
        max(0, math.floor(cx - win_w / 2)),
        max(0, math.floor(cy - win_h / 2)),
        max(0, math.floor(width - (cx + win_w / 2))),
        max(0, math.floor(height - (cy + win_h / 2))),
    ]
    band_cy = (band[0] + band[1]) / 2
    translation = [
        round(-scale * (cx - width / 2), 3),
        round(CANVAS[1] / 2 - band_cy + scale * (cy - height / 2), 3),
    ]
    return {"translation": translation, "scale": round(scale, 6), "crop": crop}


def square(box: tuple[int, int, int], image: dict[str, Any]) -> dict[str, Any]:
    x, y, side = box
    rect = image["rect"]
    return {
        "translation": [x - CANVAS[0] / 2, CANVAS[1] / 2 - y],
        "scale": round(side / max(rect[2], rect[3]), 6),
    }


def plan(doc: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    talk = source(doc, spec["talkSourceId"])
    qr = source(doc, spec["qrSourceId"])
    start, end = seconds(spec["take"]["start"]), seconds(spec["take"]["end"])
    duration = end - start
    tail = Fraction(tail_ticks(overlays(doc)), TICKS)
    size = (talk["rect"][2], talk["rect"][3])
    first = len(lanes(doc))
    clips = [
        {
            "track": first,
            "source": talk["id"],
            "stream": "video",
            "start": 0,
            "duration": str(duration),
            "mediaStart": str(start),
            **cover(spec["regions"]["speaker"], SPEAKER_BAND, size),
        },
        {
            "track": first + 1,
            "source": talk["id"],
            "stream": "video",
            "start": 0,
            "duration": str(duration),
            "mediaStart": str(start),
            **cover(spec["regions"]["slide"], SLIDE_BAND, size),
        },
        {
            "track": first + 2,
            "source": talk["id"],
            "stream": "audio",
            "start": 0,
            "duration": str(duration),
            "mediaStart": str(start),
        },
        {
            "track": first + 3,
            "source": qr["id"],
            "stream": "image",
            "start": 0,
            "duration": str(duration),
            **square(HEADER_QR, qr),
        },
        {
            "track": first + 4,
            "source": qr["id"],
            "stream": "image",
            "start": str(duration),
            "duration": str(tail),
            **square(END_QR, qr),
        },
    ]
    return {
        "schema_version": 1,
        "canvas": {"width": CANVAS[0], "height": CANVAS[1]},
        "targetLoudness": doc.get("targetLoudness", -14),
        "clips": clips,
    }


def replace_text(definition: dict[str, Any], lines: list[str], ident: str) -> None:
    old = definition["text"]
    old_lines = old.split("\n")
    if len(lines) != len(old_lines):
        raise ValueError(f"{ident} has {len(old_lines)} template lines; supply exactly that many")

    def spans(text_lines: list[str]) -> list[tuple[int, int]]:
        out, pos = [], 0
        for i, line in enumerate(text_lines):
            n = len(line.encode()) + (1 if i < len(text_lines) - 1 else 0)
            out.append((pos, pos + n))
            pos += n
        return out

    before, after = spans(old_lines), spans(lines)
    starts = {s: i for i, (s, _) in enumerate(before)}
    ends = {e: i for i, (_, e) in enumerate(before)}
    for frame in definition["textAttributes"]["keyframes"]:
        for attr in frame["value"]:
            first, last = starts.get(attr["rangeStart"]), ends.get(attr["rangeEnd"])
            if first is None or last is None:
                raise ValueError(f"{ident} has a style run that does not follow line boundaries")
            attr["rangeStart"], attr["rangeEnd"] = after[first][0], after[last][1]
    definition["text"] = "\n".join(lines)


def finish(doc: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(doc)
    template = overlays(doc)
    length = template_length(template)
    take = round((seconds(spec["take"]["end"]) - seconds(spec["take"]["start"])) * TICKS)
    duration = take + tail_ticks(template)
    texts = dict(spec.get("text", {}))
    overlay, media, top = [], [], []
    for index, lane in enumerate(lanes(result)):
        kinds = {m["_type"] for m in lane["medias"]}
        if kinds & MEDIA:
            ends_last = any(m["start"] > 0 for m in lane["medias"] if m["_type"] == "IMFile")
            (top if ends_last else media).append(index)
            continue
        overlay.append(index)
        for clip in lane["medias"]:
            start, end = clip["start"], clip["start"] + clip["duration"]
            if start == 0 and end == length:
                new_start, new_end = 0, duration
            elif start == 0:
                new_start, new_end = 0, duration - (length - end)
            elif end == length:
                new_start, new_end = duration - (length - start), duration
            else:
                new_start, new_end = start, end
            if not 0 <= new_start < new_end <= duration:
                raise ValueError(
                    f"{clip['attributes'].get('ident')} does not fit a {duration / TICKS:.2f} s short"
                )
            clip["start"], clip["duration"] = new_start, new_end - new_start
            clip["mediaDuration"] = clip["duration"]
            ident = clip["attributes"].get("ident", "")
            if ident in texts:
                replace_text(clip["def"], texts.pop(ident), ident)
    if texts:
        raise ValueError(f"no template text elements with idents {sorted(texts)}")
    if not overlay:
        raise ValueError("the project has no template overlays")
    order = overlay[:1] + media + overlay[1:] + top
    attributes = result["timeline"]["trackAttributes"]
    old_lanes = lanes(result)
    result["timeline"]["trackAttributes"] = [attributes[i] for i in order]
    new_lanes = []
    for position, index in enumerate(order):
        lane = old_lanes[index]
        lane["trackIndex"] = position
        new_lanes.append(lane)
    result["timeline"]["sceneTrack"]["scenes"][0]["csml"]["tracks"] = new_lanes
    return result


RAW = "\u0000vp-raw:"
RAW_TOKEN = re.compile(r'"\\u0000vp-raw:([^"\\]+)"')


def raw_float(text: str) -> float | str:
    """Keep literals that overflow a double (Camtasia's loudness sentinel) verbatim."""
    value = float(text)
    return value if math.isfinite(value) else RAW + text


def no_constant(text: str) -> Any:
    raise ValueError(f"{text} is not valid project JSON")


def read_project(path: Path) -> dict[str, Any]:
    return json.loads(
        path.read_text(encoding="utf-8"), parse_float=raw_float, parse_constant=no_constant
    )


def dumps(data: dict[str, Any]) -> str:
    text = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False)
    return RAW_TOKEN.sub(lambda m: m[1], text) + "\n"


def write_new(path: Path, data: dict[str, Any]) -> None:
    text = dumps(data)
    if path.exists():
        if path.read_text(encoding="utf-8") != text:
            raise ValueError(f"{path} exists with different content; choose a new output path")
        return
    path.write_text(text, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("command", choices=("plan", "finish"))
    parser.add_argument("project", type=Path)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--main-video-limit",
        action="store_true",
        help="check the finished short against Main's five-minute limit",
    )
    args = parser.parse_args(argv)
    try:
        doc = read_project(args.project)
        spec = read_spec(args.spec)
        if args.main_video_limit:
            take = seconds(spec["take"]["end"]) - seconds(spec["take"]["start"])
            if take + Fraction(tail_ticks(overlays(doc)), TICKS) > 300:
                raise ValueError(
                    "The finished short exceeds 5:00. Choose a shorter take to leave room for the end card."
                )
        data = plan(doc, spec) if args.command == "plan" else finish(doc, spec)
        write_new(args.output, data)
    except (OSError, ValueError, KeyError, TypeError, IndexError, ZeroDivisionError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1
    take = seconds(spec["take"]["end"]) - seconds(spec["take"]["start"])
    print(
        json.dumps(
            {
                "schema_version": 1,
                "owner": "video-policy-layout",
                "ok": True,
                "output": str(args.output),
                "takeSeconds": float(take),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
