"""Smooth the flexible shoulder skirt of generated mail only, in the export copy."""
import numpy as np
from scipy.sparse import coo_matrix
import glb_edit as ge


# //#GPT: Weld UV twins and spread motion across the mantle without pulling the hood off the head.
def drape(part, neck, span):
    v = part["V"]
    _, idx, inv = np.unique(np.rint(v * 1e5), axis=0, return_index=True, return_inverse=True)
    inv = inv.ravel()
    pos = v[idx].astype(float)
    radial = pos[:, [0, 2]] - neck[[0, 2]]
    radius = np.linalg.norm(radial, axis=1)
    strength = np.clip((radius / span - .21) / .16, 0, 1)
    strength *= np.clip((.14 - (pos[:, 1] - neck[1]) / span) / .15, 0, 1)
    if np.count_nonzero(strength) < 20:
        return 0
    f = inv[part["F"]]
    a, b = f.ravel(), np.roll(f, 1, axis=1).ravel()
    adj = coo_matrix((np.ones(len(a)), (a,b)), shape=(len(pos),)*2).tocsr()
    adj = adj.maximum(adj.T)
    adj.data.fill(1)
    avg = adj.multiply(1 / np.maximum(1, adj.sum(axis=1).A)).tocsr()
    weights = np.zeros((len(pos), len(part["names"])))
    np.add.at(weights, (np.arange(len(pos))[:, None], part["J"][idx]), part["W"][idx])
    smooth = pos.copy()
    for _ in range(16):
        weights += .63 * strength[:, None] * (avg @ weights - weights)
        smooth += .52 * strength[:, None] * (avg @ smooth - smooth)
    delta = smooth - pos
    # Keep the outer silhouette: relaxation must not draw the mail into the shirt.
    out = radial / np.maximum(radius[:, None], 1e-8)
    inward = np.minimum(0, (delta[:, [0,2]] * out).sum(1))
    delta[:, [0,2]] += out * (-inward + .018 * span * strength)[:, None]
    delta *= np.minimum(1, .028 * span / np.maximum(np.linalg.norm(delta,axis=1),1e-8))[:,None]
    ids = np.argsort(-weights, axis=1)[:, :4]
    keep = np.take_along_axis(weights, ids, axis=1)
    active = (strength[inv] > 0) & (keep.sum(1)[inv] > 0)
    part["V"][active] = (pos + delta)[inv[active]]
    part["J"][active] = ids[inv[active]]
    part["W"][active] = (keep / np.maximum(keep.sum(1)[:,None],1e-8))[inv[active]]
    return int(active.sum())


# //#GPT: Do not rewrite shared buffers or materials on imported rigid armour.
def prepare(source, dest):
    from wear_rim_fit import geometry
    if source.resolve() == dest.resolve():
        raise ValueError("isolated copy required")
    doc, buffers, parts = ge.load(source)
    if len(parts) != 1:
        return 0
    part = parts[0]
    prim = part["p"]
    if prim.get("targets") or "material" not in prim or not doc["materials"][prim["material"]].get("name","").endswith("_mail"):
        return 0
    _, joints = geometry(source)
    if not all(name in joints for name in ("leftarm","rightarm","neck")):
        return 0
    span = np.linalg.norm(joints["leftarm"] - joints["rightarm"])
    if span < 1e-6 or len(part["names"]) < 4:
        return 0
    count = drape(part, joints["neck"], span)
    if count:
        normals, _ = ge.welded_normals(part["V"],part["F"])
        ge.save(dest,doc,buffers,parts,normals)
    return count
