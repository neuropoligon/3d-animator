"""Paired relief tracks on a patch. All distances in millimetres."""

import numpy as np
from numba import njit
from scipy.ndimage import gaussian_filter1d


# //#GPT: sample the frontmost triangle along the local outward normal.
@njit(cache=True)
def depthmap(p, f, width, length, rows, cols):
    z = np.full((rows, cols), -np.inf)
    for a, b, c in f:
        x, y, t = p[a]
        u, v, r = p[b]
        j, k, s = p[c]
        if max(t, r, s) < -width or min(t, r, s) > width:
            continue
        den = (u - x) * (k - y) - (v - y) * (j - x)
        if abs(den) < 1e-8:
            continue
        for i in range(
            max(0, int((min(x, u, j) / length + 0.5) * (rows - 1))),
            min(rows, 2 + int((max(x, u, j) / length + 0.5) * (rows - 1))),
        ):
            xx = (i / (rows - 1) - 0.5) * length - x
            for h in range(
                max(0, int((min(y, v, k) / width + 0.5) * (cols - 1))),
                min(cols, 2 + int((max(y, v, k) / width + 0.5) * (cols - 1))),
            ):
                yy = (h / (cols - 1) - 0.5) * width - y
                m = (xx * (k - y) - yy * (j - x)) / den
                n = (yy * (u - x) - xx * (v - y)) / den
                if m >= 0 and n >= 0 and m + n <= 1:
                    zz = t + m * (r - t) + n * (s - t)
                    if abs(zz) < width * 0.21:
                        z[i, h] = max(z[i, h], zz)
    return z


def frame(v, f, region):
    c, R, l, w = region
    q = (v - c) @ R
    sel = (abs(q[:, 0]) < l * 0.55) & (abs(q[:, 1]) < w * 0.6) & (abs(q[:, 2]) < w * 0.48)
    tri = v[f[sel[f].all(1)]]
    if not len(tri):
        return
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]).sum(0)
    R = R.copy()
    if normal @ R[:, 2] < 0:
        R[:, 2] *= -1
    return c, R, l, w


def sample(v, f, region):
    c, R, l, w = region
    return depthmap((v - c) @ R, f, 3 * w, l * 1.35, 81, 301)


# //#GPT: detect rising, falling and rising half-depth crossings on opposite sides.
def measure(v, f, region):
    z = sample(v, f, region)
    w = region[3]
    rails = np.full((2, 81, 3), np.nan)
    for side, rows in enumerate([z[:, 150::-1], z[:, 150:]]):
        for i, row in enumerate(rows):
            if not np.isfinite(row[:137]).all():
                continue
            s = gaussian_filter1d(row, 1.25)
            crest = 42 + np.argmax(s[42:79])
            bottom = crest + 8 + np.argmin(s[crest + 8 : 121])
            outer = bottom + 5 + np.argmax(s[bottom + 5 : 141])
            floor = np.median(s[:28])
            if min(s[crest] - floor, s[crest] - s[bottom], s[outer] - s[bottom]) < 0.115 * w:
                continue

            def cross(a, b, h):
                hits = np.where((s[a:b] - h) * (s[a + 1 : b + 1] - h) <= 0)[0]
                if not len(hits):
                    return np.nan
                k = a + hits[0]
                return (k + (h - s[k]) / (s[k + 1] - s[k] + 1e-10)) * w / 100

            rails[side, i] = [
                cross(20, crest, (s[crest] + floor) / 2),
                cross(crest, bottom, (s[crest] + s[bottom]) / 2),
                cross(bottom, outer, (s[bottom] + s[outer]) / 2),
            ]
    return rails


def metrics(r):
    paired = r[:, 16:65]
    ok = np.isfinite(paired).all((0, 2))
    if ok.sum() < 34:
        return
    a = paired[:, ok, :]
    gaps = a[:, :, 2] - a[:, :, 1]
    return dict(
        rows=int(ok.sum()),
        gap_mm=gaps.mean(1).round(3).tolist(),
        mean_gap_difference_mm=float(np.mean(abs(gaps[0] - gaps[1]))),
        edge_rms_mm=float(np.sqrt(np.mean((a - a.mean(1, keepdims=True)) ** 2))),
    )


# //#GPT: interpolate the measured offsets between boundaries and fade into unedited metal.
def straighten(v, f, region):
    c, R, l, w = region
    rails = measure(v, f, region)
    if metrics(rails) is None:
        return
    target = np.nanmedian(rails[:, 16:65], axis=(0, 1))
    if np.diff(target).min() < 0.065 * w:
        return
    if np.nanstd(rails[:, 16:65], axis=1).max() > 0.115 * w:
        return
    x, y, z = ((v - c) @ R).T
    strength = np.clip((0.65 - abs(x) / l) / 0.19, 0, 1) * np.clip((0.47 - abs(z) / w) / 0.14, 0, 1)
    d = np.zeros(len(v))
    for side, sign in enumerate((-1, 1)):
        ids = np.flatnonzero((strength > 0) & (sign * y > 0.18 * w) & (sign * y < 1.48 * w))
        obs = rails[side]
        good = np.where(np.isfinite(obs).all(1))[0]
        interp = np.stack(
            [
                np.interp(x[ids] / (l * 1.35) * 80 + 40, good, gaussian_filter1d(obs[good, k], 1.3))
                for k in range(3)
            ],
            axis=1,
        )
        for i, r in zip(ids, interp):
            if np.min(np.diff(r)) < 0.035 * w:
                continue
            d[i] = sign * np.interp(abs(y[i]), [0.18 * w, *r, 1.48 * w], [0, *(target - r), 0])
    return v + R[:, 1] * ((d * strength)[:, None]), target


# //#GPT: keep the measured contour only when resampling confirms an improvement.
def refine(original, v, f, regions, step, safe):
    log = []
    accepted = []
    for region, _ in regions:
        reg = frame(v, f, region)
        if reg is None:
            continue
        start = metrics(measure(v, f, reg))
        if start is None:
            continue
        best = start
        for _ in range(3):
            result = straighten(v, f, reg)
            if result is None:
                break
            proposed, target = result
            q = safe(original, proposed, f, step)
            after = metrics(measure(q, f, reg))
            if (
                not after
                or after["rows"] < start["rows"]
                or after["edge_rms_mm"] >= best["edge_rms_mm"]
                or after["mean_gap_difference_mm"] > best["mean_gap_difference_mm"]
            ):
                break
            v, best = q, after
        if best is not start:
            accepted.append((reg, target))
            log.append(dict(before=start, after=best))
    return v, log, accepted


# //#GPT: match the material to the measured rim without changing the lens or adjacent plate.
def finish(maps, xyz, accepted):
    for (c, R, l, w), target in accepted:
        color, mr, norm = maps
        yy, xx = np.where(np.sum((xyz - c.astype("f")) ** 2, axis=2) < (l * 0.75 + w) ** 2)
        x, y, z = ((xyz[yy, xx] - c) @ R).T
        a, b, d = target
        radius = abs(y)
        alpha = np.clip((0.65 - abs(x) / l) / 0.16, 0, 1) * np.clip((0.48 - abs(z) / w) / 0.14, 0, 1)
        alpha *= np.clip((radius - a + 0.04 * w) / (0.08 * w), 0, 1) * np.clip(
            (d + 0.10 * w - radius) / (0.12 * w), 0, 1
        )
        sel = alpha > 0
        yy, xx = yy[sel], xx[sel]
        alpha = alpha[sel, None]
        radius = radius[sel]
        face = np.clip(np.minimum(radius - a, b - radius) / (0.09 * w), 0, 1)
        lip = np.clip((radius - d + 0.035 * w) / (0.07 * w), 0, 1)
        value = face * 0.95 + lip * 0.62
        tint = np.percentile(color[yy, xx], 70, axis=0).clip(75, 175)
        base = (0.29 + value[:, None] * 0.82) * tint
        for im, goal, weight in [
            (color, base, 0.9),
            (mr, np.stack([mr[yy, xx, 0], 102 - 30 * value, 185 + 54 * value], axis=1), 0.85),
            (norm, np.array([128, 128, 255]), 0.9),
        ]:
            im[yy, xx] = np.clip(im[yy, xx] * (1 - alpha * weight) + goal * alpha * weight, 0, 255)
