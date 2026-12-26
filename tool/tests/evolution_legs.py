"""Direct CPU mirror of the Godot leg shader for triangle and motion checks."""

import json
import struct

import numpy as np
from numba import njit


def settings(pack):
    with pack.open("rb") as stream:

        def block():
            return stream.read(struct.unpack("<I", stream.read(4))[0])

        if stream.read(9) != b"SF3DTREE1":
            raise ValueError(pack)
        meta = json.loads(block())
        rest = np.frombuffer(block(), "<f4").reshape(5, 55, 3)
    if not isinstance(meta.get("clearance"), dict) or not any(
        p["slot"] == "greave" for p in meta["parts"]
    ):
        return None
    split = False
    with pack.open("rb") as stream:
        stream.seek(9)
        for _ in range(2):
            stream.seek(struct.unpack("<I", stream.read(4))[0], 1)
        offset = stream.tell() + 4
        for part in meta["parts"]:
            if part["slot"] == "greave":
                stream.seek(offset + 160 * part["offset"] + 16)
                j, child, _, _, weight = struct.unpack("<5e", stream.read(10))
                split |= j in (1, 5) and child == j + 1 and weight == 0.5
    return rest, split


@njit(cache=True)
def smooth(a, b, x):
    t = min(1.0, max(0.0, (x - a) / (b - a)))
    return t * t * (3.0 - 2.0 * t)


# //#GPT: Release the front pressure as the thigh approaches the torso.
@njit(cache=True)
def advance(hip):
    return smooth(0.16, 0.76, hip) * (1.0 - smooth(0.91, 1.17, hip))


# //#GPT: CPU reference for the angle-driven vertex corrections in evolution_legs.gdshaderinc.
@njit(cache=True)
def flex_point(
    kind, split, x, y, z, side, hx, hy, hz, kx, ky, kz, ax, ay, az, hip, knee, ankle
):
    above = (y - ky) / max(0.001, hy - ky)
    below = (ky - y) / max(0.001, ky - ay)
    bend = smooth(0.16, 1.15, knee)
    fold = smooth(0.97, 1.66, knee)
    lift = smooth(0.055, 0.90, hip)
    foot = smooth(0.018, 0.36, ankle)
    u = max(0.0, above)
    v = max(0.0, below)
    dx = x * side - (kx + (hx - kx) * u + (ax - kx) * v)
    dz = z - (kz + (hz - kz) * u + (az - kz) * v)
    back = 1.0 - smooth(-0.056, 0.004, dz)
    if kind == 1:
        if split:
            # //#GPT: Match the front lip of the cuisse in the Godot shader.
            reach = advance(hip) * smooth(0.42, 0.93, above) * (1.0 - 0.75 * fold)
            front = smooth(0.014, 0.064, dz)
            slim = 1.0 - smooth(0.235, 0.273, ky - ay)
            z -= (
                (0.017 + 0.005 * slim)
                * (1.0 - 0.40 * smooth(0.75, 1.0, hip))
                * reach
                * front
                * (1.0 - smooth(0.80, 1.0, above))
            )
            y += (
                (0.017 * slim * smooth(0.525, 0.542, hy))
                * (1.0 - smooth(0.75, 0.94, hip))
                * reach
                * front
                * smooth(0.64, 0.99, above)
            )
            # Close the rear return as the raised thigh moves away from the pelvis.
            raised = smooth(0.36, 0.72, hip)
            panel = smooth(0.32, 0.66, above) * (1.0 - smooth(0.86, 1.08, above))
            inner = 1.0 - smooth(-0.006, 0.049, dx)
            depth = smooth(0.068, 0.105, -dz)
            seat = panel * (0.10 + 0.90 * raised)
            z += seat * (0.007 + 0.011 * depth) * back * (0.65 + 0.35 * inner)
            z -= seat * (0.003 + 0.012 * inner) * smooth(0.029, 0.066, dz)
        rim = 1.0 - smooth(0.245, 0.43, above)
        outer = smooth(0.006, 0.032, dx)
        if split:
            x += side * (0.011 + 0.004 * bend) * rim * outer
            z += (
                (0.003 + 0.009 * lift)
                * smooth(0.45, 0.84, above)
                * (2.0 * smooth(-0.033, 0.022, dz) - 1.0)
            )
            y -= 0.053 * lift * smooth(0.62, 1.08, above)
            x += side * 0.021 * lift * smooth(0.59, 0.98, above) * outer
            z += (
                0.013
                * fold
                * back
                * smooth(0.29, 0.64, above)
                * (1.0 - smooth(0.67, 0.89, above))
            )
        if not split:
            y -= 0.018 * lift * smooth(0.51, 0.91, above) * smooth(0.0, 0.038, dz)
        y += (0.021 * bend + 0.029 * fold) * rim * back
    elif kind == 2:
        # //#GPT: Uniform rigid travel, with less room above a flexed boot.
        slide = (0.003 * bend + 0.004 * fold) * (1.0 - 0.25 * foot)
        y -= slide
        z += 0.004 * fold
    elif kind == 3:
        # Keep the separate knee cup rounded as the two-bone blend contracts.
        f = min(0.96, 0.27 * knee + 0.45 * fold)
        y += (y - ky) * f
        z += (z - kz) * f + 0.009 * bend
        x += (
            side
            * dx
            * (
                0.13
                + 0.07 * bend
                + 0.12 * smooth(0.012, 0.036, dx) * (1.0 - smooth(-0.007, 0.036, dz))
            )
        )
    elif kind == 4:
        if split:
            # Keep the cloth on the hamstring under the open return of the plate.
            pad = smooth(0.28, 0.64, above) * (1.0 - smooth(0.73, 0.97, above))
            support = pad * smooth(0.36, 0.72, hip)
            allowance = 0.002 + 0.009 * smooth(0.235, 0.273, ky - ay)
            z -= allowance * support * back * (1.0 - 0.8 * fold)
            z += 0.002 * support * smooth(0.02, 0.046, dz)
        # Compress only the cloth facing the opposite limb at deep flexion.
        z += (
            back
            * (0.008 * bend + 0.026 * fold)
            * smooth(-0.14, 0.20, above)
            * (1.0 - smooth(0.51, 0.91, above))
        )
        squeeze = smooth(0.0, 0.19, below) * (1.0 - smooth(0.41, 0.86, below))
        if split:
            squeeze = smooth(0.0, 0.19, below) * (1.0 - smooth(0.64, 0.92, below))
        inset = smooth(0.26, 0.41, below) * (1.0 - smooth(0.72, 0.91, below))
        x -= side * dx * 0.19 * inset
        z -= dz * 0.19 * inset
        z += (
            (0.008 * bend + 0.032 * fold)
            * squeeze
            * min(1.0, max(0.0, (0.022 - dz) / 0.074))
        )
        z -= 0.005 * fold * smooth(-0.015, 0.02, dz) * squeeze
        x -= side * dx * 0.18 * fold * squeeze
        if split:
            # Turn the inner trouser hem in at the ankle instead of flaring the steel.
            hem = smooth(0.73, 0.88, below) * (1.0 - smooth(-0.034, -0.010, dx))
            x += side * (0.008 + 0.003 * foot) * hem
    return x, y, z


@njit(cache=True)
def swing(m, i, j):
    return 1.0 - (
        m[i, 0, 1] * m[j, 0, 1] + m[i, 1, 1] * m[j, 1, 1] + m[i, 2, 1] * m[j, 2, 1]
    )


# //#GPT: Mirror the front panel weights in each anchor before blending poses.
@njit(cache=True)
def pose_leg(shapes, poses, branch, weights, rest, split, kind):
    v = np.zeros((len(shapes), 3), np.float64)
    for k in range(3):
        if weights[k] == 0:
            continue
        slot = 0 if k == 0 else branch * 2 + k
        m = poses[k]
        angles = np.empty((2, 3))
        for r in range(2):
            j = 1 + r * 4
            angles[r, 0] = swing(m, 0, j)
            angles[r, 1] = swing(m, j, j + 1)
            angles[r, 2] = swing(m, j + 1, j + 2)
        for i in range(len(v)):
            p = shapes[i, slot]
            x, y, z = p[0, :3]
            r = 0 if shapes[i, 0, 0, 0] >= 0 else 1
            j = 1 + r * 4
            h, q, a = rest[slot, j : j + 3]
            part = kind
            if kind == 2 and (p[2, 0] == 1 or p[2, 0] == 5):
                part = 3
            # //#GPT: Redistribute the front panel only, after fit_seat.
            transfer = 0.0
            pad_front = 0.0
            lift_seam = 0.0
            if (
                part == 4
                and not split
                and p[2, 0] == 1
                and p[2, 1] == 5
                and p[2, 2] == 0
            ):
                above = (y - q[1]) / max(0.001, h[1] - q[1])
                seam = (
                    (1.0 - smooth(0.004, 0.064, abs(x)))
                    * smooth(0.29, 0.53, above)
                    * (1.0 - smooth(0.53, 1.04, above))
                )
                lift_seam = 0.063 * seam * smooth(0.08, 1.08, swing(m, 1, 5))
                carry = (
                    0.54
                    * smooth(0.035, 0.28, angles[r, 0])
                    * smooth(0.007, 0.045, abs(x))
                    * (1.0 - smooth(0.68, 1.02, above))
                )
                transfer = p[3, 2] * carry
            if part == 1 and not split and p[2, 1] == 0:
                transfer = 0.65 * smooth(0.035, 0.28, angles[r, 0]) * p[3, 1]
            if part == 4 and split and p[2, 0] == 1 and p[2, 1] == 5 and p[2, 2] == 0:
                above = (y - q[1]) / max(0.001, h[1] - q[1])
                dz = (
                    z
                    - q[2]
                    - (h[2] - q[2]) * max(above, 0.0)
                    - (a[2] - q[2]) * max(0.0, (q[1] - y) / max(0.001, q[1] - a[1]))
                )
                follow = (
                    0.61
                    * advance(angles[r, 0])
                    * smooth(0.007, 0.045, dz)
                    * smooth(0.018, 0.056, abs(x))
                    * (1.0 - smooth(0.81, 1.04, above))
                    * (1.0 - 0.7 * smooth(0.97, 1.66, angles[r, 1]))
                    * (1.0 - 0.44 * smooth(0.75, 0.97, angles[r, 0]))
                )
                slack = 1.0 - smooth(0.235, 0.273, q[1] - a[1])
                pad_front = 0.021 * slack * follow * smooth(0.59, 0.87, above)
                transfer = p[3, 2] * follow
            x, y, z = flex_point(
                part,
                split,
                x,
                y,
                z,
                1.0 - 2.0 * r,
                abs(h[0]),
                h[1],
                h[2],
                abs(q[0]),
                q[1],
                q[2],
                abs(a[0]),
                a[1],
                a[2],
                angles[r, 0],
                angles[r, 1],
                angles[r, 2],
            )
            y += lift_seam
            z += pad_front
            for l in range(4):
                adjust = transfer if l == r else (-transfer if l == 2 else 0.0)
                if part == 1 and not split:
                    adjust = transfer if l == 0 else (-transfer if l == 1 else 0.0)
                w = weights[k] * (p[3, l] + adjust)
                if w > 0:
                    t = m[int(p[2, l])]
                    for axis in range(3):
                        v[i, axis] += w * (
                            x * t[axis, 0]
                            + y * t[axis, 1]
                            + z * t[axis, 2]
                            + t[axis, 3]
                        )
    return v
