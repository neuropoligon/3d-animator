"""Checks of glb_fix.fix_unweighted (points of a skinned model that follow no bone) that need no model:
run  python tool/tests/check_unweighted.py
The failure it guards: Tripo's rig left one fingertip without weights, a Blender export put it on «neutral_bone», and
in every pose a needle ran from the hand to where the point stood at rest
(docs/Solve problems/2026-12-19_clean-body-from-tripo)."""
import json
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import glb_fix as G

fails = []


def check(name, ok, note=""):
    print(("ok   " if ok else "FAIL ") + name + (f"  ({note})" if note else ""))
    if not ok:
        fails.append(name)


def glb(path, pos, tri, joints, weights, names, jtype=np.uint8, wtype=np.float32, stride=False):
    """a one-mesh skinned GLB; stride: JOINTS_0 and WEIGHTS_0 interleaved in one buffer view"""
    pos, tri = np.asarray(pos, np.float32), np.asarray(tri, np.uint16)
    J, W = np.asarray(joints, jtype), np.asarray(weights, wtype)
    ibm = np.tile(np.eye(4, dtype=np.float32).ravel(), (len(names), 1))
    parts, views, acc = [], [], []

    def view(b, extra=None):
        off = sum(len(x) for x in parts)
        b = b + b"\0" * (-len(b) % 4)
        parts.append(b)
        views.append({"buffer": 0, "byteOffset": off, "byteLength": len(b), **(extra or {})})
        return len(views) - 1
    ct = {np.uint8: 5121, np.uint16: 5123, np.float32: 5126}
    acc.append({"bufferView": view(pos.tobytes()), "componentType": 5126, "count": len(pos), "type": "VEC3",
                "min": pos.min(0).tolist(), "max": pos.max(0).tolist()})
    acc.append({"bufferView": view(tri.tobytes()), "componentType": 5123, "count": tri.size, "type": "SCALAR"})
    if stride:
        js_, ws_ = np.dtype(jtype).itemsize * 4, np.dtype(wtype).itemsize * 4
        rows = b"".join(J[i].tobytes() + W[i].tobytes() for i in range(len(pos)))
        v = view(rows, {"byteStride": js_ + ws_})
        acc.append({"bufferView": v, "componentType": ct[jtype], "count": len(pos), "type": "VEC4"})
        acc.append({"bufferView": v, "byteOffset": js_, "componentType": ct[wtype], "count": len(pos), "type": "VEC4",
                    **({"normalized": True} if wtype is not np.float32 else {})})
    else:
        acc.append({"bufferView": view(J.tobytes()), "componentType": ct[jtype], "count": len(pos), "type": "VEC4"})
        acc.append({"bufferView": view(W.tobytes()), "componentType": ct[wtype], "count": len(pos), "type": "VEC4",
                    **({"normalized": True} if wtype is not np.float32 else {})})
    acc.append({"bufferView": view(ibm.tobytes()), "componentType": 5126, "count": len(names), "type": "MAT4"})
    js = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0, 1]}],
          "nodes": [{"name": "body", "mesh": 0, "skin": 0}, {"name": "rig", "children": list(range(2, 2 + len(names)))}]
                   + [{"name": n} for n in names],
          "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "JOINTS_0": 2, "WEIGHTS_0": 3}, "indices": 1}]}],
          "skins": [{"joints": list(range(2, 2 + len(names))), "inverseBindMatrices": 4}],
          "accessors": acc, "bufferViews": views, "buffers": [{"byteLength": sum(len(x) for x in parts)}]}
    jb = json.dumps(js).encode()
    jb += b" " * (-len(jb) % 4)
    bn = b"".join(parts)
    body = struct.pack("<II", len(jb), 0x4E4F534A) + jb + struct.pack("<II", len(bn), 0x004E4942) + bn
    Path(path).write_bytes(struct.pack("<III", 0x46546C67, 2, 12 + len(body)) + body)


def skin(path):
    js, b = G._read(path)
    at = js["meshes"][0]["primitives"][0]["attributes"]
    return G._view(js, b, at["JOINTS_0"])[0], G._view(js, b, at["WEIGHTS_0"])[0], js, b


tmp = Path(tempfile.mkdtemp())
# a strip of four triangles along x: points 0-1 on the arm, 2-3 on the hand, 4-5 the fingertip
P = [[0, 0, 0], [0, 1, 0], [1, 0, 0], [1, 1, 0], [2, 0, 0], [2, 1, 0]]
T = [[0, 2, 1], [1, 2, 3], [2, 4, 3], [3, 4, 5]]
names = ["arm", "hand", "neutral_bone"]
ARM, HAND, NB = 0, 1, 2
J = [[ARM, 0, 0, 0], [ARM, 0, 0, 0], [HAND, ARM, 0, 0], [HAND, ARM, 0, 0], [NB, 0, 0, 0], [HAND, 0, 0, 0]]
W = [[1, 0, 0, 0], [1, 0, 0, 0], [.7, .3, 0, 0], [.7, .3, 0, 0], [1, 0, 0, 0], [1, 0, 0, 0]]

# 1. a point whole on «neutral_bone» takes the bones of the nearest weighted point along the mesh
a = tmp / "a.glb"
glb(a, P, T, J, W, names)
check("neutral_bone: one lost point is counted", G.count_unweighted(a) == 1, str(G.count_unweighted(a)))
n = G.fix_unweighted(a)
j, w, js, _ = skin(a)
check("neutral_bone: the point takes its neighbour's bones", n == 1 and j[4].tolist() == [HAND, ARM, 0, 0] and np.allclose(w[4], [.7, .3, 0, 0]),
      f"{j[4].tolist()} {np.round(w[4], 2).tolist()}")
check("neutral_bone: the other points are untouched", j[[0, 1, 2, 3, 5]].tolist() == [J[i] for i in (0, 1, 2, 3, 5)]
      and np.allclose(w[[0, 1, 2, 3, 5]], [W[i] for i in (0, 1, 2, 3, 5)]))
check("neutral_bone: nothing is left, a second pass changes nothing", G.count_unweighted(a) == 0 and G.fix_unweighted(a) == 0)

# 2. a point with no weight at all (all zeros) is lost too; a point that is merely light on its bones is not
b = tmp / "b.glb"
W2 = [r[:] for r in W]
J2 = [r[:] for r in J]
J2[4], W2[4] = [HAND, 0, 0, 0], [0, 0, 0, 0]
W2[1] = [.02, 0, 0, 0]
glb(b, P, T, J2, W2, names[:2])
check("zero weights: only the empty point is lost", G.count_unweighted(b) == 1)
G.fix_unweighted(b)
j, w, _, _ = skin(b)
check("zero weights: mended, the light point kept as it was", float(w[4].sum()) > .99 and np.allclose(w[1], [.02, 0, 0, 0]))

# 3. 16-bit joints and weights in one interleaved buffer view (as some exporters write them)
c = tmp / "c.glb"
glb(c, P, T, J, (np.array(W) * 65535).round(), names, jtype=np.uint16, wtype=np.uint16, stride=True)
n = G.fix_unweighted(c)
j, w, _, _ = skin(c)
check("interleaved 16-bit: mended in place", n == 1 and j[4].tolist() == [HAND, ARM, 0, 0] and w[4].tolist() == w[2].tolist()
      and j[5].tolist() == [HAND, 0, 0, 0], f"{j[4].tolist()} {w[4].tolist()}")

# 4. a UV seam: the lost point has a twin at the same place that is weighted - it takes the twin's bones, not a farther one's
d = tmp / "d.glb"
P4 = P + [[2, 0, 0]]
T4 = T + [[4, 6, 5]]
J4 = J + [[ARM, 0, 0, 0]]
W4 = W + [[1, 0, 0, 0]]
glb(d, P4, T4, J4, W4, names)
G.fix_unweighted(d)
j, w, _, _ = skin(d)
check("seam: the lost point takes its twin's bones", j[4].tolist() == [ARM, 0, 0, 0] and np.allclose(w[4], [1, 0, 0, 0]), str(j[4].tolist()))

# 5. a loose island of lost points (no edge to a weighted one) takes the nearest point in space
e = tmp / "e.glb"
P5 = P + [[5, 0, 0], [5, 1, 0], [6, 0, 0]]
T5 = T + [[6, 7, 8]]
J5 = [r[:] for r in J] + [[NB, 0, 0, 0]] * 3
W5 = [r[:] for r in W] + [[1, 0, 0, 0]] * 3
J5[4] = [HAND, 0, 0, 0]
glb(e, P5, T5, J5, W5, names)
n = G.fix_unweighted(e)
j, w, _, _ = skin(e)
check("island: every lost point takes the nearest weighted point's bones", n == 3 and all(j[i].tolist() == [HAND, 0, 0, 0] for i in (6, 7, 8)))

# 6. a model without a skin, and one where nothing follows a bone, are left alone
f = tmp / "f.glb"
glb(f, P, T, [[NB, 0, 0, 0]] * 6, [[1, 0, 0, 0]] * 6, names)
before = f.read_bytes()
check("all lost: not mended, the file not written", G.fix_unweighted(f) == 0 and f.read_bytes() == before)

print("\nALL OK" if not fails else f"\nFAILED: {len(fails)}")
sys.exit(1 if fails else 0)
