from __future__ import annotations

import contextlib
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/short-build/scripts"))
import layout  # noqa: E402

TEMPLATE = ROOT / "skills/short-build/assets/template.json"
TICKS = layout.TICKS


def template() -> dict:
    return json.loads(TEMPLATE.read_text())


def with_sources(doc: dict) -> dict:
    doc = copy.deepcopy(doc)
    doc["sourceBin"] = [
        {"id": 40, "src": "./talk.mp4", "rect": [0, 0, 1920, 1080], "sourceTracks": []},
        {"id": 41, "src": "./qr.png", "rect": [0, 0, 348, 348], "sourceTracks": []},
    ]
    return doc


def spec(**changes) -> dict:
    data = {
        "schema_version": 1,
        "talkSourceId": 40,
        "qrSourceId": 41,
        "take": {"start": "100", "end": "130"},
        "regions": {"slide": [0, 0, 1920, 1080], "speaker": [1200, 100, 500, 700]},
        "text": {"vp-hook": ["FIRST", "SECOND LINE"], "vp-event": ["RE:INVENT"]},
    }
    data.update(changes)
    return data


def placed(doc: dict, place: dict) -> dict:
    """Emulate timeline.py place: append one lane per clip with a native-like media clip."""
    doc = copy.deepcopy(doc)
    kinds = {"video": "VMFile", "audio": "AMFile", "image": "IMFile"}
    for n, clip in enumerate(place["clips"]):
        start = round(layout.seconds(clip["start"]) * TICKS)
        duration = round(layout.seconds(clip["duration"]) * TICKS)
        doc["timeline"]["trackAttributes"].append({"ident": ""})
        layout.lanes(doc).append(
            {
                "trackIndex": clip["track"],
                "parameters": {},
                "medias": [
                    {
                        "id": 900 + n,
                        "_type": kinds[clip["stream"]],
                        "src": clip["source"],
                        "start": start,
                        "duration": duration,
                        "attributes": {"ident": ""},
                    }
                ],
            }
        )
    return doc


def by_ident(doc: dict) -> dict:
    return {m["attributes"].get("ident"): m for lane in layout.lanes(doc) for m in lane["medias"]}


class CoverTests(unittest.TestCase):
    def test_full_frame_slide_fills_the_band_width(self) -> None:
        geometry = layout.cover([0, 0, 1920, 1080], layout.SLIDE_BAND, (1920, 1080))
        band_h = layout.SLIDE_BAND[1] - layout.SLIDE_BAND[0]
        self.assertAlmostEqual(geometry["scale"], max(1080 / 1920, band_h / 1080), places=6)
        # Visible source window is the band: 1920 wide, 608 / scale tall, centred.
        self.assertEqual(geometry["crop"][0], 0)
        self.assertEqual(geometry["crop"][2], 0)
        self.assertEqual(geometry["translation"][0], 0)
        band_centre = (layout.SLIDE_BAND[0] + layout.SLIDE_BAND[1]) / 2
        self.assertAlmostEqual(geometry["translation"][1], 960 - band_centre)

    def test_speaker_overlay_geometry_and_timing_follow_the_template(self) -> None:
        doc = template()
        original = layout.speaker_overlays(doc)
        self.assertEqual(original, (136, 275, 1, layout.seconds("4.5")))
        clips = by_ident(doc)
        card, captions = clips["vp-name-card"], clips["vp-captions"]
        card["def"]["height"]["defaultValue"] += 20
        card["start"] += TICKS
        captions["parameters"]["translation1"] -= 30
        changed = layout.speaker_overlays(doc)
        self.assertEqual(changed, (146, 305, 2, layout.seconds("5.5")))

    def test_speaker_window_stays_inside_its_region_and_covers_the_band(self) -> None:
        region = [1400, 40, 520, 700]
        geometry = layout.cover(region, layout.SPEAKER_BAND, (1920, 1080))
        left, top, right, bottom = geometry["crop"]
        self.assertGreaterEqual(left, region[0] - 1)
        self.assertGreaterEqual(top, region[1] - 1)
        self.assertGreaterEqual(right, 1920 - (region[0] + region[2]) - 1)
        self.assertGreaterEqual(bottom, 1080 - (region[1] + region[3]) - 1)
        visible_w = (1920 - left - right) * geometry["scale"]
        visible_h = (1080 - top - bottom) * geometry["scale"]
        self.assertGreaterEqual(visible_w, 1080 - 0.001)
        self.assertGreaterEqual(visible_h, layout.SPEAKER_BAND[1] - layout.SPEAKER_BAND[0] - 0.001)

    def test_rounding_at_a_source_edge_never_yields_a_negative_crop(self) -> None:
        geometry = layout.cover([0, 0, 1920, 236], layout.SLIDE_BAND, (1920, 1080))
        self.assertEqual(geometry["crop"][1], 0)
        self.assertGreaterEqual(min(geometry["crop"]), 0)

    def test_region_outside_the_source_refuses(self) -> None:
        with self.assertRaises(ValueError):
            layout.cover([1800, 0, 400, 600], layout.SPEAKER_BAND, (1920, 1080))


class PlanTests(unittest.TestCase):
    def test_plan_places_talk_media_and_both_qr_codes_on_new_lanes(self) -> None:
        doc = with_sources(template())
        place = layout.plan(doc, spec())
        lanes = len(layout.lanes(doc))
        clips = place["clips"]
        self.assertEqual([c["track"] for c in clips], list(range(lanes, lanes + 5)))
        self.assertEqual(
            [c["stream"] for c in clips], ["video", "video", "audio", "image", "image"]
        )
        for clip in clips[:3]:
            self.assertEqual((clip["mediaStart"], clip["duration"]), ("100", "30"))
        self.assertEqual((clips[3]["start"], clips[3]["duration"]), (0, "30"))
        self.assertEqual((clips[4]["start"], clips[4]["duration"]), ("30", "5/2"))
        self.assertAlmostEqual(clips[3]["scale"], 216 / 348, places=5)
        self.assertEqual(place["canvas"], {"width": 1080, "height": 1920})

    def test_end_card_follows_a_take_shorter_than_itself(self) -> None:
        place = layout.plan(with_sources(template()), spec(take={"start": 0, "end": 2}))
        self.assertEqual((place["clips"][4]["start"], place["clips"][4]["duration"]), ("2", "5/2"))

    def test_unknown_source_refuses(self) -> None:
        with self.assertRaises(ValueError):
            layout.plan(with_sources(template()), spec(talkSourceId=7))


class FinishTests(unittest.TestCase):
    def finished(self, **changes) -> dict:
        doc = with_sources(template())
        data = spec(**changes)
        return layout.finish(placed(doc, layout.plan(doc, data)), data)

    def test_overlays_follow_the_take_by_their_template_role(self) -> None:
        clips = by_ident(self.finished())
        seconds = {
            k: (v["start"] / TICKS, (v["start"] + v["duration"]) / TICKS) for k, v in clips.items()
        }
        self.assertEqual(seconds["vp-background"], (0, 32.5))
        self.assertEqual(seconds["vp-captions"], (0, 32.5))
        self.assertEqual(seconds["vp-hook"], (0, 30))
        self.assertEqual(seconds["vp-end-card"], (30, 32.5))
        self.assertEqual(seconds["vp-name"], (1.0, 4.5))
        self.assertEqual(clips["vp-hook"]["mediaDuration"], clips["vp-hook"]["duration"])

    def test_talk_media_end_with_the_take_before_the_end_card(self) -> None:
        lanes = layout.lanes(self.finished())
        media = [m for lane in lanes for m in lane["medias"] if m["_type"] in layout.MEDIA]
        talk = [m for m in media if m["_type"] in ("VMFile", "AMFile")]
        self.assertEqual({m["start"] + m["duration"] for m in talk}, {30 * TICKS})
        end_card = by_ident(self.finished())["vp-end-card"]
        self.assertEqual(end_card["start"], 30 * TICKS)

    def test_text_replaces_lines_and_keeps_each_line_style(self) -> None:
        hook = by_ident(self.finished())["vp-hook"]["def"]
        self.assertEqual(hook["text"], "FIRST\nSECOND LINE")
        colors = [
            (a["rangeStart"], a["rangeEnd"], a["value"])
            for a in hook["textAttributes"]["keyframes"][0]["value"]
            if a["name"] == "fgColor"
        ]
        self.assertEqual(colors, [(0, 6, "(255,255,255,255)"), (6, 17, "(220,255,107,255)")])
        sizes = [
            a for a in hook["textAttributes"]["keyframes"][0]["value"] if a["name"] == "fontSize"
        ]
        self.assertEqual((sizes[0]["rangeStart"], sizes[0]["rangeEnd"]), (0, 17))

    def test_lanes_put_media_above_the_background_and_the_end_qr_on_top(self) -> None:
        lanes = layout.lanes(self.finished())
        kinds = [lane["medias"][0]["_type"] for lane in lanes]
        self.assertEqual(lanes[0]["medias"][0]["attributes"]["ident"], "vp-background")
        self.assertEqual(kinds[1:5], ["VMFile", "VMFile", "AMFile", "IMFile"])
        self.assertEqual(kinds[-1], "IMFile")
        self.assertGreater(lanes[-1]["medias"][0]["start"], 0)
        self.assertEqual([lane["trackIndex"] for lane in lanes], list(range(len(lanes))))

    def test_name_card_fade_still_spans_its_clip_after_finish(self) -> None:
        clips = by_ident(self.finished())
        for ident in ("vp-name-card", "vp-name"):
            fade = clips[ident]["effects"][0]
            self.assertEqual(fade["effectName"], "fade")
            self.assertEqual((fade["start"], fade["duration"]), (0, clips[ident]["duration"]))

    def test_wrong_line_count_and_unknown_idents_refuse(self) -> None:
        for text in ({"vp-hook": ["ONLY ONE"]}, {"vp-nope": ["X"]}):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.finished(text=text)

    def test_fixed_element_that_does_not_fit_refuses(self) -> None:
        # A 1 s take and the 2.5 s end card end before the 1.0-4.5 s name card.
        with self.assertRaises(ValueError):
            self.finished(take={"start": 0, "end": 1})


class CliTests(unittest.TestCase):
    def test_plan_writes_once_and_refuses_a_different_existing_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "short.tscproj"
            project.write_text(json.dumps(with_sources(template())))
            spec_path = root / "spec.json"
            spec_path.write_text(json.dumps(spec()))
            output = root / "place.json"
            argv = ["plan", str(project), "--spec", str(spec_path), "--output", str(output)]
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(layout.main(argv), 0)
                self.assertEqual(layout.main(argv), 0)
            self.assertTrue(json.loads(out.getvalue().splitlines()[0])["ok"])
            output.write_text("{}")
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(layout.main(argv), 1)
            self.assertIn("different content", json.loads(err.getvalue())["error"])

    def test_main_budget_includes_end_card(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = root / "short.tscproj"
            project.write_text(json.dumps(with_sources(template())))
            spec_path = root / "spec.json"
            for end, status in [("297.5", 0), ("297.501", 1)]:
                spec_path.write_text(json.dumps(spec(take={"start": 0, "end": end})))
                out = root / (end + ".json")
                with (
                    contextlib.redirect_stdout(io.StringIO()),
                    contextlib.redirect_stderr(io.StringIO()) as err,
                ):
                    self.assertEqual(
                        layout.main(
                            [
                                "plan",
                                str(project),
                                "--spec",
                                str(spec_path),
                                "--output",
                                str(out),
                                "--main-video-limit",
                            ]
                        ),
                        status,
                    )
                self.assertEqual(out.exists(), status == 0)
                if status:
                    self.assertIn("end card", err.getvalue())

    def test_finish_keeps_the_native_loudness_sentinel_verbatim(self) -> None:
        sentinel = "-1.79769313486232e+308"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            doc = with_sources(template())
            data = spec()
            text = json.dumps(placed(doc, layout.plan(doc, data)))
            text = text.replace(
                '"sourceTracks": []', f'"sourceTracks": [{{"integratedLUFS": {sentinel}}}]', 1
            )
            project = root / "placed.tscproj"
            project.write_text(text)
            spec_path = root / "spec.json"
            spec_path.write_text(json.dumps(data))
            output = root / "final.tscproj"
            argv = ["finish", str(project), "--spec", str(spec_path), "--output", str(output)]
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(layout.main(argv), 0)
            written = output.read_text()
            self.assertIn(f'"integratedLUFS": {sentinel}', written)
            self.assertNotIn("Infinity", written)

    def test_nonstandard_json_constants_refuse(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.tscproj"
            path.write_text('{"a": NaN}')
            with self.assertRaises(ValueError):
                layout.read_project(path)

    def test_invalid_specs_refuse(self) -> None:
        cases = [
            spec(schema_version=2),
            spec(talkSourceId="40"),
            spec(take={"start": 5, "end": 5}),
            spec(regions={"slide": [0, 0, 10, 10]}),
            spec(regions={"slide": [0, 0, 0, 10], "speaker": [0, 0, 10, 10]}),
            spec(text={"vp-hook": ["two\nlines"]}),
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "spec.json"
            for data in cases:
                path.write_text(json.dumps(data))
                with self.subTest(data=data), self.assertRaises(ValueError):
                    layout.read_spec(path)

    def test_shipped_template_is_a_native_format_10_project(self) -> None:
        doc = template()
        self.assertEqual(doc["authoringClientName"]["version"], "2027.0.2")
        self.assertEqual((doc["width"], doc["height"]), (1080.0, 1920.0))
        idents = set(by_ident(doc))
        for ident in ("vp-background", "vp-hook", "vp-captions", "vp-name", "vp-end-text"):
            self.assertIn(ident, idents)
        # The hook must be readable on the first frame (the Shorts thumbnail), so only
        # the name card carries a behavior.
        animated = {k for k, v in by_ident(doc).items() if v.get("effects")}
        self.assertEqual(animated, {"vp-name-card", "vp-name"})

    def test_shipped_captions_keep_the_current_word_readable_off_the_pill(self) -> None:
        # When the highlight moves, the renderer can draw a frame where the current-word
        # text sits off the pill; a stroke in the pill's color keeps it readable there.
        def value(params: dict, key: str) -> float:
            entry = params[key]
            return entry["defaultValue"] if isinstance(entry, dict) else entry

        def find(node):
            if isinstance(node, dict):
                if "dynamic-caption-word-rectangle-color-red" in node:
                    return node
                for child in node.values():
                    found = find(child)
                    if found is not None:
                        return found
            elif isinstance(node, list):
                for child in node:
                    found = find(child)
                    if found is not None:
                        return found
            return None

        params = find(by_ident(template())["vp-captions"])
        self.assertIsNotNone(params)
        for channel in ("red", "green", "blue", "alpha"):
            self.assertEqual(
                value(params, f"dynamic-caption-current-word-stroke-color-{channel}"),
                value(params, f"dynamic-caption-word-rectangle-color-{channel}"),
            )
        self.assertGreater(value(params, "dynamic-caption-current-word-stroke-extra-width"), 0)
        self.assertEqual(value(params, "dynamic-caption-future-word-opacity"), 1.0)
        self.assertEqual(value(params, "dynamic-caption-word-easing-duration"), 0.0)


if __name__ == "__main__":
    unittest.main()
