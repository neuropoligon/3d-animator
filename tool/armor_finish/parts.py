"""Reduce each local-space mesh independently and share a packed atlas across parts."""

import numpy as np
from pathlib import Path
import json
from asset import Asset


# //#GPT: preserve the rig's local coordinate system; do not apply the armature pose.
def prepare():
    src = Asset("piece.detail.glb")
    stats = json.loads(Path("stats.json").read_text(encoding="utf8"))
    options = json.loads(Path("options.json").read_text(encoding="utf8"))
    special = options["kind"] == "cuirass" and stats["mirrored"] and len(src.parts) == 1
    arrays = {}
    for i, (_, v, f, _) in enumerate(src.parts):
        arrays["v" + str(i)] = v.astype(float) * 1000
        arrays["f" + str(i)] = f.astype(np.int64)
    np.savez("input_mesh.npz", count=len(src.parts), mirrored=stats["mirrored"], **arrays)
    Path("layout_mode.json").write_text(json.dumps({"vest": special}), encoding="utf8")


def keys(count):
    return ["piece" if i == 0 else f"piece_{i}" for i in range(count)]


# //#GPT: protect high-error areas on each item, even if both parts use identical local coordinates.
def pin():
    import igl

    src = Asset("piece.detail.glb")
    for key, (_, raw, _, _) in zip(keys(len(src.parts)), src.parts, strict=True):
        v = np.unique(raw.astype(float) * 1000, axis=0)
        prev = np.load(key + "32.npz")
        d, _, _ = igl.point_mesh_squared_distance(v, prev["v"], prev["f"])
        np.save(key + "_pin.npy", v[d > 0.47**2])


def better():
    """The second reduction keeps the worst places of the first. Where there are many of them the rest has too few faces
    left and strays farther than before: then the first one is taken."""
    import igl

    src = Asset("piece.detail.glb")
    for key, (_, raw, _, _) in zip(keys(len(src.parts)), src.parts, strict=True):
        v = np.unique(raw.astype(float) * 1000, axis=0)
        off = []
        for name in (key + "32.npz", key + "pin32.npz"):
            m = np.load(name)
            off.append(np.percentile(igl.point_mesh_squared_distance(v, m["v"], m["f"].astype(np.int64))[0], 95))
        if off[0] < off[1]:
            m = np.load(key + "32.npz")
            np.savez(key + "pin32.npz", v=m["v"], f=m["f"])


# //#GPT: reserve a small UV strip only for triangles that would otherwise overlap.
def repair_uv(uv):
    from chart import overlap

    uv = uv.astype("f").astype(float)
    area = np.cross(uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0])
    # Opposite island windings are handled by per-corner tangent signs during baking.
    i, j = overlap(uv * 2048)
    bad = np.unique(np.r_[np.where(abs(area) < 1e-10)[0], i, j])
    if len(bad) > max(40, len(uv) * 0.04):
        raise ValueError("Too many UV collisions")
    if len(bad):
        cols = min(len(bad), 64)
        rows = int(np.ceil(len(bad) / cols))
        side = min(0.015, 0.14 / rows)
        uv[:, :, 1] *= 1 - rows * side
        for k, face in enumerate(bad):
            xy = np.array([(k % cols) * side, 1 - rows * side + (k // cols) * side])
            uv[face] = xy + side * np.array([[0.2, 0.2], [0.8, 0.2], [0.2, 0.8]])
    uv = 0.003 + 0.994 * uv
    uv = uv.astype("f").astype(float)
    if not np.isfinite(uv).all() or uv.min() <= 0 or uv.max() >= 1 or len(overlap(uv * 2048)[0]):
        raise ValueError("UV outside atlas or overlapping")
    return uv


# //#GPT: pack all local meshes together without welding coincident parts.
def layout():
    import xatlas

    data = np.load("input_mesh.npz")
    vertices = []
    faces = []
    groups = []
    atlas = xatlas.Atlas()
    for i, key in enumerate(keys(int(data["count"]))):
        reduced = np.load(key + "pin32.npz")
        v, f = reduced["v"], reduced["f"]
        if data["mirrored"]:
            from chart import geometry

            m = geometry(key)
            v, f = np.asarray(m.vertices), np.asarray(m.faces)
        atlas.add_mesh(np.ascontiguousarray(v, "f"), np.ascontiguousarray(f, "uint32"))
        vertices.append(v)
        faces.append(f)
        groups.append(np.full(len(f), i, dtype="int32"))
    charts = xatlas.ChartOptions()
    charts.max_iterations = 2
    pack = xatlas.PackOptions()
    pack.resolution = 2048
    pack.padding = 6
    atlas.generate(chart_options=charts, pack_options=pack)
    if atlas.atlas_count != 1:
        raise ValueError("Expected one texture")
    uvs = []
    offset = 0
    for i, f in enumerate(faces):
        mapping, ix, uv = atlas[i]
        if not np.array_equal(mapping[ix], f):
            raise ValueError("Chart face order changed")
        uvs.append(uv[ix])
        faces[i] = f + offset
        offset += len(vertices[i])
    uv = repair_uv(np.vstack(uvs))
    np.savez(
        "piece_atlas.npz", v=np.vstack(vertices), f=np.vstack(faces), uv=uv, labels=np.concatenate(groups)
    )


def groups(src, d):
    return d["labels"] if len(src.parts) > 1 else np.zeros(len(d["f"]), dtype=int)


# //#GPT: reject topology or distance regressions independently on each part.
def check(src, data):
    import trimesh, igl

    labels = groups(src, data)
    worst = 0.0
    for i, (_, v, f, _) in enumerate(src.parts):
        original = trimesh.Trimesh(v.astype(float) * 1000, f)
        reduced = trimesh.Trimesh(data["v"], data["f"][labels == i], process=False)
        reduced.remove_unreferenced_vertices()
        if (
            not reduced.is_volume
            or reduced.euler_number != original.euler_number
            or len(reduced.faces) >= len(f)
        ):
            raise ValueError("topology changed")
        d = np.sqrt(igl.point_mesh_squared_distance(original.vertices, reduced.vertices, reduced.faces)[0])
        p95 = float(np.percentile(d, 95))
        if p95 > 0.005 * np.ptp(original.vertices, axis=0).max():
            raise ValueError("surface deviation")
        worst = max(worst, p95)
    return worst
