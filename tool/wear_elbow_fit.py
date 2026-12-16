"""Shorten rigid upper-arm shells in the disposable motion preview only."""
import json
import logging
import numpy as np
import glb_edit as ge


# //#GPT: Preserve the shoulder seat. Compress along the arm with a smooth derivative at the start.
def fit_side(parts, origin, elbow, mask):
    delta = elbow - origin
    length = np.linalg.norm(delta)
    if not np.isfinite(length) or length < 1e-6 or not parts:
        return None
    axis = delta / length

    def along(points):
        return (points - origin) @ axis / length

    depth = np.concatenate([along(part["V"]) for part in parts])
    end = depth.max()
    if not (depth.min() < .25 and .93 < np.percentile(depth, 99) and 1 < end < 1.4):
        return None
    # Leave space for the forearm to rotate below the lip.
    start, ramp, limit = .08, .22, .73
    squeeze = (end - limit) / (end - start - ramp / 2)
    for part in parts:
        t = np.maximum(0, along(part["V"]) - start)
        slope = squeeze * np.minimum(1, t / ramp)
        move = np.where(t < ramp, .5 * slope * t, squeeze * (t - ramp / 2))
        part["V"] -= move[:, None] * delta
        part["slope"] = slope
        part["axis"] = axis
    # Mask keys are rest coordinates in millimetres. Keep skin under the last part of the rim.
    distance = along(mask * .001)
    radial = mask * .001 - origin - distance[:, None] * delta
    keep = (distance < limit - .12) | (np.linalg.norm(radial, axis=1) > length * .85)
    return keep, float(end)


# //#GPT: Apply the inverse transpose to normals and the forward transform to tangents.
def write_part(doc, views, part):
    at = part["p"]["attributes"]
    axis, slope = part["axis"], part["slope"]
    ge.put(doc, views, at["POSITION"], part["V"], 3, True)
    for name, size in (("NORMAL", 3), ("TANGENT", 4)):
        if name not in at:
            continue
        data = ge.get(doc, views, at[name], size)
        v = data[:, :3]
        scale = slope / (1 - slope) if size == 3 else -slope
        v += ((v @ axis) * scale)[:, None] * axis
        v /= np.maximum(1e-9, np.linalg.norm(v, axis=1, keepdims=True))
        ge.put(doc, views, at[name], data, size)


# //#GPT: Fit only separate shells bound to the shoulder and upper arm, never articulated sleeves.
def prepare(path):
    with path.open("rb") as stream:
        if stream.read(4) != b"glTF":
            return
    doc, views, parts = ge.load(path)
    if not parts or len(doc["skins"]) != 1 or doc.get("animations"):
        return
    skin = doc["skins"][0]
    bind = ge.get(doc, views, skin["inverseBindMatrices"], 16).reshape(-1, 4, 4)
    joints = np.linalg.inv(bind.transpose(0, 2, 1))[:, :3, 3]
    names = [name.split(":")[-1].split("_")[-1].lower() for name in parts[0]["names"]]
    groups = {}
    seen = set()
    for part in parts:
        p = part["p"]
        attrs = p["attributes"]
        if p.get("targets") or "WEIGHTS_1" in attrs or attrs["POSITION"] in seen:
            return
        seen.add(attrs["POSITION"])
        used = {names[i] for i in np.unique(part["J"][part["W"] > .001])}
        side = next((s for s in ("left", "right") if used and used <= {s+"arm", s+"shoulder"}), None)
        if side is None or side+"forearm" not in names or side+"arm" not in names:
            return
        groups.setdefault(side, []).append(part)
    mask_path = path.with_suffix(".mask.json")
    keys = json.loads(mask_path.read_bytes()) if mask_path.exists() else []
    if any(not isinstance(k, list) or len(k) not in (3, 6) for k in keys):
        return
    mask = np.array([k[:3] for k in keys], dtype=float).reshape(-1, 3)
    keep = np.ones(len(mask), dtype=bool)
    changes = {}
    for side, group in groups.items():
        result = fit_side(group, joints[names.index(side+"arm")], joints[names.index(side+"forearm")], mask)
        if result is not None:
            valid, changes[side] = result
            keep &= valid
            for part in group:
                write_part(doc, views, part)
    if changes:
        ge.TT.write_glb(path, doc, views)
        if not keep.all():
            mask_path.write_bytes(json.dumps([k for k, ok in zip(keys, keep) if ok]).encode())
        logging.info("SF3D elbow clearance %s %s restored=%d", path.name, changes, sum(~keep))
