import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import wear_arm_motion as arm
import wear_feedback as fb


class ArmMotionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.kinds = {"plate":"rerebrace","shirt":"undercloth"}
        self.check = dict(outer="plate",inner="shirt",bindCenter=[.15,.02,0],liningCenter=[.15,.017,0],trianglePairs=14,index=0)
        self.row = dict(outer="plate",inner="shirt",index=0,length=12)
        self.before = dict(views=3,flagged=1,crossingViews=1,hits=[dict(outer="plate",inner="shirt",count=1,pixels=8)],
                           triangleChecks=[self.check],armContacts=[self.row,dict(self.row,inner=None)],cropped=0,unseen=[],selected=list(self.kinds))
        self.after = dict(self.before,crossingViews=0,hits=[],triangleChecks=[],armContacts=[dict(self.row,length=6),dict(self.row,inner=None)])
        self.bones = dict(leftarm=np.array([.1,0,0]),leftforearm=np.array([.2,0,0]),
                          rightarm=np.array([-.1,0,0]),rightforearm=np.array([-.2,0,0]))

    def test_isolated_patch_and_focus(self):
        with patch("wear_rim_fit.geometry",return_value=(None,self.bones)):
            def plans(focus):
                return list(arm.candidates(self.root,self.before,self.kinds,focus))
            self.assertFalse(plans("other"))
            data = [next(iter(x["axes"].values())) for x in plans("shirt")]
            self.assertTrue(all(len(rows)==1 for rows in data))
            self.assertEqual(data[0][0][7:10],self.check["liningCenter"])
            self.assertEqual(data[1][0][7:10],self.check["bindCenter"])
            self.assertEqual(len(data),2)
            self.assertLess(data[0][0][6],data[1][0][6])
            self.check["trianglePairs"]=0
            self.assertFalse(plans(None))

    def test_replay_guards_and_rollback(self):
        def run(bad):
            steps=[]
            def replay(*args):
                steps.append(json.loads((self.root/fb.FILE).read_bytes()))
                worse=dict(self.after,armContacts=[dict(self.row,length=14)])
                return "trial",worse if bad or len(steps)==1 else self.after,[0,1,2]
            with patch("wear_rim_fit.geometry",return_value=(None,self.bones)):
                out=fb.verify({},dict(selected=list(self.kinds)),dict(project=self.root),self.root,
                              ("baseline",self.before,[0,1,2]),self.kinds,replay,None)
            return out[0],len(steps)
        self.assertEqual(run(True),("baseline",2))
        self.assertFalse((self.root/fb.FILE).exists())
        self.assertEqual(run(False),("trial",2))
        self.assertTrue((self.root/fb.FILE).exists())

    def test_missing_and_new_contacts(self):
        plan=dict(axes={"plate":[]},plates=["plate"])
        for rows in [[],[dict(self.row,inner=None)],[dict(self.row,index=2)]]:
            self.assertFalse(arm.improved(self.before,dict(self.after,armContacts=rows),plan,self.kinds))
        self.assertFalse(arm.improved(self.before,dict(self.after,openingViews=1),plan,self.kinds))
