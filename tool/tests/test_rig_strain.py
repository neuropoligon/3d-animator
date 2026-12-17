"""Anatomical stress checks independent of production assets."""
import sys
import unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rig_strain import stabilize


class StrainTest(unittest.TestCase):
    def setUp(self):
        names = ("hips","spine","spine1","spine2","neck","upleg_L","upleg_R",
                 "arm_L","arm_R","shoulder_L","shoulder_R")
        self.slots = {name:i for i,name in enumerate(names)}
        self.joints = dict(zip(names,np.array([(0,0,0),(0,.2,0),(0,.45,0),(0,.7,0),
                            (0,1,0),(.25,-.1,0),(-.25,-.1,0),(.4,.9,0),(-.4,.9,0),
                            (.13,.92,0),(-.13,.92,0)])))
        x,y = np.meshgrid(np.linspace(.1,.35,18),np.linspace(-.4,.2,31))
        self.v = np.stack([x,y,np.full_like(x,-.16)],2).reshape(-1,3)
        f = np.arange(x.size).reshape(x.shape)[:-1,:-1].ravel()
        self.faces = np.vstack([np.stack([f,f+1,f+18],1),np.stack([f+18,f+1,f+19],1)])
        self.idx = np.zeros((len(self.v),4),int)
        self.idx[:,1] = self.slots['upleg_L']
        self.w = np.zeros_like(self.idx,float)
        self.w[:,1] = self.v[:,1]<-.1
        self.w[:,0] = 1-self.w[:,1]

    def apply(self,scale=1.):
        return stabilize(self.v*scale,self.faces,self.idx,self.w,self.slots,
                         {k:p*scale for k,p in self.joints.items()})

    def test_smooth_sharp_boundary_and_preserve_unrelated_bones(self):
        self.idx[:18,0] = 15
        self.w[:18] = [1,0,0,0]
        self.assertIn("belt",self.apply())
        self.assertTrue(np.all(self.idx[:18,0]==15))
        self.assertTrue(np.any((self.w[:,0]>.1)&(self.w[:,0]<.95)))
        self.assertTrue((self.w>=0).all())
        np.testing.assert_allclose(self.w.sum(1),1.)

    def test_flat_and_disconnected_are_not_blurred(self):
        self.faces = self.faces[np.ptp(self.w[self.faces,0],axis=1)==0]
        before = self.w.copy()
        self.assertFalse(self.apply())
        np.testing.assert_array_equal(before,self.w)

    def test_scale_independent(self):
        self.apply()
        w=self.w.copy()
        self.setUp()
        self.apply(.01)
        np.testing.assert_allclose(w,self.w,atol=1e-6)


if __name__=="__main__":
    unittest.main()
