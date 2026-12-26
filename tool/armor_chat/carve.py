"""The ready model carved by the drawing: the lines of the drawing laid on its surface, every facet between them evened,
the gaps cut in. Nothing is guessed about which plate is where - the drawing's own cells (cells.py) say it.

    python carve.py <talk's folder> <drawn_n>    (its own process: half a minute of work)
    make(folder, refs, symmetric, out) -> drawn.npz   v, f: a dense mesh in view units; views, w: for every vertex how much of
                                                 its colour comes from each view, how sure that is, the colour (3) and the
                                                 shine (3) it has where it is not
                                     paint_<view>.png, metal_<view>.png   the drawing with its light evened, how it shines

In every view the drawing shows: the lines between the cells become straight sides and smooth arcs; the depth under each
cell is evened like a bent sheet that may turn only at a line; a dark line is a groove, a darker neighbour behind a dark
line lies lower. Every place of the surface follows the view that looks at it most squarely."""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from scipy import ndimage as nd
from scipy import sparse as sp
from scipy.sparse.linalg import splu
from scipy.spatial import cKDTree
from PIL import Image

import cells
import pics

K = cells.K
VIEWS = {"front": ((0, -1, 0), (1, 0, 0), (0, 0, 1)), "back": ((0, 1, 0), (-1, 0, 0), (0, 0, 1)), "left": ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
         "right": ((-1, 0, 0), (0, -1, 0), (0, 0, 1)), "top": ((0, 0, 1), (1, 0, 0), (0, 1, 0))}   # towards the eye, right, up
G = 4.0      # (units between the nodes the depth is evened on)
RIM = 3.4    # (half a groove's width)
GROOVE = 7.0
SLOT = 18.0  # (a dark band narrower than this is an opening, not a plate)
SHARP = 20   # (how sharply one view hands over to the next)


# ------------------------------------------------------------------ the drawing's lines
def _smooth_run(q, eps):
    """a traced run between two corners: straight when it nearly is, else evened into an arc; its ends stay"""
    u = q[-1] - q[0]
    ln = np.linalg.norm(u)
    if ln < 1e-6 or len(q) < 4:
        return q[[0, -1]] if len(q) > 1 else q
    off = np.abs(u[0] * (q[:, 1] - q[0, 1]) - u[1] * (q[:, 0] - q[0, 0])) / ln
    if off.max() < eps:
        return q[[0, -1]]
    s = min(14.0, len(q) / 6)
    ends = np.linspace(q[0], q[-1], len(q))
    d = q - ends
    # (odd at both ends: a smoothing that leaves them where they are)
    m = np.vstack([-d[:0:-1], d, -d[-2::-1]])
    r = ends + nd.gaussian_filter1d(m, s, axis=0)[len(d) - 1:2 * len(d) - 1]
    return r[np.unique(np.linspace(0, len(r) - 1, max(3, len(r) // 6)).astype(int))]


def lines(w, eps=2.2 * K, corner=30):
    """the borders of the cells as chains from junction to junction -> [(i, j, points in pixels)]"""
    p = np.pad(w, 1)
    link, pair = {}, {}

    def add(a, b, i, j):
        link.setdefault(a, []).append(b)
        link.setdefault(b, []).append(a)
        pair[a, b] = pair[b, a] = (i, j) if i < j else (j, i)

    y, x = np.nonzero(p[:, 1:] != p[:, :-1])
    for a, b, i, j in zip(y.tolist(), x.tolist(), p[y, x].tolist(), p[y, x + 1].tolist()):
        add((b, a - 1), (b, a), i, j)
    y, x = np.nonzero(p[1:] != p[:-1])
    for a, b, i, j in zip(y.tolist(), x.tolist(), p[y, x].tolist(), p[y + 1, x].tolist()):
        add((b - 1, a), (b, a), i, j)
    ends = {a for a, n in link.items() if len(n) != 2}
    done, out = set(), []

    def walk(a, b):
        run = [a, b]
        done.update(((a, b), (b, a)))
        while run[-1] not in ends and run[-1] != run[0]:
            c = next((q for q in link[run[-1]] if q != run[-2]), None)
            if c is None or (run[-1], c) in done:
                break
            done.update(((run[-1], c), (c, run[-1])))
            run.append(c)
        return run

    for a in list(ends) + list(link):
        for b in link[a]:
            if (a, b) not in done:
                r = walk(a, b)
                q = np.array(r, float)
                if len(q) < 4:
                    out.append((*pair[r[0], r[1]], q[[0, -1]]))
                    continue
                c = cv2.approxPolyDP(q.astype(np.float32)[:, None], 3.0 * K, False)[:, 0]
                at = [0]
                for m in range(1, len(c) - 1):
                    if abs(cells._turn(c[m - 1], c[m], c[m + 1])) > corner:
                        at.append(int(((q - c[m]) ** 2).sum(1).argmin()))
                at = sorted({*at, len(q) - 1})
                pts = np.vstack([_smooth_run(q[i:j + 1], eps)[:-1] for i, j in zip(at, at[1:])] + [q[-1:]])
                out.append((*pair[r[0], r[1]], pts))
    return out


def even_labels(w, chains):
    """the cells drawn again inside their straightened lines"""
    wall = np.zeros(w.shape, np.uint8)
    for _, _, q in chains:
        cv2.polylines(wall, [np.round(q * 8).astype(np.int32)[:, None]], False, 1, 2, cv2.LINE_8, 3)
    keep = np.where((wall == 0) & (nd.distance_transform_edt(nd.minimum_filter(w, 3) == nd.maximum_filter(w, 3)) > 3.2 * K), w, 0)
    from skimage.segmentation import watershed
    solid = nd.binary_fill_holes((w > 0) | (wall > 0))
    r = watershed(wall, keep, mask=solid & ((wall == 0) | (w > 0)))
    return np.where(r > 0, r, w)


# ------------------------------------------------------------------ one view's relief
def depth_map(v, f, view, n):
    """the nearest surface under an n x n grid over the view (-inf: nothing)"""
    d, r, u = (np.array(q, float) for q in VIEWS[view])
    p = np.stack([(500 + v @ r) / 1000 * n, (500 - v @ u) / 1000 * n], 1)
    z = v @ d
    out = np.full((n, n), -np.inf)
    t = p[f]
    lo, hi = np.floor(t.min(1) - 0.5).astype(int).clip(0, n - 1), np.ceil(t.max(1) + 0.5).astype(int).clip(0, n)
    a, b, c = t[:, 0], t[:, 1], t[:, 2]
    det = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
    m = np.maximum(hi - lo, 0)
    m = m[:, 0] * m[:, 1]
    ids = np.nonzero((np.abs(det) > 1e-9) & (m > 0))[0]
    # (every triangle's own box of nodes, a couple of million nodes at a time)
    for part_ in np.split(ids, np.nonzero(np.diff(np.cumsum(m[ids]) // 2_000_000))[0] + 1):
        if not len(part_):
            continue
        k = np.repeat(part_, m[part_])
        at = np.arange(len(k)) - np.repeat(np.cumsum(m[part_]) - m[part_], m[part_])
        wide = (hi - lo)[k, 0]
        x, y = lo[k, 0] + at % wide, lo[k, 1] + at // wide
        px, py = x + 0.5 - a[k, 0], y + 0.5 - a[k, 1]
        l1 = (px * (c[k, 1] - a[k, 1]) - (c[k, 0] - a[k, 0]) * py) / det[k]
        l2 = ((b[k, 0] - a[k, 0]) * py - px * (b[k, 1] - a[k, 1])) / det[k]
        e = (l1 >= -1e-6) & (l2 >= -1e-6) & (l1 + l2 <= 1 + 1e-6)
        k, l1, l2 = k[e], l1[e], l2[e]
        np.maximum.at(out, (y[e], x[e]), z[f[k, 0]] * (1 - l1 - l2) + z[f[k, 1]] * l1 + z[f[k, 2]] * l2)
    return out


def even(z0, lab, gaps, stiff=26.0, meet=1.0):
    """the depth on the grid evened inside every cell; at a fold the two sides meet, at a gap they need not"""
    n = len(z0)
    ok = np.isfinite(z0) & (lab > 0)
    at = np.full((n, n), -1)
    at[ok] = np.arange(ok.sum())
    N = int(ok.sum())
    rows, vals, cols, k = [], [], [], 0

    def put(idx, co):
        nonlocal k
        m = len(idx[0])
        rows.append(np.tile(np.arange(k, k + m), len(idx)))
        cols.append(np.concatenate(idx))
        vals.append(np.concatenate([np.broadcast_to(c, m) for c in co]))
        k += m

    s = (stiff / G) ** 2
    for ax in (0, 1):
        a, l = (at, lab) if ax else (at.T, lab.T)
        p, q, r = a[:, :-2], a[:, 1:-1], a[:, 2:]
        same = (l[:, :-2] == l[:, 1:-1]) & (l[:, 1:-1] == l[:, 2:]) & (np.minimum(np.minimum(p, q), r) >= 0)
        put((p[same], q[same], r[same]), (s, -2 * s, s))
        p, q, r, t = a[:, :-3], a[:, 1:-2], a[:, 2:-1], a[:, 3:]
        b = (l[:, :-3] == l[:, 1:-2]) & (l[:, 2:-1] == l[:, 3:]) & (l[:, 1:-2] != l[:, 2:-1]) & (np.minimum(np.minimum(p, q), np.minimum(r, t)) >= 0)
        i, j = l[:, 1:-2][b], l[:, 2:-1][b]
        soft = np.array([gaps.get((min(x, y), max(x, y)), 0.0) for x, y in zip(i.tolist(), j.tolist())])   # (0 a fold .. 1 a gap)
        c = 3.0 * meet * (1 - soft) + 0.1
        put((p[b], q[b], r[b], t[b]), (-0.5 * c, 1.5 * c, -1.5 * c, 0.5 * c))
    a = at[:-1, :-1], at[:-1, 1:], at[1:, :-1], at[1:, 1:]
    l = lab[:-1, :-1]
    same = (l == lab[:-1, 1:]) & (l == lab[1:, :-1]) & (l == lab[1:, 1:]) & (np.minimum(np.minimum(a[0], a[1]), np.minimum(a[2], a[3])) >= 0)
    put([q[same] for q in a], (1.4 * s, -1.4 * s, -1.4 * s, 1.4 * s))
    B = sp.csr_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), (k, N))
    BtB = B.T @ B
    y = z0[ok]
    # (the generator's own steps seldom run where the drawn line does: near a line its depth says little)
    p = np.pad(lab, 1)
    rim = nd.distance_transform_edt((nd.minimum_filter(p, 3) == p) & (nd.maximum_filter(p, 3) == p))[1:-1, 1:-1][ok]
    w0 = np.clip(rim * G / 16, 0.06, 1)
    w, x = w0, y
    for _ in range(3):
        x = splu((BtB + sp.diags(w)).tocsc(), permc_spec="COLAMD").solve(w * y)
        w = w0 / (1 + ((y - x) / 9) ** 2)
    out = np.full((n, n), np.nan)
    out[ok] = x
    return out


class View:
    def __init__(self, folder, ref, view, v, f, body, symmetric=False, out=None, own=None, hole=None):
        self.d, self.r, self.u = (np.array(q, float) for q in VIEWS[view])
        self.hole = np.zeros((200, 200), bool) if hole is None else hole
        z = cells.load(folder, view)
        chains = lines(z["w"])
        self.w = w = even_labels(z["w"], chains)
        rgb, solid = cells._picture(Path(folder) / ref)
        y = np.where(solid, rgb @ [0.299, 0.587, 0.114], 0.0)
        self.near = depth_map(*body, view, 500)
        # what each line is: how dark it is against its sides
        self.gaps, runs, by = {}, [], {}
        for i, j, q in chains:
            if i > 0:
                by.setdefault((i, j), []).append(q)
        size = np.bincount(w.ravel(), minlength=int(z["w"].max()) + 1)
        at = nd.find_objects(w, max_label=len(size) - 1)
        mid = np.array([[20.0] * 3] + [np.median(rgb[s][w[s] == i], 0) if s else [20.0] * 3 for i, s in enumerate(at, 1)])
        lit = mid @ [0.299, 0.587, 0.114]
        # (what glows lies behind its frame like a dark opening)
        glow = (np.ptp(mid, 1) > 90) & (mid.max(1) > 150)
        # (steel is grey; whether something coloured is metal the piece itself says)
        metal = np.full(len(size), 0.45)
        if own is not None:
            seen = (own[1] @ self.d > 0.4) & self.sees(own[0], 14)
            x = np.clip((self.flat(own[0][seen]) * K).astype(int), 0, cells.S - 1)
            c, m = w[x[:, 1], x[:, 0]], own[3][seen]
            n = np.bincount(c, minlength=len(size))
            metal = np.where(n > 20, np.bincount(c, m, len(size)) / np.maximum(n, 1), metal)
        # (horn, leather and cloth are no plates: they keep the piece's own roundness, only the drawn lines and colours come)
        soft = (metal < 0.25) & ~glow & (np.ptp(mid, 1) / (mid.max(1) + 12) >= 0.16)
        soft[0] = False
        self.soft = soft
        self.paint(out or folder, view, rgb, solid, mid, lit, glow, metal)
        lit = np.where(glow, 8.0, lit)
        # (a narrow band much darker than what is beside it is a slot: its border is no darker than the band itself)
        flat = nd.distance_transform_edt(nd.minimum_filter(w, 3) == nd.maximum_filter(w, 3))
        thin = 2 * nd.maximum(flat, w, np.arange(len(size))) / K < SLOT
        dusk = 0.45 * float(np.median(np.repeat(lit[1:], size[1:len(lit)] // 100))) if size[1:].sum() > 1000 else 0.0
        slot = lambda i, j: not glow[min((i, j), key=lit.__getitem__)] and thin[min((i, j), key=lit.__getitem__)] and min(lit[i], lit[j]) < min(dusk, 0.5 * max(lit[i], lit[j]) - 3)
        for (i, j), qs in by.items():
            pts = np.vstack([dense(q, 1.0) for q in qs])
            if len(pts) < 12 * K:
                self.gaps[i, j] = 0.4
                continue
            if slot(i, j):
                self.gaps[i, j] = 1.0
                runs += [(q, 0.0, i, j) for q in qs]
                continue
            dark = cells.dip(y, pts, w == i, w == j)
            self.gaps[i, j] = float(np.clip((0.86 - dark) / 0.24, 0, 1))
            runs += [(q, self.gaps[i, j], i, j) for q in qs]
        self.runs = runs
        # (just past the silhouette the nearest cell goes on)
        i = nd.distance_transform_edt(w == 0, return_distances=False, return_indices=True)
        self.wide = w[tuple(i)]
        # which cells lie lower: behind a dark line, darker than the neighbour
        m = len(size)
        A, b = [np.eye(m) * 0.15], [np.zeros(m)]
        for (i, j), g in self.gaps.items():
            ln = sum(len(dense(q, 1.0)) for q in by[i, j]) / 100
            e = np.zeros(m)
            e[i], e[j] = 1, -1
            step = np.clip(np.log((lit[i] + 6) / (lit[j] + 6)) / 0.9, -1, 1) * 8 * g
            c = np.sqrt(ln) * (1.6 if g < 0.3 else 1.0)
            A.append((e * c)[None])
            b.append([step * c])
        self.level = np.where(soft, 0.0, np.clip(np.linalg.lstsq(np.vstack(A), np.concatenate(b), rcond=None)[0], -9, 7))
        # the depth, evened
        g = round(1000 / G)
        c = ((np.arange(g) + 0.5) / g * cells.S).astype(int)
        lab = w[np.ix_(c, c)]
        z0 = depth_map(v, f, view, g)
        if symmetric and self.r[0]:   # (only one half is drawn in cells: the sheets that cross the middle are evened whole)
            own = lab
            lab = np.where(lab > 0, lab, lab[:, ::-1])
            z0 = np.where(np.isfinite(z0) & np.isfinite(z0[:, ::-1]), (z0 + z0[:, ::-1]) / 2, np.maximum(z0, z0[:, ::-1]))
            z = even(z0, lab, self.gaps)
            lab = np.where(nd.binary_dilation(own > 0, iterations=5), lab, 0)
        else:
            z = even(z0, lab, self.gaps)
        # (a sheet goes where the piece has something near, no farther: a horn's rings are not planes)
        there = np.isfinite(z0)
        lo = nd.minimum_filter(np.where(there, z0, np.inf), 9) - 6
        hi = nd.maximum_filter(np.where(there, z0, -np.inf), 9) + 6
        z = np.where(np.isfinite(z) & (lo <= hi), np.clip(np.nan_to_num(z), lo, hi), z)
        z = self.close(z, z0, lab, g)
        self.g, self.lab, self.sheets, self.z0 = g, lab, z, z0
        if runs:
            pts = [dense(q / K, 0.8) for q, *_ in runs]
            self.on = np.vstack(pts)
            m = [len(p) for p in pts]
            self.deep = np.repeat([(h * 0.35 if soft[i] and soft[j] else h) if len(p) > 18 else 0.0 for p, (_, h, i, j) in zip(pts, runs)], m)
            self.pair = np.repeat([(i, j) for *_, i, j in runs], m, axis=0)
            self.tree = cKDTree(self.on)
        self.lay(np.zeros(len(soft), bool))

    def close(self, z, z0, lab, g, most=9.0):
        """a sheet that does not fit its cell (a strip that runs over a crown and down behind it) keeps to the piece there"""
        there = np.isfinite(z0) & np.isfinite(z) & (lab > 0)
        low = gently(z0, there, 6)
        gy, gx = np.gradient(np.where(there, low, np.nan), 1000 / g)
        off = (np.where(there, z, 0) - low) / np.sqrt(1 + np.nan_to_num(gx) ** 2 + np.nan_to_num(gy) ** 2)
        n = int(lab.max()) + 1
        count = np.bincount(lab[there], minlength=n)
        bad = np.bincount(lab[there], np.abs(off[there]) > most, n) / np.maximum(count, 1)
        self.misfit = np.clip((bad - 0.04) / 0.08, 0, 1)
        t = self.misfit[lab] * there
        return np.where(there, low + (z - low) * (1 - t) + np.clip(np.where(there, z - low, 0), -4, 4) * t, z)

    def lay(self, own):
        """every cell's own sheet carried a little past its rim. own: the cells that keep the piece's own pattern"""
        self.own, lab, g = own, self.lab, self.g
        there = np.isfinite(self.z0)
        z = self.sheets
        for k, times in ((self.soft[lab] & ~own[lab] & there, 8), (own[lab] & there, 2)):
            if k.any():
                z = np.where(k, gently(self.z0, k, times), z)
        self.z, self.sheet = z, {}
        for i, s in enumerate(nd.find_objects(lab), 1):
            if s is None:
                continue
            s = tuple(slice(max(0, q.start - 4), min(g, q.stop + 4)) for q in s)
            k = (self.soft[lab[s]] & there[s] if self.soft[i] else lab[s] == i) & np.isfinite(z[s])
            if not k.any():
                continue
            q = z[s][k]
            self.sheet[i] = s, np.clip(carry(z[s], k), q.min() - 8, q.max() + 8)
        if self.runs:
            self.deep = np.where(own[self.pair].all(1), 0.0, self.deep)

    def paint(self, folder, view, rgb, solid, mid, lit, glow, metal):
        """the drawing as a paint: its light and shadow evened between the cells, its lines and scratches kept"""
        n, w = len(mid), self.w
        hue = np.ptp(mid, 1) / (mid.max(1) + 12)
        size = np.bincount(w.ravel(), minlength=n)[:n].astype(float)
        steel = (hue < 0.16) & ~glow & (size > 0)
        steel[0] = False
        usual = float(np.average(np.log(lit[steel] + 6), weights=size[steel])) if steel.any() else np.log(60.0)
        usual = max(usual, np.log(92.0))
        own = np.log(lit + 6)
        # (a lit and a shaded facet are one metal; a black floor stays dark)
        even_ = np.where(steel, np.clip((usual - own) * np.where(own < usual - 1.1, 0.35, 0.7), -0.7, 0.9), 0.0)
        gain = even_[w]
        inside = nd.binary_erosion(solid & (w > 0), iterations=4)
        gain = nd.gaussian_filter(np.where(w > 0, gain, 0), 2.0) / np.maximum(nd.gaussian_filter((w > 0).astype(float), 2.0), 1e-3)
        a = np.clip(rgb * np.exp(gain)[..., None], 0, 255)
        shine = np.where(glow, 0.0, np.where(steel, 0.75, np.clip(metal, 0, 0.75)))[w]
        rough = np.where(glow, 0.45, np.where((own < usual - 1.1) | ~steel & (metal < 0.3), 0.6, 0.42))[w]
        m = np.stack([np.ones_like(shine), rough, shine], -1) * 255
        near = nd.distance_transform_edt(~inside, return_distances=False, return_indices=True)
        a = a[tuple(near)]
        y = np.log(a.mean(-1) + 6)
        self.fine = y - nd.gaussian_filter(y, 30)   # (its pattern without its light)
        Image.fromarray(a.astype(np.uint8)).save(Path(folder) / f"paint_{view}.png")
        Image.fromarray(m[tuple(near)].astype(np.uint8)).save(Path(folder) / f"metal_{view}.png")

    def flat(self, p):
        return np.stack([500 + p @ self.r, 500 - p @ self.u], 1)

    def into(self, p):
        """the points this view would show through an opening of the piece"""
        i = np.clip((self.flat(p) / 1000 * len(self.hole)).astype(int), 0, len(self.hole) - 1)
        return self.hole[i[:, 1], i[:, 0]]

    def label(self, x):
        i = np.clip((x * K).astype(int), 0, cells.S - 1)
        return self.wide[i[:, 1], i[:, 0]]

    def height(self, x, lab):
        z = np.full(len(x), np.nan)
        for c in np.unique(lab):
            if c in self.sheet:
                m = lab == c
                (sy, sx), a = self.sheet[c]
                g = x[m] / 1000 * self.g - 0.5 - [sx.start, sy.start]
                z[m] = nd.map_coordinates(a, [g[:, 1], g[:, 0]], order=1, mode="nearest") + self.level[c]
        return z

    def look(self, x, on=None):
        """picture points -> the surface as this view would have it (nan: the view knows nothing there).
        on: the nearest line's point for the points that lie on a line, else -1"""
        far, k = self.tree.query(x, distance_upper_bound=RIM)
        near = np.isfinite(far)
        z = self.height(x, self.label(x))
        g = np.zeros(len(x))
        g[near] = self.deep[k[near]] * (1 - far[near] / RIM)
        if on is not None and (on >= 0).any():
            m = on >= 0
            i, j = self.pair[on[m]].T
            a, b = self.height(x[m], i), self.height(x[m], j)
            a, b = np.where(np.isnan(a), b, a), np.where(np.isnan(b), a, b)
            h = self.deep[on[m]]
            z[m] = np.minimum(a, b) * h + (a + b) / 2 * (1 - h)
            g[m] = h
        z = z - GROOVE * g
        return (x[:, :1] - 500) * self.r + (500 - x[:, 1:]) * self.u + np.nan_to_num(z)[:, None] * self.d, np.isfinite(z)

    def sees(self, p, deep=26):
        x = np.stack([500 + p @ self.r, 500 - p @ self.u], 1)
        n = len(self.near)
        i = np.clip((x / 1000 * n).astype(int), 1, n - 2)
        top = np.max([self.near[i[:, 1] + a, i[:, 0] + b] for a in (-1, 0, 1) for b in (-1, 0, 1)], 0)
        return (top - p @ self.d < deep) & ~self.into(p)


def gently(z, k, times=8, step=10.0):
    """a depth smoothed where k holds, never across a step"""
    z = np.where(k, z, 0.0)
    for _ in range(times):
        num, den = z.copy(), np.ones_like(z)
        for sh, ax in ((1, 0), (-1, 0), (1, 1), (-1, 1)):
            a = np.roll(z, sh, ax)
            m = k & np.roll(k, sh, ax) & (np.abs(a - z) < step)
            num, den = num + a * m, den + m
        z = np.where(k, num / den, 0.0)
    return z


def dense(q, step):
    q = np.asarray(q, float)
    out = [q[:1]]
    for a, b in zip(q, q[1:]):
        m = max(1, int(np.ceil(np.linalg.norm(b - a) / step)))
        out.append(a + (b - a) * (np.arange(1, m + 1) / m)[:, None])
    return np.vstack(out)


def carry(z, k):
    """a sheet known where k holds, carried on straight past its rim"""
    z = np.where(k, z, 0.0)
    k = k.copy()
    for _ in range(4):
        num, den = np.zeros_like(z), np.zeros_like(z)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            a, ka = np.roll(z, (dy, dx), (0, 1)), np.roll(k, (dy, dx), (0, 1))
            b, kb = np.roll(z, (2 * dy, 2 * dx), (0, 1)), np.roll(k, (2 * dy, 2 * dx), (0, 1))
            both = ka & kb
            num += np.where(both, 2 * a - b, np.where(ka, a, 0)) * np.where(both, 1.0, 0.3) * ka
            den += np.where(both, 1.0, 0.3) * ka
        new = ~k & (den > 0)
        z[new] = num[new] / den[new]
        k |= new
    if not k.all():
        i = nd.distance_transform_edt(~k, return_distances=False, return_indices=True)
        z = z[tuple(i)]
    return z


def fits(far, reach):
    """1 .. 0: what a view shows much farther off than the piece may move is something else (a rim over the wall below it)"""
    return np.clip((1.3 * reach - np.abs(far)) / (0.4 * reach), 0, 1)


def torn(move, a, most, times=10):
    """places that would go quite elsewhere than what is round them; the moves without their spikes"""
    low = move
    for _ in range(times):
        low = a @ low
    far = np.linalg.norm(move - low, axis=1)
    return far > most, low + (move - low) * np.minimum(1, 0.65 * most / np.maximum(far, 1e-9))[:, None]


# ------------------------------------------------------------------ the mesh
def weld(v, f, tol=1e-3):
    _, first, ids = np.unique(np.round(v / tol).astype(np.int64), axis=0, return_index=True, return_inverse=True)
    f = ids.ravel()[f]
    f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 2] != f[:, 0])]
    return v[first], f


def sides(f):
    """the mesh's edges -> [m, 2], the number of each triangle's three"""
    e = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1)
    key = e[:, 0].astype(np.int64) * (int(f.max()) + 1) + e[:, 1]
    _, first, inv = np.unique(key, return_index=True, return_inverse=True)
    return e[first], inv.ravel().reshape(3, -1).T


def part(f, inv, new):
    """triangles divided at the edges that got a new point (new: its number, -1 none)"""
    m = new[inv]
    k = (m >= 0).sum(1)
    t, q = f[k == 3], m[k == 3]
    out = [f[k == 0]] + [np.stack(x, 1) for x in ((t[:, 0], q[:, 0], q[:, 2]), (q[:, 0], t[:, 1], q[:, 1]), (q[:, 2], q[:, 1], t[:, 2]), (q[:, 0], q[:, 1], q[:, 2]))]
    for s in range(3):
        a, b, c = f[:, s], f[:, (s + 1) % 3], f[:, (s + 2) % 3]
        p, n = m[:, s], m[:, (s + 1) % 3]
        r = (k == 1) & (p >= 0)
        out += [np.stack([a[r], p[r], c[r]], 1), np.stack([p[r], b[r], c[r]], 1)]
        r = (k == 2) & (p >= 0) & (n >= 0)
        out += [np.stack([p[r], b[r], n[r]], 1), np.stack([a[r], p[r], n[r]], 1), np.stack([a[r], n[r], c[r]], 1)]
    return np.vstack(out)


def split(v, f, want):
    """edges longer than want(their middle) halved until none is left"""
    for _ in range(9):
        u, inv = sides(f)
        ln = np.linalg.norm(v[u[:, 0]] - v[u[:, 1]], axis=1)
        mid = (v[u[:, 0]] + v[u[:, 1]]) / 2
        cut = np.zeros(len(u), bool)
        r = ln > 5
        cut[r] = ln[r] > want(mid[r])
        if not cut.any() or len(f) > 400000:
            break
        # (the longest side of a triangle goes first: no needles)
        top = inv[np.arange(len(f)), ln[inv].argmax(1)]
        for _ in range(12):
            more = cut[inv].any(1) & ~cut[top]
            if not more.any():
                break
            cut[top[more]] = True
        new = np.full(len(u), -1)
        new[cut] = len(v) + np.arange(cut.sum())
        v, f = np.vstack([v, mid[cut]]), part(f, inv, new)
    return v, f


def own_half(v, f):
    """the half with x >= 0, cut exactly along the middle"""
    v = v.copy()
    v[np.abs(v[:, 0]) < 0.6, 0] = 0
    u, inv = sides(f)
    a, b = v[u[:, 0], 0], v[u[:, 1], 0]
    cut = a * b < 0
    new = np.full(len(u), -1)
    new[cut] = len(v) + np.arange(cut.sum())
    t = (a / np.where(cut, a - b, 1))[cut, None]
    p = v[u[cut, 0]] * (1 - t) + v[u[cut, 1]] * t
    p[:, 0] = 0
    v, f = np.vstack([v, p]), part(f, inv, new)
    f = f[(v[f, 0] >= 0).all(1) & (v[f, 0] > 0).any(1)]
    used = np.unique(f)
    at = np.zeros(len(v), np.int64)
    at[used] = np.arange(len(used))
    return v[used], at[f]


def around(v, f):
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    a = sp.coo_matrix((np.ones(2 * len(e)), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), (len(v), len(v))).tocsr()
    a.data[:] = 1
    return sp.diags(1 / np.maximum(np.asarray(a.sum(1)).ravel(), 1)) @ a


def normals(v, f):
    n = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    out = np.zeros_like(v)
    for i in range(3):
        np.add.at(out, f[:, i], n)
    return out / (np.linalg.norm(out, axis=1, keepdims=True) + 1e-12)


def iron(v, a, loose, x0, times=12):
    """places that are loose (0 .. 1) evened with what is round them: no fringe on a step's wall. x0: the middle's points"""
    for _ in range(times):
        v = v + 0.5 * loose[:, None] * (a @ v - v)
        v[x0, 0] = 0
    return v


def taken(folder):
    """the talk's piece in view units -> v, f"""
    z = np.load(folder / "base.npz")
    v = z["v"].astype(float)
    if "units" in z.files:
        return v, z["f"].astype(np.int64)
    lo, hi = v.min(0), v.max(0)
    return ((v - (lo + hi) / 2) * (900 / (hi - lo).max()))[:, [0, 2, 1]] * [1, -1, 1], z["f"].astype(np.int64)


def same_sides(path):
    """how far a drawing (front, back, top) must be moved to lie on its own mirror image, in units: (its outline, the lines in
    its middle - a visor's ridge may be drawn a little off the outline's middle); None: its sides differ"""
    a = np.asarray(Image.open(path).convert("RGBA").resize((500, 500)), float)
    m = a[..., 3] > 127
    y = nd.gaussian_filter(a[..., :3].mean(-1) * m, 4)
    fits = {}
    for k in range(-40, 41):
        t = np.roll(m[:, ::-1], k, 1)
        fits[k] = (m & t).sum() / max((m | t).sum(), 1)
    top = max(fits.values())
    line = np.log(a[..., :3].mean(-1) + 8) * m
    line = nd.gaussian_filter(line - nd.gaussian_filter(line, 12), 1)

    def inner(k):
        x = np.arange(500)
        b = m & np.roll(m[:, ::-1], k, 1) & (np.abs(x - (499 + k) / 2) < 70)
        return np.corrcoef(line[b], np.roll(line[:, ::-1], k, 1)[b])[0, 1] if b.sum() > 2000 else 0.0

    best = top, max(k for k in fits if fits[k] == top)
    ridge = max((inner(k) - 0.004 * abs(k), k) for k in fits if fits[k] > top - 0.06)[1]
    b = nd.binary_erosion(m & np.roll(m[:, ::-1], best[1], 1), iterations=8)
    y, q = y[b], np.roll(y[:, ::-1], best[1], 1)[b]
    # (one side's own badge is a whole patch of another colour; a line drawn a little aside is not)
    c = nd.gaussian_filter(a[..., :3] * m[..., None], (3, 3, 0))
    other = (np.abs(c - np.roll(c[:, ::-1], best[1], 1)).max(-1) > 45) & b
    patch = nd.binary_opening(other, nd.generate_binary_structure(2, 1), iterations=9).sum() / max(b.sum(), 1)
    same = best[0] > 0.9 and np.corrcoef(y, q)[0, 1] > 0.7 and patch < 0.004
    return (best[1], ridge) if same else None


def middle(im, by):
    """a drawing set to its middle: the whole by its outline, only the middle of it by its ridge"""
    x = np.arange(cells.S, dtype=float)
    x += by[0] * K + (by[1] - by[0]) * K * np.exp(-((x - cells.S / 2) / (45 * K)) ** 2 / 2)
    lo = np.clip(np.floor(x).astype(int), 0, cells.S - 1)
    t, hi = (x - lo)[None, :, None], np.minimum(lo + 1, cells.S - 1)
    a = im.astype(float)
    return np.clip(a[:, lo] * (1 - t) + a[:, hi] * t, 0, 255).astype(np.uint8)


def halves(folder, refs):
    """What tells a defect from the design: the drawing is the same on both sides and the piece is not. Such a piece (worn, it
    leans a little; one corner crumpled) is carved from its evener half, the other one is its mirror image.
    -> a folder like the talk's with that half twice and the drawings set to its middle, how to go back; None: not such a piece"""
    two = [n for n in ("front", "back", "top") if n in refs]
    shift = {n: same_sides(folder / refs[n]) for n in two}
    if not two or "right" in refs or None in shift.values():
        return None
    z = np.load(folder / "hull.npz")
    v, f = z["v"].astype(float), z["f"].astype(np.int64)
    # the mirror that lays the piece on itself
    flip, move = np.diag([-1.0, 1, 1]), np.zeros(3)
    tree, p = cKDTree(v), v[::max(1, len(v) // 9000)]
    for _ in range(30):
        q = p @ flip.T + move
        d, i = tree.query(q)
        k = d <= np.quantile(d, 0.7)
        a, b = p[k], v[i[k]]
        U, _, W = np.linalg.svd((b - b.mean(0)).T @ (a - a.mean(0)))
        flip = U @ np.diag([1, 1, -np.sign(np.linalg.det(U @ W))]) @ W
        move = b.mean(0) - flip @ a.mean(0)
    off = tree.query(p @ flip.T + move)[0]
    if np.median(off) > 10 or np.quantile(off, 0.9) > 32:
        return None
    # its plane, turned and moved to x = 0
    val, vec = np.linalg.eigh((flip + flip.T) / 2)
    n = vec[:, 0] * np.sign(vec[0, 0])
    c = (p.mean(0) + flip @ p.mean(0) + move) / 2
    axis = np.cross(n, [1.0, 0, 0])
    x = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    turn, to = np.eye(3) + x + x @ x / (1 + n[0]), c * [0, 1, 1]
    # the evener half
    n, a, low = normals(v, f), around(v, f), v
    for _ in range(60):
        low = low + 0.5 * (a @ low - low)
    rough = np.linalg.norm(v - low, axis=1)
    for _ in range(90):
        rough = a @ rough
    twin = v @ flip.T + move
    i = cKDTree(np.hstack([twin, n @ flip.T * 25])).query(np.hstack([v, n * 25]))[1]
    worse = np.clip(rough / (rough[i] + 0.5) - 1.08, 0, 1) * np.clip(np.linalg.norm(twin[i] - v, axis=1), 0, 60)
    own = (v - c) @ turn.T
    side = np.array([-1.0 if worse[own[:, 0] > 0].sum() > worse[own[:, 0] < 0].sum() else 1.0, 1, 1])
    there = lambda q: ((q - c) @ turn.T + to) * side
    if side[0] < 0:
        f = f[:, ::-1]
    d = folder / "even"
    d.mkdir(exist_ok=True)
    np.savez(d / "hull.npz", v=there(v), f=f)
    look = surface(folder, False)
    if look is not None:
        q, m = there(look[0]), look[1] @ turn.T * side
        k = q[:, 0] >= 0
        both = lambda a, s=1.0: np.vstack([a[k], a[k] * s])
        np.savez(d / "look.npz", p=both(q, [-1, 1, 1]), n=both(m, [-1, 1, 1]), color=both(look[2]), metal=np.r_[look[3][k], look[3][k]])
    elif (d / "look.npz").is_file():
        (d / "look.npz").unlink()
    v, f = weld(*taken(folder))
    v, f = own_half(there(v), f[:, ::-1] if side[0] < 0 else f)
    v, f = np.vstack([v, v * [-1, 1, 1]]), np.vstack([f, f[:, ::-1] + len(v)])
    np.savez(d / "base.npz", v=v, f=f, units=1)
    for name, path in refs.items():
        im = np.asarray(Image.open(folder / path).convert("RGBA").resize((cells.S, cells.S), Image.LANCZOS))
        Image.fromarray(middle(im, shift.get(name, (0, 0)))).save(d / path)
        z = np.isfinite(depth_map(v, f, name, 1000))
        im = np.full((1000, 1000, 4), 90, np.uint8)
        im[..., 3] = z * 255
        Image.fromarray(im).save(d / f"first_view_{name}.png")
    return d, lambda q: (q - to) @ turn + c


def quarrel(views, look, symmetric):
    """horn, leather, cloth that the drawing shows from two sides: do its patterns meet where both see it (a horn's rings from
    the side and from the back)? Where they do not, the piece's own pattern stays, it runs all the way round. Marks w.own"""
    p, n = look[0], look[1]
    if symmetric:
        k = p[:, 0] > 2
        p, n = p[k], n[k]
    names, up = list(views), {}

    def root(a):
        while up.setdefault(a, a) != a:
            a = up[a]
        return a

    lab, see, tone = {}, {}, {}
    for name, w in views.items():
        x = w.flat(p)
        lab[name] = w.label(x)
        see[name] = (n @ w.d > 0.35) & w.sees(p, 14) & w.soft[lab[name]]
        x = np.clip((x * K).astype(int), 0, cells.S - 1)
        tone[name] = w.fine[x[:, 1], x[:, 0]]
        for i, j in w.gaps:
            if w.soft[i] and w.soft[j]:
                up[root((name, i))] = root((name, j))
    pairs = [(a, b, np.nonzero(see[a] & see[b])[0]) for i, a in enumerate(names) for b in names[i + 1:]]
    for a, b, k in pairs:
        q, m = np.unique(np.stack([lab[a][k], lab[b][k]]), axis=1, return_counts=True)
        for (i, j), c in zip(q.T.tolist(), m.tolist()):
            if c > 40:
                up[root((a, i))] = root((b, j))
    bad = {}
    for a, b, k in pairs:
        r = np.array([hash(root((a, i))) for i in lab[a][k].tolist()])
        for g in np.unique(r):
            j = k[r == g]
            if len(j) > 300:
                bad.setdefault(g, []).append((np.corrcoef(tone[a][j], tone[b][j])[0, 1], len(j)))
    bad = {g: sum(c * m for c, m in x) / sum(m for _, m in x) for g, x in bad.items()}
    for name, w in views.items():
        own = np.array([bool(w.soft[i]) and bad.get(hash(root((name, i))), 1.0) < 0.5 for i in range(len(w.soft))])
        if own.any():
            w.lay(own)
    return bad


def closed_above(folder):
    """does a view from above show the piece's outside (a helmet, a pauldron) and not into it (a cuirass, a greave)"""
    return hollow(folder, "top") < 0.12


RING = 16.0   # (how far round an opening its edge goes, in view units)


def inside(folder, view):
    """where a view looks into the piece - a sleeve's end, a boot's top, an armhole, a knee cop from behind - and where the piece
    is at all: two masks of 200 x 200"""
    from skimage.morphology import reconstruction
    v, f = taken(Path(folder))
    z = depth_map(v, f, view, 200)
    solid = nd.binary_fill_holes(np.isfinite(z))
    z = np.where(np.isfinite(z), z, v[:, 2].min())
    seed = np.where(nd.binary_erosion(solid, border_value=0), z.max(), z)
    return (reconstruction(seed, z, method="erosion") - z > 60) & solid, solid


def hollow(folder, view):
    """how much of a view looks into the piece"""
    hole, solid = inside(folder, view)
    return float(hole[solid].mean())


def surface(folder, bent=True, count=500000):
    """points all over the piece as it is, taken to the drawing's silhouettes: places, directions, colour (linear), metal"""
    if (folder / "look.npz").is_file():
        z = np.load(folder / "look.npz")
        return bend(folder, z["p"]) if bent else z["p"], z["n"], z["color"], z["metal"]
    z = np.load(folder / "base.npz")
    if "uv" not in z.files or not (folder / "color.png").is_file():
        return None
    v, f = taken(folder)
    if bent:
        v = bend(folder, v)
    t = v[f]
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    size = np.linalg.norm(n, axis=1)
    rng = np.random.default_rng(1)
    i = rng.choice(len(f), count, p=size / size.sum())
    b = rng.dirichlet((1, 1, 1), count)
    uv = (z["uv"].astype(float)[f[i]] * b[..., None]).sum(1) % 1
    uv[:, 1] = 1 - uv[:, 1]   # (Blender's way round)
    def read(name):
        im = np.asarray(Image.open(folder / name).convert("RGB"), float) / 255
        c = np.minimum((uv * im.shape[1::-1]).astype(int), np.array(im.shape[1::-1]) - 1)
        return im[c[:, 1], c[:, 0]]

    metal = read("metal.png")[:, 2] if (folder / "metal.png").is_file() else np.full(count, 0.45)
    return (t[i] * b[..., None]).sum(1), n[i] / (size[i, None] + 1e-12), read("color.png") ** 2.2, metal


def heights(v, f, view):
    """the piece's own relief seen from one side, whole: two units a node"""
    z = depth_map(v, f, view, 500)
    near = nd.distance_transform_edt(~np.isfinite(z), return_distances=False, return_indices=True)
    return nd.gaussian_filter(z[tuple(near)], 0.7)


def bend(folder, v):
    """points taken to the drawing's silhouettes (outline.npz, pics.follow)"""
    if not (folder / "outline.npz").is_file():
        return v
    z = np.load(folder / "outline.npz")
    total, count = np.zeros_like(v), np.zeros_like(v)
    for name in z.files:
        (d, r, u), m = (np.array(q, float) for q in VIEWS[name]), z[name].astype(float)
        n = len(m)
        x, dep = np.stack([500 + v @ r, 500 - v @ u], 1), v @ d
        t = np.clip((dep + 60) / 120, 0.02, 1)[:, None]
        x = np.clip(x / 1000 * n, 0, n - 1.001)
        i = x.astype(int)
        a = x - i
        k = sum(m[i[:, 1] + p, i[:, 0] + q] * (np.abs(1 - q - a[:, 0]) * np.abs(1 - p - a[:, 1]))[:, None] for q in (0, 1) for p in (0, 1))
        total += (k[:, :1] * r - k[:, 1:] * u) * t
        count += (np.abs(r) + np.abs(u)) * t
    return v + total / np.maximum(count, 1e-6)


def make(folder, refs, symmetric, out=None, reach=70.0):
    """-> drawn.npz and the views' paints in out; what came of it. reach: how far a place may go towards a view"""
    folder = Path(folder)
    out = Path(out or folder)
    out.mkdir(parents=True, exist_ok=True)
    z = np.load(folder / "hull.npz")
    s, g = bend(folder, z["v"].astype(float)), z["f"].astype(np.int64)
    v, f = taken(folder)
    v, f = weld(bend(folder, v), f)
    piece = v, f
    a = around(v, f)
    for _ in range(4):   # (its own small dents are not the drawing's)
        v = v + 0.5 * (a @ v - v)
    # the generator's steps (a rim, an ear's wall) run beside the drawn ones: what is carved is the piece's evened body,
    # only the depths are read off the piece itself
    a = around(s, g)
    for _ in range(14):
        s = s + 0.52 * (a @ s - s)
        s = s - 0.53 * (a @ s - s)
    own_look = surface(folder)
    # (a view that looks mostly into the piece would be laid on its inside; of the others only the opening is left out, so
    # a boot keeps its toe from above and a cuirass its shoulders. An eye's slot is no opening)
    holes = {k: inside(folder, k) for k in refs if k in VIEWS}
    refs = {k: r for k, r in refs.items() if k in holes and holes[k][0].sum() < 0.28 * holes[k][1].sum()} or refs
    for k, (hole, solid) in holes.items():
        lab, n = nd.label(hole)
        big = np.bincount(lab.ravel(), minlength=n + 1) > 0.012 * solid.sum()
        big[0] = False
        holes[k] = nd.binary_dilation(big[lab], iterations=2)
    views = {n: View(folder, refs[n], n, v, f, (s, g), symmetric, out, own_look, holes[n]) for n in refs if n in VIEWS and (folder / f"cells_{n}.npz").is_file()}
    if not views:
        raise ValueError("no drawing")
    if own_look is not None and len(views) > 1:
        quarrel(views, own_look, symmetric)
    v, f = s, g
    # which view a place belongs to: by the body's large shape. By the small one an ear's rim or an eye's corner would fall to
    # another drawing than what is round it
    big = normals(v, f)
    if symmetric:
        twin = cKDTree(v).query(v * [-1, 1, 1])[1]
        big = big + big[twin] * [-1, 1, 1]
    for _ in range(130):
        big = a @ big
    big /= np.linalg.norm(big, axis=1, keepdims=True) + 1e-12
    broad = cKDTree(v), big
    if symmetric:
        v, f = own_half(v, f)
    middle = (v[:, 0] == 0) & symmetric
    names, looks = list(views), list(views.values())

    def unseen(p):
        """1 where no drawing looks at the piece more than edge-on (a crown without a drawing from above)"""
        m = broad[1][broad[0].query(p)[1]]
        return np.clip((0.62 - np.max([np.where(w.into(p), -1, m @ w.d) for w in looks], 0)) / 0.17, 0, 1)

    def kept(p, share=None):
        """1 where the piece keeps its own pattern"""
        k = [w.own[w.label(w.flat(p))] for w in looks]
        return np.any([a & w.sees(p) for a, w in zip(k, looks)], 0) if share is None else (np.stack(k, 1) * share).sum(1)

    def rim(p):
        """1 on the edge of an opening (an armhole, a collar): every view sees it edge-on and would tear it its own way, so it
        goes with what is beside it"""
        out = np.zeros(len(p))
        for name, hole in holes.items():
            if hole.any():
                d, r, u = (np.array(q, float) for q in VIEWS[name])
                far = nd.distance_transform_edt(~hole) * 1000 / len(hole)
                x = np.stack([500 - p @ u, 500 + p @ r]) / 1000 * len(hole) - 0.5
                near = nd.map_coordinates(far, x, order=1, mode="nearest")
                top = nd.map_coordinates(nd.maximum_filter(heights(*piece, name), 9), [(500 - p @ u) / 2 - 0.5, (500 + p @ r) / 2 - 0.5], order=0, mode="nearest")
                out = np.maximum(out, np.clip((RING - near) / 6, 0, 1) * (top - p @ d < 70))
        return out

    def want(m):
        d = np.full(len(m), 99.0)
        for w in looks:
            see = w.sees(m)
            d[see] = np.minimum(d[see], w.tree.query(w.flat(m[see]), distance_upper_bound=30.0)[0])
        d = np.where(d < 7, 6.0, np.where(d < 20, 11.0, 22.0))
        return d if own_look is None else np.where(kept(m), np.minimum(d, 7.0), np.where(unseen(m) > 0.3, np.minimum(d, 9.0), d))

    def broadly(v, f):
        """the surface's directions without its small steps"""
        a, n = around(v, f), normals(v, f)
        mid = (v[:, 0] == 0) & symmetric
        n[mid, 0] = 0
        for _ in range(14):
            n = a @ n
            n[mid, 0] = 0
        return n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-12)

    def weigh(p, n):
        """how squarely each view looks at each point; 0 where it does not see it"""
        d, i = broad[0].query(p, k=4)
        m = (broad[1][i] / (d + 1)[..., None]).sum(1)
        m /= np.linalg.norm(m, axis=1, keepdims=True) + 1e-12
        # (the face is drawn from the front: the side takes over only where the front no longer shows much)
        return np.stack([np.where((n @ w.d > 0.05) & w.sees(p), (1.35 if name == "front" else 1.0) * np.clip(m @ w.d, 0, 1) * np.clip(n @ w.d * 5, 0, 1) ** 0.2, 0.0) for name, w in views.items()], 1)

    # first the body itself is laid to the evened sheets: the steps the generator left inside a plate are gone before the
    # lines are cut
    c = weigh(v, broadly(v, f))
    own, total = np.zeros_like(v), np.zeros(len(v))
    for k, w in enumerate(looks):
        x = w.flat(v)
        z = w.height(x, w.label(x)) - v @ w.d
        g = c[:, k] ** SHARP * np.isfinite(z) * fits(np.nan_to_num(z), reach)
        own += (g * np.clip(np.nan_to_num(z), -reach, reach))[:, None] * w.d
        total += g
    own /= np.maximum(total, 1e-30)[:, None]
    # (where the drawing itself has a step - under a jaw, over the eyes - the wall goes with what is above and below it)
    a, move = around(v, f), own
    m = normals(v + own, f)
    for _ in range(3):
        m = a @ m
    steep = (m * np.stack([w.d for w in looks])[c.argmax(1)]).sum(1)
    off, own = torn(own, a, 14.0)
    firm = np.clip((np.minimum(c.max(1), 1) - 0.35) / 0.3, 0, 1) * np.clip((steep - 0.3) / 0.3, 0, 1) * (total > 0) * ~off
    for _ in range(4):   # (a wall and a little on both sides of it)
        firm = np.minimum(firm, a @ firm)
    firm = firm * (1 - rim(v))
    hold = 14 * firm[:, None] ** 2
    for _ in range(80):
        move = (hold * own + a @ move) / (hold + 1)
        move[middle, 0] = 0
    v = iron(v + move, a, 1 - firm, middle)
    if symmetric:
        v[~middle, 0] = np.maximum(v[~middle, 0], 1e-3)
    body = (np.vstack([v, v * [-1, 1, 1]]), np.vstack([f, f[:, ::-1] + len(v)])) if symmetric else (v, f)
    for name, w in views.items():
        w.near = depth_map(*body, name, 500)
    v, f = split(v, f, want)
    n = broadly(v, f)
    c = weigh(v, n)
    home = np.where(c.max(1) > 0, c.argmax(1), -1)
    x, on = np.zeros((len(v), 2)), np.full(len(v), -1)
    for k, w in enumerate(looks):
        r = np.nonzero(home == k)[0]
        x[r] = w.flat(v[r])
        far, i = w.tree.query(x[r], distance_upper_bound=1.5)
        hit = np.isfinite(far)
        x[r[hit]], on[r[hit]] = w.on[i[hit]], i[hit]
    # the mesh cut exactly along the lines, then along the grooves' rims
    for level in (0.0, RIM):
        u, inv = sides(f)
        i, j = u.T
        new, pts = np.full(len(u), -1), []
        for k, w in enumerate(looks):
            r = np.nonzero((home[i] == k) & (home[j] == k))[0]
            p, q = x[i[r]], x[j[r]]
            if level == 0:
                la, lb = w.label(p), w.label(q)
                m = (on[i[r]] < 0) & (on[j[r]] < 0) & (la != lb)
                r, p, q, la = r[m], p[m], q[m], la[m]
                lo, hi = np.zeros(len(r)), np.ones(len(r))
                for _ in range(7):
                    t = (lo + hi) / 2
                    same = w.label(p + (q - p) * t[:, None]) == la
                    lo, hi = np.where(same, t, lo), np.where(same, hi, t)
                s = p + (q - p) * hi[:, None]
                far, g = w.tree.query(s, distance_upper_bound=4.0)
                hit = np.isfinite(far)
                r, t, s, g = r[hit], hi[hit], w.on[g[hit]], g[hit]
            else:
                far = lambda z: np.minimum(w.tree.query(z, distance_upper_bound=20.0)[0], 20.0)
                da, db = far(p) - level, far(q) - level
                m = (da * db < 0) & (np.minimum(np.abs(da), np.abs(db)) > 0.7)
                r, t = r[m], (da / np.where(da == db, 1, da - db))[m]
                s, g = p[m] + (q - p)[m] * t[:, None], np.full(m.sum(), -1)
            new[r] = len(v) + sum(len(z[0]) for z in pts) + np.arange(len(r))
            pts.append((v[i[r]] * (1 - t[:, None]) + v[j[r]] * t[:, None], n[i[r]] + n[j[r]], s, g, np.full(len(r), k)))
        p, m, s, g, k = (np.concatenate(z) for z in zip(*pts))
        f = part(f, inv, new)
        m /= np.linalg.norm(m, axis=1, keepdims=True) + 1e-12
        v, n, x, on, home = np.vstack([v, p]), np.vstack([n, m]), np.vstack([x, s]), np.r_[on, g], np.r_[home, k]
    c = weigh(v, n)
    total, weight, share = np.zeros_like(v), np.zeros(len(v)), np.zeros((len(v), len(looks)))
    for k, w in enumerate(looks):
        r = np.nonzero((c[:, k] > 0) | (home == k))[0]
        mine = home[r] == k
        q = np.where(mine[:, None], x[r], w.flat(v[r]))
        to, ok = w.look(q, np.where(mine, on[r], -1))
        s = np.maximum(c[r, k], np.where(mine, 0.12, 0))
        share[r, k] = s ** SHARP
        move = to - v[r]
        # (a steep place: what it moves along the view it hardly moves off the surface)
        far = np.clip(move @ w.d, -reach, reach)
        s = (np.minimum(s, 1) + np.clip(n[r] @ w.d, 0, 1)) / 2
        aside = move - (move @ w.d)[:, None] * w.d
        t = np.clip((s - 0.3) / 0.3, 0, 1)[:, None]
        move = aside * t + far[:, None] * (t * w.d + (1 - t) * s[:, None] * n[r])
        g = share[r, k] * ok * fits((to - v[r]) @ w.d, reach)
        total[r] += move * g[:, None]
        weight[r] += g
    share += 1e-9 * np.stack([np.clip(n @ w.d + 1.05, 0, 3) for w in looks], 1)
    share /= share.sum(1, keepdims=True)
    # how well the drawing shows each place. What it shows edge-on or not at all (the crown, a step's wall, the rim below)
    # goes with what is round it, its shape and its colour alike
    a, mid = around(v, f), (v[:, 0] == 0) & symmetric
    own = move = total / np.maximum(weight, 1e-30)[:, None]
    sure = (share * np.stack([np.clip(n @ w.d, 0, 1) for w in looks], 1)).sum(1) * (weight > 0)
    off, own = torn(own, a, 14.0)
    sure = sure * ~off
    firm = sure * (1 - rim(v))
    hold = 14 * np.clip((firm - 0.25) / 0.3, 0, 1)[:, None] ** 2
    for _ in range(120):
        move = (hold * own + a @ move) / (hold + 1)
        move[mid, 0] = 0
    v = iron(v + move, a, 1 - np.clip((firm - 0.2) / 0.25, 0, 1), mid)
    lone, same = unseen(v), kept(v, share)
    for _ in range(3):
        same = a @ same
    if own_look is not None and (lone.any() or same.any()):
        # (there the piece's own shape and colours stay, in the drawing's tone)
        n = normals(v, f)
        tree = cKDTree(np.hstack([own_look[0], own_look[1] * 12]))
        d, i = tree.query(np.hstack([v, n * 12]), k=8)
        look = own_look[2][i].mean(1)
        if same.any():
            # (its pattern as clear as the drawing's, its dark lines a little sunk)
            y = low = np.log(look.mean(1) + 0.01)
            for _ in range(45):
                low = a @ low
            y = y - low
            drawn = np.concatenate([w.fine[w.own[w.w]] for w in looks])
            more = np.clip(1.1 * drawn.std() * 2.2 / (y[same > 0.5].std() + 1e-6), 1.0, 2.6) if (same > 0.5).any() else 1.0
            look = look * np.exp((more - 1) * np.clip(y, -0.6, 0.4) * same)[:, None]
            deep = a @ (a @ np.clip(-y / (y[same > 0.3].std() + 1e-6) - 0.4, 0, 1.6))
            v = v - (2.6 * deep * same)[:, None] * n
        m = broad[1][broad[0].query(v)[1]]
        for name, (d, r, u) in VIEWS.items():
            if name in views or symmetric and name == "right":
                continue
            d, r, u = (np.array(q, float) for q in (d, r, u))
            far = nd.map_coordinates(heights(*piece, name), [(500 - v @ u) / 2 - 0.5, (500 + v @ r) / 2 - 0.5], order=1, mode="nearest") - v @ d
            far = np.where(np.abs(far) < 40, far, 0) * lone * np.clip((m @ d - 0.3) / 0.3, 0, 1)
            for _ in range(2):
                far = 0.5 * far + 0.5 * (a @ far)
            v = v + far[:, None] * d
    paint = np.zeros((len(v), 6))
    for k, (name, w) in enumerate(views.items()):
        x = np.clip(w.flat(v) * K, 0, cells.S - 1).astype(int)
        for c, what in ((0, "paint"), (3, "metal")):
            p = np.asarray(Image.open(out / f"{what}_{name}.png").convert("RGB"), float)[x[:, 1], x[:, 0]] / 255
            paint[:, c:c + 3] += share[:, k:k + 1] * (p ** 2.2 if what == "paint" else p)
    sure = np.clip((sure - 0.3) / 0.25, 0, 1)
    own = fill = paint
    hold = 4 * sure[:, None] ** 2
    for _ in range(200):
        fill = (hold * own + a @ fill) / (hold + 1)
    if own_look is not None and (lone.any() or same.any()):
        # (an own pattern takes only the drawing's broad tone)
        hold = hold * (1 - same)[:, None] + 0.012 * same[:, None]
        lone = np.maximum(lone, same)
        own = tone = np.clip(np.log((paint[:, :3] + 0.006) / (look + 0.006)).mean(1, keepdims=True), -1.2, 0.5)
        for _ in range(300):
            tone = (hold * own + a @ tone) / (hold + 1)
        fill[:, :3] += lone[:, None] * (np.clip((look + 0.006) * np.exp(tone) - 0.006, 0, 1) - fill[:, :3])
        sure = sure * (1 - lone)
    share = np.hstack([share, sure[:, None], fill])
    if symmetric:
        v[:, 0] = np.maximum(v[:, 0], 0)
        at = np.where(mid, np.arange(len(v)), len(v) + np.arange(len(v)))
        v, f, share = np.vstack([v, v * [-1, 1, 1]]), np.vstack([f, at[f][:, ::-1]]), np.vstack([share, share])
        used = np.unique(f)
        at = np.zeros(len(v), np.int64)
        at[used] = np.arange(len(used))
        v, f, share = v[used], at[f], share[used]
    np.savez(out / "drawn.npz", v=v.astype(np.float32), f=f.astype(np.int32), views=np.array(names), w=share.astype(np.float32))
    off = 0.0
    if own_look is not None:   # (how much of the piece's outside the carved one has lost: a horn, a curl, a half)
        p, n = own_look[0][::12], own_look[1][::12]
        open_ = np.any([(n @ w.d > 0.3) & (nd.map_coordinates(heights(*piece, name), [(500 - p @ w.u) / 2 - 0.5, (500 + p @ w.r) / 2 - 0.5], order=1, mode="nearest") - p @ w.d < 6)
                        for name, w in views.items()], 0)
        off = float((cKDTree(v).query(p[open_])[0] > 24).mean())
    return {"triangles": len(f), "off": round(off, 4), "views": {k: {"cells": int(w.w.max()), "lines": len(w.runs)} for k, w in views.items()}}


def run(talk, refs, symmetric, out, worn):
    """the whole of it: the silhouettes, a defect's half, the carving -> drawn.npz in out"""
    talk, reach, inward = Path(talk), 25.0 if worn else 70.0, 12.0 if worn else 60.0
    even_ = None if symmetric else halves(talk, refs)
    if not even_:
        pics.follow(talk, refs, symmetric, inward, 0.0, "outline.npz")
        return make(talk, refs, symmetric, out, reach)
    d, back = even_
    pics.follow(d, refs, True, inward, 0.0, "outline.npz")
    cells.make(d, refs, True)
    said = make(d, refs, True, out, reach)
    z = np.load(Path(out) / "drawn.npz")
    v = z["v"].astype(float)
    # (last in w: where each point is on the drawing, one half serves both)
    np.savez(Path(out) / "drawn.npz", v=back(v).astype(np.float32), f=z["f"], views=z["views"],
             w=np.hstack([z["w"], np.abs(v[:, :1]), v[:, 1:]]).astype(np.float32))
    return {**said, "mirrored": True}


if __name__ == "__main__":
    talk = Path(sys.argv[1])
    s = json.loads((talk / "session.json").read_text(encoding="utf-8"))
    worn = json.loads((talk / "piece.json").read_text(encoding="utf-8")).get("rigged")
    print("CARVED", json.dumps(run(talk, s["refs"], s["symmetric"], talk / sys.argv[2], worn)), flush=True)
