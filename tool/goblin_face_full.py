"""Facial component of the archer_wiry_1 full morph."""
import numpy as np
import body_morph as bm


# //#GPT: cheek pads and a separate fold below the jaw, in the pilot rig's millimetres.
def face_fullness(v):
    x, y, z = (v*1000).T
    a = abs(x)

    def smooth(t):
        u = np.clip(t, 0, 1)
        return u*u*(3-2*u)

    region = smooth((y-805)/30)*smooth((919-y)/22)*smooth((66-a)/24)*smooth((z+34)/28)
    cheek = np.exp(-((y-894)/31)**2-((z-28)/34)**2)*smooth((a-17)/17)
    jaw = np.exp(-((y-862)/31)**2-((z-13)/39)**2)
    chin = np.exp(-((y-849)/18)**2-((z-29)/13)**2-(a/49)**2)
    neck = np.exp(-((y-841)/22)**2-((z-10)/29)**2)
    fold = np.exp(-((y-842)/17)**2-((z-16)/20)**2-(a/39)**2)
    lip = smooth((a-18)/15) + smooth((877-y)/18)
    dx = np.tanh(x/21)*(11*cheek+4*jaw+10*neck+5*fold)
    dy = -3*cheek-3*jaw-10*chin-4*fold
    dz = 12*cheek+5*jaw+5*chin+5*neck+6*fold
    region *= 1-.9*smooth((z-25)/17)*smooth((36-a)/15)
    shape = np.column_stack((dx, dy, dz)) * (region*np.minimum(1, lip))[:, None]
    roll = np.exp(-((y-842)/17)**2-((z-19)/19)**2-(a/34)**2)
    shape[:, 2] += 9*roll*region
    shape[:, 1] -= 2*roll*region
    # Move the tip as one piece so opening the mouth keeps its thin underside intact.
    pad = smooth((27-a)/9)*smooth((z-29)/12)*smooth((874-y)/11)*smooth((y-845)/9)
    return (shape*(1-pad[:, None])+pad[:, None]*[0, -.8, .45])/1000


# //#GPT: correct only triangles stressed by the existing jawOpen shape, keeping lip seams welded.
def fit_jaw(v, f, delta, jaw):
    tri = f[(v[f, 1].min(axis=1) > .81) & (v[f, 1].max(axis=1) < .918)]
    tri = tri[np.any(delta[tri] != 0, axis=(1, 2))]
    poses = v[tri][None] + np.linspace(0, 1, 11)[:, None, None, None]*jaw[tri]
    ab = poses[:, :, 1]-poses[:, :, 0]
    ac = poses[:, :, 2]-poses[:, :, 0]
    normals = np.cross(ab, ac)
    out = delta.copy()
    # Project failing triangles back toward their original orientation in each sampled pose.
    ref = np.stack((normals, np.broadcast_to(normals[:1], normals.shape)))
    area = (ref*normals).sum(-1)
    for _ in range(180):
        a, b, c = out[tri].transpose(1, 0, 2)
        u, w = ab+(b-a), ac+(c-a)
        gap = .08*area - (ref*np.cross(u, w)).sum(-1)
        k, p, i = np.where((gap > 1e-22) & (area > 1e-22))
        if not len(i):
            break
        n = ref[k, p, i]
        db, dc = np.cross(w[p, i], n), np.cross(n, u[p, i])
        grad = np.stack((-db-dc, db, dc), axis=1)
        grad *= (delta[tri[i]] != 0).any(-1)[:, :, None]
        step = gap[k, p, i]/np.maximum((grad*grad).sum((1, 2)), 1e-30)
        updates = np.zeros_like(out)
        np.add.at(updates, tri[i], grad*step[:, None, None])
        count = np.bincount(tri[i].ravel(), minlength=len(out))
        out += updates/np.maximum(count, 1)[:, None]
    return out


# //#GPT: sample the actual jaw animation on the welded body, including coincident UV seams.
def full_face(src, reg, body):
    g = bm.GLB(src)
    mesh = g.j["meshes"][bm.body_of(g)]
    pr = mesh["primitives"][0]
    key = mesh["extras"]["targetNames"].index("jawOpen")
    v = reg["V"]
    distance, idx = bm.cKDTree(g.acc(pr["attributes"]["POSITION"])).query(v)
    if distance.max() > 1e-5:
        raise ValueError("archer_wiry_1 geometry mismatch")
    jaw = g.acc(pr["targets"][key]["POSITION"])[idx]
    return fit_jaw(v, reg["F"], body + face_fullness(v), jaw)
