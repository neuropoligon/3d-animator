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

    # //#GPT: The lower edge follows the backing across UV seams, never the hood.
    def test_mantle_seam(self):
        from unittest.mock import patch
        from wear_mantle import seam_map
        doc = {"materials":[{"name":"steel_mail"}]}
        piece = dict(p={"material":0},V=np.array([[0,-.3,-.4],[0,-.3,-.4],
                     [0,.3,-.4],[0,-.3,.4],[.6,-.3,-.4]]))
        backing = dict(p=piece["p"],V=np.tile([0,-.31,-.39],(12,1)),
                       names=["Spine","Shoulder"],J=np.tile([1,0],(12,1)),
                       W=np.tile([.25,.75],(12,1)))
        with patch("wear_mantle.ge.load",return_value=(doc,None,[backing])):
            data = seam_map(doc,[piece],{"shirt":None},self.joints)
            row, = data["covers"]["shirt"]
            self.assertEqual(row[:5],[0,-3000,-4000,1,0])
            self.assertEqual([data["names"][j] for j in row[5]],["Spine","Shoulder"])
            self.assertEqual(row[6],[.75,.25])
            backing["V"] = backing["V"]+1
            self.assertFalse(seam_map(doc,[piece],{"shirt":None},self.joints)["covers"])

    # //#GPT: Front lip and rear lip apply to the contacting arm only.
    def test_mail_lip(self):
        from wear_shell_fit import fields
        shell = np.tile([.57,.01,.1],(24,1))
        pair = np.vstack([shell,shell*[-1,1,1]])
        front, rear = fields("pauldron","hauberk",pair,shell,self.joints)
        self.assertEqual(front["side"],1)
        self.assertGreater(front["shift"][1],0)
        self.assertLess(front["radius"],.25)
        self.assertLess(rear["shift"][2],0)
        self.assertLess(rear["limits"][-1],front["limits"][0])
        self.assertFalse(fields("pauldron","hauberk",pair,shell+2,self.joints))

    def test_only_overlapping_side(self):
        left = np.tile([.57,.01,.1],(24,1))
        self.assertFalse(mantle_contact('hauberk',left,left+1,self.joints,1.))
        reserve,move = mantle_contact('hauberk',left,left,self.joints,1.)
        self.assertGreater(reserve['shift'][2],0)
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
