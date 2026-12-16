"""Motion results must open the original pose, never a later wardrobe."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wear_review as review


class Review(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.cfg = dict(work_dir=tmp.name,godot_exe="godot")
        folder = root/"layer_scans"/"outfit_fixture"
        folder.mkdir(parents=True)
        self.room = root/"motion_fit"/"wardrobe"/"actor"
        self.room.mkdir(parents=True)
        (self.room/"character.glb").write_bytes(b"actor")
        self.rig = root/"actor_rigged.glb"
        self.rig.write_bytes(b"actor")
        (root/"armor").mkdir()
        (root/"armor"/"greave.glb").write_bytes(b"mesh")
        self.req = dict(report=folder.name,hit=0,rigged=str(self.rig))
        data = dict(selected=["greave"],flags=["--lining","--off=boot"],
                    hits=[dict(clip="SitIdle",frame=29,yaw=180)],projectName="actor",
                    projectStamp=review.stamp(self.room),
                    sourceStamp=review.sources(self.rig,["greave"])[2])
        (folder/"report.json").write_bytes(json.dumps(data).encode())

    def test_exact(self):
        args = review.command(self.cfg,dict(self.req,clip="other",frame=1,yaw=90))
        self.assertEqual(args[-5:],["--lining","--off=boot","--anim=SitIdle","--review_frame=29","--yaw=180"])

    @patch("wear_review.subprocess.Popen")
    def test_invalid(self, launch):
        for change in (dict(report="../outfit_fixture"),dict(hit=-1),dict(hit=2),dict(hit=True)):
            self.assertFalse(review.open_hit(self.cfg,dict(self.req,**change))["ok"])
        mask = self.rig.parent/"armor"/"greave.mask.json"
        mask.write_bytes(b"[]")
        self.assertFalse(review.open_hit(self.cfg,self.req)["ok"])
        mask.unlink()
        (self.room/"layers.json").write_bytes(b"{}")
        self.assertFalse(review.open_hit(self.cfg,self.req)["ok"])
        launch.assert_not_called()
