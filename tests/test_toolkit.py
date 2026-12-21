import shutil
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from reelkit import canvas, dimensions, grade_settings
from make_reel import render


class SettingsTests(unittest.TestCase):
    def test_auto_orientation(self):
        self.assertEqual(canvas({"long_edge": 1920}, [(3840, 2160)]), (1920, 1080))
        self.assertEqual(canvas({"long_edge": 1920}, [(1080, 1920)]), (1080, 1920))
        self.assertEqual(canvas({"aspect": "1:1", "long_edge": 1080}, [(1920, 1080)]), (1080, 1080))

    def test_rotation_and_grade(self):
        self.assertEqual(dimensions({"width": 1920, "height": 1080,
                                     "side_data_list": [{"rotation": 90}]}), (1080, 1920))
        self.assertEqual(grade_settings({"grade": {"exposure": 0.2}}, {"grade": {"warmth": 0.05}})["exposure"], 0.2)
        with self.assertRaises(ValueError):
            grade_settings({}, {"grade": {"sharpen": 2}})

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_render_synthetic_clip(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                            "testsrc2=size=320x180:rate=30", "-f", "lavfi", "-i",
                            "sine=frequency=440:sample_rate=48000", "-t", "1.5",
                            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(source)], check=True)
            plan = {"fps": 30, "long_edge": 320, "music": "source.mp4", "music_start": 0.1,
                    "grade": {"exposure": 0.1, "warmth": 0.02}, "cuts": [
                {"file": "source.mp4", "start": 0, "duration": 0.5},
                {"file": "source.mp4", "start": 0.75, "duration": 0.5}]}
            output = root / "result.mp4"
            render(root, plan, output, preview=True)
            self.assertTrue(output.is_file())
            with self.assertRaises(FileExistsError):
                render(root, plan, output)
            with self.assertRaises(ValueError):
                render(root, plan, source, overwrite=True)
            analyzer = Path(__file__).resolve().parents[1] / "analyze.py"
            subprocess.run([sys.executable, str(analyzer), str(root)], check=True)
            report = json.loads((root / "_analysis" / "plan_data.json").read_text(encoding="utf-8"))
            self.assertTrue(report["clips"])
            self.assertTrue((root / "_analysis" / report["clips"][0]["contact_sheet"]).is_file())


if __name__ == "__main__":
    unittest.main()
