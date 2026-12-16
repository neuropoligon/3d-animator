"""Motion fitting of a flexible aventail below the rigid helmet."""
import sys
import unittest
from pathlib import Path
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import wear_helmet_mail as mail


class HelmetMailTests(unittest.TestCase):
    def part(self,scale=1.):
        return dict(names=["rig:Head","rig:Neck","rig:Spine2","rig:LeftShoulder"],
                    V=np.array([[0,y,0] for y in (.2,.1,0)])*scale,
                    J=np.tile([0,1,0,0],(3,1)), W=np.tile([.7,.3,0.,0.],(3,1)))

    # //#GPT: The top stays on the helmet. Only the free edge picks up the torso.
    def test_blend(self):
        for scale in (.2,1.,2.):
            p=self.part(scale)
            self.assertEqual(mail.release(p,scale),2)
            np.testing.assert_allclose(p["W"].sum(1),1)
            np.testing.assert_allclose(p["W"][0],[.7,.3,0,0])
            torso=(p["W"]*(p["J"]==2)).sum(1)
            self.assertTrue(0 < torso[1] < torso[2] <= .5)
            self.assertEqual(mail.release(p,scale),0)

    def test_keep_existing_skin(self):
        p=self.part()
        p["J"][1,0]=3
        self.assertEqual(mail.release(p,1),0)
        self.assertEqual(mail.release(self.part(.01),1),0)
        self.assertEqual(mail.release(self.part(5),1),0)
        p=self.part()
        p["names"][2]="other"
        self.assertEqual(mail.release(p,1),0)

    def test_same_file(self):
        with self.assertRaises(ValueError):
            mail.prepare(Path("original.glb"),Path("original.glb"))
