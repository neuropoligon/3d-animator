"""Apply verified bind-space shifts without re-exporting skin, materials or UV seams."""

import json, struct
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree
from asset import Asset
from shape import unit, normals


# //#GPT: match by rest coordinates, independent of Blender import order and split vertices.
def match(v, fields):
    candidates = []
    for j, (tree, deltas) in fields.items():
        dist, idx = tree.query(v)
        if dist.max() < 1e-6:
            candidates.append((j, deltas[idx]))
    if len(candidates) != 1:
        raise ValueError("Ambiguous bind coordinates")
    j, d = candidates[0]
    del fields[j]
    return d


# //#GPT: rotate shading frames by the local change of the welded surface normal.
def deform(v, f, n, t, d):
    q = (v + d).astype("f")
    _, ids = np.unique(v, axis=0, return_inverse=True)
    ids = ids.ravel()
    a, b = [normals(x.astype(float), f) for x in (v, q)]
    area = np.linalg.norm(a, axis=1)
    ratio = np.linalg.norm(b, axis=1) / area.clip(1e-16)
    if (
        not np.isfinite(q).all()
        or ratio.min() < 0.55
        or ratio.max() > 1.6
        or (unit(a) * unit(b)).sum(1).min() < 0.85
    ):
        raise ValueError("Excessive distortion")

    def welded(x):
        values = np.zeros((ids.max() + 1, 3))
        np.add.at(values, ids[f].ravel(), np.repeat(x, 3, axis=0))
        return unit(values)[ids]

    old, new = welded(a), welded(b)
    axis = np.cross(old, new)
    div = 1 + (old * new).sum(1, keepdims=True)
    if div.min() < 1.6:
        raise ValueError("Unstable normal")

    def rotate(x):
        k = np.cross(axis, x)
        x[:] = unit(x + k + np.cross(axis, k) / div)

    rotate(n)
    if t is not None:
        rotate(t[:, :3])
    v[:] = q


# //#GPT: keep the editable OBJ and the repaint metadata on the same surface.
def edit(src):
    with np.load("piece/mesh.npz") as f:
        data = dict(f)
    pos, faces, part = data["position"], data["faces"], data["part"]
    owner = np.zeros(len(pos), int)
    owner[faces] = part[:, None]
    _, inv = np.unique(np.c_[pos, owner], axis=0, return_inverse=True)
    out = np.zeros((inv.max() + 1, 3))
    for j, (att, v, _, _) in enumerate(src.parts):
        ix = np.unique(faces[part == j])
        pos[ix] = v
        data["normal"][ix] = src.arr(att["NORMAL"])
        data["tangent"][ix] = src.arr(att["TANGENT"])[:, :3]
    out[inv.ravel()] = pos
    np.savez("fit_mesh.npz", **data)
    values = {"v": iter(out), "vn": iter(data["normal"])}
    with (
        Path("edit.obj").open(encoding="utf8") as original,
        Path("fit.obj").open("w", encoding="utf8") as dest,
    ):
        for line in original:
            tag = line.partition(" ")[0]
            if tag in values:
                line = tag + " " + " ".join("%.10f" % x for x in next(values[tag])) + "\n"
            dest.write(line)


# //#GPT: retain all non-geometry buffers byte-for-byte, including textures and bind matrices.
def export():
    src = Asset("result.glb")
    raw = Path("result.glb").read_bytes()
    size = struct.unpack_from("<I", raw, 12)[0]
    doc = json.loads(raw[20 : 20 + size])
    fields = {}
    with np.load("shifts.npz") as fields_np:
        for k in fields_np.files:
            pts = fields_np[k][:, [0, 2, 1, 3, 5, 4]] * [1, 1, -1, 1, 1, -1]
            fields[k] = (cKDTree(pts[:, :3]), pts[:, 3:])
    for j, (att, v, f, _) in enumerate(src.parts):
        attr = doc["meshes"][j]["primitives"][0]["attributes"]
        att.update(attr)
        t = src.arr(att["TANGENT"]) if "TANGENT" in att else None
        deform(v, f, src.arr(att["NORMAL"]), t, match(v, fields))
        doc["accessors"][att["POSITION"]].update(min=v.min(0).tolist(), max=v.max(0).tolist())
    if fields:
        raise ValueError("Unused part")
    if Path("edit.obj").exists():
        edit(src)
    j = json.dumps(doc, separators=(",", ":")).encode()
    j += b" " * (-len(j) % 4)
    Path("fit.glb").write_bytes(
        struct.pack("<4s4I", b"glTF", 2, 28 + len(j) + len(src.data), len(j), 0x4E4F534A)
        + j
        + raw[20 + size : 28 + size]
        + src.data
    )
    check = Asset("fit.glb")
    if check.g.get("skins") != src.g.get("skins"):
        raise ValueError("Rig changed")
