"""Identify the paired arms of a chevron from depth, independently of colour."""

import numpy as np
from surface import blur
from scipy.signal import find_peaks
from scipy.ndimage import gaussian_filter1d


# //#GPT: preserve a central V point when the two sloping edges meet at the mirror plane.
def corners(s):
    if not s.record["mirrored"]:
        return []
    mid = s.width // 2
    z = s.z[:, mid : mid + 125].copy()
    z[:, 0] = z[:, 1]
    g = gaussian_filter1d(blur(z, 1.3), 1.25, order=1, axis=0)
    runs = []
    for sign in (-1, 1):
        score = g * sign
        for peak in find_peaks(score[:, 5], height=0.75, distance=14)[0]:
            if peak < 18 or peak > s.height - 18:
                continue
            opts = []
            for slope in np.arange(-1.3, 1.31, 0.04):
                u = np.arange(4, 86)
                v = np.rint(peak + (u - 5) * slope).astype(int)
                if v.min() < 7 or v.max() > s.height - 8:
                    continue
                values = score[v[:, None] + np.arange(-5, 6), u[:, None]]
                ids = values.argmax(1)
                strength = values.max(1)
                valid = (strength > 0.34) & (strength < 5.5) & (z[v, u] > 0)
                if valid.sum() < 47:
                    continue
                y = v + ids - 5
                k, b = np.polyfit(u[valid], y[valid], 1)
                keep = valid & (abs(k * u + b - y) < 3.2)
                if keep.sum() < 43 or keep[:24].sum() < 16 or abs(k) < 0.32 or abs(k) > 1.24:
                    continue
                opts.append((np.sum(keep) - np.std((k * u + b - y)[keep]), u[keep], y[keep]))
            if not opts:
                continue
            _, x, y = max(opts, key=lambda x: x[0])
            k, b = np.polyfit(x, y, 1)
            if abs(peak - 5 * k - b) > 3 or len(x) < 75 or abs(k) < 0.40:
                continue
            runs.append((x, y, k, b, sign))
    return runs


def sharpen(s, v, q, runs):
    local = (v - s.center) / s.scale
    radius = np.hypot(local[:, 0], local[:, 2])
    angle = np.arctan2(local[:, 0], local[:, 2]) * s.width / (2 * np.pi)
    for x, y, k, b, sign in runs:
        zone = np.flatnonzero((angle >= -1e-4) & (angle < x.max()) & (abs(-local[:, 1] - k * angle - b) < 14))
        u = angle[zone]
        pos = -local[zone, 1]
        rad = s.z[np.clip(np.round(pos).astype(int), 0, s.height - 1), np.rint(u).astype(int) + s.width // 2]
        factor = np.exp(-(((rad - radius[zone]) / 9) ** 2)) * np.clip((x.max() - u) / 20, 0, 1)
        diff = np.interp(u, x, y - k * x - b)
        offset = pos - (k * u + b)
        q[zone, 1] += (diff * 0.63 + 0.11 * offset) * factor * s.scale * np.exp(-((offset / 7) ** 2))
    return q
