"""Run: python restore.py cuirass.glb helmet_2.glb cuisse.glb"""

from asset import Asset, raster
from detect import groups
import mirror, guard
from crease import polish
from tracks import refine, finish
from shape import CENTER, distance, smooth, safe, commit
import json
from pathlib import Path
import numpy as np
from scipy.signal import find_peaks
from scipy.ndimage import gaussian_filter1d, distance_transform_edt
import cv2


# //#GPT: derive an oriented rectangle only for dense near-planar colour clusters.
def fit(p, step, axis):
    c = p.mean(0)
    R = np.linalg.eigh(np.cov(p.T))[1][:, ::-1]
    if axis is not None and abs(c[0] - axis) < step and abs(R[0, 1]) > 0.93:
        R[:, 1] = [1, 0, 0]
        R[0, 0] = 0
        R[:, 0] /= np.linalg.norm(R[:, 0])
        R[:, 2] = np.cross(R[:, 0], R[:, 1])
    q = (p - c) @ R
    lo, hi = np.percentile(q, [2, 98], axis=0)
    l, w, t = hi - lo
    if w < step * 2.7 or t > w * 0.49 or len(p) < 350:
        return
    bins = np.histogram2d(*q[:, :2].T, bins=(14, 7), range=list(zip(lo, hi))[:2])[0]
    if np.mean(bins > 0) < 0.91:
        return
    c += R @ ((hi + lo) / 2)
    if axis is not None and abs(c[0] - axis) < step and abs(R[0, 1]) > 0.99:
        c[0] = axis
    return c, R, l, w


# //#GPT: infer repetition from dark valleys crossing the width.
def repeats(q, rgb, l, w):
    if l / w < 1.8:
        return 1
    b = np.linspace(-l / 2, l / 2, 65)
    sel = abs(q[:, 1]) < 0.32 * w
    cnt = np.histogram(q[sel, 0], b)[0]
    if np.count_nonzero(cnt) < 50:
        return 1
    raw = np.histogram(q[sel, 0], b, weights=rgb[sel].max(1))[0] / cnt.clip(1)
    raw = np.interp(np.arange(64), np.where(cnt)[0], raw[cnt > 0])
    curve = gaussian_filter1d(raw, 1)
    peaks = find_peaks(-curve, prominence=max(12, np.ptp(curve) * 0.17), distance=5)[0]
    if len(peaks) < 3:
        return 1
    # //#GPT: fit integer multiples of the pitch across missing texture valleys.
    gaps = np.diff(peaks)
    typical = np.median(gaps)
    multiples = np.maximum(1, np.rint(gaps / typical))
    gap = np.sum(gaps) / np.sum(multiples)
    if np.median(abs(gaps / multiples - gap)) > gap * 0.23:
        return 1
    return max(1, round(64 / gap))


# //#GPT: straighten existing vertices near the fitted boundaries and along parallel ridges.
def align(v, target, region, step):
    c, R, l, w = region
    q = (v - c) @ R
    x, y, z = q.T
    band = (abs(x) < l * 0.55) & (abs(y) < w * 1.12) & (abs(z) < w * 0.52)
    if not band.any():
        return
    d = np.zeros_like(q)
    for k, size in enumerate([l, w]):
        err = np.sign(q[:, k]) * size * 0.5 - q[:, k]
        d[:, k] = err * 0.68 * np.exp(-((err / (step * 0.47)) ** 2))
    inner = band & (abs(y) < w * 0.36) & (abs(x) < l * 0.43)
    if inner.sum() > 4:
        z0 = np.median(z[inner])
        d[inner, 2] = 0.65 * (z0 - z[inner])
    for side in (-1, 1):
        edge = band & (side * y > w * 0.52) & (side * y < w * 1.1)
        if edge.sum() < 8:
            continue
        for sign in (-1, 1):
            ridge = edge & (sign * z > np.percentile(sign * z[edge], 75))
            if ridge.sum() < 4:
                continue
            d[ridge, 1] += 0.43 * (np.median(y[ridge]) - y[ridge])
            d[ridge, 2] = 0.5 * (np.median(z[ridge]) - z[ridge])
    target[band] += d[band] @ R.T


# //#GPT: paint in the fitted surface frame, then pad UV edges.
def paint(maps, xyz, region, hue):
    c, R, l, w = region
    yy, xx = np.where(np.sum((xyz - c.astype("f")) ** 2, axis=2) < (l * 0.85) ** 2)
    q = (xyz[yy, xx] - c) @ R
    inside = (abs(q[:, 0]) < l * 0.59) & (abs(q[:, 1]) < w * 0.69) & (abs(q[:, 2]) < w * 0.60)
    yy, xx, q = yy[inside], xx[inside], q[inside]
    color, mr, norm = maps
    rgb = color[yy, xx].astype(float)
    count = repeats(q, rgb, l, w)
    x, y, z = q.T
    pitch = l / count

    def sdf(x, y):
        local = np.clip(np.floor((x + l / 2) / pitch), 0, count - 1)
        u = np.abs(x + l / 2 - (local + 0.5) * pitch) - pitch * 0.425
        v = np.abs(y) - w * 0.411
        radius = min(pitch, w) * 0.14
        return (
            radius
            - np.hypot(np.maximum(u + radius, 0), np.maximum(v + radius, 0))
            - np.minimum(np.maximum(u, v) + radius, 0)
        )

    edge = sdf(x, y)
    fade = np.clip((edge + 0.28) / 0.56, 0, 1)
    hsv = cv2.cvtColor(rgb.astype("uint8")[None], cv2.COLOR_RGB2HSV)[0]
    sel = (hsv[:, 1] > 90) & (abs((hsv[:, 0].astype(int) - hue + 90) % 180 - 90) < 18)
    if sel.sum() < 30:
        return 0
    tint = np.median(rgb[sel], 0)
    tint = (tint - 0.82 * tint.min()).clip(8)
    tint *= 0.83 * np.percentile(rgb[sel].max(1), 65) / tint.max()
    strength = np.clip(0.75 + 0.25 * edge / 0.8, 0.55, 1)
    fill = tint * strength[:, None]
    border = (np.abs(y) < w * 0.53) & (abs(x) < l * 0.538)
    dark = np.where(border[:, None], np.array([35, 32, 36]), rgb)
    dark[sel | (border & (abs(z) < w * 0.5))] = [35, 32, 36]
    color[yy, xx] = np.clip(dark * (1 - fade[:, None]) + fill * fade[:, None], 0, 255)
    mr[yy, xx, 1] = np.clip(105 - 37 * fade, 0, 255)
    mr[yy, xx, 2] = np.clip(205 - 42 * fade, 0, 255)

    # Rounded bevel gradient expressed in the tangent directions of each UV island.
    def tangent(dy, dx):
        delta = xyz[(yy + dy) % xyz.shape[0], (xx + dx) % xyz.shape[1]] - xyz[yy, xx]
        mag = np.linalg.norm(delta, axis=1)
        delta[~np.isfinite(mag) | (mag > 2)] = 0
        return delta

    def unit(v):
        return v / np.linalg.norm(v, axis=1, keepdims=True).clip(1e-8)

    u = unit(tangent(0, 1) - tangent(0, -1))
    v = tangent(-1, 0) - tangent(1, 0)
    v = unit(v - (u * v).sum(1)[:, None] * u)
    gx = (sdf(x + 0.1, y) - sdf(x - 0.1, y)) * 5
    gy = (sdf(x, y + 0.1) - sdf(x, y - 0.1)) * 5
    grad = (gx[:, None] * R[:, 0] + gy[:, None] * R[:, 1]) * np.exp(-(((edge - 0.25) / 0.45) ** 2))[:, None]
    bumps = unit(np.column_stack((-(grad * u).sum(1), -(grad * v).sum(1), np.ones(len(u)))))
    norm[yy, xx] = np.clip(128 + bumps * 127, 0, 255)
    return count


def run(path, kind, materials=True):
    a = Asset(path)
    hardware, gloss = guard.inspect_material(a)
    axis = mirror.prepare(a) if kind in CENTER and not hardware else None
    info = []
    valid = np.zeros(a.maps[0].shape[:2], bool)
    orig = [x.copy() for x in a.maps]
    normal = a.maps[2]
    normal[:, :, :2] = np.clip(128 + (normal[:, :, :2].astype(float) - 128) * (1 - 0.58 * gloss), 0, 255)
    normal[:, :, 2] = (
        np.sqrt(np.maximum(0, 127**2 - np.sum((normal[:, :, :2].astype(float) - 128) ** 2, axis=2))) + 128
    )
    for part in a.parts:
        att, raw, f, uv = part
        v, ids = np.unique(raw.astype(float) * 1000, axis=0, return_inverse=True)
        ids = ids.ravel()
        f = ids[f]
        step = float(np.median(np.linalg.norm(v[f[:, 1]] - v[f[:, 0]], axis=1)))

        q = smooth(v, f, None, step)
        regions = []
        for _, h, p, _step in groups(a, part, orig[0]):
            # //#GPT: matte material colour alone cannot justify a polished inset.
            if gloss < 0.3:
                continue
            if axis is not None:
                p[:, 0] = axis + abs(p[:, 0] - axis)
                if np.min(abs(p[:, 0] - axis)) < step * 0.42:
                    reflected = p.copy()
                    reflected[:, 0] = 2 * axis - p[:, 0]
                    p = np.vstack([p, reflected])
            region = fit(p, step, axis)
            if region is not None:
                align(v, q, region, step)
                regions.append((region, h))
        q = safe(v, q, f, step)
        q, creases = polish(v, q, f, step, regions, None)
        q = guard.protect(v, f, q, gloss, hardware)
        q = safe(v, q, f, step)
        q, tracks, accepted = refine(v, q, f, regions, step, safe)
        if axis is not None:
            mirror.sync(q, ids, axis)
        commit(a, part, q, ids, f)
        if axis is not None:
            mirror.sync_normals(a.arr(att["NORMAL"]), ids)
        height, width = valid.shape
        xyz = raster(raw * 1000, part[2], uv * [width, height] - 0.5, height, width)
        prev = valid.copy()
        valid |= np.isfinite(xyz[:, :, 0])
        panels = []
        if len(info) == 0 or not np.any(prev & np.isfinite(xyz[:, :, 0])):
            for reg, h in regions:
                count = paint(a.maps, xyz, reg, h)
                panels.append([round(reg[2], 2), round(reg[3], 2), count])
            finish(a.maps, xyz, accepted)
        rec = dict(
            hardware=hardware,
            gloss=gloss,
            mirrored=axis is not None,
            creases=creases,
            tracks=tracks,
            triangles=len(f),
            axis=axis,
            detected=len(regions),
            regions=panels,
            max_mm=float(np.linalg.norm(q - v, axis=1).max()),
        )
        if axis is not None:
            rec["symmetry_median_mm"] = [float(np.median(distance(u, f, axis))) for u in (v, q)]
        info.append(rec)
    color, mr, norm = a.maps
    mr[:, :, 1] = np.maximum(mr[:, :, 1], gloss * (68 + 8 * mr[:, :, 2].astype(float) / 255))
    neutral = np.clip((80 - np.ptp(color, axis=2).astype(float)) / 38, 0, 1) * np.clip(
        (mr[:, :, 2].astype(float) - 90) / 75, 0, 1
    )
    color[:] = np.round(color * (1 - 0.31 * gloss * neutral[:, :, None]))
    dist, idx = distance_transform_edt(~valid, return_indices=True)
    pad = (dist <= 2) & ~valid
    for m in a.maps:
        m[pad] = m[tuple(idx[:, pad])]
    if not materials:
        a.maps = orig
    dest = Path(path).with_suffix(".auto.glb")
    a.save(dest)
    dest.with_suffix(".json").write_text(json.dumps(info, indent=2), encoding="utf8")
    print(path, info, flush=True)
