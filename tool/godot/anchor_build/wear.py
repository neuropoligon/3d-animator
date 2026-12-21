from rig import bones
from pathlib import Path
import numpy as np

src = Path(__file__).resolve().parents[3] / "export/character/archer_wiry_1"
items = {
    "shirt": "undercloth_shirt",
    "plate": "cuirass_leather",
    "pants": "trousers_wool",
    "cuff": "bracer_leather",
    "shoe": "footwear_leather_shoe",
}


def step(a, b, t):
    x = np.clip((t - a) / (b - a), 0, 1)
    return x * x * (3 - 2 * x)


def mix(a, b, x):
    return a + (b - a) * x


def curve(a, x, p):
    return np.interp(x, a, p)


def mapped(g, p):
    js = [g.doc["nodes"][k]["name"].replace("mixamorig:", "") for k in g.doc["skins"][0]["joints"]]
    w = g.array(p["attributes"]["WEIGHTS_0"]).copy()
    j = g.array(p["attributes"]["JOINTS_0"])
    matches = np.array([bones.index(k) if k in bones else 0 for k in js])
    bad = set(js[i] for i in np.unique(j[w > 0.0001]) if js[i] not in bones)
    assert not bad, bad
    return matches[j], w


# //#GPT: map each profile to its own Mixamo chain. Retain the original UVs and hard-surface details.
def fit(item, P, k):
    giant = [0, 0.5, 1, 0, 0][k]
    lean = [0, 0, 0, 0.5, 1][k]
    x, y, z = P.T
    side = np.sign(x)
    ax = abs(x)
    u = giant
    l = lean
    if item == "shoe":
        yo = y * 1.72
        return np.stack(
            (
                side * (245 - 11 * l + (ax - 143) * (2.38 + 0.18 * u - 0.24 * l)),
                yo,
                (z + 41) * 2.28 - 81 + 31 * u + 5 * l,
            ),
            1,
        )
    if item == "pants":
        h = [80, 100, 170, 260, 350, 420, 480, 540, 580]
        cx = curve(h, y, [130, 129, 118, 109, 86, 75, 60, 55, 55])
        tx = curve(h, y, [247, 245, 225, 199, 155, 130, 113, 102, 93]) - l * curve(
            h, y, [13, 13, 16, 20, 20, 19, 17, 15, 12]
        )
        cz = curve(h, y, [-42, -42, -43, -37, -18, -15, -13, -10, -10])
        tz = curve(h, y, [-81, -83, -88, -53, -31, -27, -34, -48, -40]) + u * 34
        sy = (
            curve(h, y, [127, 169, 322, 510, 674, 806, 905, 993, 1080])
            + u * curve(h, y, [0, 0, 48, 108, 124, 138, 150, 150, 144])
            + l * curve(h, y, [0, 0, 13, 40, 47, 58, 66, 66, 65])
        )
        thick = curve(h, y, [2.27, 2.4, 2.46, 2.32, 2.86, 2.62, 2.32, 2.21, 2.18])
        thick *= 1 + 0.105 * u - 0.13 * l
        limb = step(485, 398, y)
        dx = mix(ax * (2.15 + 0.22 * u - 0.3 * l), tx + (ax - cx) * thick, limb)
        dz = tz + (z - cz) * thick * mix(0.98, 0.93, limb)
        band = step(485, 559, y)
        dx = mix(dx, ax * (2.03 + 0.20 * u - 0.27 * l), band)
        sy += band * 24
        dz = mix(dz, -41 + 27 * u + (z + 18) * (1.90 + 0.13 * u - 0.10 * l), band)
        return np.stack((side * dx, sy, dz), 1)
    h = [435, 500, 550, 600, 650, 700, 750, 800, 837, 866]
    sy = (
        curve(h, y, [823, 922, 1009, 1097, 1193, 1284, 1367, 1448, 1519, 1576])
        + u * curve(h, y, [139, 145, 145, 132, 115, 113, 101, 92, 81, 75])
        + l * curve(h, y, [55, 61, 62, 54, 49, 44, 41, 38, 34, 32])
    )
    sx = curve(h, y, [2.25, 2.20, 2.12, 2.12, 2.11, 2.28, 2.44, 2.30, 2.11, 1.98])
    sx *= 1 + 0.09 * u - 0.17 * l
    sz = curve(h, y, [2.14, 2.15, 2.1, 2.07, 2.18, 2.18, 2.17, 2.1, 2.0, 1.95]) * (
        1 + 0.11 * u - 0.06 * l
    )
    az = curve(h, y, [-14, -15, -18, -11, -11, -17, -22, -23, -28, -36])
    bz = (
        curve(h, y, [-41, -45, -45, -28, -33, -40, -44, -51, -61, -64])
        + u * curve(h, y, [31, 31, 31, 28, 21, 16, 11, 7, 5, 0])
        - l * 6
    )
    torso = np.stack((x * sx, sy, bz + (z - az) * sz), 1)
    if item == "plate":
        torso[:, 1] += step(727, 835, y) * (43 + 11 * u)
        torso[:, 0] *= 1.04
        torso[:, 2] = bz + (torso[:, 2] - bz) * 1.045
        return torso
    h = [75, 100, 120, 150, 185, 235, 270, 305, 345, 365]
    origin_y = curve(h, ax, [807, 804, 798, 791, 785, 783, 781, 780, 783, 782])
    origin_z = curve(h, ax, [-31, -36, -40, -39, -35, -42, -36, -33, -31, -30])
    arm_x = curve(
        [75, 100, 235, 350, 365],
        ax,
        [155, 209 + 40 * u + 25 * l, 480 + 150 * l, 721 + 317 * l, 752 + 337 * l],
    )
    arm_y = curve(h, ax, [1468, 1453, 1447, 1438, 1428, 1424, 1426, 1427, 1429, 1429]) + u * 72 + l * 18
    arm_z = (
        curve(h, ax, [-56, -59, -61, -62, -62, -47, -30, -16, 7, 14])
        + u * curve(h, ax, [0, 0, 0, 5, 5, 0, 6, 14, 26, 28])
        - l * curve(h, ax, [7, 9, 10, 12, 16, 29, 25, 13, -25, -25])
    )
    thick = curve(h, ax, [2.35, 2.66, 2.83, 2.98, 2.98, 2.70, 2.88, 2.72, 2.28, 2.25]) * (
        1 + 0.14 * u - 0.24 * l
    )
    if item == "cuff":
        thick *= 1.04
    arm = np.stack(
        (arm_x * side, arm_y + (y - origin_y) * thick * 0.92, arm_z + (z - origin_z) * thick), 1
    )
    if item == "cuff":
        return arm
    torso[:, 1] += step(740, 846, y) * (22 + 6 * u)
    torso[:, 0] *= 1 - 0.12 * step(610, 570, y)
    torso[:, 2] = bz + (torso[:, 2] - bz) * (1 - 0.13 * step(610, 570, y))
    return mix(torso, arm, (step(73, 132, ax) * step(690, 753, y))[:, None])


# //#GPT: bind the trouser hem to the boot and the waistband to the pelvis.
def joints(item, P, J, W):
    x, y, z = P.T
    s = (x < 0) * 4
    if item == "pants":
        leg = step(545, 449, y)
        shin = step(332, 232, y)
        foot = step(186, 107, y)
        a = np.stack([s + 1, s + 2, s + 3, s * 0], 1)
        b = np.stack([leg * (1 - shin), shin * (1 - foot), foot, 1 - leg], 1)
        return a, b
    if item == "shirt":
        f = step(657, 589, y)
        k = np.argmin(W, axis=1)
        i = np.arange(len(y))
        J = J.copy()
        W = W.copy()
        W *= 1 - f[:, None]
        use = f > 0
        W[i[use], k[use]] = f[use]
        J[i[use], k[use]] = 0
        W /= W.sum(1, keepdims=True)
    return J, W


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-8)


def warp_normals(P, Q, t, N):
    def compute(X):
        a, b, c = X[t].transpose(1, 0, 2)
        n = np.cross(b - a, c - a)
        dest = np.zeros_like(X)
        for i in range(3):
            np.add.at(dest, t[:, i], n)
        return unit(dest)

    return unit(N + compute(Q) - compute(P))
