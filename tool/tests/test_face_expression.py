"""Check expression tags and the geometry of the lower lip without Blender."""
import sys
import unittest
from pathlib import Path
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import face_emotions
import face_anatomy as anatomy
from face_lip_arc import arc_offset
from lipsync_link import reduce_curves


class FaceTests(unittest.TestCase):
    def setUp(self):
        self.keys = ["jawOpen", "jawExpress", "browDownLeft", "mouthUpperUpLeft", "eyeWideLeft"]
        self.raw = dict(id="line", fps=30, frames=30, lead_in=0, tail=0, duration=1,
                        curves={"jawOpen":[.72]*30, "mouthClose":[0.]*30, "eyeBlinkLeft":[0.]*30},
                        emotion={"segments":[dict(t0=0,t1=1,tag="anger")]})

    # //#GPT: eyelids travel along the eyeball even with an offset eye centre.
    def test_lid_arc(self):
        eye = np.array([3., 5., 8.])
        points = eye + [[0., 0., 1.], [0., 0., 1.]]
        move = np.array([[0., .6, -.2], [0., -.6, -.2]])
        for wide in (True, False):
            result = anatomy.lid_arc(points, move, eye, wide)
            np.testing.assert_allclose(np.linalg.norm(points+result-eye, axis=1), 1.)
            self.assertTrue(np.all(result[:,1]*move[:,1] > 0))

    # //#GPT: lock the lip seam during both jaw correction and mesh relaxation.
    def test_chin(self):
        p = np.array([[0.,0.,0.], [.1,-.4,0.], [-.1,-.4,0.]])
        move = np.tile([0.,-.3,0.], (3,1))
        m = np.zeros(3)
        d = anatomy.refine(p, move, "jawExpress", m, None, 1.)
        np.testing.assert_array_equal(d[0], move[0])
        self.assertLess(d[1,1], move[1,1])
        out = anatomy.soften_chin(p, d, np.array([[0,1,2]]), m, 1.)
        np.testing.assert_array_equal(out[0], move[0])

    # //#GPT: incomplete landmarks should skip processing before opening a file.
    def test_missing_eyes(self):
        face = dict(mouth_c=[0,0,0], mouth_corner_L=[1,0,0], mouth_corner_R=[-1,0,0])
        self.assertEqual(anatomy.apply(None, dict(face=face)), 0)

    def test_seal(self):
        self.raw["curves"]["mouthClose"][15]=1
        self.raw["curves"]["eyeBlinkLeft"][15]=1
        c=reduce_curves(self.raw,self.keys)["curves"]
        for k in ("jawOpen","jawExpress","mouthUpperUpLeft","eyeWideLeft"):
            self.assertEqual(c[k][15],0)
        self.assertEqual(c["jawExpress"][14],1)
        self.assertTrue(all(0 <= a+b <= 1.001 for a,b in zip(c["jawOpen"],c["jawExpress"])))

    def test_legacy_and_neutral(self):
        self.assertEqual(reduce_curves(self.raw,["jawOpen"])["curves"]["jawOpen"],[.72]*30)
        self.raw["emotion"]["segments"][0]["tag"]=None
        self.assertIs(face_emotions.mix(self.raw,self.keys),self.raw["curves"])

    # //#GPT: recorded and tagged mouths can each reach full opening on different channels.
    def test_mixed_jaw(self):
        from face_mocap import mix
        recorded = dict(duration=1,frames=30,fps=30,curves={"jawOpen":[0.]*30,"jawExpress":[1.]*30})
        spoken = dict(duration=1,frames=30,fps=30,curves={"jawOpen":[.6]*30,"jawExpress":[0.]*30})
        result = mix(recorded,spoken)["curves"]
        self.assertAlmostEqual(result["jawOpen"][15], .6)
        self.assertAlmostEqual(result["jawExpress"][15], 0.)

    def test_contour(self):
        x=np.linspace(-.5,.5,51)
        y=.32*x*x+.06*x
        np.testing.assert_allclose(arc_offset(x,y,x),0,atol=.0002)
        y-=.05*np.exp(-(x/.1)**2)
        offset=arc_offset(x,y,x)
        self.assertGreater(offset[25],.02)
        self.assertEqual(offset[0],0)
        self.assertEqual(offset[-1],0)

    def test_missing_rim(self):
        x=np.linspace(-.4,.4,4)
        np.testing.assert_equal(arc_offset(x,x,x),np.zeros_like(x))


if __name__=="__main__":
    unittest.main()
