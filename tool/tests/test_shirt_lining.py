"""Regression checks for the SF3DTREE1 rear armhole fit."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "godot" / "anchor_build"))
from shirt_lining import lining_limit, seat_lining


class LiningTest(unittest.TestCase):
    # //#GPT: The shirt must stop at the lining, even if the outer face is closer.
    def test_double_wall_and_open_cut(self):
        points = np.array([[0, 0, -0.10], [0.20, 0, -0.10]])
        direction = np.array([[0, 0.01, 0.08], [0, 0, 0.08]])
        face = np.array(
            [[-0.06, -0.04, -0.095], [0.06, -0.04, -0.095], [0, 0.08, -0.095]]
        )
        shell = np.stack([face, face[::-1] + [0, 0, 0.01]])
        target = 0.015 / 0.08 + 0.003 / np.linalg.norm(direction[0])
        for triangles in (shell, shell[::-1]):
            np.testing.assert_allclose(
                lining_limit(points, direction, triangles), [target, 0]
            )

    # //#GPT: A free shoulder can expand. Other channels and uncovered vertices stay intact.
    def test_only_reduce_compression(self):
        rest = np.zeros((5, 55, 3))
        rest[:, 13] = [0.13, 0.8, -0.03]
        shirt = np.zeros((5, 5, 4, 4), dtype="f")
        shirt[:, :, 0] = [0.09, 0.77, -0.1, -2]
        shirt[:, :, 1, 3] = -1.30
        shirt[1, :, 0, 0] *= -1
        shirt[2, :, 0, 3] = 0
        shirt[3, :, 0, 2] = 0.08
        shirt[4, :, 1, 3] = -1
        plate = np.zeros((3, 5, 4, 4), dtype="f")
        plate[:, :, 0, :3] = np.array(
            [[-0.2, 0.7, -0.12], [0.2, 0.7, -0.12], [0, 0.9, -0.12]]
        )[:, None]
        before = shirt.copy()
        seat_lining(shirt, plate, np.array([[0, 1, 2]]), rest)
        self.assertTrue(np.all(shirt[:2, :, 1, 3] > before[:2, :, 1, 3]))
        self.assertTrue(np.all(shirt[:2, :, 1, 3] <= -1))
        np.testing.assert_array_equal(shirt[0, :, 1, 3], shirt[1, :, 1, 3])
        before[:2, :, 1, 3] = shirt[:2, :, 1, 3]
        np.testing.assert_array_equal(shirt, before)


if __name__ == "__main__":
    unittest.main()
