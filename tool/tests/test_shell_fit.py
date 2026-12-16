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

    # //#GPT: Visor adjustment for a collar is confined to the lower helmet edge.
    def test_helmet(self):
        arm = np.array([.5, 0, 0])
        joints = dict(leftarm=arm, rightarm=-arm)
        shell = np.tile(arm, (50,1))
        move, = fields("helmet", "cuirass", shell, shell, joints)
        self.assertGreater(move["shift"][1], 0)
        self.assertLess(move["limits"][-1], .1)
        self.assertFalse(fields("helmet", "cuirass", shell, shell+1, joints))
