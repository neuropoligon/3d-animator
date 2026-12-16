"""Fit leg armour and glove rims over their neighbours in the isolated wardrobe."""
import json
import logging
import numpy as np
import glb_edit as ge
import wear_files as wf
import wear_cuff_fit as cuff


# //#GPT: Use the actual bind axes so both sides and non-human proportions work independently.
def geometry(path):
    doc, views, parts = ge.load(path)
    if not parts or len(doc["skins"]) != 1 or any(p["p"].get("targets") for p in parts):
        raise ValueError("unsupported skin")
    matrices = ge.get(doc, views, doc["skins"][0]["inverseBindMatrices"], 16)
    origins = np.linalg.inv(matrices.reshape(-1, 4, 4).transpose(0, 2, 1))[:, :3, 3]
    names = [name.split(":")[-1].split("_")[-1].lower() for name in parts[0]["names"]]
    return np.vstack([p["V"] for p in parts]), dict(zip(names, origins))


# //#GPT: Stop the metal above the measured flare, retaining overlap with the shaft.
def boot_height(shell, boot, knee, foot):
    delta = foot - knee
    length = np.linalg.norm(delta)
    offset = np.zeros_like(shell)
    if not np.isfinite(length) or length < 1e-6:
        return offset
    axis = delta / length
    same = shell[:, 0] * foot[0] > 0
    t = ((shell - knee) / length) @ axis
    v = (boot[boot[:, 0] * foot[0] > 0] - knee) / length
    u = v @ axis
    if same.sum() < 24 or len(u) < 24:
        return offset
    edge = t[same].max()
    top = np.percentile(u, 1)
    if not (.7 < edge < 1.08 and top < edge - .05 and t[same].min() < .5):
        return offset
    r = np.linalg.norm(v - u[:, None] * axis, axis=1)
    near = r[np.abs(u - edge) < .03]
    above = r[np.abs(u - (edge - .10)) < .03]
    if min(len(near), len(above)) < 12 or np.percentile(near, 90) <= 1.35 * np.percentile(above, 90):
        return offset
    # Require two adjacent slices to reject narrow trim or an isolated buckle.
    prev = False
    for z in np.arange(max(.69, top + .055), min(.99, edge + .035), .01):
        shaft = r[(u >= z - .12) & (u <= z - .035)]
        ankle = r[np.abs(u - z) < .02]
        wide = min(len(shaft), len(ankle)) >= 12 and np.percentile(ankle, 90) > 1.3 * np.percentile(shaft, 90)
        if wide and prev:
            limit = max(top + .04, z - .09, edge - .13)
            if limit >= edge:
                break
            # Smooth axial compression keeps the upper rim fixed and never reverses the profile.
            f = np.clip((t[same] - (edge - .36)) / .36, 0, 1)
            offset[same] = ((limit - edge) * f*f*(3 - 2*f))[:, None] * delta
            logging.info("SF3D greave end %.3f -> %.3f, boot top %.3f", edge, limit, top)
            break
        prev = wide
    return offset


# //#GPT: Both faces of a knee plate follow the same smooth displacement field.
def knee_field(depth, directions, axis, lift, lo, hi):
    from scipy.ndimage import gaussian_filter, map_coordinates
    ref = np.eye(3)[np.argmin(np.abs(axis))]
    x = np.cross(axis, ref)
    x /= np.linalg.norm(x)
    angle = np.arctan2(directions @ np.cross(axis, x), directions @ x)
    coords = np.array([(depth - lo) / (hi - lo) * 47, (angle / (2*np.pi) + .5) * 80])
    indices = np.rint(coords).astype(int)
    indices[1] %= 80
    grid = np.zeros((48, 80))
    support = np.zeros_like(grid)
    np.maximum.at(grid, tuple(indices), lift)
    support[tuple(indices)] = 1
    sigma = (.035 * 47 / (hi - lo), 4.)
    def blur(a):
        return gaussian_filter(a, sigma, mode=("constant", "wrap"))
    values = blur(grid) / np.maximum(.12, blur(support))
    return map_coordinates(values, coords, order=1, mode="grid-wrap")


# //#GPT: Measure nearby backing in cylindrical coordinates. Fade before the palm or instep.
def rim(shell, backing, start, end, glove, zone="greave"):
    from scipy.spatial import cKDTree
    axis = end - start
    length = np.linalg.norm(axis)
    result = np.zeros_like(shell)
    if not np.isfinite(length) or length < 1e-6:
        return result
    axis = axis / length
    lo, hi, cap = (.55, 1.12, .05) if glove else (.42, .97, .024)

    if zone == "knee_greave":
        lo, hi, cap = -.1, .29, .026
    elif zone == "knee_cuisse":
        lo, hi, cap = .68, 1.1, .026
    elif zone == "cuisse":
        lo, hi, cap = .4, .99, .018

    def section(points):
        v = (points - start) / length
        t = v @ axis
        use = np.where((t > lo) & (t < hi) & (points[:, 0] * end[0] > 0))[0]
        return use, t[use], v[use] - t[use, None] * axis

    idx, t, radial = section(shell)
    _, u, under = section(backing)
    if min(len(t), len(u)) < 24 or min(t.max(), u.max()) <= max(t.min(), u.min()):
        return result
    # A flared instep inside the rim needs a shorter shell. Radial expansion
    # alone would bend the greave over the foot and pinch the metal lip.
    if not glove and zone == "greave":
        edge = min(t.max(), .94)
        ankle = np.linalg.norm(under[np.abs(u - edge) < .03], axis=1)
        shaft = np.linalg.norm(under[np.abs(u - (edge - .09)) < .04], axis=1)
        if min(len(ankle), len(shaft)) >= 12 and np.percentile(ankle, 90) > 1.35 * np.percentile(shaft, 90):
            logging.info("SF3D rim skipped: flared instep")
            return result
    # Bind bones are often off centre. Estimate the centre from the common rim.
    overlap = under[(u >= t.min() - .02) & (u <= t.max() + .02)]
    if len(overlap) < 20:
        return result
    center = np.percentile(overlap, [4, 96], axis=0).mean(axis=0)
    center -= axis * (center @ axis)

    def polar(v, depth):
        radius = np.linalg.norm(v - center, axis=1)
        direction = (v - center) / np.maximum(radius[:, None], 1e-7)
        return radius, direction, np.column_stack((depth, direction * (.23 if glove else .14)))

    r, directions, coords = polar(radial, t)
    other, _, samples = polar(under, u)
    distance, nearest = cKDTree(samples).query(coords, k=16)
    reach = .085 if glove else .06
    delta = other[nearest] + cap * .46 - r[:, None]
    # Avoid catching toes, buckles and the opposite wall of an open shell.
    weight = np.clip(1 - (distance / reach) ** 2, 0, 1) ** 2
    lift = np.max(np.where(delta < cap * 3, np.clip(delta, 0, cap) * weight, 0), axis=1)
    dist, ids = cKDTree(coords).query(coords, k=24)
    weights = np.exp(-(dist / (reach * .6)) ** 2)
    lift = (lift[ids] * weights).sum(axis=1) / weights.sum(axis=1)
    if zone.startswith("knee_"):
        lift = knee_field(t, directions, axis, lift, lo, hi) * .45
    fade = np.clip(np.minimum(t - lo, hi - t) / .08, 0, 1)
    result[idx] = directions * (length * lift * fade * fade * (3 - 2 * fade))[:, None]
    return result


# //#GPT: Keep a long thigh shell clear of the hinge, including outfits without trousers.
def thigh_end(points, hip, knee):
    delta = knee - hip
    offset = np.zeros_like(points)
    side = points[:, 0] * knee[0] > 0
    if side.sum() < 24 or np.linalg.norm(delta) < 1e-6:
        return offset
    t = (points[side] - hip) @ delta / (delta @ delta)
    end = t.max()
    if not (t.min() < .35 and 1.05 < end < 1.25 and np.percentile(t, 95) > 1):
        return offset
    f = np.clip((t - .36) / (end - .36), 0, 1)
    offset[side] = ((.96 - end) * f*f*(3 - 2*f))[:, None] * delta
    return offset


# //#GPT: This correction follows the skeleton regardless of the adjacent plates.
def fit_thigh(project, shell):
    path = project / ("wear_" + shell.stem + ".clearance.json")
    if path.exists():
        return
    points, joints = geometry(shell)
    offset = np.zeros_like(points)
    masks = []
    for side in ("left", "right"):
        hip, knee = joints[side + "upleg"], joints[side + "leg"]
        move = thigh_end(points, hip, knee)
        if move.any():
            masks.append((hip, knee, points + move))
            offset += move
    rows = pack(points, offset)
    if rows:
        trim_mask(project, shell, masks)
        path.write_bytes(json.dumps(dict(outer="", rim=rows), separators=(",", ":")).encode())
        logging.info("SF3D thigh end %s: %d points", shell.stem, len(rows))


# //#GPT: Recess the end under a separate knee cap, maintaining a small overlap.
def knee_stop(points, cap, start, end, lower):
    delta = end - start
    move = np.zeros_like(points)
    if np.linalg.norm(delta) < 1e-6:
        return move
    side = (start if lower else end)[0]
    ids = points[:, 0] * side > 0
    q = cap[cap[:, 0] * side > 0]
    if ids.sum() < 24 or len(q) < 24:
        return move
    axis = delta / (delta @ delta)
    t = (points[ids] - start) @ axis
    u = (q - start) @ axis
    if not lower:
        t, u = 1 - t, 1 - u
    edge = t.min()
    cover = np.percentile(u, 96)
    if not (-.08 < edge < .18 and .08 < cover < .32 and u.min() < 0 and t.max() > .5):
        return move
    distance = min(.085, (.64 if lower else .79) * cover - edge)
    if distance <= .005:
        return move
    f = np.clip(1 - (t - edge) / .32, 0, 1)
    move[ids] = ((distance if lower else -distance) * f*f*(3 - 2*f))[:, None] * delta
    return move


# //#GPT: Each surface can have several independent neighbours. Leave explicit bakes intact.
def prepare(project, pieces, selected):
    groups = {}
    for p in pieces:
        if p.stem in (selected or []):
            groups.setdefault(wf.fitted_kind(p), []).append(p)
    if len(groups.get("cuisse", [])) == 1:
        try:
            fit_thigh(project, groups["cuisse"][0])
        except (ValueError, KeyError, IndexError, OSError, TypeError, np.linalg.LinAlgError) as exc:
            logging.warning("SF3D thigh skipped: %s", exc)
    pairs = {}
    profiles = {}
    for top, bottom, a, b in (
        ("greave", "footwear", "leg", "foot"), ("glove", "bracer", "forearm", "hand"),
        ("poleyn", "greave", "leg", "foot"), ("poleyn", "cuisse", "upleg", "leg"),
        ("cuisse", "trousers", "upleg", "leg"),
        ("trousers", "brayette", "upleg", "leg"), ("undercloth", "brayette", "upleg", "leg"),
        ("bracer", "glove", "forearm", "hand"),
        ("brayette", "trousers", "upleg", "leg"), ("brayette", "undercloth", "upleg", "leg"),
        ("greave", "poleyn", "leg", "foot"), ("cuisse", "poleyn", "upleg", "leg"),
    ):
        if len(groups.get(top, [])) != 1 or len(groups.get(bottom, [])) != 1:
            continue
        shell, backing = groups[top][0], groups[bottom][0]
        path = project / ("wear_" + shell.stem + ".clearance.json")
        outer, inner = (backing, shell) if bottom in ("poleyn", "glove", "brayette") else (shell, backing)
        # A manual bake may already include both sides of this contact.
        partner = project / ("wear_" + backing.stem + ".clearance.json")
        if path.exists() or partner.exists() or wf.layer_value(outer) <= wf.layer_value(inner):
            continue
        if bottom == "footwear" and wf.open_shoe(backing):
            continue
        try:
            points, joints = geometry(shell)
            under, other = geometry(backing)
            offset = np.zeros_like(points)
            masks = []
            for side in ("left", "right"):
                keys = [side + a, side + b]
                if any(k not in joints or k not in other or np.linalg.norm(joints[k]-other[k]) > .001 for k in keys):
                    continue
                start, end = (joints[k] for k in keys)
                if "brayette" in (bottom, top):
                    tuck = bottom == "brayette"
                    mail, cloth = (under, points) if tuck else (points, under)
                    profile = cuff.waist_profile(mail, cloth, joints, tuck)
                    if profile:
                        profiles.setdefault(path, {})[backing.stem] = profile
                        logging.info("SF3D waist %s with %s", shell.stem, backing.stem)
                    break
                if bottom == "glove":
                    shift = cuff.wrist(points, under, start, end)
                    if shift.any():
                        offset += shift
                        masks.append((start, end, points + shift))
                    continue
                if bottom == "poleyn":
                    lower = top == "greave"
                    stop = knee_stop(points, under, start, end, lower)
                    if stop.any():
                        offset += stop
                        masks.append((end, start, points + stop) if lower else (start, end, points + stop))
                    continue
                if top == "greave":
                    height = boot_height(points, under, start, end)
                    if height.any():
                        offset += height
                        masks.append((start, end, points + height))
                        continue
                zone = "knee_" + bottom if top == "poleyn" else top
                # //#GPT: A long gauntlet overlaps a shortened bracer. Allow extra room only at that cuff.
                lift = rim(points, under, start, end, top == "glove", zone)
                if top == "glove" and lift.any() and cuff.wrist(under, points, start, end).any():
                    lift *= 1.35
                offset += lift
            rows = pack(points, offset)
            if rows:
                if masks:
                    trim_mask(project, shell, masks)
                pairs.setdefault(path, {})[backing.stem] = rows
                logging.info("SF3D rim %s with %s: %d points", shell.stem, backing.stem, len(rows))
        except (ImportError, ValueError, KeyError, IndexError, OSError, TypeError, np.linalg.LinAlgError) as exc:
            logging.warning("SF3D rim skipped for %s: %s", shell.stem, exc)
    import wear_shell_fit
    wear_shell_fit.add_profiles(project, groups, profiles, geometry)
    for path, mappings in profiles.items():
        path.write_bytes(json.dumps(dict(profiles=mappings)).encode())
    for path, mappings in pairs.items():
        name = next(iter(mappings))
        data = dict(outer=name, rim=mappings[name]) if len(mappings) == 1 else dict(pairs=mappings)
        path.write_bytes(json.dumps(data, separators=(",", ":")).encode())


# //#GPT: Restore skin on the shortened end. Never write into a source mask.
def trim_mask(project, shell, axes):
    path = project / ("wear_" + shell.stem + ".mask.json")
    if not path.is_file() or path.resolve() == shell.with_suffix(".mask.json").resolve():
        return
    rows = json.loads(path.read_bytes())
    if not rows or any(len(row) not in (3, 6) for row in rows):
        return
    pos = np.array([row[:3] for row in rows]) * .001
    keep = np.ones(len(rows), dtype=bool)
    for start, end, points in axes:
        axis = end - start
        axis = axis / (axis @ axis)
        t = (points[points[:, 0]*end[0] > 0] - start) @ axis
        keep &= (pos[:, 0]*end[0] <= 0) | ((pos - start) @ axis < np.percentile(t, 96) - .025)
    path.write_bytes(json.dumps([row for row, use in zip(rows, keep) if use]).encode())


# //#GPT: Match rest positions across material seams and Godot vertex reordering.
def pack(points, offset):
    active = np.linalg.norm(offset, axis=1) > .00005
    if not active.any():
        return []
    # Vector3 uses float32 multiplication and rounds halfway away from zero.
    scaled = points[active].astype(np.float32) * np.float32(10000)
    keys = (np.sign(scaled) * np.floor(np.abs(scaled).astype(float) + .5)).astype(int)
    _, indices = np.unique(keys, axis=0, return_index=True)
    moves = np.round(offset[active].astype(float), 6)
    return [keys[i].tolist() + moves[i].tolist() for i in indices]
