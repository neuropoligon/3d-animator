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
        front, crest, rear = fields("pauldron","hauberk",pair,shell,self.joints)
        self.assertGreater(crest["shift"][1],0)
        self.assertLess(crest["radius"],.25)
        self.assertEqual(front["side"],1)
        self.assertGreater(front["shift"][1],0)
        self.assertLess(front["radius"],.25)
        self.assertLess(rear["shift"][2],0)
        self.assertLess(rear["limits"][-1],front["limits"][0])
        self.assertFalse(fields("pauldron","hauberk",pair,shell+2,self.joints))

    # //#GPT: Forward clearance and the rear anchor belong to the same curved shell.
    def test_curved_cap(self):
        from wear_shell_fit import fields
        x,y,z = np.meshgrid([.38,.55],[-.1,.12],np.linspace(-.32,.32,10))
        panel = np.column_stack([x.ravel(),y.ravel(),z.ravel()])
        for layer in ("coif","cuirass"):
            moves = fields("pauldron",layer,panel,panel,self.joints)
            self.assertTrue(all(m["side"]==1 for m in moves))
            self.assertTrue(all(m["limits"]==sorted(m["limits"]) for m in moves if m["limits"]))
            if layer=="coif":
                self.assertTrue(any(m["shift"][2]>0 and m["limits"][-1]<0 for m in moves))
            else:
                self.assertTrue(any(m["shift"][1]>0 and m["limits"] and m["limits"][0]>0 for m in moves))

    # //#GPT: A second selectable cap must not drop the fit of the first one.
    def test_variant_fit_respects_manual_clearance(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from wear_shell_fit import add_profiles
        joints = dict(self.joints,head=np.array([0,1,0]),hips=np.array([0,-1,0]))
        shell = np.tile([.57,.01,.1],(24,1))
        with TemporaryDirectory() as folder, patch("wear_shell_fit.wf.layer_value",
                side_effect=lambda p: 2 if p.stem=="chest" else 4):
            path = Path(folder)
            groups = {"pauldron":[Path("left.glb"),Path("spare.glb")],"cuirass":[Path("chest.glb")]}
            profiles = {}
            def rebuilt(p):
                if p.stem=="chest":
                    return shell,dict(joints,hips=np.array([0,-.92,0]))
                return shell,joints
            add_profiles(path,groups,profiles,rebuilt)
            self.assertEqual(len(profiles),2)
            unrelated = {}
            add_profiles(path,groups,unrelated,lambda p:(shell,dict(joints,neck=np.ones(3)))
                         if p.stem=="chest" else (shell,joints))
            self.assertFalse(unrelated)
            profile = profiles[path/"wear_spare.clearance.json"]["chest"]["shell"]
            self.assertTrue(all(x["side"]==1 for x in profile))
            self.assertTrue(any(x["shift"][1]>0 for x in profile))
            manual = path/"wear_left.clearance.json"
            manual.write_bytes(b"{}")
            profiles.clear()
            add_profiles(path,groups,profiles,lambda p:(shell,joints))
            self.assertEqual(list(profiles),[path/"wear_spare.clearance.json"])
            self.assertEqual(manual.read_bytes(),b"{}")

    def test_only_overlapping_side(self):
        left = np.tile([.57,.01,.1],(24,1))
        self.assertFalse(mantle_contact('hauberk',left,left+1,self.joints,1.))
        reserve,fold,move = mantle_contact('hauberk',left,left,self.joints,1.)
        self.assertGreater(reserve['shift'][2],0)
        self.assertLess(fold['shift'][1],0)
        self.assertTrue(fold['limits'][-1]<0)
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
