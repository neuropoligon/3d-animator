import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wear_layer_advice as advice


class LayerAdvice(unittest.TestCase):
    def setUp(self):
        self.hit = dict(outer="plate", inner="strap", pixels=12, count=3,
                        outerLayer=4, innerLayer=2.9, view="before.png", clip="Walk", frame=2, yaw=55)
        self.report = dict(hits=[self.hit], layers={"plate": 4, "strap": 2.9},
                           views=6, flagged=3, cropped=0, unseen=[])

    # //#GPT: Derive outer levels from fitted kinds, including custom names and manual chest layers.
    def test_belt_supports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = []
            for name, layer in [("custom", 4), ("cuirass_high", 6), ("cuirass_low", 2),
                                ("cuirass_limit", 9), ("bracer", 4)]:
                path = root / (name + ".glb")
                doc = {"layer": layer}
                if name == "custom":
                    doc["procedural"] = {"piece": "cuirass"}
                path.with_suffix(".fit.json").write_bytes(json.dumps(doc).encode())
                paths.append(path)
            self.assertEqual(advice.belt_supports(paths), {"res://wear_custom.glb": 4.8,
                                                          "res://wear_cuirass_high.glb": 6.1})

    # //#GPT: Only repeated hits with known layer roles justify a second scan.
    def test_editor_focus(self):
        kinds = dict(plate="cuirass",strap="belt",pad="pauldron")
        other = dict(self.hit, inner="pad", count=10, innerLayer=3)
        report = dict(self.report,hits=[other,self.hit])
        self.assertEqual(advice.candidate(report,kinds)[0],other)
        self.assertEqual(advice.candidate(dict(report,focus="strap"),kinds)[0],self.hit)
        self.assertEqual(advice.candidate(dict(report,focus="plate"),kinds)[0],other)
        self.assertIsNone(advice.candidate(dict(report,focus="boot"),kinds))

    def test_candidate(self):
        kinds = dict(plate="cuirass", strap="belt")
        self.assertEqual(advice.candidate(self.report, kinds), (self.hit, 4.8))
        self.assertEqual(advice.candidate(self.report, dict(kinds, strap="pauldron")), (self.hit, 5))
        self.assertIsNone(advice.candidate(self.report, dict(kinds, strap="other")))
        for change in (dict(count=1), dict(innerLayer=5)):
            self.assertIsNone(advice.candidate(dict(self.report, hits=[dict(self.hit, **change)]), kinds))

    # //#GPT: Swapping two layers can just reverse the labels of the same defect.
    def test_compare(self):
        after = dict(self.report, hits=[], layers={"plate": 4, "strap": 4.8}, after="trial.png", flagged=0)

        def improved(**changes):
            return advice.compare(self.report, dict(after, **changes), self.hit, 4.8)["improved"]

        self.assertTrue(improved())
        self.assertFalse(improved(hits=[dict(self.hit, inner="plate", outer="strap")]))
        self.assertFalse(improved(hits=[dict(self.hit, inner="other")]))
        self.assertFalse(improved(unseen=["strap"]))
        self.assertFalse(improved(cropped=1))
        self.assertFalse(improved(flagged=4))
        with self.assertRaises(ValueError):
            improved(views=5)

    # //#GPT: Undo restores an absent override as well as a manually configured one.
    def test_save_undo(self):
        for doc in ({"other": 37}, {"other": 38, "layer": 2.9}):
            with self.subTest(doc=doc), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                rig = root / "hero" / "hero_rigged.glb"
                armor = rig.parent / "armor"
                armor.mkdir(parents=True)
                rig.touch()
                selected = ["strap", "plate"]
                for name in selected:
                    (armor / (name + ".glb")).touch()
                fit = armor / "strap.fit.json"
                fit.write_bytes(json.dumps(doc).encode())
                updated = dict(doc, layer=4.8)
                report = dict(selected=selected, manual=doc.get("layer"),
                              advice=dict(item="strap", target=4.8, improved=True),
                              stamp=advice.sources(rig, selected)[2],
                              undoStamp=advice.sources(rig, selected, "strap", updated)[2])
                path = root / "layer_scans" / "outfit_demo" / "report.json"
                path.parent.mkdir(parents=True)
                path.write_bytes(json.dumps(report).encode())
                cfg = dict(work_dir=tmp)
                req = dict(report="outfit_demo", rigged=str(rig))
                self.assertTrue(advice.save(cfg, req)["ok"])
                self.assertEqual(json.loads(fit.read_bytes()), updated)
                self.assertFalse(advice.save(cfg, req)["ok"])
                self.assertTrue(advice.save(cfg, dict(req, undo=True))["ok"])
                self.assertEqual(json.loads(fit.read_bytes()), doc)
                (armor / "plate.mask.json").write_bytes(b"{}")
                self.assertFalse(advice.save(cfg, req)["ok"])
                self.assertEqual(json.loads(fit.read_bytes()), doc)
