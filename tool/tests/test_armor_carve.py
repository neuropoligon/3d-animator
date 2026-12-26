"""The ready model carved by a drawing (tool/armor_chat/cells.py, carve.py), without Blender and without an AI:
an oblong ball and a drawing of it with a dark gap across, a red plate and a wider chin.
Run: python tool/tests/test_armor_carve.py (about a minute)"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

TOOL = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(TOOL / "armor_chat"), str(TOOL)]
import carve  # noqa: E402
import cells  # noqa: E402
import pics  # noqa: E402


def ball(n, m):
    """x to the side, y up, z to the front, as in a GLB; closed"""
    a, b = np.meshgrid(np.arange(n) * 2 * np.pi / n, np.arange(1, m) * np.pi / m)
    v = np.stack([0.8 * np.sin(b) * np.sin(a), np.cos(b), np.sin(b) * np.cos(a)], -1).reshape(-1, 3)
    v = np.vstack([v, [[0, 1, 0], [0, -1, 0]]])
    f = []
    for r in range(m - 2):
        for c in range(n):
            p, q = r * n + c, r * n + (c + 1) % n
            f += [[p, p + n, q], [q, p + n, q + n]]
    top, low, last = len(v) - 2, len(v) - 1, (m - 2) * n
    f += [[top, c, (c + 1) % n] for c in range(n)] + [[low, last + (c + 1) % n, last + c] for c in range(n)]
    return v, np.array(f)


def drawing(half, red=True):
    """a grey piece on nothing: a dark gap across at y = 400, a red plate on both sides of the middle"""
    im = Image.new("RGBA", (2000, 2000), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([1000 - 2 * half, 100, 1000 + 2 * half, 1900], fill=(120, 122, 126, 255))
    mask = im.getchannel("A")
    d.rectangle([0, 790, 2000, 810], fill=(6, 6, 8, 255))
    if red:
        for x in (1120, 640):
            d.rectangle([x, 1120, x + 240, 1360], fill=(6, 6, 8, 255))
            d.rectangle([x + 14, 1134, x + 226, 1346], fill=(170, 40, 40, 255))
    im.putalpha(mask)
    return im.resize((1000, 1000), Image.LANCZOS)


class Carving(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        at = cls.at = Path(cls.tmp.name)
        v, f = ball(64, 40)
        np.savez(at / "base.npz", v=v, f=f)
        v, f = ball(160, 100)
        np.savez(at / "hull.npz", v=v[:, [0, 2, 1]] * [450, -450, 450], f=f)
        cls.refs = {"front": "ref_front.png", "left": "ref_left.png"}
        drawing(380).save(at / "ref_front.png")   # (20 units wider than the ball)
        drawing(450, red=False).save(at / "ref_left.png")
        for view, half in (("front", 360), ("left", 450)):
            drawing(half, False).save(at / f"first_view_{view}.png")
            drawing(half, False).save(at / f"view_{view}.png")
        (at / "session.json").write_text(json.dumps({"refs": cls.refs, "symmetric": True}))
        (at / "piece.json").write_text(json.dumps({"rigged": False}))
        cells.make(at, cls.refs, True)
        r = subprocess.run([sys.executable, str(TOOL / "armor_chat" / "carve.py"), str(at), "drawn_1"], capture_output=True, text=True)
        cls.said = r.stdout + r.stderr[-2000:]
        if "CARVED" not in r.stdout:
            raise AssertionError(cls.said)
        z = np.load(at / "drawn_1" / "drawn.npz")
        cls.v, cls.f, cls.w, cls.views = z["v"].astype(float), z["f"], z["w"], [str(q) for q in z["views"]]
        cls.n = carve.normals(cls.v, cls.f)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def front(self, x, y, r=5):
        """the front's points near a place of the picture"""
        p = np.stack([500 + self.v[:, 0], 500 - self.v[:, 2]], 1)
        return np.nonzero((np.abs(p - [x, y]).max(1) < r) & (self.v[:, 1] < 0))[0]

    def test_the_piece_stays_closed_and_even_on_both_sides(self):
        e = np.sort(np.concatenate([self.f[:, [0, 1]], self.f[:, [1, 2]], self.f[:, [2, 0]]]), 1)
        _, n = np.unique(e, axis=0, return_counts=True)
        self.assertTrue((n == 2).all(), f"{(n != 2).sum()} open or crowded edges")
        from scipy.spatial import cKDTree
        self.assertLess(cKDTree(self.v).query(self.v * [-1, 1, 1])[0].max(), 1e-3)

    def test_a_drawn_gap_is_cut_in(self):
        for x in (560, 640):
            gap = (-self.v[self.front(x, 400, 2.5), 1]).min()
            sides = [np.median(-self.v[self.front(x, y), 1]) for y in (386, 414)]
            self.assertGreater(sum(sides) / 2 - gap, 3, f"at x {x}")   # (the ball slopes there: against the middle of both sides)

    def test_the_middle_has_no_crease(self):
        for y in (300, 500, 700):
            l, r = self.n[self.front(488, y, 9)].mean(0), self.n[self.front(512, y, 9)].mean(0)
            turn = np.degrees(np.arccos(np.clip(l @ r / np.linalg.norm(l) / np.linalg.norm(r), -1, 1)))
            self.assertLess(turn, 9, f"at y {y}")

    def test_the_outline_is_the_drawing_s(self):
        at = np.abs(self.v[:, 2]) < 12
        self.assertAlmostEqual(np.abs(self.v[at, 0]).max(), 380, delta=8)   # (the ball itself is 360)

    def test_the_colours_come_from_the_view_that_sees_a_place(self):
        k = self.views.index("front")
        i = self.front(620, 620, 20)
        self.assertGreater(self.w[i, k].min(), 0.9)
        self.assertGreater(self.w[i, len(self.views)].min(), 0.9)   # (how sure)
        a = np.asarray(Image.open(self.at / "drawn_1" / "paint_front.png").convert("RGB"), float)[930, 930]
        self.assertGreater(a[0], 2.5 * a[1])
        near = self.w[i, len(self.views) + 1:len(self.views) + 4].mean(0)
        self.assertGreater(near[0], 3 * near[1])

    def test_nothing_is_torn(self):
        t = self.v[self.f]
        ln = np.linalg.norm(t - np.roll(t, 1, 1), axis=2).max(1)
        self.assertLess(ln.max(), 60)
        out = (self.n * self.v / [380 ** 2, 450 ** 2, 450 ** 2]).sum(1)   # (a point whose side looks inwards)
        self.assertLess((out < 0).mean(), 0.004)


def horned(half=360, down=0):
    """steel above, a ringed horn-coloured matt lower half"""
    im = Image.new("RGBA", (2000, 2000), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([1000 - 2 * half, 100, 1000 + 2 * half, 1900], fill=(96, 97, 99, 255))
    mask = im.getchannel("A")
    d.rectangle([0, 1000, 2000, 2000], fill=(186, 154, 126, 255))
    for y in (1000, 1160 + down, 1320 + down, 1480 + down):
        d.rectangle([0, y - 8, 2000, y + 8], fill=(20, 14, 10, 255))
    im.putalpha(mask)
    return im.resize((1000, 1000), Image.LANCZOS)


class Horn(unittest.TestCase):
    """a piece whose halves differ, partly of horn"""
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        at = Path(cls.tmp.name)
        v, f = ball(64, 40)
        uv = np.stack([np.arctan2(v[:, 0], v[:, 2]) / (2 * np.pi) % 1, (v[:, 1] + 1) / 2], 1)
        np.savez(at / "base.npz", v=v, f=f, uv=uv)
        Image.new("RGB", (64, 64), (150, 130, 110)).save(at / "color.png")
        Image.new("RGB", (64, 64), (255, 150, 5)).save(at / "metal.png")   # (hardly metal)
        v, f = ball(160, 100)
        np.savez(at / "hull.npz", v=v[:, [0, 2, 1]] * [450, -450, 450], f=f)
        refs = {"front": "ref_front.png"}
        for n in ("ref_front.png", "first_view_front.png", "view_front.png"):
            horned().save(at / n)
        cells.make(at, refs, False)
        pics.follow(at, refs, False, 12.0, 0.0, "outline.npz")
        cls.told = carve.make(at, refs, False, at / "drawn_1", 25.0)
        z = np.load(at / "drawn_1" / "drawn.npz")
        cls.v = z["v"].astype(float)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_both_halves_are_kept(self):
        self.assertLess(self.v[:, 0].min(), -330)
        self.assertGreater(self.v[:, 0].max(), 330)
        self.assertLess(self.told["off"], 0.02)

    def test_horn_keeps_its_roundness(self):
        v = self.v[(self.v[:, 2] < -20) & (self.v[:, 1] < -60)]
        far = (np.linalg.norm(v / [360, 450, 450], axis=1) - 1) * 420
        self.assertGreater(len(v), 500)
        self.assertLess(np.percentile(np.abs(far), 95), 7)   # (rings drawn on it, no flat plates with steps between)
        self.assertLess(np.abs(far).max(), 16)


    def test_rings_that_do_not_meet_give_way_to_the_piece_s_own(self):
        at, seen, was = Path(self.tmp.name), [], carve.quarrel

        def told(views, *a):
            bad = was(views, *a)
            seen.append((min(bad.values()), sum(int(w.own.sum()) for w in views.values())))
            raise InterruptedError
        carve.quarrel = told
        try:
            for down in (0, 80):   # (the side drawing's rings at the front's height, then between them)
                for n in ("ref_left.png", "first_view_left.png", "view_left.png"):
                    horned(450, down).save(at / n)
                refs = {"front": "ref_front.png", "left": "ref_left.png"}
                cells.make(at, refs, False)
                pics.follow(at, refs, False, 12.0, 0.0, "outline.npz")
                with self.assertRaises(InterruptedError):
                    carve.make(at, refs, False, at / "drawn_2", 25.0)
        finally:
            carve.quarrel = was
        (meet, kept), (apart, own) = seen
        self.assertGreater(meet, 0.5)
        self.assertEqual(kept, 0)
        self.assertLess(apart, 0.5)
        self.assertGreater(own, 1)


class Defect(unittest.TestCase):
    """a leaning piece with one crumpled side, while the drawing is the same on both"""
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        at = Path(cls.tmp.name)
        a = np.radians(1.5)
        lean = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])   # (about the front axis)

        def crumpled(n, m):
            v, f = ball(n, m)
            d = np.linalg.norm((v - [0.62, -0.3, 0.55]) / 0.3, axis=1)
            v = v * (1 - 0.09 * np.clip(1 - d, 0, 1) * (1 + np.sin(40 * v[:, 1])))[:, None]
            return v @ lean.T, f
        v, f = crumpled(64, 40)
        np.savez(at / "base.npz", v=v, f=f)
        v, f = crumpled(160, 100)
        np.savez(at / "hull.npz", v=v[:, [0, 2, 1]] * [450, -450, 450], f=f)
        cls.refs = {"front": "ref_front.png", "left": "ref_left.png"}
        for view, half in (("front", 360), ("left", 450)):
            for n in ("ref", "first_view", "view"):
                drawing(half, view == "front").save(at / f"{n}_{view}.png")
        cells.make(at, cls.refs, False)
        cls.said = carve.run(at, cls.refs, False, at / "drawn_1", False)
        z = np.load(at / "drawn_1" / "drawn.npz")
        cls.v, cls.w, cls.n = z["v"].astype(float) @ np.array([[lean[0, 0], 0, lean[0, 1]], [0, 1, 0], [lean[1, 0], 0, lean[1, 1]]]), z["w"], len(z["views"])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_even_half_serves_both(self):
        self.assertTrue(self.said.get("mirrored"))
        k = (np.abs(self.v[:, 2] + 135) < 60) & (self.v[:, 1] < -150)   # (round the crumpled place and its twin)
        r = np.linalg.norm(self.v[k] / [360, 450, 450], axis=1)
        for side in (self.v[k, 0] > 100, self.v[k, 0] < -100):
            self.assertGreater(np.percentile(r[side], 5), 0.93)

    def test_every_point_knows_its_place_on_the_drawing(self):
        at = self.w[:, self.n + 7:]
        self.assertEqual(at.shape[1], 3)
        self.assertGreaterEqual(at[:, 0].min(), 0)
        self.assertLess(np.percentile(np.abs(np.abs(self.v) - np.abs(at)), 95), 8)

    def test_a_badge_on_one_side_is_the_design(self):
        at = Path(self.tmp.name)
        im = Image.open(at / "ref_front.png").convert("RGBA")
        ImageDraw.Draw(im).ellipse([560, 200, 680, 320], fill=(240, 220, 60, 255))
        im.save(at / "badge.png")
        self.assertIsNotNone(carve.same_sides(at / "ref_front.png"))
        self.assertIsNone(carve.same_sides(at / "badge.png"))
        self.assertIsNone(carve.halves(at, {"front": "badge.png"}))


class FromAbove(unittest.TestCase):
    def test_which_pieces_have_an_outside_above(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            v, f = ball(64, 40)
            np.savez(Path(d) / "base.npz", v=v, f=f)
            self.assertTrue(carve.closed_above(d))
            np.savez(Path(d) / "base.npz", v=v, f=f[(v[f, 1] < 0.5).all(1)])   # (an open neck)
            self.assertFalse(carve.closed_above(d))

    def test_a_view_into_the_piece_is_told_from_its_outside(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            v, f = ball(64, 40)
            np.savez(Path(d) / "base.npz", v=v, f=f[(np.abs(v[f, 1]) < 0.6).all(1)])   # (a sleeve standing on its end)
            self.assertGreater(carve.hollow(d, "top"), 0.3)
            hole, solid = carve.inside(d, "top")   # (the opening itself, not the wall round it)
            y, x = np.nonzero(hole)
            r = np.hypot(x - 99.5, y - 99.5).max()
            self.assertLess(r, np.hypot(*(np.nonzero(solid)[k] - 99.5 for k in (1, 0))).max() - 2)
            self.assertTrue(hole[100, 100])
            for view in ("front", "left", "back", "right"):
                self.assertLess(carve.hollow(d, view), 0.05, view)
            np.savez(Path(d) / "base.npz", v=v, f=f[(v[f, 2] > -0.3).all(1)])   # (a knee cop: a bowl open behind)
            self.assertGreater(carve.hollow(d, "back"), 0.28)
            self.assertLess(carve.hollow(d, "front"), 0.05)

    def test_a_view_from_above_is_known_any_way_round(self):
        def shape(points):
            im = Image.new("RGBA", (1000, 1000), (0, 0, 0, 0))
            ImageDraw.Draw(im).polygon(points, fill=(150, 150, 154, 255))
            ImageDraw.Draw(im).ellipse([470, 760, 530, 820], fill=(200, 60, 60, 255))
            return im
        views = {"front": shape([(300, 100), (700, 100), (760, 500), (500, 900), (240, 500)]),
                 "top": shape([(350, 60), (650, 60), (620, 900), (500, 960), (380, 900)])}
        cut = pics.cut
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            try:
                def plain(im, box, mask, work, session=None):   # (without the neural cutter)
                    c = im.convert("RGB").crop(box).convert("RGBA")
                    c.putalpha(mask.crop(box).point(lambda q: 255 * (q > 127)))
                    return c, session
                pics.cut = plain
                for n, im in views.items():
                    im.save(Path(d) / f"view_{n}.png")
                for turn in (0, 90, 180, 270):
                    sheet = Image.new("RGB", (2000, 1000), (21, 25, 33))
                    for i, im in enumerate((views["front"], views["top"].rotate(turn))):
                        sheet.paste(im, (i * 1000, 0), im)
                    sheet.save(Path(d) / "sheet.png")
                    got = {g["view"]: g["file"] for g in pics.align(Path(d) / "sheet.png", d, "sheet")}
                    self.assertEqual(set(got), {"front", "top"}, f"turned by {turn}")
                    a = np.asarray(Image.open(Path(d) / got["top"]).convert("RGBA").resize((1000, 1000)), float)
                    self.assertGreater(a[790, 500, 0] - a[790, 500, 1], 60, f"turned by {turn}")   # (the red spot is at the front again)
            finally:
                pics.cut = cut


if __name__ == "__main__":
    unittest.main()
