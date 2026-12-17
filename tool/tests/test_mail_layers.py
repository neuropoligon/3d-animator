"""Motion checks for local mail clearance and reversible sleeve masking."""
import sys
import unittest
from pathlib import Path
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from wear_shell_fit import mantle_contact
from wear_cloth import sleeve_core


class MailLayers(unittest.TestCase):
    def setUp(self):
        self.joints = dict(neck=np.zeros(3), leftarm=np.array([.5,0,0]),
                           leftforearm=np.array([1.,0,0]), rightarm=np.array([-.5,0,0]))

    def test_only_overlapping_side(self):
        left = np.tile([.57,.01,.1],(24,1))
        self.assertFalse(mantle_contact('hauberk',left,left+1,self.joints,1.))
        move, = mantle_contact('hauberk',left,left,self.joints,1.)
        self.assertEqual(move['center'],self.joints['leftarm'].tolist())
        self.assertTrue(0 < move['radius'] < .5)
        self.assertEqual(move['limits'],sorted(move['limits']))

    def test_leave_cuff_and_uncovered_arm(self):
        a,b = np.meshgrid(np.linspace(.5,.95,30),np.linspace(-.08,.08,17))
        vertices = np.stack((a,b,np.full_like(a,.12)),axis=2).reshape(-1,3)
        f = np.arange(a.size).reshape(a.shape)[:-1,:-1].ravel()
        faces = np.vstack([np.stack([f,f+1,f+30],1),np.stack([f+30,f+1,f+31],1)])
        points = np.array([[.66,0,.11],[.94,0,.11],[-.66,0,.11],[.64,0,.14],[.66,.35,.1]])
        shell = dict(V=vertices,F=faces)
        normal = np.tile([0.,0.,1.],(len(points),1))
        mask = sleeve_core(points,np.empty((0,3),int),normal,shell,self.joints,4.)
        self.assertEqual(mask.tolist(),[True,False,False,False,False])
        empty = sleeve_core(points,np.empty((0,3),int),normal,shell,{},4.)
        self.assertFalse(empty.any())

        # Rotate the patch under the arm. Keep the armpit lining but
        # still remove cloth farther along the same covered sleeve.
        shell["V"] = vertices[:,[0,2,1]].copy()
        shell["V"][:,1] = -.17
        cloth = np.array([[.66,-.16,0],[.78,-.16,0]])
        n = np.array([[0.,-1.,0.]]*2)
        mask = sleeve_core(cloth,np.empty((0,3),int),n,shell,self.joints,4.)
        self.assertEqual(mask.tolist(),[False,True])


if __name__ == "__main__":
    unittest.main()
