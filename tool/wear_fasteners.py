"""SF3D strap skinning. Work on labelled GLB parts only, before Godot import."""
from pathlib import Path
import logging
import numpy as np
from scipy.spatial import cKDTree
import glb_edit as ge
from wear_belt_fit import components

KINDS = {"cuirass", "pauldron", "footwear"}


# //#GPT: compare influences by joint ID even when neighbouring vertices sort them differently.
def dense(q, ids):
    out = np.zeros((len(ids), len(q["names"])))
    np.add.at(out, (np.arange(len(ids))[:, None], q["J"][ids]), q["W"][ids])
    return out


# //#GPT: retain four normalised influences and matching joints at coincident UV vertices.
def assign(q, ids, values):
    top = np.argsort(-values, axis=1, kind="stable")[:, :4]
    w = np.take_along_axis(values, top, axis=1)
    if w.shape[1] < 4 or np.min(w.sum(1)) <= 0 or not np.isfinite(w).all():
        raise ValueError("Invalid fastener weights")
    q["J"][ids] = top
    q["W"][ids] = w/w.sum(1, keepdims=True)


# //#GPT: on footwear the sole and shaft can share the strap slot. Only take narrow raised rings.
def is_band(kind, v, bounds):
    if len(v) < 20:
        return False
    x, y, z = np.ptp(v, axis=0)
    if kind == "footwear":
        bottom, height = bounds
        return (min(x, z) > 2.4*y > 0 and min(x,z) > .42*max(x,z)
                and v[:, 1].min() > bottom+.28*height and y < .18*height)
    if kind == "pauldron":
        return x < .55*max(y,z) and min(y,z) > .5*max(y,z)
    return z > 1.7*max(x,y) and min(x,y) > 0


# //#GPT: the exposed underside of a pauldron strap follows the upper arm, the top follows the shell.
def follow_arm(q, w, gap, size):
    arm = [i for i, name in enumerate(q["names"]) if name.lower().split(":")[-1] in
           ("leftarm","rightarm","leftupperarm","rightupperarm") and w[:, i].mean() > .05]
    if len(arm) != 1:
        return w
    t = np.clip((gap/size-.07)/.36, 0, 1)
    t = (.72*t*t*(3-2*t))[:,None]
    target = np.zeros_like(w)
    target[:,arm[0]] = 1
    return w*(1-t)+target*t


# //#GPT: flexible parts approach the nearest backing weights without inheriting unrelated bones.
def follow_backing(kind, q, group, backing):
    v = q["V"][group]
    size = np.ptp(v, axis=0).max()
    src = np.vstack([p["V"][ids] for p, ids in backing])
    dist, near = cKDTree(src).query(v, k=min(6,len(src)))
    w = dense(q,group)
    if kind == "pauldron":
        return follow_arm(q, w, dist[:,0], size)
    kernel = 1/(dist**2 + (.035*size)**2)
    kernel /= kernel.sum(1,keepdims=True)
    ref = np.zeros_like(w)
    offset = 0
    for p, ids in backing:
        row,col = np.where((near>=offset)&(near<offset+len(ids)))
        take = ids[near[row,col]-offset]
        np.add.at(ref,(row[:,None],p["J"][take]),p["W"][take]*kernel[row,col,None])
        offset += len(ids)
    ref[:,w.max(0)<1e-5] = 0
    sums = ref.sum(1,keepdims=True)
    t = .65*np.clip(1-dist[:,:1]/(.32*size),0,1)*(sums>.5)
    return w*(1-t)+ref/np.maximum(sums,1e-8)*t


# //#GPT: pair opposite bars by their common center, avoiding adjacent buckles that touch.
def frames(detail, candidates):
    from itertools import combinations
    centers,axes,lengths = [],[],[]
    for ids in candidates:
        v = detail["V"][ids]
        centers.append(v.mean(0))
        axis = np.linalg.svd(v-v.mean(0),full_matrices=False)[2][0]
        axes.append(axis)
        lengths.append(np.ptp(v@axis))
    pairs = []
    for i,j in combinations(range(len(candidates)),2):
        delta = centers[i]-centers[j]
        if (abs(axes[i]@axes[j])>.95 and abs(delta@axes[i])<.1*lengths[i]
                and .9*lengths[i]<lengths[j]<1.1*lengths[i]):
            pairs.append((i,j,(centers[i]+centers[j])/2,np.linalg.norm(delta)))
    used = set()
    for (i,j,a,h),(k,l,b,w) in combinations(pairs,2):
        if used.intersection((i,j,k,l)) or abs(axes[i]@axes[k])>.25:
            continue
        if (np.linalg.norm(a-b)<min(w,h)*.08 and .8*w<lengths[i]<1.25*w
                and .8*h<lengths[k]<1.25*h):
            used.update((i,j,k,l))
            yield np.concatenate([candidates[u] for u in (i,j,k,l)])


# //#GPT: group the four bars of a frame, or the tongue, frame and stud on one boot ring.
def fasteners(kind, detail, groups, v, trees, index):
    size = np.ptp(v, axis=0).max()
    tree = cKDTree(v)
    candidates = []
    for ids in groups:
        points = detail["V"][ids]
        if kind == "footwear":
            if np.ptp(points,axis=0).max() > .46*size:
                continue
        elif len(ids) != 24 or len(np.unique(points.round(5),axis=0)) != 8:
            continue
        if tree.query(points)[0].min() < size*(.12 if kind=="footwear" else .2):
            candidates.append(ids)
    if not candidates:
        return
    if kind == "footwear":
        if 2 <= len(candidates) <= 3:
            yield np.concatenate(candidates)
        return
    if len(candidates) > 48:
        return
    for ids in frames(detail,candidates):
        center = detail["V"][ids].mean(0)
        if tree.query(center)[0] < .17*size and index == np.argmin([t.query(center)[0] for t in trees]):
            yield ids


# //#GPT: pin the frame and the patch of strap under it to the same local blend.
def bind_frame(q, group, weights, detail, ids, strength):
    v = q["V"][group]
    hardware = detail["V"][ids]
    center = (hardware.min(0)+hardware.max(0))*.5
    radius = np.linalg.norm(hardware-center,axis=1).max()
    if radius < 1e-7:
        return
    d = np.linalg.norm(v-center,axis=1)
    anchor = weights[np.argsort(d)[:min(12,len(v))]].mean(0,keepdims=True)
    t = np.clip((1.65-d/radius)/.65,0,1)[:,None]
    weights += (anchor-weights)*t*t*(3-2*t)
    assign(detail, ids, (1-strength)*dense(detail,ids)+strength*anchor)


# //#GPT: return only edited primitives. Ignore anonymous imports and unsupported extra influences.
def fit(doc, parts, kind, strength=1.0):
    changed = {}
    stats = {"bands":0, "frames":0}
    slots = {}
    for q in parts:
        mat = q["p"].get("material")
        if mat is None or "JOINTS_1" in q["p"]["attributes"] or not len(q["V"]):
            continue
        label = doc["materials"][mat].get("name","").lower()
        if label.startswith(kind+"_"):
            slots.setdefault(label.split("_")[-1], []).append(q)
    if strength == 0 or kind not in KINDS or not slots.get("strap"):
        return changed, stats
    details = [(d,list(components(d))) for d in slots.get("plate" if kind=="footwear" else "detail",[])]
    for q in slots["strap"]:
        y = q["V"][:,1]
        groups = list(components(q))
        bounds = y.min(),np.ptp(y)
        bands = [g for g in groups if is_band(kind,q["V"][g],bounds)]
        if kind=="footwear":
            backing = [(q,g) for g in groups if np.ptp(y[g])>.35*bounds[1]]
        else:
            label = "mail" if kind=="cuirass" and slots.get("mail") else "plate"
            backing = [(p,np.arange(len(p["V"]))) for p in slots.get(label,[]) if p["names"]==q["names"]]
        if sum(len(g) for _,g in backing)<6:
            continue
        trees = [cKDTree(q["V"][g]) for g in bands]
        for index,g in enumerate(bands):
            weights = follow_backing(kind,q,g,backing)
            for detail,regions in details:
                if detail["names"] != q["names"]:
                    continue
                for frame in fasteners(kind,detail,regions,q["V"][g],trees,index):
                    bind_frame(q,g,weights,detail,frame,strength)
                    changed[id(detail)] = detail
                    stats["frames"] += 1
            assign(q,g,(1-strength)*dense(q,g)+strength*weights)
            changed[id(q)] = q
            stats["bands"] += 1
    return changed,stats


# //#GPT: update skin attributes only, leaving geometry, masks, UVs and textures untouched.
def prepare(path, kind, strength=1.0):
    path = Path(path)
    doc,views,parts = ge.load(path)
    changed,stats = fit(doc,parts,kind,strength)
    if changed:
        for q in changed.values():
            at = q["p"]["attributes"]
            ge.put(doc,views,at["JOINTS_0"],q["J"],4)
            ge.put(doc,views,at["WEIGHTS_0"],q["W"],4)
        temp = path.with_suffix(".fasteners.tmp")
        try:
            ge.save(temp,doc,views,[])
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
        logging.info("SF3D fasteners %s %s",path.name,stats)
    return stats
