"""Motion invariants for the Godot leg correction; no production files required."""

import unittest

import numpy as np
from evolution_legs import flex_point, pose_leg
from weapon_surface import skin


# //#GPT: Drive the hinge from rotations, independent of clip name and morph direction.
class LegTest(unittest.TestCase):
    def point(self, kind, knee, x=0.1, y=0.26, z=-0.08, side=1, split=True):
        return np.array(
            flex_point(
                kind,
                split,
                side * x,
                y,
                z,
                side,
                0.07,
                0.51,
                -0.015,
                0.10,
                0.28,
                -0.02,
                0.13,
                0.07,
                -0.04,
                0.6,
                knee,
                0.2,
            )
        )

    # //#GPT: The old lip displacement crushed the calf against the boot.
    # Check the whole shell, not just the trajectory of its rear edge.
    def test_rigid_slide(self):
        points = [
            (0.15, 0.26, -0.08),
            (0.12, 0.25, 0.04),
            (0.10, 0.11, -0.06),
            (0.08, 0.17, -0.04),
        ]
        base = np.array(points)
        for split in [False, True]:
            for side in [-1, 1]:
                path = []
                for angle in np.linspace(0, 2.45, 80):
                    posed = np.array(
                        [
                            self.point(2, 1 - np.cos(angle), x, y, z, side, split)
                            for x, y, z in points
                        ]
                    )
                    delta = posed - base * [side, 1, 1]
                    np.testing.assert_allclose(delta - delta[0], 0, atol=1e-10)
                    path.append(delta[0])
                self.assertLess(path[-1][1], 0)
                self.assertLess(np.linalg.norm(path, axis=1).max(), 0.009)
                self.assertLess(
                    np.linalg.norm(np.diff(path, axis=0), axis=1).max(), 0.001
                )

    # //#GPT: The front lip should approach the lifted leg without pinching it in a deep fold.
    def test_front_lip(self):
        def reach(hip, knee):
            return flex_point(
                1,
                True,
                0.1,
                0.46,
                0.07,
                1,
                0.07,
                0.51,
                -0.015,
                0.10,
                0.28,
                -0.02,
                0.13,
                0.07,
                -0.04,
                hip,
                knee,
                0.2,
            )[2]

        raised = reach(0.73, 0.52)
        self.assertLess(raised, reach(0.0, 0.52) - 0.01)
        self.assertLess(raised, reach(0.73, 1.65))
        path = [reach(hip, 0.52) for hip in np.linspace(0, 1.25, 100)]
        self.assertLess(np.abs(np.diff(path)).max(), 0.002)

    # //#GPT: Each side follows only its own raised femur. Preserve the seam,
    # waistband and total skin weight under a common translation.
    def test_trouser_front(self):
        rest = np.zeros((5, 55, 3))
        rest[:, 1:4] = [[0.07, 0.51, 0], [0.10, 0.28, 0], [0.13, 0.07, 0]]
        rest[:, 5:8] = rest[:, 1:4] * [-1, 1, 1]
        shapes = np.zeros((4, 5, 4, 4))
        shapes[:, :, 0, :3] = np.array(
            [
                [0.08, 0.45, 0.06],
                [-0.08, 0.45, 0.06],
                [0, 0.45, 0.06],
                [0.08, 0.53, 0.06],
            ]
        )[:, None, :]
        shapes[:, :, 2] = [1, 5, 0, 0]
        shapes[:, :, 3, 2] = 1
        matrices = np.tile(np.eye(4)[:3], (3, 55, 1, 1))
        matrices[:, 1:5, :, :3] = [[1, 0, 0], [0, 0, 1], [0, -1, 0]]
        matrices[:, 1:5, :, 3] = [0, 0.51, 0.51]
        args = shapes, matrices, 1, np.array([0.0, 0.4, 0.6]), rest
        posed = pose_leg(*args, True, 4)
        # The split guard already adds local padding. Compare with the same
        # padding on vertices that have no transferable pelvis weight slot.
        fixed = shapes.copy()
        fixed[:, :, 2] = [0, 0, 0, 0]
        padded = pose_leg(fixed, *args[1:], True, 4)
        self.assertGreater(posed[0, 1], padded[0, 1] + 0.02)
        np.testing.assert_allclose(posed[1:], padded[1:])
        matrices[:, :, :, 3] += [1, 2, 3]
        np.testing.assert_allclose(pose_leg(*args, True, 4), posed + [1, 2, 3])

    # //#GPT: The inner seam must lift for a lunge, not for both legs
    # swinging together. Opposite sides of the common seam stay connected.
    def test_open_hips(self):
        rest = np.zeros((5, 55, 3))
        rest[:, 1:4] = [[0.07, 0.51, 0], [0.10, 0.28, 0], [0.13, 0.07, 0]]
        rest[:, 5:8] = rest[:, 1:4] * [-1, 1, 1]
        shapes = np.zeros((3, 5, 4, 4))
        shapes[:, :, 0, :3] = np.array(
            [[-0.0001, 0.41, 0], [0.0001, 0.41, 0], [0.0, 0.54, 0]]
        )[:, None, :]
        shapes[:, :, 2] = [1, 5, 0, 0]
        shapes[:, :, 3, 2] = 1
        matrices = np.tile(np.eye(4)[:3], (3, 55, 1, 1))
        args = shapes, matrices, 0, np.array([0.0, 0.0, 1.0]), rest, False, 4
        closed = pose_leg(*args)
        matrices[:, 1:5, :, :3] = [[1, 0, 0], [0, 0, 1], [0, -1, 0]]
        opened = pose_leg(*args)
        self.assertGreater(opened[0, 1], closed[0, 1] + 0.025)
        np.testing.assert_allclose(opened[0, 1:], opened[1, 1:])
        np.testing.assert_allclose(opened[2], closed[2])
        matrices[:, 5:9, :, :3] = matrices[:, 1:5, :, :3]
        np.testing.assert_allclose(pose_leg(*args), closed)

    def test_mirror(self):
        for part in range(1, 5):
            for bend in [0.0, 0.5, 1.65]:
                a = self.point(part, bend, x=0.142)
                b = self.point(part, bend, x=0.142, side=-1)
                np.testing.assert_allclose(a, b * [-1, 1, 1])

    def test_unrelated_pose(self):
        rest = np.zeros((5, 55, 3))
        rest[:, 1:4] = [[0.07, 0.51, -0.015], [0.10, 0.28, -0.02], [0.13, 0.07, -0.04]]
        shapes = np.zeros((1, 5, 4, 4))
        shapes[:, :, 0, :3] = [0.1, 0.26, -0.08]
        shapes[:, :, 2, 0] = 2
        shapes[:, :, 3, 0] = 1
        matrices = np.tile(np.eye(4)[:3], (3, 55, 1, 1))
        matrices[:, :, :, 3] = [0.0, 0.6, 0.1]
        matrices[:, 37, :, :3] = np.diag([-1.0, -1.0, 1.0])
        for branch in [0, 1]:
            args = shapes, matrices, branch, np.array([0.0, 0.4, 0.6])
            np.testing.assert_allclose(pose_leg(*args, rest, False, 2), skin(*args))


if __name__ == "__main__":
    unittest.main()
