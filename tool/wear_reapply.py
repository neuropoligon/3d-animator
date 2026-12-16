"""Replay a ready-mode edit on a fresh procedural mesh, before publishing it."""
import json
from pathlib import Path
import subprocess

import numpy as np
from scipy.spatial.transform import Rotation
import glb_edit as ge


# //#GPT: Use the editor's nine box anchors and column-major Three.js matrices.
def placement(vertices, state):
    lo, hi = vertices.min(0), vertices.max(0)
    mid = (lo+hi)*.5
    k = state.get("anchor",4)
    if type(k) is not int or not 0 <= k < 9:
        raise ValueError("anchor")
    pivot = np.array([(lo,mid,hi)[k%3][0], (hi,mid,lo)[k//3][1], mid[2]])
    scale = np.asarray(state.get("sc",[1,1,1]),float)
    matrix = np.eye(4)
    matrix[:3,:3] = Rotation.from_quat(state.get("q",[0,0,0,1])).as_matrix() @ np.diag(scale)
    matrix[:3,3] = pivot + state.get("off",[0,0,0]) - matrix[:3,:3] @ pivot
    if not np.isfinite(matrix).all() or np.any(abs(scale)<1e-7):
        raise ValueError("placement")
    return matrix.T.ravel().tolist()


# //#GPT: Same sampled principal axis as wearShape. Use the rebuilt object's centre for symmetry.
def shape(parts):
    points = np.vstack([p["V"][::max(1,len(p["V"])//4000)] for p in parts])
    centre = points.mean(0)
    delta = points-centre
    values, axes = np.linalg.eigh(delta.T@delta)
    def score(i):
        a,b = np.delete(values,i)
        return abs(a-b)/max(a,b,1e-30)
    axis = axes[:,min(range(3),key=score)]
    t = delta @ axis
    mid = centre + axis*(t.min()+t.max())*.5
    r = np.linalg.norm(delta-t[:,None]*axis,axis=1)
    if np.median(r[t>=(t.max()-.2*np.ptp(t))]) > np.median(r[t<=(t.min()+.2*np.ptp(t))]):
        axis = -axis
    return mid,axis


# //#GPT: Saved ring points define a plane and a least-squares circle, not vertex IDs.
def rings(state, mx):
    for g in state.get("rings",[]):
        if not g["s"] or len(g["pts"]) < 3:
            continue
        p = np.asarray(g["pts"],float)
        m = p.mean(0)
        _,_,basis = np.linalg.svd(p-m,full_matrices=False)
        xy = (p-m) @ basis[:2].T
        abc,_,rank,_ = np.linalg.lstsq(np.c_[xy,np.ones(len(p))],-(xy*xy).sum(1),rcond=None)
        if rank < 3:
            continue
        local = -.5*abc[:2]
        r = float(np.sqrt(max(local@local-abc[2],1e-24)))
        c = m + local @ basis[:2]
        n = basis[2]
        yield dict(c=c.tolist(),n=n.tolist(),r=r,s=g["s"],b=g["b"]*r)
        if g.get("sym"):
            c[0] = 2*mx-c[0]
            n[0] *= -1
            yield dict(c=c.tolist(),n=n.tolist(),r=r,s=g["s"],b=g["b"]*r)


def handles(state, mx):
    for h in state.get("handles",[]):
        if not any(h["d"]):
            continue
        yield h
        x,y,z = h["p"]
        if state.get("symPts") and abs(x-mx) >= .15*h["r"]:
            dx,dy,dz = h["d"]
            yield dict(p=[2*mx-x,y,z],d=[-dx,dy,dz],r=h["r"])


# //#GPT: Never reapply over the previous result. Keep the clean GLB and generator mask for subsequent edits.
def replay(blender, work, rigged, item, state, has_mask):
    fresh = work/"piece.glb"
    mask = work/"mask.json" if has_mask else None
    if not state:
        return fresh,mask
    _,_,parts = ge.load(fresh)
    matrix = placement(np.vstack([p["V"] for p in parts]),state)
    mid,axis = shape(parts)
    bends = list(handles(state,mid[0]))
    openings = list(rings(state,mid[0]))
    wall = dict(k=state.get("wWall",1),mid=mid.tolist(),axis=axis.tolist())
    if not bends and not openings and abs(wall["k"]-1)<.001 and np.allclose(matrix,np.eye(4).ravel(),atol=1e-8):
        return fresh,mask
    out = work/"refit.glb"
    cut = work/"refit.mask.json" if mask else None
    for p in (out,cut):
        if p: p.unlink(missing_ok=True)
    job = dict(character=str(rigged),armour=str(fresh),out=str(out),item=item,keep_weights=True,
               placements=[dict(side="C",matrix=matrix)],offset=0,conform=0,rigidity=0,
               deforms=bends,rings=openings,wall=wall,under=[],as_is=bool(state.get("asIs")),
               mask_keep=str(mask) if mask else None,mask=str(cut) if cut else None,
               report=str(work/"refit.report.json"))
    path = work/"refit.job.json"
    path.write_bytes(json.dumps(job,allow_nan=False).encode())
    run = subprocess.run([blender,"-b","--factory-startup","--python-exit-code","1","-P",
                          str(Path(__file__).with_name("blender_wear_fit.py")),"--",str(path)],
                         capture_output=True,timeout=900,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    (work/"refit.log").write_bytes(run.stdout+run.stderr)
    if run.returncode or b"WEAR_OK " not in run.stdout or not out.is_file() or (cut and not cut.is_file()):
        raise RuntimeError((run.stdout+run.stderr).decode("utf8","replace")[-700:])
    return out,cut
