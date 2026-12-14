import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import subprocess
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cloth_fix_qa_visual as qa


class VisualTest(unittest.TestCase):
    # //#GPT: exposed edges and the blue lining are not skin leaks.
    def test_islands(self):
        with TemporaryDirectory() as d:
            png = Path(d) / "id.png"
            a = np.zeros((60, 60, 3), dtype=np.uint8)
            a[:] = [255, 0, 255]
            a[5:55, 5:55] = [0, 255, 0]
            a[5:15, 5:15] = [0, 255, 255]
            a[20:25, 20:27] = [0, 255, 255]
            a[30:35, 20:27] = [255, 255, 0]
            a[40:45, 20:27] = [0, 0, 255]
            a[40:45, 40:45] = [255, 0, 255]
            Image.fromarray(a).save(png)
            m = qa.measure(png)
            self.assertEqual(m["skin_inside"], 35)
            self.assertEqual(m["inner_inside"], 35)
            self.assertEqual(m["lining_px"], 35)
            self.assertEqual(m["background_inside"], 25)
            self.assertEqual(m["regions"]["skin_inside"][0]["xywh"], [20, 20, 7, 5])

    # //#GPT: a missing render must fail even with a matching previous PNG.
    def test_stale(self):
        with TemporaryDirectory() as d:
            (Path(d) / "Idle_000_0.png").write_bytes(b"old")
            args = ["qa", "--project", d, "--out", d, "--clips", "Idle", "--angles", "0"]
            with patch.object(sys, "argv", args), patch.object(qa, "cfg", return_value={"godot_exe": "test"}), \
                    patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")):
                with self.assertRaises(SystemExit):
                    qa.main()
            report = qa.json.loads((Path(d) / "qa_visual.json").read_text(encoding="utf-8"))
            self.assertTrue(report["bad"])
            self.assertFalse(report["rows"])
            self.assertEqual(len(report["errors"]), 1)


if __name__ == "__main__":
    unittest.main()
