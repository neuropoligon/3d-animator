"""Geometry and preview regression tests. No user assets required."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import wear_fasteners as fit
import wear_motion


def box(center, half):
    return np.array(center)+np.array(half)*np.array(list(np.ndindex(2,2,2)))*2-half


class Fasteners(unittest.TestCase):
    # //#GPT: adjacent rectangular frames remain distinct even at a common edge.
    def test_frames(self):
        points = []
        for center in (0,2.01):
            for side in (-1,1):
                points.extend(box([center+side,0,0],[.1,1,.1]))
                points.extend(box([center,side,0],[1,.1,.1]))
        ids = np.arange(64).reshape(8,8)
        frames = list(fit.frames({"V":np.array(points)},ids))
        self.assertEqual(len(frames),2)
        self.assertEqual(set(frames[0]),set(range(32)))
        self.assertEqual(set(frames[1]),set(range(32,64)))

    def test_sole(self):
        for scale in (1,100):
            for y,expected in [(0,False),(.7,True)]:
                points = np.tile(box([0,y,0],[.3,.04,.32]),(3,1))*scale
                self.assertEqual(fit.is_band("footwear",points,(0,scale)),expected)

    def test_frame_weights(self):
        ids = np.arange(8)
        q = {"names":["A","B","C","D"],"V":box([0,0,0],[1,.1,1]),"J":np.tile(np.arange(4),(8,1)),
             "W":np.eye(4)[ids%4]}
        weights = np.tile([.3,.7,0.,0.],(8,1))
        fit.bind_frame(q,ids,weights,q,ids,1)
        np.testing.assert_allclose(fit.dense(q,ids),weights)

    def test_arm(self):
        q = {"names":["LeftArm","Shoulder","A","B"]}
        w = np.tile([.3,.7,0.,0.],(2,1))
        out = fit.follow_arm(q,w,np.array([0,.6]),1)
        np.testing.assert_allclose(out[0],w[0])
        self.assertGreater(out[1,0],.7)
        np.testing.assert_allclose(out.sum(1),1)

    # //#GPT: weight changes must not change the collision sample used for arm or head tracks.
    def test_preview_order_and_reset(self):
        with tempfile.TemporaryDirectory() as root:
            project = Path(root)/"room"
            project.mkdir()
            src = Path(root)/"pauldron_test.glb"
            src.write_bytes(b"original")
            dest = project/("wear_"+src.name)
            def bake(*args):
                self.assertEqual(dest.read_bytes(),b"original")
            def adjust(path,kind,strength):
                self.assertEqual(strength,.5)
                path.write_bytes(b"changed")
                return dict(bands=1,frames=1)
            with patch.object(wear_motion,"_bake_tracks",side_effect=bake), patch.object(fit,"prepare",side_effect=adjust):
                wear_motion.prepare_tracks(project,[src],{},[src.stem],50)
                self.assertEqual(dest.read_bytes(),b"changed")
                wear_motion.prepare_tracks(project,[src],{},[src.stem],0)
                self.assertEqual(dest.read_bytes(),src.read_bytes())
                self.assertEqual(src.read_bytes(),b"original")


if __name__ == "__main__":
    unittest.main()
