"""Tests for hand-painted SF3D equipment weights."""
from pathlib import Path
import tempfile
import sys
import unittest
from unittest.mock import patch
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import wear_zones as zones
from wear_fasteners import dense


def patch_mesh():
    primitive = {"attributes":{}}
    doc = {"meshes":[{"primitives":[primitive]}]}
    q = dict(p=primitive, names=["A","B","C","D"],
             V=np.array([[0,0,0],[1,0,0],[0,1,0],[1,1,0],[0,0,0]],float),
             F=np.array([[0,1,2],[4,2,3]]),
             J=np.tile(np.arange(4),(5,1)),
             W=np.array([[.9,.1,0,0],[.7,.3,0,0],[.4,.6,0,0],[.2,.8,0,0],[.9,.1,0,0]]))
    return doc,[],[q]


class PaintTests(unittest.TestCase):
    def test_metal_and_uv_twins(self):
        q = patch_mesh()[2][0]
        before = q["W"].copy()
        self.assertEqual(zones.paint(q,[1,1,0,0,0],1),3)
        w = dense(q,np.arange(5))
        np.testing.assert_array_equal(w[[0,1,4],0],1)
        np.testing.assert_array_equal(w[2:4],before[2:4])

    def test_buckle_follows_strap(self):
        q = patch_mesh()[2][0]
        zones.paint(q,[4,4,3,0,4],1)
        w = dense(q,np.arange(5))
        np.testing.assert_allclose(w[0],w[2])
        np.testing.assert_allclose(w[0],w[1])
        np.testing.assert_allclose(w.sum(1),1)

    def test_blending(self):
        for role in [2,3]:
            q = patch_mesh()[2][0]
            zones.paint(q,[role]*5,.5)
            w = dense(q,np.arange(5))
            self.assertTrue(.45 < w[0,0] < .9)
            np.testing.assert_allclose(w[0],w[4])

    def test_reject_invalid(self):
        for row in ([1],[1,2,3,4,5],[True]*5):
            with self.assertRaises(ValueError):
                zones.validate({"0:0":row},{"0:0":patch_mesh()[2][0]})

    def test_save_reload_and_stale(self):
        with tempfile.TemporaryDirectory() as root, patch.object(zones.ge,"load",return_value=patch_mesh()) as loader:
            item = Path(root)/"armor"/"pauldron_test.glb"
            item.parent.mkdir()
            item.write_bytes(b"untouched")
            base = dict(rigged=str(Path(root)/"hero.glb"),item=item.stem,action="zones_load")
            prev = zones.action(base)
            labels = {"0:0":[1,1,0,0,1]}
            req = dict(base,action="zones_save",mesh=prev["mesh"],revision=prev["revision"],labels=labels)
            zones.action(req)
            self.assertEqual(zones.action(base)["labels"],labels)
            self.assertEqual(zones.action(req)["error"],"conflict")
            loader.return_value[2][0]["V"][0,0] += .2
            self.assertTrue(zones.action(base)["stale"])
            self.assertEqual(zones.apply(item,Path(root)/"unused.glb",1),{"stale":True})
            self.assertEqual(item.read_bytes(),b"untouched")


if __name__=="__main__":
    unittest.main()
