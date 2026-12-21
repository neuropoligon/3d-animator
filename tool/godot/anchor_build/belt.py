import numpy as np


# //#GPT: transition band hides the overlapping shirt and trouser hems without clipping the leg.
def make(k):
    g = [0, 0.5, 1, 0, 0][k]
    l = [0, 0, 0, 0.5, 1][k]
    cx = 226 + 23 * g - 29 * l
    cz = 174 + 13 * g - 4 * l
    y0 = 1010 + 143 * g + 65 * l
    z0 = -40 + 31 * g - 4 * l

    def xyz(a, y, h):
        return [(cx - y * 0.105 + h) * np.sin(a), y0 + y, z0 + (cz + h) * np.cos(a)]

    def patch(u, v):
        nv = len(v)
        nu = len(u)
        P = np.array([xyz(x, *y) for x in u for y in v])
        tri = []
        for i in range(nu - 1):
            for j in range(nv - 1):
                a = i * nv + j
                tri.extend([[a, a + nv, a + 1], [a + 1, a + nv, a + nv + 1]])
        return P, np.array(tri)

    def combine(parts):
        v = []
        t = []
        n = 0
        for P, F in parts:
            v.append(P)
            t.append(F + n)
            n += len(P)
        return np.vstack(v), np.vstack(t)

    def strap(start, end, lo, hi, radius, width, count=64):
        return patch(
            np.linspace(start, end, count + 1),
            [
                (lo, radius - width),
                (lo, radius - 3),
                (lo + 3, radius),
                (hi - 3, radius),
                (hi, radius - 3),
                (hi, radius - width),
                (lo, radius - width),
            ],
        )

    def allround(lo, hi, h):
        return strap(-np.pi, np.pi, lo, hi, h, 16)

    band = combine(
        [allround(9, 109, 3), allround(10, 21, 6), allround(97, 108, 6)]
        + [strap(a - 0.05, a + 0.05, 6, 112, 10, 14, 4) for a in [-2.4, -1.3, -0.55, 0.55, 1.3, 2.4]]
    )
    buckle = combine(
        [strap(-0.215, 0.215, y, y + 11, 21, 18, 14) for y in [14, 94]]
        + [strap(a - 0.026, a + 0.026, 20, 99, 21, 19, 4) for a in [-0.19, 0.19]]
        + [strap(-0.2, 0.09, 54, 65, 25, 15, 12)]
        + [
            strap(a - 0.017, a + 0.017, 54, 65, 10, 12, 4)
            for a in [-1, -0.82, -0.68, -0.36, 0.36, 0.68, 0.82, 1]
        ]
    )
    return band, buckle
