"""Cross sections in world millimetres. First positive hit on a ray is the inner shell."""

import numpy as np
from numba import njit
from scipy.ndimage import (
    gaussian_filter,
    map_coordinates,
    maximum_filter,
    minimum_filter,
)

ANGLES = 48
STEP = 10.0


# //#GPT: Intersect each triangle with a stack of planes, then cast radial rays
# against each resulting segment. Independent of UV seams, winding and tessellation.
@njit(cache=True)
def radii(tris, centers, start, step, directions):
    out = np.full((len(centers), len(directions)), np.inf)
    line = np.zeros((2, 2))
    for tri in tris:
        lo = max(0, int(np.ceil((tri[:, 0].min() - start) / step)))
        hi = min(len(centers), int(np.ceil((tri[:, 0].max() - start) / step)))
        for row in range(lo, hi):
            h = start + row * step
            count = 0
            for i in range(3):
                a, b = tri[i], tri[(i + 1) % 3]
                if (a[0] <= h) == (b[0] <= h):
                    continue
                t = (h - a[0]) / (b[0] - a[0])
                for j in range(2):
                    line[count, j] = (
                        a[j + 1] + t * (b[j + 1] - a[j + 1]) - centers[row, j]
                    )
                count += 1
            if count != 2:
                continue
            x, y = line[0]
            dx, dy = line[1, 0] - x, line[1, 1] - y
            for col in range(len(directions)):
                u, v = directions[col]
                det = u * dy - v * dx
                if abs(det) < 1e-10:
                    continue
                s = (v * x - u * y) / det
                if -1e-8 <= s <= 1.00000001:
                    r = (x * dy - y * dx) / det
                    if 0 < r < out[row, col]:
                        out[row, col] = r
    return out


# //#GPT: A continuous radial field keeps trim, clasps, thickness and UV duplicates
# together. Missing angles carry no evidence of loose armour.
class Sections:
    def __init__(self, path, shell, pitch=STEP):
        span = np.ptp(shell[:, 0])
        count = max(1, int(np.ceil(span / pitch)))
        self.pitch = max(1e-6, span / count)
        self.start = shell[:, 0].min() + 0.5 * self.pitch
        self.path = path[np.argsort(path[:, 0])]
        h = self.start + np.arange(count) * self.pitch
        self.centers = self.axis(h)
        a = np.arange(ANGLES) * (2 * np.pi / ANGLES)
        self.rays = np.stack((np.cos(a), np.sin(a)), axis=1)

    def axis(self, h):
        return np.stack(
            [np.interp(h, self.path[:, 0], v) for v in self.path[:, 1:].T], 1
        )

    def cast(self, faces):
        return radii(
            np.ascontiguousarray(faces, dtype=np.float64),
            self.centers,
            self.start,
            self.pitch,
            self.rays,
        )

    def move(self, vertices, change):
        h = vertices[:, 0]
        offsets = vertices[:, 1:] - self.axis(h)
        radius = np.linalg.norm(offsets, axis=1)
        theta = np.arctan2(offsets[:, 1], offsets[:, 0]) * (ANGLES / (2 * np.pi))
        indexes = [(h - self.start) / self.pitch, theta % ANGLES + 1]
        delta = map_coordinates(
            np.pad(change, ((0, 0), (1, 1)), mode="wrap"),
            indexes,
            order=1,
            mode="nearest",
        )
        vertices[:, 1:] += offsets * (delta / np.maximum(radius, 40))[:, None]


# //#GPT: Bound the movement near hinges and apertures and smooth around the
# circumference, not through the opposite wall. Keep a margin for FP16 storage.
def displacement(gap, target, limit):
    valid = np.isfinite(gap)

    def blur(a):
        return gaussian_filter(a.astype(float), (2.1, 2.4), mode=("nearest", "wrap"))

    area = blur(valid)
    raw = np.where(valid, np.clip(target - gap, -limit, limit), 0)
    shift = blur(raw) / np.maximum(area, 0.42)
    return shift


# //#GPT: The edge of a plate may travel towards the leg in flexion.
# Do not pull a loose patch in if an adjacent strap already contacts the lining.
def protect_hinge(gap, shift, target):
    margin = minimum_filter(
        np.nan_to_num(gap, nan=0.0), size=(7, 7), mode=("nearest", "wrap")
    )
    free = np.clip((margin - target) / 14, 0, 1)
    # Straps and the inside wall can be thinner than one smoothing kernel.
    # Preserve the peak of an actual penetration without dilating open rims.
    need = np.where(np.isfinite(gap), np.clip(0.55 * target - gap, 0, 29), 0)
    mode = ("nearest", "wrap")
    peak = maximum_filter(need, size=(3, 3), mode=mode)
    support = gaussian_filter(peak, (1.3, 1.4), mode=mode)
    return np.maximum(shift, support) + free * np.minimum(shift, 0)
