import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ENTRY = Path(__file__).resolve().parents[1] / "skills/mac-camtasia/scripts/media.py"


class MediaTests(unittest.TestCase):
    def test_prefixed_install_transcribes_window_and_propagates_refusal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            entry = root / "acr__jbaruch__video-policy__mac-camtasia/scripts/media.py"
            entry.parent.mkdir(parents=True)
            shutil.copyfile(ENTRY, entry)
            sibling = root / "acr__jbaruch__video-policy__talk-shorts/scripts/transcribe.py"
            sibling.parent.mkdir(parents=True)
            sibling.write_text(
                "import argparse,json,sys\nfrom pathlib import Path\n"
                "p=argparse.ArgumentParser()\np.add_argument('source',type=Path)\n"
                "p.add_argument('--window',nargs=2,type=float)\np.add_argument('--output',type=Path)\n"
                "a=p.parse_args()\n"
                "if not a.source.is_file():\n print(json.dumps({'error':'Provide the recording.'}),file=sys.stderr)\n sys.exit(1)\n"
                "a.output.write_text(json.dumps(a.window))\nprint(json.dumps({'ok':True,'words':11}))\n"
            )
            cmd = [sys.executable, "-B", str(entry), "transcribe", "--window", "1", "3"]
            refused = subprocess.run(cmd, cwd=root, capture_output=True, text=True, check=False)
            self.assertEqual(refused.returncode, 1)
            self.assertEqual(json.loads(refused.stdout)["error"], "Provide the recording.")
            self.assertTrue(refused.stderr)
            (root / "video.mp4").touch()
            done = subprocess.run(cmd, cwd=root, capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(done.stdout)["words"], 11)
            self.assertEqual(json.loads((root / "words.json").read_text()), [1.0, 3.0])

    def test_reversed_window_reports_the_required_order(self):
        done = subprocess.run(
            [sys.executable, "-B", str(ENTRY), "transcribe", "--window", "3", "1"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(done.returncode, 1)
        self.assertIn("0 <= window start < window end", json.loads(done.stdout)["error"])

    def test_render_check_failures_survive_the_cli_boundary(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            entry = root / "mac-camtasia/scripts/media.py"
            entry.parent.mkdir(parents=True)
            shutil.copyfile(ENTRY, entry)
            verify = root / "talk-shorts/scripts/verify.py"
            verify.parent.mkdir(parents=True)
            verify.write_text(
                "import json,sys\nprint(json.dumps({'ok':False,'failures':['header QR missing']}))\nsys.exit(1)\n"
            )
            done = subprocess.run(
                [sys.executable, "-B", str(entry), "verify", "https://example.com"],
                cwd=root,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(done.returncode, 1)
            self.assertEqual(json.loads(done.stdout)["failures"], ["header QR missing"])
