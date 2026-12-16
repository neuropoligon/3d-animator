"""The shared fitting editor must keep procedural recipes and imported placements."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import landmarks as lm


class SharedFit(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            rig = Path(tmp)/"hero_landmarks_rigged.glb"
            rig.write_bytes(b"rig")
            folder = rig.parent/"armor"
            folder.mkdir()
            recipe = {"piece":"belt","params":{"width":.31},"sides":"LR","style":"knight"}
            for item,attrs in [("belt",dict(procedural=recipe,buckle={"width":.2})),("boot",{})]:
                fit = folder/(item+".fit.json")
                fit.write_bytes(json.dumps(dict(item=item,layer=3.4,**attrs)).encode())
                state = dict(part="ready" if attrs else "boot",under=["tunic"],handles=[{"r":.1}])
                for _ in range(2):
                    entry = lm._save_fit(rig,item,b"mesh",state)
                    self.assertEqual(entry["procedural"],bool(attrs))
                    self.assertEqual(entry["under"],["tunic"])
                    self.assertEqual(Path(entry["src"]).read_bytes(),b"mesh")
                    actual = json.loads(fit.read_bytes())
                    for key,v in dict(state=state,layer=3.4,**attrs).items():
                        self.assertEqual(actual[key],v)
            self.assertEqual({e["item"] for e in lm.saved_fits(rig)},{"boot","belt"})
