"""Motion fitting checks independent of Blender and the live wardrobe."""

import sys
import tempfile
from pathlib import Path
import unittest
import numpy as np

tool = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(tool / "web"), str(tool / "armor_finish")]
import finish_fit
import fit_limits


class MotionFitTest(unittest.TestCase):
    # //#GPT: reductions in one pose must never conceal more contacts in another.
    def test_quality(self):
        def accepted(after, valid=True):
            report = dict(
                before=[["rest", 0, 0, 2, 6], ["run", 2, 0, 8, 30]], after=after, valid=valid, maximum=1.0
            )
            return finish_fit.assess(report)["accepted"]

        ok = [["rest", 0, 0, 2, 6], ["run", 2, 0, 5, 21]]
        self.assertTrue(accepted(ok))
        self.assertFalse(accepted(ok, False))
        self.assertFalse(accepted([["rest", 0, 0, 3, 6], ok[1]]))
        self.assertFalse(accepted([["rest", 0, 0, 1, 7], ok[1]]))
        with self.assertRaises(ValueError):
            accepted([ok[1], ok[0]])

    def test_limit(self):
        pts = np.array([[-0.1, 0.0, 0.0], [0.1, 0.0, 0.0], [0, 0.00001, 0.0], [0, 0.00001, 0.0]])
        delta = np.array([[0, 0, 0.01], [0, 0, 0.01], [0, -0.01, -0.01], [0, 0, 0.01]])
        fit = fit_limits.limit(pts, np.array([[0, 1, 2]]), delta, np.array([1, 0, 2, 2]), 1.0)
        np.testing.assert_array_equal(fit[2], fit[3])
        self.assertLessEqual(np.linalg.norm(fit, axis=1).max(), 0.006001)
        self.assertGreater((pts + fit)[2, 1], (pts + fit)[0, 1])

    def test_failed_publish(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "fitted").mkdir()
            (root / "result.glb").write_bytes(b"old")
            (root / "fitted/result.glb").write_bytes(b"new")
            with self.assertRaises(FileNotFoundError):
                finish_fit.publish(root, dict(correction=dict(restored=0)))
            self.assertEqual((root / "result.glb").read_bytes(), b"old")


if __name__ == "__main__":
    unittest.main()
