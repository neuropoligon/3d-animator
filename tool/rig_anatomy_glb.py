"""Adapt the geometry fitter to standard, newly named UniRig humanoid skins."""
import copy
import numpy as np
from rig_anatomy import fit, refine


# //#GPT: edit only a private copy and preserve the original bind transforms at rest.
def apply(doc, binary, names, local):
    if len(doc.get("skins", [])) != 1 or doc.get("animations"):
        return doc, binary, {}
    j = copy.deepcopy(doc)
    buf = bytearray(binary)
    skin = j["skins"][0]
    nodes = j["nodes"]
    ids = skin["joints"]
    parents = {c:i for i,n in enumerate(nodes) for c in n.get("children", [])}
    world = {}

    def mat(i):
        if i not in world:
            world[i] = (mat(parents[i]) if i in parents else np.eye(4)) @ local(nodes[i])
        return world[i]

    # //#GPT: keep optional accessor bounds in sync with rewritten glTF data.
    def bounds(index, data):
        acc = j["accessors"][index]
        for key, reducer in (("min", np.min), ("max", np.max)):
            if key in acc:
                acc[key] = reducer(data, axis=0).tolist()

    def array(i, count, floating=True):
        acc = j["accessors"][i]
        view = j["bufferViews"][acc["bufferView"]]
        dtype = np.dtype({5121:"u1",5123:"<u2",5125:"<u4",5126:"<f4"}[acc["componentType"]])
        if view.get("buffer",0) or "sparse" in acc or (floating and dtype.kind != "f"):
            raise ValueError("unsupported accessor")
        offset = 8+view.get("byteOffset",0)+acc.get("byteOffset",0)
        return np.ndarray((acc["count"], count),dtype,buf,offset,
                          (view.get("byteStride",count*dtype.itemsize),dtype.itemsize))

    labels = {nodes[i].get("name"):i for i in ids}
    keyed = {key:labels[name] for key,name in names.items() if name in labels}
    needed = ["hips","neck","spine","spine1","spine2"]+[k+"_"+s for s in "LR" for k in ("upleg","leg","foot")]
    if not all(k in keyed for k in needed):
        return doc, binary, {}
    coords = {k:mat(i)[:3,3].copy() for k,i in keyed.items()}
    blocks = []
    seen = set()
    for i,node in enumerate(nodes):
        if node.get("skin") != 0:
            continue
        for prim in j["meshes"][node["mesh"]]["primitives"]:
            a = prim["attributes"]
            if "JOINTS_1" in a or a["WEIGHTS_0"] in seen:
                return doc, binary, {}
            seen.add(a["WEIGHTS_0"])
            p = array(a["POSITION"],3) @ mat(i)[:3,:3].T + mat(i)[:3,3]
            blocks.append((p,array(a["JOINTS_0"],4,False),array(a["WEIGHTS_0"],4),a,prim))
    if not blocks:
        return doc,binary,{}
    v = np.concatenate([b[0] for b in blocks])
    h = np.ptp(v[:,1])
    center = coords["hips"]
    if h <= 0 or coords["neck"][1]-center[1] < .16*h:
        return doc,binary,{}
    # Estimate the hip from the widest upper thigh slice on both sides.
    # A fused crotch or a skirt is not a reliable lower landmark.
    from rig_anatomy import section
    marks = {}
    peaks = []
    for side in "LR":
        point = coords["upleg_"+side].copy()
        levels = []
        for y in np.linspace(point[1]-.06*h,point[1]+.045*h,15):
            point[1] = y
            span = section(v,point,h)
            if span:
                levels.append((span[1]-span[0],y))
        if len(levels) >= 9:
            width,y = max(levels)
            if levels[0][1] < y < levels[-1][1] and width > 1.03*min(d for d,_ in levels):
                peaks.append(y-.16*width)
    if len(peaks)==2 and abs(peaks[0]-peaks[1])<.035*h:
        marks["groin"]=[center[0],float(np.mean(peaks)),center[2]]
    changed, sizes = fit(v,coords,marks)
    if any(abs(changed.get(k,coords[k])[1]-coords[k][1])>.045*h or
           changed.get(k,coords[k])[1] < coords[k][1]-.01*h for k in ("upleg_L","upleg_R","hips")):
        changed, sizes = fit(v,coords,{})
    if not sizes:
        return doc,binary,{}
    new = {i:mat(i).copy() for i in ids}
    for k,value in changed.items():
        new[keyed[k]][:3,3] = value
        coords[k] = np.asarray(value)
    ibm = array(skin["inverseBindMatrices"],16)
    for slot,i in enumerate(ids):
        prev = mat(i)
        if i in parents:
            par = parents[i]
            tr = np.linalg.solve(new[par] if par in new else mat(par),new[i])
        else:
            tr = new[i]
        if "matrix" in nodes[i]:
            nodes[i]["matrix"] = tr.T.flatten().tolist()
        else:
            nodes[i]["translation"] = tr[:3,3].tolist()
        old = prev @ ibm[slot].reshape(4,4).T
        ibm[slot] = np.linalg.solve(new[i],old).T.flatten()
        if not np.allclose(new[i] @ ibm[slot].reshape(4,4).T,old,atol=2e-6*max(h,1)):
            raise ValueError("rest bind mismatch")
    keys = {k:ids.index(i) for k,i in keyed.items()}
    bounds(skin['inverseBindMatrices'],ibm)
    for p,b,w,attrs,prim in blocks:
        for i in range(0,len(p),4096):
            sub = slice(i,i+4096)
            rows = np.arange(len(p[sub]))[:,None]
            dense = np.zeros((len(rows),len(ids)))
            np.add.at(dense,(rows,b[sub]),w[sub])
            fixed = refine(p[sub],dense,keys,coords,sizes)
            k = np.argsort(-fixed,axis=1)[:,:4]
            values = fixed[rows,k]
            if not np.isfinite(values).all() or np.any(values.sum(1)<.01):
                raise ValueError("invalid joint weights")
            b[sub]=k
            w[sub]=values/values.sum(1,keepdims=True)
        # //#GPT: Evaluate connected triangles after the four-weight limit.
        if prim.get("mode",4)==4 and "indices" in prim:
            from rig_strain import stabilize
            faces = array(prim["indices"],1,False).reshape(-1,3)
            result = stabilize(p,faces,b,w,keys,coords)
            if result:
                print("SF3D_SKIN_STRAIN",result)
        bounds(attrs['JOINTS_0'],b)
        bounds(attrs['WEIGHTS_0'],w)
    return j,bytes(buf),changed
