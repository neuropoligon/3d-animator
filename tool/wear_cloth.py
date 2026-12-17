"""Bake reversible skin bindings for thin garments in an isolated SF3D wardrobe."""
import hashlib
import json
from pathlib import Path
import logging
import numpy as np
from scipy.spatial import cKDTree
import glb_edit as ge

COVERS = {"coif":{"hauberk"}, "undercloth":{"cuirass","bracer","rerebrace","hauberk"},
          "trousers":{"cuisse","greave"}}


# //#GPT: Closest point on nearby skin triangles, with barycentric interpolation across joints.
def project(body, points):
    from trimesh.triangles import closest_point, points_to_barycentric
    tri = body["V"][body["F"]]
    area = np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
    valid = np.flatnonzero(np.linalg.norm(area,axis=1)>1e-12)
    if not len(valid):
        raise ValueError("Empty body")
    tree = cKDTree(tri[valid].mean(1))
    faces, xyz = [], []
    for start in range(0,len(points),1024):
        q = points[start:start+1024]
        n = min(len(valid),16)
        ids = valid[tree.query(q,k=n)[1].reshape(len(q),n)]
        x = closest_point(tri[ids.ravel()],np.repeat(q,n,axis=0)).reshape(len(q),n,3)
        best = np.argmin(((x-q[:,None])**2).sum(2),axis=1)
        faces.extend(ids[np.arange(len(q)),best])
        xyz.extend(x[np.arange(len(q)),best])
    ids = np.asarray(faces)
    xyz = np.asarray(xyz)
    normal = area[ids]/np.linalg.norm(area[ids],axis=1)[:,None]
    bary = points_to_barycentric(tri[ids],xyz).clip(0,1)
    vertices = body["F"][ids]
    return xyz,normal,body["J"][vertices],body["W"][vertices]*bary[:,:,None],vertices


# //#GPT: Test the actual plate surface in front of the cloth, excluding straps and studs.
def covered(plate, points, normal, height):
    tri = plate["V"][plate["F"]]
    tree = cKDTree(tri.mean(1))
    def cast(src):
        ids = tree.query(src,k=min(24,len(tri)))[1].reshape(len(src),-1)
        a,b,c = tri[ids].transpose(2,0,1,3)
        e,f = b-a,c-a
        h = np.cross(normal[:,None],f)
        def dot(x,y):
            return np.einsum("ijk,ijk->ij",x,y)
        det = dot(e,h)
        inv = np.divide(1.,det,out=np.zeros_like(det),where=abs(det)>1e-12)
        d = src[:,None]-a
        q = np.cross(d,e)
        u,v,t = dot(d,h)*inv,dot(normal[:,None],q)*inv,dot(f,q)*inv
        ok = (u>=0)&(v>=0)&(u+v<=1)&(t>0)&(t<height*.045)
        return ok.any(1)
    side = np.cross(normal,np.eye(3)[np.argmin(abs(normal),axis=1)])
    side /= np.linalg.norm(side,axis=1)[:,None]
    up = np.cross(normal,side)
    hits = cast(points)
    core = hits.copy()
    for vec in (side,-side,up,-up):
        core &= cast(points+vec*(height*.009))
    return hits,core


# //#GPT: Fade over two welded edge rings and hide only the stable interior.
def zones(covered, core, faces):
    blend = covered.astype(float)
    inside = covered.copy()
    for _ in range(2):
        rim = faces[~inside[faces].all(1)].ravel()
        inside[rim] = False
        blend[inside] += 1
    return blend/3,inside & core


def weights(j,w):
    ids,inv = np.unique(j.ravel(),return_inverse=True)
    total = np.bincount(inv.ravel(),weights=w.ravel())
    best = np.argsort(-total)[:4]
    return ids[best].astype(int).tolist(),(total[best]/total[best].sum()).round(7).tolist()


# //#GPT: Reserve both moving rims using measured plate length on each side.
def span(points, shell, joints, pair):
    margin = np.zeros(len(points))
    for side,sign in (("left",1),("right",-1)):
        start,end = (joints.get(side+key) for key in pair)
        if start is None or end is None: continue
        axis = end-start
        length = np.linalg.norm(axis)
        if length<1.e-6: continue
        axis = axis/length
        part = shell[shell[:,0]*sign>0]
        if len(part)<12: continue
        lo,hi = np.percentile((part-start)@axis,[2,98])
        lo,hi = max(lo,.08*length),min(hi,.92*length)
        if hi-lo<.15*length: continue
        t = (points-start)@axis
        inside = np.minimum(t-lo,hi-t)/(hi-lo)
        margin[points[:,0]*sign>0] = inside[points[:,0]*sign>0]
    return margin


# //#GPT: Mask only the inside of a measured mail sleeve. Keep the elbow and
# the last strip near the cuff intact, even if it projects onto the torso.
def sleeve_core(points, faces, normal, shell, joints, height):
    cover = np.zeros(len(points), bool)
    if not all(name in joints for name in ("leftarm", "rightarm")):
        return cover
    span = np.linalg.norm(joints["leftarm"] - joints["rightarm"])
    if span < 1e-6 or not len(shell["F"]):
        return cover
    vertices = shell["V"]
    tree = cKDTree(vertices)
    for side in ("left", "right"):
        if side+"forearm" not in joints:
            continue
        shoulder = joints[side+"arm"]
        arm = joints[side+"forearm"] - shoulder
        length = np.linalg.norm(arm)
        if length < 1e-6:
            continue
        axis = arm / length
        along = (vertices - shoulder) @ axis
        radius = np.linalg.norm(vertices - shoulder - along[:, None]*axis, axis=1)
        ring = along[(radius < .34*span) & (along > .10*length) & (along < length)]
        if len(ring) < 24:
            continue
        end = min(.81*length, np.percentile(ring, 98) - .07*length)
        if end < .16*length:
            continue
        t = (points - shoulder) @ axis
        radial = points - shoulder - t[:, None]*axis
        r = np.linalg.norm(radial, axis=1)
        ids = np.flatnonzero((t > -.30*length) & (t < end) & (r > .095*span) & (r < .34*span))
        # The underside of the arm opens when aiming. Keep fabric in
        # the axilla where the arm and torso rotate in different frames.
        # The back fold unfolds first when drawing a bow. Keep the lining
        # along that short arc even when a rest-pose ray sees the sleeve.
        rear = .098 + .145*np.clip((.46-t[ids]/length)/.16,0,1)
        pit = ((radial[ids,1] < -.14*span) & (radial[ids,2] > -rear*span)
               & (radial[ids,2] < .098*span))
        ids = ids[(t[ids] > .54*length) | ~pit]
        ids = ids[tree.query(points[ids])[0] < .028*span]
        if not len(ids):
            continue
        # The sleeve has two skins. Cast outward from the arm, and also
        # along the body normal at the bend to avoid the opposite sleeve.
        ray = radial[ids] / r[ids, None]
        hits, _ = covered(shell, points[ids], ray, height)
        support, _ = covered(shell, points[ids], normal[ids], height)
        # Small penetrations at the seam can put the ray origin just
        # outside both mail surfaces. Require support on adjacent rays.
        _, seam = covered(shell, points[ids] - ray*.015*span, ray, height)
        cover[ids] |= hits | support | seam
    # A long triangle may bridge an opening despite having covered corners.
    inside = faces[cover[faces].all(axis=1)]
    tri = points[inside]
    long = np.linalg.norm(tri-np.roll(tri,1,axis=1),axis=2).max(1) > .022*height
    if long.any():
        mid = (tri[long]+np.roll(tri[long],1,axis=1))*.5
        samples = np.concatenate([mid,tri[long].mean(1,keepdims=True)],axis=1)
        missing = tree.query(samples)[0].max(1) > .028*span
        cover[inside[long][missing].ravel()] = False
    return cover


# //#GPT: A mail layer contributes reversible visibility only, not a second set of skin weights.
def garment(path, body, covers, kinds):
    from wear_rim_fit import geometry
    from wear_gap_probe import AXES
    _,joints = geometry(path)
    doc,_,parts = ge.load(path)
    if kinds.get(path.stem.removeprefix("wear_")) == "coif":
        from wear_mantle import seam_map
        return seam_map(doc,parts,covers,joints)
    cloth = max(parts,key=lambda p:len(p["V"]))
    keys,idx,inv = np.unique(np.rint(cloth["V"]*10000).astype(int),axis=0,return_index=True,return_inverse=True)
    points = cloth["V"][idx]
    faces = inv.ravel()[cloth["F"]]
    height = np.ptp(body["V"][:,1])
    xyz,n,j,w,skin_faces = project(body,points)
    dist = np.linalg.norm(xyz-points,axis=1)
    rows = {}
    for name,upper in covers.items():
        if kinds[name] == "hauberk":
            doc, _, shells = ge.load(upper)
            mask = np.zeros(len(points), bool)
            for shell in shells:
                mat = shell["p"].get("material")
                if mat is not None and doc["materials"][mat].get("name","").endswith("_mail"):
                    mask |= sleeve_core(points,faces,n,shell,joints,height)
            if mask.any():
                rows[name] = [[*key.tolist(),0,1,[],[]] for key in keys[mask]]
            continue
        mask = upper.with_suffix(".mask.json")
        if not mask.is_file(): continue
        records = json.loads(mask.read_bytes())
        coords = [r[:3] for r in records if len(r)>=3]
        # Six-component entries merely indent skin. Require a real cut under the whole face.
        cuts = {tuple(r) for r in records if len(r)==3}
        masked = np.array([tuple(v) in cuts for v in np.rint(body["V"]*1000).astype(int)])
        verified = masked[skin_faces].all(1)
        if not coords: continue
        near = cKDTree(np.asarray(coords)*.001).query(xyz)[0]
        subset = np.flatnonzero((near<.009*height)&(dist<.018*height))
        if not len(subset): continue
        doc,_,shells = ge.load(upper)
        for shell in shells:
            mat = shell["p"].get("material")
            if mat is None or not doc["materials"][mat].get("name","").endswith("_plate"): continue
            hits,deep = covered(shell,points[subset],n[subset],height)
            active,core = np.zeros((2,len(points)),bool)
            active[subset],core[subset] = hits,deep
            fade,hide = zones(active,core & verified,faces)
            if kinds[name] in AXES:
                margin = span(points,shell["V"],joints,AXES[kinds[name]])
                fade *= np.clip((margin-.06)/.15,0.,1.)
                hide &= margin>.26
                if kinds[name]=="cuisse":
                    # Preserve the inner thigh and the overlapping ends during deep flexion.
                    hide &= (margin>.36)&(n[:,0]*np.sign(points[:,0])>=0)
            # A triangle must fit entirely inside the sampled footprint.
            long = np.linalg.norm(points[faces]-points[np.roll(faces,1,axis=1)],axis=2).max(1)>.014*height
            hide[faces[long].ravel()] = False
            table = rows.setdefault(name,[])
            for i in np.flatnonzero(fade):
                bones,values = weights(j[i],w[i])
                if not np.isfinite(values).all(): continue
                stable = values[0]>.84 and dist[i]<.012*height
                if kinds[name]=="cuirass":
                    # The torso bends across several spine bones. Exclude neck, hips and arms.
                    spine = sum(v for b,v in zip(bones,values)
                                if "spine" in body["names"][b].lower())
                    stable = spine>.98 and dist[i]<.01*height
                table.append([*keys[i].tolist(),round(float(fade[i]),3),int(hide[i] and stable),bones,values])
    return dict(names=body["names"],covers=rows)


# //#GPT: The source assets stay intact. A changed wardrobe cannot reuse stale bindings.
def prepare(project):
    kinds = json.loads((project/"kinds.json").read_bytes())
    body = None
    stamps = {}
    def stamp(path):
        if path not in stamps:
            stamps[path] = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        return stamps[path]
    for stale in project.glob("wear_*.cloth.json"):
        if kinds.get(stale.name[5:-11]) not in COVERS:
            stale.unlink(missing_ok=True)
    for name,kind in kinds.items():
        if kind not in COVERS: continue
        path = project/("wear_"+name+".glb")
        dest = path.with_suffix(".cloth.json")
        covers = {k:project/("wear_"+k+".glb") for k,v in kinds.items() if v in COVERS[kind]}
        if not covers:
            dest.unlink(missing_ok=True)
            continue
        try:
            files = [Path(__file__),project/"character.glb",path]
            if kind=="coif":
                files.append(Path(__file__).with_name("wear_mantle.py"))
            for upper in covers.values():
                files.extend([upper,upper.with_suffix(".mask.json")])
            signature = hashlib.sha256(json.dumps([kinds,{p.name:stamp(p) for p in files}],sort_keys=True).encode()).hexdigest()
            if dest.is_file():
                try:
                    cached = json.loads(dest.read_bytes())
                    if isinstance(cached,dict) and cached.get("stamp")==signature:
                        continue
                except ValueError:
                    pass
            dest.unlink(missing_ok=True)
            if body is None:
                body = max(ge.load(project/"character.glb")[2],key=lambda p:len(p["V"]))
            data = garment(path,body,covers,kinds)
            if any(data["covers"].values()):
                dest.write_bytes(json.dumps(dict(data,stamp=signature),allow_nan=False,separators=(",",":")).encode())
                logging.info("SF3D cloth %s: %s",name,{k:len(v) for k,v in data["covers"].items()})
        except (ValueError,TypeError,KeyError,IndexError,OSError,ImportError) as exc:
            dest.unlink(missing_ok=True)
            logging.warning("SF3D cloth skipped %s: %s",name,exc)
