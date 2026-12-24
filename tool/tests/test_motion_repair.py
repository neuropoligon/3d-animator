"""Motion correction must never edit protected points or accept a worse pose."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

TOOL = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(TOOL / "armor_finish"), str(TOOL / "web")]
from motion_repair import propose, verify
from finish_correction import apply_correction


class MotionTest(unittest.TestCase):
    def setUp(self):
        self.neighbors = {i: {i - 1, i + 1} & set(range(10)) for i in range(10)}
        self.samples = {i: ("Spine", (i, 0, 0), (((i, 0, 0),),)) for i in range(10)}
        self.poses = [set(range(5))] * 2

    def test_require_repeat_and_rim(self):
        def run(poses, rim={0}, unsafe=set(), fixed=set()):
            return propose(self.samples, self.neighbors, rim, poses, unsafe, fixed, 100)

        self.assertFalse(run(self.poses[:1]))
        self.assertFalse(run(self.poses, {9}))
        keys = run(self.poses, unsafe={2}, fixed={(3, 0, 0)})
        self.assertEqual(keys, {(0, 0, 0), (1, 0, 0)})
        ok, _, before, after = verify(self.samples, self.neighbors, {0}, self.poses, keys, {2})
        self.assertTrue(ok)
        self.assertEqual(sum(map(bool, before)), 2)
        self.assertFalse(any(after))

    def test_reject_new_opening(self):
        poses = self.poses + [set(range(1, 6))]
        ok, *_ = verify(self.samples, self.neighbors, {0}, poses, {(0, 0, 0)}, set())
        self.assertFalse(ok)

    def test_neighbor_lookup(self):
        self.samples[0] = ("Spine", (0, 0, 0), (((0, 0, 0), (1, 1, 1)),))
        ok, removed, *_ = verify(self.samples, self.neighbors, {0}, self.poses, {(0, 0, 0)}, set())
        self.assertFalse(ok)
        self.assertFalse(removed)

    # //#GPT: rejected candidates must leave the published copy untouched.
    def test_publish(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            old = [[1, 2, 3], [2, 3, 4], [4, 5, 6, 0, 1, 0]]
            dest = folder / "result.mask.json"
            dest.write_text(json.dumps(old), encoding="utf8")
            candidate = folder / "candidate.mask.json"
            candidate.write_text(json.dumps(old[1:2]), encoding="utf8")
            stats = dict(maskStats={})
            report = dict(
                flagged=1,
                correction=dict(before=2, after=1, restored=1, facesBefore=9, facesAfter=5, keys=old[:1]),
            )
            with self.assertRaises(ValueError):
                apply_correction(folder, stats, report)
            self.assertEqual(json.loads(dest.read_bytes()), old)
            candidate.write_text(json.dumps(old[1:]), encoding="utf8")
            apply_correction(folder, stats, report)
            self.assertEqual(json.loads(dest.read_bytes()), old[1:])
            self.assertEqual(json.loads((folder / "rest.mask.json").read_bytes()), old)


if __name__ == "__main__":
    unittest.main()
