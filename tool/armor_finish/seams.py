"""Straight, even plate edges for generated armour (the user, 2026-12-25: «вся геометрия которая делит элементы
неровная», «один элемент брони имеет разные переходы между геометрией»).

A generated mesh has its plates, but their edges wander from triangle to triangle, and the slope from one plate down to
the next is wide here, thin there and melted away farther on. Lengths below are in the mesh's median edge (step): a
poleyn and a cuirass go by the same numbers.

    plates()    faces -> plates: normals filtered so that folds stay and noise goes (joint bilateral), then regions merged
                by the mean fold along their whole common border - one faded spot does not join two plates
    slopes()    the slope between two plates: a thin region with a convex top edge and a concave foot
    outlines()  the borders that the scan really folds at (on a round rim they are arbitrary: left alone), feet left out,
                a melted stretch between two clear ones taken in -> whole edges -> straight lines and circles' arcs
    solve()     the vertices: outlines on their lines, the upper plate faired beside them, all else near the scan
    profiles()  across each outline: how far the lower plate lies below. One height for the whole chain, one angle for the
                whole element; the slope's foot is cut into the mesh at that distance and the surface set to it
    drawn()     the texture often still has a thin dark line where the mesh has lost the seam (the user's idea, 2026-12-25):
                where the lines painted agree with the seams found by shape, they speak for the borders left as doubtful
    sweep()     the seams that are no plain slope (a groove, a lip): the cross-section averaged along the edge, lines cut
                where it turns
    split()     hard shading along both lines: vertices doubled there, one normal per side

Nothing is unwrapped anew: a new vertex takes its UV and its bones from the edge it was cut into.
"""

from collections import defaultdict
import heapq

import numpy as np
from scipy.sparse import coo_matrix, csr_matrix, diags, vstack
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.sparse.linalg import splu
from scipy.spatial import cKDTree

from shape import normals, unit

FOLD = 3.2  # (degrees of filtered fold along a border that keep two plates apart)
SHARP = 11.0  # (degrees the scan itself must fold along an outline)
STEP = 0.16  # (steps the lower plate must lie below for a slope between them)
CORNER = 0.75  # (steps a chain may leave its line or arc)
REACH = 1.3  # (steps a vertex may move onto a line)
INK = 14.0  # (degrees a painted seam line counts for)
WIDE = 4.0  # (steps beside an outline over which the lower plate is brought to the even height)
LITTLE = 40.0  # (square steps under which a plate is a detail: carried along, never faired)
LEVEL = 38.0  # (degrees between two plates that still lie one over the other; more is an edge of the piece)


class Mesh:
    """Welded triangles with their inner edges: e the two vertices, a and b the faces on both sides."""

    def __init__(self, v, f):
        self.v, self.f = v, f
        area = normals(v, f)
        self.area = np.linalg.norm(area, axis=1) / 2
        self.n = unit(area)
        edge = np.sort(np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1)
        face = np.tile(np.arange(len(f)), 3)
        key = edge[:, 0].astype(np.int64) * len(v) + edge[:, 1]
        o = np.argsort(key, kind="stable")
        p = np.flatnonzero(np.diff(key[o]) == 0)
        self.e, self.a, self.b = edge[o[p]], face[o[p]], face[o[p + 1]]
        self.length = np.linalg.norm(v[self.e[:, 0]] - v[self.e[:, 1]], axis=1)
        self.step = float(np.median(self.length))
        # (open edges and edges of three faces: never moved)
        count = np.diff(np.flatnonzero(np.r_[True, np.diff(key[o]) != 0, True]))
        first = np.flatnonzero(np.r_[True, np.diff(key[o]) != 0])
        self.loose = np.unique(edge[o[first[count != 2]]])

    def fold(self, n):
        return np.degrees(np.arccos((n[self.a] * n[self.b]).sum(1).clip(-1, 1)))


def filtered(m, rounds=8, sigma=0.25):
    """Face normals averaged over their neighbours, a neighbour across a fold hardly counted."""
    k = len(m.f)
    touch = csr_matrix((np.ones(3 * k), (m.f.ravel(), np.repeat(np.arange(k), 3))), shape=(len(m.v), k))
    near = (touch.T @ touch).tocoo()
    keep = near.row != near.col
    r, c = near.row[keep], near.col[keep]
    mid = m.v[m.f].mean(1)
    space = np.exp(-((mid[r] - mid[c]) ** 2).sum(1) / (2 * (1.4 * m.step) ** 2)) * m.area[c]
    n = m.n.copy()
    for _ in range(rounds):
        w = space * np.exp(-((n[r] - n[c]) ** 2).sum(1) / (2 * sigma**2))
        n = unit(np.stack([np.bincount(r, w * n[c, i], k) for i in range(3)], 1) + n * m.area[:, None])
    return n


def plates(m, n, fold=FOLD):
    ang = m.fold(n)
    ok = ang < 2.5
    k = len(m.f)
    lab = connected_components(coo_matrix((np.ones(ok.sum()), (m.a[ok], m.b[ok])), shape=(k, k)), directed=False)[1]
    size = np.bincount(lab, m.area).tolist()
    count = len(size)
    link = [{} for _ in range(count)]
    for x, y, g, l in zip(lab[m.a].tolist(), lab[m.b].tolist(), ang.tolist(), m.length.tolist()):
        if x != y:
            for i, j in ((x, y), (y, x)):
                s = link[i].get(j, (0.0, 0.0))
                link[i][j] = (s[0] + g * l, s[1] + l)
    small = 7 * m.step**2

    def cost(x, y):
        s = link[x][y]
        return s[0] / s[1] * min(1.0, (min(size[x], size[y]) / small) ** 0.5)

    ver = [0] * count
    up = list(range(count))
    heap = [(cost(x, y), x, y, 0, 0) for x in range(count) for y in link[x] if x < y]
    heapq.heapify(heap)
    while heap:
        c, x, y, vx, vy = heapq.heappop(heap)
        if c > fold:
            break
        if ver[x] != vx or ver[y] != vy:
            continue
        if len(link[x]) < len(link[y]):
            x, y = y, x
        up[y] = x
        size[x] += size[y]
        ver[y] = -1
        ver[x] += 1
        for z, s in link[y].items():
            link[z].pop(y, None)
            if z != x:
                o = link[x].get(z, (0.0, 0.0))
                link[x][z] = link[z][x] = (s[0] + o[0], s[1] + o[1])
        link[y] = {}
        for z in link[x]:
            i, j = min(x, z), max(x, z)
            heapq.heappush(heap, (cost(x, z), i, j, ver[i], ver[j]))

    def top(x):
        while up[x] != x:
            x = up[x]
        return x

    lab = np.unique(np.array([top(x) for x in range(count)])[lab], return_inverse=True)[1].ravel()
    # (a face with two sides on another plate goes over to it: the border's own teeth)
    total = lab.max() + 1
    rng = np.random.default_rng(0)
    for _ in range(6):
        d = np.flatnonzero(lab[m.a] != lab[m.b])
        face, other = np.r_[m.a[d], m.b[d]], lab[np.r_[m.b[d], m.a[d]]]
        key, times = np.unique(face.astype(np.int64) * total + other, return_counts=True)
        key = key[times >= 2]
        key = key[rng.random(len(key)) < 0.6]
        lab[key // total] = key % total
    return lab


def chains(edges):
    """Edges -> vertex chains between junctions (a vertex with other than two of the edges)."""
    near = defaultdict(list)
    for i, (a, b) in enumerate(edges.tolist()):
        near[a].append((b, i))
        near[b].append((a, i))
    node = {a for a, l in near.items() if len(l) != 2}
    used = np.zeros(len(edges), bool)

    def walk(a, b, i):
        seq, ids = [a, b], [i]
        used[i] = True
        while seq[-1] not in node:
            on = [(x, j) for x, j in near[seq[-1]] if not used[j]]
            if not on:
                break
            used[on[0][1]] = True
            seq.append(on[0][0])
            ids.append(on[0][1])
        return np.array(seq), np.array(ids)

    out = []
    for a in sorted(node):
        for b, i in near[a]:
            if not used[i]:
                out.append(walk(a, b, i))
    for i, (a, b) in enumerate(edges.tolist()):
        if not used[i]:
            out.append(walk(a, b, i))
    return out


def strokes(m, edges, kind):
    """Chains carried on through a junction where another goes straight ahead from them: one edge of one plate stays one
    line where a crease or another plate's edge meets it. kind: by edge, only like goes on into like."""
    part = chains(m.e[edges])
    ends = defaultdict(list)
    for i, (seq, ids) in enumerate(part):
        if seq[0] == seq[-1]:
            continue
        own = edges[ids]
        like = (m.length[own] * kind[own]).sum() > 0.5 * m.length[own].sum()
        for end in (0, 1):
            p = m.v[(seq[::-1] if end else seq)[:7]]
            ends[int(seq[-1] if end else seq[0])].append((i, end, unit((p[-1] - p[0])[None])[0], like))
    link = {}
    for at in ends.values():
        pairs = [
            (float(a[2] @ b[2]), x, y)
            for x, a in enumerate(at)
            for y, b in enumerate(at)
            if x < y and a[3] == b[3] and a[0] != b[0]
        ]
        used = set()
        for dot, x, y in sorted(pairs):
            if dot > -0.86:
                break
            if x not in used and y not in used:
                used |= {x, y}
                link[at[x][:2]] = at[y][:2]
                link[at[y][:2]] = at[x][:2]
    out = []
    seen = set()

    def follow(i, end):
        """from chain i, which is entered at `end`, on to the last one"""
        seqs, idss = [], []
        while i not in seen:
            seen.add(i)
            seq, ids = part[i]
            seqs.append(seq[::-1] if end else seq)
            idss.append(ids[::-1] if end else ids)
            go = link.get((i, 1 - end))
            if go is None:
                break
            i, end = go
        seq = np.concatenate([x[:-1] for x in seqs[:-1]] + [seqs[-1]])
        return seq, np.concatenate(idss)

    for i in range(len(part)):  # (from an open end; what is left goes round)
        for end in (0, 1):
            if i not in seen and (i, end) not in link:
                out.append(follow(i, end))
    for i in range(len(part)):
        if i not in seen:
            out.append(follow(i, 0))
    return out


def corners(p, tol):
    """Douglas-Peucker: the places where a chain may turn."""
    keep = {0, len(p) - 1}
    todo = [(0, len(p) - 1)]
    if np.linalg.norm(p[0] - p[-1]) < 1e-6 and len(p) > 4:  # (a closed loop: opened at its farthest point)
        far = int(np.linalg.norm(p - p[0], axis=1).argmax())
        keep.add(far)
        todo = [(0, far), (far, len(p) - 1)]
    while todo:
        a, b = todo.pop()
        if b - a < 2:
            continue
        u = p[b] - p[a]
        q = p[a + 1 : b] - p[a]
        dev = np.linalg.norm(q - np.outer(q @ u / max(u @ u, 1e-9), u), axis=1)
        k = int(dev.argmax())
        if dev[k] > tol:
            keep.add(a + 1 + k)
            todo += [(a, a + 1 + k), (a + 1 + k, b)]
    return sorted(keep)


def line(q):
    c = q.mean(0)
    d = np.linalg.svd(q - c, full_matrices=False)[2][0]
    return c + np.outer((q - c) @ d, d)


def arc(q):
    """The nearest circle's arc, None when the points do not go round one."""
    if len(q) < 4:
        return None
    c = q.mean(0)
    R = np.linalg.svd(q - c, full_matrices=False)[2]
    x, y = ((q - c) @ R[:2].T).T
    sol = np.linalg.lstsq(np.c_[2 * x, 2 * y, np.ones(len(x))], x * x + y * y, rcond=None)[0]
    r = np.sqrt(max(sol[2] + sol[0] ** 2 + sol[1] ** 2, 0))
    d = np.c_[x - sol[0], y - sol[1]]
    size = np.linalg.norm(np.diff(q, axis=0), axis=1).sum()
    if not 1e-6 < r < 40 * size:
        return None
    phi = np.unwrap(np.arctan2(d[:, 1], d[:, 0]))
    if np.any(np.diff(phi) * (phi[-1] - phi[0]) < -1e-3) or np.ptp(phi) > 2 * np.pi + 0.01:
        return None
    return c + (unit(d) * r + sol[:2]) @ R[:2]


def rms(q, fit):
    return float(np.sqrt(((q - fit) ** 2).sum(1).mean()))


def shape(q, step, stiff=False):
    """The simplest of a straight line, a circle's arc and a free bend that holds the points -> (kind, on it, rms)"""
    one = line(q)
    err = rms(q, one)
    round_ = arc(q)
    if round_ is not None:
        e = rms(q, round_)
        if err > 1.15 * e + 0.03 * step:
            if e < 0.3 * step or len(q) < 7 or stiff:
                return "arc", round_, e
            one, err = round_, e
    if err < 0.3 * step or len(q) < 7 or stiff:
        return "line", one, err
    t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]
    basis = np.stack([(t / t[-1]) ** k for k in range(4)], 1)
    fit = basis @ np.linalg.lstsq(basis, q, rcond=None)[0]
    return "bend", fit, rms(q, fit)


def swings(q, fit, step):
    """How often the points cross from one side of their line to the other: a wave does again and again, a bend that is
    meant leaves it once and comes back."""
    d = q - fit
    if len(q) < 6:
        return 0
    side = np.linalg.svd(d, full_matrices=False)[2][:2]  # (the two ways a line can sway)
    most = 0
    for axis in side:
        x = d @ axis
        sign = 0
        turns = 0
        for k in x:
            now = int(k > 0.1 * step) - int(k < -0.1 * step)
            if now and now != sign:
                turns += sign != 0
                sign = now
        most = max(most, turns)
    return most


def turns(q, fit, at, step):
    """Whether the points turn at one of the places `at` more than their line or arc does: a real corner. Looked at from
    five steps off, where the waves have evened out."""
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]

    def angle(p, k, i, j):
        u, v = p[k] - p[i], p[j] - p[k]
        return np.degrees(np.arccos(np.clip(u @ v / max(np.linalg.norm(u) * np.linalg.norm(v), 1e-9), -1, 1)))

    for k in at:
        i, j = np.searchsorted(s, s[k] - 5.5 * step), min(np.searchsorted(s, s[k] + 5.5 * step), len(q) - 1)
        if s[k] - s[i] < 1.5 * step or s[j] - s[k] < 1.5 * step:
            continue
        if angle(q, k, i, j) - angle(fit, k, i, j) > 24:
            return True
    return False


def pieces(g, step):
    """A chain cut into its lines and arcs: cut too finely first, then two neighbours are one piece when one line or arc
    holds both as well as they were held apart. A turn made by a wave goes; a real corner stays."""
    cut = corners(g, 0.45 * step)
    part = [(a, b, shape(g[a : b + 1], step)) for a, b in zip(cut[:-1], cut[1:])]
    # waves first: as long a stretch as sways about one line, or a gentle arc, never farther than CORNER from it
    # (a tight bend is left to the careful merging below: there a corner and a wave look alike)
    i = 0
    while i < len(part) - 1:
        for j in range(min(len(part), i + 40), i + 1, -1):
            a, b = part[i][0], part[j - 1][1]
            size = np.linalg.norm(np.diff(g[a : b + 1], axis=0), axis=1).sum()
            if size < 8 * step:
                break
            both = shape(g[a : b + 1], step, True)
            first, last = unit(both[1][[1, -1]] - both[1][[0, -2]])
            if first @ last < 0.82:  # (35 degrees from end to end)
                continue
            if (
                np.linalg.norm(both[1] - g[a : b + 1], axis=1).max() < CORNER * step
                and swings(g[a : b + 1], both[1], step) >= 3
                and not turns(g[a : b + 1], both[1], [k[0] - a for k in part[i + 1 : j]], step)
            ):
                part[i:j] = [(a, b, both)]
                break
        i += 1
    while len(part) > 1:
        best = None
        for i in range(len(part) - 1):
            (a, k, one), (_, b, two) = part[i], part[i + 1]
            both = shape(g[a : b + 1], step)
            if both[0] == "bend":
                continue
            apart = np.sqrt((one[2] ** 2 * (k - a + 1) + two[2] ** 2 * (b - k + 1)) / (b - a + 2))
            worst = np.linalg.norm(both[1] - g[a : b + 1], axis=1).max()
            gain = both[2] - 1.12 * apart - 0.035 * step
            if both[0] == "arc":  # (two straight sides with a sharp turn between them are a corner, not a tight bend)
                u, v = g[k] - g[a], g[b] - g[k]
                turn = np.degrees(np.arccos(np.clip(u @ v / max(np.linalg.norm(u) * np.linalg.norm(v), 1e-9), -1, 1)))
                if turn > 38 and one[0] == two[0] == "line":
                    gain += (turn - 38) / 38 * 0.05 * step
            if (
                gain < 0
                and worst < CORNER * step
                and (best is None or gain < best[0])
                and not turns(g[a : b + 1], both[1], [k - a], step)
            ):
                best = gain, i, (a, b, both)
        if best is None:
            break
        part[best[1] : best[1] + 2] = [best[2]]
    return part


def slopes(m, n, lab):
    """The slope from one plate down to the next: a thin region, its top edge convex, its foot concave.
    -> (its faces, the edges at its foot, the angle at its top edge by face, which edges are convex)"""
    total = lab.max() + 1
    mid = m.v[m.f].mean(1)
    convex = ((n[m.b] - n[m.a]) * (mid[m.b] - mid[m.a])).sum(1) > 0
    edge = lab[m.a] != lab[m.b]

    def along(sel):
        return np.bincount(lab[m.a][sel], m.length[sel], minlength=total) + np.bincount(
            lab[m.b][sel], m.length[sel], minlength=total
        )

    up, down = along(edge & convex), along(edge & ~convex)
    around = (up + down).clip(1e-9)
    width = 2 * np.bincount(lab, m.area, minlength=total) / around
    thin = (width < 2.2 * m.step) & (around > 5 * width) & (up > 0.22 * around) & (down > 0.22 * around)
    wall = thin[lab]
    ang = m.fold(n)
    angle = np.full(len(m.f), np.nan)
    foot = edge & wall[m.a] & wall[m.b]
    for x, y in ((m.a, m.b), (m.b, m.a)):
        foot |= edge & ~convex & wall[x] & ~wall[y]
        sel = edge & convex & wall[x] & ~wall[y]
        angle[x[sel]] = ang[sel]
    return wall, foot, angle, convex


class Run:
    """A line or an arc of an outline: its vertices, where they were (teeth off) and where they go."""

    def __init__(self, seq, was, kind, goal):
        self.seq, self.was, self.kind, self.goal = seq, was, kind, goal
        self.size = float(np.linalg.norm(np.diff(was, axis=0), axis=1).sum())


class Outline:
    """A plate's edge, whole: its vertices, its edges, the faces on its two sides and its runs."""

    def __init__(self, m, seq, ids, runs):
        self.seq, self.ids, self.runs = seq, ids, runs
        self.closed = seq[0] == seq[-1]
        # (a face is on the left when it has the edge in the chain's own direction)
        fa = m.f[m.a[ids]]
        k = (fa == seq[:-1][:, None]).argmax(1)
        ahead = fa[np.arange(len(ids)), (k + 1) % 3] == seq[1:]
        self.left = np.where(ahead, m.a[ids], m.b[ids])
        self.right = np.where(ahead, m.b[ids], m.a[ids])


def outlines(m, n, lab, wall, foot, convex, ink=0.0):
    """-> (outlines, small: vertices of outlines too small to be a plate's - a rivet, a pit, a small hole, feet: the
    runs along the foot of a slope: the second line of a seam, as straight as its first)"""
    edge = lab[m.a] != lab[m.b]
    border = np.flatnonzero(edge & ~foot)
    raw = m.fold(m.n)
    seen = raw + np.where(edge, ink, 0.0)  # (a painted line speaks for a border the shape has too, never for one it has not)
    # what the surface folds anyway around there: a round rim turns as much beside the border as on it
    e = m.e[~edge]
    vert = np.zeros(len(m.v))
    np.add.at(vert, e.ravel(), np.repeat(raw[~edge], 2))
    vert /= np.bincount(e.ravel(), minlength=len(m.v)).clip(1)
    small = np.zeros(len(m.v), bool)
    found = []
    for seq, ids in chains(m.e[border]):
        own = border[ids]
        if seq[0] == seq[-1] and np.ptp(m.v[seq], axis=0).max() < 6.5 * m.step:
            small[seq] = True
            continue
        w = m.length[own]
        here = smooth_along(np.cumsum(w) - w / 2, seen[own], w, 1.5 * m.step)
        beside = 1.35 * smooth_along(np.cumsum(w) - w / 2, vert[m.e[own]].mean(1), w, 1.5 * m.step)
        clear = (here > SHARP) & (here > beside) | wall[m.a[own]] | wall[m.b[own]]
        found.append((seq, own, (w * clear).sum() >= 0.4 * w.sum()))
    # a faint stretch that carries a clear edge on, end to end, is the same edge where it has melted
    ends = defaultdict(list)

    def leaving(seq):
        p = m.v[seq[: min(len(seq), 6)]]
        return unit((p[-1] - p[0])[None])[0]

    for seq, _, good in found:
        if good:
            ends[int(seq[0])].append(leaving(seq))
            ends[int(seq[-1])].append(leaving(seq[::-1]))
    # the foot of a slope runs beside its top edge: not an edge of its own
    top = [m.v[seq] for seq, own, good in found if good and (m.length[own] * convex[own]).sum() > 0.6 * m.length[own].sum()]
    crest = cKDTree(np.vstack(top)) if top else None
    take = []
    low = [np.flatnonzero(foot & (wall[m.a] != wall[m.b]))]
    for seq, own, good in found:
        if crest and (m.length[own] * convex[own]).sum() < 0.4 * m.length[own].sum():
            mid = m.v[m.e[own]].mean(1)
            if np.average(crest.query(mid)[0] < 2.8 * m.step, weights=m.length[own]) > 0.6:
                low.append(own)
                continue
        if not good:
            on = [any(d @ leaving(x) < -0.8 for d in ends[int(x[0])]) for x in (seq, seq[::-1])]
            good = all(on) and np.average(seen[own], weights=m.length[own]) > 0.45 * SHARP
        if good:
            take.append(own)
    if not take:
        return [], small, []
    keep = bridges(m, np.sort(np.concatenate(take)))
    out = []
    # what lies around: plain surface and borders the scan does not fold at - many of those, and the shape is a grown one
    plain = np.flatnonzero(~edge)
    mid = m.v[m.e].mean(1)
    calm = cKDTree(mid[plain])
    faint = np.setdiff1d(border, keep)
    noise = cKDTree(mid[faint]) if len(faint) else None
    firm = cKDTree(mid[keep])

    def near(tree, ids, points, reach):
        got = [np.array(x, int) for x in tree.query_ball_point(points, reach * m.step)] if tree else []
        return ids[np.unique(np.concatenate(got))] if got and sum(map(len, got)) else ids[:0]

    for seq, ids in strokes(m, keep, convex):
        own = keep[ids]
        if m.length[own].sum() < 2 * m.step:
            continue
        g = m.v[seq].copy()  # (its teeth smoothed first: a corner is a turn of the line, not of a triangle)
        for _ in range(3):
            g[1:-1] = 0.5 * g[1:-1] + 0.25 * (g[:-2] + g[2:])
        part = pieces(g, m.step)
        runs = [Run(seq[a : b + 1], g[a : b + 1], kind, fit) for a, b, (kind, fit, _) in part]
        size = sum(r.size for r in runs)
        around = near(calm, plain, m.v[seq], 2.5)
        around = np.average(raw[around], weights=m.length[around]) if len(around) else 1.0
        ratio = np.average(seen[own], weights=m.length[own]) / max(around, 1.0)
        long = size / m.step
        grown = m.length[near(noise, faint, m.v[seq], 4)].sum() / m.length[near(firm, keep, m.v[seq], 4)].sum().clip(1e-9)
        if seq[0] == seq[-1] and np.ptp(m.v[seq], axis=0).max() < 6.5 * m.step:
            small[seq] = True
            continue
        if (
            (len(runs) > 2 and long < 2.6 * len(runs))  # (turns all the way)
            or ratio < (1.35 if long > 10 else 1.6)
            or long < 3.2
            or (grown > 0.9 and not (long > 14 and ratio > 2.2))
        ):
            continue
        for a, b in parted(m, own, part, runs, wall):
            i, j = part[a][0], part[b][1]
            out.append(Outline(m, seq[i : j + 1], own[i:j], runs[a : b + 1]))
    meet([r for o in out for r in o.runs])
    feet = []
    if out:
        crest = cKDTree(np.vstack([m.v[o.seq] for o in out]))
        low = np.setdiff1d(np.unique(np.concatenate(low)), np.concatenate([o.ids for o in out]))
        low = low[crest.query(m.v[m.e[low]].mean(1))[0] < 2.8 * m.step]
        for seq, ids in strokes(m, low, convex) if len(low) else []:
            size = m.length[low[ids]].sum()
            if size < 4 * m.step:
                continue
            g = m.v[seq].copy()
            for _ in range(3):
                g[1:-1] = 0.5 * g[1:-1] + 0.25 * (g[:-2] + g[2:])
            part = pieces(g, m.step)
            if size > 2.6 * m.step * len(part):
                feet += [Run(seq[a : b + 1], g[a : b + 1], kind, fit) for a, b, (kind, fit, _) in part]
        meet(feet)
    return out, small, feet


def bridges(m, keep):
    """An edge that stops and goes on a little way farther in the same direction: the edges in between, where the scan has
    nothing left of it."""
    seq = chains(m.e[keep])
    many = np.bincount(m.e[keep].ravel(), minlength=len(m.v))
    ends = []
    for ids, own in seq:
        if ids[0] == ids[-1] or m.length[keep[own]].sum() < 5 * m.step:
            continue
        for x in (ids, ids[::-1]):
            if many[x[0]] == 1:
                back = m.v[x[: min(len(x), 9)]]
                ends.append((int(x[0]), unit((back[0] - back[-1])[None])[0]))
    out = []
    pairs = []
    for i, (a, u) in enumerate(ends):
        for b, w in ends[i + 1 :]:
            d = m.v[b] - m.v[a]
            gap = np.linalg.norm(d)
            if m.step < gap < 12 * m.step and u @ d > 0.93 * gap and -(w @ d) > 0.93 * gap:
                pairs.append((gap, a, b))
    used = set()
    for gap, a, b in sorted(pairs):
        if a in used or b in used:
            continue
        d = (m.v[b] - m.v[a]) / gap
        rel = m.v[m.e].mean(1) - m.v[a]
        t = rel @ d
        off = np.linalg.norm(rel - t[:, None] * d, axis=1)
        near = np.flatnonzero((off < 2.5 * m.step) & (t > -m.step) & (t < gap + m.step))
        if not len(near):
            continue
        cost = m.length[near] * (1 + 4 * (off[near] / m.step) ** 2)
        graph = csr_matrix((cost, (m.e[near, 0], m.e[near, 1])), shape=(len(m.v),) * 2)
        far, prev = dijkstra(graph, directed=False, indices=a, return_predecessors=True)
        if not np.isfinite(far[b]):
            continue
        used |= {a, b}
        path = [b]
        while path[-1] != a:
            path.append(int(prev[path[-1]]))
        out += [(min(x, y), max(x, y)) for x, y in zip(path[:-1], path[1:])]
    if not out:
        return keep
    want = {e: None for e in out}
    more = [i for i, e in enumerate(map(tuple, m.e.tolist())) if e in want]
    return np.union1d(keep, np.array(more, int))


def beside(m, outs, reach):
    """For every outline the faces on its left and on its right, as far as `reach`, never across an outline."""
    shut = np.zeros(len(m.e), bool)
    for o in outs:
        shut[o.ids] = True
    k = len(m.f)
    a, b = m.a[~shut], m.b[~shut]
    graph = csr_matrix((np.ones(2 * len(a), np.int8), (np.r_[a, b], np.r_[b, a])), shape=(k, k))
    mid = m.v[m.f].mean(1)
    tree = cKDTree(mid)
    out = []
    for o in outs:
        near = np.unique(np.concatenate([np.array(x, int) for x in tree.query_ball_point(m.v[o.seq], reach)] + [o.left, o.right]))
        lab = connected_components(graph[near][:, near], directed=False)[1]
        left, right = (np.unique(lab[np.searchsorted(near, x)]) for x in (o.left, o.right))
        both = np.intersect1d(left, right)
        if len(both):  # (joined around the outline's end: each face to the side it is nearer to)
            seeds = np.r_[o.left, o.right]
            d = cKDTree(mid[seeds]).query(mid[near])[1]
            mine = d < len(o.left)
            sel = np.isin(lab, both)
            out.append((near[sel & mine | np.isin(lab, np.setdiff1d(left, both))],
                        near[sel & ~mine | np.isin(lab, np.setdiff1d(right, both))]))
        else:
            out.append((near[np.isin(lab, left)], near[np.isin(lab, right)]))
    return out


def parted(m, own, part, runs, wall):
    """An outline that turns a sharp corner from a plain fold into a step is two edges: -> [first run, last run] of each."""
    slope = (wall[m.a[own]] | wall[m.b[own]]) * m.length[own]
    share = [(slope[a:b].sum(), m.length[own[a:b]].sum()) for a, b, _ in part]
    cut = [0]
    for i in range(1, len(part)):
        before, after = runs[i - 1].goal, runs[i].goal
        u, v = before[-1] - before[max(0, len(before) - 4)], after[min(3, len(after) - 1)] - after[0]
        turn = np.degrees(np.arccos(np.clip(u @ v / max(np.linalg.norm(u) * np.linalg.norm(v), 1e-9), -1, 1)))
        if turn < 35:
            continue
        one, two = share[cut[-1] : i], share[i:]
        x, y = (sum(k[0] for k in side) / max(sum(k[1] for k in side), 1e-9) for side in (one, two))
        if abs(x - y) > 0.45 and min(x, y) < 0.25:
            cut.append(i)
    return [(a, b - 1) for a, b in zip(cut, cut[1:] + [len(part)])]


def meet(runs):
    """Runs that share an end get one end point; each leans over to it along its whole length, so a line stays one."""
    ends = defaultdict(list)
    for r in runs:
        for k in (0, -1):
            ends[int(r.seq[k])].append((r.goal[k].copy(), r.size))
    for r in runs:
        t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(r.was, axis=0), axis=1))]
        t = (t / max(t[-1], 1e-9))[:, None]
        to = []
        for k in (0, -1):
            pts = ends[int(r.seq[k])]
            to.append(np.average([p for p, _ in pts], axis=0, weights=[w for _, w in pts]) - r.goal[k])
        r.goal = r.goal + to[0] * (1 - t) + to[1] * t


def studs(m, q, n, on):
    """Vertices of small compact bumps the fairing took away (rivets, pits): kept as they are."""
    vn = np.zeros_like(m.v)
    np.add.at(vn, m.f.ravel(), np.repeat(n * m.area[:, None], 3, axis=0))
    off = np.abs(((m.v - q) * unit(vn)).sum(1))
    seed = (off > 0.09 * m.step) & ~on
    ok = seed[m.e].all(1)
    lab = connected_components(
        coo_matrix((np.ones(ok.sum()), m.e[ok].T), shape=(len(m.v),) * 2), directed=False
    )[1]
    keep = np.zeros(len(m.v), bool)
    ids = np.flatnonzero(seed)
    for k in np.unique(lab[ids]):
        s = ids[lab[ids] == k]
        size = np.ptp(m.v[s], axis=0).max() if len(s) > 1 else 0.0
        if 3 <= len(s) <= 40 and size < 3.2 * m.step and off[s].max() > 0.16 * m.step:
            keep[s] = True
    if keep.any():  # (and the ring around them)
        ring = keep.copy()
        ring[m.e[keep[m.e].any(1)].ravel()] = True
        keep = ring & ~on
    return keep


def solve(m, n, lab, outs, feet, small, wall):
    count = len(m.v)
    goal = defaultdict(list)
    on = np.zeros(count, bool)
    for o in outs:
        on[o.seq] = True
        for r in o.runs:
            for i, p in zip(r.seq.tolist(), r.goal):
                goal[i].append(p)
    if not goal:
        return m.v.copy(), small
    for r in feet:  # (an edge both lines share stays with the first)
        for i, p in zip(r.seq.tolist(), r.goal):
            if not on[i]:
                goal[i].append(p)
    on[[i for i in goal]] = True
    ids = np.array(sorted(goal), int)
    target = np.array([np.mean(goal[i], 0) for i in ids])
    i, j = np.vstack([m.e, m.e[:, ::-1]]).T
    w = 1 / np.linalg.norm(m.v[i] - m.v[j], axis=1).clip(0.08 * m.step)
    W = csr_matrix((w, (i, j)), shape=(count, count))
    lap = (diags(np.ones(count)) - diags(1 / np.asarray(W.sum(1)).ravel().clip(1e-9)) @ W).tocsr()
    second = (lap @ lap).tocsr()
    pull = csr_matrix((np.full(len(ids), 6.0), (np.arange(len(ids)), ids)), shape=(len(ids), count))
    # (faired beside the outlines only: farther off a rivet, a ridge, a dent is the piece's own)
    far = cKDTree(m.v[on]).query(m.v, workers=2)[0] / m.step
    ease = np.clip((far - 1.2) / 1.8, 0, 1)
    slope = np.zeros(count, bool)  # (a slope is carried along as it is: its own shape is set later)
    slope[m.f[wall].ravel()] = True
    # (so are the small plates: a rib, a frame, a vent is all edge, nothing of it would be left by fairing)
    size = np.bincount(lab, m.area)
    slope[m.f[size[lab] < LITTLE * m.step**2].ravel()] = True

    def run(kept):
        free = ~on & ~kept & ~slope
        with_ = np.flatnonzero((slope | kept) & ~on)
        data = np.where(on, 0.05, 0.35 + 5.65 * ease**2)
        data[slope & ~on] = 0.12
        data[kept] = 1.5
        data[m.loose] = 50
        D = diags(data)
        A = vstack([second[np.flatnonzero(free)] * 2.2, lap[with_] * 2.0, D, pull]).tocsr()
        b = np.vstack([np.zeros((free.sum(), 3)), 2.0 * (lap[with_] @ m.v), D @ m.v, 6.0 * target])
        lu = splu(
            (A.T @ A).tocsc(),
            permc_spec="MMD_AT_PLUS_A",
            options=dict(SymmetricMode=True),
            diag_pivot_thresh=0.0,
        )
        rhs = A.T @ b
        return np.stack([lu.solve(rhs[:, k]) for k in range(3)], 1)

    kept = small & ~on
    q = run(kept)
    kept |= studs(m, q, n, on | slope)
    if kept.any():
        q = run(kept)
    return safe(m, m.v, q, m.f, n, REACH * m.step), kept


def safe(m, v, q, f, n, reach, sliver=None):
    """No face turned over: the move is taken back around one that would be. sliver: twice the area under which a face is
    of no account, one number for each."""
    d = q - v
    d *= np.minimum(1, reach / np.linalg.norm(d, axis=1).clip(1e-9))[:, None]
    start = normals(v, f)
    fine = (unit(start) * n).sum(1) > 0.15  # (one the scan already had folded over is not ours to mend)
    size = np.linalg.norm(start, axis=1)
    for _ in range(30):
        now = normals(v + d, f)
        bad = fine & (((unit(now) * n).sum(1) < 0.05) | (np.linalg.norm(now, axis=1) < 0.02 * size))
        if sliver is not None:
            bad &= np.linalg.norm(now, axis=1) > sliver
        if not bad.any():
            return v + d
        d[np.unique(f[bad])] *= 0.6
    d[np.unique(f[bad])] = 0
    return v + d


class Frame:
    """Coordinates beside an outline: t along it, s across (toward the lower plate), h up from it."""

    def __init__(self, points, up, side, closed):
        d = np.diff(points, axis=0)
        keep = np.r_[True, np.linalg.norm(d, axis=1) > 1e-6]
        self.p, up = points[keep], up[keep]
        d = np.diff(self.p, axis=0)
        self.len = np.linalg.norm(d, axis=1)
        self.T = d / self.len[:, None]
        self.at = np.r_[0, np.cumsum(self.len)]
        mid = unit(up[1:] + up[:-1])
        self.N = unit(mid - self.T * (mid * self.T).sum(1)[:, None])
        self.S = np.cross(self.T, self.N) * side
        self.closed = closed

    def of(self, x):
        rel = x[:, None] - self.p[:-1][None]
        t = np.clip((rel * self.T[None]).sum(2), 0, self.len[None])
        gap = np.linalg.norm(rel - t[:, :, None] * self.T[None], axis=2)
        k = gap.argmin(1)
        i = np.arange(len(x))
        foot = self.p[k] + self.T[k] * t[i, k][:, None]
        s = ((x - foot) * self.S[k]).sum(1)
        h = ((x - foot) * self.N[k]).sum(1)
        # (past a corner the two sides' lines are carried on until they meet: a corner of the slope is a corner too)
        for end, j in ((t[i, k] <= 1e-9, k - 1), (t[i, k] >= self.len[k] - 1e-9, k + 1)):
            if self.closed:
                j = j % len(self.T)
            ok = end & (j >= 0) & (j < len(self.T))
            other = ((x[ok] - foot[ok]) * self.S[j[ok]]).sum(1)
            s[ok] = np.where(s[ok] > 0, np.maximum(s[ok], other), s[ok])
        # (beyond an open end: not beside the outline any more)
        past = np.zeros(len(x), bool)
        if not self.closed:
            over = ((x - self.p[0]) * -self.T[0]).sum(1), ((x - self.p[-1]) * self.T[-1]).sum(1)
            past = ((k == 0) & (over[0] > 0.3 * abs(s))) | ((k == len(self.T) - 1) & (over[1] > 0.3 * abs(s)))
        return self.at[k] + t[i, k], s, h, k, foot, past


def smooth_along(at, value, weight, sigma):
    w = np.exp(-0.5 * ((at[:, None] - at[None]) / sigma) ** 2) * weight[None]
    return (w @ value) / w.sum(1).clip(1e-9)


def narrow(frame, side, o, outs, q, step):
    """Whether another line runs along this one, on its lower side, closer than three steps for most of the way."""
    lo, hi = frame.p.min(0) - 4 * step, frame.p.max(0) + 4 * step
    seen = []
    for other in outs:
        x = q[other.seq]
        x = x[((x > lo) & (x < hi)).all(1)]
        if not len(x):
            continue
        t, s, h, _, _, past = frame.of(x)
        ok = ~past & (s * side > 0.6 * step) & (s * side < 3.1 * step) & (abs(h) < 2.5 * step)
        if other is not o and ok.sum() < 3:
            continue
        seen.append(t[ok])
    if o.closed:
        own = np.r_[0, np.cumsum(np.linalg.norm(np.diff(frame.p, axis=0), axis=1))]
        near = across(frame, frame.p, own, np.zeros(len(own)), step) < 3.1
        if near.mean() > 0.5:
            return True
    seen = np.concatenate(seen) if seen else np.zeros(0)
    cells = max(4, int(frame.at[-1] / (1.5 * step)))
    got = np.zeros(cells, bool)
    got[np.clip((seen / frame.at[-1] * cells).astype(int), 0, cells - 1)] = True
    return bool(got.mean() > 0.5)


def across(frame, x, t, r, step):
    """How far (steps) the same outline's other side is: the floor of a recess lies between two of them."""
    whole = frame.at[-1]
    out = np.full(len(x), 9.0)
    for k in range(0, len(x), 2000):
        d = np.linalg.norm(x[k : k + 2000, None] - frame.p[None], axis=2)
        gap = np.abs(t[k : k + 2000, None] - frame.at[None])
        if frame.closed:
            gap = np.minimum(gap, whole - gap)
        d[gap < np.maximum(3 * step, 2.2 * step * r[k : k + 2000, None].clip(0))] = 9 * step
        out[k : k + 2000] = d.min(1).clip(0, 9 * step) / step
    return out


class Work:
    """The mesh while feet are cut into it: every face knows the face it came from and where its corners lie on it."""

    def __init__(self, q, f, lab, hard):
        self.v = [q]
        self.count = len(q)
        self.f = f.copy()
        self.lab = lab.copy()
        self.origin = np.arange(len(f))
        self.bary = np.tile(np.eye(3), (len(f), 1, 1))
        self.hard = hard

    @property
    def q(self):
        if len(self.v) > 1:
            self.v = [np.vstack(self.v)]
        return self.v[0]

    def cut(self, cuts):
        """cuts: {(i, j) with i < j: where between them} -> {(i, j): the new vertex}; every face at a cut edge is split."""
        if not cuts:
            return {}
        q = self.q
        new = {}
        pts = []
        for (i, j), t in cuts.items():
            new[i, j] = self.count + len(pts)
            pts.append(q[i] * (1 - t) + q[j] * t)
        self.count += len(pts)
        self.v = [np.vstack([q, pts])]
        touched = np.zeros(self.count, bool)
        touched[[k for e in new for k in e]] = True
        drop, faces, labels, origin, bary = [], [], [], [], []
        for k in np.flatnonzero(touched[self.f].sum(1) >= 2):
            f, b = self.f[k].tolist(), self.bary[k]
            ring, spot, cutat = [], [], []
            for c in range(3):
                i, j = f[c], f[(c + 1) % 3]
                ring.append(i)
                spot.append(b[c])
                key = (i, j) if i < j else (j, i)
                if key in new:
                    t = cuts[key] if i < j else 1 - cuts[key]
                    cutat.append(len(ring))
                    ring.append(new[key])
                    spot.append(b[c] * (1 - t) + b[(c + 1) % 3] * t)
            if not cutat:
                continue
            drop.append(k)
            m = len(ring)
            if len(cutat) == 1:
                a = cutat[0]
                tri = [(a, (a + 1) % m, (a + 2) % m), (a, (a + 2) % m, (a + 3) % m)]
            elif len(cutat) == 2:
                # the corner between the two cuts, then the four-sided rest by its shorter diagonal
                a, z = cutat
                if (a + 2) % m != z:
                    a, z = z, a
                r = [z, (z + 1) % m, (z + 2) % m, a]
                P = self.v[0][[ring[x] for x in r]]
                tri = [(a, (a + 1) % m, z)]
                if np.linalg.norm(P[0] - P[2]) < np.linalg.norm(P[1] - P[3]):
                    tri += [(r[0], r[1], r[2]), (r[0], r[2], r[3])]
                else:
                    tri += [(r[0], r[1], r[3]), (r[1], r[2], r[3])]
            else:
                tri = [(1, 2, 3), (3, 4, 5), (5, 0, 1), (1, 3, 5)]
            for x in tri:
                faces.append([ring[c] for c in x])
                bary.append([spot[c] for c in x])
                labels.append(self.lab[k])
                origin.append(self.origin[k])
        keep = np.ones(len(self.f), bool)
        keep[drop] = False
        self.f = np.vstack([self.f[keep], np.array(faces, int).reshape(-1, 3)])
        self.lab = np.r_[self.lab[keep], np.array(labels, int)]
        self.origin = np.r_[self.origin[keep], np.array(origin, int)]
        self.bary = np.concatenate([self.bary[keep], np.array(bary, float).reshape(-1, 3, 3)])
        for (i, j), k in new.items():
            if (i, j) in self.hard:
                self.hard.discard((i, j))
                self.hard.update([(min(i, k), max(i, k)), (min(j, k), max(j, k))])
        return new


def profiles(m, n, q, lab, outs, feet, angle, wall, convex):
    """One even slope along each outline. -> (Work with the feet cut in, the surface's new places, how many slopes)"""
    step = m.step
    hard = set()
    for o in outs:
        for a, b in m.e[o.ids].tolist():
            hard.add((a, b))
    work = Work(q, m.f, lab, hard)
    side = beside(m, outs, (WIDE + 0.6) * step)
    found = []
    for o, pair in zip(outs, side):
        line_ = q[o.seq]
        size = np.linalg.norm(np.diff(line_, axis=0), axis=1).sum()
        if size < 4 * step:
            continue
        # up: the two plates' normals a little way off the outline
        up = np.zeros_like(line_)
        lean = []
        flat = []  # (the faces that lie as their plate does: a slope that has run out wide is not the plate's level)
        for ids in pair:
            ids = ids[~wall[ids]]
            if not len(ids):
                lean = []
                break
            d = np.linalg.norm(line_[:, None] - q[m.f[ids]].mean(1)[None], axis=2) / step
            w = np.exp(-0.5 * (d / 1.5) ** 2) * m.area[ids][None] + 1e-12
            lean.append(unit(w @ n[ids]))
            up += lean[-1]
            w = np.exp(-0.5 * ((d - 3.2) / 1.0) ** 2) * m.area[ids][None] + 1e-12
            lies = (n[ids] * unit(w @ n[ids])[d.argmin(0)]).sum(1) > 0.96
            flat.append((ids[lies], ids[~lies]) if lies.sum() > 8 else (ids, ids[:0]))
        bend = float(np.median(np.degrees(np.arccos((lean[0] * lean[1]).sum(1).clip(-1, 1))))) if lean else 180.0
        if bend > LEVEL:
            continue
        good = np.linalg.norm(up, axis=1) > 0.2
        if good.sum() < 0.5 * len(up):
            continue
        at = np.r_[0, np.cumsum(np.linalg.norm(np.diff(line_, axis=0), axis=1))]
        up = unit(np.stack([smooth_along(at, up[:, k], good.astype(float), 2 * step) for k in range(3)], 1))
        frame = Frame(line_, up, 1.0, o.closed)
        verts = np.unique(m.f[np.concatenate(pair)])
        t, s, h, k, _, past = frame.of(q[verts])
        level = {}
        grid = np.linspace(0, at[-1], max(3, int(at[-1] / step) + 1))
        for z in (0, 1):
            mine = np.zeros(len(m.v), bool)
            mine[m.f[flat[z][0]].ravel()] = True
            mine[m.f[flat[z][1]].ravel()] = False
            mine[o.seq] = False
            ok = mine[verts] & ~past & (abs(h) < 2.5 * step)
            sign = np.sign(np.median(s[ok])) if ok.any() else 0
            ok &= (s * sign > 0.9 * step) & (s * sign < 3.4 * step)
            ok[ok] = across(frame, q[verts][ok], t[ok], s[ok] * sign / step, step) > 0.9 * s[ok] * sign / step
            if sign == 0 or ok.sum() < 6:
                break
            w = np.exp(-0.5 * ((grid[:, None] - t[ok][None]) / (1.6 * step)) ** 2) + 1e-4
            x, y = s[ok] / step, h[ok]
            slope0 = np.polyfit(x, y, 1)[0]
            r = y - slope0 * x
            mx = (w @ x) / w.sum(1)
            mr = (w @ r) / w.sum(1)
            tilt = ((w * (x[None] - mx[:, None]) * (r[None] - mr[:, None])).sum(1)) / (
                (w * (x[None] - mx[:, None]) ** 2).sum(1) + 0.6 * w.sum(1)
            )
            level[z] = sign, mr - tilt * mx, slope0 + tilt  # (height at the line, tilt per step across)
        if len(level) < 2 or level[0][0] == level[1][0]:
            continue
        drop = level[0][1] - level[1][1]
        hi, lo = (1, 0) if np.median(drop) < 0 else (0, 1)
        drop = abs(drop) * np.sign(drop * np.median(drop))
        if narrow(frame, level[lo][0], o, outs, q, step):  # (a groove: its cross-section is one thing, see sweep)
            continue
        plate = np.bincount(lab[(o.left, o.right)[hi]]).argmax()
        found.append(dict(o=o, frame=Frame(line_, up, level[lo][0], o.closed), hi=pair[hi], lo=pair[lo], plate=int(plate), low=lo, bend=bend, drop=drop, grid=grid,
                           hiat=level[hi][1], loat=level[lo][1], lotilt=level[lo][2] * level[lo][0], size=size))
    # one angle for the whole element, from its slopes where the scan has them
    steep = defaultdict(list)
    for b in found:
        ids = b["o"].ids
        for f in np.r_[m.a[ids], m.b[ids]]:
            if wall[f] and np.isfinite(angle[f]):
                steep[b["plate"]].append(angle[f])
    every = [x for l in steep.values() for x in l]
    usual = float(np.median(every)) if every else 55.0
    done = []
    for b in found:
        high = np.median(b["drop"])
        # (an outline that steps down over most of its length: a slope; one that does not is a plain fold)
        # (the more of the slope the scan still shows, the less steady the measured drop has to be)
        ids = b["o"].ids
        real = np.average(wall[m.a[ids]] | wall[m.b[ids]], weights=m.length[ids])
        if b["bend"] > 18 and real < 0.6:  # (two plates that meet at an angle: a crease)
            continue
        if high < STEP * step or np.mean(b["drop"] > 0.35 * high) < (0.5 if real > 0.5 else 0.8):
            continue
        # (a fold is not a step: somewhere along it the scan must have a slope, or the two plates lie well apart)
        if real < 0.15 and high < 0.45 * step or b["o"].closed and real < 0.4:
            continue
        # (a slope goes down from a convex edge, on the lower side: a foot whose top edge was missed is not one)
        w = m.length[ids]
        above, below = (np.average(wall[x], weights=w) for x in ((b["o"].left, b["o"].right), (b["o"].right, b["o"].left))[b["low"] == 0])
        if np.average(convex[ids], weights=w) < 0.55 or above > below + 0.15:
            continue
        l = steep.get(b["plate"], [])
        ang = np.clip(np.median(l) if len(l) >= 6 else usual, 38, 78)
        # one height; a plate that truly lifts off toward one end keeps that, evenly
        slow = smooth_along(b["grid"], b["drop"], np.ones(len(b["grid"])), max(6 * step, 0.3 * b["size"]))
        b["high"] = np.full(len(slow), high) if np.ptp(slow) < 0.55 * step else slow.clip(0.5 * high)
        off = np.abs(b["drop"] - np.interp(b["grid"], b["grid"], b["high"]))
        if np.percentile(off, 85) > max(0.45 * step, 0.75 * high):
            continue
        b["wide"] = float(np.clip(high / np.tan(np.radians(ang)), 0.16 * step, 2.6 * step))
        # the foot: where the surface beside the outline is `wide` away from it
        near = np.zeros(work.count, bool)
        mine = np.isin(work.origin, b["lo"])
        near[work.f[mine].ravel()] = True
        q = work.q
        box = (q > b["frame"].p.min(0) - 3 * step).all(1) & (q < b["frame"].p.max(0) + 3 * step).all(1)
        ids = np.flatnonzero(near & box)
        t, s, h, k, foot, past = b["frame"].of(q[ids])
        ok = ~past & (abs(h) < 2.2 * step) & (s > -0.4 * step) & (s < 3 * step)
        phi = np.full(work.count, np.nan)
        phi[ids[ok]] = s[ok] - b["wide"]
        online = np.zeros(work.count, bool)
        online[b["o"].seq] = True
        phi[online] = -b["wide"]
        snap = (abs(phi) < 0.22 * min(b["wide"], step)) & ~online
        other = np.zeros(work.count, bool)
        for i, j in work.hard:
            other[i] = other[j] = True
        snap &= ~other
        phi[snap] = 0
        f = work.f[mine]
        e = np.unique(np.sort(np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1), axis=0)
        p0, p1 = phi[e[:, 0]], phi[e[:, 1]]
        with np.errstate(invalid="ignore"):
            hit = p0 * p1 < 0
        cuts = {(int(i), int(j)): float(x / (x - y)) for (i, j), x, y in zip(e[hit], p0[hit], p1[hit])}
        new = work.cut(cuts)
        b["foot"] = np.r_[np.flatnonzero(snap), np.array(list(new.values()), int)].astype(int)
        zero = np.zeros(work.count, bool)
        zero[b["foot"]] = True
        f = work.f[np.isin(work.origin, b["lo"])]
        e = np.unique(np.sort(np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1), axis=0)
        b["rim"] = e[zero[e].all(1)]
        done.append(b)
    # the surface: every vertex beside an outline goes to that outline's profile, less and less toward another outline
    spots = np.vstack([m.v[:0]] + [work.q[o.seq] for o in outs])
    owner = np.concatenate([np.full(len(o.seq), i) for i, o in enumerate(outs)] or [np.zeros(0, int)])
    number = {id(o): i for i, o in enumerate(outs)}
    q = work.q
    move = np.zeros_like(q)
    total = np.zeros(len(q))
    held = []
    for b in done:
        fr = b["frame"]
        moves = []
        for z, low in ((b["hi"], False), (b["lo"], True)):
            mine = np.zeros(len(q), bool)
            mine[work.f[np.isin(work.origin, z)].ravel()] = True
            if low:
                mine[b["o"].seq] = False
            box = (q > fr.p.min(0) - WIDE * step).all(1) & (q < fr.p.max(0) + WIDE * step).all(1)
            ids = np.flatnonzero(mine & box)
            t, s, h, k, foot, past = fr.of(q[ids])
            foot_ = np.isin(ids, b["foot"])
            r = np.where(low, s, -s) / step
            ok = (~past | foot_) & (abs(h) < 2.5 * step) & (r > -0.4) & (r < WIDE)
            ids, t, s, h, k, r = ids[ok], t[ok], s[ok], h[ok], k[ok], r[ok]
            fade = np.clip(1 - r / WIDE, 0, 1)
            fade = fade * fade * (3 - 2 * fade)
            others = spots[owner != number[id(b["o"])]]
            room = across(fr, q[ids], t, r, step)
            if len(others) and len(ids):
                room = np.minimum(room, cKDTree(others).query(q[ids], distance_upper_bound=9 * step)[0].clip(0, 9 * step) / step)
            fade = fade * np.clip((room - 0.3) / (r.clip(0) + 0.6), 0, 1)
            top = np.median(b["hiat"])
            high = np.interp(t, b["grid"], b["high"])
            if low:
                base = np.interp(t, b["grid"], b["loat"]) + np.interp(t, b["grid"], b["lotilt"]) * r
                mix = np.clip((r - 1.2) / 1.0, 0, 1)
                level = base * (1 - mix) + h * mix
                want = level + (np.interp(t, b["grid"], b["drop"]) - high) * fade
                want += (top - np.interp(t, b["grid"], b["hiat"])) * fade
                on = r < b["wide"] / step
                want = np.where(on, top - high * np.clip(s / b["wide"], 0, 1), want)
                want = np.where(foot_[ok], top - high, want)
                side = np.where(foot_[ok], b["wide"] - s, 0)
            else:  # (the upper plate's own edge: level up to the line, not rounded off before it)
                want = h + (top - np.interp(t, b["grid"], b["hiat"])) * fade
                edge = np.clip(1 - r / 1.0, 0, 1)
                want = want * (1 - edge) + top * edge
                side = 0 * s
            d = fr.N[k] * (want - h)[:, None] + fr.S[k] * side[:, None]
            w = np.exp(-((r.clip(0) / 0.8) ** 2)) + 0.02
            w = np.where(foot_[ok], 30, w)
            moves.append((ids, d, w, np.abs(want - h)[(r > -0.1) & (r < 2.2)]))
        size = np.concatenate([x[3] for x in moves])
        if len(size) and np.percentile(size, 88) > max(0.55 * step, 0.35 * float(np.median(b["high"]))):
            held.append(id(b))  # (it would bend the piece: the straight edge alone is kept)
            continue
        for ids, d, w, _ in moves:
            move[ids] += d * w[:, None]
            total[ids] += w
    done = [b for b in done if id(b) not in held]
    move /= total.clip(1e-9)[:, None]
    for b in done:
        work.hard.update(map(tuple, b["rim"].tolist()))
    # (where no even slope was made the scan's own foot is an edge too)
    made = cKDTree(np.vstack([m.v[b["o"].seq] for b in done])) if done else None
    for r in feet:
        if made is None or np.median(made.query(m.v[r.seq])[0]) > 2.8 * step:
            work.hard.update((int(min(i, j)), int(max(i, j))) for i, j in zip(r.seq[:-1], r.seq[1:]))
    q = safe(m, q, q + move, work.f, n[work.origin], 1.6 * step)
    return work, q, done


def texels(a, raw, faces, uv, step):
    """The texture on the surface: a point (mm) and how much darker than its surroundings, for every texel in use."""
    import cv2
    from scipy.ndimage import distance_transform_edt

    from asset import raster

    h, w = a.maps[0].shape[:2]
    xyz = raster(raw.astype(float) * 1000, faces, uv * [w, h] - 0.5, h, w)
    ok = np.isfinite(xyz[:, :, 0])
    if ok.sum() < 1000:
        return None
    gap = np.linalg.norm(xyz[:, 1:] - xyz[:, :-1], axis=2)
    size = float(np.nanmedian(gap[gap > 0]))
    wide = int(np.clip(1.1 * step / size, 5, 41)) | 1
    light = cv2.cvtColor(a.maps[0], cv2.COLOR_RGB2LAB)[:, :, 0]
    fill = distance_transform_edt(~ok, return_indices=True)[1]  # (an island's edge is not a dark line)
    light = cv2.GaussianBlur(light[tuple(fill)], (3, 3), 0)
    shape_ = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (wide, wide))
    dark = cv2.morphologyEx(light, cv2.MORPH_CLOSE, shape_).astype(float) - light
    return xyz[ok].astype(float), dark[ok]


def drawn(m, outs, cloud):
    """-> degrees to add to each edge where a seam line is painted, None when the paint does not go by the seams (worn
    metal, ornament: dark lines everywhere)"""
    if cloud is None or not outs:
        return None, 0.0
    points, dark = cloud
    line_ = np.vstack([m.v[o.seq] for o in outs])
    far = cKDTree(line_).query(points, distance_upper_bound=6 * m.step)[0] / m.step
    away, close = far > 2.5, far < 1.3
    if away.sum() < 500 or close.sum() < 500:
        return None, 0.0
    level = max(1.5, float(np.percentile(dark[away], 96)))
    agree = float((dark[close] > level).mean() / max((dark[away] > level).mean(), 0.005))
    if agree < 3.0:
        return None, agree
    ridge = dark > level
    tree = cKDTree(points[ridge])
    power = np.clip(dark[ridge] / (2 * level), 0.5, 1)
    ends = m.v[m.e]
    out = np.zeros(len(m.e))
    for t in (0.2, 0.5, 0.8):
        d, i = tree.query(ends[:, 0] * (1 - t) + ends[:, 1] * t, distance_upper_bound=1.2 * m.step)
        hit = np.isfinite(d)
        out[hit] += np.exp(-((d[hit] / (0.35 * m.step)) ** 2)) * power[i[hit]] / 3
    return INK * out, agree


class Between:
    """The strip between an outline and the second line of its seam. Across it goes by shares of the width, so a groove
    may narrow along its way and still have one profile."""

    def __init__(self, frame, sign, t, s, step):
        self.sign, self.grid = sign, np.linspace(0, frame.at[-1], max(4, int(frame.at[-1] / (0.5 * step)) + 1))
        cell = np.clip(np.rint(t / self.grid[1]).astype(int), 0, len(self.grid) - 1)
        got = np.unique(cell)
        width = np.interp(np.arange(len(self.grid)), got, [np.median(abs(s[cell == c])) for c in got])
        self.width = smooth_along(self.grid, width, np.ones(len(width)), 0.8 * step)
        self.usual = float(np.median(self.width))
        far = abs(self.grid[:, None] - np.unique(t)[None]).min(1) / step
        self.share = np.interp(far, [1.4, 2.6], [1.0, 0.0])  # (where the second line is missing the seam stays as it is)

    def ratio(self, t, s):
        return np.where(s * self.sign > 0, self.usual / np.interp(t, self.grid, self.width), 1.0)


def second_line(frame, base, lines_, on, step):
    """The line that keeps beside an outline, closer than three and a half steps, nearly all the way -> (Between, its vertices)"""
    lo, hi = frame.p.min(0) - 3.6 * step, frame.p.max(0) + 3.6 * step
    best = None
    ids = np.unique(np.concatenate([x[((base[x] > lo) & (base[x] < hi)).all(1)] for x in lines_] + [np.zeros(0, int)])).astype(int)
    ids = ids[~on[ids]]
    if len(ids) < 4:
        return None
    t, s, h, _, _, past = frame.of(base[ids])
    for sign in (1, -1):
        ok = ~past & (s * sign > 0.4 * step) & (s * sign < 3.4 * step) & (abs(h) < 1.3 * step)
        if ok.sum() < 4:
            continue
        # (of several lines the nearest at each place)
        cell = np.rint(t / (1.5 * step)).astype(int)
        near = np.full(cell.max() + 1, np.inf)
        np.minimum.at(near, cell[ok], abs(s[ok]))
        ok &= abs(s) < near[cell] + 0.35 * step
        gaps = np.diff(np.r_[0, np.sort(t[ok]), frame.at[-1]])
        cover = 1 - gaps[gaps > 2.5 * step].sum() / frame.at[-1]
        if cover > 0.72 and (best is None or cover > best[0]):
            best = cover, Between(frame, sign, t[ok], s[ok], step), ids[ok]
    return best and best[1:]


def cross_section(frame, x, weight, step, size, strip):
    """The surface across an outline, averaged along it. x: points of the surface with their areas.
    -> (places along [T], places across [B], heights [T, B], the mean height [B], samples' own miss) or None"""
    parts = [frame.of(x[i : i + 3000]) for i in range(0, len(x), 3000)]
    t, s, h, past = (np.concatenate([p[k] for p in parts]) for k in (0, 1, 2, 5))
    ok = ~past & (abs(h) < 2.2 * step) & (abs(s) < 4.4 * step)
    ok[ok] = across(frame, x[ok], t[ok], abs(s[ok]) / step, step) > 1.05 * abs(s[ok]) / step
    t, s, h, w = t[ok], s[ok], h[ok], weight[ok]
    s = s * strip.ratio(t, s)
    a, b = (int(np.ceil(x / (0.15 * step))) for x in (min(0, strip.sign * strip.usual), max(0, strip.sign * strip.usual)))
    bins = np.arange(a - 9, b + 10) * 0.15 * step  # (0, the outline itself, exactly one of them)
    ok = (s > bins[0]) & (s < bins[-1])
    t, s, h, w = t[ok], s[ok], h[ok], w[ok]
    if len(t) < 6 * len(bins):
        return None
    b = np.clip(np.rint((s - bins[0]) / (0.15 * step)).astype(int), 0, len(bins) - 1)
    mid = np.array([np.median(h[b == k]) if (b == k).sum() >= 5 else np.nan for k in range(len(bins))])
    near = abs(h - mid[b]) < 0.7 * step  # (another plate over or under this one is not its profile)
    if near.mean() < 0.75:
        return None
    t, h, w, b = t[near], h[near], w[near], b[near]
    grid = np.linspace(0, frame.at[-1], max(4, int(frame.at[-1] / step) + 1))
    row = np.clip(np.rint(t / grid[1]).astype(int), 0, len(grid) - 1)
    total = np.zeros((len(grid), len(bins)))
    count = total.copy()
    np.add.at(total, (row, b), h * w)
    np.add.at(count, (row, b), w)
    gap = abs(grid[:, None] - grid[None])
    if frame.closed:
        gap = np.minimum(gap, frame.at[-1] - gap)
    K = np.exp(-0.5 * (gap / max(4 * step, 0.12 * size)) ** 2)
    count = K @ count
    use = np.flatnonzero((count > 1e-9).all(0) & np.isfinite(mid))
    if len(use) < 8:
        return None
    heights = (K @ total)[:, use] / count[:, use]
    where = np.full(len(bins), -1)
    where[use] = np.arange(len(use))
    keep = where[b] >= 0
    miss = h[keep] - heights[row[keep], where[b[keep]]]
    return grid, bins[use], heights, np.median(heights, 0), float(np.sqrt(np.mean(miss**2)))


def breaks(across_, mean, step):
    """The places across a seam where its profile turns, the outline itself (0) always among them."""
    zero = int(abs(across_).argmin())
    p = np.c_[across_, mean]
    at = {zero}
    for a, b in ((0, zero), (zero, len(p) - 1)):
        if b - a > 1:
            at |= {a + k for k in corners(p[a : b + 1], 0.055 * step)}
    at = sorted(at)

    def turn(i):
        u, v = p[at[i]] - p[at[i - 1]], p[at[i + 1]] - p[at[i]]
        return abs(np.degrees(np.arctan2(u[0] * v[1] - u[1] * v[0], u @ v)))

    while len(at) > 2:  # (the weakest turn goes first, and the weaker of two that all but touch)
        inner = [i for i in range(1, len(at) - 1) if at[i] != zero]
        bad = [(turn(i), i) for i in inner if turn(i) < 13]
        for i in range(1, len(at) - 2):
            if across_[at[i + 1]] - across_[at[i]] < 0.32 * step:
                pair = [k for k in (i, i + 1) if at[k] != zero]
                bad.append(min((turn(k) - 500, k) for k in pair))
        if not bad:
            break
        del at[min(bad)[1]]
    return [across_[k] for i, k in enumerate(at) if 0 < i < len(at) - 1 or k == zero]


def sides(o, step):
    """An outline as its long sides: parted at the tight caps of a slot, whose two sides would otherwise be one line with
    itself for a neighbour. A plain corner is gone round: the seam's lines meet there. -> [(vertices, closed)]"""

    def way(r, end):
        g = r.goal
        k = min(3, len(g) - 1)
        return unit((g[-1] - g[-1 - k] if end else g[k] - g[0])[None])[0]

    def bend(u, v):
        return float(np.degrees(np.arccos(np.clip(u @ v, -1, 1))))

    group, now = [], []
    for r in o.runs:
        turn = 0.0
        if r.kind == "arc" and len(r.goal) > 2:
            d = unit(np.diff(r.goal, axis=0))
            turn = float(np.degrees(np.arccos((d[:-1] * d[1:]).sum(1).clip(-1, 1))).sum())
        if turn > 100 and turn * step > 14 * r.size:
            group, now = group + [now], []
            continue
        if now and bend(way(now[-1], True), way(r, False)) > 100:
            group, now = group + [now], []
        now.append(r)
    group = [g for g in group + [now] if g]
    if not group:
        return []
    joined = o.closed and group[0][0] is o.runs[0] and group[-1][-1] is o.runs[-1]
    joined = joined and bend(way(group[-1][-1], True), way(group[0][0], False)) < 100
    if joined and len(group) == 1:
        return [(o.seq, True)]
    if joined:
        group[0] = group.pop() + group[0]
    return [(np.concatenate([r.seq[:-1] for r in g] + [g[-1].seq[-1:]]), False) for g in group]


def uneven(v, f, t, s, step):
    """How much the faces of a strip turn from one to the next along it, at the same place across: degrees, by area."""
    n = normals(v, f)
    area = np.linalg.norm(n, axis=1)
    n = unit(n)
    some = np.linspace(0, len(f) - 1, min(len(f), 1500)).astype(int)
    d2 = ((t[some, None] - t[None]) / (2.5 * step)) ** 2 + ((s[some, None] - s[None]) / (0.14 * step)) ** 2
    mean = unit((np.exp(-0.5 * d2) * area[None]) @ n)
    turn = np.degrees(np.arccos((n[some] * mean).sum(1).clip(-1, 1)))
    return float(np.average(turn, weights=area[some].clip(1e-12)))


def unfold(at, f, line, fixed, least):
    """A strip of the mesh laid flat, places (along, across): a face the scan had folded over comes out turned, and its
    corners are drawn between their neighbours until none is. Points of a line stay on it (line: which one, or -1)."""
    at = at.copy()
    edge = np.unique(np.sort(np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1), axis=0)
    i, j = np.r_[edge[:, 0], edge[:, 1]], np.r_[edge[:, 1], edge[:, 0]]
    use = (line[i] < 0) | (line[i] == line[j])  # (a line's point looks only along its line)
    near = coo_matrix((np.ones(use.sum()), (i[use], j[use])), shape=(len(at), len(at))).tocsr()
    many = np.asarray(near.sum(1)).ravel()
    for step_ in range(60):
        a, b, c = at[f[:, 0]], at[f[:, 1]], at[f[:, 2]]
        size = (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0]) - (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1])
        bad = size < least
        if not bad.any():
            break
        move = np.zeros(len(at), bool)
        move[f[bad]] = True
        if step_ > 15:  # (a knot of them: its surroundings give way too)
            move[f[move[f].any(1)]] = True
        move &= ~fixed & (many > 0)
        mean = (near @ at)[move] / many[move, None]
        at[move, 0] += 0.7 * (mean[:, 0] - at[move, 0])
        free = move & (line < 0)
        at[free, 1] += 0.7 * ((near @ at)[free, 1] / many[free] - at[free, 1])
    return at


def sweep(m, n, q, work, outs, feet, done):
    """The seams that are no plain slope - a groove, a lip, two steps close together: the cross-section is averaged along
    the outline, lines are cut into the mesh where it turns and the surface is set to it. -> (surface, how many)"""
    step = m.step
    work.v = [q]
    delta = np.zeros_like(q)
    fixed = np.zeros(len(q), bool)  # (a slope that is made, a seam that is swept: not touched again)
    for b in done:
        fixed[b["o"].seq] = fixed[b["foot"]] = True
    made = {id(b["o"]) for b in done}
    known_lines = [r.seq for o in outs for r in o.runs]
    dots = np.array([(i, j, 4 - i - j) for i in range(5) for j in range(5 - i)], float) / 4
    dots = (dots + 0.08) / (1 + 0.24)
    made_ = []
    rest = [x for o in outs if id(o) not in made for x in sides(o, step)]
    rest = [(float(np.linalg.norm(np.diff(q[x[0]], axis=0), axis=1).sum()), k) + x for k, x in enumerate(rest)]
    for size, _, seq, closed in sorted(rest, key=lambda x: (-x[0], x[1])):
        base = work.q
        line_ = base[seq]
        if size < 9 * step or fixed[seq].mean() > 0.4:  # (a small slot is a detail: it keeps its own shape)
            continue
        # the surface around, joined to the outline (not the lining behind it)
        mid = base[work.f].mean(1)
        box = np.flatnonzero((mid > line_.min(0) - 5 * step).all(1) & (mid < line_.max(0) + 5 * step).all(1))
        box = box[np.isfinite(cKDTree(line_).query(mid[box], distance_upper_bound=4.6 * step)[0])]
        f = work.f[box]
        touch = coo_matrix((np.ones(3 * len(f)), (np.repeat(np.arange(len(f)), 3), f.ravel())), shape=(len(f), work.count)).tocsr()
        part = connected_components(touch @ touch.T, directed=False)[1]
        on = np.zeros(work.count, bool)
        on[seq] = True
        box = box[np.isin(part, np.unique(part[on[f].any(1)]))]
        f = work.f[box]
        face = n[work.origin[box]]
        area = np.linalg.norm(normals(base, f), axis=1) / 2
        d = np.linalg.norm(line_[:, None] - mid[box][None], axis=2) / step
        up = unit((np.exp(-0.5 * ((d - 1.8) / 0.9) ** 2) * area[None] + 1e-12) @ face)
        at = np.r_[0, np.cumsum(np.linalg.norm(np.diff(line_, axis=0), axis=1))]
        up = unit(np.stack([smooth_along(at, up[:, k], np.ones(len(up)), 2 * step) for k in range(3)], 1))
        frame = Frame(line_, up, 1.0, closed)
        _, s, _, k, _, past = frame.of(mid[box])
        side = [~past & (z * s > 1.6 * step) for z in (-1, 1)]
        if min(x.sum() for x in side) < 4:
            continue
        lean = [unit((face[x] * area[x, None]).sum(0)[None])[0] for x in side]
        local = np.degrees(np.arccos(np.clip((face * frame.N[k]).sum(1), -1, 1)))
        if max(np.median(local[x]) for x in side) > 32 and np.degrees(np.arccos(np.clip(lean[0] @ lean[1], -1, 1))) > 58:
            continue
        good = (face * frame.N[k]).sum(1) > 0.05
        x = np.einsum("dk,fkj->fdj", dots, base[f[good]]).reshape(-1, 3)
        pair = second_line(frame, base, known_lines, on, step)
        if pair is None:
            continue
        strip, other = pair
        got = cross_section(frame, x, np.repeat(area[good], len(dots)), step, size, strip)
        if got is None:
            continue
        grid, bins, heights, mean, miss = got
        turns_ = breaks(bins, mean, step)
        end = strip.sign * strip.usual
        turns_ = [x for x in turns_ if abs(x) < 1e-6 or (0 < x / end < 1 and abs(x - end) > 0.3 * step)] + [end]
        turns_ = sorted(0.0 if abs(x) < 1e-6 else float(x) for x in turns_)  # (between the two lines, no more)
        inside = (bins >= min(turns_) - 0.01) & (bins <= max(turns_) + 0.01)
        if len(turns_) < 2 or inside.sum() < 3:
            continue
        chord = np.interp(bins[inside], bins[inside][[0, -1]], mean[inside][[0, -1]])
        if len(turns_) == 2:  # (a notch, too narrow for a floor: its bottom is a line too)
            sag = abs(mean[inside] - chord)
            z = float(bins[inside][sag.argmax()])
            if sag.max() > 0.25 * step and min(z - turns_[0], turns_[1] - z) > 0.2 * step:
                turns_ = [turns_[0], z, turns_[1]]
        relief = max(np.ptp(mean[inside]), abs(mean[inside] - chord).max())
        height = np.interp(turns_, bins, mean)
        grade = np.degrees(np.arctan2(np.diff(np.r_[height[0], height, height[-1]]), np.diff(np.r_[turns_[0] - step, turns_, turns_[-1] + step])))
        if relief < 0.2 * step or abs(np.diff(grade)).sum() < 60 or miss > max(0.13 * step, 0.4 * relief):
            continue
        # the lines
        origin = np.unique(work.origin[box])
        on_line = {}
        rims = []
        for z in turns_:
            if z == 0:
                continue
            base = work.q
            mine = np.isin(work.origin, origin)
            ids = np.unique(work.f[mine])
            t, s, h, k, _, past = frame.of(base[ids])
            s = s * strip.ratio(t, s)
            ok = ~past & (abs(h) < 2.2 * step) & (abs(s - z) < 2 * step)
            phi = np.full(work.count, np.nan)
            phi[ids[ok]] = s[ok] - z
            phi[seq] = -z
            # (nothing is pulled aside onto a line: in the small faces of a groove that folds them. A cut is exact.)
            near = np.flatnonzero(abs(phi) < 0.02 * step)
            sure = [v for v in other.tolist() if abs(phi[v]) < 0.12 * step] if z == end else []
            near = np.array([v for v in {*near.tolist(), *sure} if v not in on_line and not on[v] and not fixed[v]], int)
            phi[near] = 0
            for v in on_line:
                phi[v] = on_line[v] - z
            f = work.f[mine]
            e = np.unique(np.sort(np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1), axis=0)
            p0, p1 = phi[e[:, 0]], phi[e[:, 1]]
            with np.errstate(invalid="ignore"):
                hit = p0 * p1 < 0
            cuts = {(int(i), int(j)): float(x / (x - y)) for (i, j), x, y in zip(e[hit], p0[hit], p1[hit])}
            new = work.cut(cuts)
            grown = work.count - len(delta)
            if grown:
                (i, j), part = np.array(list(new)).T, np.array([cuts[x] for x in new])[:, None]
                delta = np.vstack([delta, delta[i] * (1 - part) + delta[j] * part])
                fixed = np.r_[fixed, fixed[i] & fixed[j]]
                on = np.r_[on, np.zeros(grown, bool)]
            own = np.r_[near, np.array(list(new.values()), int)].astype(int)
            on_line.update((int(v), z) for v in own)
            zero = np.zeros(work.count, bool)
            zero[own] = True
            f = work.f[np.isin(work.origin, origin)]
            e = np.unique(np.sort(np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1), axis=0)
            rims.append(e[zero[e].all(1)])
        # the surface
        base = work.q
        ids = np.unique(work.f[np.isin(work.origin, origin)])
        t, s, h, k, _, past = frame.of(base[ids])
        ratio = strip.ratio(t, s)
        s = s * ratio
        line_at = np.array([on_line.get(int(v), np.nan) for v in ids])
        line_at[on[ids]] = 0
        known = np.isfinite(line_at)
        lo, hi = min(turns_), max(turns_)
        ok = (~past | known) & (abs(h) < 2.3 * step) & (s > lo - 1.2 * step) & (s < hi + 1.2 * step) & ~fixed[ids]
        ids, t, s, h, k, line_at, known, ratio = ids[ok], t[ok], s[ok], h[ok], k[ok], line_at[ok], known[ok], ratio[ok]
        to = np.where(known, line_at, s)
        out = np.maximum(lo - to, to - hi).clip(0)
        core = out < 0.15 * step
        spot = np.full(work.count, -1)
        spot[ids] = np.arange(len(ids))
        near = spot[work.f[np.isin(work.origin, origin)]]
        near = near[(near >= 0).all(1)]
        near = near[core[near].all(1) & (np.ptp(t[near], axis=1) < 6 * step)]
        if len(near) < 12:
            continue
        kind = np.where(known, np.searchsorted(turns_, np.nan_to_num(line_at) - 0.01), -1)
        held = ~core | on[ids] | (np.minimum(t, frame.at[-1] - t) < 0.3 * step)
        flat = unfold(np.c_[t, to], near, kind, held, 0.004 * step**2)
        aside = frame.T[k] * (flat[:, 0] - t)[:, None] + frame.S[k] * ((flat[:, 1] - np.where(known, line_at, s)) / ratio)[:, None]
        t, to = flat.T
        row = np.clip(t / grid[1], 0, len(grid) - 1.001)
        r0 = row.astype(int)
        r1, part = r0 + 1, row - r0
        level = np.array([[np.interp(z, bins, heights[r]) for z in turns_] for r in range(len(grid))])
        knot = np.clip(np.searchsorted(turns_, to, side="right") - 1, 0, len(turns_) - 2)
        z0, z1 = np.array(turns_)[knot], np.array(turns_)[knot + 1]
        u = np.clip((to - z0) / (z1 - z0), 0, 1)
        want = np.zeros(len(ids))
        for r, share in ((r0, 1 - part), (r1, part)):
            want += share * (level[r, knot] * (1 - u) + level[r, knot + 1] * u)
        # (beyond the last lines: the mean surface, back to its own in half a step)
        far = np.zeros(len(ids))
        for r, share in ((r0, 1 - part), (r1, part)):
            far += share * np.array([np.interp(z, bins, heights[i]) for i, z in zip(r, to)])
        mix = np.clip(out / (0.6 * step), 0, 1)
        want = np.where(out > 0, far * (1 - mix) + h * mix, want)
        ease = np.interp(t, strip.grid, strip.share)
        if not closed:
            ease *= np.clip(np.minimum(t, frame.at[-1] - t) / (1.2 * step), 0, 1)
        d = (frame.N[k] * (want - h)[:, None] + aside) * ease[:, None]
        # (kept only where the seam comes out smoother along its way than it was)
        faces = work.f[np.isin(work.origin, origin)]
        core_ = np.zeros(work.count, bool)
        core_[ids[out < 0.15 * step]] = True
        faces = faces[core_[faces].all(1)]
        if len(faces) < 12:
            continue
        moved = base.copy()
        moved[ids] += d
        place = frame.of(base[faces].mean(1))
        rough = [uneven(x, faces, place[0], place[1] * strip.ratio(place[0], place[1]), step) for x in (base, moved)]
        if rough[1] > 0.8 * rough[0]:
            continue
        # (how far the surface itself moves: on a steep wall a small shift aside is a large one in height)
        rise = abs(level[r0, knot + 1] - level[r0, knot]) / (z1 - z0)
        if core.sum() < 6 or np.percentile((abs(want - h) / np.hypot(1, rise))[core], 85) > 0.75 * step:
            continue
        delta[ids] = d
        fixed[ids[core]] = True
        made_.append((ids[core], frame))
        # the edges: this seam's lines instead of whatever was found inside it
        band = np.zeros(work.count, bool)
        band[ids[core & (ease > 0.5)]] = True
        band[seq] = True
        work.hard = {e for e in work.hard if not (band[e[0]] and band[e[1]])}
        work.hard.update((int(min(i, j)), int(max(i, j))) for i, j in zip(seq[:-1], seq[1:]))
        for e in rims:
            work.hard.update(map(tuple, e[band[e].all(1)].tolist()))
    # (a seam's own faces look up from it; how the scan had them turned, folded over each other, is what was wrong)
    base, look = work.q, n[work.origin].copy()
    sliver = np.zeros(len(look))  # (what a fold leaves on a line, drawn out flat, is no thicker than the line)
    for ids, frame in made_:
        own = np.zeros(work.count, bool)
        own[ids] = True
        own = np.flatnonzero(own[work.f].all(1))
        if len(own):
            look[own] = frame.N[frame.of(base[work.f[own]].mean(1))[3]]
            sliver[own] = 0.03 * step**2
    return safe(m, base, base + delta, work.f, look, 1.6 * step, sliver), len(made_)


def split(q, f, hard):
    """-> (corner groups [faces, 3], the normal of each): the faces around a vertex joined over soft edges."""
    k = len(f)
    m = Mesh(q, f)
    key = {e: True for e in hard}
    fold = m.fold(m.n)
    crisp = np.array([(int(a), int(b)) in key for a, b in m.e]) & (fold > 12)
    row, col = [], []
    soft = np.flatnonzero(~crisp)
    for side in (0, 1):
        vert = m.e[soft, side]
        row.append(3 * m.a[soft] + (f[m.a[soft]] == vert[:, None]).argmax(1))
        col.append(3 * m.b[soft] + (f[m.b[soft]] == vert[:, None]).argmax(1))
    row, col = np.concatenate(row), np.concatenate(col)
    total, group = connected_components(
        coo_matrix((np.ones(len(row)), (row, col)), shape=(3 * k, 3 * k)), directed=False
    )
    acc = np.zeros((total, 3))
    np.add.at(acc, group, np.repeat(normals(q, f), 3, axis=0))
    return group.reshape(k, 3), unit(acc), m.e[crisp]


def straighten(v, f, cloud=None):
    """Welded vertices (mm) and faces -> (vertices, faces, their first face, their corners on it, corner groups, the
    groups' normals, hard edges, report)"""
    m = Mesh(v, f)
    n = filtered(m)
    lab = plates(m, n)
    wall, foot, angle, convex = slopes(m, n, lab)
    outs, small, feet = outlines(m, n, lab, wall, foot, convex)
    ink, agree = drawn(m, outs, cloud)
    if ink is not None:
        outs, small, feet = outlines(m, n, lab, wall, foot, convex, ink)
    q, kept = solve(m, n, lab, outs, feet, small, wall)
    work, last, even = profiles(m, n, q, lab, outs, feet, angle, wall, convex)
    last, grooves = sweep(m, n, last, work, outs, feet, even)
    size = np.bincount(lab, m.area)
    work.little = (size[lab] < LITTLE * m.step**2) & ~wall
    group, vn, edges = split(last, work.f, work.hard)

    def turn(x):
        out = []
        for o in outs:
            for r in o.runs:
                if len(r.seq) > 4:
                    d = unit(np.diff(x[r.seq], axis=0))
                    out.append(np.degrees(np.arccos((d[:-1] * d[1:]).sum(1).clip(-1, 1))))
        return float(np.concatenate(out).mean()) if out else 0.0

    runs = [r for o in outs for r in o.runs]
    report = dict(
        plates=int(len(np.unique(lab))),
        paint=[ink is not None, round(agree, 1)],
        outlines=len(outs),
        lines=sum(r.kind == "line" for r in runs),
        arcs=sum(r.kind == "arc" for r in runs),
        slopes=len(even),
        grooves=grooves,
        length_mm=round(float(sum(r.size for r in runs)), 1),
        turn=[round(turn(v), 1), round(turn(last), 1)],
        kept=int(kept.sum()),
        faces=[len(f), len(work.f)],
        max_mm=round(float(np.linalg.norm(last[: len(v)] - v, axis=1).max()), 2),
        step_mm=round(m.step, 3),
    )
    return last, work, group, vn, edges, report


def quiet(a, uv, faces, points, edges, step, little):
    """The normal map flattened beside the straight edges: it still holds their old, wandering shape. Not on the small
    plates (little, by face): a rib or a grille is often in that map alone."""
    from asset import raster

    if not len(edges):
        return
    norm = a.maps[2]
    h, w = norm.shape[:2]
    xyz = raster(points.astype(np.float64), faces, uv * [w, h] - 0.5, h, w)
    ok = np.isfinite(xyz[:, :, 0])
    t = np.linspace(0, 1, 9)[:, None, None]
    line_ = (edges[None, :, 0] * (1 - t) + edges[None, :, 1] * t).reshape(-1, 3)
    d = cKDTree(line_).query(xyz[ok], distance_upper_bound=1.5 * step, workers=2)[0]
    part = np.zeros((h, w), np.float32)
    part[ok] = np.clip(1.7 - np.minimum(d, 2 * step) / (0.6 * step), 0, 1)
    k = len(faces)
    flag = np.repeat(np.c_[little, little, little].astype(np.float64), 3, axis=0)
    own = raster(flag, np.arange(3 * k).reshape(-1, 3), uv[faces].reshape(-1, 2) * [w, h] - 0.5, h, w)[:, :, 0]
    part[np.nan_to_num(own) > 0.5] = 0
    side = 128 + (norm[:, :, :2].astype(float) - 128) * (1 - part[:, :, None])
    norm[:, :, :2] = side.round()
    norm[:, :, 2] = (np.sqrt(np.maximum(0, 127.0**2 - ((side - 128) ** 2).sum(2))) + 128).round()


def bones(joints, weights, share):
    """The skin of points inside triangles: joints and weights of the three corners (k, 3, 4), their shares (k, 3)."""
    k = len(share)
    j = joints.reshape(k, 12).astype(np.int64)
    w = (weights * share[:, :, None]).reshape(k, 12).astype(float)
    order = np.argsort(j, axis=1, kind="stable")
    j, w = np.take_along_axis(j, order, 1), np.take_along_axis(w, order, 1)
    for c in range(1, 12):  # (one bone's parts summed into its last place)
        same = j[:, c] == j[:, c - 1]
        w[same, c] += w[same, c - 1]
        w[same, c - 1] = 0
    top = np.argsort(-w, axis=1, kind="stable")[:, :4]
    j, w = np.take_along_axis(j, top, 1), np.take_along_axis(w, top, 1)
    j[w <= 0] = 0
    return j, w / w.sum(1, keepdims=True).clip(1e-12)


def halves(q, tri, axis, room):
    """The vertices where a half ends: on the plane exactly; the others keep `room` from it on their own side (one a hair
    off the plane, or over it, would fold into its mirror image)."""
    e = np.sort(np.vstack([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]), axis=1)
    u, n = np.unique(e, axis=0, return_counts=True)
    rim = np.unique(u[n == 1])
    side = np.sign(np.median(q[tri][:, :, 0]) - axis) or 1.0
    free = np.setdiff1d(np.unique(tri), rim)
    q[free, 0] = axis + side * np.maximum(side * (q[free, 0] - axis), room)
    q[rim, 0] = axis
    return np.isin(tri, rim)


def run(source, dest, axis=None):
    """GLB -> GLB; axis: the symmetry plane (mm) of a mesh made of two mirrored halves (mirror.prepare)."""
    import mirror
    from asset import Asset

    a = Asset(source)
    info = []
    new = []
    for att, raw, faces, uv in a.parts:
        points, ids = np.unique(raw.astype(float) * 1000, axis=0, return_inverse=True)
        f = ids.ravel()[faces]
        fine = np.flatnonzero((f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2]))
        step = float(np.median(np.linalg.norm(points[f[fine, 1]] - points[f[fine, 0]], axis=1)))
        cloud = texels(a, raw, faces if axis is None else faces[: len(faces) // 2], uv, step)
        if cloud is not None and axis is not None:  # (both halves share their texels)
            cloud = np.vstack([cloud[0], cloud[0] * [-1, 1, 1] + [2 * axis, 0, 0]]), np.tile(cloud[1], 2)
        q, work, group, vn, edges, report = straighten(points, f[fine], cloud)
        info.append(report)
        tri, first, share = work.f, fine[work.origin], work.bary
        little = work.little[work.origin]
        normal = vn[group]
        lines_ = q[edges]
        if axis is not None:  # (one half is kept and mirrored again: both sides alike to the last vertex)
            half = len(faces) // 2
            keep = first < half
            tri, first, share, normal = tri[keep], first[keep], share[keep], normal[keep]
            little = np.tile(little[keep], 2)
            rim = halves(q, tri, axis, 0.06 * report["step_mm"])
            normal[rim, 0] = 0
            normal = unit(normal.reshape(-1, 3)).reshape(-1, 3, 3)
            place = q[tri]
            other = place * [-1, 1, 1] + [2 * axis, 0, 0]
            place = np.concatenate([place, other[:, ::-1]])
            normal = np.concatenate([normal, (normal * [-1, 1, 1])[:, ::-1]])
            share = np.concatenate([share, share[:, ::-1, ::-1]])
            first = np.r_[first, first + half]
        else:
            place = q[tri]
        corner = faces[first].astype(np.int64)  # (the three old vertices of each new face's first face)
        old = np.repeat(corner, 3, axis=0)
        part = share.reshape(-1, 3)
        tex = np.einsum("kij,ki->kj", uv[old].astype(float), part)
        key = np.c_[np.round(place.reshape(-1, 3) * 1e4), np.round(normal.reshape(-1, 3) * 1e3), np.round(tex * 1e6)]
        # (the bones too: two parts may touch without being one)
        if "JOINTS_0" in att:
            j, w = bones(a.arr(att["JOINTS_0"])[old], a.arr(att["WEIGHTS_0"])[old], part)
            key = np.c_[key, j, np.round(w * 1e4)]
        _, pick, index = np.unique(key.astype(np.int64), axis=0, return_index=True, return_inverse=True)
        values = {
            "POSITION": place.reshape(-1, 3)[pick] / 1000,
            "NORMAL": normal.reshape(-1, 3)[pick],
            "TEXCOORD_0": tex[pick],
        }
        if "JOINTS_0" in att:
            values.update(JOINTS_0=j[pick], WEIGHTS_0=w[pick])
        index = index.reshape(-1, 3)
        new.append((att, values, index))
        quiet(a, tex[pick], index, place.reshape(-1, 3)[pick], lines_, report["step_mm"], little)
    a.parts = []
    a.data = bytearray(a.data)  # (a copy: the old arrays still look into the first one)
    for (att, values, index), mesh in zip(new, a.g["meshes"], strict=True):
        for name, i in att.items():
            mirror.assign(a, i, values[name], a.g["accessors"][i]["componentType"])
        ix = mesh["primitives"][0]["indices"]
        mirror.assign(a, ix, index.reshape(-1, 1), 5125 if len(values["POSITION"]) > 65535 else 5123)
    a.save(dest)
    print("seams", info, flush=True)
    return info
