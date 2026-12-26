"""A worn pair (bracers, boots, greaves) in the assistant: the left piece is worked on, the right one is made from it
(tool/armor_chat/pack.py: pair, twin); a raw Tripo file that only names material extensions is read.

    D:/conda/envs/sf3d/python.exe -X utf8 tool/tests/test_armor_pair.py"""
import io
import json
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

TOOL = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(TOOL / "armor_chat"), str(TOOL / "armor_finish"), str(TOOL / "armor_finish" / "_deps")]
import pack  # noqa: E402
from asset import Asset  # noqa: E402


def sleeve(n=24, m=10):
    """an uneven tube beside the body: its places, normals, unwrap, triangles"""
    a, h = np.meshgrid(np.linspace(0, 2 * np.pi, n), np.linspace(0, 1, m))
    r = 0.05 + 0.02 * h + 0.008 * np.cos(a)
    v = np.stack([0.3 + r * np.cos(a), 0.5 + 0.2 * h, r * np.sin(a)], -1).reshape(-1, 3)
    d = np.stack([np.cos(a), 0 * a, np.sin(a)], -1).reshape(-1, 3)
    i = np.arange((m - 1) * n).reshape(m - 1, n)[:, :-1].ravel()
    return v, d, np.stack([a / (2 * np.pi), h], -1).reshape(-1, 2), np.vstack([np.c_[i, i + n, i + 1], np.c_[i + 1, i + n, i + n + 1]])


def turned(v, deg, move):
    c, s = np.cos(np.radians(deg)), np.sin(np.radians(deg))
    m = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    return v @ m.T + move


def glb(path, meshes, rigged=True, **more):
    """meshes: [(v, n, uv, f, joint)]"""
    blob, views, acc = bytearray(), [], []

    def put(data, ctype=None, kind=None):
        blob.extend(b"\0" * (-len(blob) % 4))
        raw = data if ctype is None else data.tobytes()
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(raw)})
        blob.extend(raw)
        if ctype:
            acc.append({"bufferView": len(views) - 1, "componentType": ctype, "count": len(data), "type": kind})
        return len(acc if ctype else views) - 1

    made = []
    for v, n, uv, f, joint in meshes:
        at = {"POSITION": put(v.astype("<f4"), 5126, "VEC3"), "NORMAL": put(n.astype("<f4"), 5126, "VEC3"), "TEXCOORD_0": put(uv.astype("<f4"), 5126, "VEC2")}
        if rigged:
            j, w = np.zeros((len(v), 4), "<u2"), np.zeros((len(v), 4), "<f4")
            j[:, 0], w[:, 0] = joint, 1
            at.update(JOINTS_0=put(j, 5123, "VEC4"), WEIGHTS_0=put(w, 5126, "VEC4"))
        made.append({"primitives": [{"attributes": at, "indices": put(f.astype("<u4").ravel(), 5125, "SCALAR"), "material": 0}]})
    images = []
    for c in ((120, 120, 130), (255, 90, 255), (128, 128, 255)):
        b = io.BytesIO()
        Image.new("RGB", (64, 64), c).save(b, "PNG")
        images.append({"mimeType": "image/png", "bufferView": put(b.getvalue())})
    k = len(meshes)
    doc = {"asset": {"version": "2.0"}, "scene": 0, "meshes": made, "images": images, "textures": [{"source": i} for i in range(3)],
           "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicRoughnessTexture": {"index": 1}}, "normalTexture": {"index": 2}}]}
    if rigged:
        doc.update(scenes=[{"nodes": [k, *range(k)]}], nodes=[*[{"mesh": i, "skin": 0} for i in range(k)], {"children": [k + 1]}, {}],
                   skins=[{"joints": [k, k + 1], "inverseBindMatrices": put(np.tile(np.eye(4, dtype="<f4").ravel(), (2, 1)), 5126, "MAT4")}])
    else:
        doc.update(scenes=[{"nodes": list(range(k))}], nodes=[{"mesh": i} for i in range(k)])
    doc.update(accessors=acc, bufferViews=views, buffers=[{"byteLength": len(blob)}], **more)
    head = json.dumps(doc).encode()
    head += b" " * (-len(head) % 4)
    blob += b"\0" * (-len(blob) % 4)
    Path(path).write_bytes(struct.pack("<4s4I", b"glTF", 2, 28 + len(head) + len(blob), len(head), 0x4E4F534A) + head + struct.pack("<II", len(blob), 0x4E4942) + bytes(blob))


def worn(path, deg=4.0, move=(0.0, 0.01, -0.004), same=True):
    v, n, uv, f = sleeve()
    r = turned(v * pack.FLIP, deg, np.array(move))
    glb(path, [(r, turned(n * pack.FLIP, deg, 0), uv if same else uv * 0.5, f[:, ::-1], 1), (v, n, uv, f, 0)])   # (the right one first)
    return v, n, uv, f


class Pair(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d = Path(d.name)

    def run_pack(self, what):
        return subprocess.run([sys.executable, "-I", str(TOOL / "armor_chat" / "pack.py"), what, str(self.d)], capture_output=True, text=True)

    def test_the_left_piece_is_worked_on_and_the_right_one_follows_it(self):
        v, n, uv, f = worn(self.d / "source.glb")
        a = self.run_pack("prepare")
        self.assertEqual(a.returncode, 0, a.stderr[-500:])
        info = json.loads((self.d / "piece.json").read_text())
        self.assertEqual((info["pair"], info["triangles"]), (True, 2 * len(f)))
        z = np.load(self.d / "base.npz")
        np.testing.assert_allclose(z["v"], v, atol=1e-6)   # (one piece, the character's left)
        # the work: every place 6 mm further out
        np.savez(self.d / "mesh.npz", v=v + 0.006 * n, n=n, uv=uv, f=f)
        for k in ("color", "metal", "normal"):
            Image.open(self.d / (k + ".png")).save(self.d / f"new_{k}.png")
        Image.new("L", (64, 64), 255).save(self.d / "new_ao.png")
        a = self.run_pack("publish")
        self.assertEqual(a.returncode, 0, a.stderr[-500:])
        old, new = Asset(self.d / "source.glb"), Asset(self.d / "out" / "result.glb")
        for i in (0, 1):   # (each on the old one's place and bone, 6 mm out of it, its outside out)
            at, p, t, _ = new.parts[i]
            was, m = old.parts[i][1], old.arr(old.parts[i][0]["NORMAL"])
            np.testing.assert_allclose(p, was + 0.006 * m, atol=2e-5)
            self.assertEqual(set(new.arr(at["JOINTS_0"])[:, 0]), {1 - i})
            face = np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]])
            before = old.parts[i][2]
            side = np.cross(was[before[:, 1]] - was[before[:, 0]], was[before[:, 2]] - was[before[:, 0]])
            out = lambda c, q, g: np.sign((c * m[g].mean(1)).sum(1)).mean()
            self.assertEqual(out(face, p, t), out(side, was, before))
        stats = json.loads((self.d / "out" / "stats.json").read_text())
        self.assertEqual((stats["meshes"], stats["after"]), (2, 2 * len(f)))
        lines = (self.d / "out" / "edit.obj").read_text().splitlines()
        self.assertEqual((sum(x.startswith("v ") for x in lines), sum(x.startswith("f ") for x in lines)), (2 * len(v), 2 * len(f)))

    def test_two_different_worn_meshes_are_still_refused(self):
        worn(self.d / "source.glb", same=False)
        self.assertNotEqual(self.run_pack("prepare").returncode, 0)

    def test_material_extensions_that_are_only_named_do_not_matter(self):
        v, n, uv, f = sleeve()
        one = [(v, n, uv, f, 0)]
        glb(self.d / "a.glb", one, False, extensionsUsed=["KHR_materials_volume", "FB_ngon_encoding"])
        self.assertEqual(len(Asset(self.d / "a.glb").parts), 1)
        glb(self.d / "b.glb", one, False, extensionsUsed=["KHR_draco_mesh_compression"])
        glb(self.d / "c.glb", one, False, extensionsUsed=["KHR_materials_volume"], extensionsRequired=["KHR_materials_volume"])
        for name in ("b.glb", "c.glb"):
            with self.assertRaises(ValueError):
                Asset(self.d / name)


if __name__ == "__main__":
    unittest.main()
