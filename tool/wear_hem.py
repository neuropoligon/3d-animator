"""Prepare flexible mail hems in rest space without changing the source asset."""
import logging
import numpy as np
import glb_edit as ge


# //#GPT: Move chest influence to the pelvis only below the belt, preserving limb weights.
def transfer(part, joints):
    names = [n.split(":")[-1].split("_")[-1].lower() for n in part["names"]]
    hip = names.index("hips")
    spine = [i for i,n in enumerate(names) if n in ("spine","spine1","spine2","chest","upperchest")]
    height = joints["spine1"][1] - joints["hips"][1]
    if height <= 1e-6 or not np.isfinite(height):
        return 0
    y = (part["V"][:,1]-joints["hips"][1])/height
    if y.min() > -.15:
        return 0
    fade = np.clip((.65-y)/.85,0,1)
    fade *= fade*(3-2*fade)
    ids, w = part["J"], part["W"]
    target = (ids == hip) & (w > 0)
    amount = np.isin(ids, spine)*w*fade[:,None]
    use = target.any(1) & (amount.sum(1) > 1e-6)
    w[use] -= amount[use]
    w[np.where(use)[0], target[use].argmax(1)] += amount[use].sum(1)
    return int(use.sum())


# //#GPT: Only rewrite weights on explicitly tagged mail in the prepared copy.
def prepare(src, dest):
    from wear_rim_fit import geometry
    if src.resolve() == dest.resolve():
        raise ValueError("isolated copy required")
    doc, views, parts = ge.load(src)
    if not any(m.get("name","").lower().endswith("_mail") for m in doc.get("materials",[])):
        return 0
    try:
        _, joints = geometry(src)
    except np.linalg.LinAlgError as exc:
        raise ValueError("Invalid bind matrix") from exc
    total = 0
    for part in parts:
        mat = part["p"].get("material")
        if mat is None or not doc["materials"][mat].get("name","").lower().endswith("_mail"):
            continue
        attrs = part["p"]["attributes"]
        if "JOINTS_1" in attrs or "targets" in part["p"]:
            continue
        count = transfer(part, joints)
        if count:
            ge.put(doc, views, attrs["WEIGHTS_0"], part["W"], 4)
            total += count
    if total:
        ge.TT.write_glb(dest, doc, views)
        logging.info("SF3D mail hem %s: %d vertices", src.stem, total)
    return total


# //#GPT: Use the same deterministic rest weights for the animation scan and for export.
def prepared(source, output):
    try:
        if prepare(source, output):
            return output
    except (ValueError, KeyError, TypeError, IndexError, OSError) as exc:
        logging.warning("SF3D hem skipped for %s: %s", source.stem, exc)
    return source
