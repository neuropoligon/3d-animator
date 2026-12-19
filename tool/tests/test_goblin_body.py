"""Integration test using the local archer and the 2026-12-03 pilot."""
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tool"))

import goblin_body as gb
import body_morph as bm
from goblin_reference import REFERENCES, creases, pairs, unsafe

SRC = ROOT / "export" / "character" / gb.BASE / f"{gb.BASE}_landmarks_rigged.glb"
REG = ROOT / "work/body_morph/reg_tool/reg.npz"


def own_faces(f):
    """the skin's faces without the patches over its slits: those are slivers given both ways (the same three
    vertices twice), in the constructor's copy and, since 2026-12-19, in the archer's own files"""
    _, inverse, count = np.unique(np.sort(f, axis=1), axis=0, return_inverse=True, return_counts=True)
    return f[count[inverse.reshape(-1)] == 1]


@unittest.skipUnless(SRC.exists() and REG.exists(), "Local archer and pilot required")
class GoblinBodyTest(unittest.TestCase):
    # //#GPT: both template sliders preserve the rig and avoid folds throughout interpolation.
    def test_references(self):
        refs = [(key, REG.parent.parent / folder / "reg.npz") for key, folder in REFERENCES.items()]
        if not all(path.exists() for _, path in refs):
            self.skipTest("Local donor registrations required")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"templates.glb"
            gb.build(SRC, REG, path, refs)
            g = bm.GLB(path)
        mesh = g.j["meshes"][bm.body_of(g)]
        self.assertEqual(mesh["extras"]["targetNames"][-5:], [*gb.KEYS, *REFERENCES])
        self.assertEqual(mesh["weights"][-5:], [0]*5)
        prim = mesh["primitives"][0]
        v = g.acc(prim["attributes"]["POSITION"]).astype(float)
        f = own_faces(g.acc(prim["indices"]).reshape(-1, 3))
        f = f[~bm.flipped(v, 0*v, f)]
        with np.load(REG) as reg:
            kept = reg["mask"][bm.cKDTree(reg["V"]).query(v)[1]] == 0
        # the head is kept; the hands and the feet are kept in length but take the donor's girth
        head = kept & (v[:, 1] > .8) & (abs(v[:, 0]) < .2)
        hands = kept & (abs(v[:, 0]) > .37)
        feet = kept & (v[:, 1] < .06)
        first, inv = bm.weld(v, 1e-6)
        welded = inv[f]
        welded = welded[(welded[:, 0] != welded[:, 1]) & (welded[:, 1] != welded[:, 2]) & (welded[:, 0] != welded[:, 2])]
        edges = pairs(welded)
        for target in prim["targets"][-2:]:
            d = g.acc(target["POSITION"]).astype(float)
            self.assertGreater(abs(d).max(), .01)
            self.assertFalse(d[head].any())
            self.assertGreater(np.linalg.norm(d[hands], axis=1).max(), .0005)
            self.assertGreater(abs(d[feet][:, 0]).max(), .002)
            self.assertLess(abs(d[feet & (v[:, 1] < .02)][:, 1]).max(), 1e-6)   # (the sole stays on the floor)
            self.assertFalse(unsafe(v, f, d).any())
            # no cliff by the wrists, the ankles and the neck, no spike: the morph makes no new sharp crease
            self.assertEqual(len(creases(v[first], welded, d[first], edges)), 0)

    # //#GPT: the skin's small slits are closed in the constructor's copy, the source's bytes kept.
    def test_slits(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"body.glb"
            gb.build(SRC, REG, path)
            g = bm.GLB(path)
        prim = g.j["meshes"][bm.body_of(g)]["primitives"][0]
        v = g.acc(prim["attributes"]["POSITION"]).astype(float)
        _, inv = bm.weld(v, 1e-6)
        f = inv[g.acc(prim["indices"]).reshape(-1, 3)]
        edges, count = np.unique(np.sort(np.r_[f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]], axis=1), axis=0, return_counts=True)
        loose = edges[count == 1]
        middle = v[np.unique(inv, return_index=True)[1]][loose].mean(1)
        # what is left open: the loincloth's edges, the eyes and the mouth's corners
        body = ~((middle[:, 1] > .86) & (middle[:, 2] > .02)) & ~((middle[:, 1] > .45) & (middle[:, 1] < .66))
        self.assertLess(body.sum(), 4)

    # //#GPT: exclude pre-existing degenerate faces and verify the exported float targets.
    def test_body(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"body.glb"
            gb.build(SRC, REG, path)
            g = bm.GLB(path)
        base = bm.GLB(SRC)
        self.assertEqual(g.bin[:len(base.bin)], base.bin)
        for key in ("nodes", "skins"):
            self.assertEqual(g.j[key], base.j[key])
        idx = bm.body_of(g)
        mesh = g.j["meshes"][idx]
        self.assertEqual(mesh["extras"]["targetNames"], base.j["meshes"][idx]["extras"]["targetNames"] + list(gb.KEYS))
        prim = mesh["primitives"][0]
        v = g.acc(prim["attributes"]["POSITION"]).astype(float)
        f = own_faces(g.acc(prim["indices"]).reshape(-1, 3))
        f = f[~bm.flipped(v, 0*v, f)]
        fields = [g.acc(t["POSITION"]).astype(float) for t in prim["targets"][-3:]]
        with np.load(REG) as reg:
            held = reg["mask"][bm.cKDTree(reg["V"]).query(v)[1]] == 0
        x, y, z = v.T
        facial = (y > .805) & (y < .919) & (abs(x) < .066) & (z > -.034)
        for i, d in enumerate(fields):
            self.assertGreater(abs(d).max(), .01)
            self.assertFalse(d[held & ~facial if i == 1 else held].any())
        full = fields[1]
        cheeks = (abs(x) > .029) & (abs(x) < .043) & (abs(y-.89) < .012) & (z > .015)
        self.assertGreater(np.median(np.sign(x[cheeks])*full[cheeks, 0]), .007)
        fold = (abs(x) < .012) & (abs(y-.846) < .008) & (abs(z-.021) < .009)
        self.assertGreater(full[fold, 2].max(), .011)
        self.assertLess(full[fold, 1].min(), -.008)
        jaw = g.acc(prim["targets"][mesh["extras"]["targetNames"].index("jawOpen")]["POSITION"]).astype(float)
        face = f[facial[f].any(axis=1)]
        for amount in np.linspace(0, 1, 11):
            pose = jaw*amount
            original = bm.flipped(v, pose, face)
            for weight in (.25, .5, .75, 1):
                self.assertFalse((bm.flipped(v, pose + weight*full, face) & ~original).any())
                self.assertFalse(bm.flipped(v + pose, weight*full, face).any())
        # The softened builds must reduce the local variation in abdominal normals.
        abdomen = (abs(v[:, 0]) < .043) & (v[:, 1] > .61) & (v[:, 1] < .73) & (v[:, 2] > .01)
        edges = f[abdomen[f].all(axis=1), :2]
        normals = g.acc(prim["attributes"]["NORMAL"])

        def variation(n):
            return np.linalg.norm(n[edges[:, 0]] - n[edges[:, 1]], axis=1).mean()

        for i, target in enumerate(prim["targets"][-3:-1]):
            delta = g.acc(target["NORMAL"])
            self.assertFalse(delta[held & ~facial if i == 1 else held].any())
            self.assertLess(variation(normals+delta), .75*variation(normals))
        for d in fields[:2]:
            for weight in np.linspace(0, 1, 5):
                for muscle in np.linspace(0, 1, 5):
                    self.assertFalse(bm.flipped(v, weight*d + muscle*fields[2], f).any())


if __name__ == "__main__":
    unittest.main()
