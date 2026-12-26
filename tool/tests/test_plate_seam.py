"""Run with the SF3D interpreter. Model-free regression for the inner thigh seam."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "godot" / "anchor_build"))
from hero_plate_fit import shape
from hero_plate_pack import leg_side, underlayer


class PlateSeamTest(unittest.TestCase):
    # //#GPT: The common seam is centred and symmetric; calves keep separate axes.
    def test_blend(self):
        points = np.array(
            [[0.0, 0.425], [0.003, 0.425], [-0.003, 0.425], [0.05, 0.26], [-0.05, 0.26]]
        )
        side = leg_side(points)
        self.assertEqual(side[0], 0)
        self.assertAlmostEqual(side[1], -side[2])
        self.assertTrue(0 < side[1] < 0.3)
        np.testing.assert_array_equal(side[3:], [1, -1])

    # //#GPT: A closed rear lip must clear the hinge while the cup follows it.
    def test_articulated_greave(self):
        points = np.array(
            [[105.0, 275.0, -59.0], [105.0, 275.0, 56.0], [131.0, 80.0, -41.0]]
        )
        for k in range(5):
            for side, joint in [(1, 1), (-1, 5)]:
                rest = np.zeros((55, 3))
                rest[joint : joint + 3] = [
                    [72 * side, 506, -15],
                    [101 * side, 283, -21],
                    [131 * side, 69, -43],
                ]
                piece = shape(points * [side, 1, 1], rest, k, "character_hero_14")
                self.assertLess(piece[0, 0, 1], 0.235)
                self.assertGreater(piece[1, 0, 1], 0.283)
                self.assertEqual(piece[0, 3, 1], 0)
                self.assertGreater(piece[1, 3, 1], 0.25)
                np.testing.assert_array_equal(piece[:, 2, 0], joint + 1)
                np.testing.assert_allclose(piece[:, 3].sum(1), 1)

    # //#GPT: Shell, straps and belt must share a single rigid chest frame.
    # Only the hanging mail should react to the thigh joints.
    def test_rigid_cuirass(self):
        points = np.array(
            [[63.0, 468.0, 60.0], [52.0, 566.0, 74.0], [-85.0, 754.0, -66.0]]
        )
        rest = np.zeros((55, 3))
        rest[[0, 10, 11, 13], 1] = [535, 620, 690, 760]
        for k in range(5):
            for name in ("character_hero_02", "belt_knight3", "cuirass_plate_mail"):
                plate = shape(points, rest, k, name)
                np.testing.assert_array_equal(plate[:, 2, 0], 11)
                np.testing.assert_array_equal(plate[:, 3, 0], 1)
                np.testing.assert_array_equal(plate[:, 3, 1:], 0)
            mail = shape(points, rest, k, "cuirass_plate_mail", mail=True)
            self.assertGreater(mail[0, 3, 2], 0.01)
            self.assertEqual(mail[-1, 2, 0], 11)
            np.testing.assert_allclose(mail[:, 3].sum(1), 1, atol=1e-6)

    # //#GPT: The same local cut must cover the same fraction of long and
    # short bones. Compare front and rear independently.
    def test_guard_lengths(self):
        for thigh, shin in [(200.0, 185.0), (254.0, 279.0)]:
            rest = np.zeros((55, 3))
            rest[1:4] = [
                [72, 70 + shin + thigh, -15],
                [101, 70 + shin, -21],
                [131, 70, -43],
            ]
            for item, ys, x, front, back, length in [
                ("cuisse_leather", [348.0, 508.0], 80.0, 14.0, -55.0, thigh),
                ("character_hero_14", [70.0, 309.0], 105.0, 35.0, -87.0, shin),
            ]:
                pts = np.array([[x, y, z] for z in [front, back] for y in ys])
                pos = shape(pts, rest, 4, item)[:, 0, 1] * 1000
                ratio = (pos[1::2] - pos[::2]) / length
                self.assertGreater(ratio[0], 0.82)
                self.assertGreater(ratio[1], 0.62)
                self.assertLess(ratio[1], ratio[0])

    # //#GPT: Two neighbours on one thigh straddle x=0 on the giant anchor.
    # An anchor-local sign used to pull the edge apart by more than 30 mm.
    def test_thigh_crossing(self):
        q = np.zeros((3, 5, 4, 4), dtype="f")
        q[:, :, 0, 0] = np.array([0.006, 0.007, 0.008])[:, None]
        q[:, :, 0, 1] = 0.414
        q[:, 2, 0, 0] = [-0.0004, 0.0008, 0.001]
        q[:, 2, 0, 1] = 0.485
        q[:, :, 2, 0] = 1
        q[:, :, 3, 0] = 1
        joints = np.zeros((5, 55, 3))
        joints[:, :4, 1] = [0.536, 0.506, 0.283, 0.069]
        joints[:, 1:4, 0] = [0.072, 0.101, 0.131]
        joints[2, :3, 1] = [0.612, 0.585, 0.342]
        part = {"count": 3, "layers": [[0, 3]], "slot": "pants"}
        raw = bytes(60) + np.arange(3, dtype="<i4").tobytes()
        self.assertEqual(underlayer(part, raw, q, joints), raw)
        self.assertLess(np.ptp(q[:, 2, 0, 0]), 0.005)
        self.assertTrue(np.all(np.diff(q[:, 2, 0, 0]) > 0))
        self.assertTrue(np.all(q[:, 2, 0, 0] > 0))


if __name__ == "__main__":
    unittest.main()
