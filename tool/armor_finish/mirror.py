"""Mirror a single skinned Tripo mesh in rest space before any enhancement."""

import numpy as np
from shape import symmetry, unit
from collections import defaultdict


def bone_map(g):
    skin = g["skins"][next(n["skin"] for n in g["nodes"] if n.get("mesh") == 0)]
    names = [g["nodes"][i]["name"] for i in skin["joints"]]

    def swap(n):
        for l, r in [("Left", "Right"), (".L", ".R"), ("_L", "_R")]:
            if l in n:
                return n.replace(l, r)
            if r in n:
                return n.replace(r, l)
        return n

    out = np.array([names.index(swap(n)) for n in names])
    assert np.array_equal(out[out], np.arange(len(names)))
    return out


# //#GPT: enforce identical weights at the seam, keeping left/right influences together.
def skin_weights(joints, weights, terms, mirror, seam):
    sums = defaultdict(float)
    for i, k in terms:
        for j, w in zip(joints[i], weights[i]):
            if w > 0:
                sums[int(j)] += float(w) * k
    if seam:
        for j, w in list(sums.items()):
            sums[j] -= w * 0.5
            sums[mirror[j]] += w * 0.5
    selected = []
    for j in sorted(sums, key=lambda j: -sums[j]):
        if j in selected:
            continue
        block = [j, mirror[j]] if seam and j != mirror[j] else [j]
        if len(selected) + len(block) <= 4:
            selected.extend(block)
    values = [sums[j] for j in selected]
    pad = [0] * (4 - len(selected))
    return selected + pad, np.array(values + pad) / sum(values)


def assign(a, index, values, code):
    acc = a.g["accessors"][index]
    b = a.g["bufferViews"][acc["bufferView"]]
    data = values.astype({5121: "u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}[code]).tobytes()
    b.update(byteOffset=len(a.data), byteLength=len(data))
    a.data += data + b"\0" * (-len(data) % 4)
    acc.update(count=len(values), componentType=code, byteOffset=0)
    for key, fn in [("min", np.min), ("max", np.max)]:
        if key in acc:
            acc[key] = fn(values, axis=0).reshape(-1).tolist()


# //#GPT: clip straddling triangles instead of deleting the central strip.
def prepare(a, side=1):
    if len(a.parts) != 1:
        raise ValueError("Expected one centered mesh")
    att, v, f, uv = a.parts[0]
    rigged = "JOINTS_0" in att
    if set(att) != {"POSITION", "NORMAL", "TEXCOORD_0"} and set(att) != {
        "POSITION",
        "NORMAL",
        "TEXCOORD_0",
        "JOINTS_0",
        "WEIGHTS_0",
    }:
        raise ValueError("Unsupported attributes")
    axis = float(np.float32(symmetry(v.astype(float) * 1000, f) / 1000))
    mirror = bone_map(a.g) if rigged else np.arange(1)
    joints = a.arr(att["JOINTS_0"]) if rigged else None
    weights = a.arr(att["WEIGHTS_0"]) if rigged else None
    from centerline import centerline, trustworthy

    pos, shift, _, _, scale = centerline(a, axis)
    ok, stats = trustworthy(pos, f, axis)
    if not ok:
        print("Preserve both sides", stats, flush=True)
        return None
    print("Local centering mm", float(abs(shift).max() * scale * 1000), flush=True)
    signed = side * (pos[:, 0] - axis)
    signed[abs(signed) < 1e-7] = 0
    pos[signed == 0, 0] = axis
    verts = []
    tex = []
    bones = []
    skin = []
    lookup = {}
    tri = []

    def point(i, j):
        if signed[i] == 0:
            j = i
        elif signed[j] == 0:
            i = j
        if i > j:
            i, j = j, i
        if (i, j) in lookup:
            return lookup[i, j]
        t = 0 if i == j else -signed[i] / (signed[j] - signed[i])
        p = pos[i] * (1 - t) + pos[j] * t
        seam = i != j or signed[i] == 0
        if seam:
            p[0] = axis
        b, w = skin_weights(joints, weights, [(i, 1 - t), (j, t)], mirror, seam) if rigged else ([0], [1.0])
        lookup[i, j] = len(verts)
        verts.append(p)
        tex.append(uv[i] * (1 - t) + uv[j] * t)
        bones.append(b)
        skin.append(w)
        return len(verts) - 1

    for face in f:
        polygon = []
        for k, i in enumerate(face):
            j = face[k - 1]
            if signed[i] * signed[j] < 0:
                polygon.append(point(i, j))
            if signed[i] >= 0:
                polygon.append(point(i, i))
        for k in range(2, len(polygon)):
            tri.append([polygon[0], polygon[k - 1], polygon[k]])
    p = np.asarray(verts, dtype="f")
    half = len(p)
    other = p.copy()
    other[:, 0] = 2 * axis - p[:, 0].astype(float)
    positions = np.vstack([p, other])
    triangles = np.vstack([tri, np.array(tri)[:, ::-1] + half])
    b = np.asarray(bones)
    w = np.asarray(skin)
    # Unique UV vertices on both halves retain mirrored tangent handedness.
    mirrored = np.where(w > 0, mirror[b], 0)
    values = {
        "POSITION": positions,
        "NORMAL": np.zeros_like(positions),
        "TEXCOORD_0": np.tile(tex, (2, 1)),
        "JOINTS_0": np.vstack([b, mirrored]),
        "WEIGHTS_0": np.vstack([w, w]),
    }
    a.data = bytearray(a.data)
    for key, idx in att.items():
        assign(a, idx, values[key], a.g["accessors"][idx]["componentType"])
    index = a.g["meshes"][0]["primitives"][0]["indices"]
    assign(a, index, triangles.reshape(-1, 1), 5125 if len(positions) > 65535 else 5123)
    a.parts = [(att, a.arr(att["POSITION"]), a.arr(index).reshape(-1, 3), a.arr(att["TEXCOORD_0"]))]
    return axis * 1000


def sync(q, ids, axis):
    left, right = np.split(ids, 2)
    seam = left == right
    q[left[seam], 0] = axis
    reflected = q[left].copy()
    reflected[:, 0] = 2 * axis - reflected[:, 0]
    q[right] = reflected


def sync_normals(n, ids):
    a, b = np.split(n, 2)
    i, j = np.split(ids, 2)
    a[i == j, 0] = 0
    a[:] = unit(a)
    b[:] = a * [-1, 1, 1]
