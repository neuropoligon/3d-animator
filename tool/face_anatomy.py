"""Anatomical expression refinements for SF3D landmark rigs, in glTF coordinates."""
import numpy as np
import face_edits as fe


# //#GPT: compact falloff keeps the lip seam, ears and back of the head outside the corrections.
def ease(t):
    t = np.clip(t, 0., 1.)
    return t*t*(3.-2.*t)


# //#GPT: rotate lid margins about the actual globe, preserving each point's original radius.
def lid_arc(p, delta, eye, wide):
    old = p-eye
    new = old+delta
    phi = np.arctan2(old[:,1],old[:,2])
    arc = np.arctan2(new[:,1],new[:,2])-phi
    upper = delta[:,1]>0 if wide else delta[:,1]<0
    scale = np.where(upper,1.52,1.45) if wide else np.where(upper,1.42,.95)
    angle = arc*(scale-1.)
    c, s = np.cos(angle), np.sin(angle)
    y,z = new[:,1:].T
    out = delta.copy()
    out[:,1] += (c-1)*y + s*z
    out[:,2] += (c-1)*z - s*y
    return out


# //#GPT: build one continuous deformation field across split face and eyelid surfaces.
def refine(p, original, name, mouth, eyes, width):
    x,y,z = ((p-mouth)/width).T
    d = original.copy()
    if name.startswith("jaw"):
        # The chin follows the jaw as a pad. Preserve the contact edge and the inner roll.
        weight = ease((-y-.06)/.15)*ease((y+1.04)/.28)*ease((.63-abs(x))/.28)*ease((z+.85)/.48)
        weight *= ease(np.linalg.norm(d,axis=1)/(.16*width))
        strong = name=="jawExpress"
        target = np.column_stack((.075*x, -.17-.10*(z+.15)-(.30 if strong else 0),
                                  -.27+.20*(y+.45)+(.16 if strong else 0)))
        weight *= .80
        d += weight[:,None]*(width*target-d)
        return d
    left = name.endswith("Left")
    eye = eyes[0 if left else 1]
    if name.startswith(("eyeSquint","eyeWide")):
        return lid_arc(p,d,eye,name.startswith("eyeWide"))
    sign = 1 if eye[0]>mouth[0] else -1
    u,v,f = ((p-eye)/width).T
    u = u*sign
    gate = ease((f+.43)/.38)*ease((x*sign+.03)/.16)
    def patch(a,b,rx,ry):
        return gate*ease(1-((u-a)/rx)**2-((v-b)/ry)**2)

    if name == 'browInnerUp':
        ridge = ease(1-(x/.55)**2-((v-.36)/.33)**2)*ease((f+.43)/.38)
        d[:,1] += .075*width*ridge
        d[:,2] += .04*width*ridge
    elif name.startswith("cheekSquint"):
        # Lift the outer cheek into the lower lid while rolling the cheek pad forward.
        pad = patch(.10,-.44,.55,.44)*ease((y-.09)/.26)
        d[:,0] += sign*.038*width*pad
        d[:,1] += width*(.078*pad+.019*patch(.04,-.23,.33,.15))
        d[:,2] += width*.065*pad
    elif name.startswith("noseSneer"):
        crease = patch(-.19,-.46,.31,.31)*ease((y-.14)/.23)
        d[:,0] -= sign*.03*width*crease
        d[:,1] += .025*width*crease
        d[:,2] += .034*width*crease
    elif name.startswith("browDown"):
        ridge = patch(-.24,.27,.39,.245)
        d[:,0] -= sign*.034*width*ridge
        d[:,1] += width*(.067*patch(.24,.30,.34,.23)-.03*ridge)
        d[:,2] += .060*width*ridge
    elif name.startswith("browOuterUp"):
        d[:,1] += .018*width*patch(-.04,.34,.46,.39)
    elif name.startswith("mouthSmile"):
        corner = patch(.09,-.77,.36,.33)*ease((y+.015)/.19)
        d[:,1] += .055*width*corner
        d[:,2] += .052*width*corner
    elif name.startswith("mouthFrown"):
        chin = ease((.52-abs(x))/.33)*ease((-y-.14)/.22)*ease((y+.77)/.22)*ease((z+.62)/.41)
        d[:,1] += .026*width*chin
        d[:,2] += .040*width*chin
    return d


# //#GPT: relax folds below the lip only on strong deformations, locking the rim and the back of the jaw.
def soften_chin(pos, delta, tri, mouth, width):
    x,y,z = ((pos-mouth)/width).T
    band = ease((-y-.09)/.14)*ease((y+.86)/.25)*ease((.63-abs(x))/.28)*ease((z+.74)/.38)
    band *= ease(np.linalg.norm(delta,axis=1)/(.14*width))
    if not band.any():
        return delta
    local = tri[(band[tri]>0).any(axis=1)]
    ids, inverse = np.unique(local,return_inverse=True)
    # Weld coincident UV copies in the posed mesh. The upper and lower lips stay separate.
    q = pos[ids]+delta[ids]
    _, first, groups = np.unique(np.round(q/(width*1.e-5)),axis=0,return_index=True,return_inverse=True)
    groups = groups.ravel()
    t = groups[inverse.reshape(-1,3)]
    edge = np.vstack([t[:,[0,1]],t[:,[1,2]],t[:,[2,0]]])
    a,b = np.unique(np.vstack([edge,edge[:,::-1]]),axis=0).T
    points = q[first].copy()
    degree = np.maximum(1,np.bincount(a,minlength=len(points)))[:,None]
    for _ in range(10):
        total = np.zeros_like(points)
        np.add.at(total,a,points[b])
        points += (total/degree-points)*(.53*band[ids[first],None])
    result = delta.copy()
    result[ids] += (points-q[first])[groups]
    return result


# //#GPT: update sparse morphs and their normal differences, leaving the base mesh and weights intact.
def apply(model, landmarks, output=None):
    marks, joints = landmarks.get("face") or {}, landmarks.get("joints") or {}
    if not all(marks.get(k) for k in ("mouth_c","mouth_corner_L","mouth_corner_R")):
        return 0
    if not all(joints.get(k) for k in ("eye_L","eye_R")):
        return 0
    mouth = np.array(marks["mouth_c"])
    eyes = np.array([joints["eye_L"],joints["eye_R"]])
    width = np.linalg.norm(np.subtract(marks["mouth_corner_L"], marks["mouth_corner_R"]))
    ipd = np.linalg.norm(eyes[0]-eyes[1])
    if not .48*ipd < width < 1.75*ipd or not .4*width < eyes[:,1].mean()-mouth[1] < 2*width:
        return 0
    j, data = fe.read_glb(model)
    count = 0
    for mesh in j["meshes"]:
        names = mesh.get("extras",{}).get("targetNames",[])
        if "jawOpen" not in names or "eyeWideLeft" not in names or mesh.get("extras",{}).get("sf3dExpression"):
            continue
        for prim in mesh["primitives"]:
            pos = fe.accessor(j,data,prim["attributes"]["POSITION"])
            tri = fe._tris(j,data,prim,len(pos))
            for name,t in zip(names,prim["targets"]):
                if not name.startswith(("jawOpen","jawExpress","browInnerUp","browDown","browOuterUp","eyeWide","eyeSquint",
                                        "mouthSmile","mouthFrown","cheekSquint","noseSneer")):
                    continue
                prev = fe.accessor(j,data,t["POSITION"])
                new = refine(pos,prev,name,mouth,eyes,width)
                if name.startswith("jaw"):
                    new = soften_chin(pos,new,tri,mouth,width)
                active = np.max(np.abs(new-prev),axis=1)>1.e-8*width
                if not active.any():
                    continue
                if not np.isfinite(new).all():
                    raise ValueError("Non-finite expression delta")
                new[~active] = prev[~active]
                t["POSITION"] = fe.sparse_accessor(j,data,new)
                if "NORMAL" in t:
                    n = fe.accessor(j,data,t["NORMAL"])
                    region = np.unique(tri[active[tri].any(axis=1)])
                    patch = tri[np.isin(tri,region).any(axis=1)]
                    correction = fe.vertex_normals(pos+new,patch)-fe.vertex_normals(pos+prev,patch)
                    n[region] += correction[region]
                    t["NORMAL"] = fe.sparse_accessor(j,data,n)
                count += 1
        mesh["extras"]["sf3dExpression"] = 1
    if count:
        fe.write_glb(output or model,j,data)
        print("SF3D_FACE_SHAPES", count, flush=True)
    return count
