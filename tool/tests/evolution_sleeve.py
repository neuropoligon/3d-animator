"""Full-armour reference for SF3D mesh contact tests."""

import numpy as np


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


# //#GPT: The live renderer preserves the skin overlap and covers the isolated shirt rim.
def wrist_faces(raw, count, local_indices, rest):
    vertices = np.frombuffer(raw, "<f4", count=count * 3).reshape(-1, 3)
    limit = (0.54 * abs(rest[0, 15, 0]) + 0.46 * abs(rest[0, 14, 0])) * 1.885302
    return abs(vertices[local_indices, 0]).max(axis=1) >= limit


# //#GPT: Use the same centre seam weights as fit_seat in evolution_body.gdshader.
def fit_seat(q):
    x, y = q[:, 0, 0, :2].T
    mask = (y[:, None] > 0.35) & np.isin(q[:, :, 2, 0], [1, 5])
    centre = smooth(0.112, 0.012, abs(x)) * smooth(0.35, 0.474, y)
    leg = smooth(0.538, 0.384, y) * (1 - 0.40 * centre)
    hem = smooth(0.483, 0.533, y) * smooth(0.064, 0.101, abs(x))
    left = (q[:, :, 2, 0] == 1).astype("f")
    left += (smooth(-0.043, 0.043, x)[:, None] - left) * smooth(0.402, 0.463, y)[:, None]
    q[:, :, 2][mask] = (1, 5, 0, 0)
    weights = np.zeros_like(q[:, :, 3])
    weights[:, :, 0] = leg[:, None] * left
    weights[:, :, 1] = leg[:, None] * (1 - left)
    weights[:, :, 2] = 1 - leg[:, None]
    q[:, :, 3][mask] = weights[mask]
    q[:, :, 0, 0] *= np.where(mask, 1 - 0.083 * hem[:, None], 1)


# //#GPT: Mirror the full-kit shoulder bind, rigid bracer and neck tuck from the shader.
def adjust(slot, q, rest):
    p = q[:, :, 0, :3]
    x, y, z = p.transpose(2, 0, 1)
    h = rest[:, 13, :]
    dx = abs(x) - h[:, 0]
    dy = y - h[:, 1]
    if slot == "cuff":
        q[:, :, 2:] = 0
        q[:, :, 2, 0] = np.where(x > 0, 14, 38)
        q[:, :, 3, 0] = 1
        return
    if slot == "pants":
        fit_seat(q)
        return
    if slot == "plate":
        # Match the overlapping lips of the breastplate before applying joint matrices.
        edge = smooth(0.043, 0.008, abs(x)) * smooth(0.014, 0.048, z)
        side = np.sign(x)
        x -= side * 0.0059 * edge
        z += side * 0.0007 * edge
    if slot == "body":
        wrist = rest[:, 15]
        along = abs(x) - wrist[:, 0]
        arm = smooth(0.38, 0.56, wrist[:, 0])
        inset = smooth(0.002, -0.026, along) * smooth(-0.103, -0.064, along / (1 + 0.58 * arm))
        scale = inset * (0.13 + 0.20 * arm)
        y += (wrist[:, 1] + 0.001 - y) * scale
        z += (wrist[:, 2] + 0.36 * along - z) * scale
        ax = abs(x[:, 0, None])
        by = y[:, 0, None]
        nape = 0.55 * smooth(-0.027, -0.075, z[:, 0, None])
        retract = (
            np.maximum(nape, smooth(0.036, 0.064, ax))
            * smooth(0.855, 0.825, by)
            * smooth(0.18, 0.12, ax)
            * smooth(0.73, 0.79, by)
        )
        x *= 1 - 0.62 * retract
        y -= 0.042 * retract
        z += (h[:, 2] - z) * 0.48 * retract
    if slot != "shirt":
        return
    mask = (dx < 0.060) & (abs(x) > 0.034) & (dy > -0.116)
    lift = smooth(-0.075, 0.03, dy)
    arm = smooth(-0.038, 0.052, dx + 0.018 * lift)
    clavicle = 0.32 * smooth(-0.106, -0.01, dy)
    spine = smooth(-0.13, -0.04, dy) * 0.44
    weights = np.stack(
        [
            (1 - arm) * (1 - spine - clavicle),
            (1 - arm) * spine,
            (1 - arm) * clavicle,
            arm,
        ],
        2,
    )
    cap = (
        smooth(-0.067, -0.007, dx) * smooth(0.071, 0.02, dx) * smooth(0.002, 0.047, dy)
    )
    y += 0.016 * cap
    liner = (
        smooth(-0.11, -0.048, dx)
        * smooth(0.04, -0.02, dx)
        * smooth(-0.02, 0.04, y - h[:, 1])
        * smooth(0.036, -0.018, z - h[:, 2])
    )
    y += 0.007 * liner
    z -= 0.022 * liner
    y -= 0.018 * smooth(0.085, 0.042, abs(x)) * smooth(0.006, 0.043, dy)
    panel = smooth(0.024, -0.032, dx) * smooth(-0.02, -0.087, dy) * smooth(0.531, 0.608, y)
    waist = smooth(0.52, 0.582, y) * smooth(0.695, 0.627, y)
    x *= 1 - 0.19 * panel
    z += (-0.02652 - z) * (0.16 * panel + 0.19 * waist)
    q[:, :, 2][mask] = np.stack(
        [x * 0 + 10, x * 0 + 11, np.where(x > 0, 12, 36), np.where(x > 0, 13, 37)], 2
    )[mask]
    q[:, :, 3][mask] = weights[mask]
