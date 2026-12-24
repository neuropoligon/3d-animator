"""Unroll the outermost layer for scale-independent surface measurements."""

import numpy as np, cv2
from numba import njit
from asset import Asset
from pathlib import Path
import json

cv2.setNumThreads(2)


# //#GPT: exact intersections at each azimuth, interpolate the source UV with the depth.
@njit(cache=True)
def scan(v, f, uv, height, width):
    out = np.zeros((height, width, 3), np.float32)
    for face in f:
        x = v[face, 0]
        z = v[face, 2]
        angle = np.arctan2(x, z)
        angle = (angle - angle[0] + np.pi) % (2 * np.pi) - np.pi + angle[0]
        if angle.max() - angle.min() > 1.5:
            continue
        for col in range(
            int(np.ceil(angle.min() * width / (2 * np.pi))),
            int(np.floor(angle.max() * width / (2 * np.pi))) + 1,
        ):
            t = 2 * np.pi * col / width
            cs = np.cos(t)
            sn = np.sin(t)
            d = x * cs - z * sn
            first = True
            for k in range(3):
                if (d[k] > 0) == (d[k - 1] > 0):
                    continue
                a, b = face[k], face[k - 1]
                m = d[k] / (d[k] - d[k - 1])
                y = v[a, 1] * (1 - m) + v[b, 1] * m
                r = (x[k] * sn + z[k] * cs) * (1 - m) + (x[k - 1] * sn + z[k - 1] * cs) * m
                u = uv[a, 0] * (1 - m) + uv[b, 0] * m
                w = uv[a, 1] * (1 - m) + uv[b, 1] * m
                if first:
                    first = False
                    y0, r0, u0, w0 = y, r, u, w
                elif abs(y - y0) > 1e-8:
                    j = (col + width // 2) % width
                    for i in range(
                        max(0, int(np.ceil(min(y, y0)))), min(height, int(np.floor(max(y, y0))) + 1)
                    ):
                        t0 = (i - y0) / (y - y0)
                        depth = r0 + t0 * (r - r0)
                        if depth > out[i, j, 0]:
                            out[i, j, 0] = depth
                            out[i, j, 1] = u0 + t0 * (u - u0)
                            out[i, j, 2] = w0 + t0 * (w - w0)
    return out


class Surface:
    def __init__(self, name):
        self.name = name
        self.a = Asset(name + ".plate.glb")
        self.record = json.loads(Path(name + ".auto.json").read_text(encoding="utf8"))[0]
        att, v, f, uv = self.a.parts[0]
        v = v.astype(float) * 1000
        self.center = (v.min(0) + v.max(0)) / 2
        self.center[1] = v[:, 1].max()
        if self.record["mirrored"]:
            self.center[0] = self.record["axis"]
        self.width = 1440
        self.scale = 2 * np.pi * np.median(np.linalg.norm((v - self.center)[:, [0, 2]], axis=1)) / self.width
        self.height = int(np.ptp(v[:, 1]) / self.scale) + 2
        if self.height > 1800:
            raise ValueError("Extreme aspect ratio")
        self.p = (v - self.center) / self.scale * [1, -1, 1]
        self.data = scan(self.p, f.astype(np.int64), uv, self.height, self.width)
        self.z = self.data[:, :, 0]
        self.ok = self.z > 0
        h, w = self.a.maps[0].shape[:2]
        self.rgb = cv2.remap(
            self.a.maps[0], self.data[:, :, 1] * w - 0.5, self.data[:, :, 2] * h - 0.5, cv2.INTER_LINEAR
        )
        self.gray = cv2.cvtColor(self.rgb, cv2.COLOR_RGB2GRAY).astype("f")

    def xyz(self, x, y, r):
        t = (x - self.width / 2) * 2 * np.pi / self.width
        return (self.center + self.scale * np.stack([r * np.sin(t), -y, r * np.cos(t)], axis=-1)).T


def blur(img, sigma):
    return cv2.GaussianBlur(img, (0, 0), sigma)
