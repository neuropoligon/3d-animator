"""Painted vertex roles on a fitted GLB. The source mesh stays untouched."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
import glb_edit as ge
import wear_files as wf
from wear_fasteners import assign, KINDS

AUTO, METAL, LEATHER, STRAP, BUCKLE = range(5)


# //#GPT: match GLTFLoader mesh and primitive indices, independent of node order and materials.
def layout(doc, parts):
    keys = {id(p): f"{i}:{j}" for i, mesh in enumerate(doc["meshes"])
            for j, p in enumerate(mesh["primitives"])}
    result = {}
    for q in parts:
        key = keys[id(q["p"])]
        if "JOINTS_1" not in q["p"]["attributes"]:
            result[key] = q
    return result


# //#GPT: reject stale vertex indices but tolerate repaints of the texture.
def signature(parts):
    h = sha256()
    for key, q in sorted(parts.items()):
        h.update(key.encode())
        h.update(q["V"].astype("<f4").tobytes())
        h.update(q["F"].astype("<u4").tobytes())
    return h.hexdigest()


def validate(labels, parts):
    if not isinstance(labels, dict):
        raise ValueError("zones")
    for key, row in labels.items():
        if (key not in parts or not isinstance(row, list) or len(row) != len(parts[key]["V"])
                or any(type(i) is not int or not AUTO <= i <= BUCKLE for i in row)):
            raise ValueError("zones")
    return {k: row for k,row in labels.items() if any(row)}


# //#GPT: save only beside an existing wardrobe item, with optimistic concurrency protection.
def action(req):
    rig = Path(req["rigged"])
    item = next((p for p in wf.pieces(rig) if p.stem == req.get("item")), None)
    if not item or wf.fitted_kind(item) not in KINDS:
        return {"error": "unsupported"}
    doc, views, prims = ge.load(item)
    parts = layout(doc, prims)
    if not parts:
        return {"error": "unsupported"}
    sig = signature(parts)
    path = item.with_suffix(".zones.json")
    raw = path.read_bytes() if path.exists() else b""
    revision = sha256(raw).hexdigest()
    if req["action"] == "zones_load":
        try:
            data = json.loads(raw) if raw else {"mesh":sig,"labels":{}}
            stale = data["mesh"] != sig
            labels = {} if stale else validate(data["labels"],parts)
        except (ValueError, KeyError, TypeError):
            stale, labels = True, {}
        return dict(mesh=sig, revision=revision, stale=stale, labels=labels,
                    sizes={k:len(q["V"]) for k,q in parts.items()})
    if req.get("mesh") != sig or req.get("revision") != revision:
        return {"error":"conflict"}
    if req["action"] == "zones_suggest":
        from wear_suggest import suggest
        return {"labels":suggest(doc, views, parts, wf.fitted_kind(item))}
    labels = validate(req.get("labels"),parts)
    payload = json.dumps(dict(mesh=sig,labels=labels), separators=(",",":")).encode()
    with NamedTemporaryFile(dir=path.parent,delete=False) as f:
        temp = Path(f.name)
        f.write(payload)
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    return {"revision":sha256(payload).hexdigest()}


# //#GPT: connect UV twins and triangles, never average across unrelated parts of the model.
def graph(q):
    _, ids, counts = np.unique(q["V"].round(6),axis=0,return_inverse=True,return_counts=True)
    ids = ids.ravel()
    f = ids[q["F"]]
    a = coo_matrix((np.ones(f.size), (f.ravel(),np.roll(f,1,1).ravel())),shape=(len(counts),)*2).tocsr()
    a = a.maximum(a.T)
    a.data.fill(1)
    return ids, counts, a


# //#GPT: keep metal on one dominant joint, buckles on a shared blend and soften leather along the surface.
def paint(q, row, strength):
    ids, counts, a = graph(q)
    roles = np.zeros(len(counts),dtype=int)
    np.maximum.at(roles,ids,row)
    selected = np.flatnonzero(roles[ids])
    local = np.flatnonzero(roles)
    if not len(selected):
        return 0
    # Keep only active influences, avoiding a vertex by full skeleton matrix.
    bones, cols = np.unique(q["J"],return_inverse=True)
    cols = cols.reshape(q["J"].shape)
    weights = np.zeros((len(counts),len(bones)))
    np.add.at(weights,(ids[:,None],cols),q["W"])
    weights /= counts[:,None]
    target = weights.copy()
    degree = np.maximum(1,np.asarray(a.sum(1)))
    for role, steps in ((LEATHER,2),(STRAP,6)):
        mask = roles==role
        if not mask.any():
            continue
        x = weights.copy()
        for _ in range(steps):
            x[mask] = .5*(x[mask]+(a[mask]@x)/degree[mask])
        target[mask] = x[mask]
    for role in (METAL,BUCKLE):
        region = local[roles[local]==role]
        if not len(region):
            continue
        n, groups = connected_components(a[region][:,region],directed=False)
        for group in range(n):
            g = region[groups==group]
            anchor = weights[g].mean(0)
            if role==METAL:
                anchor = (np.arange(len(anchor))==anchor.argmax()).astype(float)
            else:
                border = np.unique(a[g].indices)
                support = border[np.isin(roles[border],[LEATHER,STRAP])]
                if len(support):
                    anchor = target[support].mean(0)
            target[g] = anchor
    values = (weights[ids[selected]]*(1-strength)+target[ids[selected]]*strength)
    # Map local column ids back to the full joint palette in bounded batches.
    for start in range(0,len(selected),2048):
        chunk = selected[start:start+2048]
        expanded = np.zeros((len(chunk),len(q["names"])))
        expanded[:,bones] = values[start:start+len(chunk)]
        assign(q,chunk,expanded)
    return len(selected)


# //#GPT: manual assignments override auto on the isolated copy after collision tracks have been computed.
def apply(source, dest, strength):
    path = source.with_suffix(".zones.json")
    if not path.exists() or strength == 0:
        return {}
    if source.resolve()==dest.resolve() or not 0 < strength <= 1:
        raise ValueError("Expected preview copy")
    data = json.loads(path.read_bytes())
    doc, _, original = ge.load(source)
    parts = layout(doc,original)
    if data["mesh"] != signature(parts):
        return {"stale":True}
    labels = validate(data["labels"],parts)
    if not labels:
        return {}
    doc,views,prims = ge.load(dest)
    updated = layout(doc,prims)
    total = 0
    for key,row in labels.items():
        q = updated[key]
        if len(q["V"])!=len(row) or not np.array_equal(q["F"],parts[key]["F"]):
            return {"stale":True}
        total += paint(q,row,strength)
        at = q["p"]["attributes"]
        ge.put(doc,views,at["JOINTS_0"],q["J"],4)
        ge.put(doc,views,at["WEIGHTS_0"],q["W"],4)
    tmp = dest.with_suffix(".zones.tmp")
    try:
        ge.save(tmp,doc,views,[])
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)
    return {"painted":total}
