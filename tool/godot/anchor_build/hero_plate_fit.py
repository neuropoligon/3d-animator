"""Fitting profile for the hero_goblin_undercloth armour on SF3D evolution anchors."""

import numpy as np
from torso_fit import step


def rigid(q, bone):
    q[:, 2:] = 0
    q[:, 2, 0] = bone
    q[:, 3, 0] = 1


# //#GPT: Map the goblin's waist, chest, shoulder and collar to each target chain.
def chest(q, p, rest, wide, slim, belt, mail=False):
    x, y, z = p.T
    hip = rest[0, 1]
    shoulder = rest[13, 1]
    levels = [442, 510, 550, 616, 690, 760, 810]
    height = np.interp(
        y,
        levels,
        [
            hip - 57,
            hip + 5,
            hip + 42,
            rest[10, 1],
            rest[11, 1],
            shoulder + 12,
            shoulder + 81,
        ],
    )
    width = np.interp(y, levels, [1.36, 1.31, 1.23, 1.27, 1.23, 1.19, 1.1])
    width *= 1 + wide * 0.12 - slim * 0.135
    depth = np.interp(y, levels, [1.32, 1.31, 1.28, 1.16, 1.105, 1.1, 1.08])
    depth *= 1 + wide * 0.11 - slim * 0.075
    mid = (
        np.interp(y, levels, [-32, -25, -18, -17, -17, -19, -25])
        + wide * np.interp(y, [510, 700, 780], [24, 12, 2])
        - slim * 6
    )
    origin = np.interp(y, levels, [-20, -14, -4, -1, -8, -7, -13])
    if belt:
        width *= 0.955
        depth *= 0.989 + 0.135 * step(0, 51, z)
        origin = -1
    q[:, 0, :3] = np.column_stack((x * width, height, mid + (z - origin) * depth))
    rigid(q, 11)
    if not mail:
        return
    # Only the mail skirt may turn with the hips. Its upper edge moves
    # in the same frame as the shell, buckles and belt.
    offset = height - hip
    back = step(-26, -86, q[:, 0, 2])
    q[:, 0, 2] -= 12 * back * step(-65, -22, offset) * step(34, 0, offset)
    loose = step(22, -46, offset)
    fall = step(22, -54, offset)
    left = step(-46, 46, x)
    follow = fall * (0.11 + 0.42 * step(0, 68, abs(x)))
    under = offset < 22
    q[under, 2] = [0, 11, 1, 5]
    q[under, 3] = np.column_stack(
        [
            loose * (0.925 - follow),
            1 - 0.925 * loose,
            loose * left * follow,
            loose * (1 - left) * follow,
        ]
    )[under]


# //#GPT: Preserve each hard piece as a separate surface; keep knee caps on the hinge.
def leg(q, p, rest, side, wide, slim, item):
    x, y, z = p.T
    thigh = 1 if side > 0 else 5
    top, knee, ankle = rest[thigh : thigh + 3]
    height = np.interp(
        y, [-16, 46, 275, 428, 480], [-3, ankle[1], knee[1], top[1], top[1] + 48]
    )
    dx = np.interp(y, [46, 170, 275, 360, 428], [131, 115, 105, 82, 60])
    dz = np.interp(y, [46, 130, 220, 275, 350, 428], [-53, -43, -27, 8, -2, -12])
    base = np.array([ankle, knee, top])
    tx = np.interp(height, base[:, 1], abs(base[:, 0]))
    tz = np.interp(height, base[:, 1], base[:, 2])
    if item.startswith("boot"):
        tx = abs(ankle[0])
        tz = ankle[2]
        dx = 131
        dz = -53
        height = (y + 12) * 1.12 - 3
        scale = 1.16 - 0.07 * slim + 0.06 * wide
        depth = 1.12
        rigid(q, thigh + 2)
    else:
        scale = np.interp(
            y, [60, 170, 260, 350, 450], [1.22, 1.31, 1.26, 1.19, 1.20]
        ) * (1 + 0.11 * wide - 0.12 * slim)
        depth = scale
        rigid(q, thigh if item == "cuisse" else thigh + 1)
        if item == "cuisse":
            tz += 9
            tx -= 4
            # Close the inner return around the padded thigh. Leave the knee cup
            # and outer face on their original axes and preserve the rolled lip.
            inner = step(69, 18, tx + (abs(x) - dx) * scale)
            rise = height - knee[1]
            inner *= step(190, 105, rise) * step(43, 82, rise)
            tx += (7 + 3 * wide - 3 * slim) * inner * step(104, 60, rise)
            depth = scale * (1 - (0.13 - 0.10 * slim) * inner * step(0, -42, z - dz))
        if item == "poleyn":
            rigid(q, thigh)
            q[:, 2, 1] = thigh + 1
            q[:, 3, 0] = 0.5
            q[:, 3, 1] = 0.5
            tz += 6
        if item == "greave":
            tz += np.interp(y, [57, 110, 210], [0, 2, 10])
            height += 10 * step(180, 254, y)
    q[:, 0, :3] = np.column_stack(
        (side * (tx + (abs(x) - dx) * scale), height, tz + (z - dz) * depth)
    )


def arm_piece(q, p, rest, side, wide, slim, item):
    x, y, z = p.T
    j = 13 if side > 0 else 37
    arm, elbow, wrist = rest[j : j + 3]
    if item == "bracer":
        t = (abs(x) - 251) / 114
        pos = elbow + (wrist - elbow) * t[:, None]
        # The flared elbow guard must stay outside the breastplate on a cross-body swing.
        flare = 1 - step(0.11, 0.58, t)
        scale = (1.32 + wide * 0.18 - slim * 0.22) * (1 - (0.16 + 0.11 * wide) * flare)
        pos[:, 1] += (y - (725 + 5 * t)) * scale + 5
        pos[:, 2] += (z - (-36 + 25 * t)) * scale - (6 + wide * 7) * flare
        rigid(q, j + 1)
    else:
        scale = 1.28 + 0.18 * wide - 0.15 * slim
        pos = arm + (p - [121 * side, 761, -31]) * scale
        pos[:, 1] += 29 + 8 * wide
        pos[:, 0] += side * (8 + 9 * wide)
        # Drive the shoulder cup mostly from the clavicle to limit twisting.
        rigid(q, j - 1)
        q[:, 2, 1] = j
        q[:, 3, 1] = 0.44
        q[:, 3, 0] = 0.56
    q[:, 0, :3] = pos


# //#GPT: Both thigh guards share one mesh in the leather set. Map each half to
# its own femur and use the same section centres for straps, plates and rivets.
def leather_thigh(q, p, rest, wide, slim):
    x, y, z = p.T
    sign = np.sign(x)
    bone = np.where(x > 0, 1, 5)
    top = rest[bone]
    knee = rest[bone + 1]
    u = (y - 348) / 160
    # The upper inside edge ends below the crotch. Buckles use the same local cut.
    rim = step(66, 22, abs(x))
    fold = step(20, -35, z) * np.maximum(1 - u, 0) ** 1.25
    # Keep the outside panel full length. Reserve the groin and the knee fold
    # only along the inside return and the straps, not across the whole guard.
    fraction = 0.095 + (0.855 - 0.235 * rim) * u + 0.093 * fold
    tucked = 0.18 + 0.38 * u + 0.232 * fold
    fraction += (tucked - fraction) * step(45, 22, abs(x))
    # Cut the top front corner where a raised knee meets the waistband.
    fraction -= 0.09 * (1.0 - 0.85 * slim) * step(0.56, 0.96, u) * step(1.0, 23.0, z)
    centre = knee + (top - knee) * fraction[:, None]
    axis = np.interp(y, [348, 390, 430, 480, 508], [63, 62, 58, 51, 48])
    depth = np.interp(y, [348, 390, 430, 480, 508], [-23, -19, -18, -17, -17])
    scale = (1.55 + 0.16 * wide - 0.14 * slim) * (1.0 - 0.055 * u)
    rim_weight = step(0.48, 1.0, fraction)
    centre[:, 0] += sign * ((abs(x) - axis) * scale - 10 + 2 * wide + 3 * u - 4 * rim)
    centre[:, 2] += (z - depth) * scale - 6
    # Take up the clearance behind the thigh on the return and the straps together.
    back = step(-5, -50, z - depth)
    centre[:, 2] += (11 + 4 * wide) * (1 - 0.75 * rim_weight) * back
    centre[:, 2] += (5 + 2 * slim) * back * step(0.04, 0.28, u) * step(0.90, 0.64, u)
    middle = step(0.14, 0.58, u) * step(0.78, 0.56, u)
    centre[:, 2] -= 7 * middle * step(12, 31, z - depth) * step(42, 62, abs(x))
    centre[:, 2] += (3 - 2 * slim) * middle * back * step(30, 48, abs(x))
    centre[:, 0] += sign * step(55, 24, abs(x)) * (2 + 5 * back) * step(0.60, 0.12, u)
    q[:, 0, :3] = centre
    rigid(q, bone)
    q[:, 2, 1] = 0
    q[:, 3, 1] = 0.43 * rim_weight
    q[:, 3, 0] = 1 - q[:, 3, 1]


# //#GPT: The five poses share the same mesh indices. Only bind positions and weights vary.
def shape(p, rest, k, item, *, mail=False):
    wide = (0, 0.5, 1, 0, 0)[k]
    slim = (0, 0, 0, 0.5, 1)[k]
    q = np.zeros((len(p), 4, 4), dtype="f")
    q[:, 0:2, 3] = -1
    side = 1 if p[:, 0].mean() > 0 else -1
    if item == "cuisse_leather":
        leather_thigh(q, p, rest, wide, slim)
    elif item == "character_hero_02":
        # The short cuirass ends behind the belt and rises above the mail collar.
        ref = p.copy()
        ref[:, 1] = np.interp(
            p[:, 1], [541, 616, 690, 760, 822], [528, 616, 690, 760, 810]
        )
        chest(q, ref, rest, wide, slim, False)
    elif item == "character_hero_03":
        ref = (p - [150 * side, 741, -31]) * [0.56, 0.72, 0.79] + [136 * side, 742, -31]
        arm_piece(q, ref, rest, side, wide, slim, "pauldron")
        q[:, 0, 1] -= 6 * wide
        q[:, 3, 1] = 0.63
        q[:, 3, 0] = 1 - q[:, 3, 1]
    elif item == "character_hero_06":
        ref = p.copy()
        ref[:, 0] = side * (255 + (abs(p[:, 0]) - 243) * 0.86)
        arm_piece(q, ref, rest, side, wide, slim, "bracer")
    elif item == "character_hero_14":
        leg(q, p, rest, side, wide, slim, "greave")
        thigh = 1 if side > 0 else 5
        # //#GPT: Lower the rear lip below the knee fold while retaining the
        # articulated front cup. Keep the ankle flare overlapping the boot.
        ankle, knee = rest[thigh + 2], rest[thigh + 1]
        length = knee[1] - ankle[1]
        u = (q[:, 0, 1] - ankle[1]) / length
        axis = ankle + u[:, None] * (knee - ankle)
        dx = (q[:, 0, 0] - axis[:, 0]) * side
        dz = q[:, 0, 2] - axis[:, 2]
        front = step(-48, 21, dz)
        rear = 1 - front
        # The integrated knee cup sits above the hinge. Register both rims
        # on the shin before applying the radial clearance pass.
        t = (p[:, 1] - 70.0) / 239.0
        along = 0.105 + t * (1.035 - 0.28 * rear)
        along -= 0.054 * step(-25, -55, dz) * step(0.60, 1.0, t)
        pos = ankle + along[:, None] * (knee - ankle)
        blend = step(0.13, 0.68, u)
        scale = 1 - blend * (0.16 - 0.045 * wide + 0.054 * slim)
        # The inside of the raised side rib runs closer to the calf than its rim.
        rib = step(10, 30, dx) * step(54, 18, abs(dz)) * step(1.0, 0.79, along)
        pos[:, 0] += side * (dx * scale + blend * (3 + 7 * rib))
        relief = step(0.58, 0.88, along) * step(10, -18, dz)
        pos[:, 0] += side * 8 * relief * np.clip(dx / 32, -1, 1)
        pos[:, 2] -= 9 * slim * relief * step(-14, -38, dz)
        pos[:, 2] += dz * (1 - blend * (0.11 + 0.04 * slim))
        pos[:, 2] += np.interp(u, [0.0, 0.48, 0.85, 1.10], [-9, -9, 1, 15])
        cap = step(222, 292, p[:, 1]) * front
        pos[:, 1] += 3 * cap
        pos[:, 2] += 7 * cap
        q[:, 0, :3] = pos
        q[:, 2, 1] = thigh
        q[:, 3, 1] = 0.42 * cap
        q[:, 3, 0] = 1 - q[:, 3, 1]
    elif item == "character_hero_16":
        leg(q, p, rest, side, wide, slim, "boot")
    elif item in ("cuirass_plate_mail", "belt_knight3"):
        chest(q, p, rest, wide, slim, item == "belt_knight3", mail)
    elif item in ("bracer", "pauldron"):
        arm_piece(q, p, rest, side, wide, slim, item)
    elif item in ("helmet", "helmet_pack_02"):
        scale = 1.04 - 0.20 * wide - 0.015 * slim
        q[:, 0, :3] = (
            (p - [0, 814, 12]) * [scale, scale, scale]
            + rest[32]
            + [0, 5, 35 - 14 * wide]
        )
        rigid(q, 32)
    else:
        leg(q, p, rest, side, wide, slim, item)
    q[:, 0, :3] *= 0.001
    return q
