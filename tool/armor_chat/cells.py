"""The user's drawing cut into numbered cells along its own lines: every cell is one flat facet of one plate.

An AI reads coordinates off a picture some 10 to 25 units wrong, and the plates come out beside the drawn ones. So it only
says WHICH cells make a plate ("cells": [12, 13]); the outline, the folds between the cells and whether the plate crosses
the middle are taken from the drawing here.

    cells_<view>.npz    w: the cells' numbers over a 1500 px picture of the view (0: nothing), corners: where their lines turn"""
import heapq
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as nd

S = 1500
K = S / 1000   # (pixels in a unit)
HALF = {"front": 1, "top": 1, "back": -1}   # (where the piece's own left is in the picture)


def _picture(path):
    a = np.asarray(Image.open(path).convert("RGBA").resize((S, S), Image.LANCZOS)).astype(float)
    m = nd.binary_opening(a[..., 3] > 127, iterations=2)
    return a[..., :3], m


def _barrier(rgb, m):
    """how strongly a line, a gap or an edge runs through every pixel; a dark place's own steps count like a lit one's"""
    y = np.where(m[..., None], np.log(rgb + 14.0), np.log(14.0))
    grey, out = y.mean(-1), np.zeros(m.shape)
    for s in (2.0, 3.5):
        for c in range(3):
            g = nd.gaussian_filter(y[..., c], s)
            out = np.maximum(out, np.hypot(nd.sobel(g, 1), nd.sobel(g, 0)) / 8 * s)
        xx, yy, xy = (nd.gaussian_filter(grey, s, o) for o in ((0, 2), (2, 0), (1, 1)))
        r = np.sqrt(((xx - yy) / 2) ** 2 + xy ** 2)
        out = np.maximum(out, 0.8 * s * s * np.maximum(np.abs((xx + yy) / 2 + r), np.abs((xx + yy) / 2 - r)))
    return out


def _borders(w, b):
    """{(i, j): the barrier's strength along the line between two cells}"""
    keys, vals = [], []
    for dy, dx in ((0, 1), (1, 0)):
        p, q = w[:S - dy, :S - dx], w[dy:, dx:]
        r = (p != q) & (p > 0) & (q > 0)
        keys.append(np.minimum(p, q)[r].astype(np.int64) * 10**6 + np.maximum(p, q)[r])
        vals.append(np.maximum(b[:S - dy, :S - dx], b[dy:, dx:])[r])
    keys, vals = np.concatenate(keys), np.concatenate(vals)
    o = np.argsort(keys, kind="stable")
    u, i = np.unique(keys[o], return_index=True)
    return {(int(k // 10**6), int(k % 10**6)): x for k, x in zip(u, np.split(vals[o], i[1:]))}


def _join(w, b, weak=0.16, small=350, tiny=560, thin=4.5):
    """neighbours joined, the weakest border first; then what is too small or too thin to be a facet goes to a neighbour"""
    size = np.bincount(w.ravel()).astype(float)
    wide = nd.maximum(nd.distance_transform_edt(nd.minimum_filter(w, 3) == nd.maximum_filter(w, 3)), w, np.arange(len(size)))
    near = {}
    for (i, j), x in _borders(w, b).items():
        near.setdefault(i, {})[j] = x
        near.setdefault(j, {})[i] = x
    into = {}
    cost = lambda i, j, x: float(np.percentile(x, 40)) * (0.35 if min(size[i], size[j]) < small else 1.0)

    def run(todo, stop):
        heap = [(cost(i, j, x), i, j, len(x)) for i in list(near) for j, x in near[i].items() if i < j and todo(i, j)]
        heapq.heapify(heap)
        while heap:
            c, i, j, n = heapq.heappop(heap)
            if c > stop:
                break
            if i in into or j in into or j not in near[i] or len(near[i][j]) != n or not todo(i, j):
                continue
            if size[i] < size[j]:
                i, j = j, i
            into[j] = i
            size[i] += size[j]
            wide[i] = max(wide[i], wide[j])
            for k, x in near.pop(j).items():
                near[k].pop(j, None)
                if k == i:
                    continue
                x = np.concatenate([near[i][k], x]) if k in near[i] else x
                near[i][k] = near[k][i] = x
                if todo(i, k):
                    heapq.heappush(heap, (cost(i, k, x), i, k, len(x)))

    run(lambda i, j: True, weak)
    run(lambda i, j: min(size[i], size[j]) < tiny or min(wide[i], wide[j]) < thin, 1e9)

    def root(i):
        while i in into:
            i = into[i]
        return i

    return np.array([root(i) for i in range(len(size))])[w]


def _order(w):
    """numbers from 1 on, in reading order; every connected piece has its own"""
    out, n = np.zeros_like(w), 0
    pieces = []
    for i, s in enumerate(nd.find_objects(w), 1):
        if s is None:
            continue
        lab, m = nd.label(w[s] == i)
        for j in range(1, m + 1):
            r = lab == j
            if r.sum() >= 200:
                c = nd.center_of_mass(r)
                pieces.append(((s[0].start + c[0]) // 60, s[1].start + c[1], s, r))
    for _, _, s, r in sorted(pieces, key=lambda q: q[:2]):
        n += 1
        out[s][r] = n
    return out


def make(folder, refs, symmetric=True):
    """cells_<view>.npz for every drawing laid over a view; a symmetric piece's front, back and top: its own left half"""
    from skimage.morphology import h_minima
    from skimage.segmentation import watershed
    folder = Path(folder)
    for v, f in refs.items():
        rgb, m = _picture(folder / f)
        b = _barrier(rgb, m)
        seeds, _ = nd.label(h_minima(b, 0.03).astype(bool) & m)
        w = _join(watershed(b, seeds, mask=m), b)
        keel = np.zeros(S, bool)
        if symmetric and v in HALF:
            keel = b[:, S // 2 - 6:S // 2 + 7].max(1) > 0.16
            x = np.arange(S)
            w = np.where((x >= S // 2) if HALF[v] > 0 else (x < S // 2), w, 0)
        w = _order(w)
        turns = [np.zeros((0, 2))]
        for i, s in enumerate(nd.find_objects(w), 1):
            c = _contour(np.pad(w[s] == i, 2))
            turns.append((_corners(c) + [s[1].start - 2, s[0].start - 2]) / K)
        np.savez_compressed(folder / f"cells_{v}.npz", w=w.astype(np.int16), corners=np.vstack(turns), keel=keel)


def load(folder, view):
    f = Path(folder) / f"cells_{view}.npz"
    if not f.is_file():
        return None
    z = np.load(f)
    return {"w": z["w"].astype(np.int32), "corners": z["corners"], "keel": z["keel"]}


# ------------------------------------------------------------------ lines
def _contour(m):
    c, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    return max(c, key=len)[:, 0].astype(float)


def _corners(c, eps=3.2 * K, closed=True):
    return cv2.approxPolyDP(c.astype(np.float32)[:, None], eps, closed)[:, 0].astype(float)


def _turn(a, b, c):
    p, q = b - a, c - b
    return float(np.degrees(np.arctan2(p[0] * q[1] - p[1] * q[0], p @ q)))


def polygon(c):
    """a traced rim -> its corners: long sides laid through all their pixels, corners where the sides meet; -> points, is it curved"""
    p = _corners(c)
    n = len(p)
    if n < 3:
        return p, False
    t = [_turn(p[i - 1], p[i], p[(i + 1) % n]) for i in range(n)]
    # (a run of gentle turns one way is a curve: its points stay on the rim)
    bent = [abs(t[i]) < 32 and any(abs(t[j]) < 32 and t[i] * t[j] > 0 for j in (i - 1, (i + 1) % n)) for i in range(n)]
    at = [int(np.argmin(((c - q) ** 2).sum(1))) for q in p]
    side = []
    for i in range(n):
        j = (i + 1) % n
        k = np.arange(at[i], at[j] + (len(c) if at[j] <= at[i] else 0)) % len(c)
        cut = max(2, round(len(k) * 0.12))
        q = c[k[cut:-cut]] if len(k) > 4 * cut else c[k]
        if np.linalg.norm(p[j] - p[i]) < 16 * K or len(q) < 8:
            side.append(None)
            continue
        m = q.mean(0)
        side.append((m, np.linalg.svd(q - m, full_matrices=False)[2][0]))
    out = []
    for i in range(n):
        a, b = side[i - 1], side[i]
        q = p[i]
        if a and b and not bent[i] and abs(t[i]) > 10:
            A = np.stack([a[1], -b[1]], 1)
            if abs(np.linalg.det(A)) > 0.15:
                x = a[0] + a[1] * np.linalg.solve(A, b[0] - a[0])[0]
                if np.linalg.norm(x - q) < 7 * K:
                    q = x
        out.append(q)
    long = np.linalg.norm(np.roll(p, -1, 0) - p, axis=1)
    arc = sum(long[i] for i in range(n) if bent[i] and bent[(i + 1) % n])
    return np.array(out), sum(bent) >= 3 and arc > 0.4 * long.sum()   # (a straight plate with one round corner keeps its corners)


def _runs(flag):
    """the runs of True round a ring -> lists of indices"""
    n = len(flag)
    if flag.all():
        return [list(range(n))]
    start = next(i for i in range(n) if not flag[i])
    out, run = [], []
    for k in range(1, n + 1):
        i = (start + k) % n
        if flag[i]:
            run.append(i)
        elif run:
            out.append(run)
            run = []
    return out + ([run] if run else [])


def light(folder, ref):
    a, m = _picture(Path(folder) / ref)
    y = a @ [0.299, 0.587, 0.114]
    return np.where(m, y, 0.0), m


def dip(y, line, a, b):
    """how far the drawing darkens on the line between two cells (their masks), as a share of the darker one's brightness:
    a gap between plates 0.4 to 0.77, a fold (a light line, a step in brightness) 0.84 to 1"""
    q = np.clip(line.astype(int), 0, S - 1)
    box = slice(max(0, q[:, 1].min() - 24), q[:, 1].max() + 25), slice(max(0, q[:, 0].min() - 24), q[:, 0].max() + 25)
    on = np.zeros(y[box].shape, bool)
    on[q[:, 1] - box[0].start, q[:, 0] - box[1].start] = True
    d = nd.distance_transform_edt(~on)
    low = nd.minimum_filter(nd.gaussian_filter(y[box], 0.8), 9)[on]
    sides = [y[box][(d > 6) & (d < 20) & m[box]] for m in (a, b)]
    if min(map(len, sides)) < 20:
        return 0.8
    return float(np.median(low)) / max(min(float(np.median(q)) for q in sides), 1.0)


# ------------------------------------------------------------------ cells -> a plate
def plate(z, ids, y, view, symmetric=True, gap=3.0, plain=False):
    """the numbers of the cells -> dict(outline, folds, side, soft), what to tell the assistant"""
    w, said = z["w"], []
    have = [i for i in dict.fromkeys(ids) if 0 < i <= w.max()]
    lost = [i for i in ids if i not in have]
    if lost:
        said.append(f"there is no cell {', '.join(map(str, lost[:6]))} in the {view} view")
    if not have:
        raise ValueError(said[0] if said else "no cells")
    own = np.isin(w, have)
    # a plate's bright bevel is a thin cell of its own: it goes with the plate that has most of its rim round it
    for i, s in enumerate(nd.find_objects(w), 1):
        s = tuple(slice(max(0, q.start - 2), q.stop + 2) for q in s)
        c = w[s] == i
        if i in have or not own[s].any() or nd.distance_transform_edt(np.pad(c, 1)).max() > 6 * K:
            continue
        rim = nd.binary_dilation(c, iterations=2) & ~c
        if (own[s] & rim).sum() > 0.45 * rim.sum() and np.median(y[s][c]) > 0.5 * np.median(y[own]):
            own[s] |= c
    m = nd.binary_closing(np.pad(own, 8), nd.generate_binary_structure(2, 1), iterations=4)[8:-8, 8:-8]
    lab, n = nd.label(m)
    if n > 1:
        size = np.bincount(lab.ravel())[1:]
        if np.sort(size)[-2] > 0.08 * size.sum():
            said.append("its cells do not touch: only the biggest group was taken, the others need a part of their own")
        m = lab == size.argmax() + 1
    half = symmetric and view in HALF
    mid = S // 2
    middle = False
    if half:
        rows = np.flatnonzero(m[:, mid if HALF[view] > 0 else mid - 1])
        if len(rows) > 5 * K:
            band = y[rows[0]:rows[-1] + 1, mid - 60:mid + 61]
            low = np.median(nd.gaussian_filter1d(band, 0.8, axis=1)[:, 50:71].min(1))
            middle = low > 0.55 * np.median(np.c_[band[:, 12:44], band[:, 77:109]])
        if middle:
            m = m | np.roll(m[:, ::-1], S - 2 * (S - mid), 1)
    m = nd.binary_fill_holes(m)
    disc = lambda r: cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1,) * 2)
    u = m.astype(np.uint8)
    for r in (6, 3, 1):   # (thin tails along a gap go, a thin plate stays)
        t = cv2.morphologyEx(cv2.morphologyEx(u, cv2.MORPH_OPEN, disc(r)), cv2.MORPH_CLOSE, disc(r))
        if t.sum() > 0.93 * u.sum():
            u = t
            break
    width = 2.0 * u.sum() / max(cv2.arcLength(_contour(u).astype(np.float32)[:, None], True), 1) / K
    tight = cv2.erode(u, disc(max(1, round(min(gap, 0.1 * width) * K))))   # (each neighbour gives half of the gap; a slit has little to give)
    if tight.sum() > 0.45 * u.sum():
        u = tight
    if middle:
        u[:, :mid] = 0 if HALF[view] > 0 else u[:, :mid]
        u[:, mid:] = 0 if HALF[view] < 0 else u[:, mid:]
    if u.sum() < 120:
        raise ValueError("its cells are too small for a plate")
    c = _contour(u)
    p, soft = polygon(c)
    p = p / K
    if middle:   # (an open line from the middle line to the middle line)
        near = np.abs(p[:, 0] - 500) < 2.2
        runs = _runs(near)
        if runs and not near.all():
            r = max(runs, key=lambda q: np.ptp(p[q, 1]))
            k = [(r[-1] + i) % len(p) for i in range(len(p) - len(r) + 2)] if len(r) > 1 else [(r[0] + i) % len(p) for i in range(len(p) + 1)]
            p = p[k].copy()
            p[[0, -1], 0] = 500.0
        else:
            middle = False
    out = {"outline": [[round(float(a), 1), round(float(b), 1)] for a, b in p][:60], "side": "middle" if middle else "both" if symmetric else "one", "soft": bool(soft)}
    # the lines between its cells
    areas = {i: int((w == i).sum()) for i in have}
    whole = sum(areas.values())
    main = [i for i in have if areas[i] > max(400 * K * K, 0.03 * whole)]
    folds, lifts = [], []
    if len(main) > 1:
        y0, x0 = (int(q.min()) for q in np.nonzero(m))
        y1, x1 = (int(q.max()) + 1 for q in np.nonzero(m))
        box = slice(max(0, y0 - 3), y1 + 3), slice(max(0, x0 - 3), x1 + 3)
        some = np.where(np.isin(w[box], main), w[box], 0)
        i = nd.distance_transform_edt(some == 0, return_distances=False, return_indices=True)
        near = np.where(m[box] & (w[box] >= 0), some[tuple(i)], 0)
        if half:
            near[:, :max(0, mid - box[1].start)] *= HALF[view] < 0
            near[:, max(0, mid - box[1].start):] *= HALF[view] > 0
        for k, i in enumerate(main):
            if not (near == i).any():
                continue
            c = _contour(near == i)
            for j in main[k + 1:]:
                far = nd.distance_transform_edt(near != j)
                r = nd.binary_closing(np.tile(far[c[:, 1].astype(int), c[:, 0].astype(int)] < 2.2, 3), iterations=5)[len(c):2 * len(c)]
                for run in _runs(r):
                    ln = c[run]
                    if np.linalg.norm(np.ptp(ln, 0)) < 20 * K:
                        continue
                    ln = ln + [box[1].start, box[0].start]
                    if dip(y, ln, w == i, w == j) < 0.6:
                        said.append(f"cells {i} and {j} have a dark gap between them in the drawing: two plates")
                        continue
                    f = list(_corners(ln, 3.5 * K, False) / K)
                    for _ in range(4):   # (where a line meets the rim its last pixels run along the rim)
                        for e, a, b in ((0, 1, 2), (-1, -2, -3)):
                            if len(f) > 2 and (abs(t := _turn(f[e], f[a], f[b])) > 100 or abs(t) > 25 and np.linalg.norm(f[e] - f[a]) < 16):
                                f.pop(e)
                    folds.append(np.array(f))
                    a, b = (float(np.median(y[w == q])) for q in (i, j))
                    lifts.append(round(float(np.clip(12 * abs(np.log((a + 6) / (b + 6))), 5, 13)), 1))
    if middle and not plain and np.ptp(p[[0, -1], 1]) > 40:
        r = z["keel"][int(p[[0, -1], 1].min() * K):int(p[[0, -1], 1].max() * K)]
        if r.mean() > 0.6:
            folds.append(np.array([[500, p[0, 1]], [500, p[-1, 1]]]))
            lifts.append(6.0)
    if folds and not plain:
        ends = np.array([f[k] for f in folds for k in (0, -1)])
        for f in folds:   # (folds that meet meet in one point)
            for k in (0, -1):
                f[k] = ends[np.linalg.norm(ends - f[k], axis=1) < 9].mean(0)
                if middle and abs(f[k][0] - 500) < 7:
                    f[k][0] = 500.0
        keep = [k for k, f in enumerate(folds) if np.linalg.norm(np.ptp(f, 0)) > 12][:16]
        out["folds"] = [[[round(float(a), 1), round(float(b), 1)] for a, b in folds[k]] for k in keep]
        out["lifts"] = [lifts[k] for k in keep]
    return out, said


def apply(folder, refs, program, symmetric=True):
    """every part given by cells gets its outline, every hand-given corner goes to the drawn one beside it
    (the program is changed in place) -> words"""
    said, seen, used = [], {}, {}

    def view(v):
        if v not in seen:
            z = load(folder, v) if v in refs else None
            seen[v] = z and (z, light(folder, refs[v])[0], nd.distance_transform_edt(nd.maximum_filter(z["w"], 2) == nd.minimum_filter(z["w"], 2), return_indices=True))
        return seen[v]

    for p in program.get("parts", []):
        if p.get("cells"):
            many, views = isinstance(p["cells"], dict), {}
            for v, ids in (p["cells"] if many else {p["view"]: p["cells"]}).items():
                z = view(v)
                if not z:
                    said.append(f"{p['id']}: the {v} view has no drawing and no cells; give an outline")
                    continue
                try:
                    views[v], words = plate(z[0], ids, z[1], v, symmetric, plain=p.get("plain", False))
                except ValueError as e:
                    said.append(f"{p['id']}, {v} view: {e}")
                    continue
                said += [f"{p['id']}: {t}" for t in words]
                for i in ids:
                    if not p.get("on"):
                        used.setdefault(v, {}).setdefault(i, p["id"])
            for k in ("folds", "views", "lifts"):
                p.pop(k, None)
            p["outline"] = []
            if not views:
                continue
            side = "one" if p.get("side") == "one" else "middle" if any(q["side"] == "middle" for q in views.values()) else "both" if symmetric else "one"
            if len(views) == 1:
                (v, got), = views.items()
                p.update(got, view=v, side=side)
            else:
                p.update(side=side, soft=all(q["soft"] for q in views.values()),
                         views={v: {"outline": q["outline"], "folds": q.get("folds", []), "lifts": q.get("lifts", []), "middle": q["side"] == "middle"} for v, q in views.items()})
            continue
        moved = False
        for ln in [p[k] for k in ("outline",) if k in p] + p.get("folds", []):
            for q in ln:
                z = view(q[0] if len(q) == 3 else p.get("view"))
                if not z:
                    continue
                at = np.array(q[-2:], float)
                if len(q) == 2 and p.get("side") == "middle" and abs(at[0] - 500) < 1:
                    continue
                d = np.linalg.norm(z[0]["corners"] - at, axis=1)
                if len(d) and d.min() < 14:
                    q[-2:] = [round(float(x), 1) for x in z[0]["corners"][d.argmin()]]
                    moved = True
                    continue
                far, near = z[2]
                x, y = (int(np.clip(round(t * K), 0, S - 1)) for t in at)
                if far[y, x] < 9 * K:
                    q[-2:] = [round(float(near[1][y, x] / K), 1), round(float(near[0][y, x] / K), 1)]
                    moved = True
        if moved and p["type"] == "plate" and not p.get("on"):
            p["inset"] = 3.0   # (two plates on one line: each gives half of the gap)
    # one plate of the drawing given as two parts
    split = []
    for v, own in used.items():
        z, y, _ = view(v)
        w = z["w"]
        for (i, j), x in _borders(w, y).items():
            if i in own and j in own and own[i] != own[j] and len(x) > 45 * K:
                a, b = w == i, w == j
                ln = np.argwhere(nd.binary_dilation(a) & b)[:, ::-1]
                if dip(y, ln, a, b) > 0.84:
                    split.append((len(x), f"{own[i]} and {own[j]} are ONE plate in the {v} drawing: between their cells {i} and {j} it has no dark gap, only a fold. Give one part both cells and remove the other"))
    return said + [t for _, t in sorted(split, reverse=True)[:8]]


# ------------------------------------------------------------------ what the assistant sees
def _spot(c):
    """where a cell's number stands: its widest place -> x, y, room"""
    d = nd.distance_transform_edt(np.pad(c, 1))[1:-1, 1:-1]
    i = np.unravel_index(d.argmax(), d.shape)
    return i[1], i[0], d[i]


def words(folder, refs):
    """the cells that are discs or rings, with the numbers a turned part needs"""
    out = []
    for v in refs:
        z = load(folder, v)
        if not z:
            continue
        for i, s in enumerate(nd.find_objects(z["w"]), 1):
            c = np.pad(z["w"][s] == i, 2)
            full = nd.binary_fill_holes(c)
            if full.sum() < 500:
                continue
            q = _contour(full)
            A = np.c_[2 * q, np.ones(len(q))]
            k = np.linalg.lstsq(A, (q ** 2).sum(1), rcond=None)[0]
            r = np.sqrt(max(k[2] + k[0] ** 2 + k[1] ** 2, 1))
            e = np.abs(np.linalg.norm(q - k[:2], axis=1) - r)
            if np.percentile(e, 95) > 0.07 * r or full.sum() < 0.85 * np.pi * r * r:
                continue
            hole = np.sqrt((full & ~c).sum() / np.pi)
            at = (k[:2] + [s[1].start - 2, s[0].start - 2]) / K
            out.append(f"{v} view, cell {i}: a {'ring' if hole > 4 else 'disc'} round [{at[0]:.0f}, {at[1]:.0f}], radius {r / K:.0f}" + (f", its hole {hole / K:.0f}" if hole > 4 else ""))
    return out


def tiles(folder, refs, view, built=False, big=1000):
    """the drawing close up, its cells outlined and numbered (beside it the piece now) -> [(title, file)]"""
    import pics
    z = load(folder, view)
    if not z:
        return []
    folder, w = Path(folder), z["w"]
    ref = pics.flat(Image.open(folder / refs[view]), S)
    now = pics.flat(Image.open(folder / f"view_{view}.png"), S) if built else None
    line = nd.maximum_filter(w, 2) != nd.minimum_filter(w, 2)
    a = np.asarray(ref).astype(float)
    a[line] = a[line] * 0.35 + np.array([255, 60, 200]) * 0.65
    ref = Image.fromarray(a.astype(np.uint8))
    ys, xs = np.nonzero(w)
    lo, hi = np.array([xs.min(), ys.min()]) - 20, np.array([xs.max(), ys.max()]) + 20
    n = np.ceil((hi - lo) / (500 * K)).astype(int)
    size = int(max((hi - lo) / n) + 30)
    spots = [(i, *_spot(w[s] == i), s) for i, s in enumerate(nd.find_objects(w), 1) if s]
    out = []
    for b in range(n[1]):
        for c in range(n[0]):
            x0, y0 = (int(lo[k] + (hi[k] - lo[k]) * (t + 0.5) / n[k] - size / 2) for k, t in ((0, c), (1, b)))
            if (w[max(0, y0):y0 + size, max(0, x0):x0 + size] > 0).mean() < 0.06:
                continue
            k = big / size
            crop = lambda im: im.crop((x0, y0, x0 + size, y0 + size)).resize((big, big), Image.LANCZOS)
            t = crop(ref)
            d = ImageDraw.Draw(t)
            for i, x, y, room, s in spots:
                x, y = (x + s[1].start - x0) * k, (y + s[0].start - y0) * k
                if not (4 < x < big - 4 and 4 < y < big - 4):
                    continue
                f = pics.font(int(np.clip(room * k * 0.9, 13, 24)))
                d.text((x, y), str(i), font=f, fill=(255, 240, 80), anchor="mm", stroke_width=2, stroke_fill=(0, 0, 0))
            if built:
                t = pics.row([t, crop(now)])
                d = ImageDraw.Draw(t)
            for g in range(0, 1001, 50):   # (coordinates along the rims only: the drawing stays clear)
                x, y = (g * K - x0) * k, (g * K - y0) * k
                f = pics.font(15)
                for off in (0, big + 8) if built else (0,):
                    if 0 < x < big:
                        d.line([(off + x, 0), (off + x, 9)], fill=(255, 214, 10), width=2)
                        d.text((off + x, 10), str(g), font=f, fill=(255, 235, 90), anchor="ma")
                    if 0 < y < big:
                        d.line([(off, y), (off + 9, y)], fill=(255, 214, 10), width=2)
                        d.text((off + 11, y), str(g), font=f, fill=(255, 235, 90), anchor="lm")
            p = folder / f"ask_{view}_cells_{b}{c}.png"
            t.save(p)
            where = f"x {x0 / K:.0f} to {(x0 + size) / K:.0f}, y {y0 / K:.0f} to {(y0 + size) / K:.0f}"
            out.append((f"{view} view close up ({where}): the reference drawing cut into numbered cells" + (", and beside it the piece now" if built else ""), p))
    return out
