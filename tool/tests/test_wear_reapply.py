"""Regeneration must start from a clean piece and preserve the last good fit on failure."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import armour_gen_ui as ag
import wear_reapply as wr


class ReapplyTests(unittest.TestCase):
    def test_pivot_follows_new_bounds(self):
        state = dict(anchor=0,sc=[2,1,1],off=[1,0,0],q=[0,0,1,1])
        for width in [3,9]:
            v = np.array([[2,1,0],[2+width,5,4]])
            m = np.array(wr.placement(v,state)).reshape(4,4).T
            np.testing.assert_allclose(m @ [2+width,5,2,1],[3,5+2*width,2,1])
        with self.assertRaises(ValueError):
            wr.placement(v,dict(sc=[1,0,1]))

    def test_mirror(self):
        h = dict(p=[3,0,0],d=[1,1,0],r=2)
        ring = dict(pts=[[4,0,0],[3,1,0],[2,0,0]],s=.2,b=.5,sym=True)
        state = dict(handles=[h],symPts=True,rings=[ring])
        mirror = list(wr.handles(state,1))[1]
        self.assertEqual(mirror['p'],[-1,0,0])
        self.assertEqual(mirror['d'],[-1,1,0])
        a,b = list(wr.rings(state,1))
        np.testing.assert_allclose(b['c'],[-1,0,0],atol=1e-8)
        self.assertAlmostEqual(a['r'],1)
        self.assertAlmostEqual(b['b'],.5)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.cfg = dict(work_dir=str(home),blender_exe="fake")
        rig = home/"test_rigged.glb"
        rig.touch()
        self.req = dict(rigged=str(rig),item="arm",piece="bracer",sides=["L"],mesh={})
        self.glb = ag.WF.path(rig,"arm",".glb","bracer",make=True)
        self.glb.write_bytes(b"old")
        self.fit = self.glb.with_suffix(".fit.json")
        self.state = dict(part="ready",off=[.01,0,0],under=[])
        self.fit.write_bytes(json.dumps(dict(state=self.state,procedural=dict(piece="bracer",sides=["L"]))).encode())

    def bake(self,cmd,**kwargs):
        work = Path(cmd[-1]).parent
        (work/"piece.glb").write_bytes(b"clean")
        (work/"mask.json").write_bytes(b"[]")
        return SimpleNamespace(stdout='ARMOUR_GEN_OK {"vertices":1,"bones":[]}',stderr='',returncode=0)

    def test_changed_side(self):
        with patch.object(ag.subprocess,"run") as run:
            self.assertFalse(ag.generate(self.cfg,dict(self.req,sides=["R"]))["ok"])
            run.assert_not_called()
        self.assertEqual(self.glb.read_bytes(),b"old")

    def test_failed_refit(self):
        before = self.fit.read_bytes()
        with patch.object(ag.subprocess,"run",self.bake), patch.object(wr,"replay",side_effect=RuntimeError("test")):
            self.assertFalse(ag.generate(self.cfg,self.req)["ok"])
        self.assertEqual(self.fit.read_bytes(),before)
        self.assertEqual(self.glb.read_bytes(),b"old")

    def test_clean_source_and_masks(self):
        def replay(_,work,*args):
            result = work/"refit.glb"
            result.write_bytes(b"corrected")
            mask = work/"refit.mask.json"
            mask.write_bytes(b"[1]")
            return result,mask
        with patch.object(ag.subprocess,"run",self.bake), patch.object(wr,"replay",replay):
            self.assertTrue(ag.generate(self.cfg,self.req)["ok"])
        self.assertEqual(self.glb.read_bytes(),b"corrected")
        self.assertEqual(self.glb.with_suffix(".src.glb").read_bytes(),b"clean")
        self.assertEqual(self.glb.with_suffix(".mask.json").read_bytes(),b"[1]")
        self.assertEqual(self.glb.with_suffix(".base_mask.json").read_bytes(),b"[]")
        self.assertEqual(json.loads(self.fit.read_bytes())["state"],self.state)
