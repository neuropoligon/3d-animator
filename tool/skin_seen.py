"""The skin a worn piece hides (or presses in), looked at from outside: what of it can be seen is given back.

A piece's mask (<item>.mask.json: body_mask.py, the editor) says which skin goes while it is on: entries of three are
hidden, entries of six moved into the body. The rules that write it look at the skin point by point, at rest: under the
end of a mail shirt's sleeve the arm was pressed 4 cm in and the sleeve's inside showed, under a mail hood the chin was
hidden and the mouth's lining showed from below (the user, 2026-12-28: «у тебя тут кожи нет, кольчуга изнутри
просвечивает, с головой так же»). Here the character is drawn with the piece on, his skin whole, from all round and in
several poses. Skin in front of everything there must be there with the mask too:

  - hidden and seen: shown again, with a band round it, a little pressed where it is hardly seen;
  - pressed and in the open: hardly pressed (SINK_REST at rest, SINK_POSE where only a pose uncovers it), and from there
    on along the skin the press grows by SLOPE, so the skin goes under the piece in a slope, not in a step. Skin seen only
    from a few directions, deep under the piece, stays pressed the deeper the fewer they are: given back whole it came
    out through the plates in motion six times as much.

Skin that comes out through the piece (an ear through a hood, a shin through a boot) is seen as well, and is hidden for
that very reason: between it and its bone lies the piece. It stays as the mask has it - but not the skin right over the
mouth's lining (NEAR): a hood's edge may go into the chin, a chin with its skin off shows the mouth.

    fix(character.glb, piece.glb, mask entries) -> (mask entries, report)
    measure(character.glb, [(piece.glb, mask entries), ...]) -> what is seen of a whole set, pose by pose

No Blender (numpy, numba, scipy): 5-25 s a piece. Everything in glTF axes, metres of the file.
"""
import heapq
import json
import math
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

import glb_edit as GE
from skin_draw import _compare, _front, crossed, crossing, posed

PARTS = ("Eye_", "EyeSocket", "Teeth_", "Gum_", "Tongue", "MouthCavity", "Icosphere")
MAN = 1750.0          # the lengths below: mm on a man this tall
SINK_REST = 1.5       # skin in the open at rest is pressed no deeper
SINK_POSE = 6.0       # skin only a pose brings into the open
OPEN = .35            # in the open: seen from this share of the directions before it
DEEP = .12            # seen from fewer than this, deep under the piece's edge: pressed as it was; between the two in part
SLOPE = .55           # from the open skin on the press grows this much per length of skin
THIN = .45            # and an arm, a leg never past this share of the way to its bone (a thin arm fell in on itself)
FOLD = .42            # ... and no more than this share of the way to the skin on the other side of it (both sides come in)
SHOWN = 7.0           # hidden skin shown again goes in as deep as this where it is hardly seen
MARGIN = 4.0          # skin nearer than this to coming out through the piece in a pose counts as out: clips bend further
KEEP = 0.0            # skin in the open that comes out through the piece in motion: pressed as it was, less this share
NEAR = 22.0           # the mouth's lining, an eye nearer than this under the skin: that skin is not hidden again
BAND = 9.0            # hidden skin shown again round what is seen
PIX = 3.0             # a pixel
NAMES = {   # a joint by its bone's name (Mixamo, Godot's humanoid)
    "head": ("Head",), "neck": ("Neck",), "spine": ("Spine1", "Chest", "Spine"), "hips": ("Hips",),
    "shoulder": ("Shoulder",), "arm": ("Arm", "UpperArm"), "forearm": ("ForeArm", "LowerArm"), "hand": ("Hand",),
    "upleg": ("UpLeg", "UpperLeg"), "leg": ("Leg", "LowerLeg"), "foot": ("Foot",)}


# ------------------------------------------------------------------ the files
def _trs(n):
    if "matrix" in n:
        return np.array(n["matrix"], float).reshape(4, 4).T
    x, y, z, w = n.get("rotation", (0, 0, 0, 1))
    M = np.eye(4)
    M[:3, :3] = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                          [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                          [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]) @ np.diag(n.get("scale", (1, 1, 1)))
    M[:3, 3] = n.get("translation", (0, 0, 0))
    return M


def _nodes(J):
    """each node's place in the world at rest, its parent"""
    par = {c: i for i, n in enumerate(J["nodes"]) for c in n.get("children", [])}
    G = {}

    def at(i):
        if i not in G:
            G[i] = (at(par[i]) if i in par else np.eye(4)) @ _trs(J["nodes"][i])
        return G[i]
    return [at(i) for i in range(len(J["nodes"]))], par


def _skinned(path):
    """a GLB's skinned meshes at rest in the world: [{name, V, F, bones: names, J, W}]"""
    J, views = GE.TT.read_glb(str(path))
    G, _ = _nodes(J)
    out = []
    for n in J["nodes"]:
        if "mesh" not in n or "skin" not in n:
            continue
        sk = J["skins"][n["skin"]]
        names = [J["nodes"][j].get("name", "") for j in sk["joints"]]
        B = GE.get(J, views, sk["inverseBindMatrices"], 16).reshape(-1, 4, 4).transpose(0, 2, 1) if "inverseBindMatrices" in sk else np.tile(np.eye(4), (len(names), 1, 1))
        S = np.stack([G[j] for j in sk["joints"]]) @ B
        for p in J["meshes"][n["mesh"]]["primitives"]:
            at = p["attributes"]
            if "JOINTS_0" not in at:
                continue
            V, Jn, W = GE.get(J, views, at["POSITION"], 3), GE.get(J, views, at["JOINTS_0"], 4).astype(int), GE.get(J, views, at["WEIGHTS_0"], 4)
            W = W / np.maximum(W.sum(1, keepdims=True), 1e-9)
            F = GE.indices(J, views, p["indices"]) if "indices" in p else np.arange(len(V)).reshape(-1, 3)
            M = np.einsum("vk,vkij->vij", W, S[Jn])
            out.append({"name": n.get("name", ""), "V": np.einsum("vij,vj->vi", M[:, :3, :3], V) + M[:, :3, 3], "F": F, "bones": names, "J": Jn, "W": W})
    return J, G, out


class Character:
    """His skin (one mesh, its split seams joined into places), the face's own parts, his bones."""

    def __init__(self, path):
        J, G, ms = _skinned(path)
        _, par = _nodes(J)
        joints = sorted({j for s in J["skins"] for j in s["joints"]})
        self.bones = [J["nodes"][j].get("name", "") for j in joints]
        self.idx = {n: i for i, n in enumerate(self.bones)}
        at = {j: i for i, j in enumerate(joints)}
        self.G = np.stack([G[j] for j in joints])
        self.par = []
        for j in joints:
            p = par.get(j)
            while p is not None and p not in at:
                p = par.get(p)
            self.par.append(-1 if p is None else at[p])
        self.head = self.G[:, :3, 3].copy()
        kids = [[k for k, p in enumerate(self.par) if p == i] for i in range(len(joints))]
        self.tail = np.stack([self.head[k].mean(0) if k else self.head[i] for i, k in enumerate(kids)])
        body = [m for m in ms if not m["name"].startswith(PARTS)]
        self.V, self.F, self.J, self.W = self._join(body)
        self.IV, self.IF, self.IJ, self.IW = self._join([m for m in ms if m["name"].startswith(PARTS)])
        self.H = float(np.ptp(self.V[:, 1]))
        self.mm = self.H / MAN
        # a bone that ends nowhere (the head, a foot without toes): as far as the skin it carries goes
        lead = self.J[np.arange(len(self.J)), self.W.argmax(1)]
        for i, k in enumerate(kids):
            if not k or self.joint("head") == i:
                on = self.V[lead == i]
                self.tail[i] = on.mean(0) if len(on) else self.head[i]
        self.lead = lead
        K = np.round(self.V * 1000).astype(np.int64)
        self.keys, self.place = np.unique(K, axis=0, return_inverse=True)
        self.place = self.place.ravel()
        self.lead_at = np.zeros(len(self.keys), int)
        self.lead_at[self.place] = self.lead
        self.at = {tuple(k): i for i, k in enumerate(self.keys.tolist())}
        self.P = np.zeros((len(self.keys), 3))
        np.add.at(self.P, self.place, self.V)
        self.P /= np.bincount(self.place)[:, None]
        T = self.place[self.F]
        E = np.unique(np.sort(np.vstack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), axis=1), axis=0)
        self.E = E[E[:, 0] != E[:, 1]]
        self.nb = [[] for _ in self.keys]
        L = np.linalg.norm(self.P[self.E[:, 0]] - self.P[self.E[:, 1]], axis=1)
        for (a, b), d in zip(self.E.tolist(), L.tolist()):
            self.nb[a].append((b, d))
            self.nb[b].append((a, d))

    def _join(self, ms):
        if not ms:
            return np.zeros((0, 3)), np.zeros((0, 3), int), np.zeros((0, 4), int), np.zeros((0, 4))
        off = np.cumsum([0] + [len(m["V"]) for m in ms[:-1]])
        return (np.vstack([m["V"] for m in ms]), np.vstack([m["F"] + o for m, o in zip(ms, off)]),
                np.vstack([self.remap(m["bones"])[m["J"]] for m in ms]), np.vstack([m["W"] for m in ms]))

    def remap(self, names):
        return np.array([self.idx.get(n, 0) for n in names], int)

    def piece(self, path):
        """a piece's meshes as one, on his bones (its own extra ones - a hem's springs - go with their nearest parent)"""
        J, _, ms = _skinned(path)
        up = {J["nodes"][c].get("name", ""): n.get("name", "") for n in J["nodes"] for c in n.get("children", [])}
        for m in ms:
            nm = []
            for b in m["bones"]:
                while b not in self.idx and b in up:
                    b = up[b]
                nm.append(b)
            m["bones"] = nm
        return self._join([m for m in ms if not m["name"].startswith("Icosphere")])[:4]

    def joint(self, part, side=""):
        for w in NAMES[part]:
            for i, n in enumerate(self.bones):
                q = n.split(":")[-1].replace("mixamorig", "")
                if q == {"L": "Left", "R": "Right", "": ""}[side] + w:
                    return i
        return None

    # -------------------------------------------------------------- poses: as the editor's (applyPose), and the head's
    def pose(self, name):
        """each bone's turn from rest in the world (4x4), None: this skeleton has no such joints"""
        M = np.tile(np.eye(4), (len(self.bones), 1, 1))
        kids = {}
        for i, p in enumerate(self.par):
            kids.setdefault(p, []).append(i)

        def turn(b, axis, deg):
            n = np.linalg.norm(axis)
            if b is None or n < 1e-9:
                return
            x, y, z = axis / n
            a = math.radians(deg)
            K = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
            R = np.eye(4)
            R[:3, :3] = np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * K @ K
            o = (M[b] @ np.append(self.head[b], 1))[:3]
            R[:3, 3] = o - R[:3, :3] @ o
            todo = [b]
            while todo:
                i = todo.pop()
                M[i] = R @ M[i]
                todo += kids.get(i, [])
        up, front = np.array([0., 1, 0]), np.array([0., 0, 1])
        way = lambda a, b: self.head[b] - self.head[a]  # noqa: E731
        J = {(k, s): self.joint(k, s) for k in ("shoulder", "arm", "forearm", "hand", "upleg", "leg", "foot") for s in "LR"}
        if name in ("bow", "look_up", "look_side"):
            h, n = self.joint("head"), self.joint("neck")
            if h is None:
                return None
            ax, dg = {"bow": ((1, 0, 0), 32), "look_up": ((1, 0, 0), -26), "look_side": ((0, 1, 0), 45)}[name]
            turn(n, np.array(ax, float), .4 * dg)
            turn(h, np.array(ax, float), (.6 if n is not None else 1) * dg)
            return M
        if name in LEANS:   # (the back bent: a third of the turn to each of the spine's bones)
            sp = [i for i, n in enumerate(self.bones) if n.split(":")[-1].replace("mixamorig", "") in ("Spine", "Spine1", "Spine2", "Chest", "UpperChest")]
            if not sp:
                return None
            ax, dg = LEANS[name]
            sp.sort(key=lambda i: self.head[i][1])
            if name == "lean_top":   # (all of it between the shoulder blades, as a drinker's)
                sp = sp[-1:]
            for b in sp:
                turn(b, np.array(ax, float), dg / len(sp))
            if name == "reach":
                for s in "LR":
                    a, f = J["arm", s], J["forearm", s]
                    if None not in (a, f):
                        turn(J["shoulder", s], np.cross(way(a, f), front), 18)
                        turn(a, np.cross(way(a, f), front), 75)
            return M
        for s in "LR":
            if name in ("arms_up", "arms_front", "arms_down", "elbows"):
                a, f, h = J["arm", s], J["forearm", s], J["hand", s]
                if None in (a, f, h):
                    return None
                if name == "elbows":
                    turn(f, np.cross(way(f, h), front), 95)
                elif name == "arms_down":
                    d = way(a, f) / np.linalg.norm(way(a, f))
                    to = np.array([(1 if s == "L" else -1) * math.tan(math.radians(18)), -1, 0])
                    to /= np.linalg.norm(to)
                    turn(a, np.cross(d, to), math.degrees(math.acos(max(-1, min(1, d @ to)))))
                else:
                    ax = np.cross(way(a, f), up if name == "arms_up" else front)
                    turn(J["shoulder", s], ax, 20)
                    turn(a, ax, 80)
            elif name in ("squat", "stride"):
                u, k, f = J["upleg", s], J["leg", s], J["foot", s]
                if None in (u, k, f):
                    return None
                ax = np.cross(way(u, k), front)
                a, b = (75, -100) if name == "squat" else (40, -35) if s == "L" else (-25, -20)
                turn(u, ax, a)
                turn(k, ax, b)
        return M

    def limbs(self):
        """which bones are an arm's or a leg's (fingers and toes too)"""
        top = {self.joint(k, s) for k in ("arm", "upleg") for s in "LR"} - {None}
        out = np.zeros(len(self.bones), bool)
        for i in range(len(self.bones)):
            j = i
            while j >= 0 and j not in top:
                j = self.par[j]
            out[i] = j >= 0
        return out

    def normals(self):
        """each place's normal, outward"""
        T = self.place[self.F]
        n = np.cross(self.P[T[:, 1]] - self.P[T[:, 0]], self.P[T[:, 2]] - self.P[T[:, 0]]) * self.wound()
        N = np.zeros_like(self.P)
        for k in range(3):
            np.add.at(N, T[:, k], n)
        return N / np.maximum(np.linalg.norm(N, axis=1), 1e-12)[:, None]

    def wound(self):
        """1: his skin's triangles are wound outward, -1: inward (a Tripo mesh's may be)"""
        a, b, c = (self.V[self.F[:, k]] for k in range(3))
        mid = (a + b + c) / 3
        return 1 if np.einsum("ij,ij->i", np.cross(b - a, c - a), mid - _bone_point(self, mid, self.lead[self.F[:, 0]], None)).sum() > 0 else -1

    def skin(self, V, J, W, M):
        if M is None or not len(V):
            return V
        return posed(np.ascontiguousarray(V), J, W, M)


LEANS = {"lean": ((1, 0, 0), 38), "lean_back": ((1, 0, 0), -30), "lean_top": ((1, 0, 0), -30), "lean_side": ((0, 0, 1), 24), "lean_other": ((0, 0, 1), -24),
         "twist": ((0, 1, 0), 38), "twist_other": ((0, 1, 0), -38), "reach": ((1, 0, 0), 20)}
POSES = ("rest", "arms_down", "arms_up", "arms_front", "elbows", "squat", "stride", "bow", "look_up", "look_side")


# ------------------------------------------------------------------ drawing: which triangle is in front at each pixel
def views(n=44):
    """directions evenly over the sphere (from the scene to the eye)"""
    k = np.arange(n) + .5
    z = 1 - 2 * k / n
    r = np.sqrt(1 - z * z)
    a = k * math.pi * (3 - math.sqrt(5))
    return np.stack([r * np.cos(a), z, r * np.sin(a)], 1)


def _frame(d):
    u = np.cross((0, 1, 0) if abs(d[1]) < .95 else (1, 0, 0), d)
    u /= np.linalg.norm(u)
    return np.stack([u, np.cross(d, u), d])


def _cams(box, pix, dirs):
    """each view's frame, corner and size round the points of box"""
    R = np.stack([_frame(d) for d in dirs])
    # (a few thousand of the points and the farthest ones are enough for the frame)
    far = np.concatenate([box.argmin(0), box.argmax(0)])
    B = np.einsum("nij,pj->npi", R, np.vstack([box[::len(box) // 3000 + 1], box[far]]))
    lo, hi = B.min(1) - 6 * pix, B.max(1) + 6 * pix
    return R, lo, np.ceil((hi - lo)[:, 0] / pix).astype(np.int64), np.ceil((hi - lo)[:, 1] / pix).astype(np.int64)


# ------------------------------------------------------------------ a mask on the character's places
def split(C, mask):
    """a mask's entries by his places: hidden (bool), the move of each (0: none)"""
    hid, mv = np.zeros(len(C.keys), bool), np.zeros((len(C.keys), 3))
    for e in mask or []:
        k = tuple(int(x) for x in e[:3])
        i = C.at.get(k)
        if i is None:   # (Blender's import moves a point by ~1e-5: the next thousandth)
            i = next((C.at[q] for a in (0, -1, 1) for b in (0, -1, 1) for c in (0, -1, 1) if (q := (k[0] + a, k[1] + b, k[2] + c)) in C.at), None)
        if i is None:
            continue
        if len(e) == 3:
            hid[i] = True
        elif np.dot(e[3:6], e[3:6]) > np.dot(mv[i], mv[i]) * 1e6:
            mv[i] = np.array(e[3:6], float) / 1000
    return hid, mv


def _along(C, src, reach):
    """how far along the skin each place is from the nearest of src {place: start}"""
    dist, heap = dict(src), [(d, i) for i, d in src.items()]
    heapq.heapify(heap)
    while heap:
        d, i = heapq.heappop(heap)
        if d > dist.get(i, 1e9):
            continue
        for j, L in C.nb[i]:
            nd = d + L
            if nd < reach and nd < dist.get(j, 1e9):
                dist[j] = nd
                heapq.heappush(heap, (nd, j))
    return dist


def _bone_point(C, V, lead, M):
    """the nearest point of each vertex's own bone, posed"""
    a, b = C.head, C.tail
    if M is not None:
        a = np.einsum("bij,bj->bi", M[:, :3, :3], a) + M[:, :3, 3]
        b = np.einsum("bij,bj->bi", M[:, :3, :3], b) + M[:, :3, 3]
    a, u = a[lead], (b - a)[lead]
    t = np.clip(((V - a) * u).sum(1) / np.maximum((u * u).sum(1), 1e-12), 0, 1)
    return a + u * t[:, None]


def _through(C, BV, got, M, QV, PF):
    """which of the skin's triangles are out through the piece: it lies between them and their bone"""
    mid = BV[C.F[got]].mean(1)
    return crossed(mid, _bone_point(C, mid, C.lead[C.F[got][:, 0]], M), QV, PF, 12 * C.mm)


def seen(C, piece, hid, mv, poses=POSES, dirs=None, keep=None):
    """how open the skin the mask changes is, past the piece: {place: [at rest, in the poses]}, each the share of the
    directions before it that see it; skin out through the piece not counted (but keep's: bool of the places)"""
    PV, PF, PJ, PW = piece
    touched = hid | (np.linalg.norm(mv, axis=1) > SINK_REST * C.mm)
    T = C.place[C.F]
    mine = touched[T].any(1)
    tri = np.where(mine)[0]
    if not len(tri) or not len(PF):
        return {}
    op = np.zeros((2, len(C.keys)))
    for name in poses:
        M = None if name == "rest" else C.pose(name)
        if name != "rest" and M is None:
            continue
        ds = dirs if dirs is not None else views(44 if name == "rest" else 26)
        BV, QV = C.skin(C.V, C.J, C.W, M), C.skin(PV, PJ, PW, M)
        R, lo, w, h = _cams(BV[np.unique(C.F[tri])], PIX * C.mm, ds)
        n = _front(R, lo, PIX * C.mm, w, h, BV, C.F, QV, PF).sum(0) * mine
        got = np.where(n)[0]
        if len(got):
            no = _through(C, BV, got, M, QV, PF)
            got = got[~no if keep is None else ~no | keep[T[got]].any(1)]
            for k in range(3):
                np.maximum.at(op[int(name != "rest")], T[got, k], n[got] / (len(ds) / 2))
    # (a triangle smaller than a pixel is missed in some views: its neighbours' word counts)
    own = op.any(0)
    for r in op:
        q = r.copy()
        np.maximum.at(q, C.E[:, 0], r[C.E[:, 1]])
        np.maximum.at(q, C.E[:, 1], r[C.E[:, 0]])
        r[:] = np.where(own, q, 0)
    return {int(i): op[:, i] for i in np.where(own)[0]}


def _limit(C, op, full):
    """how deep skin this open may be pressed (full: it is not seen)"""
    r = [lo * C.mm + max(0.0, full - lo * C.mm) * min(1.0, max(0.0, (OPEN - o) / (OPEN - DEEP))) for lo, o in zip((SINK_REST, SINK_POSE), op)]
    return min(r)


def poked(C, piece, hid, mv, poses=("rest", "arms_down", "arms_up"), dirs=None):
    """the places whose moved skin is before the piece where it was behind it: a press through a thin fold (the armpit)
    comes out on its other side"""
    PV, PF, PJ, PW = piece
    dirs = views(28) if dirs is None else dirs
    T = C.place[C.F]
    stay, none = ~hid[T].all(1), np.zeros(len(C.F), bool)
    moved = (mv != 0).any(1)
    out = set()
    for name in poses:
        M = None if name == "rest" else C.pose(name)
        if name != "rest" and M is None:
            continue
        QV = C.skin(PV, PJ, PW, M)
        A, B = C.skin(C.V, C.J, C.W, M), C.skin(C.V + mv[C.place], C.J, C.W, M)
        R, lo, w, h = _cams(QV, PIX * C.mm, dirs)
        n = _compare(R, lo, PIX * C.mm, w, h, A, B, C.F, stay, none, QV, PF, C.IV[:0], C.IF[:0], 1, 1.)[2].sum(0)
        out.update(np.unique(T[n > 1]).tolist())
    return [i for i in out if moved[i]]


def through(C, piece, hid, mv, poses=POSES, dirs=None):
    """the places the mask has a say in whose skin comes out through the piece in the poses, the mask on: ({place: views}, the poses it happens in)"""
    PV, PF, PJ, PW = piece
    dirs = views(20) if dirs is None else dirs
    T = C.place[C.F]
    F, no, when = C.F[~hid[T].all(1)], np.where(~hid[T].all(1))[0], []
    out, N = np.zeros(len(C.keys), int), C.normals() * MARGIN * C.mm
    for name in poses:
        M = None if name == "rest" else C.pose(name)
        if name != "rest" and M is None:
            continue
        B, QV = C.skin(C.V + (mv + N * (name != "rest"))[C.place], C.J, C.W, M), C.skin(PV, PJ, PW, M)
        R, lo, w, h = _cams(QV, PIX * C.mm, dirs)
        n = _front(R, lo, PIX * C.mm, w, h, B, F, QV, PF).sum(0)
        got = np.where(n)[0]
        got = got[_through(C, B, no[got], M, QV, PF)]
        for k in range(3):
            np.maximum.at(out, T[no[got], k], n[got])
        if len(got):
            when.append(name)
    return {int(i): int(out[i]) for i in np.where(out)[0]}, when


def turned(C, hid, mv):
    """the places of the skin's triangles the press turned inside out (a thin fold pressed from both sides)"""
    T = C.place[C.F]
    T = T[~hid[T].all(1) & (mv != 0).any(1)[T].any(1)]
    n = [np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]) for P in (C.P, C.P + mv)]
    L = [np.maximum(np.linalg.norm(x, axis=1), 1e-15) for x in n]
    return np.unique(T[(n[0] * n[1]).sum(1) < -.2 * L[0] * L[1]])


def _part(C, mv):
    """a thin fold (the muscle from the neck to the shoulder under a cuirass's strap) pressed from both its sides: each
    side stays on its own half, or one shows through the other, inside out"""
    n = np.linalg.norm(mv, axis=1)
    at = np.where(n > SINK_REST * C.mm)[0]
    if len(at):
        d = mv[at] / n[at][:, None]
        A, B = C.P[at] + d * C.mm, C.P[at] + d * (n[at] / FOLD)[:, None]
        w = crossing(A, B, C.V, C.F, 12 * C.mm)
        far = C.mm + w * np.linalg.norm(B - A, axis=1)
        mv[at] = d * np.where(w < 1, np.minimum(n[at], FOLD * far), n[at])[:, None]


def _deepen(C, mv, was, want):
    """the press given back: at the places of want {place: depth} at least that deep, round them SLOPE less per length of
    skin; never past the press it had (was)"""
    n, top = np.linalg.norm(mv, axis=1), max(want.values(), default=0)
    full = np.linalg.norm(was, axis=1)
    for i, d in _along(C, {i: (top - x) / SLOPE for i, x in want.items()}, top / SLOPE).items():
        x = min(top - d * SLOPE, full[i])
        if x > n[i]:
            mv[i] = was[i] * (x / full[i])


def _ease(C, mv, start):
    """the press limited: at the places of start {place: depth} no deeper than that, from there on SLOPE deeper per length
    of skin"""
    n = np.linalg.norm(mv, axis=1)
    for i, d in _along(C, {i: d / SLOPE for i, d in start.items()}, max(float(n.max()), 1e-9) / SLOPE + 1e-6).items():
        if n[i] > d * SLOPE:
            mv[i] *= d * SLOPE / n[i]


def fix(character, piece, mask, poses=POSES):
    """the mask with the seen skin given back. character: a path or a Character. -> (entries, report)"""
    C = character if isinstance(character, Character) else Character(character)
    P = C.piece(piece)
    hid, mv = split(C, mask)
    was, was_h, was_d = mv.copy(), hid.copy(), np.linalg.norm(mv, axis=1)
    # (how far the mouth's lining, the teeth, the eyes are: right under the chin's skin)
    inner = cKDTree(C.IV).query(C.P)[0] if len(C.IV) else np.full(len(C.P), 1.0)
    keep = inner < NEAR * C.mm
    over = keep & (was_d > .25 * inner)   # (the skin over them pressed past them: they came out of it)
    mv[over] *= (.25 * inner[over] / was_d[over])[:, None]
    _part(C, mv)
    was, was_d = mv.copy(), np.linalg.norm(mv, axis=1)
    S = seen(C, P, hid, mv, poses, keep=keep)
    if S:
        far = np.linalg.norm(C.P - _bone_point(C, C.P, C.lead_at, None), axis=1)
        N = C.normals()
        for i in _along(C, {i: 0.0 for i in S if hid[i]}, BAND * C.mm):
            if hid[i]:
                hid[i] = False
                mv[i] = -N[i] * min(_limit(C, S.get(i, (0, 0)), SHOWN * C.mm), THIN * far[i], .25 * inner[i])
        n = np.linalg.norm(mv, axis=1)
        thin = (n > THIN * far) & C.limbs()[C.lead_at]
        mv[thin] *= (THIN * far / np.maximum(n, 1e-12))[thin, None]
        was[was_d > 0] = mv[was_d > 0]
        was_d = np.linalg.norm(was, axis=1)
        _ease(C, mv, {i: _limit(C, o, n[i]) for i, o in S.items() if n[i] > 0})

    def unpoke(*shares):   # (what the press pushes out through the piece on its far side: less of it there)
        k = 0
        for share in shares if mv.any() else ():
            bad = poked(C, P, hid, mv)
            k = k or len(bad)
            if not bad:
                break
            n = np.linalg.norm(mv, axis=1)
            _ease(C, mv, {i: share * n[i] for i in bad})
        return k
    first = unpoke(.5, .5, .4, 0)
    # what now comes out through the piece goes back in: hidden again if it was (an ear through a hood; under the chin
    # never - the mouth would show), or pressed as it was
    out_n, when = None, (*poses, *LEANS)
    out = [i for i in through(C, P, hid, mv, ("rest",))[0] if was_h[i]]
    for i in _along(C, {i: 0.0 for i in out}, BAND * C.mm):
        if was_h[i] and not (keep[i] and i in S):
            hid[i], mv[i] = True, 0
    for _ in range(3):
        bad, when = through(C, P, hid, mv, when)
        bad = {i: k for i, k in bad.items() if was_h[i] or was_d[i] > 0}
        out_n = len(bad) if out_n is None else out_n
        if not bad:
            break
        want = {}
        for i in bad:
            o = S.get(i, (0, 0))[0] / OPEN   # (in the open at rest: not all the way)
            if not was_h[i]:
                want[i] = was_d[i] * (1 - KEEP * min(1, o))
            elif o < .5 and not (keep[i] and i in S):
                hid[i], mv[i] = True, 0
        _deepen(C, mv, was, want)
    for share in (.75, .75, .7, .7, .6, .6, .5, .5):
        bad = turned(C, hid, mv)
        if not len(bad):
            break
        n = np.linalg.norm(mv, axis=1)
        _ease(C, mv, {int(i): share * n[i] for i in bad if n[i] > 0})
    unpoke(.4, 0)
    out = [list(map(int, C.keys[i])) for i in np.where(hid)[0]]
    now = np.linalg.norm(mv, axis=1)
    out += [[*map(int, C.keys[i]), *(round(float(x) * 1000, 2) for x in mv[i])] for i in np.where(now > 5e-5)[0]]
    return out, {"seen": len(S), "open": int(sum(max(o) >= OPEN for o in S.values())), "poked": first, "through": out_n or 0, "turned": len(turned(C, hid, mv)),
                 "shown": int((was_h & ~hid).sum()), "eased": int((now < was_d - 1e-6).sum()),
                 "hidden": int(hid.sum()), "pressed": int((now > 5e-5).sum())}


def fix_file(character, piece, mask, out=None):
    """fix() of a mask's file (out: written there; none: in place) -> its report"""
    e, rep = fix(character, piece, json.loads(Path(mask).read_text(encoding="utf-8")))
    Path(out or mask).write_text(json.dumps(e), encoding="utf-8")
    return rep


SKIP = ("hair", "beard", "brows", "lashes")   # (locks let the skin through everywhere: their masks are the scalp's own)


def apply(character, piece, mask, out=None, kind="", timeout=240):
    """fix_file() for the app: a process of its own (numba's crash or memory must not take the server along), at low
    priority, on half of the processor. -> its report, None: it did not work out, the mask is left as it was"""
    if kind in SKIP or not Path(mask).is_file():
        return None
    env = {**os.environ, "NUMBA_NUM_THREADS": str(max(2, (os.cpu_count() or 4) // 2))}
    try:
        r = subprocess.run([sys.executable, "-X", "utf8", str(Path(__file__).resolve()), str(character), str(piece), str(mask), str(out or mask)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
        line = next((x for x in r.stdout.splitlines() if x.startswith("SKIN_SEEN ")), None)
        if line:
            return json.loads(line.split(" ", 1)[1])
        print("skin_seen:", (r.stderr or r.stdout)[-400:], file=sys.stderr)
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        print("skin_seen:", e, file=sys.stderr)
    return None


def on_purpose(fit):
    """a piece's .fit.json says its mask takes the skin away on purpose: a foot, a hand replaced, a closed helmet's head"""
    st, kn = fit.get("state") or {}, fit.get("knife") or {}
    return bool(st.get("replace") or st.get("headHide") or (kn.get("twin") and kn.get("kind") in ("glove", "footwear")))


def refresh(cfg, req, say=None):
    """The fitting room's «Mend the skin under the armour»: the masks of pieces made before this module looked at them, in
    place; as they were they are kept in work/skin_seen/<character>. -> {"log"}"""
    import shutil
    from datetime import datetime
    import wear_files as WF
    from i18n import t
    rigged = Path(req["rigged"])
    want, keep = set(req.get("selected") or []), Path(cfg["work_dir"]) / "skin_seen" / rigged.parent.name / datetime.now().strftime("%Y%m%d_%H%M%S")
    todo = [p for p in WF.pieces(rigged) if p.stem in want and p.with_suffix(".mask.json").is_file() and WF.fitted_kind(p) not in SKIP]
    log, n = [], 0
    for k, p in enumerate(todo):
        if say:
            say(t("web.skin_now", k + 1, len(todo), p.stem))
        m, f = p.with_suffix(".mask.json"), p.with_suffix(".fit.json")
        try:
            fit = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
        except ValueError:
            fit = {}
        if on_purpose(fit):
            log.append(t("web.skin_left", p.stem))
            continue
        keep.mkdir(parents=True, exist_ok=True)
        shutil.copy2(m, keep / m.name)
        new = keep / (p.stem + ".new.json")
        rep = apply(rigged, p, m, new, WF.fitted_kind(p))
        if not rep:
            log.append(t("web.skin_failed", p.stem))
            continue
        shutil.copyfile(new, m)
        new.unlink()
        n += 1
    return {"log": "\n".join([t("web.skin_done", n) if n else t("web.skin_none"), *log])}


# ------------------------------------------------------------------ the check of a whole set
def measure(character, pieces, poses=POSES, dirs=None):
    """pieces: [(path, mask entries)], worn together. For each pose, in pixels over all views: skin (what the masks change
    and would be seen with nothing hidden), hole (there they leave the inside of a piece or of the body, the mouth's
    lining), sunk (skin, but more than 8 mm deeper), edge (nothing: the outline gave way), out (skin seen before a piece
    that covered it before the masks), poke (skin out through a piece in this pose); where: the bones of the holes; view:
    the worst. poses: names, or (name, each bone's turn from rest)."""
    C = character if isinstance(character, Character) else Character(character)
    dirs = views() if dirs is None else dirs
    P = [C.piece(p) for p, _ in pieces]
    hid, mv = np.zeros(len(C.keys), bool), np.zeros((len(C.keys), 3))
    for _, m in pieces:
        h, d = split(C, m)
        hid |= h
        big = (d * d).sum(1) > (mv * mv).sum(1)
        mv[big] = d[big]
    off = np.cumsum([0] + [len(p[0]) for p in P[:-1]])
    PF = np.vstack([p[1] + o for p, o in zip(P, off)])
    PV, PJ, PW = (np.vstack([p[k] for p in P]) for k in (0, 2, 3))
    T = C.place[C.F]
    stay = ~hid[T].all(1)
    own = hid[T].any(1) | (np.linalg.norm(mv, axis=1)[T] > 1e-4).any(1)
    sg = C.wound()
    lead = C.lead[C.F[:, 0]]
    rep = {}
    for name in poses:
        name, M = (name, None if name == "rest" else C.pose(name)) if isinstance(name, str) else name
        if name != "rest" and M is None:
            continue
        QV, IV = C.skin(PV, PJ, PW, M), C.skin(C.IV, C.IJ, C.IW, M)
        A, B = C.skin(C.V, C.J, C.W, M), C.skin(C.V + mv[C.place], C.J, C.W, M)
        R, lo, w, h = _cams(np.vstack([A, QV]), PIX * C.mm, dirs)
        cnt, bad, out, vis = _compare(R, lo, PIX * C.mm, w, h, A, B, C.F, stay, own, QV, PF, IV, C.IF, sg, 8 * C.mm)
        n = cnt.sum(0)
        got = np.where(n[1:].any(0))[0]
        if len(got):   # (skin out through a piece is hidden for that: not a hole)
            n[:, got[_through(C, A, got, M, QV, PF)]] = 0
        v = vis.sum(0)
        got = np.where(v)[0]
        v[got[~_through(C, B, got, M, QV, PF)]] = 0
        wh = np.bincount(lead, n[1] + n[2], len(C.bones))
        ow = np.bincount(lead, out.sum(0), len(C.bones))
        top = lambda x: {C.bones[i].split(":")[-1]: int(x[i]) for i in np.argsort(-x)[:5] if x[i]}  # noqa: E731
        rep[name] = {"skin": int(n[0].sum()), "hole": int(n[1].sum()), "sunk": int(n[2].sum()), "edge": int(n[3].sum()),
                     "out": int(out.sum()), "poke": int(v.sum()), "where": top(wh), "poke_where": top(np.bincount(lead, v, len(C.bones))), "out_where": top(ow), "view": int(bad.argmax())}
    return rep


if __name__ == "__main__":   # python skin_seen.py character.glb piece.glb mask.json [out.json]
    print("SKIN_SEEN", json.dumps(fix_file(*sys.argv[1:5])))
