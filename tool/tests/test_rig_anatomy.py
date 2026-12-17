"""Geometry tests independent of character files, Blender and Godot."""
from pathlib import Path
import sys
import unittest
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rig_anatomy import fit, refine


# //#GPT: two simple limbs with a known depth and deliberately misplaced pivots.
class AnatomyTest(unittest.TestCase):
    def setUp(self):
        points = [[0, 0, 0], [0, 1, 0]]
        self.j = {key: [0, y, 0] for key, y in (
            ("hips", .46), ("spine", .56), ("spine1", .63), ("spine2", .70), ("neck", .79))}
        for side, x in zip("LR", (.08, -.08)):
            for name, y in (("foot", .03), ("leg", .25), ("upleg", .43)):
                self.j[name+"_"+side] = [x, y, .02]
            for y in np.linspace(.02, .54, 105):
                for a in np.linspace(0, 2*np.pi, 32, endpoint=False):
                    points.append([x+.04*np.cos(a), y, .06*np.sin(a)])
        self.v = np.asarray(points)
        self.m = {"groin": [0,.435,0]}

    def test_scale_and_direction(self):
        base, _ = fit(self.v, self.j, self.m)
        self.assertGreater(base["upleg_L"][1], .45)
        self.assertLess(base["leg_R"][2], .01)
        for scale in (.05, 100):
            scaled, _ = fit(self.v*scale, {k:np.array(p)*scale for k,p in self.j.items()},
                            {"groin":np.array(self.m["groin"])*scale})
            for k in base:
                np.testing.assert_allclose(np.array(scaled[k])/scale, base[k], atol=1e-6)

    def test_manual_and_reverse(self):
        changed, _ = fit(self.v, self.j, self.m, locked={"leg_L"})
        self.assertNotIn("leg_L", changed)
        self.assertIn("leg_R", changed)
        self.assertEqual(fit(self.v, self.j, self.m, bend={"leg_R":-1}), ({}, {}))
        self.assertEqual(fit(self.v[:2], self.j, self.m), ({}, {}))

    # //#GPT: Both legs may contribute at the belt, but must not drag the torso.
    def test_waist_and_clavicles(self):
        joints = {**self.j,"arm_L":[.12,.72,0],"arm_R":[-.12,.72,0]}
        keys = dict(hips=0,upleg_L=1,upleg_R=2,spine=3,spine2=4,shoulder_L=5,hand_L=6)
        weights = np.array([[.25,.25,.25,.2,0,0,.05],[0,0,0,0,.6,.4,0],
                            [0,0,0,0,.6,.4,0],[0,1,0,0,0,0,0]],float)
        points = np.array([[0,.5,-.06],[0,.70,-.06],[.12,.70,-.06],[.08,.28,0]])
        result = refine(points,weights,keys,joints,dict(upleg_L=.12,upleg_R=.12))
        self.assertAlmostEqual(result[0,1]+result[0,2],0)
        self.assertGreater(result[0,0],.85)
        self.assertAlmostEqual(result[1,5],0)
        np.testing.assert_array_equal(result[2:],weights[2:])
        np.testing.assert_allclose(result.sum(1),weights.sum(1))
        np.testing.assert_array_equal(result[:,6],weights[:,6])
        self.assertTrue((result>=0).all())

    def test_mass_and_locality(self):
        changed, sizes = fit(self.v, self.j, self.m)
        keys = {"hips":0, "upleg_L":1, "leg_L":2, "hand_L":3}
        w = np.array([[0,.3,.6,.1], [0,.9,0,.1], [0,0,0,1.]])
        v = np.array([[.08,.25,.06], [.08,.47,-.06], [0,1,0]])
        out = refine(v, w, keys, {**self.j, **changed}, sizes)
        self.assertGreater(out[0,1],w[0,1])
        self.assertGreater(out[1,0],w[1,0])
        self.assertTrue(np.all(out>=0))
        np.testing.assert_allclose(out.sum(axis=1),1)
        np.testing.assert_array_equal(out[:,3],w[:,3])


if __name__ == "__main__":
    unittest.main()
