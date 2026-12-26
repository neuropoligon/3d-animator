"""Known dimensions in millimetres, independent of production assets."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "godot" / "anchor_build"))
from armor_sections import ANGLES, Sections, displacement, protect_hinge
from hero_clearance import fit


def cylinder(radius):
    a = 2 * np.pi * np.arange(ANGLES) / ANGLES
    ring = np.stack([np.zeros_like(a), np.cos(a), np.sin(a)], axis=1) * radius
    verts = np.vstack([ring, ring + [100, 0, 0]])
    faces = []
    for i in range(ANGLES):
        j = (i + 1) % ANGLES
        faces.extend([[i, j, i + ANGLES], [j, i + ANGLES, j + ANGLES]])
    return verts, np.array(faces)


class ClearanceTests(unittest.TestCase):
    # //#GPT: The shell has two walls. The outer wall is not part of the gap.
    def test_constant_mm_after_growth(self):
        for size in (70, 122, 184):
            for rig_mm in (1800, 3000):
                p, t = cylinder(size)
                armor = cylinder(size + 20)[0]
                outer = cylinder(size + 26)[0]
                mesh = np.vstack([armor, outer]) / rig_mm
                grid = Sections(np.array([[0.0, 0.0, 0.0]]), mesh * rig_mm)
                faces = np.vstack((t, t + len(armor)))
                reference = grid.cast(p[t])
                mask = np.isfinite(reference)
                gap = np.subtract(
                    grid.cast(mesh[faces] * rig_mm),
                    reference,
                    out=np.full_like(reference, np.nan),
                    where=mask,
                )
                mask = np.isfinite(gap)
                self.assertGreater(mask.sum(), 400)
                np.testing.assert_allclose(gap[mask], 20)
                out = mesh * rig_mm
                grid.move(out, displacement(gap, 12, 16))
                np.testing.assert_allclose(
                    grid.cast(out[faces])[mask] - reference[mask], 12
                )
                np.testing.assert_allclose(
                    np.linalg.norm(out[len(p) :] - out[: len(p)], axis=1), 6
                )

    # //#GPT: No closure across openings. Mirrored triangles still intersect.
    def test_open_half(self):
        p, t = cylinder(80)
        grid = Sections(np.array([[0.0, 0.0, 0.0]]), p)
        hit = grid.cast(p[t[:ANGLES, ::-1]])
        self.assertAlmostEqual(hit[3, 12], 80)
        self.assertTrue(np.isinf(hit[3, 36]))
        self.assertFalse(displacement(np.full_like(hit, np.nan), 10, 20).any())

    # //#GPT: The safety field spans the angular seam but not the opposite wall.
    def test_strap_near_hinge(self):
        gap = np.full((19, ANGLES), 36.0)
        gap[9, 0] = -7
        shift = protect_hinge(gap, displacement(gap, 12.0, 14.0), 12.0)
        self.assertGreater(shift[9, 0], 0)
        self.assertGreaterEqual(shift[9, -1], 0)
        self.assertAlmostEqual(shift[9, ANGLES // 2], -14.0)

    def test_reject_wrong_unit_or_slot(self):
        with self.assertRaises(ValueError):
            fit([], None, mm=0)
        with self.assertRaises(ValueError):
            fit([], None, targets={"unknown": 10})


if __name__ == "__main__":
    unittest.main()
