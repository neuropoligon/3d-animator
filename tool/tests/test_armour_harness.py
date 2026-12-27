"""The knight's harness of the armour editor (tool/armour_harness.js): it goes into the page, each of its thirteen pieces has
a style, a builder, its sliders and a name in both languages, and no piece of it is sent to Blender's own generators; the suit worn under it and its close helmet (made in Blender,
tool/helmets_extra.py) are listed wherever a style has to be."""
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
PIECES = {"bracer", "rerebrace", "greave", "cuisse", "cuirass", "pauldron", "tassets", "gorget", "elbow", "poleyn", "footwear", "glove", "codpiece"}


def table(name):
    """The keys of a const object of the script written one or more to a line."""
    body = re.search(rf"const {name} = \{{\n(.*?)\n\}};", JS, re.S).group(1)
    return set(re.findall(r"(?:^|[\],}] ?,? ?)\s*(\w+): [\[{]", body, re.M))


class Harness(unittest.TestCase):
    def test_every_piece(self):
        kinds = set(re.findall(r"'(\w+)'", re.search(r"const KN_KINDS = \[(.*?)\]", JS).group(1)))
        self.assertEqual(kinds - {"helmet"}, PIECES)   # (a helmet of the page's own belongs to the sets of armour_sets.js)
        self.assertIn("!(p.harness === 'knight' && S.piece === 'helmet')", JS)
        self.assertEqual(table("KN_SET"), PIECES)
        self.assertEqual(table("KN_ROWS") - {"helmet"}, PIECES)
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
        self.assertIn('None if params.get("harness") else MADE.get(piece)', src)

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
            self.assertTrue(d.get("ag.style_cloth_arming"), lang)
            self.assertTrue(d.get("ag.style_knight_helm"), lang)

    def test_suit_under_it(self):
        import armour_gen_ui as UI
        self.assertIn("cloth_arming", UI.CLOTHS)
        self.assertIn("cloth_arming: { cloth_style: 'arming'", JS)
        self.assertIn("if (st === 'arming')", PAGE)
        self.assertRegex(PAGE, r"st === 'arming' \? 'torso arms hips legs'")
        import wear_files
        self.assertEqual(wear_files.base_name("undercloth", {"cloth_style": "arming"}, "cloth_arming"), "undercloth_arming")
        self.assertEqual(wear_files.base_name("codpiece", {"harness": "knight", "codpiece": "cod_plate"}, "knight"), "codpiece_knight")

    def test_suit_lies_close(self):
        # thin over the character's own briefs, whole where the skin has a hole under them, its ends alone left unhidden
        suit = JS[JS.index("function knSuit("):JS.index("function knPauldron(")]
        for k in ("sheets: true", "thin: true", "mainOnly: true", "R.loops.filter(", "'kn_past'"):
            self.assertIn(k, suit)
        self.assertRegex(PAGE, r"o\.mainOnly \? \(o\.sheets \? skinWhole : mainPart\)")
        self.assertRegex(JS, r"cloth_arming: \{ cloth_style: 'arming'[^}]*gap: 0, thickness: \.5")

    def test_neck_closed(self):
        # a gorget's collar is not cut under a helmet, in the editor and for Godot alike
        self.assertIn("!(w.piece === 'gorget' && u.piece === 'helmet')", PAGE)
        self.assertIn('not (p["kind"] == "gorget" and q["kind"] == "helmet")', (TOOL / "blender_layer_hide.py").read_text(encoding="utf-8"))

    def test_plates_press_the_cloth(self):
        # every kind of the harness whose plate presses the skin in presses the suit over that skin too (Blender, Godot)
        gd = (TOOL / "godot" / "sf3d_equip.gd").read_text(encoding="utf-8")
        pressing = set(re.findall(r'"(\w+)"', re.search(r"const PRESSING := \[(.*?)\]", gd, re.S).group(1)))
        blender = (TOOL / "blender_armour_gen.py").read_text(encoding="utf-8")
        for k in ("elbow", "poleyn", "codpiece"):
            self.assertIn(k, pressing)
            self.assertRegex(blender, rf'elif kind in \([^)]*"{k}"[^)]*\) and float\(mj\.get\("press_in"\)')
            self.assertRegex(PAGE, rf"const pressKind = .*'{k}'")

    def test_close_helmet(self):
        import armour_gen_ui as UI
        self.assertIn("knight_helm", UI.HELMETS)
        self.assertEqual(UI._HELMET_OWN["knight_helm"], ("visor_angle",))
        src = (TOOL / "helmets_extra.py").read_text(encoding="utf-8")
        self.assertIn('"knight_helm": knight_helm', src)
        self.assertIn('FITTED = ("knight_helm",)', src)
        self.assertRegex(PAGE, r"'close_helm', 'knight_helm'\]\.map")

    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_script_reads(self):
        r = subprocess.run(["node", "--check", str(TOOL / "armour_harness.js")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
