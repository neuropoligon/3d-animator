"""Everyday clothes of the armour editor: the cloth that falls to rest on the body (tool/cloth_settle.js), the sewn garments
(tool/armour_sewn.js), their finish from a villager's to a lord's (tool/cloth_decor.js, tool/cloth_art), and the rules the
preview and the game's cloth (tool/godot/sf3d_equip.gd) share."""
import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOL))
SETTLE, SEWN, DECOR = ((TOOL / f).read_text(encoding="utf-8") for f in ("cloth_settle.js", "armour_sewn.js", "cloth_decor.js"))
PAGE = (TOOL / "armour_gen_editor.html").read_text(encoding="utf-8")
GAME = (TOOL / "godot" / "sf3d_equip.gd").read_text(encoding="utf-8")
ART = json.loads((TOOL / "cloth_art" / "art.json").read_text(encoding="utf-8"))
LANG = {k: json.loads((TOOL / "lang" / f"{k}.json").read_text(encoding="utf-8")) for k in ("ru", "en")}

NODE = r"""
globalThis.window = undefined; const S = (require(process.argv[2]), globalThis.ClothSettle);
const out = {}, R = .15;
// a skirt: a tube held at its top round an upright post, sewn twice as wide at the hem
{ const nu = 48, nv = 24, H = .6, V = [], T = [];
  for (let i = 0; i <= nv; i++) for (let j = 0; j <= nu; j++) { const a = j / nu * 2 * Math.PI, r = R + .012 + .1 * i / nv; V.push(r * Math.sin(a), 1 - H * i / nv, r * Math.cos(a)); }
  const at = (i, j) => i * (nu + 1) + j; for (let i = 0; i < nv; i++) for (let j = 0; j < nu; j++) T.push([at(i, j), at(i + 1, j), at(i + 1, j + 1)], [at(i, j), at(i + 1, j + 1), at(i, j + 1)]);
  const post = (x, y, z, o) => { const d = Math.hypot(x, z) || 1e-9; o[0] = x / d * R; o[1] = y; o[2] = z / d * R; o[3] = x / d; o[4] = 0; o[5] = z / d; o[6] = d - R; return true; };
  const r = S.settle({ V, tris: T, nearest: post, gap: .004, held: (i) => (i <= nu ? 1 : 0), steps: 200 }), P = r.P; let inside = 0, held = 0, long = 0, hem = 0;
  for (let i = 0; i < r.points; i++) inside = Math.max(inside, R - Math.hypot(P[3 * i], P[3 * i + 2]));
  for (let j = 0; j <= nu; j++) { const k = r.id[j]; held = Math.max(held, Math.hypot(P[3 * k] - V[3 * j], P[3 * k + 1] - V[3 * j + 1], P[3 * k + 2] - V[3 * j + 2])); }
  for (let j = 0; j < nu; j++) { let l = 0; for (let i = 0; i < nv; i++) { const a = r.id[at(i, j)], b = r.id[at(i + 1, j)]; l += Math.hypot(P[3 * a] - P[3 * b], P[3 * a + 1] - P[3 * b + 1], P[3 * a + 2] - P[3 * b + 2]); } long = Math.max(long, l / Math.hypot(H, .1)); hem += P[3 * r.id[at(nv, j)] + 1] / nu; }
  let rs = []; for (let j = 0; j < nu; j++) { const k = r.id[at(nv, j)]; rs.push(Math.hypot(P[3 * k], P[3 * k + 2])); }
  out.skirt = { points: r.points, finite: P.every(Number.isFinite), inside, held, long, hem, mean: rs.reduce((a, b) => a + b) / nu, spread: Math.max(...rs) - Math.min(...rs) }; }
// a kerchief let fall on a ball
{ const n = 24, a = .5, V = [], T = []; for (let i = 0; i <= n; i++) for (let j = 0; j <= n; j++) V.push((i / n - .5) * a, R + .01, (j / n - .5) * a);
  const at = (i, j) => i * (n + 1) + j; for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) T.push([at(i, j), at(i, j + 1), at(i + 1, j + 1)], [at(i, j), at(i + 1, j + 1), at(i + 1, j)]);
  const ball = (x, y, z, o) => { const d = Math.hypot(x, y, z) || 1e-9; o[0] = x / d * R; o[1] = y / d * R; o[2] = z / d * R; o[3] = x / d; o[4] = y / d; o[5] = z / d; o[6] = d - R; return true; };
  const r = S.settle({ V, tris: T, nearest: ball, gap: .004, steps: 200 }), P = r.P; let inside = 0; for (let i = 0; i < r.points; i++) inside = Math.max(inside, R - Math.hypot(P[3 * i], P[3 * i + 1], P[3 * i + 2]));
  out.kerchief = { inside, top: P[3 * r.id[at(n / 2, n / 2)] + 1], corner: P[1], finite: P.every(Number.isFinite) }; }
console.log(JSON.stringify(out));
"""


def const(text, name):
    """The numbers of a const written in the page or in the game's script."""
    m = re.search(rf"\b{name}\b\s*(?::?=)\s*(\[[^\]]*\]|-?[\d.]+)", text)
    return [float(x) for x in re.findall(r"-?\d*\.?\d+", m.group(1))]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Falls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r = subprocess.run(["node", "-", str(TOOL / "cloth_settle.js")], input=NODE, capture_output=True, text=True, encoding="utf-8", timeout=120)
        assert r.returncode == 0, r.stderr[-1500:]
        cls.r = json.loads(r.stdout)

    def test_a_skirt_hangs(self):
        s = self.r["skirt"]
        self.assertEqual(s["points"], 48 * 25)   # (its seam's two sides are one)
        self.assertTrue(s["finite"])
        self.assertLess(s["inside"], .0005)
        self.assertLess(s["held"], 1e-6)
        self.assertLess(s["long"], 1.06)   # (it does not stretch under its own weight)
        self.assertGreater(s["hem"], .38)
        self.assertLess(s["mean"], .24)   # (cloth: the hem falls in from the cone it was cut to ..)
        self.assertGreater(s["spread"], .01)   # (.. in folds)

    def test_a_kerchief_lies_on_a_ball(self):
        k = self.r["kerchief"]
        self.assertTrue(k["finite"])
        self.assertLess(k["inside"], .0005)
        self.assertAlmostEqual(k["top"], .154, delta=.004)
        self.assertLess(k["corner"], .05)   # (its corners hang)


class Finish(unittest.TestCase):
    def test_scripts_are_in_the_page(self):
        ui = (TOOL / "armour_gen_ui.py").read_text(encoding="utf-8")
        for mark in ("CLOTH", "SEWN", "DECOR"):
            self.assertEqual(PAGE.count(f"/*@@{mark}@@*/"), 1)
            self.assertIn(f"/*@@{mark}@@*/", ui)

    def test_texts(self):
        for key in set(re.findall(r"\{\{js:([\w.]+)\}\}", DECOR + SEWN)):
            for k, d in LANG.items():
                self.assertTrue(d.get(key), f"{key} has no {k} text")

    def test_pictures(self):
        self.assertTrue(ART["borders"] and ART["cloths"])
        for name in [*ART["borders"], *ART["cloths"]]:
            for tail in ("", "_normal", "_rough"):
                self.assertTrue((TOOL / "cloth_art" / f"{name}{tail}.jpg").is_file(), name + tail)
            for k, d in LANG.items():
                self.assertTrue(d.get(f"ag.dcb_{name}") or d.get(f"ag.dcc_{name}"), f"{name} has no {k} name")

    def test_levels(self):
        body = re.search(r"const DECOR_LEVELS = \{\n(.*?)\n\};", DECOR, re.S).group(1)
        levels = re.findall(r"^  (\w+): \{(.*)\},$", body, re.M)
        self.assertEqual([k for k, _ in levels], ["village", "town", "merchant", "nobility"])
        for _, b in levels:
            for kind, group in (("dc_border", "borders"), ("dc_cloth", "cloths")):
                for v in re.findall(rf"{kind}: '(\w+)'", b):
                    self.assertIn(v, ART[group])
        colours = re.search(r"const DECOR_COLOURS = \{.*?\n\};", DECOR, re.S).group(0)
        for who in ("man", "woman", "trousers", "cloak"):
            line = re.search(rf"^  {who}: (.*)$", colours, re.M).group(1)
            self.assertEqual(re.findall(r"(\w+): \[", line), [k for k, _ in levels])

    def test_every_cut_is_known(self):
        import armour_gen_ui
        body = re.search(r"const SEWN = \{\n(.*?)\n\};", SEWN, re.S).group(1)
        cuts = set(re.findall(r"^  (\w+): \{", body, re.M)) - {"tabard"}
        self.assertTrue(cuts)
        self.assertEqual({f"tunic_{c}" for c in cuts} - set(armour_gen_ui.TUNICS), set())
        for c in cuts:
            for k, d in LANG.items():
                self.assertTrue(d.get(f"ag.style_tunic_{c}"), f"{c} has no {k} name")


class SameRules(unittest.TestCase):
    def test_the_game_and_the_preview(self):
        # what the preview shows is what the game does: a skirt carried by a raised thigh, sunk into the lap
        cloth = GAME[GAME.index("class Cloth"):]
        for page, game in (("CLOTH_CARRY", "CARRY"), ("CLOTH_SAG", "SAG"), ("CLOTH_LEG0", "LEG0"), ("CLOTH_ARM0", "ARM0"), ("CLOTH_FRICTION", "FRICTION")):
            self.assertEqual(const(PAGE, page), const(cloth, game), page)


if __name__ == "__main__":
    unittest.main()