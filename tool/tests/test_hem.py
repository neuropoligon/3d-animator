"""Motion fitting of flexible lower mail."""
import sys
import unittest
from pathlib import Path
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import wear_hem


class HemTest(unittest.TestCase):
    # //#GPT: The lower edge follows the pelvis, retaining thigh influence and total weight.
    def test_scaled_hem(self):
        for size in (.15,1.,2.):
            xyz = np.array([[0.,y,0.] for y in (-.35,.2,.9)])*size
            p = dict(names=["rig:Hips","Spine","Spine1","LeftUpLeg"], V=xyz,
                     J=np.tile([2,0,1,3],(3,1)), W=np.tile([.5,.25,.1,.15],(3,1)))
            self.assertEqual(wear_hem.transfer(p,dict(hips=[0,0,0],spine1=[0,size,0])),2)
            np.testing.assert_allclose(p["W"].sum(1),1)
            np.testing.assert_allclose(p["W"][:,3],.15)
            np.testing.assert_allclose(p["W"][0],[0,.85,0,.15])
            np.testing.assert_allclose(p["W"][2],[.5,.25,.1,.15])
            self.assertTrue(.25 < p["W"][1,1] < .85)

    # //#GPT: Unused joint slots often point to Hips. They are not pelvis weights.
    def test_empty_slot(self):
        p = dict(names=["Hips","Spine1"],V=np.array([[0.,-.5,0.]]),
                 J=np.array([[1,0,0,0]]), W=np.array([[1.,0.,0.,0.]]))
        self.assertEqual(wear_hem.transfer(p,dict(hips=[0,0,0],spine1=[0,1,0])),0)
        np.testing.assert_array_equal(p["W"],[[1,0,0,0]])
