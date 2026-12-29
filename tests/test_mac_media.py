import importlib.util
import json
import unittest
from pathlib import Path
from unittest.mock import patch

ENTRY = Path(__file__).resolve().parents[1] / "skills/mac-camtasia/scripts/media.py"
spec = importlib.util.spec_from_file_location("mac_media", ENTRY)
assert spec and spec.loader
media = importlib.util.module_from_spec(spec)
spec.loader.exec_module(media)


class MediaTests(unittest.TestCase):
    def test_window_transcribes_staged_recording(self):
        response = json.dumps({"words": 11, "suspiciousSpans": []})
        with patch("subprocess.run") as child:
            child.return_value.returncode = 0
            child.return_value.stdout = response
            self.assertEqual(media.run(["transcribe", "--window", "1", "3"])["words"], 11)
            self.assertEqual(
                child.call_args.args[0][-6:],
                ["video.mp4", "--output", "words.json", "--window", "1.0", "3.0"],
            )

    def test_failed_qr_check_reaches_main(self):
        with patch("subprocess.run") as child:
            child.return_value.returncode = 1
            child.return_value.stdout = json.dumps({"ok": False, "failures": ["header QR missing"]})
            result = media.run(["verify", "https://example.com"])
            self.assertFalse(result["ok"])
            self.assertEqual(result["failures"], ["header QR missing"])
