"""Preserve the pilot topology while transferring a registered reference build.

The registration (body_morph.register) keeps the head, the hands and the feet as the base's and leaves a short steep
ramp ~2.5 cm from them: on a donor of another girth that ramp is a cliff (a flap under the wrist, a dark crack on
top of it and at the neck), and the base's hands and feet stay as they were on a thinner or thicker limb.
transfer() therefore (2026-12-19):
  1. sizes the hands and the feet by the donor's own (the donor's surface carried onto the base's skeleton is in
     reg.npz): each hand bone's cross-section scaled about its own axis, the foot across its length and, at the ankle,
     in depth - lengths and joints stay, so the fingers still fold at their knuckles and the sole stays on the floor;
  2. lays the band between the kept parts and the registered body anew as the smoothest surface joining both;
  3. smooths the deltas only where the morph makes a new sharp crease or could fold a face.
"""
import logging
import numpy as np
import scipy.sparse as sp
from scipy.sparse.linalg import splu
import body_morph as bm

REFERENCES = {"ref_muscular": "reg_tool", "ref_young": "reg_young"}
FINGERS = ("Thumb", "Index", "Middle", "Ring", "Pinky")
LIMITS = (.72, 1.18)     # how far a hand or a foot may follow the donor's girth
CREASE = (40, 60)        # a new crease: the angle between two faces grew by more than the first, to more than the second


# //#GPT: bound orientation across the whole slider using the three quadratic Bernstein coefficients.
def unsafe(v, f, delta):
    a, b, c = v[f].transpose(1, 0, 2)
    u, w = b-a, c-a
    da, db, dc = delta[f].transpose(1, 0, 2)
    end_u, end_w = u+db-da, w+dc-da
    n = np.cross(u, w)
    mid = (np.cross(u, end_w)+np.cross(end_u, w))*.5
    end = np.cross(end_u, end_w)
    limit = (n*n).sum(1)*.025
    return ((mid*n).sum(1) < limit) | ((end*n).sum(1) < limit)


def skeleton(path, v):
    """the rig's joints {short name: rest place} and each registered vertex's skin weights (vertices x joints)"""
    g = bm.GLB(path)
    names, pos, _, _ = bm.skin_joints(g)
    short = [n.split(":")[-1] for n in names]
    p = g.prim(bm.body_of(g), 0)
    dist, at = bm.cKDTree(p["POSITION"].astype(float)).query(v)
    if dist.max() > 1e-5:
        raise ValueError("Reference rig mismatch")
    joints, weights = p["JOINTS_0"].astype(int)[at], p["WEIGHTS_0"].astype(float)[at]
    w = np.zeros((len(v), len(short)))
    np.add.at(w, (np.repeat(np.arange(len(v)), joints.shape[1]), joints.ravel()), weights.ravel())
    return dict(zip(short, pos)), short, w/np.maximum(w.sum(1, keepdims=True), 1e-9)


def _line(p, a, b):
    """each point's vector from the line a-b, its distance from the segment and its place along it (0..1)"""
    ab = b-a
    t = (p-a) @ ab/(ab @ ab)
    across = p-a-t[:, None]*ab
    clamped = np.clip(t, 0, 1)
    return across, np.linalg.norm(p-a-clamped[:, None]*ab, axis=1), t


def _clamp(s):
    return float(np.clip(s, *LIMITS))


def hand_scales(j, side, v, donor):
    """the donor's palm and fingers against the base's: (palm, fingers) cross-section ratios"""
    a, b = j[side+"Hand"], j[side+"HandMiddle1"]
    palm = []
    for s in (v, donor):
        _, d, t = _line(s, a, b)
        palm.append(np.median(d[(t > .1) & (t < .95) & (d < .06)]))
    bones = [(j[f"{side}Hand{f}{k}"], j[f"{side}Hand{f}{k+1}"]) for f in FINGERS for k in (1, 2)]
    girth = []
    for s in (v, donor):
        near = s[np.linalg.norm(s-b, axis=1) < .12]
        d, t = (np.array(x) for x in zip(*[_line(near, p, q)[1:] for p, q in bones]))
        own = d.argmin(0)
        girth.append([np.median(d[k][(own == k) & (t[k] > .15) & (t[k] < .85)]) for k in range(len(bones))])
    return palm[1]/palm[0], float(np.median(np.array(girth[1])/np.array(girth[0])))


def foot_frame(j, side):
    a = j[side+"Foot"]
    ahead = (j[side+"ToeBase"]-a)*[1, 0, 1]
    length = np.linalg.norm(ahead)
    ahead /= length
    return a, ahead, np.array([ahead[2], 0, -ahead[0]]), length


def foot_scale(j, side, v, donor):
    """the donor's foot width against the base's, slice by slice along the foot (a lifted heel does not change it)"""
    a, ahead, across, length = foot_frame(j, side)
    widths = []
    for s in (v, donor):
        rel = s-a
        t, x = rel @ ahead/length, rel @ across
        near = (s[:, 1] < a[1]) & (abs(x) < .08) & (t > -.5) & (t < 1.6)
        widths.append([np.ptp(np.percentile(x[near & (t > lo) & (t < lo+.2)], [2, 98])) for lo in np.arange(-.3, 1.3, .2)])
    return float(np.median(np.array(widths[1])/np.array(widths[0])))


def extremities(j, short, w, v, donor):
    """the hands' and feet's own move to the donor's girth, and the scales taken"""
    e = np.zeros_like(v)
    share = np.zeros(len(v))
    hands = [hand_scales(j, side, v, donor) for side in ("Left", "Right")]
    palm, fingers = (_clamp(np.mean(x)) for x in zip(*hands))
    foot = _clamp(np.mean([foot_scale(j, side, v, donor) for side in ("Left", "Right")]))
    for k, name in enumerate(short):
        if "Hand" not in name or not w[:, k].any():
            continue
        side = name[:name.index("Hand")]
        if name.endswith("Hand"):
            a, b, s = j[name], j[side+"HandMiddle1"], palm
        elif name[-1] == "3":
            a, b, s = j[name[:-1]+"2"], j[name], fingers
        else:
            a, b, s = j[name], j[name[:-1]+str(int(name[-1])+1)], fingers
        e += w[:, k:k+1]*(s-1)*_line(v, a, b)[0]
        share += w[:, k]
    for side in ("Left", "Right"):
        mine = w[:, [k for k, name in enumerate(short) if name in (side+"Foot", side+"ToeBase", side+"Heel")]].sum(1)
        a, ahead, across, _ = foot_frame(j, side)
        rel = v-a
        ankle = np.clip((v[:, 1]-.5*a[1])/(.5*a[1]), 0, 1)
        ankle = ankle*ankle*(3-2*ankle)
        move = np.outer(rel @ across, across)+np.outer(ankle*(rel @ ahead), ahead)
        e += mine[:, None]*(foot-1)*move
        share += mine
    return e/np.maximum(share, 1e-9)[:, None], share, {"palm": palm, "fingers": fingers, "foot": foot}


def neighbours(n, f):
    e = np.r_[f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]
    a = sp.csr_matrix((np.ones(len(e)*2), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(n, n))
    a.data[:] = 1
    return a


def bridge(a, d, free):
    """the smoothest field over the free vertices that meets the fixed ones in place and in slope (bi-Laplacian)"""
    n = a.shape[0]
    lap = sp.identity(n, format="csr")-sp.diags(1/np.maximum(np.asarray(a.sum(1)).ravel(), 1)) @ a
    m = (lap.T @ lap).tocsr()
    fixed = ~free
    out = d.copy()
    solve = splu(m[free][:, free].tocsc())
    out[free] = solve.solve(-(m[free][:, fixed] @ d[fixed]))
    return out


def pairs(f):
    """the two faces at every inner edge of a welded mesh"""
    edges = np.sort(np.r_[f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]], axis=1)
    face = np.tile(np.arange(len(f)), 3)
    key = edges[:, 0]*(f.max()+1)+edges[:, 1]
    order = np.argsort(key, kind="stable")
    key, edges, face = key[order], edges[order], face[order]
    same = key[1:] == key[:-1]
    return edges[:-1][same], face[:-1][same], face[1:][same]


def creases(v, f, d, edge_faces, limits=CREASE):
    """edges where the morph bends the surface sharply: the angle between their faces grew past the limits"""
    edges, a, b = edge_faces

    def angle(p):
        n = np.cross(p[f[:, 1]]-p[f[:, 0]], p[f[:, 2]]-p[f[:, 0]])
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-15)
        return np.degrees(np.arccos(np.clip((n[a]*n[b]).sum(1), -1, 1)))
    before, after = angle(v), angle(v+d)
    return edges[(after-before > limits[0]) & (after > limits[1])]


# //#GPT: soften only regions that could fold while moving to the donor, keeping the held vertices fixed.
def transfer(reg, base, rig):
    v, f = base["V"], base["F"]
    if not np.array_equal(reg["V"], v) or not np.array_equal(reg["F"], f):
        raise ValueError("Reference topology mismatch")
    d = reg["d"].astype(float)
    mask = base["mask"]
    joints, short, w = skeleton(rig, v)
    e, share, scales = extremities(joints, short, w, v, reg["Vt"].astype(float))
    kept = mask <= 0
    limb = kept & (share > .5)                    # the hands and the feet; what else is kept is the head
    d[kept] = 0
    d[limb] = e[limb]
    a = neighbours(len(v), f)
    # the registration's own ramp is the cliff: lay the whole band (and a ring past it) again between both sides.
    # (Bringing the band onto the donor's surface after that was tried: the donor's hand lies a little otherwise on
    # its bones, so its wrist made a ring and a dip by the kept hand - the plain bridge is the clean one.)
    free = (mask > 0) & (mask < 1)
    free |= (a @ free.astype(float) > 0) & ~kept
    d = bridge(a, d, free)
    movable = ~kept | limb
    tree = bm.cKDTree(v)
    edge_faces = pairs(f)
    for step in range(24):
        bad = unsafe(v, f, d)
        sharp = creases(v, f, d, edge_faces)
        if not bad.any() and not len(sharp):
            break
        region = np.zeros(len(v), bool)
        region[f[bad]] = True
        region[sharp] = True
        for _ in range(2+step//4):
            region[f[region[f].any(1)]] = True
        region &= movable
        dist, indices = tree.query(v[region], k=36)
        weights = np.exp(-.5*(dist/.006)**2)
        d[region] = np.einsum("ij,ijk->ik", weights, d[indices])/weights.sum(1)[:, None]
    if unsafe(v, f, d).any():
        raise ValueError("Reference contains folded faces")
    logging.info("Reference ready after %d local corrections, %d sharp edges left, scales %s", step, len(sharp), scales)
    return d
