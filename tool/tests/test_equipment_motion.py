"""Regression tests. Execute this file with the SF3D Python environment."""
from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "web"), str(ROOT)]
import equip
import models
import wear_files as wf
import wear_qa_mask as masks
from wear_qa_inputs import signature


class EquipmentMotion(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.glb = self.root / "character_hero_16.glb"
        self.fit = self.glb.with_suffix(".fit.json")
        self.mask = self.glb.with_suffix(".mask.json")

    def test_imported_slot_and_override(self):
        self.fit.write_text('{"state":{"part":"boot"}}', encoding="utf-8")
        self.assertEqual(wf.fitted_kind(self.glb), "footwear")
        self.assertEqual(wf.layer_value(self.glb), 1.5)
        self.fit.write_text('{"layer":2.7,"state":{"part":"boot"}}', encoding="utf-8")
        self.assertEqual(wf.layer_value(self.glb), 2.7)

    def test_mask_order(self):
        rows = [[1, 2, 3], [4, 5, 6, 0, 7, 0], [4, 5, 6, 1, 0, 0]]
        for order in [rows, rows[::-1]]:
            self.mask.write_text(json.dumps(order), encoding="utf-8")
            self.assertEqual(masks.read_mask(self.mask), ({(1, 2, 3)}, {(4, 5, 6): (0, 7, 0)}, 1))

    def test_inputs(self):
        rigged = self.root / "hero_landmarks_rigged.glb"
        cfg = {"work_dir": self.root, "export_dir": self.root}
        initial = signature(cfg, rigged, self.glb)
        self.mask.write_text("[]", encoding="utf-8")
        changed = signature(cfg, rigged, self.glb)
        self.assertNotEqual(initial, changed)
        (self.root / "hero_fbx.glb").touch()
        self.assertNotEqual(changed, signature(cfg, rigged, self.glb))

    def test_separate_peaks(self):
        row = equip._qa_rows({"covered": 12, "edge": 2, "hidden": 0, "clips": [{
            "clip": "cast", "poke_share": 0, "worst_frame": 69, "edge_share": .12,
            "edge_pokes": 2, "edge_frame": 13, "hole_share": 0}]})[0]
        self.assertTrue(row["bad"])
        self.assertIsNone(row["holes"])
        self.assertEqual((row["edgeFrame"], row["frame"]), (13, 69))

    def test_partial_release(self):
        drafts = [dict(in_export=i == 1, category="test", stem=str(i)) for i in range(4)]
        results = [dict(ok=True), dict(ok=False, log="failure"), OSError("read only")]
        with patch.object(models, "drafts", return_value=drafts), patch.object(models, "release", side_effect=results):
            r = models.release_all()
        self.assertFalse(r["ok"])
        self.assertEqual(r["kept"], ["test/1"])
        self.assertEqual(r["released"], ["test/0"])
        self.assertEqual(len(r["failed"]), 2)


if __name__ == "__main__":
    unittest.main()
