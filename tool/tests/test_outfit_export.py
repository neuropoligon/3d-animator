from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from subprocess import CompletedProcess

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wear_outfit_export as export


class OutfitExport(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cfg = dict(export_dir=temp.name, godot_exe="godot")
        self.req = dict(rigged=str(self.root / "hero.glb"), selected=["cap"], strap_strength=65)
        (self.root / "armor").mkdir()
        (self.root / "armor/cap.glb").write_bytes(b"source")

    # //#GPT: The selected list may be stale or malicious. It must not be used as a path.
    def test_selection(self):
        for selected in (["../cap"], ["cap", "cap"], [], [1], ["missing"]):
            with self.assertRaises(ValueError):
                export.run(self.cfg, dict(self.req, selected=selected))
        self.assertFalse((self.root / "outfits").exists())

    # //#GPT: Failed launches leave no partial project and never overwrite an earlier release.
    def test_publish(self):
        def preview(cfg, req, *, open_window, release_dir):
            self.assertFalse(open_window)
            self.assertEqual(req["strap_strength"], 65)
            release_dir.mkdir()
            for name in ("character.glb", "project.godot", "wardrobe.tscn", "wear_cap.glb",
                         "outfit.json", "lining.json", "under.json"):
                (release_dir / name).write_bytes(b"prepared")

        with patch.object(export.wear_motion, "preview", preview), patch.object(export.subprocess, "run") as call:
            call.return_value = CompletedProcess([], 0, "", "")
            first = Path(export.run(self.cfg, self.req)["folder"])
            second = Path(export.run(self.cfg, self.req)["folder"])
            self.assertNotEqual(first, second)
            self.assertEqual((first / "wear_cap.glb").read_bytes(), b"prepared")
            call.return_value = CompletedProcess([], 0, "", "SCRIPT ERROR: bad binding")
            with self.assertRaises(RuntimeError), self.assertLogs(level="ERROR"):
                export.run(self.cfg, self.req)
            self.assertEqual(set((self.root / "outfits").iterdir()), {first, second})
            self.assertEqual((self.root / "armor/cap.glb").read_bytes(), b"source")
