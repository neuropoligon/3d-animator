"""Anatomical boundaries and motion cache behaviour."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import wear_body_zones as zones


def covered(kind, **groups):
    return zones.region(kind,list(groups),[SimpleNamespace(group=i,weight=w)
                                          for i,w in enumerate(groups.values())])


class Regions(unittest.TestCase):
    # //#GPT: A shin is not a thigh, even if the name ends in Leg.
    def test_sides(self):
        self.assertTrue(covered("greave",mixamorig_LeftLeg=1.))
        self.assertFalse(covered("greave",LeftUpLeg=1.))
        self.assertFalse(covered("cuisse",LeftUpLeg=.5,RightUpLeg=.5))
        self.assertFalse(covered("greave",LeftLeg=.6,LeftUpLeg=.4))
        self.assertTrue(covered("poleyn",LeftLeg=.6,LeftUpLeg=.4))
        self.assertTrue(covered("bracer",RightForeArm=1.))
        self.assertFalse(covered("glove",LeftHandIndex1=1.))
        self.assertFalse(covered("coif",Head=1.))
        self.assertFalse(covered("belt",Hips=1.))

    # //#GPT: Never reuse a previous result after changing masks or the character animation.
    def test_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = dict(work_dir=tmp,blender_exe="fake")
            src = root/"greave.glb"
            mesh = root/"wear_greave.glb"
            mesh.write_bytes(b"mesh")
            character = root/"character.glb"
            character.write_bytes(b"rig")
            def run(args,**kw):
                job = json.loads(Path(args[-1]).read_bytes())
                Path(job["out"]).write_bytes(b'{"frames":8,"masks":{"greave":[[1,2,3]]}}')
                return SimpleNamespace(returncode=0,stdout=b"ZONE_OK")
            with patch("subprocess.run",side_effect=run) as task:
                def check():
                    self.assertEqual(zones.calculate(cfg,root,[src],["greave"]),{"greave":[[1,2,3]]})
                check()
                check()
                self.assertEqual(task.call_count,1)
                character.write_bytes(b"rig2")
                check()
                mesh.with_suffix(".mask.json").write_bytes(b"[]")
                check()
                self.assertEqual(task.call_count,3)
                src.with_suffix(".weld.json").write_bytes(b"{}")
                self.assertEqual(zones.calculate(cfg,root,[src],["greave"]),{})
                self.assertEqual(task.call_count,3)
