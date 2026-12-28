"""The skin a worn piece hides, looked at from outside (tool/skin_seen.py): a post for a body, a loose tube for a sleeve.
The skin by the tube's open ends comes back, the skin in the middle of it stays away; a deep press by an end is let out."""
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

TOOL = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(TOOL), str(TOOL / "web")]
import skin_seen as SS  # noqa: E402

BONES = [("Hips", 0.9), ("Spine", 1.1), ("Head", 1.55)]


def tube(r, y0, y1, step=.0125, n=48, caps=False):
    """rings of a round tube, outward: (points, triangles)"""
    ys, a = np.linspace(y0, y1, round((y1 - y0) / step) + 1), np.arange(n) * 2 * np.pi / n
    V = np.array([[r * np.sin(t), y, r * np.cos(t)] for y in ys for t in a])
    q = lambda i, j: i * n + j % n  # noqa: E731
    F = [f for i in range(len(ys) - 1) for j in range(n) for f in ((q(i, j), q(i, j + 1), q(i + 1, j + 1)), (q(i, j), q(i + 1, j + 1), q(i + 1, j)))]
    if caps:
        k = len(V)
        V = np.vstack([V, [[0, y0, 0], [0, y1, 0]]])
        F += [(k, q(0, j + 1), q(0, j)) for j in range(n)] + [(k + 1, q(len(ys) - 1, j), q(len(ys) - 1, j + 1)) for j in range(n)]
    return V, np.array(F)


def glb(path, V, F):
    """one skinned mesh on BONES, each point on the bone below it"""
    J = np.zeros((len(V), 4), np.uint8)
    J[:, 0] = np.clip(np.searchsorted([y for _, y in BONES], V[:, 1]) - 1, 0, len(BONES) - 1)
    W = np.zeros((len(V), 4), np.float32)
    W[:, 0] = 1
    ibm = np.tile(np.eye(4, dtype=np.float32), (len(BONES), 1, 1))
    ibm[:, 3, 1] = [-y for _, y in BONES]   # (a column-major matrix: its move in the last row)
    data = [V.astype(np.float32), J, W, F.astype(np.uint32).ravel(), ibm]
    views, blob = [], b""
    for d in data:
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": d.nbytes})
        blob += d.tobytes() + b"\0" * (-d.nbytes % 4)
    acc = [{"bufferView": 0, "componentType": 5126, "count": len(V), "type": "VEC3", "min": V.min(0).tolist(), "max": V.max(0).tolist()},
           {"bufferView": 1, "componentType": 5121, "count": len(V), "type": "VEC4"},
           {"bufferView": 2, "componentType": 5126, "count": len(V), "type": "VEC4"},
           {"bufferView": 3, "componentType": 5125, "count": F.size, "type": "SCALAR"},
           {"bufferView": 4, "componentType": 5126, "count": len(BONES), "type": "MAT4"}]
    nodes, y = [], 0
    for i, (n, h) in enumerate(BONES):
        nodes.append({"name": n, "translation": [0, h - y, 0], **({"children": [i + 1]} if i + 1 < len(BONES) else {})})
        y = h
    nodes.append({"name": "Body", "mesh": 0, "skin": 0})
    J = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0, len(BONES)]}], "nodes": nodes, "buffers": [{"byteLength": len(blob)}],
         "bufferViews": views, "accessors": acc, "skins": [{"joints": list(range(len(BONES))), "inverseBindMatrices": 4}],
         "meshes": [{"name": "Body", "primitives": [{"attributes": {"POSITION": 0, "JOINTS_0": 1, "WEIGHTS_0": 2}, "indices": 3}]}]}
    t = json.dumps(J).encode()
    t += b" " * (-len(t) % 4)
    Path(path).write_bytes(struct.pack("<4sIIII", b"glTF", 2, 28 + len(t) + len(blob), len(t), 0x4E4F534A) + t + struct.pack("<II", len(blob), 0x004E4942) + blob)


class Seen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        cls.body, cls.sleeve = d / "body.glb", d / "sleeve.glb"
        V, F = tube(.15, 0, 1.75, caps=True)
        glb(cls.body, V, F)
        glb(cls.sleeve, *tube(.18, .5, 1.3))   # (3 cm off the skin all round, open at both ends)
        cls.V = np.unique(np.round(V * 1000).astype(int), axis=0)
        cls.under = cls.V[(cls.V[:, 1] >= 495) & (cls.V[:, 1] <= 1305)]
        cls.C = SS.Character(cls.body)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_open_ends_get_their_skin_back(self):
        new, rep = SS.fix(self.C, self.sleeve, self.under.tolist(), ("rest",))
        hid = np.array([e for e in new if len(e) == 3])
        self.assertTrue(rep["shown"] > 0)
        self.assertGreater(hid[:, 1].min(), 520)   # (by the lower end: back)
        self.assertLess(hid[:, 1].max(), 1280)
        self.assertTrue(((hid[:, 1] > 850) & (hid[:, 1] < 950)).any())   # (the middle: nobody sees it)
        self.assertTrue({len(e) for e in new} <= {3, 6})
        gone = SS.measure(self.C, [(self.sleeve, self.under.tolist())], ("rest",))
        back = SS.measure(self.C, [(self.sleeve, new)], ("rest",))
        hole = lambda m: sum(p.get("hole", 0) for p in (m.values() if isinstance(m, dict) else m) if isinstance(p, dict))  # noqa: E731
        self.assertGreater(hole(gone), 20 * max(1, hole(back)))

    def test_deep_press_by_the_end_is_let_out(self):
        P = self.under / 1000
        way = -P * [1, 0, 1] / np.linalg.norm(P * [1, 0, 1], axis=1).clip(1e-9)[:, None]
        new, rep = SS.fix(self.C, self.sleeve, [[*k.tolist(), *(40 * w).tolist()] for k, w in zip(self.under, way)], ("rest",))
        self.assertGreater(rep["eased"], 0)
        deep = {tuple(e[:3]): float(np.linalg.norm(e[3:])) for e in new if len(e) == 6}
        ends = [deep.get(tuple(k), 0) for k in self.under.tolist() if k[1] in (500, 1300) and k[0] ** 2 + k[2] ** 2 > 100 ** 2]
        self.assertLess(max(ends), 10)
        self.assertGreater(max(deep.values()), 30)   # (deep inside it stays pressed)

    def test_nothing_hidden_nothing_done(self):
        self.assertEqual(SS.fix(self.C, self.sleeve, [])[0], [])

    def test_for_the_app(self):
        d = Path(self.tmp.name)
        m, out = d / "m.json", d / "out.json"
        m.write_text(json.dumps(self.under.tolist()), encoding="utf-8")
        rep = SS.apply(self.body, self.sleeve, m, out)   # (a process of its own: its report must go through json)
        self.assertTrue(rep and rep["shown"] > 0)
        self.assertLess(len([e for e in json.loads(out.read_text(encoding="utf-8")) if len(e) == 3]), len(self.under))
        was = m.read_bytes()
        self.assertIsNone(SS.apply(d / "none.glb", self.sleeve, m))
        self.assertEqual(m.read_bytes(), was)   # (did not work out: as it was)
        self.assertIsNone(SS.apply(self.body, self.sleeve, m, kind="hair"))
        self.assertIsNone(SS.apply(self.body, self.sleeve, d / "no.json"))


class Wired(unittest.TestCase):
    def test_every_way_a_piece_is_made(self):
        src = {f: (TOOL / f).read_text(encoding="utf-8") for f in ("armour_gen_ui.py", "landmarks.py", "knife.py", "web/equip.py")}
        for f in ("armour_gen_ui.py", "landmarks.py", "knife.py"):
            self.assertIn("skin_seen.apply(", src[f], f)
        self.assertIn('if not (hang or job["replace"] or job["replace_own"] or job["head_hide"])', src["landmarks.py"])
        self.assertIn("skin_seen.refresh(", src["web/equip.py"])

    def test_taken_away_on_purpose(self):
        self.assertTrue(SS.on_purpose({"state": {"replace": True}}) and SS.on_purpose({"state": {"headHide": True}}))
        self.assertTrue(SS.on_purpose({"knife": {"twin": "x", "kind": "glove"}}))
        self.assertFalse(SS.on_purpose({}) or SS.on_purpose({"state": {"replace": False}, "knife": {"twin": None, "kind": "glove"}}))

    def test_texts(self):
        for lang in ("ru", "en"):
            t = json.loads((TOOL / "lang" / f"{lang}.json").read_text(encoding="utf-8-sig"))
            for k in ("fix", "hint", "running", "now", "done", "none", "left", "failed"):
                self.assertTrue(t.get("web.skin_" + k), (lang, k))


if __name__ == "__main__":
    unittest.main()