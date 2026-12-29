from __future__ import annotations

import contextlib
from fractions import Fraction
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/talk-shorts/scripts"))
sys.path.insert(0, str(ROOT / "skills/short-build/scripts"))
import layout  # noqa: E402
import measure  # noqa: E402
import transcribe  # noqa: E402
import verify  # noqa: E402
import words  # noqa: E402

MASTER = ROOT / "skills/talk-shorts/assets/master.json"


def quiet(function, *args, **kwargs):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = function(*args, **kwargs)
    return code, out.getvalue(), err.getvalue()


def whisper_result(*items: tuple[str, float]) -> dict:
    return {"segments": [{"words": [{"word": text, "start": start} for text, start in items]}]}


class TranscribeTests(unittest.TestCase):
    def test_script_entry_leaves_no_bytecode_in_the_skill_scripts_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            scripts = Path(tmp, "skills/talk-shorts/scripts")
            scripts.mkdir(parents=True)
            for name in ("transcribe.py", "words.py"):
                shutil.copyfile(ROOT / "skills/talk-shorts/scripts" / name, scripts / name)
            output = Path(tmp, "words.json")
            output.write_text(json.dumps({"words": [{"text": "Hello", "start": "1.0"}]}))
            env = os.environ.copy()
            env.pop("PYTHONDONTWRITEBYTECODE", None)
            env.pop("PYTHONPYCACHEPREFIX", None)
            result = subprocess.run(
                [
                    sys.executable,
                    str(scripts / "transcribe.py"),
                    "talk.mp4",
                    "--output",
                    str(output),
                ],
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertTrue(json.loads(result.stdout)["reused"])
            self.assertFalse((scripts / "__pycache__").exists())

    def test_letter_script_uses_unicode_names_and_ignores_nonletters(self):
        samples = {
            "é": "LATIN",
            "Ａ": "LATIN",
            "Ж": "CYRILLIC",
            "ع": "ARABIC",
            "漢": "CJK",
            "あ": "CJK",
            "カ": "CJK",
            "ｰ": "CJK",
            "한": "CJK",
            "﨑": "CJK",
            "1": None,
            "!": None,
            "\u0301": None,
        }
        for char, expected in samples.items():
            with self.subTest(char=char):
                self.assertEqual(transcribe.letter_script(char), expected)

    def test_onsets_are_trimmed_millisecond_strings_that_always_advance(self):
        result = whisper_result((" Hello", 0.0004), (" world.", 0.5), (" again", 0.5), ("  ", 0.7))
        self.assertEqual(
            transcribe.onsets(result),
            [
                {"text": "Hello", "start": "0.000"},
                {"text": "world.", "start": "0.500"},
                {"text": "again", "start": "0.501"},
            ],
        )

    def test_a_recording_without_speech_refuses(self):
        with self.assertRaises(transcribe.Refusal):
            transcribe.onsets(whisper_result(("", 1.0)))

    def test_run_writes_the_words_once_and_reuses_them(self):
        calls = []

        def recognize(path: Path) -> dict:
            calls.append(path)
            return whisper_result((" One", 1.25), (" two", 2.0))

        with tempfile.TemporaryDirectory() as tmp:
            recording, output = Path(tmp, "talk.mp4"), Path(tmp, "words.json")
            recording.write_bytes(b"video")
            first = transcribe.run(recording, output, recognize)
            second = transcribe.run(recording, output, recognize)
            saved = json.loads(output.read_text())
        self.assertEqual(len(calls), 1)
        self.assertEqual((first["reused"], second["reused"]), (False, True))
        self.assertEqual(saved["schema_version"], 1)
        self.assertEqual(saved["words"][0], {"text": "One", "start": "1.250"})
        self.assertEqual(second["lastStart"], "2.000")
        self.assertEqual(first["suspiciousSpans"], [])
        self.assertEqual(second["suspiciousSpans"], [])

    def test_only_actual_runs_of_at_least_four_collapsed_onsets_are_reported(self):
        result = whisper_result(
            ("One", 1),
            ("two", 1),
            ("three", 1),
            ("four", 1),
            ("Five", 2),
            ("six", 2),
            ("seven", 2),
            ("eight", 2),
            ("nine", 2),
            ("Ten", 3),
            ("eleven", 3.001),
            ("twelve", 3.002),
            ("thirteen", 3.003),
            ("fourteen", 3.004),
        )
        with tempfile.TemporaryDirectory() as tmp:
            recording, output = Path(tmp, "talk.mp4"), Path(tmp, "words.json")
            recording.touch()
            report = transcribe.run(recording, output, lambda _: result)
            reused = transcribe.run(recording, output)
        self.assertEqual(
            report["suspiciousSpans"],
            [
                {
                    "start": 2.001,
                    "end": 3.0,
                    "first": 5,
                    "last": 8,
                    "reason": "collapsed_onsets",
                    "text": "six seven eight nine",
                }
            ],
        )
        self.assertEqual(reused["suspiciousSpans"], [])

    def test_stdout_reports_words_with_letters_outside_the_majority_script(self):
        recognize = Mock(
            return_value=whisper_result(
                ("Café", 1),
                ("conversation", 2),
                ("2026!", 3),
                ("sтop", 4),
                ("漢", 5),
                ("العَرَبِيَّة", 6),
                ("today", 7),
            )
        )
        with tempfile.TemporaryDirectory() as tmp:
            recording, output = Path(tmp, "talk.mp4"), Path(tmp, "words.json")
            recording.touch()
            argv = [str(recording), "--output", str(output)]
            with patch.dict(sys.modules, {"mlx_whisper": Mock(transcribe=recognize)}):
                code, stdout, stderr = quiet(transcribe.main, argv)
            reused_code, reused_stdout, _ = quiet(transcribe.main, argv)
        self.assertEqual((code, reused_code, stderr), (0, 0, ""))
        expected = [
            {
                "start": 4.0,
                "end": 7.0,
                "first": 3,
                "last": 5,
                "reason": "outside_dominant_script",
                "text": "sтop 漢 العَرَبِيَّة",
            }
        ]
        self.assertEqual(json.loads(stdout)["suspiciousSpans"], expected)
        self.assertEqual(json.loads(reused_stdout)["suspiciousSpans"], expected)

    def test_japanese_iteration_and_prolonged_sound_marks_leave_no_spans(self):
        result = whisper_result(("日本語", 1), ("スーパー", 2), ("時々", 3))
        with tempfile.TemporaryDirectory() as tmp:
            recording, output = Path(tmp, "talk.mp4"), Path(tmp, "words.json")
            recording.touch()
            report = transcribe.run(recording, output, lambda _: result)
        self.assertEqual(report["suspiciousSpans"], [])

    def test_tie_and_three_way_plurality_leave_no_script_spans(self):
        cases = {
            "tie": ("cat", "кот"),
            "plurality": ("cats", "кот", "猫又"),
        }
        for case, tokens in cases.items():
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                recording, output = Path(tmp, "talk.mp4"), Path(tmp, "words.json")
                recording.touch()
                result = whisper_result(*[(token, i) for i, token in enumerate(tokens, 1)])
                report = transcribe.run(recording, output, lambda _: result)
                self.assertEqual(report["suspiciousSpans"], [])

    def test_full_and_window_transcription_disable_previous_text_conditioning(self):
        with tempfile.TemporaryDirectory() as tmp:
            recording = Path(tmp, "talk.mp4")
            recording.touch()
            for flags, timestamps in (([], "0"), (["--window", "2", "4.5"], [2.0, 4.5])):
                with self.subTest(flags=flags):
                    backend = Mock(return_value=whisper_result(("Hello", 2.1)))
                    output = Path(tmp, "window.json" if flags else "words.json")
                    model = (
                        {"CAMTASIA_WHISPER_MODEL": str(Path(tmp, "pinned-model"))} if flags else {}
                    )
                    with (
                        patch.dict(os.environ, model, clear=True),
                        patch.dict(sys.modules, {"mlx_whisper": Mock(transcribe=backend)}),
                    ):
                        code, stdout, stderr = quiet(
                            transcribe.main, [str(recording), "--output", str(output), *flags]
                        )
                    self.assertEqual((code, stderr), (0, ""))
                    self.assertEqual(json.loads(stdout)["lastStart"], "2.100")
                    backend.assert_called_once_with(
                        str(recording),
                        path_or_hf_repo=model.get("CAMTASIA_WHISPER_MODEL", transcribe.MODEL),
                        word_timestamps=True,
                        condition_on_previous_text=False,
                        clip_timestamps=timestamps,
                    )

    def test_a_missing_recording_refuses_with_an_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, _, err = quiet(
                transcribe.main, [str(Path(tmp, "no.mp4")), "--output", str(Path(tmp, "w.json"))]
            )
        self.assertEqual(code, 1)
        self.assertIn("no recording", json.loads(err)["error"])


TALK = [
    {"text": "Who", "start": "0"},
    {"text": "reviews?", "start": "0.5"},
    {"text": "Nobody", "start": "1.0"},
    {"text": "does", "start": "1.4"},
    {"text": "anymore", "start": "4.0"},
    {"text": "really.", "start": "4.5"},
]


class WordsTests(unittest.TestCase):
    def test_lines_break_on_sentence_ends_and_pauses(self):
        rows = words.lines(TALK, None, None)
        self.assertEqual(
            [row["text"] for row in rows], ["Who reviews?", "Nobody does", "anymore really."]
        )
        self.assertEqual(rows[1], {"first": 2, "start": 1.0, "end": 4.0, "text": "Nobody does"})
        self.assertEqual(rows[2]["end"], 5.0)

    def test_lines_keep_only_the_requested_window(self):
        rows = words.lines(TALK, words.seconds("1.2"), words.seconds("3"))
        self.assertEqual([row["first"] for row in rows], [2])

    def test_take_lists_words_with_their_ends(self):
        self.assertEqual(
            words.take(TALK, words.seconds(1), words.seconds(4)),
            [
                {"index": 2, "start": 1.0, "end": 1.4, "text": "Nobody"},
                {"index": 3, "start": 1.4, "end": 4.0, "text": "does"},
            ],
        )

    def test_correct_replaces_and_deletes_checked_words(self):
        spec = {
            "schema_version": 1,
            "edits": [
                {"index": 2, "expected": "Nobody", "text": "No one"},
                {"index": 4, "expected": "anymore", "text": ""},
            ],
        }
        kept, applied = words.correct(TALK, spec)
        self.assertEqual(
            [w["text"] for w in kept], ["Who", "reviews?", "No one", "does", "really."]
        )
        self.assertEqual(kept[2]["start"], "1.0")
        self.assertEqual(applied[1], {"index": 4, "from": "anymore", "to": ""})

    def test_correct_refuses_stale_or_repeated_edits(self):
        stale = {"schema_version": 1, "edits": [{"index": 0, "expected": "Why", "text": "How"}]}
        twice = {
            "schema_version": 1,
            "edits": [
                {"index": 0, "expected": "Who", "text": "Whom"},
                {"index": 0, "expected": "Who", "text": "Who"},
            ],
        }
        for spec in (stale, twice, {"schema_version": 1, "edits": []}):
            with self.subTest(spec=spec), self.assertRaises(words.Refusal):
                words.correct(TALK, spec)

    def test_correct_command_writes_a_new_file_and_never_overwrites_the_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp, "words.json")
            source.write_text(json.dumps({"schema_version": 1, "words": TALK}))
            spec = Path(tmp, "edits.json")
            spec.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "edits": [{"index": 5, "expected": "really.", "text": "really!"}],
                    }
                )
            )
            output = Path(tmp, "fixed.json")
            args = ["correct", str(source), "--spec", str(spec), "--output"]
            first = quiet(words.main, [*args, str(output)])
            again = quiet(words.main, [*args, str(output)])
            onto_source = quiet(words.main, [*args, str(source)])
            fixed = json.loads(output.read_text())
            untouched = json.loads(source.read_text())
        self.assertEqual((first[0], again[0], onto_source[0]), (0, 0, 1))
        self.assertEqual(fixed["words"][5]["text"], "really!")
        self.assertEqual(untouched["words"][5]["text"], "really.")

    def test_a_file_that_is_not_words_refuses(self):
        cases = {
            "text and start": {"schema_version": 1, "words": [{"text": "x", "start": 0, "end": 1}]},
            "run transcribe.py": [],
        }
        for needle, content in cases.items():
            with self.subTest(needle=needle), tempfile.TemporaryDirectory() as tmp:
                bad = Path(tmp, "words.json")
                bad.write_text(json.dumps(content))
                code, _, err = quiet(words.main, ["lines", str(bad)])
                self.assertEqual(code, 1)
                self.assertIn(needle, json.loads(err)["error"])


SIZE = (1920, 1080)


def body(x: float, y: float, w: float = 0.08, h: float = 0.25, confidence: float = 0.8) -> dict:
    return {"x": x, "y": y, "w": w, "h": h, "confidence": confidence}


class ProposalTests(unittest.TestCase):
    def test_the_body_seen_most_often_sets_the_window(self):
        rows = [
            {"faces": [], "bodies": [body(0.10, 0.22), body(0.89, 0.36)]},
            {"faces": [], "bodies": [body(0.12, 0.22)]},
            {"faces": [], "bodies": [body(0.14, 0.21)]},
        ]
        result = measure.propose(rows, SIZE, sample_step=Fraction(1))
        x, y, w, h = result["speaker"]
        self.assertEqual(result["bodyFrames"], 3)
        self.assertLess(x + w, 0.89 * SIZE[0])
        self.assertAlmostEqual(w / h, 1080 / 890, places=2)
        self.assertLess(y, 0.21 * SIZE[1])
        self.assertEqual(result["others"][0]["frames"], 1)

    def test_a_tie_goes_to_the_cluster_holding_faces(self):
        face = {"x": 0.92, "y": 0.38, "w": 0.03, "h": 0.05, "confidence": 0.9}
        rows = [{"faces": [face], "bodies": [body(0.10, 0.22), body(0.89, 0.36)]}]
        x, _, w, _ = measure.propose(rows, SIZE, sample_step=Fraction(1))["speaker"]
        self.assertGreater(x + w, 0.89 * SIZE[0])

    def test_distant_detections_below_the_speaker_form_their_own_cluster(self):
        rows = [{"faces": [], "bodies": [body(0.10, 0.22)]} for _ in range(4)]
        rows[0]["bodies"].append(body(0.10, 0.57, w=0.15, h=0.2))
        result = measure.propose(rows, SIZE, sample_step=Fraction(1))
        self.assertEqual(result["bodyFrames"], 4)
        self.assertEqual(result["others"][0]["frames"], 1)

    def test_the_window_stays_inside_the_pane(self):
        rows = [{"faces": [], "bodies": [body(x, 0.22)]} for x in (0.02, 0.15, 0.27)]
        pane = [30, 150, 570, 705]
        x, y, w, h = measure.propose(rows, SIZE, pane, sample_step=Fraction(1))["speaker"]
        self.assertGreaterEqual(x, 30)
        self.assertLessEqual(x + w, 600)
        self.assertGreaterEqual(y, 150)
        self.assertLessEqual(y + h, 855)

    def test_a_pane_excludes_people_outside_it_from_the_choice(self):
        pictured = body(0.89, 0.36)
        rows = [{"faces": [], "bodies": [pictured, body(0.10, 0.22)]} for _ in range(3)]
        rows[2]["bodies"] = [pictured]
        result = measure.propose(rows, SIZE, [30, 150, 570, 705], sample_step=Fraction(1))
        self.assertEqual(result["bodyFrames"], 2)
        self.assertEqual(result["others"], [])
        x, _, w, _ = result["speaker"]
        self.assertLessEqual(x + w, 600)

    def test_nobody_found_proposes_nothing(self):
        rows = [{"faces": [], "bodies": [body(0.1, 0.2, confidence=0.2)]}]
        self.assertIsNone(measure.propose(rows, SIZE, sample_step=Fraction(1))["speaker"])


class FakeTools:
    """Answers ffprobe, ffmpeg and swift calls the way the real tools would."""

    def __init__(self, vision: object, probe: dict | None = None):
        self.vision = vision
        self.probe = probe or {"streams": [{"width": 1920, "height": 1080}]}
        self.calls: list[list[str]] = []

    def __call__(self, command: list[str]) -> str:
        self.calls.append(command)
        if command[0] == "ffprobe":
            return json.dumps(self.probe)
        if command[0] == "ffmpeg":
            target = Path(command[-1])
            if "%04d" in target.name:
                for n in (1, 2):
                    (target.parent / f"{n:04d}.jpg").write_bytes(b"jpg")
            else:
                target.write_bytes(b"image")
            return ""
        return json.dumps(self.vision(command) if callable(self.vision) else self.vision)


class MeasureCommandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.recording = self.dir / "talk.mp4"
        self.recording.write_bytes(b"video")

    def test_faces_writes_detections_and_a_grid_frame(self):
        rows = [{"file": "0001.jpg", "faces": [], "bodies": [body(0.1, 0.22)]}]
        tools = FakeTools(rows)
        args = [
            "faces",
            str(self.recording),
            "--start",
            "10",
            "--end",
            "30",
            "--work",
            str(self.dir / "m"),
        ]
        code, out, _ = quiet(measure.main, args, run=tools)
        result = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(result["size"], [1920, 1080])
        self.assertIsNotNone(result["speaker"])
        self.assertEqual(json.loads((self.dir / "m/people.json").read_text()), rows)
        self.assertTrue((self.dir / "m/grid.jpg").is_file())

    def measure_overlays(self, head: int) -> dict:
        size = (3840, 2160)
        rows = [{"file": f"{i + 1:04}.jpg", "faces": [], "bodies": []} for i in range(40)]
        for i, top, chin in [(2, head, head + 190), (4, head + 12, head + 200), (12, 580, 842)]:
            rows[i]["bodies"] = [body(0.4, top / size[1], h=875 / size[1])]
            rows[i]["faces"] = [body(0.42, (chin - 100) / size[1], w=0.03, h=100 / size[1])]
        tools = FakeTools(rows, {"streams": [{"width": size[0], "height": size[1]}]})
        code, out, err = quiet(
            measure.main,
            [
                "faces",
                str(self.recording),
                "--start",
                "10",
                "--end",
                "30",
                "--work",
                str(self.dir / "m"),
            ],
            run=tools,
        )
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def test_faces_widens_to_clear_card_and_captions(self):
        result = self.measure_overlays(600)
        _, y, w, h = result["speaker"]
        # The old 1.6-body-height window mapped the in-card head top to 97 px.
        self.assertGreater(w, 1699)
        self.assertAlmostEqual(w / h, 1080 / 890, places=2)
        self.assertLessEqual(y + h, 2160)
        self.assertGreaterEqual((600 - y) * 890 / h, 140)
        self.assertLessEqual((842 - y) * 890 / h, 275)
        self.assertEqual(result["overlayShortfall"], {"nameCardPx": 0, "captionsPx": 0})
        # A taller head position after the card ends does not need card clearance.
        self.assertLess((580 - y) * 890 / h, 140)

    def test_later_head_stays_visible_after_the_card_disappears(self):
        size = (3840, 2160)
        rows = [
            {
                "bodies": [body(0.4, top / 2160, h=875 / 2160)],
                "faces": [body(0.42, (chin - 100) / 2160, w=0.03, h=100 / 2160)],
            }
            for top, chin in [(600, 822), (245, 385)]
        ]
        rows = [{}, rows[0], *([{}] * 6), rows[1]]
        result = measure.propose(rows, size, sample_step=Fraction(1))
        _, y, _, h = result["speaker"]
        self.assertLessEqual(y, 245)
        self.assertGreaterEqual((600 - y) * 890 / h, 140)
        self.assertLessEqual((822 - y) * 890 / h, 275)
        self.assertEqual(result["overlayShortfall"], {"nameCardPx": 0, "captionsPx": 0})

    def test_smaller_crop_clears_overlays_and_contains_the_body(self):
        rows = [
            {
                "bodies": [body(0.4, 175 / 2160, h=875 / 2160)],
                "faces": [body(0.42, 215 / 2160, w=0.03, h=100 / 2160)],
            }
        ]
        result = measure.propose([{}, *rows], (3840, 2160), sample_step=Fraction(1))
        x, y, w, h = result["speaker"]
        self.assertLess(h, 1400)
        self.assertGreaterEqual(y, 0)
        self.assertLessEqual(x, 0.4 * 3840)
        self.assertGreaterEqual(x + w, 0.48 * 3840)
        self.assertGreaterEqual(y + h, 1050)
        self.assertGreaterEqual((175 - y) * 890 / h, 140)
        self.assertLessEqual((315 - y) * 890 / h, 275)
        self.assertEqual(result["overlayShortfall"], {"nameCardPx": 0, "captionsPx": 0})

    def test_measure_reads_overlays_from_its_acr_sibling(self):
        prefix = "acr__jbaruch__video-policy__"
        for skill in ("talk-shorts", "short-build"):
            shutil.copytree(ROOT / "skills" / skill, self.dir / (prefix + skill))
        script = self.dir / (prefix + "talk-shorts") / "scripts/measure.py"
        probe = (
            "import runpy, sys; m = runpy.run_path(sys.argv[1]); layout = m['layout']; "
            "print(layout.__file__); "
            "print(layout.speaker_overlays(layout.read_project(m['TEMPLATE'])).captions_top)"
        )
        output = subprocess.check_output(
            [sys.executable, "-I", "-B", "-c", probe, str(script)], cwd=self.dir, text=True
        ).splitlines()
        self.assertEqual(
            Path(output[0]), self.dir.resolve() / (prefix + "short-build") / "scripts/layout.py"
        )
        self.assertEqual(float(output[1]), 275)

    def test_faces_reports_the_card_shortfall_when_the_source_edge_prevents_clearance(self):
        result = self.measure_overlays(0)
        _, y, _, h = result["speaker"]
        self.assertGreaterEqual(y, 0)
        self.assertLessEqual(y + h, 2160)
        self.assertAlmostEqual(result["overlayShortfall"]["nameCardPx"], 140 + y * 890 / h)

    def test_faces_refuses_a_pane_outside_the_frame(self):
        args = [
            "faces", str(self.recording), "--start", "0", "--end", "5",
            "--work", str(self.dir / "m"), "--within", "1800,0,400,400",
        ]  # fmt: skip
        code, _, err = quiet(measure.main, args, run=FakeTools([]))
        self.assertEqual(code, 1)
        self.assertIn("--within", json.loads(err)["error"])

    def test_sheet_draws_both_regions(self):
        spec = self.dir / "regions.json"
        spec.write_text(
            json.dumps(
                {"regions": {"slide": [630, 150, 1258, 708], "speaker": [30, 188, 570, 470]}}
            )
        )
        tools = FakeTools([])
        output = self.dir / "sheet.jpg"
        args = [
            "sheet",
            str(self.recording),
            "--start",
            "1",
            "--end",
            "9",
            "--spec",
            str(spec),
            "--output",
            str(output),
        ]
        code, out, _ = quiet(measure.main, args, run=tools)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["output"], str(output))
        filters = tools.calls[-1][tools.calls[-1].index("-vf") + 1]
        self.assertIn("drawbox=x=630:y=150:w=1258:h=708", filters)
        self.assertIn("drawbox=x=30:y=188:w=570:h=470", filters)

    def test_sheet_refuses_a_region_outside_the_frame(self):
        spec = self.dir / "regions.json"
        spec.write_text(
            json.dumps({"regions": {"slide": [630, 150, 1300, 708], "speaker": [0, 0, 10, 10]}})
        )
        args = [
            "sheet",
            str(self.recording),
            "--start",
            "1",
            "--end",
            "9",
            "--spec",
            str(spec),
            "--output",
            str(self.dir / "s.jpg"),
        ]
        code, _, err = quiet(measure.main, args, run=FakeTools([]))
        self.assertEqual(code, 1)
        self.assertIn("regions.slide", json.loads(err)["error"])


class VerifyTests(unittest.TestCase):
    URL = "https://speaking.example"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.render = self.dir / "final.mp4"
        self.render.write_bytes(b"video")
        self.spec = self.dir / "spec.json"
        self.spec.write_text(
            json.dumps({"schema_version": 1, "take": {"start": "831.96", "end": "888.2"}})
        )

    def tools(self, duration="58.767", width=1080, audio=True, decoded=("middle", "end")):
        streams = [{"codec_type": "video", "width": width, "height": 1920}]
        if audio:
            streams.append({"codec_type": "audio"})

        def qr(command: list[str]) -> list[dict]:
            return [
                {"file": f, "payloads": [self.URL] if Path(f).stem in decoded else []}
                for f in command[3:]
            ]

        return FakeTools(qr, {"streams": streams, "format": {"duration": duration}})

    def check(self, tools: FakeTools) -> tuple[int, dict]:
        args = [
            str(self.render),
            "--spec",
            str(self.spec),
            "--url",
            self.URL,
            "--work",
            str(self.dir / "review"),
        ]
        code, out, _ = quiet(verify.main, args, run=tools)
        return code, json.loads(out)

    def test_a_good_render_passes_and_leaves_review_frames(self):
        code, result = self.check(self.tools())
        self.assertEqual((code, result["ok"], result["failures"]), (0, True, []))
        self.assertEqual(
            [Path(f).name for f in result["frames"]], ["hook.png", "middle.png", "end.png"]
        )

    def test_a_render_whose_end_card_covers_the_take_fails(self):
        code, result = self.check(self.tools(duration="56.267"))
        self.assertEqual(code, 1)
        self.assertTrue(any("duration" in f for f in result["failures"]))

    def test_end_card_matches_the_short_build_template(self):
        template = json.loads((ROOT / "skills/short-build/assets/template.json").read_text())
        ticks = layout.tail_ticks(template)
        self.assertEqual(verify.END_CARD * layout.TICKS, ticks)

    def test_each_broken_property_is_named(self):
        cases = {
            "duration": self.tools(duration="50.0"),
            "video stream": self.tools(width=720),
            "audio": self.tools(audio=False),
            "end-card QR": self.tools(decoded=("middle",)),
        }
        for needle, tools in cases.items():
            with self.subTest(needle=needle):
                code, result = self.check(tools)
                self.assertEqual(code, 1)
                self.assertEqual(len(result["failures"]), 1)
                self.assertIn(needle, result["failures"][0])

    def test_a_frame_the_new_render_lacks_is_not_taken_from_an_earlier_run(self):
        review = self.dir / "review"
        review.mkdir()
        (review / "end.png").write_bytes(b"old frame")
        tools = self.tools()
        answer = tools.__call__

        def no_end_frame(command: list[str]) -> str:
            if command[0] == "ffmpeg" and Path(command[-1]).name == "end.png":
                return ""
            return answer(command)

        args = [
            str(self.render),
            "--spec",
            str(self.spec),
            "--url",
            self.URL,
            "--work",
            str(review),
        ]
        code, _, err = quiet(verify.main, args, run=no_end_frame)
        self.assertEqual(code, 1)
        self.assertIn("no frame", json.loads(err)["error"])
        self.assertFalse((review / "end.png").exists())

    def test_a_missing_render_refuses(self):
        self.render.unlink()
        args = [
            str(self.render),
            "--spec",
            str(self.spec),
            "--url",
            self.URL,
            "--work",
            str(self.dir / "r"),
        ]
        code, _, err = quiet(verify.main, args, run=self.tools())
        self.assertEqual(code, 1)
        self.assertIn("short-build", json.loads(err)["error"])


class MasterAssetTests(unittest.TestCase):
    def test_the_master_is_an_empty_landscape_camtasia_project(self):
        doc = json.loads(MASTER.read_text())
        lanes = doc["timeline"]["sceneTrack"]["scenes"][0]["csml"]["tracks"]
        self.assertEqual(doc["version"], "10.0")
        self.assertEqual((doc["width"], doc["height"]), (1920.0, 1080.0))
        self.assertEqual([lane["medias"] for lane in lanes], [[], []])
        self.assertEqual(doc.get("sourceBin", []), [])


if __name__ == "__main__":
    unittest.main()
