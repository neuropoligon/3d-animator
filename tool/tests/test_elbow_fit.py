from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wear_elbow_fit as fit
from wear_belt_fit import hem_clearance


class ElbowFit(unittest.TestCase):
    # //#GPT: The deformation follows the bind axis, including mirrored and rotated arms.
    def test_sides(self):
        for scale in (.12, 1, 2):
            for sign in (-1, 1):
                axis = np.array([.8 * sign, -.6, 0])
                origin = np.array([.1 * sign, .7, .05])
                delta = axis * scale
                t = np.linspace(-.2, 1.12, 300)
                points = origin + t[:, None] * delta + [0, 0, .1 * scale]
                part = dict(V=points.copy())
                mask = np.array([origin, origin + .9 * delta, origin + delta + [0, 0, scale]])
                keep, end = fit.fit_side([part], origin, origin + delta, mask * 1000)
                self.assertAlmostEqual(end, 1.12)
                np.testing.assert_array_equal(keep, [True, False, True])
                np.testing.assert_allclose(part["V"][t <= .08], points[t <= .08])
                np.testing.assert_allclose(part["V"][:, 2], points[:, 2])
                projected = (part["V"] - origin) @ axis / scale
                self.assertTrue(np.all(np.diff(projected) > 0))
                self.assertAlmostEqual(projected.max(), .73)
                self.assertIsNone(fit.fit_side([part], origin, origin + delta, mask * 1000))

    # //#GPT: Only a hip-weighted skirt expands. Leave the plate junction and height unchanged.
    def test_mail_hem(self):
        points = np.array([[x, y, z] for x in (-1., 1.) for z in (-.6, .6)
                           for y in np.linspace(0, 1, 21)])
        mail = dict(V=points.copy(), names=["Spine"], J=np.zeros((len(points), 1), dtype=int),
                    W=np.ones((len(points), 1)))
        plates = [dict(V=np.array([[0, .8, 0]]))]
        self.assertFalse(hem_clearance(mail, plates))
        mail["names"] = ["mixamorig:Hips"]
        self.assertTrue(hem_clearance(mail, plates))
        fixed = points[:, 1] >= .8
        np.testing.assert_array_equal(mail["V"][fixed], points[fixed])
        np.testing.assert_array_equal(mail["V"][:, 1], points[:, 1])
        np.testing.assert_allclose(mail["V"][0], points[0] * 1.035)

    # //#GPT: Reject short shells, stray outliers, entirely distal pieces and invalid axes.
    def test_exclusions(self):
        for t in (np.linspace(0, .94, 250), np.linspace(.6, 1.1, 250),
                  np.linspace(0, 1.6, 250), np.r_[np.linspace(0, .75, 250), 1.12]):
            points = np.column_stack((t, t * 0, t * 0))
            part = dict(V=points.copy())
            for end in (np.zeros(3), np.array([1., 0, 0])):
                self.assertIsNone(fit.fit_side([part], np.zeros(3), end, np.empty((0, 3))))
                np.testing.assert_array_equal(part["V"], points)
