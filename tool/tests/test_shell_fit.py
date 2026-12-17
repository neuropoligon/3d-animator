"""Contact fields should follow actual coverage and limb scale."""
import sys
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import Mock
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wear_shell_fit import fields, add_profiles


class ShellFit(unittest.TestCase):
    # //#GPT: The inner rim may descend only over a nearby, lower mantle.
    def test_mantle_seat(self):
        from wear_shell_fit import mantle_seat
        for sign in (-1,1):
            for span in (.18,1.):
                arm = np.array([sign*.5,0.,0.])*span
                x = np.linspace(.22,.37,40)*sign
                rim = np.column_stack((x,np.full(40,.12),np.zeros(40)))*span
                mail = rim - np.array([0,.09,0])*span
                move = mantle_seat(rim,mail,arm,span,sign)
                self.assertAlmostEqual(move["shift"][1],-.042*span)
                self.assertEqual(move["side"],sign)
                self.assertIsNone(mantle_seat(rim,rim,arm,span,sign))
                self.assertIsNone(mantle_seat(rim,mail+span,arm,span,sign))

    # //#GPT: An explicitly reversed order or a manual fit must not be overridden.
    def test_skip(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            helmet = root/"helmet.glb"
            coif = root/"coif.glb"
            groups = {"helmet": [helmet], "coif": [coif]}
            read = Mock()
            manual = root/"wear_coif.clearance.json"
            manual.write_bytes(b"manual")
            add_profiles(root, groups, {}, read)
            self.assertEqual(manual.read_bytes(), b"manual")
            manual.unlink()
            coif.with_suffix(".fit.json").write_bytes(b'{"layer":6}')
            add_profiles(root, groups, {}, read)
            read.assert_not_called()

    # //#GPT: Fit the lining under a helmet without changing the rigid visor width.
    def test_coif(self):
        arm = np.array([.5, 0, 0])
        joints = dict(leftarm=arm, rightarm=-arm)
        shell = np.tile([0., .9, .02], (50, 1))
        move, = fields("coif", "helmet", shell, shell, joints)
        self.assertLess(move["gain"][0], 0)
        self.assertEqual(move["gain"][1], 0)
        self.assertEqual(move["limits"], sorted(move["limits"]))
        self.assertFalse(fields("coif", "helmet", shell, shell+1, joints))

    # //#GPT: A raised hood and a recessed mail collar share the same reference span.
    def test_mail_layers(self):
        for size in (.15,1.,2.):
            arm = np.array([.5, 0, 0])*size
            joints = dict(leftarm=arm,rightarm=-arm,neck=np.zeros(3),hips=np.array([0,-1,0])*size)
            points = np.tile([0.,-.12,0.],(50,1))*size
            top, = fields("coif","hauberk",points,points,joints)
            inner, = fields("hauberk","coif",points,points,joints)
            pants, = fields("trousers","hauberk",points,points,joints)
            self.assertGreater(top["shift"][1],0)
            self.assertLess(inner["shift"][1],0)
            self.assertLessEqual(top["shift"][1]-inner["shift"][1],.05*size)
            self.assertLess(pants["gain"][2],0)
            self.assertEqual(pants["gain"][1],0)
            self.assertFalse(fields("hauberk","coif",points,points+size,joints))
            for f in [top,inner,pants]:
                self.assertEqual(f["limits"],sorted(f["limits"]))

    # //#GPT: A reversed order or hand-authored clearance prevents both sides of collar fitting.
    def test_manual_collar(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            groups={k:[root/(k+".glb")] for k in ("coif","hauberk")}
            read=Mock()
            manual=root/"wear_hauberk.clearance.json"
            manual.write_bytes(b"manual")
            add_profiles(root,groups,{},read)
            manual.unlink()
            (root/"hauberk.fit.json").write_bytes(b'{"layer":5}')
            add_profiles(root,groups,{},read)
            read.assert_not_called()

    # //#GPT: A sleeve must follow only its own forearm and stay unchanged outside the overlap.
    def test_sleeve(self):
        arm = np.array([.5,0,0])
        joints = dict(leftarm=arm,rightarm=-arm,leftforearm=arm*2,lefthand=arm*4)
        sleeve = np.tile([1.5,.1,0.],(50,1))
        move, = fields("undercloth","bracer",sleeve,sleeve,joints)
        self.assertEqual(move["side"],1)
        self.assertTrue(all(x<0 for x in move["gain"]))
        self.assertEqual(move["limits"],sorted(move["limits"]))
        self.assertFalse(fields("undercloth","bracer",sleeve,-sleeve,joints))

    def test_helmet_depth(self):
        arm = np.array([.5,0,0])
        joints = dict(leftarm=arm,rightarm=-arm,head=np.zeros(3))
        for height,count in [(-.1,2),(-.25,1)]:
            v = np.tile([0,height,0],(50,1))
            self.assertEqual(len(fields("coif","helmet",v,v,joints)),count)

    # //#GPT: Both sides may use the same material, but only one has backing.
    def test_shoulders(self):
        for size in (.15, 2.):
            arm = np.array([.5, 0, 0]) * size
            joints = dict(leftarm=arm, rightarm=-arm)
            left = np.tile(arm, (50, 1))
            both = np.vstack((left, -left))
            self.assertFalse(fields("pauldron", "coif", both, left+size, joints))
            moves = fields("pauldron", "coif", both, left, joints)
            self.assertEqual([x["side"] for x in moves], [1])
            self.assertGreater(moves[0]["shift"][0], 0)
            self.assertLess(moves[0]["shift"][0], .06*size)
            self.assertFalse(fields("pauldron", "coif", np.vstack((both, [0,0,0])), left, joints))

    # //#GPT: Trousers must tuck only around the shaft, never across the knee.
    def test_boot(self):
        arm = np.array([.5, 0, 0])
        joints = dict(leftarm=arm, rightarm=-arm, leftfoot=arm, leftleg=arm+[0,1,0])
        shell = np.tile(arm+[0,.25,0], (50,1))
        move, = fields("trousers", "footwear", shell, shell, joints)
        self.assertEqual(move["side"], 1)
        self.assertLess(move["gain"][0], 0)
        self.assertLess(move["limits"][-1], .5)
        self.assertEqual(move["limits"], sorted(move["limits"]))

    # //#GPT: Keep the clearance on the upper edge and respect the shoulder's side and scale.
    def test_paired_crowns(self):
        for size in (.3,1.,2.):
            arm = np.array([.5,0,0])*size
            joints = dict(leftarm=arm,rightarm=-arm)
            left = np.tile([.16,.11,0],(50,1))*size
            both = np.vstack([left,left*[-1,1,1]])
            shifts = fields("pauldron","cuirass",both,both,joints)
            upper = [f for f in shifts if f["limits"]]
            self.assertEqual(len(upper),2)
            for f in upper:
                self.assertLess(f["shift"][0]*f["side"],0)
                self.assertGreater(f["shift"][1],0)
                self.assertLess(f["shift"][1],.03*size)
                self.assertEqual(f["limits"],sorted(f["limits"]))
            self.assertFalse(any(f["limits"] for f in fields("pauldron","cuirass",both*2,both*2,joints)))

    # //#GPT: Visor adjustment for a collar is confined to the lower helmet edge.
    def test_helmet(self):
        arm = np.array([.5, 0, 0])
        joints = dict(leftarm=arm, rightarm=-arm)
        shell = np.tile(arm, (50,1))
        move, = fields("helmet", "cuirass", shell, shell, joints)
        self.assertGreater(move["shift"][1], 0)
        self.assertLess(move["limits"][-1], .1)
        self.assertFalse(fields("helmet", "cuirass", shell, shell+1, joints))
