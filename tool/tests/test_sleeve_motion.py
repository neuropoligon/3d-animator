"""Motion invariants of the plated SF3D rear panel, in normalized rig units."""

import unittest

import numpy as np
from audit_sleeve_motion import allowance, offset


class SleeveMotionTest(unittest.TestCase):
    def setUp(self):
        self.rest = np.zeros((5, 55, 3), dtype="f")
        self.rest[:, 13] = [0.125, 0.82, -0.032]
        q = np.zeros((2, 5, 4, 4), dtype="f")
        q[:, :, 0] = [0.094, 0.796, -0.096, -2]
        q[1, :, 0, 0] *= -1
        q[:, :, 1, 3] = -1.12
        q[0, :, 2] = [10, 11, 12, 13]
        q[1, :, 2] = [10, 11, 36, 37]
        q[:, :, 3] = [0.25, 0.375, 0.25, 0.125]
        self.q = q
        self.pose = np.broadcast_to(np.eye(3, 4, dtype="f"), (3, 55, 3, 4)).copy()

    def move(self, weights=(1, 0, 0)):
        return offset(
            self.q,
            allowance(self.q, self.rest),
            self.pose,
            1,
            np.array(weights, dtype="f"),
        )

    # //#GPT: A rigid turn or a step forward must not pump the back panel.
    def test_rigid_pose(self):
        self.pose[:, :, :, :3] = [[0, 0, 1], [0, 1, 0], [-1, 0, 0]]
        self.pose[:, :, :, 3] = [1, -0.25, 0.25]
        np.testing.assert_allclose(self.move(), 0, atol=1e-7)
        self.pose[0, 12, 0, 3] += 0.08
        self.assertAlmostEqual(self.move()[0, 0], -0.009, places=6)

    def test_sides_and_crossfade(self):
        self.pose[2, 12, 2, 3] = 0.1
        self.pose[2, 36, 2, 3] = -0.1
        np.testing.assert_allclose(
            self.move((0, 0, 1)), [[0, 0, -0.009], [0, 0, 0]], atol=1e-7
        )
        np.testing.assert_allclose(
            self.move((0, 0.5, 0.5)), [[0, 0, -0.0045], [0, 0, 0]], atol=1e-7
        )

    def test_skip_uncompressed_and_front(self):
        self.pose[0, [12, 36], 2, 3] = 0.1
        self.q[0, :, 0, 2] = 0.04
        self.q[1, :, 1, 3] = -1
        np.testing.assert_allclose(self.move(), 0)


if __name__ == "__main__":
    unittest.main()
