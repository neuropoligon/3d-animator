"""Local weight diffusion over connected skin around the belt and scapulae."""
import numpy as np


# //#GPT: Weld seam twins for the neighbourhood only. Never bridge the armpit by proximity.
def relax(vertices, edges, weights, keys, joints):
    required = ("hips","neck","spine","spine1","spine2","arm_L","arm_R","upleg_L","upleg_R")
    if not all(k in joints and k in keys for k in required) or not len(edges):
        return weights
    j = {key:np.asarray(p) for key,p in joints.items()}
    height = j["neck"][1]-j["hips"][1]
    span = abs(j["arm_L"][0]-j["arm_R"][0])
    if height <= 0 or not .35*height < span < 1.8*height:
        return weights
    def smooth(t):
        t = np.clip(t,0,1)
        return t*t*(3-2*t)
    x,y,z = ((vertices-j["hips"])/height).T
    belt = smooth((.48-np.abs(y+.08))/.20)
    chest = smooth((y-.24)/.28)*smooth((1.1-y)/.16)
    strength = np.maximum(belt,chest)*smooth((.94-abs(x)*height/span)/.27)
    cols = [keys[k] for k in (*required,"shoulder_L","shoulder_R") if k in keys]
    src = weights[:,cols]
    mass = src.sum(1)
    strength *= mass>.99999
    strength *= smooth(np.abs(y-.22)/.10)
    # Taper at the head boundary so fixed facial weights do not pull a short edge.
    boundary = np.zeros(len(vertices),bool)
    boundary[edges[(mass[edges]<.99999).any(1)].ravel()] = True
    strength[boundary] *= smooth((.985-y[boundary])/.09)
    _,inv = np.unique(np.rint(vertices/(height*1e-5)),axis=0,return_inverse=True)
    inv = inv.ravel()
    a,b = edges.T
    valid = (mass[a]>.8)&(mass[b]>.8)&((strength[a]+strength[b])>0)
    valid &= np.linalg.norm(vertices[a]-vertices[b],axis=1)<.12*height
    if not valid.any():
        return weights
    a,b = inv[a[valid]],inv[b[valid]]
    row,col = np.concatenate([a,b]),np.concatenate([b,a])
    count = int(inv.max())+1
    # Short edges need closer weights to avoid sharp stretching in flexion.
    length = np.linalg.norm(vertices[edges[valid,0]]-vertices[edges[valid,1]],axis=1)
    conductance = np.concatenate([length,length])
    conductance = 1/np.maximum(conductance,height*.012)**1.5
    degree = np.bincount(row,conductance,minlength=count)
    use = degree>0
    out = weights.copy()
    total = np.bincount(inv,mass,minlength=count)
    for k,i in enumerate(cols):
        field = np.bincount(inv,src[:,k],minlength=count)/np.maximum(total,1e-10)
        for _ in range(12):
            avg = np.bincount(row,field[col]*conductance,minlength=count)
            field[use] += .58*(avg[use]/degree[use]-field[use])
        out[:,i] += strength*(field[inv]*mass-src[:,k])
    return out


# //#GPT: Score a squat and arm swings on the actual mesh before committing
# a blur. The thigh and shoulder tests are independent and scale-free.
def probe(vertices, keys, joints, lower, front=False):
    from scipy.spatial.transform import Rotation
    delta = np.zeros((len(vertices),len(keys),3))
    for side,sign in (("L",1),("R",-1)):
        parent = None
        for key in (("upleg_",) if lower else ("shoulder_","arm_")):
            name = key+side
            if name not in keys:
                continue
            angle = -125 if lower else -sign*(18 if key=="shoulder_" else 100)
            rot = Rotation.from_euler("x" if lower else ("y" if front else "z"),angle,degrees=True)
            pivot = joints[name]
            shift = 0 if parent is None else parent[0].apply(pivot-parent[1])-(pivot-parent[1])
            delta[:,keys[name]] = rot.apply(vertices-pivot)-(vertices-pivot)+shift
            parent = (rot,pivot)
    return delta


# //#GPT: Keep four normalized influences and leave unrelated weights byte-identical.
def stabilize(v, faces, indices, values, slots, joints):
    names = ("hips","spine","spine1","spine2","neck","upleg_L","upleg_R",
             "arm_L","arm_R","shoulder_L","shoulder_R")
    if len(faces)<64 or any(k not in slots or k not in joints for k in names):
        return {}
    keys = {k:i for i,k in enumerate(names)}
    bones = np.array([slots[k] for k in names])
    j = {k:np.asarray(joints[k]) for k in names}
    height = j["neck"][1]-j["hips"][1]
    if height<=0:
        return {}
    edges = np.unique(np.sort(np.vstack((faces[:,[0,1]],faces[:,[1,2]],faces[:,[2,0]])),axis=1),axis=0)
    weights = np.stack([(values*(indices==b)).sum(1) for b in bones],axis=1)
    target = relax(v,edges,weights,keys,j)
    if target is weights:
        return {}
    lengths = np.linalg.norm(v[edges[:,0]]-v[edges[:,1]],axis=1)
    y = (v[:,1]-j["hips"][1])/height
    result = {}
    for lower,label in ((True,"belt"),(False,"shoulders")):
        region = ((y>-.55)&(y<.22)) if lower else ((y>.22)&(y<1.10))
        eligible = region & (weights.sum(1)>.99999)
        valid = eligible[edges].all(1)&(lengths>.008*height)&(lengths<.12*height)
        if valid.sum()<80:
            continue
        ids = np.flatnonzero(eligible)
        remap = np.empty(len(v),int)
        remap[ids] = np.arange(len(ids))
        a,b = remap[edges[valid]].T
        poses = [probe(v[ids],keys,j,lower)]
        if not lower:
            poses.append(probe(v[ids],keys,j,False,True))

        def score(w):
            errors = []
            for moves in poses:
                xyz = v[ids]+np.einsum("ij,ijk->ik",w,moves)
                strain = abs(np.linalg.norm(xyz[a]-xyz[b],axis=1)/lengths[valid]-1)
                errors.append(np.percentile(strain,95)+.25*np.percentile(strain,99))
            return max(errors)

        current = weights[ids]
        initial = best = score(current)
        for gain in (.5,1.):
            changed = current+gain*(target[ids]-current)
            top = np.argsort(-changed,axis=1)[:,:4]
            w = np.take_along_axis(changed,top,axis=1).clip(0,1)
            w /= w.sum(1,keepdims=True)
            dense = np.zeros_like(changed)
            np.put_along_axis(dense,top,w,axis=1)
            cost = score(dense)
            if cost < best and cost < initial*.98:
                best = cost
                choice = (top,w,gain)
        if best < initial:
            top,w,gain = choice
            active = np.max(abs(target[ids]-current),axis=1)>1e-6
            indices[ids[active]] = bones[top[active]]
            values[ids[active]] = w[active]
            result[label] = gain
    return result


# //#GPT: Process generated body surfaces before user-authored edits are restored.
def apply_landmarks(model, joints, names):
    import glb_edit as ge
    from rigging import _local
    doc,views,parts = ge.load(model)
    nodes = doc["nodes"]
    active = {node["skin"] for node in nodes if "mesh" in node and "skin" in node}
    if len(active)!=1:
        return
    skins = doc["skins"][active.pop()]["joints"]
    parents = {c:i for i,node in enumerate(nodes) for c in node.get("children",[])}
    def world(i):
        return (world(parents[i]) if i in parents else np.eye(4))@_local(nodes[i])
    by_name = {nodes[k].get("name"):i for i,k in enumerate(skins)}
    slots = {k:by_name[name] for k,name in names.items() if name in by_name and k in joints}
    coords = {k:world(skins[i])[:3,3] for k,i in slots.items()}
    changed = False
    for part in parts:
        attributes = part["p"]["attributes"]
        if "JOINTS_1" in attributes or part["p"].get("mode",4)!=4:
            continue
        result = stabilize(part["V"],part["F"],part["J"],part["W"],slots,coords)
        if result:
            print("SF3D_SKIN_STRAIN",result)
            ge.put(doc,views,attributes["JOINTS_0"],part["J"],4)
            ge.put(doc,views,attributes["WEIGHTS_0"],part["W"],4)
            changed = True
    if changed:
        ge.TT.write_glb(model,doc,views)
