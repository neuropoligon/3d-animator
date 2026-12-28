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
TEXTURE = (TOOL / "armour_texture.js").read_text(encoding="utf-8")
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
        for f in ("armour_sets.js", "armour_set_maker.js", "armour_texture.js", "web/adapters/armour_editor.js"):
            r = subprocess.run([NODE, "--check", str(TOOL / f)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_page_has_them(self):
        src = (TOOL / "armour_gen_ui.py").read_text(encoding="utf-8")
        for mark in ("/*@@SETS@@*/", "/*@@SETMAKER@@*/"):
            self.assertEqual(PAGE.count(mark), 1)
            self.assertIn(mark, src)
        self.assertNotIn("console.log", JS + MAKER + TEXTURE)
        self.assertIn("armour_texture.js", src)

    def test_texts(self):
        # every key of the maker and of the shell's screen, in both languages
        need = set(re.findall(r"\{\{js:([\w.]+)\}\}", MAKER + TEXTURE))
        screen = "".join((FRONT / "screens" / f).read_text(encoding="utf-8") for f in ("EquipSet.tsx", "EquipTexture.tsx", "EquipWorkspace.tsx", "EquipSteps.tsx"))
        need |= set(re.findall(r"'(web\.(?:set|tex)_\w*[a-z0-9])'", screen))
        need |= {f"web.set_way_{w}_about" for w in ("draw", "lib", "paint")}
        need |= {"web.set_find_" + w for w in re.findall(r"'(\w+)'", re.search(r"const SEARCHES.*", screen).group(0))}
        need |= {f"ag.set_tex_{k}" for k in ("plate", "strap", "quilt", "done")}
        self.assertGreater(len(need), 50)
        for lang, d in LANG.items():
            self.assertEqual({k for k in need if not d.get(k)}, set(), lang)

    def test_texture_step(self):
        # the menu item after the generation; every choice its screen makes a text's name of has that text
        nav = (FRONT / "nav.ts").read_text(encoding="utf-8")
        eq = nav[nav.index("{ id: 'catalog'"):]
        self.assertLess(eq.index("{ id: 'texture'"), eq.index("{ id: 'outfit'"))
        tex = (FRONT / "screens" / "EquipTexture.tsx").read_text(encoding="utf-8")
        kit = (FRONT / "screens" / "useKit.ts").read_text(encoding="utf-8")
        words = lambda src, name: re.findall(r"'(\w+)'", re.search(rf"const {name}\b[^=]*= \[([^\]]*)\]", src).group(1))
        need = {"web.tex_" + k for k in words(kit, "MARKS")} | {"ag.look_" + k for k in words(tex, "LOOKS") + words(tex, "EMB_LOOKS")}
        need |= {"web.tex_tab_" + k for k in ("look", "marks", "emblem", "ai")} | {"ag.dmg_" + k for k in ("claws", "scratch", "hole", "dent")}
        need |= {f"ag.paint_{k}_note" for k in ("brush", "damage", "part", "all", "erase")}
        need |= {"web.tex_at_" + k for k in ("chest", "back", "shoulders", "head", "arms", "legs", "shield")}
        self.assertGreater(len(need), 25)
        for lang, d in LANG.items():
            self.assertEqual({k for k in need if not d.get(k)}, set(), lang)
        for k in words(kit, "MARKS"):
            self.assertRegex(TEXTURE, rf"\b{k}\b")   # (and the editor lays each of them)
        self.assertIn('data-step="texture"', (TOOL / "web" / "adapters" / "armour_editor.css").read_text(encoding="utf-8"))

    @unittest.skipUnless(NODE, "no node")
    def test_nothing_left_is_no_change(self):
        # a material laid and taken off, marks wiped: the piece is as it was made, it is not made again for nothing
        page = (TOOL / "armour_gen_editor.html").read_text(encoding="utf-8")
        line = lambda src, head: next(x for x in src.splitlines() if x.startswith(head))
        code = "\n".join([line(page, "const sorted = "), line(TEXTURE, "const kitBare = "), line(TEXTURE, "const kitSig = ")]) + """
          const was = { material: 'steel', wear: .25, tint: '' }, s = kitSig(was);
          console.log(JSON.stringify([kitSig({ ...was, libmat: {}, paints: [], pinches: [], kit_wear: undefined, kit_emblem: null, lib_for: 'glove', made_look: { a: 1 } }) === s,
            kitSig({ ...was, libmat: { plate: { id: 'x' } } }) !== s, kitSig({ ...was, wear: 0 }) !== s, kitSig({ ...was, paints: [{ t: 'decal' }] }) !== s]));"""
        out = subprocess.run([NODE, "-e", code], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(out.stdout.strip(), "[true,true,true,true]", out.stderr[-600:])

    def test_commands_exist(self):
        # what the shell asks for is what the page offers, and the adapter lets nothing else through
        have = set(re.findall(r"(\w+): ", MAKER[MAKER.index("window.agKit = {"):])) | set(re.findall(r"(\w+): ", TEXTURE[TEXTURE.index("Object.assign(window.agKit"):]))
        kit = (FRONT / "screens" / "useKit.ts").read_text(encoding="utf-8")
        asked = set(re.findall(r"cmd(?:<[^(]*>)?\('(\w+)'", kit)) | set(re.findall(r"change\(\d+, '(\w+)'", kit))
        asked |= set(re.findall(r"kit\.cmd(?:<[^(]*>)?\('(\w+)'", (FRONT / "screens" / "EquipTexture.tsx").read_text(encoding="utf-8")))
        self.assertLessEqual({"build", "make", "look", "show", "edit", "back", "texture", "paint", "lib", "libGet", "open", "wear", "emblem", "one", "clean", "brush"}, asked)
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
