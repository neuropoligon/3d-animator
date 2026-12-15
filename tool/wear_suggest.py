"""Non-destructive role suggestions for skinned armour. No writes or external inference."""
from io import BytesIO
import numpy as np
from PIL import Image
from scipy.sparse.csgraph import connected_components
import glb_edit as ge
from wear_zones import graph, METAL, LEATHER, STRAP, BUCKLE


# //#GPT: sample embedded glTF maps in UV space. A missing metallic texture isn't evidence of leather.
def sample(doc, views, q, info, cache):
    if not info or "KHR_texture_transform" in info.get("extensions", {}):
        return None
    uv_id = q["p"]["attributes"].get("TEXCOORD_"+str(info.get("texCoord",0)))
    if uv_id is None:
        return None
    texture = doc["textures"][info["index"]]
    image = doc["images"][texture["source"]]
    key = image.get("bufferView")
    if key is None:
        return None
    if key not in cache:
        with Image.open(BytesIO(views[key])) as pic:
            if max(pic.size)>2048:
                pic.thumbnail((2048,2048))
            cache[key] = np.asarray(pic.convert("RGB"))
    pixels = cache[key]
    uv = ge.get(doc,views,uv_id,2)
    sampler = doc["samplers"][texture["sampler"]] if "sampler" in texture else {}
    for axis, key in enumerate(("wrapS","wrapT")):
        x = uv[:,axis]
        mode = sampler.get(key,10497)
        uv[:,axis] = np.clip(x,0,1) if mode==33071 else 1-abs(x%2-1) if mode==33648 else x%1
    x,y = np.rint(uv*(np.array(pixels.shape[1::-1])-1)).astype(int).T
    return pixels[y,x].astype(float)/255


# //#GPT: trust separated PBR channels first. For mixed painted imports require distinct colour populations.
def evidence(doc, views, q, cache):
    index = q["p"].get("material")
    if index is None:
        return None
    material = doc["materials"][index]
    label = material.get("name","").lower().split("_")[-1]
    # Metallic mail still bends. Leave deformable and mixed generator slots to their own skinning.
    if label in ("mail","quilt","cloth","fabric","detail","trim"):
        return None
    if label in ("buckle","steel","metal","strap","leather"):
        return np.full(len(q["V"]),dict(buckle=BUCKLE,steel=METAL,metal=METAL,strap=STRAP,leather=LEATHER)[label],int)
    pbr = material.get("pbrMetallicRoughness",{})
    mr = sample(doc,views,q,pbr.get("metallicRoughnessTexture"),cache)
    if mr is not None and pbr.get("metallicFactor",1)>.05:
        metallic = mr[:,2]*pbr.get("metallicFactor",1)
        rough = mr[:,1]*pbr.get("roughnessFactor",1)
        return (metallic-.5)*2 + .12*(.5-rough)
    rgb = sample(doc,views,q,pbr.get("baseColorTexture"),cache)
    if rgb is None:
        return None
    warm = (rgb[:,0]-rgb[:,2])/np.maximum(rgb.max(1),.05)
    lo,hi = np.percentile(warm,[15,85])
    if hi-lo<.15 or hi<.24 or lo>.29:
        return None
    light = rgb.mean(1)
    if np.median(light[warm<=lo]) < np.median(light[warm>=hi])+.05:
        return None
    return np.clip(((lo+hi)*.5-warm)/(hi-lo)*1.6 + .6*(light-np.median(light)),-1,1)


# //#GPT: avoid spreading a material through a fold; classify narrow strips and small metal islands separately.
def propose(q, score, kind):
    if score is None:
        return None
    if score.dtype.kind=="i":
        return score.tolist()
    ids,counts,edges = graph(q)
    v = np.zeros((len(counts),3))
    v[ids] = q["V"]
    a,b,c = ids[q["F"]].T
    normal = np.zeros_like(v)
    cross = np.cross(v[b]-v[a],v[c]-v[a])
    for ix in (a,b,c):
        np.add.at(normal,ix,cross)
    normal /= np.maximum(1e-10,np.linalg.norm(normal,axis=1,keepdims=True))
    raw = np.bincount(ids,weights=score)/counts
    matrix = edges.tocoo()
    i,j = matrix.row,matrix.col
    matrix.data = np.maximum(0,(normal[i]*normal[j]).sum(1))**4*np.exp(-2*(raw[i]-raw[j])**2)
    matrix = matrix.tocsr()
    smoothed = raw.copy()
    for _ in range(3):
        smoothed = (2*raw+matrix@smoothed)/(2+np.asarray(matrix.sum(1)).ravel())
    roles = np.zeros(len(v),int)
    roles[smoothed>.13] = METAL
    roles[smoothed<-.13] = LEATHER
    span = np.ptp(v,axis=0).max()
    # Restrict ankle-band inference to the shaft, so a long sole never becomes a strap.
    for role in (LEATHER,METAL):
        region = np.flatnonzero(roles==role)
        if not len(region):
            continue
        n,labels = connected_components(edges[region][:,region],directed=False)
        for group in np.split(region[np.argsort(labels)],np.cumsum(np.bincount(labels))[:-1]):
            if len(group)<4:
                roles[group]=0
                continue
            points = v[group]
            width = np.ptp(points,axis=0).max()
            if role==METAL:
                if .025*span<width<.15*span and len(group)>=10:
                    border = np.setdiff1d(edges[group].indices,group)
                    if len(border) and np.mean(np.isin(roles[border],[LEATHER,STRAP]))>.65:
                        roles[group]=BUCKLE
                continue
            center = points.mean(0)
            if kind=="footwear" and center[1]<v[:,1].min()+.3*np.ptp(v[:,1]):
                continue
            axes = np.linalg.svd(points-center,compute_uv=False)
            if width>.10*span and axes[0]>2.5*axes[1] and axes[1]/np.sqrt(len(group))<.075*span:
                roles[group]=STRAP
    # A continuous metal texture can cross an ankle or shoulder. Preserve mixed-joint
    # transitions instead of locking the whole item to a single bone.
    dominant = q["J"][np.arange(len(ids)),q["W"].argmax(1)]
    main = np.zeros(len(v),int)
    main[ids] = dominant
    boundary = i[main[i]!=main[j]]
    roles[boundary[roles[boundary]==METAL]]=0
    return roles[ids].tolist()


# //#GPT: never replace existing paint on disk. A suggestion must be reviewed in the brush editor.
def suggest(doc,views,parts,kind):
    cache,labels = {},{}
    for key,q in parts.items():
        row = propose(q,evidence(doc,views,q,cache),kind)
        if row and any(row):
            labels[key]=row
    return labels
