"""Locate the local center of relief and albedo in a narrow strip around the global symmetry plane."""

import numpy as np
from numba import njit
from scipy.ndimage import gaussian_filter1d
import cv2


# //#GPT: sample the exterior in cross sections through the lateral axis. No UV island assumptions.
@njit(cache=True)
def scan(v, f, uv, N, M):
    out = np.zeros((N, 2 * M + 1, 3))
    for i in range(N):
        theta = i * 2 * np.pi / N
        cs, sn = np.cos(theta), np.sin(theta)
        height = v[:, 1] * cs - v[:, 2] * sn
        rad = v[:, 2] * cs + v[:, 1] * sn
        for face in f:
            a, b, c = face
            if min(height[a], height[b], height[c]) > 0 or max(height[a], height[b], height[c]) < 0:
                continue
            first = True
            for k in range(3):
                a = face[k]
                b = face[k - 1]
                if (height[a] > 0) == (height[b] > 0):
                    continue
                t = height[a] / (height[a] - height[b])
                x = v[a, 0] * (1 - t) + v[b, 0] * t
                r = rad[a] * (1 - t) + rad[b] * t
                u = uv[a, 0] * (1 - t) + uv[b, 0] * t
                w = uv[a, 1] * (1 - t) + uv[b, 1] * t
                if first:
                    x0, r0, u0, w0 = x, r, u, w
                    first = False
                elif abs(x - x0) > 1e-10:
                    for j in range(max(-M, int(np.ceil(min(x, x0)))), min(M, int(np.floor(max(x, x0)))) + 1):
                        t = (j - x0) / (x - x0)
                        depth = r0 + t * (r - r0)
                        if depth > out[i, j + M, 0]:
                            out[i, j + M, 0] = depth
                            out[i, j + M, 1] = u0 + t * (u - u0)
                            out[i, j + M, 2] = w0 + t * (w - w0)
    return out


# //#GPT: compare the two sides at several widths; penalize drift and sudden jumps.
def track(data, color):
    N, W = data.shape[:2]
    mid = W // 2
    h, w = color.shape[:2]
    rgb = cv2.remap(
        color,
        (data[:, :, 1] * w - 0.5).astype("f"),
        (data[:, :, 2] * h - 0.5).astype("f"),
        cv2.INTER_LINEAR,
    ).astype("f")
    good = data[:, :, 0] > 0
    z = data[:, :, 0]
    feat = np.dstack([rgb / 23, z / 6])
    feat = gaussian_filter1d(feat, 1, axis=1)
    offset = np.arange(-22, 23)
    dist = np.arange(1, 63)
    costs = []
    weights = np.exp(-dist / 12)
    for k in offset:
        a = mid + k - dist
        b = mid + k + dist
        diff = np.abs(feat[:, a] - feat[:, b])
        cost = np.minimum(diff[:, :, :3].mean(2), 2) + np.minimum(diff[:, :, 3], 2)
        cost = np.where(good[:, a] & good[:, b], cost, np.where(good[:, a] | good[:, b], 2.5, 0))
        costs.append(np.average(cost, axis=1, weights=weights) + 0.00014 * k * k)
    C = gaussian_filter1d(np.array(costs).T, 1.0, axis=0, mode="wrap")
    penalty = 0.018 * (offset[:, None] - offset[None, :]) ** 2
    acc = C[0]
    prev = []
    for row in np.vstack([C[1:], C, C]):
        score = acc[:, None] + penalty
        prev.append(np.argmin(score, axis=0))
        acc = row + np.min(score, axis=0)
    route = [int(np.argmin(acc))]
    for back in prev[::-1]:
        route.append(int(back[route[-1]]))
    indices = np.array(route[::-1][N : 2 * N])
    shift = gaussian_filter1d(offset[indices].astype(float), 1.25, mode="wrap")
    return shift, rgb, C


def centerline(a, axis):
    _, raw, f, uv = a.parts[0]
    v = raw.astype(float)
    pivot = (v.max(0) + v.min(0)) / 2
    pivot[0] = axis
    scale = np.median(np.ptp(v, axis=0)) / 800
    p = (v - pivot) / scale
    N = 960
    data = scan(p, f[np.min(abs(p[f, 0]), axis=1) < 120], uv, N, 90)
    shift, rgb, cost = track(data, a.maps[0])
    theta = np.arctan2(p[:, 1], p[:, 2]) % (2 * np.pi)
    dx = np.interp(theta * N / (2 * np.pi), np.arange(N), shift, period=N)
    radius = np.linalg.norm(p[:, 1:], axis=1)
    fade = np.clip((125 - abs(p[:, 0])) / 90, 0, 1) * np.clip(radius / 110, 0, 1)
    # //#GPT: reduce correction on thin triangles until all faces retain orientation.
    from shape import normals

    orig = raw.astype(float)
    orig_n = normals(orig, f)
    delta = dx * fade * scale
    for _ in range(24):
        v[:, 0] = orig[:, 0] - delta
        bad = (normals(v, f) * orig_n).sum(1) < 0.25 * (orig_n * orig_n).sum(1)
        if not bad.any():
            break
        at_risk = np.unique(f[bad])
        delta[np.isin(orig[:, 0], orig[at_risk, 0])] *= 0.5
    else:
        raise ValueError("Unsafe local center correction")
    return v, shift, rgb, cost, scale


# //#GPT: evaluate the corrected full mesh before authorizing a destructive half cut.
def trustworthy(pos, f, axis):
    from shape import distance

    width = np.ptp(pos[:, 0])
    err = distance(pos * 1000, f, axis * 1000) / (width * 1000)
    stats = dict(
        p50_ratio=float(np.median(err)),
        p95_ratio=float(np.percentile(err, 95)),
        outliers=float(np.mean(err > 0.03)),
    )
    ok = stats["p50_ratio"] < 0.012 and stats["p95_ratio"] < 0.03 and stats["outliers"] < 0.045
    return ok, stats
