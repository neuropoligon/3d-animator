"""The whole sets of the armour editor: their styles (tool/armour_sets.js), the maker that puts one on and sends it to
Blender (tool/armour_set_maker.js), the texture drawn for all of it (armour_gen_ui.set_texture) and the shell's screen."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TOOL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOL))
JS = (TOOL / "armour_sets.js").read_text(encoding="utf-8")
MAKER = (TOOL / "armour_set_maker.js").read_text(encoding="utf-8")
PAGE = (TOOL / "armour_gen_editor.html").read_text(encoding="utf-8")
FRONT = TOOL / "web" / "front" / "src"
LANG = {k: json.loads((TOOL / "lang" / f"{k}.json").read_text(encoding="utf-8")) for k in ("ru", "en")}
NODE = shutil.which("node")


def tables():
    """SETS with their pieces, as the page has them."""
    head = JS[JS.index("const SETS = {"):JS.index("const setOn = ")]
    r = subprocess.run([NODE, "-e", head + "\nconsole.log(JSON.stringify(SETS))"], capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


class Sets(unittest.TestCase):
    @unittest.skipUnless(NODE, "no node")
    def test_same_sets_everywhere(self):
        import armour_gen_ui as UI
        sets = tables()
        self.assertEqual(set(sets) - {"knight"}, set(UI.SETS))
        for k, s in sets.items():
            self.assertGreaterEqual(len(s["pieces"]), 6, k)
            self.assertEqual(len(s["pieces"]), len(set(s["pieces"])), k)
            self.assertLessEqual(set(s["pieces"]), set(UI.PIECES), k)
            for lang, d in LANG.items():
                self.assertTrue(d.get("ag.style_" + k), f"{lang} {k}")
            if k != "knight":
                self.assertIn(s["look"]["material"], UI.PRESETS, k)
                self.assertIn(s["look"]["detail"], UI.PRESETS, k)

    @unittest.skipUnless(NODE, "no node")
    def test_mail_is_a_garment(self):
        # one shirt with its sleeves, a hood and leggings: no separate shoulders or bracers of mail
        p = tables()["mail"]["pieces"]
        self.assertLessEqual({"coif", "hauberk", "trousers"}, set(p))
        self.assertFalse({"pauldron", "bracer", "cuirass", "tassets", "helmet"} & set(p))

    @unittest.skipUnless(NODE, "no node")
    def test_scripts_read(self):
        for f in ("armour_sets.js", "armour_set_maker.js", "web/adapters/armour_editor.js"):
            r = subprocess.run([NODE, "--check", str(TOOL / f)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_page_has_them(self):
        src = (TOOL / "armour_gen_ui.py").read_text(encoding="utf-8")
        for mark in ("/*@@SETS@@*/", "/*@@SETMAKER@@*/"):
            self.assertEqual(PAGE.count(mark), 1)
            self.assertIn(mark, src)
        self.assertNotIn("console.log", JS + MAKER)

    def test_texts(self):
        # every key of the maker and of the shell's screen, in both languages
        need = set(re.findall(r"\{\{js:([\w.]+)\}\}", MAKER))
        screen = "".join((FRONT / "screens" / f).read_text(encoding="utf-8") for f in ("EquipSet.tsx", "EquipWorkspace.tsx", "EquipSteps.tsx"))
        need |= set(re.findall(r"'(web\.set_\w*[a-z0-9])'", screen))
        need |= {f"web.set_way_{w}_about" for w in ("draw", "lib", "paint")}
        need |= {"web.set_find_" + w for w in re.findall(r"'(\w+)'", re.search(r"const SEARCHES.*", screen).group(0))}
        need |= {f"ag.set_tex_{k}" for k in ("plate", "strap", "quilt", "done")}
        self.assertGreater(len(need), 50)
        for lang, d in LANG.items():
            self.assertEqual({k for k in need if not d.get(k)}, set(), lang)

    def test_commands_exist(self):
        # what the shell asks for is what the page offers, and the adapter lets nothing else through
        have = set(re.findall(r"(\w+): ", MAKER[MAKER.index("window.agKit = {"):]))
        asked = set(re.findall(r"cmd(?:<[^(]*>)?\('(\w+)'", (FRONT / "screens" / "useKit.ts").read_text(encoding="utf-8")))
        asked |= set(re.findall(r"kit\.cmd(?:<[^(]*>)?\('(\w+)'", (FRONT / "screens" / "EquipSet.tsx").read_text(encoding="utf-8")))
        self.assertLessEqual({"build", "make", "look", "show", "edit", "back", "texture", "paint", "lib", "libGet"}, asked)
        self.assertEqual(asked - have, set())
        self.assertIn("Object.hasOwn(window.agKit, d.cmd)", (TOOL / "web" / "adapters" / "armour_editor.js").read_text(encoding="utf-8"))

    @unittest.skipUnless(NODE, "no node")
    def test_cards_have_pictures(self):
        for k in tables():
            self.assertTrue((TOOL / "web" / "style_thumbs" / f"set_{k}.webp").is_file(), k)


class SetTexture(unittest.TestCase):
    def test_a_material_for_each_kind(self):
        import io
        from PIL import Image
        import armour_gen_ui as UI
        b = io.BytesIO(); Image.new("RGB", (64, 64), (90, 95, 100)).save(b, "PNG")
        asked = []

        def picture(cfg, model, prompt, images, folder):
            asked.append((model, prompt, images)); return b.getvalue(), None
        with tempfile.TemporaryDirectory(dir=str(UI._P.tmp_dir()) if hasattr(UI, "_P") else None) as d, mock.patch.object(UI, "_picture", picture):
            js = UI.set_texture({"export_dir": d, "work_dir": d}, {"kinds": ["plate", "quilt", "nonsense"], "want": "engraved", "mat": {"id": "steel", "label": "steel"}, "dir": d})
            self.assertTrue(js["ok"], js)
            self.assertEqual(set(js["materials"]), {"plate", "quilt"})
            for m in js["materials"].values():
                self.assertTrue(Path(m["color"]).is_file())
        self.assertEqual([a[0] for a in asked], ["codex", "codex"])
        self.assertIn("engraved", asked[0][1])
        self.assertIn("seamless", asked[0][1])

    def test_nothing_asked(self):
        import armour_gen_ui as UI
        self.assertFalse(UI.set_texture({"export_dir": ".", "work_dir": "."}, {"kinds": []})["ok"])


if __name__ == "__main__":
    unittest.main()
