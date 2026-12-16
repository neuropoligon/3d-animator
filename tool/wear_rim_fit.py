"""Fit greave and glove rims over their neighbours in the isolated wardrobe."""
import json
import logging
import numpy as np
import glb_edit as ge
import wear_files as wf


# //#GPT: Use the actual bind axes so both sides and non-human proportions work independently.
def geometry(path):
    doc, views, parts = ge.load(path)
    if not parts or len(doc["skins"]) != 1 or any(p["p"].get("targets") for p in parts):
        raise ValueError("unsupported skin")
    matrices = ge.get(doc, views, doc["skins"][0]["inverseBindMatrices"], 16)
    origins = np.linalg.inv(matrices.reshape(-1, 4, 4).transpose(0, 2, 1))[:, :3, 3]
    names = [name.split(":")[-1].split("_")[-1].lower() for name in parts[0]["names"]]
    return np.vstack([p["V"] for p in parts]), dict(zip(names, origins))


# //#GPT: Measure nearby backing in cylindrical coordinates. Fade before the palm or instep.
def rim(shell, backing, start, end, glove):
    from scipy.spatial import cKDTree
    axis = end - start
    length = np.linalg.norm(axis)
    result = np.zeros_like(shell)
    if not np.isfinite(length) or length < 1e-6:
        return result
    axis = axis / length
    lo, hi, cap = (.55, 1.12, .05) if glove else (.42, .97, .024)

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
    if not glove:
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
    fade = np.clip(np.minimum(t - lo, hi - t) / .08, 0, 1)
    result[idx] = directions * (length * lift * fade * fade * (3 - 2 * fade))[:, None]
    return result


# //#GPT: Match rest positions across material seams and Godot vertex reordering.
def prepare(project, pieces, selected):
    groups = {}
    for p in pieces:
        if p.stem in (selected or []):
            groups.setdefault(wf.fitted_kind(p), []).append(p)
    for top, bottom, a, b in (("greave", "footwear", "leg", "foot"), ("glove", "bracer", "forearm", "hand")):
        if len(groups.get(top, [])) != 1 or len(groups.get(bottom, [])) != 1:
            continue
        shell, backing = groups[top][0], groups[bottom][0]
        path = project / ("wear_" + shell.stem + ".clearance.json")
        if path.exists() or wf.layer_value(shell) <= wf.layer_value(backing):
            continue
        if bottom == "footwear" and wf.open_shoe(backing):
            continue
        try:
            points, joints = geometry(shell)
            under, other = geometry(backing)
            offset = np.zeros_like(points)
            for side in ("left", "right"):
                keys = [side + a, side + b]
                if any(k not in joints or k not in other or np.linalg.norm(joints[k]-other[k]) > .001 for k in keys):
                    continue
                offset += rim(points, under, joints[keys[0]], joints[keys[1]], top == "glove")
            active = np.linalg.norm(offset, axis=1) > .00005
            if not active.any():
                continue
            keys = np.rint(points[active].astype(float) * 10000).astype(int)
            _, indices = np.unique(keys, axis=0, return_index=True)
            moves = np.round(offset[active].astype(float), 6)
            rows = [keys[i].tolist() + moves[i].tolist() for i in indices]
            path.write_bytes(json.dumps(dict(outer=backing.stem, rim=rows), separators=(",", ":")).encode())
            logging.info("SF3D rim %s over %s: %d points", shell.stem, backing.stem, len(rows))
        except (ImportError, ValueError, KeyError, IndexError, OSError, TypeError, np.linalg.LinAlgError) as exc:
            logging.warning("SF3D rim skipped for %s: %s", shell.stem, exc)
