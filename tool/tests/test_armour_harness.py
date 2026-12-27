"""The knight's harness of the armour editor (tool/armour_harness.js): it goes into the page, each of its twelve pieces has
a style, a builder, its sliders and a name in both languages, and no piece of it is sent to Blender's own generators."""
import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOL))
JS = (TOOL / "armour_harness.js").read_text(encoding="utf-8")
PAGE = (TOOL / "armour_gen_editor.html").read_text(encoding="utf-8")
PIECES = {"bracer", "rerebrace", "greave", "cuisse", "cuirass", "pauldron", "tassets", "gorget", "elbow", "poleyn", "footwear", "glove"}


def table(name):
    """The keys of a const object of the script written one or more to a line."""
    body = re.search(rf"const {name} = \{{\n(.*?)\n\}};", JS, re.S).group(1)
    return set(re.findall(r"(?:^|[\],}] ?,? ?)\s*(\w+): [\[{]", body, re.M))


class Harness(unittest.TestCase):
    def test_every_piece(self):
        kinds = set(re.findall(r"'(\w+)'", re.search(r"const KN_KINDS = \[(.*?)\]", JS).group(1)))
        self.assertEqual(kinds, PIECES)
        self.assertEqual(table("KN_SET"), PIECES)
        self.assertEqual(table("KN_ROWS"), PIECES)
        built = set(re.findall(r"(\w+): kn[A-Z]\w+", re.search(r"function knightPiece.*?\n\}", JS, re.S).group(0)))
        self.assertEqual(built, PIECES)

    def test_sliders_exist(self):
        spec = set(re.findall(r"^\s*\['(\w+)', -?[\d.]+, -?[\d.]+,", PAGE, re.M))
        rows = re.search(r"const KN_LIMB = .*?function knightRows", JS.replace("const KN_ALL = ['wear', 'hammer'], KN_LIMB", "const KN_LIMB"), re.S).group(0)
        used = {x for x in re.findall(r"'(\w+)'", rows)}
        self.assertTrue(used)
        self.assertEqual(used - spec, set())

    def test_page_has_it(self):
        self.assertEqual(PAGE.count("/*@@HARNESS@@*/"), 1)
        import armour_gen_ui
        src = Path(armour_gen_ui.__file__).read_text(encoding="utf-8")
        self.assertIn("/*@@HARNESS@@*/", src)
        self.assertIn('params.get("harness") == "knight"', src)

    def test_pieces_do_not_measure_each_other(self):
        # made after its fellows, a piece must come out the same: the body measured, «Rebuild by layers», the inside wall
        self.assertIn("const harnessKin = ", PAGE)
        self.assertIn("layerOf(w) && !harnessKin(k)", re.search(r"function buildBody\(\) \{.*?\n\}", PAGE, re.S).group(0))
        self.assertIn("!harnessKin(w.item, x.params || {})", PAGE)
        self.assertIn("!harnessKin(k)", JS)

    def test_no_debug_left(self):
        self.assertFalse("window.KN" in JS, "a debug hook left in the script")

    def test_names(self):
        for lang in ("ru", "en"):
            d = json.loads((TOOL / "lang" / f"{lang}.json").read_text(encoding="utf-8"))
            for k in ("knight", "elbow_knight", "poleyn_knight", "foot_knight", "glove_knight"):
                self.assertTrue(d.get("ag.style_" + k), f"{lang} {k}")
            self.assertTrue(d.get("ag.flare_neck"))

    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_script_reads(self):
        r = subprocess.run(["node", "--check", str(TOOL / "armour_harness.js")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
