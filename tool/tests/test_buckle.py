"""Run with the SF3D Python environment. No project assets are modified."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wear_buckle
import wear_files
import armour_gen_ui


# //#GPT: UV duplicates and a buckle straddling zero should not create multiple arcs.
def ring(with_buckle):
    vertices = []
    for degree in range(-179, 180, 2):
        a = np.deg2rad(degree)
        raised = with_buckle and abs(degree) < 20
        for r in (1, 1.15 if raised else 1.04):
            for y in (-.1, .2 if raised else .1):
                vertices.append([np.sin(a)*r, y, np.cos(a)*r])
    return np.array(vertices*2)


class BuckleTests(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(wear_buckle.detect(ring(False))["width"], 0)

    def test_buckle(self):
        auto = wear_buckle.detect(ring(True))
        self.assertLessEqual(abs(auto["angle"]), 10)
        self.assertTrue(20 <= auto["width"] <= 55)

    # //#GPT: Off-centre pouch and fastening studs must not dictate the buckle sector.
    def test_generated_pouch(self):
        from unittest.mock import patch
        band = ring(False)
        sides = np.array([[x,y,z] for x in (-.26,.26) for y in (-.1,.1) for z in (1.04,1.08)])
        details = np.vstack([sides,sides,[1.6,-.6,0]])
        doc = {"materials":[{"name":"belt_strap"},{"name":"belt_detail"}]}
        parts = [{"p":{"material":0},"V":np.vstack([band,[1.6,-.6,0]])},
                 {"p":{"material":1},"V":details}]
        with patch("wear_belt_fit.components",return_value=[np.arange(len(band))]):
            arc = wear_buckle.generated_profile(doc,parts)
        self.assertEqual(arc["angle"],0)
        self.assertAlmostEqual(arc["cx"],0)
        self.assertTrue(25 <= arc["width"] <= 35)

    def test_save(self):
        with tempfile.TemporaryDirectory() as work:
            cfg = {"work_dir": work}
            rig = Path(work)/"hero"/"hero.glb"
            fit = wear_files.path(rig, "belt_test", ".fit.json", make=True)
            data = {"layer": 4.8, "state": {"under": ["cuirass"]}}
            fit.write_bytes(json.dumps(data).encode())
            def submit(value):
                req = dict(id=45, action="buckle_save", item="belt_test", rigged=str(rig), buckle=value)
                armour_gen_ui.handle(cfg, json.dumps(req))
                return json.loads(wear_files.status(cfg, rig, "_buckle_save").read_bytes())["ok"]
            for width in (38,0):
                value = dict(angle=-15, width=width)
                self.assertTrue(submit(value))
                self.assertFalse(submit(dict(angle=500,width=99)))
                self.assertEqual(json.loads(fit.read_bytes()), dict(data, buckle=value))
            self.assertTrue(submit(None))
            self.assertEqual(json.loads(fit.read_bytes()), data)


if __name__ == "__main__":
    unittest.main()
