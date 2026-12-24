import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import wear_feedback as fb


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / fb.FILE
        self.hit = dict(outer="shin",inner=None,count=4,pixels=8)
        self.base = dict(hits=[self.hit],views=81,selected=["shin"],flagged=4,cropped=0,unseen=[])
        self.after = dict(self.base,flagged=1,hits=[dict(self.hit,count=1,pixels=4)])
        self.plan = dict(items=["shin"],axes={"shin":[[0,0,0,0,1,0,.002]]})

    # //#GPT: Never accept an extra triangle crossing hidden by fewer screen alerts.
    def test_geometry_guard(self):
        hit = dict(index=2,outer="shin",inner=None,trianglePairs=3)
        before = dict(self.base,triangleChecks=[hit])
        self.assertFalse(fb.better(before,self.after))
        self.assertFalse(fb.better(before,dict(self.after,triangleChecks=[dict(hit,index=3)])))
        self.assertTrue(fb.better(before,dict(self.after,triangleChecks=[])))

    # //#GPT: The same export must be measured again if the mantle or cuff solver changes.
    def test_mantle_cache(self):
        def key():
            return fb.cache_path(self.root, self.root, ["coif_short"], 1)
        for script in ("sf3d_thigh_support.gd", "sf3d_mantle.gd", "sf3d_mantle_grid.gd", "sf3d_mantle_fit.gd", "sf3d_waist_overlap.gd", "sf3d_sleeve.gd", "sf3d_arm_rim.gd", "sf3d_lining.gd"):
            before = key()
            (self.root / script).write_bytes(b"changed")
            self.assertNotEqual(before, key())

    def test_require_strict_improvement(self):
        self.assertTrue(fb.better(self.base,self.after))
        for bad in [dict(views=80),dict(cropped=1),dict(flagged=4),dict(unseen=["shin"]),
                    dict(hits=[dict(self.hit,pixels=9)]),dict(hits=[dict(self.hit,inner="shoe")])]:
            self.assertFalse(fb.better(self.base,{**self.after,**bad}))

    def test_axis_follows_bones_and_focus(self):
        b = dict(leftleg=np.array([.1,.3,0]),leftfoot=np.array([.1,.08,0]))
        with patch("wear_rim_fit.geometry",return_value=(None,b)):
            def propose(focus):
                return fb.propose(self.root,self.base,{"shin":"greave"},focus)["axes"]
            self.assertEqual(propose("belt"),{})
            self.assertEqual(propose("shin")["shin"][0],[.1,.3,0,0,-1,0,.002])
            self.hit["count"]=1
            self.assertEqual(propose(None),{})

    def test_replay_and_rollback(self):
        def run(replay):
            def capture(*args):
                self.assertEqual(json.loads(self.path.read_bytes()),self.plan)
                if replay is None:
                    raise RuntimeError("no image")
                return "new", self.after, replay
            with patch.object(fb,"propose",return_value=self.plan):
                return fb.verify({},dict(selected=["shin"]),dict(project=self.root),self.root,
                                 ("original",self.base,[1,2]),{},capture,None)[0]
        self.assertEqual(run([2,1]),"original")
        self.assertFalse(self.path.exists())
        self.assertEqual(run(None),"original")
        self.assertFalse(self.path.exists())
        self.assertEqual(run([1,2]),"new")
        self.assertEqual(self.after["feedbackBefore"],4)
        self.assertTrue(self.path.exists())

    # //#GPT: Changes to posed buckle contact invalidate previous feedback for the same assets.
    def test_buckle_contact_cache(self):
        fb.save(fb.cache_path(self.root,self.root,["shin"],100),self.plan)
        fb.restore(self.root,self.root,["shin"],100)
        self.assertTrue(self.path.exists())
        (self.root/"sf3d_buckle.gd").write_bytes(b"updated buckle contact")
        fb.restore(self.root,self.root,["shin"],100)
        self.assertFalse(self.path.exists())

    def test_cache_on_prepared_assets(self):
        key=fb.cache_path(self.root,self.root,["shin"],100)
        fb.save(key,self.plan)
        for items,strength,expected in [(["shin"],100,True),(["boot"],100,False),
                                        (["shin"],50,False),(["shin"],100,True)]:
            fb.restore(self.root,self.root,items,strength)
            self.assertEqual(self.path.exists(),expected)
        # //#GPT: A different contact model invalidates the previous clearance even on the same GLB.
        (self.root/"sf3d_mail_support.gd").write_bytes(b"new contact model")
        fb.restore(self.root,self.root,["shin"],100)
        self.assertFalse(self.path.exists())
        fb.save(fb.cache_path(self.root,self.root,["shin"],100),self.plan)
        fb.restore(self.root,self.root,["shin"],100)
        self.assertTrue(self.path.exists())
        (self.root/"wear_shin.glb").write_bytes(b"refit")
        fb.restore(self.root,self.root,["shin"],100)
        self.assertFalse(self.path.exists())
