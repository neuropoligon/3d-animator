"""«Разделить пальцы», the fingers built anew (model_improve.cut_fingers, fingers marked as tubes).

A generated T-posed hand is a mitten - flat, a third as thick at the fingertips as it is wide; slots cut into it leave
flat paddles with the mitten's picture on their backs (the painted gaps, the nails where the generator drew them). So
the fingers are not kept: everything ahead of the fingers' bases is taken off the hand (model_improve.tube_cutter,
rebuild) and each finger is made here from its tube - the user's nodes (base, knuckles, tip) and radii:

  the shape    a clean grid round the tube's axis: round, slimmer toward the tip (TAPER; a thumb slimmer than its
               tube), swelling at the knuckles on the back and sides, a crease at each joint and a pad between two on
               the palm side, the last phalanx flatter on the back (the nail's bed) with a fuller pad, a rounded tip;
               by its root wider and its back rising toward the hand's own - it runs into the hand and into its
               neighbour's root (the groove between two is the web); further out never wider than half the room to
               the next finger. The fingers' LENGTHS are the tubes' own
  the hand     behind each finger's base a knuckle and a tendon toward the wrist: lines on the hand's back (rl_*) that
               blender_improve.py raises on the hand's own skin before the cut
  the unwrap   by the grid itself (along the finger x round it), in tiles blender_improve.py lays where the atlas is
               empty (the old fingers' room is free again) - the back of a finger in one tile if it fits
  the picture  painted here per texel from the finger's own measures (paint): the hand's skin colour (the back's and
               the palm's, taken by each finger's base from the hand as it is), the knuckles' wrinkles, the joints'
               creases on the palm side, a nail with its folds and free edge, the skin's grain; the same features as a
               relief in the normal map, the nail glossier in the roughness map

All points glTF (y up)."""
import json
from pathlib import Path

import numpy as np

N_TH = 28          # (points round a finger)
DENS = 1.3         # (the fingers' texel density, of the model's own)
PAD = 3            # (texels painted past a tile's edge)
THUMB_ROLL = 50.0  # (degrees)
KNUCKLE = 0.22     # (how far a knuckle stands over the back of the hand, of the finger's radius by its base)
TENDON = 0.16      # (and a tendon's ridge behind it)
TAPER = (1.0, 1.0, 0.96, 0.87)     # (a finger's radii as marked, made slimmer toward its tip: base, joints, tip)
MOTTLE = 1.0       # (how much of the hand's own mottle a finger's root carries on)
FEATHER = 3.2      # (how far from a finger's root the hand's skin is calmed toward its tone, in the root's radii)
FEATHER_K = 0.85   # (and by how much right at the root)
TAPER_THUMB = (0.95, 0.86, 0.93)   # (a thumb: slimmer at its joint - marked as a tube it is a sausage -, its last
#                                     phalanx broad again: a thumb's tip is wider than its joint, its nail the hand's largest)


def sstep(a, b, x):
    q = np.clip((np.asarray(x, float) - a) / (b - a), 0, 1)
    return q * q * (3 - 2 * q)


def gauss(x):
    return np.exp(-np.asarray(x, float) ** 2)


def _unit(v):
    v = np.asarray(v, float)
    return v / max(float(np.linalg.norm(v)), 1e-12)


class Finger:
    """one finger from its tube. P (k,3) the nodes from the base to the tip's middle, R (k,) their radii, up the back of
    the hand; room: per node the half room to the neighbour on the -a and on the +a side (inf: none); h0: how far
    above the axis the hand's back was at the base (the root's back rises toward it); side: how far the hand's own
    side is on the -a / +a side by the base (inf: a neighbour is there)"""

    def __init__(self, P, R, up, thumb=False, room=None, nail=1.0, h0=None, side=None):
        self.P = np.asarray(P, float).reshape(-1, 3)
        self.R = np.asarray(R, float).ravel()
        self.up0 = _unit(up)
        self.thumb = bool(thumb)
        self.nail = float(nail)
        seg = np.linalg.norm(np.diff(self.P, axis=0), axis=1)
        self.cum = np.r_[0.0, np.cumsum(seg)]
        self.Lc = float(self.cum[-1])
        self.cap = 1.1 * float(self.R[-1])
        self.S0 = -1.25 * float(self.R[0])
        self.S1 = self.Lc + self.cap
        self.joints = self.cum[1:-1]
        self.L1 = float(self.cum[1])
        self.Ld = self.S1 - float(self.cum[-2])     # (the last phalanx, its cap too)
        k = len(self.P)
        self.room = np.full((k, 2), np.inf) if room is None else np.asarray(room, float).reshape(k, 2)
        self.rm = float(np.mean(self.R))
        self.h0 = None if h0 is None else float(h0)
        self.side = np.array([np.inf, np.inf]) if side is None else np.asarray(side, float).reshape(2)

    def to_json(self):
        fin = lambda x: np.where(np.isfinite(x), x, 1e9).tolist()  # noqa: E731
        return {"P": self.P.tolist(), "R": self.R.tolist(), "up": self.up0.tolist(), "thumb": self.thumb,
                "room": fin(self.room), "nail": self.nail, "h0": self.h0, "side": fin(self.side)}

    @staticmethod
    def from_json(d):
        big = lambda x: np.where(np.asarray(x, float) > 1e8, np.inf, np.asarray(x, float))  # noqa: E731
        return Finger(d["P"], d["R"], d["up"], d.get("thumb"), big(d["room"]), d.get("nail", 1.0), d.get("h0"),
                      big(d["side"]) if d.get("side") is not None else None)

    # ---- the axis: the nodes' polyline, its corners rounded, straight on past both ends
    def _poly(self, s):
        s = np.asarray(s, float)
        d0, d1 = _unit(self.P[1] - self.P[0]), _unit(self.P[-1] - self.P[-2])
        out = np.stack([np.interp(s, self.cum, self.P[:, c]) for c in range(3)], -1)
        lo, hi = s < 0, s > self.Lc
        out[lo] = self.P[0] + s[lo, None] * d0
        out[hi] = self.P[-1] + (s[hi, None] - self.Lc) * d1
        return out

    def axis(self, s):
        s = np.asarray(s, float)
        h = 0.5 * self.rm
        A = np.mean([self._poly(s + t) for t in np.linspace(-h, h, 7)], 0)
        e = 0.05 * self.rm
        d = np.mean([self._poly(s + t + e) - self._poly(s + t - e) for t in np.linspace(-h, h, 7)], 0)
        d /= np.maximum(np.linalg.norm(d, axis=-1, keepdims=True), 1e-12)
        u = self.up0 - (d @ self.up0)[..., None] * d
        u /= np.maximum(np.linalg.norm(u, axis=-1, keepdims=True), 1e-12)
        return A, d, u, np.cross(d, u)

    def radius(self, s):
        return np.interp(s, self.cum, self.R)

    # ---- the shape: how far the surface is from the axis at s along it, th round it (0: the back, pi: the palm side)
    def _front(self, s, th):
        """the finger itself, s >= 0"""
        r = self.radius(s)
        r0 = float(self.R[0])
        c, sn = np.cos(th), np.sin(th)
        wd, wp, wl = np.clip(c, 0, 1) ** 1.5, np.clip(-c, 0, 1) ** 1.5, sn * sn
        D = np.zeros(s.shape)
        Lt = np.zeros(s.shape)
        Pm = np.zeros(s.shape)
        for n_, cj in enumerate(self.joints):   # (the knuckles; on the palm side a crease)
            rj = float(np.interp(cj, self.cum, self.R))
            g = gauss((s - cj) / (0.62 * rj))
            D += (0.10, 0.07)[min(n_, 1)] * g
            Lt += 0.05 * g
            Pm -= 0.06 * gauss((s - cj) / (0.2 * rj))
        nodes = np.r_[self.cum[:-1], self.S1]
        for i in range(len(nodes) - 1):
            mid, ln = (nodes[i] + nodes[i + 1]) / 2, nodes[i + 1] - nodes[i]
            Pm += (0.07 if i == len(nodes) - 2 else 0.05) * gauss((s - mid) / (0.3 * ln))   # (the pads between two creases)
            if i < len(nodes) - 2:   # (a phalanx is a little slimmer between its joints - a thumb's more so)
                waist = (0.07 if self.thumb else 0.035) * gauss((s - mid) / (0.28 * ln))
                Lt -= waist
                D -= 0.6 * waist
        last = float(self.cum[-2])
        D -= 0.10 * sstep(last + 0.25 * self.Ld, last + 0.6 * self.Ld, s)      # (the nail's bed: flatter)
        # (the tip narrower than the joint - a thumb's hardly: its last phalanx is a broad pad)
        Lt -= (0.015 if self.thumb else 0.07) * sstep(last + 0.35 * self.Ld, self.Lc + 0.3 * self.cap, s)
        root = 1 - sstep(0.0, 0.4 * self.L1, s)
        Lt += 0.10 * root                                # (wider by its root: it runs into the hand, into its neighbour)
        # (by its base the finger's back rises toward the hand's own back - a broad top there, not a ridge)
        fl = 0.0
        if self.h0 is not None:
            fl = 0.6 * (self.h0 / r0 - 1) * (1 - sstep(0.0, 0.5 * self.L1, s))
        f = 1 + wd * D + wl * Lt + wp * Pm + np.clip(c, 0, 1) ** 0.7 * fl
        # no wider than the room to the next finger - but by the root a quarter more: two roots meet and run into each
        # other, the groove between them is the web; on the hand's outer side no wider than the hand was there
        room = np.where(sn > 0, np.interp(s, self.cum, self.room[:, 1]), np.interp(s, self.cum, self.room[:, 0]))
        room = room * (1 + 0.25 * (1 - sstep(0.05 * self.L1, 0.4 * self.L1, s)))
        sd = np.where(sn > 0, self.side[1], self.side[0])
        with np.errstate(invalid="ignore"):
            lim = np.where(np.isfinite(sd), sd * 1.05 + (1.4 * r - sd * 1.05) * sstep(0.0, 0.45 * self.L1, s), np.inf)
        k = np.minimum(1.0, np.minimum(room, lim) / np.maximum(r * (1 + Lt), 1e-12))
        f *= 1 - wl * (1 - k)
        out = r * f
        tip = np.clip((s - self.Lc) / self.cap, 0, 1)
        return out * np.sqrt(np.maximum(1 - tip * tip, 0))

    def rho(self, s, th):
        s, th = np.broadcast_arrays(np.asarray(s, float), np.asarray(th, float))
        out = np.array(self._front(np.maximum(s, 0.0), th), float)
        back = np.clip(s / self.S0, 0, 1)      # (behind the base: inside the hand, closed there)
        return out * np.sqrt(1 - 0.8 * back * back)

    def surf(self, s, th):
        s, th = np.broadcast_arrays(np.asarray(s, float), np.asarray(th, float))
        A, d, u, a = self.axis(s)
        return A + self.rho(s, th)[..., None] * (np.cos(th)[..., None] * u + np.sin(th)[..., None] * a)

    # ---- the grid: rows of points round the axis from inside the hand to the tip, a pole at each end
    def rows(self):
        ds = 2 * np.pi * self.rm / N_TH * 0.85
        back = np.linspace(self.S0, 0, 5)[1:-1]
        main = np.linspace(0, self.Lc, max(8, int(round(self.Lc / ds))) + 1)
        capr = self.Lc + self.cap * np.sin(np.linspace(0, np.pi / 2, 8)[1:-1])
        return np.r_[back, main, capr]

    def thetas(self):
        return -np.pi + np.arange(N_TH) * 2 * np.pi / N_TH     # (the unwrap's seam along the palm side's middle)


def mesh(f: Finger):
    """-> V (n,3), F (m,4) (a triangle: its 4th -1), C (m,4,2) per corner (row, column - a pole's between two), cell
    (m,2) the face's (row, column), Urow (rows+2,) the rows' places along the unwrap (the poles': the ends), s of each
    row, dV the unwrap's step round"""
    S, TH = f.rows(), f.thetas()
    ns = len(S)
    G = f.surf(S[:, None], TH[None, :])                    # (ns, N_TH, 3)
    p0 = f.axis(np.array([f.S0]))[0][0]
    p1 = f.axis(np.array([f.S1]))[0][0]
    V = np.vstack([p0[None], G.reshape(-1, 3), p1[None]])
    vid = lambda i, j: 1 + i * N_TH + (j % N_TH)  # noqa: E731
    F, C, cell = [], [], []
    for j in range(N_TH):   # (rows are 1..ns in the unwrap, the poles 0 and ns + 1)
        F.append([0, vid(0, j), vid(0, j + 1), -1]); C.append([[0, j + .5], [1, j], [1, j + 1], [0, 0]]); cell.append([0, j])
        for i in range(ns - 1):
            F.append([vid(i, j), vid(i + 1, j), vid(i + 1, j + 1), vid(i, j + 1)])
            C.append([[i + 1, j], [i + 2, j], [i + 2, j + 1], [i + 1, j + 1]])
            cell.append([i + 1, j])
        F.append([vid(ns - 1, j), len(V) - 1, vid(ns - 1, j + 1), -1])
        C.append([[ns, j], [ns + 1, j + .5], [ns, j + 1], [0, 0]]); cell.append([ns, j])
    F, C, cell = np.asarray(F, np.int64), np.asarray(C, float), np.asarray(cell, np.int64)
    tri = np.array([[q[0], q[1], q[2]] for q in F] + [[q[0], q[2], q[3]] for q in F if q[3] >= 0])
    vol = float(np.einsum("ij,ij->i", V[tri[:, 0]], np.cross(V[tri[:, 1]], V[tri[:, 2]])).sum())
    if vol < 0:   # (outwards)
        F = np.where(F[:, 3:4] >= 0, F[:, ::-1], np.c_[F[:, 2], F[:, 1], F[:, 0], F[:, 3]])
        C = np.where((F[:, 3] >= 0)[:, None, None], C[:, ::-1], C[:, [2, 1, 0, 3]])
    mer = np.linalg.norm(np.diff(np.concatenate([np.repeat(p0[None, None], N_TH, 1), G, np.repeat(p1[None, None], N_TH, 1)], 0), axis=0), axis=2)
    Urow = np.r_[0.0, np.cumsum(mer.mean(1))]
    rr = f.rho(S[(S > 0) & (S < f.Lc)][:, None], TH[None, :]).mean()
    return {"V": V, "F": F, "C": C, "cell": cell, "Urow": Urow, "S": np.r_[f.S0, S, f.S1], "dV": 2 * np.pi * float(rr) / N_TH}


# ---------------------------------------------------------------- the hand measured: rays against the old surface
def _rays(o, d, tri):
    """the distances along d from o to the triangles it meets, the nearest first"""
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    e1, e2 = b - a, c - a
    p = np.cross(d, e2)
    det = (e1 * p).sum(1)
    ok = np.abs(det) > 1e-14
    inv = np.where(ok, 1 / np.where(ok, det, 1), 0)
    tv = o - a
    u = (tv * p).sum(1) * inv
    q = np.cross(tv, e1)
    w = (q @ d) * inv
    t = (e2 * q).sum(1) * inv
    return np.sort(t[ok & (u >= 0) & (w >= 0) & (u + w <= 1) & (t > 1e-9)])


def _seg_dist(p, P):
    """a point's distance to a polyline"""
    best = np.inf
    for a, b in zip(P[:-1], P[1:]):
        ab = b - a
        t = np.clip((p - a) @ ab / max(float(ab @ ab), 1e-12), 0, 1)
        best = min(best, float(np.linalg.norm(p - (a + t * ab))))
    return best


def hand_up(chains):
    allp = np.array([p_ for ch in chains for p_, _ in ch])
    _, U = np.linalg.eigh(np.cov((allp - allp.mean(0)).T))
    return U[:, 0] * (1 if U[1, 0] >= 0 else -1)   # (up is the back of the hand: a T-pose's palms face down)


def fingers_of(hands, height, M0, gap, chain_of) -> list:
    """-> [[Finger per finger] per hand]: each finger's radii kept under the room to its neighbours (gap between two)
    and made slimmer toward the tip (TAPER), the hand measured for its root - the back of the hand over the line from
    the base toward the wrist (rays up from it against the model before the cut), the hand's own side by the base"""
    V, F = M0["V"], M0["F"]
    out = []
    for hand in hands:
        chains = [chain_of(tb) for tb in hand]
        up = hand_up(chains)
        allp = np.array([p_ for ch in chains for p_, _ in ch])
        near = np.linalg.norm(V[F].mean(1) - allp.mean(0), axis=1) < 2.8 * float(np.linalg.norm(allp - allp.mean(0), axis=1).max())
        tri = V[F[near]]
        # (the wrist's side: behind the fingers' bases by 1.3 of a finger's length - the tendons run toward it)
        fing = [ch for tb, ch in zip(hand, chains) if not tb.get("thumb")] or chains
        Bm = np.mean([ch[0][0] for ch in fing], 0)
        dm = _unit(np.mean([_unit(np.asarray(ch[-1][0]) - np.asarray(ch[0][0])) for ch in fing], 0))
        wrist = Bm - dm * 1.3 * float(np.mean([np.linalg.norm(np.asarray(ch[-1][0]) - np.asarray(ch[0][0])) for ch in fing]))
        fs = []
        for k, (tb, ch) in enumerate(zip(hand, chains)):
            P = np.array([p_ for p_, _ in ch], float)
            R = np.array([r_ for _, r_ in ch], float)
            d = _unit(P[-1] - P[0])
            u = _unit(up - (up @ d) * d)
            a = np.cross(d, u)
            thumb = bool(tb.get("thumb")) and len(chains) > 1
            room = np.full((len(P), 2), np.inf)
            open_side = [True, True]   # (no finger beside it there: the hand's own side - a thumb is no wall)
            for nb in (k - 1, k + 1):
                if not 0 <= nb < len(chains):
                    continue
                Pn = np.array([p_ for p_, _ in chains[nb]], float)
                side = 1 if (Pn.mean(0) - P.mean(0)) @ a > 0 else 0
                for i in range(len(P)):
                    room[i, side] = max((_seg_dist(P[i], Pn) - gap) / 2, 0.25 * R[i])
                open_side[side] = bool(hand[nb].get("thumb"))
            # (a round finger: no thicker than a little over what its sides have room for)
            R = np.minimum(R, 1.12 * room.min(1))
            tp = TAPER_THUMB if thumb else TAPER
            R = R * np.interp(np.linspace(0, 1, len(R)), np.linspace(0, 1, len(tp)), tp)
            if thumb:
                # (a thumb's nail does not face up with the others': it is turned about its own axis away from them,
                # half way to facing sideways)
                other = np.array([p_ for kk, ch2 in enumerate(chains) if kk != k for p_, _ in ch2], float).mean(0)
                away = -np.sign((other - P.mean(0)) @ a) or 1.0
                fup = np.cos(np.radians(THUMB_ROLL)) * u + np.sin(np.radians(THUMB_ROLL)) * away * a
                fs.append(Finger(P, R, fup, True, np.full_like(room, np.inf)))
                continue
            # the hand measured behind the base, along the line a tendon takes - the knuckle 1.1 radii behind
            # the base, from it half the way to the wrist: the back of the hand over it (rays up), the hand's own
            # side by the base
            r0 = float(R[0])
            d0 = _unit(P[1] - P[0])
            sk = -1.1 * r0
            K = P[0] + sk * d0
            T = K + 0.52 * (wrist - K)
            S = np.linspace(sk - float(np.linalg.norm(T - K)), 0.0, 18)
            A = np.where((S >= sk)[:, None], P[0] + S[:, None] * d0, K + (sk - S)[:, None] * _unit(T - K))
            H = np.full(len(S), np.nan)
            for i in range(len(S)):
                hit = _rays(A[i], u, tri)
                if len(hit) and 0.5 * r0 < hit[0] < 3.0 * r0:
                    H[i] = hit[0]
            ok = np.isfinite(H)
            if ok.sum() < 3:   # (no back of the hand found over it: a plain root)
                fs.append(Finger(P, R, up, False, room))
                continue
            H = np.interp(S, S[ok], H[ok])
            side = np.array([np.inf, np.inf])
            for j, sgn in ((0, -1.0), (1, 1.0)):
                if not open_side[j]:
                    continue   # (a neighbour on that side)
                hs = [x[0] for x in (_rays(q, sgn * a, tri) for q in (P[0], K)) if len(x)]
                if hs and min(hs) < 1.8 * r0:
                    side[j] = min(hs)
            f = Finger(P, R, up, False, room, h0=float(np.clip(H[-1], 0.9 * r0, 1.7 * r0)), side=side)
            f.relief = {"S": S, "Q": A + u * H[:, None], "sk": sk, "r": r0, "up": u}
            fs.append(f)
        out.append(fs)
    return out


def build(hands_f) -> dict:
    """the fingers' meshes for blender_improve.py (nf_*: one mesh, per face its finger) and what paint needs"""
    Vs, Fs, Cs, cells, of, Urows, dVs, nrow = [], [], [], [], [], [], [], []
    off, fid, meta, rl = 0, 0, [], []
    for hi, fs in enumerate(hands_f):
        for f in fs:
            m = mesh(f)
            Vs.append(m["V"])
            Fs.append(np.where(m["F"] >= 0, m["F"] + off, -1))
            Cs.append(m["C"]); cells.append(m["cell"]); of.extend([fid] * len(m["F"]))
            Urows.append(m["Urow"]); dVs.append(m["dV"]); nrow.append(len(m["Urow"]))
            # (the unwrap from a little behind the base on: what is inside the palm has no room of its own)
            first = int(np.searchsorted(m["S"], -0.3 * f.R[0]))
            meta.append({"finger": f.to_json(), "hand": hi, "S": m["S"].tolist(), "Urow": m["Urow"].tolist(), "dV": m["dV"], "first": first})
            if getattr(f, "relief", None):
                rl.append(f.relief)
            off += len(m["V"])
            fid += 1
    if not Vs:
        return {}
    U = np.zeros((len(Urows), max(nrow)))
    for i, u in enumerate(Urows):
        U[i, :len(u)] = u
    return {"nf_V": np.concatenate(Vs), "nf_F": np.concatenate(Fs), "nf_C": np.concatenate(Cs), "nf_cell": np.concatenate(cells),
            "nf_of": np.asarray(of, np.int64), "nf_U": U, "nf_rows": np.asarray(nrow, np.int64), "nf_dV": np.asarray(dVs, float),
            "nf_first": np.asarray([m["first"] for m in meta], np.int64),
"nf_hand": np.asarray([m["hand"] for m in meta], np.int64),
            "nf_nth": np.int64(N_TH), "nf_dens": np.float64(DENS), "meta": meta,
            # (the knuckles and tendons - blender_improve.py raises them on the hand's own skin: per finger the line on
            # the hand's back from toward the wrist to the base, s along it, the knuckle's place, a radius, up)
            "rl_Q": np.array([x["Q"] for x in rl], float).reshape(-1, 18, 3), "rl_S": np.array([x["S"] for x in rl], float).reshape(-1, 18),
            "rl_sk": np.array([x["sk"] for x in rl], float), "rl_r": np.array([x["r"] for x in rl], float),
            "rl_up": np.array([x["up"] for x in rl], float).reshape(-1, 3),
            "rl_amp": np.array([KNUCKLE, TENDON], float)}


# ---------------------------------------------------------------- the picture
def _lattice(seed, n, m):
    return np.random.default_rng(seed).random((n, m)).astype(np.float32)


def noise2(x, y, seed, wrap_y=None):
    """value noise, x and y in lattice cells (y wraps every wrap_y cells) -> 0..1"""
    n = 64
    L = _lattice(seed, n, n)
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    fx, fy = x - x0, y - y0
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    wy = wrap_y or n

    def at(i, j):
        return L[np.mod(i, n), np.mod(np.mod(j, wy), n)]
    return (at(x0, y0) * (1 - fx) * (1 - fy) + at(x0 + 1, y0) * fx * (1 - fy) + at(x0, y0 + 1) * (1 - fx) * fy + at(x0 + 1, y0 + 1) * fx * fy)


def features(f: Finger, s, th, seed=0):
    """what is drawn on a finger at (s, th) -> dict of fields: nail (0..1, the plate), fold (the groove round it),
    edge (the nail's free edge), line (the wrinkles and creases, 0..1), tone (broad shading, about 0), grain (-1..1),
    h (the relief, in the finger's radii)"""
    s, th = np.broadcast_arrays(np.asarray(s, float), np.asarray(th, float))
    r = f.radius(s)
    rm = f.rm
    w = th * rm                                 # (round the finger, as a length)
    c = np.cos(th)
    dors, palm = sstep(0.05, 0.6, c), sstep(0.05, 0.6, -c)
    jit = (noise2(s / (0.5 * rm) + 7.3, (th + np.pi) / (2 * np.pi) * 10, seed + 1, 10) - 0.5)
    line = np.zeros(s.shape)
    tone = np.zeros(s.shape)
    wob = lambda q, k: (noise2(q * 2.2 + 13.7 * k, np.full(np.shape(q), 3.1 * k + 0.5), seed + 5) - 0.5) * 2  # noqa: E731
    for n_, cj in enumerate(f.joints):
        rj = float(np.interp(cj, f.cum, f.R))
        ds = s - cj
        wn = w / rj
        # the knuckle's wrinkles on the back: a small oval patch of short fine creases across the finger - the middle
        # ones straight, the outer ones bent round the patch like brackets, no two alike; fewer on the last joint
        big = n_ == 0
        offs = (-0.27, -0.12, 0.02, 0.15, 0.28) if big else (-0.15, 0.0, 0.15)
        span = 0.36 if big else 0.24
        lk = np.zeros(s.shape)
        for k_, o in enumerate(offs):
            rnd = float(_lattice(seed + 9, 8, 8)[n_ % 8, k_ % 8])
            half = (0.62 if big else 0.5) * np.sqrt(max(1 - (o / span) ** 2, 0.12)) * (0.8 + 0.4 * rnd)
            shift = 0.2 * half * (float(_lattice(seed + 10, 8, 8)[n_ % 8, k_ % 8]) - 0.5)
            at_ = o * (1 - 0.55 * ((wn - shift) / max(half, 1e-6)) ** 2) + 0.022 * wob(wn, k_ + 7 * n_)
            strength = (0.95 - 0.35 * abs(o) / span) * sstep(half, 0.45 * half, np.abs(wn - shift))
            lk = np.maximum(lk, strength * gauss((ds / rj - at_) / 0.022))
        line = np.maximum(line, dors * lk)
        tone -= 0.03 * dors * gauss(ds / (0.45 * rj)) * gauss(wn / 0.8)
        # (the palm side: a crease across at the joint, a fainter one beside it)
        pc = gauss((ds / rj + 0.03 * wob(wn, 31 + n_) - 0.02 * wn * wn) / 0.035) + 0.45 * gauss((ds / rj - 0.17 + 0.04 * wob(wn, 41 + n_)) / 0.03)
        line = np.maximum(line, palm * np.clip(pc, 0, 1) * 0.75)
    # (the crease where the finger meets the palm)
    wp0 = 0.45 * f.L1
    line = np.maximum(line, palm * 0.6 * gauss(((s - wp0) / rm - 0.1 + 0.04 * wob(w / rm, 53)) / 0.04))
    # the nail: a plate on the back of the last phalanx from 0.45 of it to a little short of the tip - its sides all
    # but parallel, its root and its free edge rounded
    last = float(f.cum[-2])
    n0, n1 = last + (0.36 if f.thumb else 0.42) * f.Ld, f.Lc + 0.68 * f.cap
    sm, hs = (n0 + n1) / 2, (n1 - n0) / 2
    rt = float(f.R[-1])
    hw = (0.82 if f.thumb else 0.74) * rt        # (a thumb's nail: wider and longer)
    ww = th * np.maximum(f.radius(np.minimum(s, f.Lc)), 1e-9)
    qn = (np.abs((s - sm) / hs) ** 3.0 + np.abs(ww / hw) ** 3.0) ** (1 / 3.0)
    onback = sstep(0.0, 0.25, c)
    px = 0.04                                    # (how soft the plate's edge is, in its own half size)
    nail = sstep(1 + px, 1 - px, qn) * onback * f.nail
    fold = gauss((qn - 1.04) / 0.055) * onback * f.nail * sstep(n1 - 0.05 * hs, n1 - 0.6 * hs, s)   # (not by the free edge)
    edge = nail * sstep(n1 - 0.26 * hs, n1 - 0.12 * hs, s)
    lun = nail * gauss((s - n0 - 0.02 * hs) / (0.22 * hs)) * gauss(ww / (0.55 * hw))
    grain = (noise2(s / (0.13 * rm), (th + np.pi) / (2 * np.pi) * 48, seed + 2, 48) - 0.5) * 2
    grain2 = (noise2(s / (0.5 * rm), (th + np.pi) / (2 * np.pi) * 12, seed + 3, 12) - 0.5) * 2
    # (broad shading: the sides by the web darker, the pads a touch lighter)
    side = np.sin(th) ** 2
    tone -= 0.08 * side * (1 - sstep(0.0, 0.7 * f.L1, s)) * sstep(-1.5 * rm, 0.0, s)
    tone += 0.03 * palm * sum(gauss((s - (a_ + b_) / 2) / (0.3 * (b_ - a_))) for a_, b_ in zip(np.r_[f.cum[:-1]], np.r_[f.cum[1:-1], f.S1]))
    ridge = nail * (noise2(s / (2.0 * rm), ww / (0.07 * rt) + 50, seed + 4) - 0.5)    # (the nail's fine ridges along it)
    h = (-0.012 * line - 0.03 * fold + 0.022 * nail + 0.008 * edge + 0.004 * ridge
         + (1 - nail) * (0.0025 * grain + 0.004 * grain2))
    return {"nail": nail, "fold": fold, "edge": edge, "lun": lun, "line": line, "tone": tone, "grain": grain, "grain2": grain2,
            "h": h * rm, "r": r}


def skin_tones(M, Tx, fingers, wall_or_new):
    """each finger's skin by its base from the hand as it is: the back's colour and the palm's (medians of the hand's
    texels behind the base, the darkest third left out - the old gaps' painted lines), the hand's own roughness; the
    skin's grain (how much the texture's fine part swings) -> per finger {back, palm}, rough, grain"""
    from scipy.spatial import cKDTree
    flat = M["tex"].reshape(-1, 3).astype(np.float32)
    keep = ~wall_or_new[Tx["fid"]]
    pos, idx, nrm = Tx["pos"][keep], Tx["idx"][keep], Tx["nrm"][keep]
    tree = cKDTree(pos)
    out = []
    mrv = []
    for f in fingers:
        A, d, u, a = (x[0] for x in f.axis(np.array([0.0])))
        r = float(f.R[0])
        ii = np.array(tree.query_ball_point(A - d * 1.0 * r, 2.4 * r), dtype=np.int64)
        tones = {}
        for name, sgn in (("back", 1.0), ("palm", -1.0)):
            m = ii[(nrm[ii] @ u) * sgn > 0.35] if len(ii) else ii
            if len(m) < 30:
                tones[name] = None
                continue
            cols = flat[idx[m]]
            lum = cols @ np.array([0.3, 0.59, 0.11], np.float32)
            cols = cols[lum >= np.quantile(lum, 0.33)]
            tones[name] = np.median(cols, 0)
            if M.get("mr") is not None:
                mrv.append(np.median(M["mr"].reshape(-1, 3)[idx[m]], 0))
        out.append(tones)
    for name in ("back", "palm"):   # (a finger with no skin found there: the hand's others)
        have = [t[name] for t in out if t[name] is not None]
        fill = np.median(have, 0) if have else None
        for t in out:
            if t[name] is None:
                t[name] = fill if fill is not None else (t["back"] if t.get("back") is not None else np.array([150, 120, 90], np.float32))
    return out, (np.median(mrv, 0) if mrv else None)


def paint(glb: Path, npz: Path, tiles_json: Path, out: Path, load, texels, save_images, new_fids=None) -> dict:
    """the new fingers' tiles painted into the model's pictures (base colour, roughness, normal map): per texel its
    place on its finger (the tile's place in the atlas -> row, column -> s, th) and features() there"""
    import io
    from PIL import Image
    from scipy.ndimage import gaussian_filter
    M = load(glb)
    z = np.load(npz, allow_pickle=True)
    meta = json.loads(str(z["nf_meta"]))
    tiles = json.loads(Path(tiles_json).read_text(encoding="utf-8"))
    H, W = M["tex"].shape[:2]
    cell = int(tiles["cell"])
    fingers = [Finger.from_json(m["finger"]) for m in meta]
    Tx = texels(M)
    mask_new = new_fids if new_fids is not None else np.zeros(len(M["F"]), bool)
    tones, mr_med = skin_tones(M, Tx, fingers, mask_new)
    hands = {}
    for m, t in zip(meta, tones):
        hands.setdefault(m["hand"], []).append(t)
    hand_tone = {h: {k: np.median([t[k] for t in ts], 0) for k in ("back", "palm")} for h, ts in hands.items()}
    # (the skin's grain: how far the hand's texture swings round its own blur)
    tex = M["tex"].astype(np.float32)
    amp = 3.0
    try:
        cov = np.zeros(H * W, np.float32)
        cov[Tx["idx"]] = 1
        cov = cov.reshape(H, W)
        lum = tex @ np.array([0.3, 0.59, 0.11], np.float32)
        fine = (lum - gaussian_filter(lum * cov, 2.0) / np.maximum(gaussian_filter(cov, 2.0), 1e-6)) * cov
        sel = np.zeros(H * W, bool)
        P0 = np.array([f.P[0] for f in fingers])
        nearh = np.min(np.linalg.norm(Tx["pos"][:, None, :] - P0[None], axis=2), 1) < 4 * np.mean([f.rm for f in fingers])
        sel[Tx["idx"][nearh & ~mask_new[Tx["fid"]]]] = True
        if sel.sum() > 200:
            amp = float(np.clip(np.std(np.clip(fine.ravel()[sel], -25, 25)), 1.0, 8.0))
    except Exception:  # noqa: BLE001
        pass
    img = tex.copy()
    mr = M["mr"].astype(np.float32).copy() if M.get("mr") is not None else None
    # (the hand's own skin, to run a finger's root into: its texels that are neither new fingers nor the cut's walls)
    from scipy.spatial import cKDTree
    old = ~mask_new[Tx["fid"]]
    Pb = np.array([f.P[0] for f in fingers])
    old &= np.min(np.linalg.norm(Tx["pos"][:, None, :] - Pb[None], axis=2), 1) < 6 * np.mean([f.rm for f in fingers])
    old_tree = cKDTree(Tx["pos"][old]) if old.sum() > 50 else None
    old_col = tex.reshape(-1, 3)[Tx["idx"][old]]
    old_mr = M["mr"].reshape(-1, 3)[Tx["idx"][old]].astype(np.float32) if M.get("mr") is not None else None
    mat = M["j"]["materials"][next((p.get("material", 0) for m_ in M["j"]["meshes"] for p in m_["primitives"]), 0)]
    nref, ni, nm = mat.get("normalTexture"), None, None
    if nref:
        tx_ = M["j"]["textures"][nref["index"]]
        ni = tx_.get("source", (tx_.get("extensions") or {}).get("EXT_texture_webp", {}).get("source"))
        bv = M["j"]["bufferViews"][M["j"]["images"][ni]["bufferView"]]
        data = M["bin"][bv.get("byteOffset", 0): bv.get("byteOffset", 0) + bv["byteLength"]]
        nm = np.asarray(Image.open(io.BytesIO(data)).convert("RGB")).astype(np.float32).copy()
        if nm.shape[:2] != (H, W):
            nm = None
    # how the hand's own skin varies round its tone by the fingers' bases: the direction its colour swings along and
    # how far (a generator's skin is mottled - a clean finger beside it reads as another material)
    pc, sig = np.zeros(3, np.float32), 0.0
    if old.sum() > 200:
        oc = old_col.astype(np.float32)
        oc = oc - np.median(oc, 0)
        _, sv_, vt_ = np.linalg.svd(oc[:: max(1, len(oc) // 20000)], full_matrices=False)
        pc = vt_[0] * (1 if vt_[0].sum() >= 0 else -1)
        pr = oc @ pc
        sig = float(np.clip((np.percentile(pr, 84) - np.percentile(pr, 16)) / 2, 0, 20))
    nth = int(z["nf_nth"])
    done = 0
    for t in tiles["tiles"]:
        k = int(t["finger"])
        f, m = fingers[k], meta[k]
        Urow, S, dV = np.asarray(m["Urow"]), np.asarray(m["S"]), float(m["dV"])
        dens = float(t["dens"])
        u0, v0 = Urow[int(t["i0"])], int(t["j0"]) * dV
        wu, wv = (Urow[int(t["i1"])] - u0) * dens, (int(t["j1"]) - int(t["j0"])) * dV * dens
        bx, by = (int(t["x"]) + 1) * cell, (int(t["y"]) + 1) * cell           # (Blender's pixels: y from the bottom)
        ww_, hh_ = (wv, wu) if t["turn"] else (wu, wv)
        x_lo, x_hi = int(np.floor(bx - PAD)), int(np.ceil(bx + ww_ + PAD))
        y_lo, y_hi = int(np.floor(by - PAD)), int(np.ceil(by + hh_ + PAD))
        X, Yb = np.meshgrid(np.arange(max(x_lo, 0), min(x_hi, W)), np.arange(max(y_lo, 0), min(y_hi, H)))

        def at(dx, dy):
            du, dv = (X + 0.5 + dx - bx), (Yb + 0.5 + dy - by)
            if t["turn"]:
                du, dv = dv, du
            s = np.interp(u0 + du / dens, Urow, S)
            th = -np.pi + (v0 + dv / dens) / dV * (2 * np.pi / nth)
            return s, th
        s, th = at(0, 0)
        ft = features(f, s, th, seed=11 * k)
        tb_, tp_ = tones[k]["back"], tones[k]["palm"]
        hb_, hp_ = hand_tone[m["hand"]]["back"], hand_tone[m["hand"]]["palm"]
        far = sstep(0.0, 0.6 * f.L1, s)[..., None]     # (by the base its own skin there, further out the hand's)
        cb = tb_ * (1 - far) + hb_ * far
        cp = tp_ * (1 - far) + hp_ * far
        c = np.cos(th)[..., None]
        base = cp + (cb - cp) * sstep(-0.45, 0.45, c)
        col = base * (1 + ft["tone"][..., None])
        # (the hand's mottle runs on along the first phalanx and fades out toward its joint: no line where the old
        # picture stops)
        mot = (0.65 * (noise2(s / (1.0 * f.rm) + 3.3, (th + np.pi) / (2 * np.pi) * 5, 11 * k + 21, 5) - 0.5) * 2
               + 0.35 * (noise2(s / (0.4 * f.rm) + 9.1, (th + np.pi) / (2 * np.pi) * 12, 11 * k + 22, 12) - 0.5) * 2)
        col = col + pc * (MOTTLE * sig * mot * (1 - sstep(0.15 * f.L1, 1.15 * f.L1, s)))[..., None]
        col = col + amp * (0.9 * ft["grain"] + 0.7 * ft["grain2"])[..., None] * (1 - ft["nail"][..., None])
        col = col * (1 - 0.13 * ft["line"][..., None])
        # the nail: the skin's own colour, paler and less saturated; lighter toward its free edge, a faint half moon
        lumc = (base @ np.array([0.3, 0.59, 0.11]))[..., None]
        plate = (0.8 * base + 0.2 * lumc) * np.array([1.07, 1.05, 1.2]) + 5      # (paler and pinker than the skin)
        plate = plate * (1 + 0.08 * ft["edge"][..., None] + 0.03 * ft["lun"][..., None])
        col = col * (1 - ft["nail"][..., None]) + plate * ft["nail"][..., None]
        col = col * (1 - 0.16 * ft["fold"][..., None])
        # by its root the finger takes the colour of the hand's skin it comes out of (that skin's own light and dark
        # patches run on into it and fade a third of a phalanx out) - no line where the new surface starts
        root = (s < 0.6 * f.L1) & (old_tree is not None)
        wroot, loc_mr = np.zeros(s.shape), None
        if root.any():
            Pr = f.surf(s[root], th[root])
            dd_, ii_ = old_tree.query(Pr, k=24)
            wk = np.exp(-2 * (dd_ / np.maximum(dd_[:, -1:], 1e-9)) ** 2)
            loc = (old_col[ii_] * wk[..., None]).sum(1) / wk.sum(1, keepdims=True)
            # (the hand's skin as it is by the root, but no lighter or darker than the finger's own tone by an eighth:
            # a generator's texture has light baked into it - a white patch by a knuckle ran on along the whole root)
            ref = col[root] / np.maximum(1 - 0.13 * ft["line"][root][:, None], 1e-6)
            loc = np.clip(loc, ref * 0.88, ref * 1.12)
            wr = np.exp(-(dd_[:, 0] / (0.45 * f.R[0])) ** 2) * (1 - sstep(0.15 * f.L1, 0.45 * f.L1, s[root]))
            wroot[root] = wr
            col[root] = col[root] * (1 - wr[:, None]) + loc * (1 - 0.13 * ft["line"][root][:, None]) * wr[:, None]
            if old_mr is not None:
                loc_mr = (old_mr[ii_] * wk[..., None]).sum(1) / wk.sum(1, keepdims=True)
        Yi = H - 1 - Yb
        img[Yi, X] = col
        if mr is not None and mr_med is not None:
            rgh = mr_med[1] * (1 - 0.28 * ft["nail"]) * (1 + 0.06 * ft["line"])
            if loc_mr is not None:
                rgh[root] = rgh[root] * (1 - wroot[root]) + loc_mr[:, 1] * wroot[root]
            mr[Yi, X, 0] = mr_med[0]
            mr[Yi, X, 1] = np.clip(rgh, 0, 255)
            mr[Yi, X, 2] = mr_med[2]
        if nm is not None:
            # the relief as tangent-space normals: its slope along the picture's right and up, per texel on the surface
            hx = (features(f, *at(1, 0), seed=11 * k)["h"] - features(f, *at(-1, 0), seed=11 * k)["h"]) / 2 * dens
            hy = (features(f, *at(0, 1), seed=11 * k)["h"] - features(f, *at(0, -1), seed=11 * k)["h"]) / 2 * dens
            n3 = np.stack([-hx, -hy, np.ones_like(hx)], -1)
            n3 /= np.linalg.norm(n3, axis=-1, keepdims=True)
            nm[Yi, X] = (n3 * 0.5 + 0.5) * 255
        done += 1
    # the other side of the seam: the hand's own skin within FEATHER radii of a finger's root is calmed toward its
    # tone, the nearer the more - its mottle, its relief in the normal map and its roughness fade toward the clean
    # finger as the finger's fade toward the hand
    feather = 0
    if old_tree is not None:
        from scipy.ndimage import binary_dilation, distance_transform_edt
        oi = np.nonzero(old)[0]
        op, on_ = Tx["pos"][oi], Tx["nrm"][oi]
        best, tone_t = np.full(len(oi), np.inf), np.zeros((len(oi), 3), np.float32)
        for k, f in enumerate(fingers):
            Sg = np.linspace(-0.4 * f.R[0], 0.5 * f.L1, 10)
            Pg = f.surf(Sg[:, None], f.thetas()[None, :]).reshape(-1, 3)
            dk = cKDTree(Pg).query(op)[0]
            _, _, u_, _ = (x[0] for x in f.axis(np.array([0.0])))
            side = sstep(-0.3, 0.3, on_ @ u_)[:, None]
            tk = tones[k]["palm"] + (tones[k]["back"] - tones[k]["palm"]) * side
            dk = dk / (FEATHER * float(f.R[0]))       # (in this finger's own reach)
            m = dk < best
            best[m], tone_t[m] = dk[m], tk[m]
        wf = FEATHER_K * (1 - sstep(0.1, 1.0, best))
        on = wf > 0.003
        if on.any():
            ti = Tx["idx"][oi[on]]
            ty, tx = np.divmod(ti, W)
            w3 = wf[on, None]
            img[ty, tx] = img[ty, tx] + w3 * (tone_t[on] - img[ty, tx])
            if mr is not None and mr_med is not None:
                mr[ty, tx, 1] = mr[ty, tx, 1] + wf[on] * (mr_med[1] - mr[ty, tx, 1])
            if nm is not None:
                nm[ty, tx] = nm[ty, tx] + 0.8 * w3 * (np.array([128, 128, 255], np.float32) - nm[ty, tx])
            # (round the changed texels: the same colours two pixels out where nothing lies - mip levels)
            mask = np.zeros(H * W, bool)
            mask[ti] = True
            mask = mask.reshape(H, W)
            cover = np.zeros(H * W, bool)
            cover[Tx["idx"]] = True
            ring = binary_dilation(mask, iterations=2) & ~cover.reshape(H, W)
            if ring.any():
                _, (iy, ix) = distance_transform_edt(~mask, return_indices=True)
                for im_ in (img, mr, nm):
                    if im_ is not None:
                        im_[ring] = im_[iy[ring], ix[ring]]
            feather = int(on.sum())
    images = {M["base_img"]: Image.fromarray(img.clip(0, 255).astype(np.uint8))}
    if mr is not None and M.get("mr_img") is not None and M["mr_img"] != M["base_img"]:
        images[M["mr_img"]] = Image.fromarray(mr.clip(0, 255).astype(np.uint8))
    if nm is not None:
        images[ni] = Image.fromarray(nm.clip(0, 255).astype(np.uint8))
    save_images(glb, out, images)
    return {"tiles": done, "grain": round(amp, 2), "mottle": round(sig, 2), "feathered_texels": feather,
            "tones": [[int(x) for x in t["back"]] for t in tones]}
