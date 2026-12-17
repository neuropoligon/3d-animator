"""Motion fitting must preserve UV copies, the hood, and total skin weight."""
from pathlib import Path
import sys
import unittest
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import wear_mantle


class MantleTest(unittest.TestCase):
    def test_isolate_source(self):
        path = Path("mail.glb")
        with self.assertRaises(ValueError):
            wear_mantle.prepare(path,path)

    def test_drape(self):
        # A regular patch with a UV copy and an isolated point above the neck.
        points = [[.38+.02*x,.007*(-1)**x,.02*z] for z in range(6) for x in range(6)]
        faces = [[i,i+1,i+6] for i in range(30) if i%6!=5]
        faces += [[i+1,i+7,i+6] for i in range(30) if i%6!=5]
        v = np.array(points + [points[0],[.5,.4,0.]])
        ids = np.tile(np.arange(4),(len(v),1))
        w = np.zeros_like(ids,dtype=float)
        w[np.arange(len(v)),np.arange(len(v))%2]=1
        part = dict(V=v.copy(),F=np.array(faces),J=ids,W=w,names=list('abcd'))
        self.assertEqual(wear_mantle.drape(part,np.zeros(3),1),37)
        np.testing.assert_array_equal(part["V"][-1],v[-1])
        np.testing.assert_allclose(part["W"].sum(1),1)
        for key in ["V","J","W"]:
            np.testing.assert_array_equal(part[key][0],part[key][-2])
        self.assertLess(np.std(part["V"][:36,1]),np.std(v[:36,1]))
        self.assertLessEqual(np.linalg.norm(part["V"]-v,axis=1).max(),.028001)


if __name__=="__main__":
    unittest.main()
