"""Fit registered armour to the hero's lining, independently at every evolution anchor."""

import numpy as np
from armor_sections import Sections, displacement, protect_hinge
from evolution_sleeve import adjust
from torso_fit import normals, unit

# Per slot: nominal gap in world mm, maximum travel in one pass, underlying surface.
# Two-piece knee protection can occupy the same runtime slot as the greave.
RULES = {
    "plate": (20, 38, "body"),
    # Includes the cuirass and the shirt under the belt.
    "belt": (32, 46, "body"),
    "pauldron": (19, 17, "shirt"),
    "cuff": (12, 12, "body"),
    "cuisse": (12, 12, "pants"),
    "greave": (13, 14, "pants"),
    "shoe": (10, 9, "body"),
    "helmet": (11, 8, "body"),
}
RIG_MM = 1800.0


# //#GPT: The shader tucks the sleeve under the cuff and compresses the shirt
# under a plate. Measure a copy, never bake those offsets into the body twice.
def lining(slot, data, rest):
    q = data.copy()
    p = q[:, :, 0, :3]
    if slot == "shirt":
        wrist = rest[:, 15]
        along = abs(p[:, :, 0]) - wrist[:, 0]
        edge = np.clip((along + 0.095) / 0.110, 0, 1)
        edge = edge * edge * (3 - 2 * edge)
        p[:, :, 1] -= (p[:, :, 1] - wrist[:, 1]) * 0.28 * edge
        p[:, :, 2] -= (
            (p[:, :, 2] - wrist[:, 2] - 0.28 * along) * 0.28 + 0.28 * 0.049
        ) * edge
        p[:, :, 0] -= np.sign(p[:, :, 0]) * 0.049 * edge
    adjust(slot, q, rest)
    if slot in ("body", "shirt"):
        c = np.where(q[:, :, 0, 3] == -2, -1 - q[:, :, 1, 3], 0)
        p[:, :, 2] += (-0.02652 - p[:, :, 2]) * c
        p[:, :, 1] += (
            ((1.43 + np.array([0, 0.03, 0.07, 0, 0.03])) / 1.885302 - p[:, :, 1])
            * c
            * 0.34
        )
    return q


def geometry(chunks):
    vertices, faces, offset = [], [], 0
    for part, raw, v in chunks:
        faces.append(
            np.frombuffer(raw, "<i4", offset=20 * len(v)).reshape(-1, 3) + offset
        )
        vertices.append(v)
        offset += len(v)
    return np.concatenate(vertices), np.concatenate(faces)


# //#GPT: Use the same anatomical axes on either side, independent of GLB name,
# primitive order or the number of buckles and trim meshes.
def frame(slot, r, sign):
    joint = 1 if sign > 0 else 5
    arm = 13 if sign > 0 else 37
    if slot in ("plate", "belt"):
        return [1, 0, 2], r[[0, 9, 10, 11, 31]], 11
    if slot == "helmet":
        return [1, 0, 2], np.array([r[32]]), 32
    if slot == "shoe":
        path = r[[joint + 2, joint + 3]].copy()
        path[:, 1] = r[joint + 2, 1] * 0.54
        return [2, 0, 1], path, joint + 2
    if slot in ("pauldron", "cuff"):
        start = arm + int(slot == "cuff")
        return [0, 1, 2], r[start : start + 2], start
    return [1, 0, 2], r[joint : joint + 3], joint + int(slot == "greave")


def sides(slot):
    return [0] if slot in ("plate", "helmet", "belt") else [1, -1]


def section(slot, r, sign, shell, tris, layer, faces, pitch=10.0):
    axes, path, _ = frame(slot, r, sign)
    use = sign * shell[:, 0] >= 0
    if not use.any():
        return None
    local = shell[use][:, axes].copy()
    grid = Sections(path[:, axes], local, pitch)
    inner = grid.cast(shell[tris[use[tris].all(1)]][:, :, axes])
    lo = local[:, 0].min()
    hi = local[:, 0].max()
    src = layer[:, axes]
    heights = src[faces, 0]
    keep = (heights.max(1) >= lo) & (heights.min(1) <= hi)
    if sign:
        keep &= sign * layer[faces, 0].mean(1) > 0
    under = grid.cast(src[faces[keep]])
    valid = np.isfinite(under) & np.isfinite(inner)
    gap = np.subtract(inner, under, out=np.full_like(inner, np.nan), where=valid)
    # Reject rays reaching a neighbouring limb across an opening.
    gap[(gap < -50) | (gap > 110)] = np.nan
    return grid, gap, use, axes, local


# //#GPT: Correct the whole stack at once. No scaling along the bone, no change
# to weights, topology or UVs. Inner and outer walls share radial offsets.
def solve(slot, shell, tris, layer, faces, rest, target, mm):
    values = []
    limit = RULES[slot][1]
    for k in range(5):
        original = shell[:, k, 0, :3].copy()
        points = original.astype(float) * mm
        support = layer[:, k, 0, :3].astype(float) * mm
        for sign in sides(slot):
            result = section(slot, rest[k] * mm, sign, points, tris, support, faces)
            if result is None:
                continue
            grid, gap, use, axes, local = result
            if not np.isfinite(gap).any():
                raise ValueError(f"No support for {slot} at {k}/{sign}")
            change = displacement(gap, target, limit)
            if slot in ("cuisse", "greave"):
                change = protect_hinge(gap, change, target)
            grid.move(local, change)
            # //#GPT: The hanging mail follows the thighs below the pelvis.
            # Do not shrink it to a cross section of the narrower torso.
            hip = rest[k, 0, 1] * mm
            if slot == "plate" and local[:, 0].min() < hip:
                t = np.clip((local[:, 0] - hip) / 68, 0, 1)
                base = points[use][:, axes[1:]]
                local[:, 1:] = (
                    base + (local[:, 1:] - base) * (t * t * (3 - 2 * t))[:, None]
                )
            if slot == "shoe":
                floor = points[use, 1]
                local[:, 2] = floor + (local[:, 2] - floor) * np.clip(
                    (floor - 3) / 40, 0, 1
                )
            points[use] = local[:, np.argsort(axes)]
            actual = section(slot, rest[k] * mm, sign, points, tris, support, faces)[1]
            values.append(
                (k, sign, round(np.nanmedian(gap), 2), round(np.nanmedian(actual), 2))
            )
        q = shell[:, k]
        q[:, 0, :3] = points / mm
        q[:, 1, :3] = unit(
            q[:, 1, :3] + normals(q[:, 0, :3], tris) - normals(original, tris)
        )
    return values


def fit(chunks, rest, mm=RIG_MM, targets=None):
    if not np.isfinite(mm) or mm <= 0:
        raise ValueError("Invalid rig scale")
    custom = targets if targets is not None else {}
    if not isinstance(custom, dict) or set(custom) - set(RULES):
        raise ValueError("Unknown clearance slot")
    groups = {}
    for chunk in chunks:
        groups.setdefault(chunk[0]["slot"], []).append(chunk)
    layers = {}
    for slot in ("body", "shirt", "pants"):
        vertices, faces = geometry(groups[slot])
        layers[slot] = lining(slot, vertices, rest), faces
    report = {}
    for slot, (default, _, source) in RULES.items():
        if slot not in groups:
            continue
        target = float(custom.get(slot, default))
        if not 0 <= target <= 60:
            raise ValueError(f"Bad clearance for {slot}")
        shell, tris = geometry(groups[slot])
        results = solve(slot, shell, tris, *layers[source], rest, target, mm)
        report[slot] = {"target_mm": target, "layer": source, "anchors": results}
        start = 0
        for part, _, q in groups[slot]:
            q[:] = shell[start : start + len(q)]
            start += len(q)
        print("ARMOR_MM", slot, target, np.round(np.mean(results, 0)[2:], 2))
    return report
