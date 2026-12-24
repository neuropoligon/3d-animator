"""Shape-aware finishing of connected metallic patches in Tripo GLBs."""

from pathlib import Path
import mirror
import json
import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree
from asset import Asset, raster
from shape import unit, normals, safe, commit, distance, reflect


# //#GPT: split the surface at hard edges, openings, saturated inserts and material transitions.
def segment(v, f, uv, maps, step):
    color, mr, _ = maps
    h, w = color.shape[:2]
    x, y = np.clip(uv.mean(1) * [w, h], 0, [w - 1, h - 1]).astype(int).T
    rgb = color[y, x].astype(float)
    metal = (mr[y, x, 2] > 96) & (rgb.max(1) > 25) & (np.ptp(rgb, axis=1) < 0.38 * rgb.max(1))
    area = normals(v, f)
    n = unit(area)
    vn = np.zeros_like(v)
    np.add.at(vn, f.ravel(), np.repeat(area, 3, axis=0))
    vn = unit(vn)
    edges = np.sort(np.vstack((f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]])), axis=1)
    key = edges[:, 0].astype("int64") * len(v) + edges[:, 1]
    order = np.argsort(key)
    pairs = np.where(np.diff(key[order]) == 0)[0]
    l, r = order[pairs] % len(f), order[pairs + 1] % len(f)
    cosine = (n[l] * n[r]).sum(1)
    keep = (
        (cosine > np.cos(np.deg2rad(18))) & metal[l] & metal[r] & (abs(rgb[l].mean(1) - rgb[r].mean(1)) < 34)
    )
    # Erode one vertex ring around seams so narrow bridges cannot join two panels.
    boundary = np.zeros(len(v), bool)
    boundary[edges[order[pairs[~keep]]].ravel()] = True
    core = ~boundary[f].any(1)
    link = keep & core[l] & core[r]
    graph = csr_matrix((np.ones(link.sum()), (l[link], r[link])), shape=(len(f), len(f)))
    _, labels = connected_components(graph, directed=False)
    sizes = np.bincount(labels, weights=np.linalg.norm(area, axis=1) * 0.5)
    usable = (sizes > 25 * step**2) & (np.bincount(labels) > 48)
    fixed = np.zeros(len(v), bool)
    fixed[edges[order[pairs[~keep]]].ravel()] = True
    fixed[~np.isin(np.arange(len(v)), np.unique(f[usable[labels]]))] = True
    fixed[edges[order[np.diff(np.r_[False, np.diff(key[order]) == 0, False].astype(int)) == 0]].ravel()] = (
        True
    )
    return labels, usable, fixed, vn


# //#GPT: estimate a local quadratic height field. Retain principal curvature instead of flattening a dome.
def patch(v, ids, vn, fixed, step):
    p = v[ids]
    free = np.flatnonzero(~fixed[ids])
    if len(free) < 8:
        return
    k = min(64, len(ids))
    dist, ix = cKDTree(p).query(p[free], k=k)
    center = ids[free]
    neighbor = ids[ix]
    normal = vn[center]
    ref = np.eye(3)[np.argmin(abs(normal), axis=1)]
    u = unit(np.cross(normal, ref))
    w = np.cross(normal, u)
    delta = (v[neighbor] - v[center, None]) / step
    x, y, z = [np.einsum("ijk,ik->ij", delta, axis) for axis in (u, w, normal)]
    basis = np.stack((np.ones_like(x), x, y, x * x, x * y, y * y), axis=2)
    weight = (
        np.exp(-0.065 * (x * x + y * y))
        * ((vn[neighbor] * normal[:, None]).sum(2) > 0.78)
        * (dist < step * 5.7)
    )
    weight[:, 0] = 0

    def solve(weight):
        A = basis.transpose(0, 2, 1) * weight[:, None, :]
        return np.linalg.solve(A @ basis + np.eye(6) * 1e-5, A @ z[:, :, None])[:, :, 0]

    coeff = solve(weight)
    residual = z - (basis * coeff[:, None]).sum(2)
    robust = weight / (1 + (residual / 0.12) ** 2)
    coeff = solve(robust)
    # Prevent extrapolation across a boundary or a small island.
    angles = np.where(robust > 0.05, np.arctan2(y, x), 10)
    ordered = np.sort(angles, axis=1)
    last = ordered[np.arange(len(center)), np.maximum(0, (ordered < 10).sum(1) - 1)]
    gap = np.where(ordered[:, 1:] < 10, np.diff(ordered, axis=1), 0)
    ok = (robust.sum(1) > 8) & (abs(coeff[:, 0]) < 0.31)
    ok &= np.maximum(gap.max(1), ordered[:, 0] + 2 * np.pi - last) < 2.9
    ok &= np.hypot(coeff[:, 1], coeff[:, 2]) < 0.4
    fade = np.clip(np.min(np.where(fixed[neighbor], dist / step, 9), axis=1) / 2.45, 0, 1)
    amount = 0.86 * fade * ok
    return (
        center,
        normal,
        amount,
        coeff[:, 0] * step,
        unit(normal - u * coeff[:, 1, None] - w * coeff[:, 2, None]),
    )


def plates(v, f, uv, maps, step):
    labels, usable, fixed, vn = segment(v, f, uv, maps, step)
    q = v.copy()
    strength = np.zeros(len(v))
    fitted = vn.copy()
    records = []
    for label in np.flatnonzero(usable):
        ids = np.unique(f[labels == label])
        data = patch(v, ids, vn, fixed, step)
        if data is None:
            continue
        center, n, alpha, offset, ideal = data
        if (alpha > 0).sum() < 8:
            continue
        q[center] += n * (alpha * offset)[:, None]
        strength[center] = alpha
        fitted[center] = ideal
        records.append((ids, center[alpha > 0]))
    q = safe(v, q, f, step)
    return q, strength, records, fixed, fitted


# //#GPT: smoother highlights only in plate interiors. Leave trim, paint and recesses untouched.
def finish(a, mask):
    import cv2
    from scipy.ndimage import distance_transform_edt

    color, mr, norm = a.maps
    valid = np.isfinite(mask)
    dist, ix = distance_transform_edt(~valid, return_indices=True)
    fill = (dist <= 2) & ~valid
    mask[fill] = mask[tuple(ix[:, fill])]
    weight = np.nan_to_num(mask).clip(0, 1)
    weight[(np.ptp(color, axis=2) > 0.4 * color.max(2)) | (mr[:, :, 2] < 96)] = 0

    def blend(im, target, amount):
        im[:] = np.clip(im + (target - im.astype(float)) * amount, 0, 255).round()

    blend(mr[:, :, 1], np.maximum(87, mr[:, :, 1]), weight * 0.82)
    blend(norm[:, :, :2], 128, weight[:, :, None] * 0.72)
    sel = weight > 0
    norm[sel, 2] = (
        np.sqrt(np.maximum(0, 127**2 - np.sum((norm[sel, :2].astype(float) - 128) ** 2, axis=1))) + 128
    )
    blurred = cv2.GaussianBlur(color, (7, 7), 1.4)
    blend(color, blurred, weight[:, :, None] * 0.42)
    return weight


def run(name):
    from PIL import Image

    a = Asset(name + ".auto.glb")
    info = json.loads(Path(name + ".auto.json").read_text(encoding="utf8"))
    h, w = a.maps[0].shape[:2]
    mask = np.full((h, w), np.nan, dtype="f")
    report = []
    for part, base in zip(a.parts, info, strict=True):
        att, raw, faces, uv = part
        v, ids = np.unique(raw.astype(float) * 1000, axis=0, return_inverse=True)
        ids = ids.ravel()
        f = ids[faces]
        step = np.median(np.linalg.norm(v[f[:, 1]] - v[f[:, 0]], axis=1))
        q, s, r, fixed, fitted = plates(v, f, uv[faces], a.maps, step)
        # //#GPT: leave geometry unchanged if a correction cannot preserve bilateral fit.
        axis = base["axis"]
        if base.get("mirrored"):
            mirror.sync(q, ids, axis)
        elif axis is not None:
            baseline = np.median(distance(v, f, axis))
            if np.median(distance(q, f, axis)) > baseline:
                adjust = reflect(q, f, axis, q)
                adjust *= np.exp(-((np.linalg.norm(adjust, axis=1) / step) ** 2))[:, None] * s[:, None]
                for k in (0.04, 0.10, 0.18, 0.26):
                    test = safe(v, q + k * adjust, f, step)
                    if np.median(distance(test, f, axis)) <= baseline:
                        q = test
                        break
                else:
                    q = v.copy()
        if not base.get("mirrored"):
            assert np.all(q[fixed] == v[fixed])
        mark = raster(np.repeat(s[ids, None], 3, axis=1), faces, uv * [w, h] - 0.5, h, w)[:, :, 0]
        mask = np.fmax(mask, mark)
        entry = dict(
            patches=len(r),
            changed=int(np.count_nonzero(np.linalg.norm(q - v, axis=1) > 1e-5)),
            vertices=len(v),
            max_mm=float(np.linalg.norm(q - v, axis=1).max()),
        )
        if base["axis"] is not None:
            entry["symmetry_mm"] = [float(np.median(distance(u, f, base["axis"]))) for u in (v, q)]
        commit(a, part, q, ids, f)
        normal = a.arr(att["NORMAL"])
        blend = 0.93 * s[ids, None]
        normal[:] = unit(normal * (1 - blend) + fitted[ids] * blend)
        if base.get("mirrored"):
            mirror.sync_normals(normal, ids)
        report.append(entry)
    weight = finish(a, mask)
    Image.fromarray((weight * 255).astype("uint8")).save(name + ".mask.png")
    a.save(name + ".plate.glb")
    Path(name + ".plate.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    print(name, report, flush=True)
