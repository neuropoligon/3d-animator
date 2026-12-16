"""Conform horizontal straps to the mail in the motion preview only."""
from pathlib import Path
import logging
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree
import glb_edit as ge


# //#GPT: weld UV splits when distinguishing a belt from vertical shoulder straps.
def components(part):
    _, ids = np.unique(part["V"].round(5), axis=0, return_inverse=True)
    ids = ids.ravel()
    f = ids[part["F"]]
    graph = coo_matrix((np.ones(f.size), (f.ravel(), np.roll(f, 1, 1).ravel())),
                       shape=(ids.max()+1,)*2)
    count, labels = connected_components(graph, directed=False)
    for i in range(count):
        yield np.flatnonzero(labels[ids] == i)


# //#GPT: keep strap thickness and buckle relief by sharing a displacement across each cross-section.
def conform(strap, idx, mail, hardware, plates):
    belt = strap["V"][idx]
    width, height, depth = np.ptp(belt, axis=0)
    if len(idx) < 20 or width < 4*height or depth < width*.25 or height <= 0:
        return 0
    y = np.mean(belt[:, 1])
    sheet = mail["V"]
    band = sheet[np.abs(sheet[:, 1]-y) < height*.6]
    if len(band) < 24 or width < np.ptp(band[:, 0])*.65:
        return 0
    centre = (band.max(0)+band.min(0))[[0, 2]]*.5
    def polar(v):
        xz = v[:, [0, 2]] - centre
        radius = np.linalg.norm(xz, axis=1)
        return xz / np.maximum(radius[:, None], 1e-8), radius
    axes, radii = polar(belt)
    support = np.vstack([band]+[p["V"][np.abs(p["V"][:, 1]-y)<height*.6] for p in plates])
    dirs, lengths = polar(support)
    # Bound memory on dense generated belts. Use one sample per angular cell.
    samples = axes
    if len(axes) > 1024:
        angle = np.arctan2(axes[:, 1], axes[:, 0])
        samples = axes[np.unique(np.round(angle * 160), return_index=True)[1]]
    gap = np.zeros(len(samples))
    for i, axis in enumerate(samples):
        match = dirs @ axis > .997
        nearby = axes @ axis > .999
        if match.any() and nearby.any():
            gap[i] = radii[nearby].min() - np.quantile(lengths[match], .85) - .005*width
    blend = np.exp(120*(samples @ samples.T-1))
    move = np.clip(blend @ gap / blend.sum(1), 0, width*.15)
    if move.max() < width*.015:
        return 0
    tree = cKDTree(belt)
    work = [(strap, idx)]
    for detail in hardware:
        for group in components(detail):
            if tree.query(detail["V"][group])[0].max() < width*.055:
                work.append((detail, group))
    source = cKDTree(sheet)
    count = 0
    for part, group in work:
        v = part["V"][group]
        direction, _ = polar(v)
        amount = np.zeros(len(group))
        for start in range(0, len(group), 512):
            chunk = direction[start:start+512]
            k = np.exp(180*(chunk @ samples.T-1))
            amount[start:start+len(chunk)] = k @ move / np.maximum(k.sum(1), 1e-12)
        # Keep extra space at the flanks, where raised shoulders pull the mail sideways.
        amount = np.maximum(0, amount-width*.055*np.abs(direction[:, 0])**8)
        delta = amount[:, None]*direction
        if part is not strap:
            delta[:] = delta.mean(0) - direction.mean(0)*min(width*.003,amount.mean())
        v[:, [0, 2]] -= delta
        part["V"][group] = v
        # Interpolate dominant influences from nearby mail while preserving the original anchors.
        dist, near = source.query(v, k=8)
        weights = 1/(dist**2 + (width*.01)**2)
        weights /= weights.sum(1, keepdims=True)
        for i, vertex in enumerate(group):
            t = min(1., amount[i]/(.05*width))
            if t <= 0:
                continue
            w = np.zeros(len(part["names"]))
            np.add.at(w, part["J"][vertex], (1-t)*part["W"][vertex])
            np.add.at(w, mail["J"][near[i]], t*weights[i, :, None]*mail["W"][near[i]])
            top = np.argsort(-w)[:4]
            part["J"][vertex] = top
            part["W"][vertex] = w[top]/w[top].sum()
            count += 1
    return count


# //#GPT: Keep a small, tapered clearance where the mail extends below the breastplate over the hips.
def hem_clearance(mail, plates):
    if not plates:
        return False
    v = mail["V"]
    bottom = v[:, 1].min()
    edge = min(p["V"][:, 1].min() for p in plates)
    width = np.ptp(v[:, 0])
    if width <= 0 or not .1 * width < edge - bottom < .65 * width:
        return False
    low = v[:, 1] < edge
    band = v[low][:, [0, 2]]
    if len(band) < 30 or np.ptp(band[:, 0]) < width * .7 or np.ptp(band[:, 1]) < width * .4:
        return False
    hips = [i for i, name in enumerate(mail["names"]) if name.lower().endswith("hips")]
    if not hips or mail["W"][low][np.isin(mail["J"][low], hips)].sum() < len(band) * .35:
        return False
    centre = (band.max(0) + band.min(0)) / 2
    t = (edge - v[low, 1]) / (edge - bottom)
    side = np.clip(np.abs(band[:, 0] - centre[0]) / (width * .4), 0, 1)
    scale = 1 + .035 * t * t * (3 - 2 * t) * side**2
    v[low, 0] = centre[0] + (band[:, 0] - centre[0]) * scale
    v[low, 2] = centre[1] + (band[:, 1] - centre[1]) * scale
    return True


# //#GPT: always start from the fitted source, never accumulate the fit on a previous preview.
def prepare(source, target):
    if Path(source).resolve() == Path(target).resolve():
        raise ValueError("Expected a separate motion preview")
    doc, views, parts = ge.load(source)
    slots = {}
    for part in parts:
        mat = part["p"].get("material")
        if mat is not None and "JOINTS_1" not in part["p"]["attributes"]:
            label = doc["materials"][mat].get("name","").lower().split("_")[-1]
            slots.setdefault(label, []).append(part)
    if len(slots.get("mail", [])) != 1 or "strap" not in slots:
        return 0
    mail = slots["mail"][0]
    def compatible(kind):
        return [p for p in slots.get(kind, []) if p["names"] == mail["names"]]
    count = sum(conform(p, idx, mail, compatible("detail"), compatible("plate"))
                for p in compatible("strap") for idx in components(p))
    hem = hem_clearance(mail, compatible("plate"))
    if count or hem:
        temp = Path(target).with_suffix(".belt.tmp")
        try:
            ge.save(temp, doc, views, compatible("strap")+compatible("detail")+([mail] if hem else []))
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)
        logging.info("SF3D belt %s: %d vertices", source, count)
    return count
