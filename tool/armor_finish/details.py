"""Final detail pass on the existing mesh and its PBR textures."""

from pathlib import Path
import numpy as np, json
from scipy.spatial import cKDTree
from scipy.ndimage import distance_transform_edt
from surface import Surface
from asset import raster
from stud import find
from corner import corners, sharpen
from rows import trace, repeated, adjust_rows
from shape import safe, unit, normals
from mirror import sync, sync_normals


# //#GPT: align only runs with compatible radii, material, pitch and a common direction.
def regularize(hits):
    for a in hits:
        a["new"] = a["center"].copy()
        options = []
        for b in hits:
            if a is b or a["mode"] != b["mode"] or abs(a["rad"] / b["rad"] - 1) > 0.38:
                continue
            if np.linalg.norm(a["color"] - b["color"]) > 70:
                continue
            d = b["center"] - a["center"]
            dist = np.linalg.norm(d)
            if 2.45 < dist / a["rad"] < 12:
                options.append((dist, d))
        best = 1e6
        for l, u in options:
            for m, v in options:
                if u @ v > -0.83 * l * m or abs(l - m) > min(l, m) * 0.27:
                    continue
                cost = l + m + np.linalg.norm(u + v)
                if cost >= best:
                    continue
                best = cost
                d = (u + v) / 2
                d -= a["n"] * (a["n"] @ d)
                a["new"] = a["center"] + d * min(0.65, 0.19 * a["rad"] / max(1e-8, np.linalg.norm(d)))


def move(v, q, hits):
    tree = cKDTree(v)
    for a in hits:
        c, n, r = a["center"], a["n"], a["radius"]
        ids = np.array(tree.query_ball_point(c, r * 2), dtype=int)
        d = v[ids] - c
        z = d @ n
        plane = d - z[:, None] * n
        rho = np.linalg.norm(plane, axis=1) / r
        fade = np.clip((1.57 - rho) / 0.49, 0, 1)
        if a["mode"] == "cap":
            good = (z > -0.23 * r) & (z < 1.45 * r) & (rho < 1.33)
            ht = np.clip(a["h"] / r, 0.25, 0.68) * r
            profile = ht * np.maximum(0, 1 - rho**2) ** 0.68
            change = (profile - z).clip(-r * 0.34, r * 0.34)[:, None] * n * 0.72
        else:
            good = (abs(z) < 0.86 * r) & (rho > 0.48) & (rho < 1.36)
            change = unit(plane) * ((1 - rho) * r).clip(-r * 0.26, r * 0.26)[:, None] * 0.72
        a["used"] = int(good.sum()) >= 4
        if not a["used"]:
            continue
        q[ids] += ((a["new"] - c) + change) * (fade * good)[:, None]


# //#GPT: use UV derivatives to express the round highlight in each island's tangent space.
def paint(s, xyz, hits):
    color, mr, norm = s.a.maps
    valid = np.isfinite(xyz[:, :, 0])
    yy, xx = np.where(valid)
    pts = xyz[valid]
    tree = cKDTree(pts)
    touched = np.zeros(valid.shape, bool)
    for a in hits:
        if not a["used"]:
            continue
        c, n, r = a["new"], a["n"], a["radius"]
        ids = np.array(tree.query_ball_point(c, 1.8 * r), dtype=int)
        d = pts[ids] - c
        z = d @ n
        plane = d - z[:, None] * n
        rho = np.linalg.norm(plane, axis=1) / r
        sel = (rho < 1.46) & (z < r * 1.25) & (z > -0.8 * r)
        if sel.sum() < 25:
            continue
        y, x = yy[ids[sel]], xx[ids[sel]]
        rho = rho[sel]
        z = z[sel]
        plane = plane[sel]
        fade = np.clip((1.4 - rho) / 0.28, 0, 1)
        if a["mode"] == "cap":
            fade *= np.clip((z / r + 0.27) / 0.18, 0, 1)
            inside = np.clip((1.02 - rho) / 0.125, 0, 1)
            ring = 1 - 0.32 * np.exp(-(((rho - 1.04) / 0.085) ** 2))
            goal = inside[:, None] * a["color"] + (1 - inside[:, None]) * a["base"]
            goal *= ring[:, None]
            slope = 0.43 * np.exp(-(((rho - 0.82) / 0.19) ** 2))
            rough = np.minimum(mr[y, x, 1], 119)
        else:
            inside = np.clip((1.04 - rho) / 0.18, 0, 1)
            goal = inside[:, None] * a["color"] + (1 - inside[:, None]) * a["base"]
            slope = -0.4 * np.exp(-(((rho - 1.07) / 0.13) ** 2))
            rough = mr[y, x, 1]

        def tangent(dy, dx):
            delta = xyz[(y + dy) % xyz.shape[0], (x + dx) % xyz.shape[1]] - xyz[y, x]
            delta[~np.isfinite(delta).all(1) | (np.linalg.norm(delta, axis=1) > r * 0.8)] = 0
            return delta

        u = unit(tangent(0, 1) - tangent(0, -1))
        v = tangent(-1, 0) - tangent(1, 0)
        v = unit(v - (v * u).sum(1)[:, None] * u)
        gradient = unit(plane) * slope[:, None]
        bump = unit(np.column_stack([(gradient * u).sum(1), (gradient * v).sum(1), np.ones(len(u))]))
        for img, values, amt in [(color, goal, 0.86), (norm, 128 + bump * 127, 0.88)]:
            img[y, x] = np.clip(img[y, x] + (values - img[y, x]) * (fade * amt)[:, None], 0, 255).round()
        mr[y, x, 1] = np.round(mr[y, x, 1] + (rough.astype(float) - mr[y, x, 1]) * fade * inside * 0.67)
        touched[y, x] = True
    if touched.any():
        dist, ix = distance_transform_edt(~valid, return_indices=True)
        pad = (dist <= 2) & ~valid & touched[tuple(ix)]
        for m in s.a.maps:
            m[pad] = m[tuple(ix[:, pad])]
    return int(touched.sum())


def run(name):
    s = Surface(name)
    att, v, faces, uv = s.a.parts[0]
    verts, ids = np.unique(v.astype(float) * 1000, axis=0, return_inverse=True)
    ids = ids.ravel()
    f = ids[faces]
    step = np.median(np.linalg.norm(verts[f[:, 1]] - verts[f[:, 0]], axis=1))
    tracks = repeated(trace(s))
    hits = find(s)
    regularize(hits)
    bends = corners(s)
    q = adjust_rows(s, verts, tracks)
    q = sharpen(s, verts, q, bends)
    move(verts, q, hits)
    if s.record["mirrored"]:
        sync(q, ids, s.record["axis"])
    q = safe(verts, q, f, step)
    if s.record["mirrored"]:
        sync(q, ids, s.record["axis"])
    n0 = normals(verts, f)
    n1 = normals(q, f)
    assert np.all((n0 * n1).sum(1) > 0)

    def vertex(n):
        vn = np.zeros_like(verts)
        np.add.at(vn, f.ravel(), np.repeat(n, 3, axis=0))
        return unit(vn)

    vn = s.a.arr(att["NORMAL"])
    vn[:] = unit(vn + (vertex(n1) - vertex(n0))[ids])
    if s.record["mirrored"]:
        sync_normals(vn, ids)
    v[:] = q[ids] / 1000
    s.a.g["accessors"][att["POSITION"]].update(min=v.min(0).tolist(), max=v.max(0).tolist())
    # Only rasterize the master half where UVs are shared by mirrored faces.
    used = [a for a in hits if a["used"]]
    pixels = 0
    if used:
        h, w = s.a.maps[0].shape[:2]
        mapped = faces[: len(faces) // 2] if s.record["mirrored"] else faces
        xyz = raster(v * 1000, mapped, uv * [w, h] - 0.5, h, w)
        pixels = paint(s, xyz, hits)

    def count(a):
        return 2 if s.record["mirrored"] and a["x"] != 720 else 1

    report = dict(
        corners=len(bends),
        caps=sum(count(a) for a in used if a["mode"] == "cap"),
        pits=sum(count(a) for a in used if a["mode"] == "pit"),
        aligned=sum(count(a) for a in used if np.linalg.norm(a["new"] - a["center"]) > 0.01),
        edges=len(tracks),
        repeated=sum(a["repeat"] for a in tracks),
        pixels=pixels,
        max_mm=float(np.linalg.norm(q - verts, axis=1).max()),
    )
    s.a.save(name + ".detail.glb")
    Path(name + ".detail.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    print(name, report, flush=True)
