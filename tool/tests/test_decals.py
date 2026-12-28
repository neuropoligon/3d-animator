"""The shared emblems (tool/decals/make_decals.py) and the list of pictures the armour pages offer."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import armour_gen_ui as AG  # noqa: E402


class Decals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.first = AG.decals(cls.tmp / "decals")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_the_set_is_offered_in_its_order_with_names(self):
        names = [d["name"] for d in self.first]
        self.assertEqual(names[:3], ["house_lion", "goblin", "goblin_mage"])
        self.assertEqual(sum(n.startswith("magic_") for n in names), 11)   # a seal for each branch of magic
        self.assertEqual(names[-10:], [f"digit_{i}" for i in range(10)])
        for lang in ("ru", "en"):
            words = json.loads((ROOT / "lang" / f"{lang}.json").read_text(encoding="utf-8"))
            for n in names:
                if not n.startswith("digit_"):
                    self.assertTrue(words.get("ag.decal_" + n), (lang, n))

    def test_each_is_a_sign_and_its_bare_engraving(self):
        for d in self.first:
            a = np.asarray(Image.open(d["path"])).astype(int)
            self.assertEqual(a.shape, (512, 512, 4), d["name"])
            on = a[..., 3] > 127
            self.assertTrue(.08 < on.mean() < .8, (d["name"], on.mean()))
            self.assertFalse(on[[0, 0, -1, -1], [0, -1, 0, -1]].any(), d["name"])   # nothing in the corners: no box round it
            if d["name"].startswith("digit_"):
                self.assertNotIn("cut", d)
                continue
            c = np.asarray(Image.open(d["cut"])).astype(int); cut = c[..., 3] > 127
            self.assertEqual(c.shape, (512, 512, 4), d["name"])
            self.assertTrue(.06 < cut.mean() < .55, (d["name"], cut.mean()))
            self.assertLess((cut & ~on).mean(), .002, d["name"])   # the ground is under all of it...
            self.assertGreater((on & ~cut).mean(), .03, d["name"])   # ...and round it
            light, dark = a[..., :3][cut & on].mean(-1), a[..., :3][on & ~cut & (c[..., 3] < 8)].mean(-1)
            self.assertGreater(np.median(light) - np.median(dark), 45, d["name"])   # read by itself, on any armour
            self.assertLess(np.median(dark), 45, d["name"])
            sat = np.ptp(a[..., :3][cut & on], axis=-1)
            self.assertLess(np.median(sat), 125, d["name"])   # old pigments, no candy colours

    def test_ones_own_stays_the_old_set_is_not_offered(self):
        folder = self.tmp / "used"
        folder.mkdir()
        Image.new("RGBA", (64, 64), (255, 0, 0, 255)).save(folder / "my_sign.png")
        old = AG.DECALS / "zz_old_test.png"   # a picture of a set before: in the shared folder, not in the list
        try:
            Image.new("RGBA", (64, 64), (255, 255, 255, 255)).save(old)
            shutil.copy2(old, folder / old.name)
            Image.new("RGBA", (64, 64), (0, 0, 255, 255)).save(folder / "goblin.png")   # one of the set drawn over by hand
            mine = (folder / "goblin.png").read_bytes()
            offered = AG.decals(folder)
            names = [d["name"] for d in offered]
        finally:
            old.unlink(missing_ok=True)
        self.assertEqual(names[-1], "my_sign")
        self.assertNotIn("zz_old_test", names)
        self.assertTrue((folder / "zz_old_test.png").exists())   # made pieces still point at it
        self.assertEqual((folder / "goblin.png").read_bytes(), mine)
        by = {d["name"]: d for d in offered}
        self.assertNotIn("cut", by["goblin"])   # its engraving is not the hand-drawn picture's
        self.assertNotIn("cut", by["my_sign"])
        self.assertIn("cut", by["worg"])


if __name__ == "__main__":
    unittest.main()
