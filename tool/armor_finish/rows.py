"""Track long horizontal relief ridges while allowing curved, tapered and overlapping panels."""

import numpy as np, cv2
from scipy.ndimage import gaussian_filter1d, maximum_filter1d
from scipy.signal import savgol_filter
from surface import blur


# //#GPT: suppress silhouettes and identify connected profile maxima along side walls.
def trace(s):
    z = s.z.copy()
    z = np.maximum(z, np.minimum(np.roll(z, 1, 1), np.roll(z, -1, 1)))
    grad = gaussian_filter1d(blur(z, 1.3), 1.4, order=1, axis=0)
    near = cv2.erode(z, np.ones((13, 7), "uint8"))
    far = cv2.dilate(z, np.ones((13, 7), "uint8"))
    mask = (near > 0) & ((far - near) < 32) & (abs(grad) > 0.64)
    tracks = []
    for sign in (-1, 1):
        score = grad * sign
        peaks = mask & (score == maximum_filter1d(score, 9, axis=0)) & (score > 0)
        peaks[:, 719:722] = False
        count, lab, stat, _ = cv2.connectedComponentsWithStats(peaks.astype("uint8"), 8)
        for k, (x, y, w, h, n) in enumerate(stat[1:], 1):
            if w < 52 or h > w * 0.9 or n > w * 1.35:
                continue
            if s.record["mirrored"] and x < 720:
                continue
            yy, xx = np.where(lab[y : y + h, x : x + w] == k)
            i, j = yy + y, xx + x
            u = np.arange(x, x + w)
            v = np.interp(u, j[np.argsort(j)], i[np.argsort(j)])
            if np.percentile(abs(np.diff(v)), 95) > 1.05:
                continue
            # Parabolic subpixel adjustment at ridge maxima.
            m = v.astype(int)
            b = score[m, u]
            a = score[m - 1, u]
            c = score[m + 1, u]
            v += np.clip(0.5 * (a - c) / np.minimum(-1e-6, a + c - 2 * b), -0.5, 0.5)
            # Keep long bends, stop the smoothing window at abrupt angular changes.
            radius = min(44, (w - 1) // 2)
            fit = savgol_filter(v, 2 * radius + 1, 2)
            if abs(fit - v).max() > 6 or np.mean(abs(fit - v)) > 1.8:
                continue
            tracks.append(dict(x=u, y=v, smooth=fit, sign=sign))
    return tracks


def repeated(tracks):
    for a in tracks:
        options = []
        for b in tracks:
            if a is b or a["sign"] != b["sign"]:
                continue
            lo = max(a["x"][0], b["x"][0])
            hi = min(a["x"][-1], b["x"][-1])
            if hi - lo < 45:
                continue
            x = np.arange(lo, hi + 1)
            gap = np.interp(x, a["x"], a["smooth"]) - np.interp(x, b["x"], b["smooth"])
            d = np.median(gap)
            if 21 < abs(d) < 150 and np.std(gap) < 0.18 * abs(d):
                options.append((abs(d), d, b))
        a["target"] = a["smooth"].copy()
        a["repeat"] = False
        for _, d, b in sorted(options, key=lambda o: o[0]):
            if d < 0:
                continue
            match = next((k for k in options if k[1] < 0 and abs(k[0] - d) < d * 0.21), None)
            if match is None:
                continue
            c = match[2]
            mid = (
                np.interp(a["x"], b["x"], b["smooth"], left=np.nan, right=np.nan)
                + np.interp(a["x"], c["x"], c["smooth"], left=np.nan, right=np.nan)
            ) / 2
            ok = np.isfinite(mid)
            if ok.sum() < 40:
                continue
            a["target"][ok] += 0.48 * np.clip(mid[ok] - a["smooth"][ok], -3, 3)
            a["repeat"] = True
            break
    return tracks


# //#GPT: preserve tracked seams
def adjust_rows(s, vertices, tracks):
    local = (vertices - s.center) / s.scale
    x = np.arctan2(local[:, 0], local[:, 2]) * s.width / (2 * np.pi) + s.width / 2
    y = -local[:, 1]
    r = np.hypot(local[:, 0], local[:, 2])
    weights = np.zeros(len(vertices))
    dy = weights.copy()
    dr = weights.copy()
    for a in tracks:
        u = a["x"]
        ids = np.flatnonzero((x >= u[0]) & (x <= u[-1]) & (abs(y - np.median(a["y"])) < np.ptp(a["y"]) + 24))
        if not len(ids):
            continue
        t = x[ids]
        v = np.interp(t, u, a["y"])
        err = y[ids] - v
        ix = np.minimum(np.rint(t).astype(int), s.width - 1)
        iy = np.clip(np.rint(y[ids]).astype(int), 0, s.height - 1)
        delta = r[ids] - s.z[iy, ix]
        win = 15 if a["repeat"] else 10
        fade = np.clip(np.minimum(t - u[0], u[-1] - t) / 12, 0, 1)
        wt = fade * np.exp(-((err / win) ** 2) - (delta / 6) ** 2)
        wt[wt < 0.04] = 0
        correction = np.interp(t, u, a["target"] - a["y"])
        dy[ids] += wt * correction
        # Restore an even bevel by tightening the slope near its measured transition.
        sign = a["sign"]
        dr[ids] += wt * sign * 0.15 * err * np.exp(-((err / 6) ** 2))
        weights[ids] += wt
    strength = 1 / weights.clip(1)
    out = vertices.copy()
    out[:, 1] -= 0.86 * s.scale * strength * dy
    out[:, [0, 2]] += s.scale * (strength * dr / r.clip(1))[:, None] * local[:, [0, 2]]
    return out
