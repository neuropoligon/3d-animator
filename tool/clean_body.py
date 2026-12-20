"""A clean body for a generated character: ONE template mesh wrapped onto the model's skin (pilot 2026-12-19,
docs/Solve problems/2026-12-19_clean-body-from-tripo; bench work/clean_body). No Blender here: numpy + scipy (env sf3d).

A Tripo / Hunyuan character is one triangle shell: no mirror pairs, no loops at the joints, slits, another topology
for every character. Automatic retopology gives quads but still another mesh each time. Here every character gets the
SAME mesh (vertex order, UVs, mirror pairs, weights): the MakeHuman base mesh hm08 (CC0 since 2020-09, shipped with the
MPFB extension of Blender), posed by the landmark rig's joints and registered onto the skin (body_morph.nricp).

    python clean_body.py template [<mpfb data dir> <out template.npz>]     (no paths: <work_dir>/clean_body/template.npz, MPFB found by itself)
    (a BARE generated model, before any skeleton, goes through clean_body_bare.py: its `run` does all the steps)
    python clean_body.py wrap <template.npz> <rigged.glb> <landmarks.json> <out dir>      -> wrap.npz, report.json
    python clean_body.py bakeobj <template.npz> <wrap.npz> <out.obj>                       the body as the bake reads it
    (blender_clean_body.py bake <rigged.glb> <out.obj> <bake dir>, through blender_queue.py)
    python clean_body.py maps <bake dir> <maps dir>                                        -> color.png, normal.png, orm.png
    python clean_body.py glb <template.npz> <wrap dir> <host.glb> <out.glb> [sym=0..1] [weights=template|carried] [maps=<dir>]
    python clean_body.py measure [tpl=<template.npz>] <glb> ...                            mesh numbers as JSON
    python clean_body.py obj <template.npz> <wrap.npz> <posed|raw|V> <out.obj>             quads, to look at

template: the body group of base.obj (13 380 vertices, quads; helpers and joint cubes dropped), its UVs, the joints of
MPFB's Mixamo rig (cube middles / vertex means), MPFB's Mixamo weights, the mirror table (hm08.mirror); what a ray from
outside can reach (the mouth bag, the eye sockets behind the helper eyeballs are not registered); named points of the
face, the ears and the toes (the vertex an MPFB target moves most).
wrap: template joints onto the character's (each bone: head on head, turned, stretched along; across by the girth of
the skin that hangs on that bone), linear blend; then non-rigid ICP (Amberg, as body_morph.nricp, with each edge's own
stiffness: ears stiffer) with landmark pairs - rings round every bone on both surfaces, finger and toe tips, the eyes'
corners, the nose's tip (the LOWEST point of its front: a hooked nose), the ears' extremes. Deep grooves of the skin
(behind a standing collar, between fingers grown together) are left out; then each vertex along its own normal onto
the skin, turned faces unfolded, what came to lie under a layer of the skin lifted onto it.
glb: host (the rigged model, or its clips file) with the skin mesh replaced by the template: same skin, same joints,
same inverse binds (sym > 0: joints mirrored too), weights carried from the character's skin or the template's own.
The face's morph targets are NOT carried (the pilot's limit); the eyes, teeth and tongue meshes stay as they are.
Measured on hero_goblin_undercloth (0.947 m): 115 738 -> 26 756 triangles, 332 -> 0 open edges, to the skin 0.48 mm
mean / 2.9 mm p95, from the skin 0.64 / 2.2; wrap 65 s (+ ~9 min once for the grooves), clips unchanged.
"""
import gzip
import json
import sys
import time
from pathlib import Path

import numpy as np
import scipy.sparse as sp
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import body_morph as bm  # noqa: E402

SIDES = (("l", "Left"), ("r", "Right"))
FINGERS = ("Thumb", "Index", "Middle", "Ring", "Pinky")


def log(*a):
    print(*a, flush=True)


# ---------------------------------------------------------------- rays
def _kernel():
    import numba as nb
    nb.set_num_threads(min(4, nb.config.NUMBA_NUM_THREADS))

    @nb.njit(parallel=True, fastmath=True, cache=True)
    def first(O, D, v0, e1, e2, tmin, tmax):
        n, m = O.shape[0], v0.shape[0]
        T = np.full(n, np.inf)
        K = np.full(n, -1, np.int64)
        for i in nb.prange(n):
            ox, oy, oz = O[i, 0], O[i, 1], O[i, 2]
            dx, dy, dz = D[i, 0], D[i, 1], D[i, 2]
            best, bk = tmax, -1
            for k in range(m):
                ax, ay, az = e1[k, 0], e1[k, 1], e1[k, 2]
                bx, by, bz = e2[k, 0], e2[k, 1], e2[k, 2]
                px, py, pz = dy * bz - dz * by, dz * bx - dx * bz, dx * by - dy * bx
                det = ax * px + ay * py + az * pz
                if abs(det) < 1e-14:
                    continue
                inv = 1.0 / det
                tx, ty, tz = ox - v0[k, 0], oy - v0[k, 1], oz - v0[k, 2]
                u = (tx * px + ty * py + tz * pz) * inv
                if u < 0.0 or u > 1.0:
                    continue
                qx, qy, qz = ty * az - tz * ay, tz * ax - tx * az, tx * ay - ty * ax
                w = (dx * qx + dy * qy + dz * qz) * inv
                if w < 0.0 or u + w > 1.0:
                    continue
                t = (bx * qx + by * qy + bz * qz) * inv
                if t > tmin and t < best:
                    best, bk = t, k
            if bk >= 0:
                T[i], K[i] = best, bk
        return T, K
    return first


_FIRST = None


def rays(O, D, V, F, tmin=1e-5, tmax=1e9):
    """first hit of each ray: distance (inf = none), triangle, the triangle's unit normal"""
    global _FIRST
    if _FIRST is None:
        _FIRST = _kernel()
    v0 = np.ascontiguousarray(V[F[:, 0]]); e1 = np.ascontiguousarray(V[F[:, 1]] - v0); e2 = np.ascontiguousarray(V[F[:, 2]] - v0)
    T, K = _FIRST(np.ascontiguousarray(O, float), np.ascontiguousarray(D, float), v0, e1, e2, tmin, tmax)
    fn = np.cross(e1, e2)
    fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-15)
    N = np.zeros_like(O, dtype=float)
    N[K >= 0] = fn[K[K >= 0]]
    return T, K, N


def _grid_kernel():
    import numba as nb
    nb.set_num_threads(min(4, nb.config.NUMBA_NUM_THREADS))

    @nb.njit(cache=True)
    def build(v0, e1, e2, lo, cell, dims):
        m = v0.shape[0]
        nc = dims[0] * dims[1] * dims[2]
        count = np.zeros(nc + 1, np.int64)
        box = np.empty((m, 6), np.int64)
        for k in range(m):
            for a in range(3):
                p0, p1, p2 = v0[k, a], v0[k, a] + e1[k, a], v0[k, a] + e2[k, a]
                box[k, a] = min(max(int((min(p0, p1, p2) - lo[a]) / cell), 0), dims[a] - 1)
                box[k, a + 3] = min(max(int((max(p0, p1, p2) - lo[a]) / cell), 0), dims[a] - 1)
            for ix in range(box[k, 0], box[k, 3] + 1):
                for iy in range(box[k, 1], box[k, 4] + 1):
                    for iz in range(box[k, 2], box[k, 5] + 1):
                        count[(ix * dims[1] + iy) * dims[2] + iz + 1] += 1
        start = np.cumsum(count)
        fill = start[:-1].copy()
        items = np.empty(start[-1], np.int64)
        for k in range(m):
            for ix in range(box[k, 0], box[k, 3] + 1):
                for iy in range(box[k, 1], box[k, 4] + 1):
                    for iz in range(box[k, 2], box[k, 5] + 1):
                        c = (ix * dims[1] + iy) * dims[2] + iz
                        items[fill[c]] = k
                        fill[c] += 1
        return start, items

    @nb.njit(parallel=True, fastmath=True, cache=True)
    def blocked(O, D, reach, v0, e1, e2, lo, cell, dims, start, items, tmin):
        n = O.shape[0]
        out = np.zeros(n, np.bool_)
        for i in nb.prange(n):
            ox, oy, oz = O[i, 0], O[i, 1], O[i, 2]
            dx, dy, dz = D[i, 0], D[i, 1], D[i, 2]
            c0 = np.empty(3, np.int64); c1 = np.empty(3, np.int64)
            for a in range(3):
                p, q = O[i, a], O[i, a] + D[i, a] * reach
                c0[a] = min(max(int((min(p, q) - lo[a]) / cell), 0), dims[a] - 1)
                c1[a] = min(max(int((max(p, q) - lo[a]) / cell), 0), dims[a] - 1)
            hit = False
            for ix in range(c0[0], c1[0] + 1):
                if hit:
                    break
                for iy in range(c0[1], c1[1] + 1):
                    if hit:
                        break
                    for iz in range(c0[2], c1[2] + 1):
                        if hit:
                            break
                        c = (ix * dims[1] + iy) * dims[2] + iz
                        for j in range(start[c], start[c + 1]):
                            k = items[j]
                            ax, ay, az = e1[k, 0], e1[k, 1], e1[k, 2]
                            bx, by, bz = e2[k, 0], e2[k, 1], e2[k, 2]
                            px, py, pz = dy * bz - dz * by, dz * bx - dx * bz, dx * by - dy * bx
                            det = ax * px + ay * py + az * pz
                            if abs(det) < 1e-14:
                                continue
                            inv = 1.0 / det
                            tx, ty, tz = ox - v0[k, 0], oy - v0[k, 1], oz - v0[k, 2]
                            u = (tx * px + ty * py + tz * pz) * inv
                            if u < 0.0 or u > 1.0:
                                continue
                            qx, qy, qz = ty * az - tz * ay, tz * ax - tx * az, tx * ay - ty * ax
                            w = (dx * qx + dy * qy + dz * qz) * inv
                            if w < 0.0 or u + w > 1.0:
                                continue
                            t = (bx * qx + by * qy + bz * qz) * inv
                            if t > tmin and t < reach:
                                hit = True
                                break
            out[i] = hit
        return out
    return build, blocked


_GRID = None


class Grid:
    """the mesh's triangles in 1 cm boxes: does a SHORT ray meet the mesh (only the boxes round the ray are looked at -
    the groove search over a 100 000 triangle skin took 9 minutes ray against every triangle, seconds this way)"""
    def __init__(self, V, F, cell=.01):
        global _GRID
        if _GRID is None:
            _GRID = _grid_kernel()
        self.v0 = np.ascontiguousarray(V[F[:, 0]], float)
        self.e1 = np.ascontiguousarray(V[F[:, 1]] - self.v0); self.e2 = np.ascontiguousarray(V[F[:, 2]] - self.v0)
        self.lo = V.min(0) - 1e-6
        self.cell = cell
        self.dims = np.maximum(np.ceil((V.max(0) - self.lo) / cell).astype(np.int64), 1)
        self.start, self.items = _GRID[0](self.v0, self.e1, self.e2, self.lo, cell, self.dims)

    def blocked(self, O, D, reach, tmin=1e-5):
        return _GRID[1](np.ascontiguousarray(O, float), np.ascontiguousarray(D, float), float(reach), self.v0, self.e1, self.e2,
                        self.lo, self.cell, self.dims, self.start, self.items, tmin)


def openness(P, N, V, F, n=24, reach=.12, seed=1):
    """the share of rays out of each point (round its normal) that get away from the mesh within reach"""
    rng = np.random.default_rng(seed)
    d = rng.normal(size=(n, 3))
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    out = np.zeros(len(P))
    grid = Grid(V, F)
    for k in range(n):
        dd = np.where(((N * d[k]).sum(1) < 0)[:, None], -d[k], d[k]) * .7 + N * .3
        dd /= np.linalg.norm(dd, axis=1, keepdims=True)
        out += ~grid.blocked(P + N * 1e-4, dd, reach)
    return out / n


def visible(P, N, V, F, n=24, reach=.12, seed=1):
    """True where some ray out of the point gets away"""
    return openness(P, N, V, F, n, reach, seed) > 0


# ---------------------------------------------------------------- template
def read_obj(path):
    v, vt, faces, group = [], [], [], None
    for line in open(path, encoding="utf-8", errors="replace"):
        if line.startswith("v "):
            v.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("vt "):
            vt.append([float(x) for x in line.split()[1:3]])
        elif line.startswith("g "):
            group = line.split()[1]
        elif line.startswith("f "):
            c = [p.split("/") for p in line.split()[1:]]
            faces.append((group, [int(p[0]) - 1 for p in c], [int(p[1]) - 1 if len(p) > 1 and p[1] else -1 for p in c]))
    return np.array(v), np.array(vt), faces


def template(data, out):
    data = Path(data)
    v, vt, faces = read_obj(data / "3dobjs" / "base.obj")
    groups = json.loads((data / "mesh_metadata" / "basemesh_vertex_groups.json").read_text())
    nb = groups["body"][0][1] + 1
    quads = np.array([f[1] for f in faces if f[0] == "body"])
    quv = np.array([f[2] for f in faces if f[0] == "body"])
    if quads.shape[1] != 4 or quads.max() >= nb:
        raise ValueError("the body group is not what was expected")
    occ = np.array([f[1] for f in faces if f[0] in ("helper-l-eye", "helper-r-eye")])
    cubes = {k: v[a:b + 1].mean(0) for k, r in groups.items() if k.startswith("joint-") for a, b in r[:1]}
    ground = cubes["joint-ground"]
    S = 0.1                                           # (the obj is in decimetres, y up, z forward - as glTF)
    V = (v[:nb] - ground) * S
    cubes = {k: (p - ground) * S for k, p in cubes.items()}
    rig = json.loads((data / "rigs" / "standard" / "rig.mixamo.json").read_text())["bones"]
    J = {}
    for name, b in rig.items():
        h = b["head"]
        J[name.split(":")[-1]] = cubes[h["cube_name"]] if h["strategy"] == "CUBE" else V[h["vertex_indices"]].mean(0) \
            if max(h["vertex_indices"]) < nb else (v[h["vertex_indices"]].mean(0) - ground) * S
    wj = json.loads((data / "rigs" / "standard" / "weights.mixamo.json").read_text())["weights"]
    wnames = sorted(k.split(":")[-1] for k in wj)
    W = np.zeros((nb, len(wnames)))
    for k, pairs in wj.items():
        a = np.array([p for p in pairs if p[0] < nb])
        if len(a):
            W[a[:, 0].astype(int), wnames.index(k.split(":")[-1])] = a[:, 1]
    W /= np.maximum(W.sum(1, keepdims=True), 1e-9)
    mirror = np.arange(nb)
    for line in (data / "mesh_metadata" / "hm08.mirror").read_text().split("\n"):
        p = line.split()
        if len(p) >= 2 and int(p[0]) < nb and int(p[1]) < nb:
            mirror[int(p[0])] = int(p[1])
    # extra points of the skeleton the wrap needs: finger and toe ends, the head's top, the eyes, the jaw
    X = {}
    for s, side in SIDES:
        for n, f in enumerate(FINGERS, 1):
            X[f"{side}Hand{f}4"] = cubes[f"joint-{s}-finger-{n}-4"]
        X[f"{side}ToeEnd"] = cubes[f"joint-{s}-toe-2-4"]
        X[f"{side}Eye"] = cubes[f"joint-{s}-eye"]
        for n in range(1, 6):
            X[f"{side}Toe{n}"] = cubes[f"joint-{s}-toe-{n}-{3 if n == 1 else 4}"]
    X["Jaw"] = cubes["joint-jaw"]
    X["HeadTop"] = cubes["joint-head-2"]
    X["Mouth"] = cubes["joint-mouth"]
    # what a ray from outside can reach (the mouth bag and the eye sockets behind the eyeballs cannot be registered)
    F = np.r_[quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]]
    VO = (v - ground) * S
    FO = np.r_[F, occ[:, [0, 1, 2]], occ[:, [0, 2, 3]]]
    outer = visible(V, bm.vnormals(V, F)[0], VO, FO)
    outer &= outer[mirror]
    socket = np.zeros(nb, bool)             # the eye sockets: what lies inside or behind the helper eyeballs
    for g_ in ("helper-l-eye", "helper-r-eye"):
        a_, b_ = groups[g_][0]
        ball = VO[a_:b_ + 1]
        c_ = (ball.max(0) + ball.min(0)) / 2
        r_ = np.linalg.norm(ball - c_, axis=1).max()
        d_ = np.linalg.norm(V - c_, axis=1)
        socket |= (d_ < 1.03 * r_) | ((d_ < 1.7 * r_) & (V[:, 2] < c_[2]) & ~outer)
    socket |= socket[mirror]
    outer &= ~socket
    # named points of the face and the ears: the vertex an MPFB target moves most
    def peak(rel, pick=None):
        rows = [ln.split() for ln in gzip.open(data / "targets" / rel, "rt") if ln.strip() and not ln.startswith("#")]
        idx = np.array([int(r[0]) for r in rows]); d = np.array([[float(x) for x in r[1:4]] for r in rows])
        ok = idx < nb
        idx, d = idx[ok], d[ok]
        m = np.linalg.norm(d, axis=1) * (1 if pick is None else pick(V[idx]))
        return int(idx[np.argmax(m)])
    L = {"mouth_corner_L": peak("mouth/mouth-angles-up.target.gz", lambda p: p[:, 0] > 0),
         "eye_out_L": peak("eyes/l-eye-corner1-up.target.gz"), "eye_in_L": peak("eyes/l-eye-corner2-up.target.gz"),
         "eye_bot_L": 6862, "eye_top_L": 6873, "ear_tip_L": peak("ears/l-ear-shape-pointed.target.gz"),
         "ear_lobe_L": peak("ears/l-ear-lobe-incr.target.gz")}
    for k in list(L):
        L[k[:-1] + "R"] = int(mirror[L[k]])
    mid = np.where((mirror == np.arange(nb)) & outer)[0]
    face = mid[(V[mid, 1] > J["Head"][1]) & (V[mid, 2] > J["Head"][2])]
    L["nose_tip"] = int(face[np.argmax(V[face, 2])])
    L["head_top"] = int(mid[np.argmax(V[mid, 1])])
    yc = V[L["mouth_corner_L"], 1]
    up = face[(V[face, 1] > yc + .002) & (V[face, 1] < yc + .012)]
    lo = face[(V[face, 1] < yc - .002) & (V[face, 1] > yc - .016)]
    L["lip_top"] = int(up[np.argmax(V[up, 2])]); L["lip_bot"] = int(lo[np.argmax(V[lo, 2])])
    def moved(rel):
        rows = [ln.split() for ln in gzip.open(data / "targets" / rel, "rt") if ln.strip() and not ln.startswith("#")]
        idx = np.array([int(r[0]) for r in rows])
        return idx[idx < nb]
    detail = np.zeros(nb)
    for rel in ("ears/l-ear-wing-incr", "ears/l-ear-shape-pointed", "ears/l-ear-lobe-incr", "ears/r-ear-wing-incr",
                "ears/r-ear-shape-pointed", "ears/r-ear-lobe-incr"):
        detail[moved(rel + ".target.gz")] = 1
    ear = detail > 0
    vis = np.where(outer)[0]
    for s_, side in (("L", "Left"), ("R", "Right")):
        for n in range(1, 6):
            L[f"toe{n}_{s_}"] = int(vis[np.argmin(np.linalg.norm(V[vis] - X[f"{side}Toe{n}"] - [0, 0, .01], axis=1))])
    np.savez_compressed(out, V=V, Q=quads, QUV=quv, UV=vt, W=W, wnames=np.array(wnames), mirror=mirror, outer=outer, detail=detail, ear=ear, socket=socket,
                        lnames=np.array(sorted(L)), L=np.array([L[k] for k in sorted(L)]),
                        jnames=np.array(sorted(J)), J=np.array([J[k] for k in sorted(J)]),
                        xnames=np.array(sorted(X)), X=np.array([X[k] for k in sorted(X)]))
    miss = np.abs(V[mirror] * [-1, 1, 1] - V).max()
    log("TEMPLATE_OK", json.dumps({"verts": int(nb), "quads": int(len(quads)), "uvs": int(len(vt)), "height": float(V[:, 1].max()),
                                   "bones": len(J), "weighted": len(wnames), "mirror_fixed": int((mirror == np.arange(nb)).sum()),
                                   "mirror_miss_mm": float(miss * 1000), "outer": int(outer.sum()),
                                   "marks": {k: [int(i), np.round(V[i], 3).tolist()] for k, i in L.items() if not k.endswith("R")}}))


class Template:
    def __init__(self, path):
        z = np.load(path, allow_pickle=False)
        self.V, self.Q, self.QUV, self.UV, self.W, self.mirror = z["V"], z["Q"], z["QUV"], z["UV"], z["W"], z["mirror"]
        self.wnames = [str(x) for x in z["wnames"]]
        self.J = {str(k): p for k, p in zip(z["jnames"], z["J"])}
        self.X = {str(k): p for k, p in zip(z["xnames"], z["X"])}
        self.outer = z["outer"]
        self.detail, self.ear = z["detail"], z["ear"]
        self.socket = z["socket"]
        self.L = {str(k): int(i) for k, i in zip(z["lnames"], z["L"])}
        self.F = np.r_[self.Q[:, [0, 1, 2]], self.Q[:, [0, 2, 3]]]
        e = np.r_[self.Q[:, [0, 1]], self.Q[:, [1, 2]], self.Q[:, [2, 3]], self.Q[:, [3, 0]]]
        self.E = np.unique(np.sort(e, axis=1), axis=0)


def open_edges(F):
    e = np.sort(np.r_[F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]], axis=1)
    u, c = np.unique(e, axis=0, return_counts=True)
    return u[c == 1]


def loops(edges):
    """boundary loops (lists of vertex indices) of open edges"""
    nb = {}
    for a, b in edges:
        nb.setdefault(int(a), []).append(int(b)); nb.setdefault(int(b), []).append(int(a))
    seen, out = set(), []
    for s in nb:
        if s in seen:
            continue
        loop, cur, prev = [s], s, None
        seen.add(s)
        while True:
            nx = [x for x in nb[cur] if x != prev and x not in seen]
            if not nx:
                break
            prev, cur = cur, nx[0]
            seen.add(cur); loop.append(cur)
        out.append(loop)
    return out


# ---------------------------------------------------------------- the character
class Target:
    """the character's skin: welded surface, joints, the vertices' weights"""
    def __init__(self, glb, marks=None):
        g = bm.GLB(glb)
        self.g = g
        names, pos, kids, par = bm.skin_joints(g)
        self.names = names
        self.short = [n.split(":")[-1] for n in names]
        self.J = dict(zip(self.short, pos))
        self.par = {self.short[c]: self.short[q] for c, q in par.items()}
        self.mi = bm.body_of(g)
        P, I, Jn, Wt, N = [], [], [], [], []
        base = 0
        for pi, pr in enumerate(g.j["meshes"][self.mi]["primitives"]):
            mat = g.j["materials"][pr["material"]]["name"] if "material" in pr else ""
            if pi and mat != "eyelid_skin":          # (lip walls, the lid's rim: not the surface a body lies on)
                continue
            d = g.prim(self.mi, pi)
            P.append(d["POSITION"].astype(float)); I.append(d["indices"] + base)
            Jn.append(d["JOINTS_0"].astype(int)); Wt.append(d["WEIGHTS_0"].astype(float)); N.append(d["NORMAL"].astype(float))
            base += len(P[-1])
        P, I = np.concatenate(P), np.concatenate(I)
        first, inv = bm.weld(P)
        self.V = P[first]
        F = inv[I]
        self.F = F[(F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])]
        Jn, Wt = np.concatenate(Jn)[first], np.concatenate(Wt)[first]
        W = np.zeros((len(self.V), len(names)))
        np.add.at(W, (np.repeat(np.arange(len(self.V)), Jn.shape[1]), Jn.ravel()), Wt.ravel())
        self.W = W / np.maximum(W.sum(1, keepdims=True), 1e-9)
        self.raw_verts, self.raw_tris = int(len(P)), int(len(I))
        if marks:
            m = json.loads(Path(marks).read_text(encoding="utf-8"))
            self.marks = m
            mj = m["joints"]
            for s_, side in (("L", "Left"), ("R", "Right")):
                for f in FINGERS:
                    self.J[f"{side}Hand{f}4"] = np.array(mj[f"{f.lower()}4_{s_}"], float)
                self.J[f"{side}ToeEnd"] = np.array(mj[f"toe_end_{s_}"], float)
            self.J["HeadTop"] = np.array(mj["head_top"], float)

    @classmethod
    def from_markup(cls, glb, marks):
        """a BARE model (no skeleton yet) and its markup: the joints as marked, and for each vertex the bone whose
        line (joint to child joint) is nearest - enough to tell the body's parts apart (girth round a bone, the head,
        the feet); nothing here is a skin weight to animate by"""
        import landmarks as LM
        self = cls.__new__(cls)
        g = bm.GLB(glb)
        self.g = g
        m = json.loads(Path(marks).read_text(encoding="utf-8"))
        self.marks = m
        Wn, _ = g.node_world()
        self.mi = bm.body_of(g)
        node = next(i for i, n in enumerate(g.j["nodes"]) if n.get("mesh") == self.mi)
        P, I, base = [], [], 0
        for pi in range(len(g.j["meshes"][self.mi]["primitives"])):
            d = g.prim(self.mi, pi)
            P.append(d["POSITION"].astype(float) @ Wn[node][:3, :3].T + Wn[node][:3, 3]); I.append(d["indices"] + base)
            base += len(P[-1])
        P, I = np.concatenate(P), np.concatenate(I)
        first, inv = bm.weld(P)
        self.V = P[first]
        F = inv[I]
        self.F = F[(F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])]
        self.raw_verts, self.raw_tris = int(len(P)), int(len(I))
        bones = {k: v for k, v in LM.bone_names(m.get("naming", "mixamo")).items() if k in m["joints"]}
        self.names = list(bones.values())
        self.short = [n.split(":")[-1] for n in self.names]
        ids = list(bones)
        mj = {k: np.array(v, float) for k, v in m["joints"].items()}
        self.J = {s: mj[k] for k, s in zip(ids, self.short)}
        self.par = {self.short[ids.index(c)]: self.short[ids.index(q)] for c, q in m["parents"].items() if q in bones and c in bones}
        for s_, side in (("L", "Left"), ("R", "Right")):
            for f in FINGERS:
                self.J[f"{side}Hand{f}4"] = mj[f"{f.lower()}4_{s_}"]
            self.J[f"{side}ToeEnd"] = mj[f"toe_end_{s_}"]
        self.J["HeadTop"] = mj["head_top"]
        segs = [(ids.index(q), mj[q], mj[c]) for c, q in m["parents"].items() if q in bones and c in mj]
        best = np.full(len(self.V), np.inf)
        own = np.zeros(len(self.V), int)
        for k, a, b in segs:
            ab = b - a
            tt = np.clip((self.V - a) @ ab / max(ab @ ab, 1e-12), 0, 1)
            d = np.linalg.norm(self.V - a - tt[:, None] * ab, axis=1)
            nearer = d < best
            best[nearer], own[nearer] = d[nearer], k
        self.W = np.zeros((len(self.V), len(ids)))
        self.W[np.arange(len(self.V)), own] = 1
        return self

    def group(self, *parts):
        """share of each vertex's weight on the bones whose name holds one of the parts"""
        k = [i for i, n in enumerate(self.short) if any(q in n for q in parts)]
        return self.W[:, k].sum(1)


def plan():
    """bone -> (parent, the child its axis points at, children for a full turn | "upright" | None)"""
    pl = {"Hips": (None, "Spine", ["Spine", "LeftUpLeg", "RightUpLeg"]), "Spine": ("Hips", "Spine1", None),
          "Spine1": ("Spine", "Spine2", None),
          "Spine2": ("Spine1", "Neck", ["Neck", "LeftArm", "RightArm", "LeftShoulder", "RightShoulder"]),
          "Neck": ("Spine2", "Head", None), "Head": ("Neck", "HeadTop", "upright")}
    for side in ("Left", "Right"):
        pl[side + "Shoulder"] = ("Spine2", side + "Arm", None)
        pl[side + "Arm"] = (side + "Shoulder", side + "ForeArm", None)
        pl[side + "ForeArm"] = (side + "Arm", side + "Hand", None)
        pl[side + "Hand"] = (side + "ForeArm", side + "HandMiddle1", [f"{side}Hand{f}1" for f in FINGERS])
        for f in FINGERS:
            for k in (1, 2, 3):
                pl[f"{side}Hand{f}{k}"] = (f"{side}Hand{f}{k - 1}" if k > 1 else side + "Hand", f"{side}Hand{f}{k + 1}", None)
        pl[side + "UpLeg"] = ("Hips", side + "Leg", None)
        pl[side + "Leg"] = (side + "UpLeg", side + "Foot", None)
        pl[side + "Foot"] = (side + "Leg", side + "ToeBase", [side + "ToeBase", side + "Leg"])
        pl[side + "ToeBase"] = (side + "Foot", side + "ToeEnd", None)
    return pl


def pose(t, TJ, girth, g0):
    """the template carried onto the character's joints: per bone head on head, turned, stretched along its axis by
    the bones' lengths and across by girth[bone] (g0 where not given); linear blend by the template's own weights"""
    TP = {**t.J, **t.X}
    R, M = {}, {}
    for name, (par, child, multi) in plan().items():
        dm, dw = TP[child] - TP[name], TJ[child] - TJ[name]
        s_ = np.linalg.norm(dw) / np.linalg.norm(dm)
        if multi == "upright":
            Ri = np.eye(3)
        elif multi:
            A = np.array([TP[k] - TP[name] for k in multi]); B = np.array([TJ[k] - TJ[name] for k in multi])
            Ri = bm.kabsch(A, B)
            if child not in multi or len(multi) > 2:
                s_ = float(np.mean(np.linalg.norm(B, axis=1) / np.linalg.norm(A, axis=1)))
        else:
            Ri = bm.rot_between(R[par] @ dm, dw) @ R[par]
        a = dm / np.linalg.norm(dm)
        g = s_ if multi == "upright" else girth.get(name, g0)
        R[name] = Ri
        M[name] = (Ri @ (g * np.eye(3) + (s_ - g) * np.outer(a, a)), TP[name], TJ[name])
    out = np.zeros_like(t.V)
    Wp = pose_weights(t)
    for k, name in enumerate(t.wnames):
        M3, a, b = M[name]
        out += Wp[:, k:k + 1] * ((t.V - a) @ M3.T + b)
    return out


_POSE_W = {}


def pose_weights(t, rounds=10):
    """the template's weights spread a little over the mesh, for the POSE only: MPFB's Mixamo weights change over one
    or two rings at the neck, and a head and a neck that are scaled and turned differently met in a step all round
    the neck - the registration keeps what it is given, so the step stayed as a sharp line under the back of the head"""
    key = id(t)
    if key not in _POSE_W:
        n = len(t.V)
        A = sp.csr_matrix((np.ones(len(t.E) * 2), (np.r_[t.E[:, 0], t.E[:, 1]], np.r_[t.E[:, 1], t.E[:, 0]])), shape=(n, n))
        deg = np.maximum(np.asarray(A.sum(1)).ravel(), 1)[:, None]
        W = t.W.copy()
        digits = np.array([("Hand" in nm and nm[-1] in "123") or "Toe" in nm for nm in t.wnames])
        keep = W[:, digits].sum(1) > .3                     # (fingers and toes fold at their knuckles: not blurred)
        for _ in range(rounds):
            Wn = .5 * W + .5 * (A @ W) / deg
            Wn[keep] = W[keep]
            W = Wn
        _POSE_W[key] = W / np.maximum(W.sum(1, keepdims=True), 1e-9)
    return _POSE_W[key]


def ring_rays(TJ, bones, ts, nd):
    O, D, own = [], [], []
    pl = plan()
    for name in bones:
        child = pl[name][1]
        a = TJ[child] - TJ[name]
        L = np.linalg.norm(a)
        a /= L
        u = np.cross(a, [0, 0, 1.0]) if abs(a[2]) < .9 else np.cross(a, [1.0, 0, 0])
        u /= np.linalg.norm(u)
        w = np.cross(a, u)
        for f in ts:
            for q in np.arange(nd) * 2 * np.pi / nd:
                O.append(TJ[name] + a * L * f); D.append(np.cos(q) * u + np.sin(q) * w); own.append(name)
    return np.array(O), np.array(D), np.array(own)


def _radius(P, a, b):
    ab = b - a
    tt = (P - a) @ ab / (ab @ ab)
    m = (tt > .15) & (tt < .85)
    if m.sum() < 12:
        return None
    return float(np.median(np.linalg.norm(P[m] - a - tt[m, None] * ab, axis=1)))


def girths(t, tg, g0):
    """how thick the character is round each bone against the template: the median distance from the bone line of
    the skin that hangs on that bone (both in their own rest poses)"""
    TP = {**t.J, **t.X}
    out = {}
    for name, (par, child, multi) in plan().items():
        if name == "Head" or name not in tg.short:
            continue
        if name == "Neck":
            # the neck: rays from the middle of its bone line, sideways and back (by the skin that hangs on it the chin
            # and the jaw counted - twice too thick, a ring under the chin; left at the body's scale it came out a
            # third too thin on a sinewy neck and the skin tore at the shoulder)
            a_, b_ = tg.J[name], tg.J[child]
            ax = (b_ - a_) / np.linalg.norm(b_ - a_)
            dirs = []
            for q in np.radians([60, 90, 120, 150, 180, 210, 240, 270, 300]):       # (not forwards: the chin hangs there)
                d_ = np.array([np.sin(q), 0, np.cos(q)])
                d_ -= ax * (d_ @ ax)
                dirs.append(d_ / np.linalg.norm(d_))
            O = np.array([a_ + (b_ - a_) * f for f in (.35, .5, .65) for _ in dirs])
            T, _, _ = rays(O, np.array(dirs * 3), tg.V, tg.F, tmax=.3)
            rs = _radius(t.V[t.W[:, t.wnames.index(name)] > .4], TP[name], TP[child])
            if rs and np.isfinite(T).sum() >= 9:
                out[name] = float(np.clip(np.median(T[np.isfinite(T)]) / rs, .5 * g0, 2.4 * g0))
            continue
        rs = _radius(t.V[t.W[:, t.wnames.index(name)] > .4], TP[name], TP[child])
        rt = _radius(tg.V[tg.W[:, tg.short.index(name)] > .4], tg.J[name], tg.J[child])
        if rs and rt:
            out[name] = float(np.clip(rt / rs, .5 * g0, 2.4 * g0))
    return out


def fit_ears(t, tg, Vp, log=log):
    """the posed template's ears drawn out to the character's own before the registration: each ear turned and
    stretched along its axis (from where it joins the head to its tip) onto the character's ear axis, a little wider
    with it; the ring where it joins the head stays, the move grows along the ear. A long pointed ear is several
    human ears long - the registration alone, stiff there, left it 22-25 mm short of the tip.
    (Tried first: scaling the ear's box out / up / deep about its middle - the ring at the head moved too and tore off.)"""
    Vp = Vp.copy()
    head = np.where(tg.group("Head", "Jaw", "lip", "Eye") > .6)[0]
    hv = tg.V[head]
    cx = tg.J["Head"][0]
    said = {}
    on_ear = t.ear[t.E]
    ring = np.unique(t.E[on_ear[:, 0] != on_ear[:, 1]][on_ear[on_ear[:, 0] != on_ear[:, 1]]])      # ear vertices next to the head's
    nbrs = {}
    for a_, b_ in t.E:
        nbrs.setdefault(int(a_), []).append(int(b_)); nbrs.setdefault(int(b_), []).append(int(a_))
    for name, sgn in (("L", 1), ("R", -1)):
        mine = np.where(t.ear & (sgn * t.V[:, 0] > 0))[0]
        root = ring[sgn * t.V[ring, 0] > 0]
        if len(root) < 3:
            continue
        a = Vp[root].mean(0)
        E = Vp[mine] - a
        tip_e = Vp[t.L[f"ear_tip_{name}"]] - a          # (the ear's own top point: the vertex MPFB's «pointed ear» moves most)
        Le = np.linalg.norm(tip_e)
        out0 = sgn * (Vp[mine, 0] - cx)
        T = hv[(sgn * (hv[:, 0] - cx) > out0.min() + .15 * np.ptp(out0)) & (np.linalg.norm(hv - a, axis=1) < 6 * Le)] - a
        if len(T) < 30:
            continue
        # the character's ear tip: what stands FARTHEST OUT from the head. (The farthest point from the ear's root was
        # taken first: on a wide head that is the side of the skull above the ear - the ear was drawn up along the head.)
        tip_t = T[np.argmax(sgn * T[:, 0])]
        Lt = np.linalg.norm(tip_t)
        k = float(np.clip(Lt / Le, .7, 5))
        ax = tip_e / Le
        turn = float(np.degrees(np.arccos(np.clip(ax @ tip_t / Lt, -1, 1))))
        R = bm.rot_between(tip_e, tip_t) if turn < 75 else np.eye(3)      # (a wild turn means the tips were not the same thing: stretch only)
        # k along the ear and sqrt(k) across - but only for what lies on the TIP's side of the root: stretched both
        # ways, the lobe went as far down towards the jaw as the tip went up (shards under the ear)
        along = E @ ax
        up_ = np.clip(along / (.3 * Le), 0, 1)[:, None]
        grown = E * (1 + (np.sqrt(k) - 1) * up_) + np.outer(np.maximum(along, 0) * (k - np.sqrt(k)), ax)
        # the ear's lower end (the lobe's side of the root) goes down to the character's: left short, the model's ear
        # bottom was baked onto the bare skin under the clean ear as a ball. (Drawing the lobe IN, as if a long ear had
        # none, was tried first and was wrong for the same reason.)
        low_e = float(max(-(along.min()), 1e-6))
        low_t = float(max(-(T @ (tip_t / Lt)).min(), 0))
        kl = float(np.clip(low_t / low_e, 1, 3))
        grown = grown + np.outer(np.minimum(along, 0) * (kl - 1), ax)
        new = a + grown @ R.T
        # how far each ear vertex is from the head, in rings of the mesh: the ear joins the head along a LINE (front and
        # back), so "far along the axis" is not "far from the head" - weighted by the axis the front edge tore off
        depth = np.full(len(t.V), -1)
        depth[root] = 0
        front = set(int(v) for v in root)
        for d_ in range(1, 12):
            nxt = {int(w_) for v in front for w_ in nbrs[v] if depth[w_] < 0 and t.ear[w_]}
            if not nxt:
                break
            depth[list(nxt)] = d_
            front = nxt
        dm = np.where(depth[mine] < 0, 0, depth[mine])
        w = np.clip(dm / 2.0, 0, 1)[:, None]          # (the ear is only two or three rings deep from the head to its rim)
        Vp[mine] = Vp[mine] + (new - Vp[mine]) * w * w * (3 - 2 * w)
        said[name] = {"longer": round(k, 2), "turned_deg": round(turn, 1)}
    log("ears drawn out:", json.dumps(said))
    return Vp


def landmarks(t, tg, Vp, log=log):
    """pairs (template vertex, place on the character): rings round the bones, finger tips, the face's marks"""
    pl = plan()
    bones = [b for b in pl if not b.endswith(("Head", "Neck", "Shoulder", "Hips", "Spine2", "Hand", "ToeBase"))]
    O, D, own = ring_rays(tg.J, bones, (.2, .4, .6, .8), 8)
    ts, _, ns = rays(O, D, Vp, t.F, tmax=.3)
    tt, _, nt = rays(O, D, tg.V, tg.F, tmax=.3)
    ok = np.isfinite(ts) & np.isfinite(tt)
    ok &= ((ns * D).sum(1) > .5) & ((nt * D).sum(1) > .5)
    ok[ok] &= np.abs(tt[ok] - ts[ok]) < .6 * np.maximum(tt[ok], ts[ok]) + .003
    hs, ht = O[ok] + D[ok] * ts[ok, None], O[ok] + D[ok] * tt[ok, None]
    outer = np.where(t.outer)[0]
    d, vi = cKDTree(Vp[outer]).query(hs)
    near = d < .006
    idx, pos, kind = list(outer[vi[near]]), list(ht[near]), ["ring"] * int(near.sum())
    tree = cKDTree(tg.V)

    def snap(p):
        return tg.V[tree.query(p)[1]]
    # finger tips: the farthest skin along the last phalanx, on both
    TP = {**t.J, **t.X}
    for side in ("Left", "Right"):
        for f in FINGERS:
            b3, b4 = f"{side}Hand{f}3", f"{side}Hand{f}4"
            ax = tg.J[b4] - tg.J[b3]
            L = np.linalg.norm(ax)
            ax /= L
            mine = np.where(t.W[:, t.wnames.index(b3)] > .5)[0]
            ti = mine[np.argmax((Vp[mine] - tg.J[b3]) @ ax)]
            rel = tg.V - tg.J[b3]
            al = rel @ ax
            ac = np.linalg.norm(rel - al[:, None] * ax, axis=1)
            cand = np.where((al > .3 * L) & (al < 2.5 * L) & (ac < .9 * L))[0]
            if len(cand):
                idx.append(ti); pos.append(tg.V[cand[np.argmax(al[cand])]]); kind.append("tip")
        # the toes' end and the heel's back
        fo, te = tg.J[side + "Foot"], tg.J[side + "ToeEnd"]
        ahead = (te - fo) * [1, 0, 1]
        ahead /= np.linalg.norm(ahead)
        foot_t = np.where(t.W[:, [t.wnames.index(side + "Foot"), t.wnames.index(side + "ToeBase")]].sum(1) > .7)[0]
        foot_c = np.where(tg.group(side + "Foot", side + "ToeBase", side + "Heel") > .7)[0]
        for sgn, nm in ((1, "toe"), (-1, "heel")):
            idx.append(foot_t[np.argmax(sgn * (Vp[foot_t] - fo) @ ahead)])
            pos.append(tg.V[foot_c[np.argmax(sgn * (tg.V[foot_c] - fo) @ ahead)]]); kind.append(nm)
    # the face: the markup's own marks, the nose, the crown, the ears' tips
    fm = tg.marks.get("face", {})
    for k in ("eye_in", "eye_out", "eye_top", "eye_bot", "mouth_corner"):
        for s_ in "LR":
            if f"{k}_{s_}" in fm:
                idx.append(t.L[f"{k}_{s_}"]); pos.append(snap(np.array(fm[f"{k}_{s_}"], float)))
                kind.append("eye" if k.startswith("eye") else "corner")     # (the mouth's corners hold its width to the end)
    for k in ("lip_top", "lip_bot"):
        if k in fm:
            idx.append(t.L[k]); pos.append(snap(np.array(fm[k], float))); kind.append("soft")
    head = np.where(tg.group("Head", "Jaw", "lip", "Eye") > .6)[0]
    hv = tg.V[head]
    cx = tg.J["Head"][0]
    eye_y = tg.J["LeftEye"][1] if "LeftEye" in tg.J else tg.J["Head"][1]
    mouth_y = fm["mouth_c"][1] if "mouth_c" in fm else fm["lip_top"][1] if "lip_top" in fm else tg.J["Head"][1]
    nose = head[(np.abs(hv[:, 0] - cx) < .004) & (hv[:, 1] < eye_y) & (hv[:, 1] > mouth_y)]
    if len(nose):
        # (a hooked nose hangs to the lips: its tip is the lowest point of its front, not the most forward one)
        idx.append(t.L["nose_tip"]); pos.append(tg.V[nose[np.argmax(tg.V[nose] @ [0, -.6, .8])]]); kind.append("nose")
    idx.append(t.L["head_top"]); pos.append(tg.V[head[np.argmax(hv[:, 1])]]); kind.append("soft")
    for s_, sgn in (("L", 1), ("R", -1)):
        # the ear: what stands out past its root, paired by its extremes (out, up, down, back, front)
        mine = np.where(t.ear & (sgn * t.V[:, 0] > 0))[0]
        root = np.abs(Vp[mine, 0] - cx).min()
        c = Vp[mine].mean(0)
        size = np.linalg.norm(Vp[mine] - c, axis=1).max()
        cand = head[(sgn * (hv[:, 0] - cx) > root) & (np.linalg.norm(hv - c, axis=1) < 3.0 * size)]
        if len(cand) > 20:
            # the ear's tip only: the template's own top point onto the character's point farthest out from the head.
            # (Seven extremes - out, up, down, back, front - were paired before: on a long ear they named different
            # places on the two, the pairs fought each other and were left 30-50 mm apart: the ear stayed small.)
            tip = cand[np.argmax(sgn * tg.V[cand, 0])]
            idx.append(t.L[f"ear_tip_{s_}"]); pos.append(tg.V[tip]); kind.append("ear")
            low = cand[np.argmin(tg.V[cand, 1])]             # ... and its lowest point: the lobe's
            idx.append(t.L[f"ear_lobe_{s_}"]); pos.append(tg.V[low]); kind.append("ear")
    for s_, side, sgn in (("L", "Left", 1), ("R", "Right", -1)):
        # the toes: peaks of the foot's front edge, counted across the foot (the big toe is the inner one)
        fo, te = tg.J[side + "Foot"], tg.J[side + "ToeEnd"]
        ahead = (te - fo) * [1, 0, 1]
        length = np.linalg.norm(ahead)
        ahead /= length
        across = np.array([ahead[2], 0, -ahead[0]]) * sgn          # (towards the little toe)
        foot_c = np.where(tg.group(side + "Foot", side + "ToeBase", side + "Heel") > .7)[0]
        rel = tg.V[foot_c] - fo
        al, ac = rel @ ahead, rel @ across
        front = al > .55 * length
        if front.sum() < 50:
            continue
        lo, hi = np.percentile(ac[front], [1, 99])
        bins = np.clip(((ac[front] - lo) / (hi - lo) * 40).astype(int), 0, 39)
        prof = np.full(40, -np.inf); arg = np.full(40, -1)
        for k, (b_, a_) in enumerate(zip(bins, al[front])):
            if a_ > prof[b_]:
                prof[b_], arg[b_] = a_, k
        prof[~np.isfinite(prof)] = np.nanmin(prof[np.isfinite(prof)])
        sm = np.convolve(np.pad(prof, 1, mode="edge"), [.25, .5, .25], mode="valid")
        peaks = [k for k in range(40) if sm[k] >= sm[max(k - 1, 0)] and sm[k] >= sm[min(k + 1, 39)] and (k == 0 or sm[k] > sm[k - 1] or k == 39 or sm[k] > sm[k + 1])]
        merged = []
        for k in peaks:                                            # (a flat top gives two neighbours: one of them)
            if merged and k - merged[-1] <= 2:
                if sm[k] > sm[merged[-1]]:
                    merged[-1] = k
            else:
                merged.append(k)
        if len(merged) == 5:
            src = np.where(front)[0]
            for n, k in enumerate(merged, 1):
                lo_k, hi_k = max(k - 1, 0), min(k + 1, 39)
                kk = max(range(lo_k, hi_k + 1), key=lambda q: prof[q])
                # (soft: a tip held to the end on ONE vertex drew the toe out into a spike)
                idx.append(t.L[f"toe{n}_{s_}"]); pos.append(tg.V[foot_c[src[arg[kk]]]]); kind.append("soft")
        else:                                                      # (toes grown together: five equal bands across)
            src = np.where(front)[0]
            band = np.clip(((ac[front] - lo) / (hi - lo) * 5).astype(int), 0, 4)
            for n in range(5):
                m = np.where(band == n)[0]
                if len(m):
                    idx.append(t.L[f"toe{n + 1}_{s_}"]); pos.append(tg.V[foot_c[src[m[np.argmax(al[front][m])]]]]); kind.append("soft")
    idx, pos, kind = np.array(idx), np.array(pos), np.array(kind)
    u, inv = np.unique(idx, return_inverse=True)       # (several rays on one vertex: their middle)
    P = np.zeros((len(u), 3)); n = np.zeros(len(u))
    np.add.at(P, inv, pos); np.add.at(n, inv, 1)
    strong = np.zeros(len(u))                      # the weight each named point keeps to the end (rings and soft ones fade out)
    strong[inv[~np.isin(kind, ("ring", "soft"))]] = 1

    log("landmarks", json.dumps({k: int((kind == k).sum()) for k in sorted(set(kind))}), "distinct", len(u))
    return u, P / n[:, None], strong


def nricp(V, F, E, ew, surf, mask, lm_idx, lm_pos, lm_floor, steps, Vt, Ft, max_d=.04, cos_min=np.cos(np.radians(70)), back=1.0, log=log):
    """Amberg's non-rigid ICP as in body_morph.nricp (an affine per vertex, neighbours alike, point to plane both ways,
    landmarks fading out), with each edge's own stiffness ew and no held part"""
    from scipy.sparse.linalg import factorized
    n = len(V)
    Vh = np.c_[V, np.ones(n)]
    rows = np.repeat(np.arange(n), 4); cols = (np.arange(n)[:, None] * 4 + np.arange(4)).ravel()
    Dm = sp.csr_matrix((Vh.ravel(), (rows, cols)), shape=(n, 4 * n))
    ne = len(E)
    r = np.repeat(np.arange(ne * 4), 2)
    ci = np.c_[E[:, 0:1] * 4 + np.arange(4), E[:, 1:2] * 4 + np.arange(4)]
    cc = np.stack([ci[:, :4], ci[:, 4:]], axis=2).reshape(-1)
    vv = (np.tile(np.array([1.0, -1.0]), ne * 4).reshape(ne, 8) * ew[:, None]).reshape(-1)
    MG = sp.csr_matrix((vv, (r, cc)), shape=(ne * 4, 4 * n))
    MGtMG = (MG.T @ MG).tocsc()
    X = np.zeros((4 * n, 3))
    X[0::4, 0] = 1; X[1::4, 1] = 1; X[2::4, 2] = 1
    DL = Dm[lm_idx]
    ntv = bm.vnormals(Vt, Ft)[0]
    rep = []
    for alpha, beta, iters in steps:
        for it in range(iters):
            cur = Dm @ X
            nc, _ = bm.vnormals(cur, F)
            cp, d, tn = surf.closest(cur)
            ok = (d < max_d) & ((nc * tn).sum(1) > cos_min)
            w = (mask * ok) ** 2
            cpl = cur + tn * ((cp - cur) * tn).sum(1, keepdims=True)
            lw = np.maximum(beta, lm_floor) ** 2                 # (rings fade out; named points keep a floor)
            A = (alpha ** 2) * MGtMG + Dm.T @ sp.diags(w) @ Dm + DL.T @ sp.diags(lw) @ DL
            b = Dm.T @ (w[:, None] * cpl) + DL.T @ (lw[:, None] * lm_pos)
            if back > 0:      # the character's own points pull the nearest place of the template (hollows are reached)
                ss = bm.Surface(cur, F, n=400_000, seed=it + 7)
                q, dq, nq = ss.closest(Vt)
                fq = ss.last_f
                bq = bm.bary(q, cur[F[fq, 0]], cur[F[fq, 1]], cur[F[fq, 2]])
                mq = (bq * mask[F[fq]]).sum(1)
                wq = (back * mq * ((dq < max_d) & ((nq * ntv).sum(1) > cos_min) & (mq > .5))) ** 2
                tq = q + ntv * ((Vt - q) * ntv).sum(1, keepdims=True)
                m_ = len(Vt)
                vk = F[fq]
                cq = (vk[:, :, None] * 4 + np.arange(4)).reshape(m_, 12)
                vals = (bq[:, :, None] * Vh[vk]).reshape(m_, 12)
                B = sp.csr_matrix((vals.ravel(), (np.repeat(np.arange(m_), 12), cq.ravel())), shape=(m_, 4 * n))
                A = A + B.T @ sp.diags(wq) @ B
                b = b + B.T @ (wq[:, None] * tq)
            solve = factorized(A.tocsc())
            Xn = np.column_stack([solve(b[:, k]) for k in range(3)])
            dx = np.abs(Xn - X).max()
            X = Xn
            if dx < 1e-4:
                break
        cur = Dm @ X
        _, d2, _ = surf.closest(cur)
        m = mask > .5
        rec = {"alpha": alpha, "valid": round(float(ok[m].mean()), 3), "mean_mm": round(float(d2[m].mean() * 1000), 3),
               "p95_mm": round(float(np.percentile(d2[m], 95) * 1000), 3), "flipped": int(bm.flipped(V, cur - V, F).sum())}
        rep.append(rec)
        log("  step", json.dumps(rec))
    return Dm @ X, rep


def settle(V, F, surf, mask, rounds=10, reach=.0025, cos_min=.7):
    """the last fraction of a millimetre: each vertex along its OWN normal onto the skin (no sliding along the
    surface), the moves smoothed over the neighbours; a vertex whose move would turn a face of its own stays"""
    n = len(V)
    E = np.r_[F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]
    A = sp.csr_matrix((np.ones(len(E) * 2), (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), shape=(n, n))
    A.data[:] = 1
    V = V.copy()
    for _ in range(rounds):
        nv, fn = bm.vnormals(V, F)
        cp, d, tn = surf.closest(V)
        ok = (d < reach) & ((nv * tn).sum(1) > cos_min) & (mask > .5)
        off = ((cp - V) * nv).sum(1) * ok
        wsum = A @ ok.astype(float) + ok
        sm = (A @ off + off) / np.maximum(wsum, 1)            # (those with no place of their own take the neighbours' move)
        off = np.where(ok, .7 * off + .3 * sm, sm * (wsum > 0))
        move = nv * off[:, None]
        for _ in range(4):
            W = V + move
            fa = np.cross(W[F[:, 1]] - W[F[:, 0]], W[F[:, 2]] - W[F[:, 0]])
            cosd = (fa * fn).sum(1) / np.maximum(np.linalg.norm(fa, axis=1) * np.linalg.norm(fn, axis=1), 1e-20)
            bad = cosd < .5                                     # (a face may not turn more than 60 degrees in one round)
            if not bad.any():
                break
            move[np.unique(F[bad])] = 0
        V += move
    return V


def uncrease(Vp, V, F, limits=(45, 75), rounds=10, only=None):
    """pockets and pinches the registration left (a standing collar's edge, toes grown together): where the angle
    between two faces grew by more than limits[0] to more than limits[1] degrees, the moves round that edge are
    smoothed - the same test the character constructor uses on a morph (goblin_reference.creases)"""
    import goblin_reference as gr
    ef = gr.pairs(F)
    n = len(V)
    E = np.r_[F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]
    A = sp.csr_matrix((np.ones(len(E) * 2), (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), shape=(n, n))
    A.data[:] = 1
    deg = np.maximum(np.asarray(A.sum(1)).ravel(), 1)
    D = V - Vp
    hist = []
    for r in range(rounds):
        sharp = gr.creases(Vp, F, D, ef, limits)
        if only is not None:                       # (creases looked for in a part of the mesh only: the ears)
            sharp = sharp[only[sharp].all(1)]
        hist.append(int(len(sharp)))
        if not len(sharp):
            break
        sel = np.zeros(n, bool)
        sel[sharp.ravel()] = True
        for _ in range(2 + r // 3):
            sel |= A @ sel.astype(float) > 0
        if only is not None:
            sel &= only
        for _ in range(6):
            D[sel] = .5 * D[sel] + .5 * ((A @ D) / deg[:, None])[sel]
    return Vp + D, hist

def lift(V, F, tg, mask, reach=.012, rounds=2, along=.6):
    """where the body came to lie UNDER a layer of the skin (the neck inside a standing collar: the generated model
    has the hidden neck there too), it is brought up onto that layer: a ray out of the vertex that leaves the skin
    through a face's back side means there is skin above. Only where that layer lies ALONG the body's surface (its
    normal within ~50 degrees of the vertex's) and a neighbour is under it too: between a bare neck's sinews a lone
    vertex saw the next fold's back and jumped out - a jagged edge at the neck's base."""
    n = len(V)
    E = np.r_[F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]
    A = sp.csr_matrix((np.ones(len(E) * 2), (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), shape=(n, n))
    A.data[:] = 1
    deg = np.maximum(np.asarray(A.sum(1)).ravel(), 1)
    V = V.copy()
    total = 0
    for _ in range(rounds):
        nv, _ = bm.vnormals(V, F)
        T, K, N = rays(V + nv * 2e-4, nv, tg.V, tg.F, tmax=reach)
        under = np.isfinite(T) & ((N * nv).sum(1) > along) & (mask > .5)
        under &= (A @ under.astype(float)) >= 2
        off = np.where(under, T + 3e-4, 0.0)
        near = (A @ under.astype(float)) > 0
        sm = (A @ off) / deg
        off = np.where(under, off, np.where(near, sm * .5, 0))
        V += nv * off[:, None]
        total += int(under.sum())
    return V, total


STEPS = [(50, 10, 3), (20, 8, 3), (8, 5, 3), (3, 3, 3), (1.5, 1.5, 3), (.8, .5, 3), (.4, .2, 4)]   # (stiffness, landmarks, iterations)


def distances(Va, Fa, Vb, Fb, pts=None):
    """from surface A's points to surface B, in mm: stats and the distances themselves"""
    sb = bm.Surface(Vb, Fb, n=1_200_000)
    P = Va if pts is None else pts
    _, d, _ = sb.closest(P, k=8)
    return d * 1000


def stats(d):
    return {"median": round(float(np.median(d)), 3), "mean": round(float(d.mean()), 3), "p95": round(float(np.percentile(d, 95)), 3),
            "p99": round(float(np.percentile(d, 99)), 3), "max": round(float(d.max()), 2)}


REGIONS = (("head", ("Head", "Jaw", "lip", "Eye", "Neck")), ("torso", ("Hips", "Spine")), ("arms", ("Shoulder", "Arm")),
           ("hands", ("Hand",)), ("legs", ("UpLeg", "Leg")), ("feet", ("Foot", "Toe", "Heel")))


def region_of(names, W):
    """each vertex's region by its heaviest bones"""
    cols = []
    for _, parts in REGIONS:
        k = [i for i, n in enumerate(names) if any(q in n for q in parts) and not (parts == ("Shoulder", "Arm") and "Hand" in n)
             and not (parts == ("UpLeg", "Leg") and False)]
        cols.append(W[:, k].sum(1))
    # ("Arm" also matches "ForeArm"; "Hand" bones are taken out of the arms; "Leg" matches "UpLeg")
    return np.argmax(np.array(cols).T * [1, 1, 1, 1.001, 1, 1.001], axis=1)


def wrap(tpl, glb, marks, out, steps=STEPS, stiff=2.0, groove=.2, smooth_creases=False, target=None, data_scale=None, adjust=None):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    t, tg = Template(tpl), target or Target(glb, marks)
    g0 = float(tg.V[:, 1].max() / t.V[:, 1].max())
    girth = girths(t, tg, g0)
    for side in ("Left", "Right"):
        girth[side + "Shoulder"] = girth.get("Spine2", g0)
        girth[side + "ToeBase"] = girth.get(side + "Foot", g0)
    Vp = pose(t, tg.J, girth, g0)
    log("posed", json.dumps({"scale": round(g0, 3), "girth": {k: round(v / g0, 2) for k, v in girth.items() if "Right" not in k and "Hand" not in k[5:]}}))
    Vp = fit_ears(t, tg, Vp)
    if adjust is not None:               # (the caller's own changes to the posed template, e.g. the mouth's width)
        Vp = adjust(t, tg, Vp)
    lm_idx, lm_pos, strong = landmarks(t, tg, Vp)
    # grooves a one-layer body cannot follow (behind a standing collar, between fingers grown together, slits) are
    # not registered: the body spans them. A place counts as a groove when few rays out of it get away.
    cache = out / "open.npy"
    if groove <= 0:                       # (no grooves looked for: a bare body with no collar; saves the 9 minutes)
        op = np.ones(len(tg.V))
    elif cache.exists():
        op = np.load(cache)
    else:
        op = openness(tg.V, bm.vnormals(tg.V, tg.F)[0], tg.V, tg.F, n=20, reach=.06)
        np.save(cache, op)
    keep = op[tg.F].mean(1) >= groove
    Fo = tg.F[keep]
    used = np.unique(Fo)
    remap = np.full(len(tg.V), -1)
    remap[used] = np.arange(len(used))
    Vo, Fo = tg.V[used], remap[Fo]
    log("grooves left out:", int((~keep).sum()), "of", len(keep), "faces")
    surf = bm.Surface(Vo, Fo)
    mask = t.outer.astype(float)
    if data_scale is not None:           # (parts that keep the template's own shape: a mouth the generated model made badly)
        mask = mask * data_scale
    # the neck too: left as soft as the rest it followed every sinew of a bare neck halfway and came out in jags; stiffer,
    # it stays a smooth column and the sinews go into the normal map
    firm = np.maximum(t.detail, 1.5 * np.clip(t.W[:, t.wnames.index("Neck")] * 2, 0, 1))
    ew = 1 + (stiff - 1) * np.maximum(firm[t.E[:, 0]], firm[t.E[:, 1]])
    Vr, rep = nricp(Vp, t.F, t.E, ew, surf, mask, lm_idx, lm_pos, strong * 1.0, steps, Vo, Fo)
    Vraw = Vr
    raw_flips = int(bm.flipped(Vp, Vr - Vp, t.F).sum())
    Vr = settle(Vr, t.F, surf, mask)
    flips = int(bm.flipped(Vp, Vr - Vp, t.F).sum())
    if flips:
        # (not where the template keeps its own shape: smoothing the moves across the head dragged the mouth's corners
        #  3 mm in and 9 mm back off their marks)
        free = np.ones(len(Vp)) if data_scale is None else (data_scale >= .9).astype(float)
        d, hist = bm.unfold(Vp, t.F, Vr - Vp, free, rounds=12, log=lambda *a: None)
        Vr = Vp + d
        log("flips", raw_flips, "settled", flips, "unfolded", hist[-1])
    # (fingers and toes grown together on the model: the template's own lie inside that mass, nothing to come up onto)
    digits = t.W[:, [k for k, n in enumerate(t.wnames) if "ToeBase" in n or (n[-1] in "123" and "Hand" in n)]].sum(1) > .3
    digits |= t.W[:, t.wnames.index("Head")] > .5        # (the face's folds are not layers: 146 faces turned over there)
    Vr, lifted = lift(Vr, t.F, tg, mask * ~digits, reach=.009)
    log("lifted from under a layer:", lifted)
    # template faces over a hole of the skin (the eye openings): no skin along the normal either way
    nv = bm.vnormals(Vr, t.F)[0]
    T1, _, _ = rays(Vr + nv * 1e-4, nv, tg.V, tg.F, tmax=.015)
    T2, _, _ = rays(Vr - nv * 1e-4, -nv, tg.V, tg.F, tmax=.015)
    hole = ~np.isfinite(T1) & ~np.isfinite(T2) & t.outer
    # the ears' own creases: drawn out three or four times, the template's ear shell folds at its lower front
    Vr, sharp_e = uncrease(Vp, Vr, t.F, only=t.ear)
    log("creases in the ears:", sharp_e[0], "->", sharp_e[-1])
    if smooth_creases:          # (tried on the goblin: 207 -> 25 creases, but the fit 0.5 -> 0.75 mm and no visible gain)
        Vr, sharp = uncrease(Vp, Vr, t.F)
        log("new sharp creases", sharp[0], "->", sharp[-1])
    np.savez_compressed(out / "wrap.npz", posed=Vp, V=Vr, raw=Vp + (Vraw - Vp), hole=hole, lm_idx=lm_idx, lm_pos=lm_pos, strong=strong, Vt=tg.V, Ft=tg.F)
    res = report(t, tg, Vp, Vr)
    res["flipped_raw"] = raw_flips
    res["seconds"] = round(time.time() - t0)
    res["girth"] = {k: round(v / g0, 3) for k, v in girth.items()}
    res["scale"] = g0
    (out / "report.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    log("WRAP_OK", json.dumps({k: res[k] for k in ("to_skin_mm", "from_skin_mm", "flipped", "flipped_by_region", "seconds")}))
    return res


def report(t, tg, Vp, Vr):
    o = t.outer
    d1 = distances(Vr, t.F, tg.V, tg.F, pts=Vr[o])
    d2 = distances(tg.V, tg.F, Vr, t.F)
    r1 = region_of(t.wnames, t.W)[o]
    r2 = region_of(tg.short, tg.W)
    fb = np.cross(Vp[t.F[:, 1]] - Vp[t.F[:, 0]], Vp[t.F[:, 2]] - Vp[t.F[:, 0]])
    fa = np.cross(Vr[t.F[:, 1]] - Vr[t.F[:, 0]], Vr[t.F[:, 2]] - Vr[t.F[:, 0]])
    fl = (fa * fb).sum(1) < 0
    rf = region_of(t.wnames, t.W)[t.F[:, 0]]
    res = {"flipped_by_region": {n: int(fl[rf == k].sum()) for k, (n, _) in enumerate(REGIONS)}, "to_skin_mm": stats(d1), "from_skin_mm": stats(d2), "posed_to_skin_mm": stats(distances(Vp, t.F, tg.V, tg.F, pts=Vp[o])),
           "flipped": int(((fa * fb).sum(1) < 0).sum()),
           "to_skin_by_region": {n: stats(d1[r1 == k]) for k, (n, _) in enumerate(REGIONS) if (r1 == k).any()},
           "from_skin_by_region": {n: stats(d2[r2 == k]) for k, (n, _) in enumerate(REGIONS) if (r2 == k).any()}}
    worst = np.argsort(-d2)[:400]
    res["worst_from_skin"] = [{"at": np.round(tg.V[i], 3).tolist(), "mm": round(float(d2[i]), 1),
                               "bone": tg.short[int(np.argmax(tg.W[i]))]} for i in worst[::40]]
    return res


def write_obj(path, V, Q, UV=None, QUV=None):
    """quads (or triangles) with UVs, y up - what Blender and the bakes read"""
    with open(path, "w", encoding="utf-8") as f:
        f.write("o body\n")
        f.write("".join("v %.6f %.6f %.6f\n" % tuple(p) for p in V))
        if UV is not None:
            f.write("".join("vt %.6f %.6f\n" % tuple(p) for p in UV))
            f.write("s 1\n")
            f.write("".join("f " + " ".join(f"{a + 1}/{b + 1}" for a, b in zip(q, uq)) + "\n" for q, uq in zip(Q, QUV)))
        else:
            f.write("s 1\n")
            f.write("".join("f " + " ".join(str(a + 1) for a in q) + "\n" for q in Q))


# ---------------------------------------------------------------- the GLB
def corners(t):
    """the template as glTF wants it: a vertex per (place, UV) pair, each quad cut the same way for every character.
    -> (template vertex of each glTF vertex, UVs with v down, triangles)"""
    key = t.Q.astype(np.int64) * (len(t.UV) + 1) + t.QUV
    u, first, inv = np.unique(key.ravel(), return_index=True, return_inverse=True)
    vi = t.Q.ravel()[first]
    uv = t.UV[t.QUV.ravel()[first]] * [1, -1] + [0, 1]
    q = inv.reshape(-1, 4)
    return vi, uv, np.r_[q[:, [0, 1, 2]], q[:, [0, 2, 3]]]


def symmetric(V, mirror, s, x0=0.0):
    """mirror pairs by index: 0 = as the character was made, 1 = both halves the mean of the two"""
    M = V[mirror] * [-1, 1, 1] + [2 * x0, 0, 0]
    return V + s * .5 * (M - V)


def symmetric_joints(names, P, s, x0=0.0):
    out = P.copy()
    short = [n.split(":")[-1] for n in names]
    for i, n in enumerate(short):
        m = n.replace("Left", "\0").replace("Right", "Left").replace("\0", "Right")
        if m == n and (n.endswith((".L", ".R")) or ".L" in n or ".R" in n):
            m = n[:-1] + ("R" if n.endswith("L") else "L")
        j = short.index(m) if m in short else i
        out[i] = P[i] + s * .5 * (P[j] * [-1, 1, 1] + [2 * x0, 0, 0] - P[i])
    return out


def carried(tg, V, k=8):
    """the character's own skin weights at the nearest place of its skin (vertices x joints)"""
    surf = bm.Surface(tg.V, tg.F)
    q, _, _ = surf.closest(V, k=k)
    f = tg.F[surf.last_f]
    b = bm.bary(q, tg.V[f[:, 0]], tg.V[f[:, 1]], tg.V[f[:, 2]])
    W = (b[:, :, None] * tg.W[f]).sum(1)
    return W / np.maximum(W.sum(1, keepdims=True), 1e-9)


def weights(t, tg, V, mode="template"):
    """template: the template's own Mixamo weights on the character's joints of the same names; what the template has no
    bone for (jaw, lips; the heel) takes its share of the parent's weight as the character's skin has it there.
    carried: the character's weights as they are."""
    C = carried(tg, V)
    if mode == "carried":
        return C
    W = np.zeros((len(V), len(tg.short)))
    for k, n in enumerate(t.wnames):
        W[:, tg.short.index(n)] = t.W[:, k]
    for parent, parts in (("Head", ("Head", "Jaw", "lip", "Eye")), ("LeftFoot", ("LeftFoot", "LeftHeel")), ("RightFoot", ("RightFoot", "RightHeel"))):
        cols = [i for i, n in enumerate(tg.short) if any(q in n for q in parts)]
        own = W[:, tg.short.index(parent)].copy()
        share = C[:, cols]
        tot = share.sum(1)
        ok = tot > .05
        W[ok, tg.short.index(parent)] = 0
        W[np.ix_(ok, cols)] = own[ok, None] * share[ok] / tot[ok, None]
    return W / np.maximum(W.sum(1, keepdims=True), 1e-9)


def top4(W):
    idx = np.argsort(-W, axis=1)[:, :4]
    w = np.take_along_axis(W, idx, axis=1)
    w[w < 1e-4] = 0
    w /= np.maximum(w.sum(1, keepdims=True), 1e-9)
    idx[w == 0] = 0
    return idx.astype(np.uint8), w.astype(np.float32)


def compact(j, binary):
    """drop what nothing uses any more (the old skin's accessors, materials, pictures) and pack the buffer anew"""
    used_mat = sorted({p["material"] for m in j["meshes"] for p in m["primitives"] if "material" in p})
    mat_map = {o: n for n, o in enumerate(used_mat)}
    j["materials"] = [j["materials"][o] for o in used_mat]
    for m in j["meshes"]:
        for p in m["primitives"]:
            if "material" in p:
                p["material"] = mat_map[p["material"]]

    def tex_refs(o):
        if isinstance(o, dict):
            if "index" in o and set(o) <= {"index", "texCoord", "scale", "strength", "extensions"}:
                yield o
            for v in o.values():
                yield from tex_refs(v)
        elif isinstance(o, list):
            for v in o:
                yield from tex_refs(v)
    refs = [r for m in j["materials"] for r in tex_refs(m)]
    used_tex = sorted({r["index"] for r in refs})
    tex_map = {o: n for n, o in enumerate(used_tex)}
    for r in refs:
        r["index"] = tex_map[r["index"]]
    j["textures"] = [j["textures"][o] for o in used_tex]
    used_img = sorted({x["source"] for x in j["textures"]})
    img_map = {o: n for n, o in enumerate(used_img)}
    for x in j["textures"]:
        x["source"] = img_map[x["source"]]
    j["images"] = [j["images"][o] for o in used_img]
    acc = set()
    for m in j["meshes"]:
        for p in m["primitives"]:
            acc.update(p["attributes"].values())
            if "indices" in p:
                acc.add(p["indices"])
            for tt in p.get("targets", []):
                acc.update(tt.values())
    for sk in j.get("skins", []):
        if "inverseBindMatrices" in sk:
            acc.add(sk["inverseBindMatrices"])
    for an in j.get("animations", []):
        for sm in an["samplers"]:
            acc.update((sm["input"], sm["output"]))
    acc = sorted(acc)
    acc_map = {o: n for n, o in enumerate(acc)}
    j["accessors"] = [j["accessors"][o] for o in acc]
    for m in j["meshes"]:
        for p in m["primitives"]:
            p["attributes"] = {k: acc_map[v] for k, v in p["attributes"].items()}
            if "indices" in p:
                p["indices"] = acc_map[p["indices"]]
            if "targets" in p:
                p["targets"] = [{k: acc_map[v] for k, v in tt.items()} for tt in p["targets"]]
    for sk in j.get("skins", []):
        if "inverseBindMatrices" in sk:
            sk["inverseBindMatrices"] = acc_map[sk["inverseBindMatrices"]]
    for an in j.get("animations", []):
        for sm in an["samplers"]:
            sm["input"], sm["output"] = acc_map[sm["input"]], acc_map[sm["output"]]
    bvs = set()
    for a in j["accessors"]:
        if "bufferView" in a:
            bvs.add(a["bufferView"])
        if "sparse" in a:
            bvs.update((a["sparse"]["indices"]["bufferView"], a["sparse"]["values"]["bufferView"]))
    bvs.update(im["bufferView"] for im in j["images"] if "bufferView" in im)
    bvs = sorted(bvs)
    bv_map = {o: n for n, o in enumerate(bvs)}
    out = bytearray()
    views = []
    for o in bvs:
        bv = dict(j["bufferViews"][o])
        while len(out) % 4:
            out.append(0)
        a0 = bv.get("byteOffset", 0)
        bv["byteOffset"] = len(out)
        out += binary[a0:a0 + bv["byteLength"]]
        views.append(bv)
    j["bufferViews"] = views
    for a in j["accessors"]:
        if "bufferView" in a:
            a["bufferView"] = bv_map[a["bufferView"]]
        if "sparse" in a:
            for k in ("indices", "values"):
                a["sparse"][k]["bufferView"] = bv_map[a["sparse"][k]["bufferView"]]
    for im in j["images"]:
        if "bufferView" in im:
            im["bufferView"] = bv_map[im["bufferView"]]
    return out


def swap_body(host, dst, t, V, W, maps=None, joints=None, name="clean_body"):
    """host (the rigged model or its clips file) with the skin mesh replaced by the template at places V (template
    order) and weights W (vertices x the skin's joints). maps: folder with color.png, normal.png, orm.png in the
    template's UVs. joints: new rest places of the skin's joints (symmetry), else as they are."""
    g = bm.GLB(host)
    j = g.j
    mi = bm.body_of(g)
    vi, uv, tris = corners(t)
    N, _ = bm.vnormals(V, t.F)
    J4, W4 = top4(W)
    def add(arr, ctype, typ, target=None, minmax=False):
        arr = np.ascontiguousarray(arr)
        bv = g.add_buffer_view(arr, target)
        a = {"bufferView": bv, "componentType": ctype, "count": int(arr.shape[0]), "type": typ}
        if minmax:
            a["min"] = [float(x) for x in arr.min(0)]; a["max"] = [float(x) for x in arr.max(0)]
        j["accessors"].append(a)
        return len(j["accessors"]) - 1
    prim = {"attributes": {"POSITION": add(V[vi].astype(np.float32), 5126, "VEC3", 34962, True),
                           "NORMAL": add(N[vi].astype(np.float32), 5126, "VEC3", 34962),
                           "TEXCOORD_0": add(uv.astype(np.float32), 5126, "VEC2", 34962),
                           "JOINTS_0": add(J4[vi], 5121, "VEC4", 34962), "WEIGHTS_0": add(W4[vi], 5126, "VEC4", 34962)},
            "indices": add(tris.astype(np.uint32).reshape(-1), 5125, "SCALAR", 34963), "mode": 4}
    mat = {"name": name, "doubleSided": False, "pbrMetallicRoughness": {"baseColorFactor": [.7, .7, .68, 1], "metallicFactor": 0, "roughnessFactor": .8}}
    if maps:
        maps = Path(maps)
        tex = {}
        for key in ("color", "normal", "orm"):
            data = (maps / f"{key}.png").read_bytes()
            bv = g.add_buffer_view(np.frombuffer(data, np.uint8))
            j.setdefault("images", []).append({"name": f"{name}_{key}", "mimeType": "image/png", "bufferView": bv})
            if not j.get("samplers"):
                j["samplers"] = [{"magFilter": 9729, "minFilter": 9987}]
            j.setdefault("textures", []).append({"sampler": 0, "source": len(j["images"]) - 1})
            tex[key] = len(j["textures"]) - 1
        mat = {"name": name, "doubleSided": False, "normalTexture": {"index": tex["normal"]},
               "pbrMetallicRoughness": {"baseColorTexture": {"index": tex["color"]}, "metallicRoughnessTexture": {"index": tex["orm"]}}}
    j["materials"].append(mat)
    prim["material"] = len(j["materials"]) - 1
    mesh = j["meshes"][mi]
    mesh["primitives"] = [prim]
    mesh.pop("weights", None)
    mesh.get("extras", {}).pop("targetNames", None)
    for n in j["nodes"]:
        if n.get("mesh") == mi:
            n.pop("weights", None)
    if joints is not None:               # the joints' new rest places: nodes' translations and the inverse binds
        sk = j["skins"][0]
        W0, parent = g.node_world()
        ibm_acc = j["accessors"][sk["inverseBindMatrices"]]
        ibm = g.acc(sk["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1).astype(float)
        new_ibm = ibm.copy()
        newW = {}
        for k, node in enumerate(sk["joints"]):
            M = np.linalg.inv(ibm[k])
            M[:3, 3] = joints[k]
            newW[node] = M
            new_ibm[k] = np.linalg.inv(M)
        for k, node in enumerate(sk["joints"]):
            pw_ = newW[parent[node]] if parent.get(node) in newW else (W0[parent[node]] if node in parent else np.eye(4))
            local = np.linalg.inv(pw_) @ newW[node]
            j["nodes"][node]["translation"] = [float(x) for x in local[:3, 3]]
        bv = j["bufferViews"][ibm_acc["bufferView"]]
        off = bv.get("byteOffset", 0) + ibm_acc.get("byteOffset", 0)
        n_ = len(sk["joints"]) * 64
        g.bin[off:off + n_] = new_ibm.transpose(0, 2, 1).astype(np.float32).tobytes()[:n_]
    g.bin = compact(j, g.bin)
    g.save(dst)
    return {"verts": int(len(vi)), "tris": int(len(tris)), "bytes": Path(dst).stat().st_size}


def sockets_back(t, g, V, hole=None):
    """the template's eye sockets (never registered) laid behind the character's own eyeballs, so the balls show"""
    V = V.copy()
    for m in g.j["meshes"]:
        if not m.get("name", "").startswith("Eye_"):
            continue
        P = g.acc(m["primitives"][0]["attributes"]["POSITION"]).astype(float)
        c = (P.max(0) + P.min(0)) / 2
        r = float(np.linalg.norm(P - c, axis=1).max()) * 1.08
        d = V[:, :2] - c[:2]
        rr = (d * d).sum(1)
        back = c[2] - np.sqrt(np.maximum(r * r - rr, 0))
        sel = (t.socket | (hole if hole is not None else False)) & (rr < r * r) & (V[:, 2] > back)
        V[sel, 2] = back[sel]
    return V


def build(tpl, wrap_dir, host, dst, sym=0.0, mode="template", maps=None):
    t = Template(tpl)
    z = np.load(Path(wrap_dir) / "wrap.npz")
    tg = Target(host)
    V0 = z["V"]
    W = weights(t, tg, V0, mode)
    W = .5 * (W + mirror_weights(W, t.mirror, tg.short)) if sym >= 1 else W
    V = symmetric(sockets_back(t, bm.GLB(host), V0, z["hole"] if "hole" in z else None), t.mirror, sym)
    joints = None
    if sym > 0:
        names, pos, _, _ = bm.skin_joints(bm.GLB(host))
        joints = symmetric_joints(names, pos, sym)
    res = swap_body(host, dst, t, V, W, maps, joints)
    log("GLB_OK", json.dumps(res))
    return res


def mirror_weights(W, mirror, short):
    """the weights of each vertex's mirror twin, on the mirrored bones"""
    cols = []
    for n in short:
        m = n.replace("Left", "\0").replace("Right", "Left").replace("\0", "Right")
        if m == n and n[-2:] in (".L", ".R"):
            m = n[:-1] + ("R" if n.endswith("L") else "L")
        cols.append(short.index(m) if m in short else short.index(n))
    return W[mirror][:, cols]


def maps(bake_dir, out_dir):
    """the baked passes padded past the UV islands (tex_pad: no dark seams through mipmaps) -> color.png (sRGB),
    normal.png, orm.png (glTF: roughness in green, metallic in blue)"""
    import tex_pad
    from PIL import Image
    b, out = Path(bake_dir), Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    hit = np.load(b / "hit.npy")
    col, rough, metal = np.load(b / "color.npy"), np.load(b / "rough.npy"), np.load(b / "metal.npy")
    nrm = np.load(b / "normal.npy")
    hit_c = hit
    if (b / "hit2.npy").exists():        # (what the near pass missed: the far pass's colour, and a flat normal)
        hit2 = np.load(b / "hit2.npy") & ~hit
        col = np.where(hit2[..., None], np.load(b / "color2.npy"), col)
        rough = np.where(hit2, np.load(b / "rough2.npy"), rough)
        metal = np.where(hit2, np.load(b / "metal2.npy"), metal)
        hit_c = hit | hit2
    col = np.clip(col, 0, 1)
    col = np.where(col <= .0031308, col * 12.92, 1.055 * np.power(col, 1 / 2.4) - .055)
    nrm = np.where(hit[..., None], nrm, np.array([.5, .5, 1.0], np.float32))
    orm = np.stack([np.ones_like(rough), rough, metal], axis=-1)
    res = {"texels_hit": round(float(hit.mean()), 4), "texels_hit_with_far_pass": round(float(hit_c.mean()), 4)}
    for name, img in (("color", col), ("normal", nrm), ("orm", orm)):
        if name != "normal":
            img = tex_pad.pad_fill(img.astype(np.float32), hit_c)
        Image.fromarray((np.clip(img, 0, 1) * 255 + .5).astype(np.uint8)).save(out / f"{name}.png", optimize=True)
        res[name + "_kb"] = (out / f"{name}.png").stat().st_size // 1024
    log("MAPS_OK", json.dumps(res))


def measure(glb, tpl=None):
    """the skin mesh's numbers: counts, open edges, the spread of edge lengths, how far it is from its own mirror
    image (each vertex mirrored in x=0 -> the nearest place of the surface; with a template also pair by pair)"""
    g = bm.GLB(glb)
    mi = bm.body_of(g)
    P, I = [], []
    base = 0
    for pi in range(len(g.j["meshes"][mi]["primitives"])):
        d = g.prim(mi, pi)
        P.append(d["POSITION"].astype(float)); I.append(d["indices"] + base)
        base += len(P[-1])
    P, I = np.concatenate(P), np.concatenate(I)
    first, inv = bm.weld(P)
    V, F = P[first], inv[I]
    F = F[(F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])]
    e = np.unique(np.sort(np.r_[F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]], axis=1), axis=0)
    el = np.linalg.norm(V[e[:, 0]] - V[e[:, 1]], axis=1) * 1000
    oe = open_edges(F)
    surf = bm.Surface(V, F, n=1_000_000)
    _, dm, _ = surf.closest(V * [-1, 1, 1], k=8)
    dm *= 1000
    area = np.linalg.norm(np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]), axis=1) / 2
    res = {"file": Path(glb).name, "bytes": Path(glb).stat().st_size, "gltf_verts": int(len(P)), "welded_verts": int(len(V)),
           "tris": int(len(I)), "prims": len(g.j["meshes"][mi]["primitives"]), "open_edges": int(len(oe)), "open_loops": len(loops(oe)),
           "edge_mm": {"min": round(float(el.min()), 3), "p1": round(float(np.percentile(el, 1)), 2), "median": round(float(np.median(el)), 2),
                       "p99": round(float(np.percentile(el, 99)), 2), "max": round(float(el.max()), 2),
                       "max_over_min": round(float(el.max() / max(el.min(), 1e-9)), 1), "p99_over_p1": round(float(np.percentile(el, 99) / np.percentile(el, 1)), 1)},
           "tri_area_mm2": {"min": float("%.3g" % (area.min() * 1e6)), "median": round(float(np.median(area) * 1e6), 2), "max": round(float(area.max() * 1e6), 1)},
           "sliver_tris": int((area * 1e6 < .05).sum()),
           "mirror_miss_mm": {"median": round(float(np.median(dm)), 3), "p95": round(float(np.percentile(dm, 95)), 2), "max": round(float(dm.max()), 2)},
           "morph_targets": len(g.j["meshes"][mi]["primitives"][0].get("targets", [])), "joints": len(g.j["skins"][0]["joints"]) if g.j.get("skins") else 0,
           "height_m": round(float(V[:, 1].max() - V[:, 1].min()), 4)}
    if tpl:
        t = Template(tpl)
        if len(V) == len(t.V):
            # (welding keeps the first of each place: the glTF vertices are in (place, UV) order - go back through corners)
            vi, _, _ = corners(t)
            Vt = np.zeros_like(t.V); Vt[vi] = P[:len(vi)]
            pm = np.linalg.norm(Vt[t.mirror] * [-1, 1, 1] - Vt, axis=1) * 1000
            res["mirror_pairs_mm"] = {"median": round(float(np.median(pm)), 3), "p95": round(float(np.percentile(pm, 95)), 2), "max": round(float(pm.max()), 2)}
    return res


def mpfb_data(cfg=None):
    """the data folder of Blender's MPFB extension (the MakeHuman base mesh, CC0): config «mpfb_data», else found
    where Blender keeps its extensions (the newest Blender's)"""
    import os
    if cfg is None:
        import sf3d_tool as T
        cfg = T.load_config()
    if cfg.get("mpfb_data") and (Path(cfg["mpfb_data"]) / "3dobjs" / "base.obj").exists():
        return Path(cfg["mpfb_data"])
    roots = [Path(os.environ[k]) / sub for k, sub in (("APPDATA", "Blender Foundation/Blender"), ("HOME", ".config/blender"),
                                                     ("HOME", "Library/Application Support/Blender")) if os.environ.get(k)]
    found = sorted((d for r in roots if r.exists() for d in r.glob("*/extensions/*/mpfb/data") if (d / "3dobjs" / "base.obj").exists()),
                   key=lambda d: [int(x) if x.isdigit() else 0 for x in d.parents[3].name.split(".")])
    if not found:
        raise FileNotFoundError("MPFB's data was not found: install the MPFB extension in Blender (Preferences - Get Extensions - MPFB), "
                                "or name its data folder in tool/config.json as «mpfb_data»")
    return found[-1]


def template_file(cfg=None):
    """the template, made once from MPFB's data: <work_dir>/clean_body/template.npz"""
    if cfg is None:
        import sf3d_tool as T
        cfg = T.load_config()
    f = Path(cfg["work_dir"]) / "clean_body" / "template.npz"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        template(mpfb_data(cfg), f)
    return f


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "template":                   # template [<mpfb data dir> <out.npz>]: with no paths, the one template_file() keeps
        template(sys.argv[2], sys.argv[3]) if len(sys.argv) > 3 else print(template_file())
    elif cmd == "wrap":
        wrap(*sys.argv[2:6])
    elif cmd == "glb":                      # glb <template.npz> <wrap dir> <host.glb> <out.glb> [sym=] [weights=] [maps=]
        o = dict(a.split("=", 1) for a in sys.argv[6:])
        build(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5], float(o.get("sym", 0)), o.get("weights", "template"), o.get("maps"))
    elif cmd == "bakeobj":                  # bakeobj <template.npz> <wrap.npz> <out.obj>: triangles and UVs exactly as in the GLB
        t_ = Template(sys.argv[2])
        vi_, uv_, tris_ = corners(t_)
        write_obj(sys.argv[4], np.load(sys.argv[3])["V"][vi_], tris_, uv_ * [1, -1] + [0, 1], tris_)
    elif cmd == "measure":                  # measure [tpl=<template.npz>] <glb> ...
        tp = next((a[4:] for a in sys.argv[2:] if a.startswith("tpl=")), None)
        print(json.dumps([measure(a, tp) for a in sys.argv[2:] if not a.startswith("tpl=")], indent=1))
    elif cmd == "maps":                     # maps <bake dir> <out dir>
        maps(sys.argv[2], sys.argv[3])
    elif cmd == "obj":                      # obj <template.npz> <wrap.npz> <key: posed|V> <out.obj>
        t_ = Template(sys.argv[2])
        write_obj(sys.argv[5], np.load(sys.argv[3])[sys.argv[4]], t_.Q, t_.UV, t_.QUV)
    else:
        sys.exit(__doc__)
