"""«Improve» → «Draw a reference» (model_sample): the drawing cut and laid over the photographs, the user's own work put
aside and brought back, the new colour in the ready skeleton. No AI and no Blender: the drawing is made here."""
import io
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_improve as MI  # noqa: E402
import model_sample as MS  # noqa: E402


def glb(path, V, F, UV, mats, prims):
    """a GLB: prims [(first face, last face, material)], mats [(name, RGB picture or None)]"""
    bins, views, acc, images, textures, materials = b"", [], [], [], [], []

    def add(data):
        nonlocal bins
        bins += b"\0" * (-len(bins) % 4)
        views.append({"buffer": 0, "byteOffset": len(bins), "byteLength": len(data)})
        bins += data
        return len(views) - 1

    def attr(a, comp, typ):
        acc.append({"bufferView": add(a.tobytes()), "componentType": comp, "count": len(a) if typ != "SCALAR" else a.size, "type": typ,
                    **({"min": a.min(0).tolist(), "max": a.max(0).tolist()} if typ == "VEC3" else {})})
        return len(acc) - 1

    for name, pic in mats:
        m = {"name": name, "pbrMetallicRoughness": {"baseColorFactor": [0.5, 0.4, 0.2, 1]}}
        if pic is not None:
            b = io.BytesIO()
            Image.fromarray(pic).save(b, "PNG")
            images.append({"bufferView": add(b.getvalue()), "mimeType": "image/png"})
            textures.append({"source": len(images) - 1})
            m["pbrMetallicRoughness"] = {"baseColorTexture": {"index": len(textures) - 1}}
        materials.append(m)
    p, u = attr(V.astype(np.float32), 5126, "VEC3"), attr(UV.astype(np.float32), 5126, "VEC2")
    out = [{"attributes": {"POSITION": p, "TEXCOORD_0": u}, "indices": attr(F[a:b].astype(np.uint32).reshape(-1), 5125, "SCALAR"), "material": m}
           for a, b, m in prims]
    j = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}], "meshes": [{"primitives": out}],
         "materials": materials, "textures": textures, "images": images, "accessors": acc, "bufferViews": views, "buffers": [{"byteLength": len(bins)}]}
    js = json.dumps(j).encode()
    js += b" " * (-len(js) % 4)
    bins += b"\0" * (-len(bins) % 4)
    body = struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(bins), 0x004E4942) + bins
    Path(path).write_bytes(struct.pack("<III", 0x46546C67, 2, 12 + len(body)) + body)
    return path


def sheet_mesh(n=24):
    """a standing slab 1 x 1: its front on the left half of the picture, its back on the right one"""
    g = np.linspace(0, 1, n)
    V, UV, F = [], [], []
    for k, (z, u0) in enumerate(((0.05, 0.02), (-0.05, 0.52))):
        for y in g:
            for x in g:
                V.append([x - 0.5, y, z])
                UV.append([u0 + 0.46 * x, 0.02 + 0.96 * (1 - y)])
        for i in range(n - 1):
            for q in range(n - 1):
                a = k * n * n + i * n + q
                f = [[a, a + 1, a + n + 1], [a, a + n + 1, a + n]]
                F += f if k == 0 else [t[::-1] for t in f]
    return np.array(V, float), np.array(F), np.array(UV, float)


def figure(size=MS.SIZE, dx=0):
    """a photograph: a tall figure with dark marks on it, and nothing round it"""
    y, x = np.mgrid[:size, :size]
    a = (np.abs(x - 700) < 300) & (np.abs(y - 700) < 560)
    rgb = np.full((size, size, 3), 150.0)
    for cx, cy, r in ((600, 400, 34), (800, 400, 34), (700, 600, 46), (560, 900, 40), (840, 1000, 40)):
        rgb[(x - cx - dx) ** 2 + (y - cy) ** 2 < r * r] = 40
    return np.dstack([rgb, a * 255]).astype(np.uint8)


class Drawing(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())

    def drawn(self, views, make, bg=(206, 210, 214), size=1254):
        """a painter's answer: every view a little off its place and size"""
        n = MS.columns(views)
        o = Image.new("RGB", (size, round(size * 2 / n)), bg)
        w = size // n
        for i, v in enumerate(views):
            im = Image.fromarray(make(v), "RGBA").resize((round(w * 0.96), round(w * 0.98)), Image.LANCZOS)
            o.paste(im, (i % n * w + 14, i // n * w + 4), im)
        o.save(self.d / "drawn.png")
        return self.d / "drawn.png"

    def test_views_land_on_their_photographs(self):
        shots = {v: Image.fromarray(figure(), "RGBA") for v in MS.SIDES}
        got = MS.lay(self.drawn(MS.SIDES, lambda v: figure()), MS.SIDES, shots)
        self.assertEqual(set(got), set(MS.SIDES))
        for im, fit in got.values():
            self.assertGreater(fit, 0.97)
            a = np.asarray(im).astype(int)
            self.assertLess(a[400, 600, :3].mean(), 70)     # (the marks are where the photograph has them)
            self.assertGreater(a[400, 700, :3].mean(), 120)
            self.assertEqual(a[50, 50, 3], 0)

    def test_feature_set_off_comes_back(self):
        shot = figure()
        off = figure(dx=16)
        col, _ = MS.settle(off[..., :3].astype(np.float32), off[..., 3] / 255.0, shot)
        dark = lambda q: np.nonzero(q[360:440, 540:680, 0] < 90)[1].mean() + 540   # noqa: E731
        self.assertGreater(dark(off), 613)
        self.assertLess(abs(dark(col) - 600), 5)

    def test_other_shape_is_left_out(self):
        shots = {v: Image.fromarray(figure(), "RGBA") for v in MS.SIDES}

        def make(v):
            a = figure()
            if v == "top":   # (a view from above drawn as something round)
                y, x = np.mgrid[:MS.SIZE, :MS.SIZE]
                a[..., 3] = ((x - 700) ** 2 + (y - 700) ** 2 < 300 ** 2) * 255
            return a
        self.assertEqual(set(MS.lay(self.drawn(MS.SIDES, make), MS.SIDES, shots)), {"front", "left", "back"})

    def test_picture_without_a_flat_background_is_refused(self):
        Image.fromarray(np.random.default_rng(1).integers(0, 255, (600, 600, 3), np.uint8)).save(self.d / "noise.png")
        self.assertEqual(MS.lay(self.d / "noise.png", MS.SIDES, {v: Image.fromarray(figure(), "RGBA") for v in MS.SIDES}), {})

    def test_a_beast_has_no_head_apart(self):
        def body(front):
            """a trunk with a head's profile above y .8: front(y) -> how far the face reaches forward at that height"""
            y = np.repeat(np.linspace(0, 1, 101), 2)
            z = np.where(np.arange(len(y)) % 2, [front(v) if v > 0.8 else 0.05 for v in y], -0.1)
            return np.stack([np.zeros_like(y), y, z], 1)

        def ask(V):
            return MS.beast(V, V[V[:, 1] > 0.8], np.array([0, 0.9, 0]), 0.1, 0.8)
        man = body(lambda y: 0.02 if y < 0.84 else 0.1)      # (the neck stands behind the chin)
        self.assertFalse(ask(man))
        self.assertTrue(ask(body(lambda y: 0.1)))            # (the cut goes through the muzzle)
        self.assertTrue(ask(np.concatenate([man, [[0, 0.4, -1.0]]])))   # (four paws: longer than tall)

    def test_words_number_the_pictures(self):
        w = MS.words(MS.HEADS, True, "", "make the eyes green", again=True, theirs=True)
        self.assertIn("The third one is the whole character", w)
        self.assertIn("picture number 4 is the character's concept art", w)
        self.assertIn("picture number 5 is your drawing of this sheet from before", w)
        self.assertIn("make the eyes green", w)
        self.assertIn(MS.BRIEF, w)
        self.assertIn("picture number 2 is the character's concept art", MS.words(MS.SIDES, theirs=True))
        self.assertNotIn(MS.BRIEF, MS.words(MS.SIDES, brief="an old orc"))


class Colour(unittest.TestCase):
    """the model's new colour in the file with its skeleton"""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.V, self.F, self.UV = sheet_mesh()
        self.was = np.full((512, 512, 3), (150, 130, 80), np.uint8)
        self.was[::8] = (140, 120, 72)
        self.now = np.full((512, 512, 3), (170, 90, 80), np.uint8)
        self.now[:, ::8] = (150, 74, 66)
        self.old = glb(self.d / "old.glb", self.V, self.F, self.UV, [("body", self.was)], [(0, len(self.F), 0)])
        self.new = glb(self.d / "new.glb", self.V, self.F, self.UV, [("body", self.now)], [(0, len(self.F), 0)])

    def rig(self, pic, V=None, UV=None):
        return glb(self.d / "rig.glb", self.V if V is None else V, self.F, self.UV if UV is None else UV,
                   [("eye", np.full((64, 64, 3), 200, np.uint8)), ("body", pic)], [(0, 2, 0), (2, len(self.F), 1)])

    def pics(self, path):
        return {m["name"]: m["baseColorTexture"][1].astype(int) for m in MS.images_of(path)}

    def test_new_colour_with_the_builders_paint_kept(self):
        painted = self.was.copy()
        painted[200:240, 60:140] = (60, 40, 30)
        rig = self.rig(painted)
        self.assertTrue(MS.recolour(rig, MS.change_of(self.old, self.new), self.d / "out.glb"))
        got = self.pics(self.d / "out.glb")
        self.assertLess(np.abs(got["body"][300:480, 40:200] - self.now[300:480, 40:200]).max(), 4)   # (the drawing itself, sharp)
        band = got["body"][215:225, 80:120].mean((0, 1))
        self.assertLess(band.mean(), 75)                  # (still the dark paint)
        self.assertGreater(band[0] - band[1], 35)         # (redder with the skin round it)
        self.assertTrue((got["eye"] == 200).all())

    def test_a_part_unwrapped_elsewhere_keeps_its_picture(self):
        """fingers cut anew since: the same body, one piece of it from another place of the model"""
        V = self.V.copy()
        piece = self.V[:, 1] > 0.75
        V[piece, 1] += 0.4   # (these texels show a place the model has nowhere: its picture there is another thing's)
        rig = self.rig(self.was, V=V)
        self.assertTrue(MS.recolour(rig, MS.change_of(self.old, self.new), self.d / "out.glb"))
        got = self.pics(self.d / "out.glb")["body"]
        self.assertLess(np.abs(got[300:480, 40:200] - self.now[300:480, 40:200]).max(), 4)
        top = got[20:70, 40:200]
        self.assertGreater(np.ptp(top[:, 5], 0).max(), 6)       # (its own stripes, across)
        self.assertLess(np.ptp(top[4], 0).max(), 6)             # (not the drawing's, along)
        self.assertGreater(top[..., 0].mean() - top[..., 1].mean(), 50)   # (in the new tone)

    def test_another_body_is_left_alone(self):
        other = np.random.default_rng(2).integers(0, 255, (512, 512, 3), np.uint8)
        self.assertFalse(MS.recolour(self.rig(other), MS.change_of(self.old, self.new), self.d / "out.glb"))
        self.assertFalse(MS.recolour(self.rig(self.was, V=self.V[::-1] + 3), MS.change_of(self.old, self.new), self.d / "out.glb"))
        self.assertFalse((self.d / "out.glb").exists())
        V = self.V.copy()
        V[:, 0] *= 1.3
        self.assertIsNone(MS.change_of(self.old, glb(self.d / "wide.glb", V, self.F, self.UV, [("body", self.now)], [(0, len(self.F), 0)])))


class Yes(unittest.TestCase):
    """accept and drop, the projection itself replaced by a swapped picture"""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.dir = self.d / "export" / "gob"
        self.dir.mkdir(parents=True)
        self.cfg = {"work_dir": str(self.d / "work")}
        V, F, UV = sheet_mesh()
        self.was = np.full((256, 256, 3), (150, 130, 80), np.uint8)
        self.mesh = lambda p, c: glb(p, V, F, UV, [("body", c)], [(0, len(F), 0)])
        self.mesh(self.dir / "gob.glb", self.was)
        self.rig = glb(self.dir / "gob_landmarks_rigged.glb", V, F, UV, [("eye", self.was[:8, :8]), ("body", self.was)], [(0, 2, 0), (2, len(F), 1)])
        (self.dir / "gob.json").write_text('{"category": "character"}', encoding="utf-8")
        self.base = MI.improve_dir(self.cfg, "character", "gob")
        pic = self.d / "mine.png"
        Image.fromarray(self.was).save(pic)
        s = MS.folder(self.cfg, "character", "gob")
        for v in ("front", "left", "head_front"):
            Image.fromarray(figure(), "RGBA").save(s / f"1_{v}.png")
        cam = [1000.0, 700.0, 1200.0]
        view = lambda v: {"file": f"1_{v}.png", "fit": 0.95, "cam": cam}   # noqa: E731
        self.item = {"n": 1, "when": "now", "by": "codex", "body": {"file": "1_body.png", "shots": "1_body_shots.png", "missing": ["back", "top"],
                                                                    "views": {v: view(v) for v in ("front", "left")}},
                     "head": {"file": "1_head.png", "shots": "1_head_shots.png", "missing": [], "views": {"head_front": view("head_front")}},
                     "head_frame": {"c": [0, 0.8, 0], "size": 0.3}}
        self.state = {"pictures": {"front": {"path": str(pic), "kind": "upload"}}, "pins": {"front": [[1, 2, 3, 4]]}, "cams": {}, "codex": {},
                      "options": {"sharp": 6}, "brush3d": [{"x": 1}], "sample": {"items": [self.item]}}
        MI.save_state(self.base, self.state)
        self.asked = []

    def laid(self, cat, stem, cfg, d, opts, log=None):
        self.asked.append(opts)
        self.at_run = MI.load_state(self.base)
        self.mesh(Path(d) / f"{stem}.glb", np.full((256, 256, 3), (170, 90, 80), np.uint8))
        return {"seconds": {"total": 1}, "steps": ["project"]}

    def accept(self, **k):
        with mock.patch.object(MI, "run", self.laid), mock.patch.object(MI, "head_picture", lambda d, b, v, src, cam: Path(src)):
            return MS.accept("character", "gob", self.cfg, self.dir, 1, **k)

    def test_yes_and_back(self):
        import face_edits as FE
        edits = FE.paths(self.rig)[0]
        e = {"version": 1, "keys": {}}
        FE._mark(e, self.rig)
        edits.write_text(json.dumps(e), encoding="utf-8")
        before = {p.name: p.read_bytes() for p in self.dir.glob("*.glb")}
        r = self.accept()
        self.assertEqual((r["rigs"], r["rigs_left"]), (["gob_landmarks_rigged.glb"], []))
        self.assertEqual({v: x["kind"] for v, x in self.at_run["pictures"].items()}, {"front": "sample", "left": "sample", "head_front": "sample"})
        self.assertFalse(self.at_run["pins"] or self.at_run.get("brush3d"))
        self.assertTrue(self.asked[0]["project"] and self.asked[0]["mirror"])
        self.assertEqual((self.asked[0]["sym"], self.asked[0]["relief"], self.asked[0]["uv"]), ("off", False, False))
        self.assertGreater(np.ptp(MS.images_of(self.rig)[1]["baseColorTexture"][1][128, 60]), 60)
        self.assertEqual(FE._applied(FE.load(self.rig), self.rig), FE._sig(self.rig))   # (the face's edits still know their file)
        self.assertTrue(MS.view(self.cfg, "character", "gob")["can_drop"])
        self.accept()                                     # (once more: on the same model, the first copies kept)
        self.assertEqual((self.base / "before.glb").read_bytes(), before["gob.glb"])
        self.assertTrue(MS.drop("character", "gob", self.cfg, self.dir)["ok"])
        self.assertEqual({p.name: p.read_bytes() for p in self.dir.glob("*.glb")}, before)
        st = MI.load_state(self.base)
        for k in ("pictures", "pins", "options", "brush3d"):
            self.assertEqual(st[k], self.state[k])
        self.assertEqual(FE._applied(FE.load(self.rig), self.rig), FE._sig(self.rig))
        self.assertFalse(MS.drop("character", "gob", self.cfg, self.dir)["ok"])

    def test_skeleton_built_again_since_is_not_touched(self):
        self.accept()
        self.rig.write_bytes(self.rig.read_bytes() + b"\0\0\0\0")
        mine = self.rig.read_bytes()
        r = MS.drop("character", "gob", self.cfg, self.dir)
        self.assertEqual((r["rigs"], r["rigs_left"]), ([], ["gob_landmarks_rigged.glb"]))
        self.assertEqual(self.rig.read_bytes(), mine)

    def test_skeleton_waiting_for_a_rebuild_is_left(self):
        old = self.rig.read_bytes()
        r = self.accept(rig_old=True)
        self.assertEqual((r["rigs"], r["rigs_left"]), ([], ["gob_landmarks_rigged.glb"]))
        self.assertEqual(self.rig.read_bytes(), old)


if __name__ == "__main__":
    unittest.main()
