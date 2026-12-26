"""The assistant's geometry kit («Improve equipment» -> Assistant). Runs in Blender on a program of parts, not on code:

    blender -b --factory-startup -P kit.py -- <folder> views|build|finish

<folder>/base.npz   the piece: v (n,3) glTF axes, n (n,3), uv (n,2), f (m,3), front already +Z
<folder>/color.png metal.png normal.png   its maps
<folder>/program.json   {base, base_material, materials, shape: [...], parts: [...], symmetric}
-> views_<name>.png (colour) and clay_<name>.png of every view, report.json; finish: also mesh.npz and new maps.

Everything inside is in PIXELS of the views: the piece's middle at (500, 500), its longest side 900 px, the axes
Blender's (x to the piece's own left, -y its front, z up). A part is an outline read off a view; its depth is the
smooth surface under it (a robust cubic through the rays' hits), so its plate is even whatever dents lie below."""
import json
import math
import sys
from collections import deque
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import delaunay_2d_cdt
from mathutils.kdtree import KDTree

SIZE = 1000
# view -> (towards the camera, the picture's right, its up)
VIEWS = {
    "front": ((0, -1, 0), (1, 0, 0), (0, 0, 1)),
    "left": ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
    "back": ((0, 1, 0), (-1, 0, 0), (0, 0, 1)),
    "right": ((-1, 0, 0), (0, -1, 0), (0, 0, 1)),
    "top": ((0, 0, 1), (1, 0, 0), (0, 1, 0)),
}
VIEWS = {k: tuple(np.array(x, float) for x in v) for k, v in VIEWS.items()}


class Bad(ValueError):
    """what is wrong with a part, told to the assistant"""


# ------------------------------------------------------------------ small mesh arithmetic
def weld(v, tol=1e-3):
    _, ids = np.unique(np.round(v / tol).astype(np.int64), axis=0, return_inverse=True)
    return ids.ravel()


def vertex_normals(v, f, ids):
    n = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    out = np.stack([np.bincount(ids[f].ravel(), np.repeat(n[:, k], 3), minlength=ids.max() + 1) for k in range(3)], 1)
    return (out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12))[ids]


class Graph:
    """a welded mesh's edges, for smoothing"""

    def __init__(self, f, ids):
        e = np.sort(ids[np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])], 1)
        self.e = np.unique(e[e[:, 0] != e[:, 1]], axis=0)
        self.ids, self.n = ids, ids.max() + 1
        self.deg = np.maximum(np.bincount(self.e.ravel(), minlength=self.n), 1)[:, None]

    def smooth(self, v, weight, steps, back=0.0):
        """steps of moving to the neighbours' middle, each vertex by its weight; back > 0: Taubin, no shrinking"""
        n = np.maximum(np.bincount(self.ids, minlength=self.n), 1)
        p = np.stack([np.bincount(self.ids, v[:, k], minlength=self.n) / n for k in range(3)], 1)
        w = (np.bincount(self.ids, weight, minlength=self.n) / n)[:, None]
        a, b = self.e.T
        for _ in range(steps):
            for k in (0.5, -back) if back else (0.5,):
                s = np.stack([np.bincount(a, p[b, c], minlength=self.n) + np.bincount(b, p[a, c], minlength=self.n)
                              for c in range(3)], 1)
                p = p + w * k * (s / self.deg - p)
        return p[self.ids]


def in_polygon(p, poly):
    """(n,2) points inside a closed polygon"""
    poly = np.asarray(poly, float)
    x, y = p[:, 0], p[:, 1]
    r = np.zeros(len(p), bool)
    a = poly
    b = np.roll(poly, 1, 0)
    for (ax, ay), (bx, by) in zip(a, b):
        hit = (ay > y) != (by > y)
        if hit.any():
            r[hit] ^= x[hit] < (bx - ax) * (y[hit] - ay) / (by - ay) + ax
    return r


def to_edge(p, poly):
    """each point's distance to a closed polygon's line"""
    a = np.asarray(poly, float)
    b = np.roll(a, -1, 0)
    d = np.full(len(p), np.inf)
    for s, e in zip(a, b):
        u = e - s
        t = np.clip(((p - s) @ u) / max(u @ u, 1e-12), 0, 1)
        d = np.minimum(d, np.linalg.norm(p - s - t[:, None] * u, axis=1))
    return d


def area(poly):
    p = np.asarray(poly, float)
    q = np.roll(p, -1, 0)
    return 0.5 * float((p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1]).sum())


def crosses(poly):
    """a closed polygon that cuts itself: the numbers of the two sides, or None"""
    p = np.asarray(poly, float)
    n = len(p)

    def turn(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    for i in range(n):
        a, b = p[i], p[(i + 1) % n]
        for k in range(i + 2, n):
            if i == 0 and k == n - 1:
                continue
            c, d = p[k], p[(k + 1) % n]
            if turn(a, b, c) * turn(a, b, d) < -1e-6 and turn(c, d, a) * turn(c, d, b) < -1e-6:
                return i, k
    return None


def untangle(poly):
    """small loops where an outline crosses itself cut off (two views' points of one corner a little apart); a real
    figure of eight stays for the message"""
    p = [np.array(q, float) for q in poly]
    for _ in range(24):
        x = crosses(p)
        if not x:
            break
        i, k = x
        a, b, c, d = p[i], p[(i + 1) % len(p)], p[k], p[(k + 1) % len(p)]
        r, s = b - a, d - c
        u = ((c - a)[0] * s[1] - (c - a)[1] * s[0]) / (r[0] * s[1] - r[1] * s[0])
        q = a + r * u
        one, two = [q] + p[i + 1:k + 1], [q] + p[k + 1:] + p[:i + 1]
        big, small = (one, two) if abs(area(one)) > abs(area(two)) else (two, one)
        if len(big) < 3 or abs(area(small)) > 0.2 * abs(area(big)):
            break
        p = big
    return p


def plainer(poly, tol):
    """a closed line without the points that lie within tol of it"""
    p = np.asarray(poly, float)
    k = int(np.linalg.norm(p - p.mean(0), axis=1).argmax())
    p = np.roll(p, -k, 0)
    m = int(np.linalg.norm(p - p[0], axis=1).argmax())
    keep = {0, m}

    def walk(a, b):
        q = p[a:b + 1] if b < len(p) else np.vstack([p[a:], p[:1]])
        if len(q) < 3:
            return
        u = q[-1] - q[0]
        d = np.abs(u[0] * (q[:, 1] - q[0, 1]) - u[1] * (q[:, 0] - q[0, 0])) / (np.linalg.norm(u) + 1e-9)
        i = int(d.argmax())
        if d[i] > tol:
            keep.add(a + i)
            walk(a, a + i)
            walk(a + i, b)

    walk(0, m)
    walk(m, len(p))
    out = [p[i] for i in sorted(keep)]
    return [q for i, q in enumerate(out) if np.linalg.norm(q - out[i - 1]) > 3.0]


def line_plain(p, tol):
    """an open line without the points that lie within tol of it (its first and last points stay)"""
    p = np.asarray(p, float)
    if len(p) < 3:
        return list(p)
    u = p[-1] - p[0]
    ln = np.linalg.norm(u)
    d = np.abs(u[0] * (p[:, 1] - p[0, 1]) - u[1] * (p[:, 0] - p[0, 0])) / ln if ln > 1 else np.linalg.norm(p - p[0], axis=1)
    i = int(d.argmax())
    return [p[0], p[-1]] if d[i] <= tol else line_plain(p[:i + 1], tol)[:-1] + line_plain(p[i:], tol)


def soften(pts, closed=True, corner=38):
    """a line through points: gentle turns become a curve, corners stay (Hermite, the corner's end straight)"""
    p = [np.array(q, float) for q in pts]
    n = len(p)
    if n < 3:
        return p

    def gentle(i):
        if not closed and i in (0, n - 1):
            return False
        a, b = p[i] - p[i - 1], p[(i + 1) % n] - p[i]
        c = (a @ b) / max(np.linalg.norm(a) * np.linalg.norm(b), 1e-9)
        return math.degrees(math.acos(max(-1.0, min(1.0, c)))) < corner

    g = [gentle(i) for i in range(n)]
    out = []
    for i in range(n if closed else n - 1):
        k = (i + 1) % n
        a, b = p[i], p[k]
        if not g[i] and not g[k]:
            out.append(a)
            continue
        ln = np.linalg.norm(b - a)
        ta = p[k] - p[i - 1] if g[i] else b - a
        tb = p[(k + 1) % n] - p[i] if g[k] else b - a
        ta = ta / max(np.linalg.norm(ta), 1e-9) * ln
        tb = tb / max(np.linalg.norm(tb), 1e-9) * ln
        m = max(3, min(12, round(ln / 14)))
        for j in range(m):
            t = j / m
            out.append((2 * t**3 - 3 * t**2 + 1) * a + (t**3 - 2 * t**2 + t) * ta + (-2 * t**3 + 3 * t**2) * b + (t**3 - t**2) * tb)
    if not closed:
        out.append(p[-1])
    return out


def zero_line(sd):
    """the line round the biggest area above zero of a grid of numbers -> (n,2) x, y in grid steps"""
    s = np.pad(np.asarray(sd, float), 1, constant_values=-1.0)
    s = np.where(s == 0, 1e-9, s)
    pos, link = s > 0, {}
    some = pos[:-1, :-1].astype(int) + pos[:-1, 1:] + pos[1:, 1:] + pos[1:, :-1]
    for i, j in np.argwhere((some > 0) & (some < 4)):
        a, b, c, d = pos[i, j], pos[i, j + 1], pos[i + 1, j + 1], pos[i + 1, j]
        top, right, bottom, left = (0, i, j), (1, i, j + 1), (0, i + 1, j), (1, i, j)
        e = [q for q, k in ((top, a != b), (right, b != c), (bottom, c != d), (left, a != d)) if k]
        if len(e) == 4:
            e = [top, right, bottom, left] if (s[i:i + 2, j:j + 2].mean() > 0) == a else [top, left, right, bottom]
        for p, q in zip(e[::2], e[1::2]):
            link.setdefault(p, []).append(q)
            link.setdefault(q, []).append(p)
    best, seen = None, set()
    for start in link:
        if start in seen:
            continue
        loop, now = [], start
        while now is not None:
            seen.add(now)
            loop.append(now)
            now = next((q for q in link[now] if q not in seen), None)
        p = []
        for k, i, j in loop:
            a, b = s[i, j], s[i + k, j + 1 - k]
            x = a / (a - b)
            p.append((j - 1 + (0 if k else x), i - 1 + (x if k else 0)))
        if len(p) > 3 and (best is None or abs(area(p)) > abs(area(best))):
            best = np.array(p)
    return best


def dense(pts, step):
    out = []
    for i, a in enumerate(pts):
        b = pts[(i + 1) % len(pts)]
        k = max(1, round(float(np.linalg.norm(np.subtract(b, a))) / step))
        out += [np.add(a, np.multiply(np.subtract(b, a), j / k)) for j in range(k)]
    return np.array(out)


def inset(poly, d):
    """a closed polygon's line moved inside by d, mitred"""
    p = np.asarray(poly, float)
    s = 1 if area(p) > 0 else -1
    u = p - np.roll(p, 1, 0)
    v = np.roll(p, -1, 0) - p
    u /= np.linalg.norm(u, axis=1, keepdims=True) + 1e-9
    v /= np.linalg.norm(v, axis=1, keepdims=True) + 1e-9
    a = np.stack([-u[:, 1], u[:, 0]], 1) * s
    b = np.stack([-v[:, 1], v[:, 0]], 1) * s
    q = a + b
    k = (q * q).sum(1, keepdims=True)
    return p + np.where(k > 0.5, q / np.maximum(k, 1e-6) * 2, a) * d


# ------------------------------------------------------------------ the ways a surface is unrolled into two numbers
class ViewDom:
    """as a view shows it: u, v are the picture's x, y; the depth goes to the camera"""

    def __init__(self, name):
        self.name = name
        self.d, self.r, self.u = VIEWS[name]
        self.mid = 500.0 if name in ("front", "back", "top") else None

    def pos(self, uv, depth):
        uv = np.atleast_2d(uv)
        return (uv[:, :1] - 500) * self.r + (500 - uv[:, 1:2]) * self.u + np.reshape(depth, (-1, 1)) * self.d

    def out(self, uv):
        return np.repeat(self.d[None], len(np.atleast_2d(uv)), 0)

    def coords(self, p):
        return np.stack([500 + p @ self.r, 500 - p @ self.u], 1), p @ self.d


class RoundDom:
    """unrolled round an axis through the piece's middle: "vertical" (u the arc from the front to the piece's own left
    and on to the back, v the picture's height) or "across" (u the front picture's x, v the arc from the front over
    the top to the back)"""

    def __init__(self, axis, centre, radius):
        self.axis, self.c, self.R = axis, centre, radius
        self.name = axis
        self.mid = 500.0 if axis == "across" else 0.0

    def _dir(self, uv):
        uv = np.atleast_2d(uv)
        if self.axis == "vertical":
            a = uv[:, 0] / self.R
            return np.stack([np.sin(a), -np.cos(a), 0 * a], 1)
        a = uv[:, 1] / self.R
        return np.stack([0 * a, -np.cos(a), np.sin(a)], 1)

    def pos(self, uv, depth):
        uv = np.atleast_2d(uv)
        o = np.zeros((len(uv), 3)) + self.c
        if self.axis == "vertical":
            o[:, 0], o[:, 2] = 0, 500 - uv[:, 1]
        else:
            o[:, 0] = uv[:, 0] - 500
        return o + self._dir(uv) * np.reshape(depth, (-1, 1))

    out = _dir

    def coords(self, p):
        if self.axis == "vertical":
            a = np.arctan2(p[:, 0], self.c[1] - p[:, 1])
            return np.stack([a * self.R, 500 - p[:, 2]], 1), np.hypot(p[:, 0], p[:, 1] - self.c[1])
        a = np.arctan2(p[:, 2] - self.c[2], self.c[1] - p[:, 1])
        a = np.where(a < -math.pi / 2, a + 2 * math.pi, a)
        return np.stack([p[:, 0] + 500, a * self.R], 1), np.hypot(p[:, 2] - self.c[2], p[:, 1] - self.c[1])


class Kit:
    def __init__(self, folder):
        self.dir = Path(folder)
        z = np.load(self.dir / "base.npz")
        v = z["v"].astype(float)
        self.lo, self.hi = v.min(0), v.max(0)
        self.S = 900.0 / float((self.hi - self.lo).max())
        self.C = (self.lo + self.hi) / 2
        self.v = self.to_px(v)
        self.n = z["n"].astype(float)[:, [0, 2, 1]] * [1, -1, 1]
        self.uv, self.f = z["uv"].astype(float), z["f"].astype(np.int64)
        self.moved = np.zeros(len(self.v), bool)
        self.prog = json.loads((self.dir / "program.json").read_text(encoding="utf-8")) if (self.dir / "program.json").exists() else {}
        self.sym = self.prog.get("symmetric", True)
        self.wraps, self.drawn = {}, None
        self.notes, self.parts = [], []   # (what the assistant is told; the parts built)

    def to_px(self, v):
        return ((v - self.C) * self.S)[:, [0, 2, 1]] * [1, -1, 1]

    def from_px(self, q):
        return (q * [1, -1, 1])[:, [0, 2, 1]] / self.S + self.C

    # -------------------------------------------------------------- the base's own shape
    def area_of(self, op, feather=18):
        """0..1 for every vertex: inside the operation's outline, facing its view"""
        dom = ViewDom(op["view"])
        w = np.zeros(len(self.v))
        for s in (1, -1) if self.sym and op.get("side", "both") != "one" else (1,):
            p, n = self.v * [s, 1, 1], self.n * [s, 1, 1]
            uv, _ = dom.coords(p)
            ok = in_polygon(uv, op["outline"]) & (n @ dom.d > 0.05)
            if ok.any():
                w[ok] = np.maximum(w[ok], np.clip(to_edge(uv[ok], op["outline"]) / feather, 0.05, 1))
        return w

    def follow(self):
        """the smooth base taken to the drawing's silhouettes (pics.follow): each view moves what it sees"""
        f = self.dir / "follow.npz"
        if self.prog.get("base") != "smooth" or not f.is_file():
            return
        z = np.load(f)
        total, count = np.zeros_like(self.v), np.zeros_like(self.v)
        for name in z.files:
            dom, g = ViewDom(name), z[name].astype(float)
            uv, dep = dom.coords(self.v)
            # (the front speaks for the front half, the back for the back one: a neck does not go with the chin before it)
            t = np.clip((dep + 60) / 120, 0.02, 1)[:, None]
            n = len(g)
            q = np.clip(uv / 1000 * n, 0, n - 1.001)
            i = q.astype(int)
            a = q - i
            m = sum(g[i[:, 1] + dy, i[:, 0] + dx] * (np.abs(1 - dx - a[:, 0]) * np.abs(1 - dy - a[:, 1]))[:, None] for dx in (0, 1) for dy in (0, 1))
            total += (m[:, :1] * dom.r - m[:, 1:] * dom.u) * t
            count += (np.abs(dom.r) + np.abs(dom.u)) * t
        move = total / np.maximum(count, 1e-6)
        self.v = self.v + move
        self.moved |= np.linalg.norm(move, axis=1) > 0.05
        self.n = np.where(self.moved[:, None], vertex_normals(self.v, self.f, weld(self.v)), self.n)

    def carved(self):
        """the piece carved by the drawing (carve.py) in place of the original"""
        z = np.load(self.drawn / "drawn.npz")
        self.v, self.f = z["v"].astype(float), z["f"].astype(np.int64)
        self.n = vertex_normals(self.v, self.f, np.arange(len(self.v)))
        self.uv, self.moved = np.zeros((len(self.v), 2)), np.zeros(len(self.v), bool)
        self.paint = [str(n) for n in z["views"]], z["w"].astype(float)

    def shape(self):
        at = self.dir / f"drawn_{self.prog.get('drawing') or 0}"
        if self.prog.get("base") == "drawn" and (at / "drawn.npz").is_file():
            self.drawn = at
            self.carved()
        self.follow()
        for op in self.prog.get("shape", []):
            try:
                kind = op["type"]
                ids = weld(self.v)
                if kind in ("smooth", "flatten"):
                    w = self.area_of(op) if op.get("outline") else np.ones(len(self.v))
                    if w.max() < 0.05:
                        raise Bad("the outline covers no part of the piece facing this view")
                    g = Graph(self.f, ids)
                    new = g.smooth(self.v, (w > 0.05).astype(float), 500) if kind == "flatten" else \
                        g.smooth(self.v, w, max(1, round(op.get("amount", 30))), 0.52)
                elif kind == "pull":
                    dom = ViewDom(op["view"])
                    uv, dep = dom.coords(self.v)
                    near = np.linalg.norm(uv - op["at"], axis=1) < max(12.0, op["radius"] * 0.35)
                    near &= self.n @ dom.d > 0
                    if not near.any():
                        raise Bad("there is nothing of the piece at this point")
                    c = dom.pos([op["at"]], dep[near].max())[0]
                    dx, dy, dz = op["move"]
                    move = dom.r * dx - dom.u * dy + dom.d * dz
                    new = self.v.copy()
                    for s in (1, -1) if self.sym and op.get("side", "both") != "one" else (1,):
                        t = np.clip(1 - np.linalg.norm(self.v - c * [s, 1, 1], axis=1) / op["radius"], 0, 1)
                        w = (t * t * (3 - 2 * t))[:, None]
                        if s < 0 and abs(c[0]) < op["radius"]:   # (both sides reach the middle: the stronger one)
                            w = np.maximum(0, w - np.abs(first) / max(np.abs(move).max(), 1e-9))
                        d = w * move * [s, 1, 1]
                        first = np.abs(d).max(1, keepdims=True) if s > 0 else 0
                        new += d
                else:
                    raise Bad(f"unknown type {kind}")
                self.moved |= np.linalg.norm(new - self.v, axis=1) > 0.05
                self.v = new
                nn = vertex_normals(self.v, self.f, ids)
                self.n = np.where(self.moved[:, None], nn, self.n)
            except (Bad, KeyError, TypeError, IndexError) as e:
                self.notes.append(f"shape {op.get('type')}: {e}")

    def make_hull(self):
        """the smooth body the plates lie on: remeshed evenly, its dents and bumps smoothed away"""
        me = bpy.data.meshes.new("hull")
        ids = weld(self.v)
        _, first = np.unique(ids, return_index=True)
        f = ids[self.f]
        f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 2] != f[:, 0])]
        me.from_pydata(self.v[first].tolist(), [], f.tolist())
        o = bpy.data.objects.new("hull", me)
        bpy.context.scene.collection.objects.link(o)
        m = o.modifiers.new("r", "REMESH")
        m.mode, m.voxel_size = "VOXEL", 9.0
        bpy.context.view_layer.update()
        r = o.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        v = np.empty(len(r.vertices) * 3)
        r.vertices.foreach_get("co", v)
        v = v.reshape(-1, 3)
        r.calc_loop_triangles()
        t = np.empty(len(r.loop_triangles) * 3, np.int64)
        r.loop_triangles.foreach_get("vertices", t)
        t = t.reshape(-1, 3)
        bpy.data.objects.remove(o)
        if len(v) < 200 or (np.ptp(v, 0) < np.ptp(self.v, 0) * 0.85).any():   # (an open thin shell: no volume to remesh)
            v, t = self.v[first], f
        ids = np.arange(len(v))
        g = Graph(t, ids)
        # (what is shown as a new smooth base is evened harder than what the plates are measured on)
        self.hull = g.smooth(v, np.ones(len(v)), 20 + 3 * round(self.prog.get("base_smooth", 40)), 0.507), t
        v = g.smooth(v, np.ones(len(v)), 45, 0.52)
        self.even = v, t
        self.tree = BVHTree.FromPolygons(v.tolist(), t.tolist())
        c = (v.min(0) + v.max(0)) / 2
        self.axis_c = np.array([0.0, c[1], c[2]])
        self.R = float(np.median(np.hypot(v[:, 0], v[:, 1] - c[1])))

    # -------------------------------------------------------------- outlines
    def dom_of(self, spec, points):
        views = {p[0] if isinstance(p[0], str) else spec.get("view") for p in points}
        if None in views or not views <= set(VIEWS):
            raise Bad(f"unknown view, use one of {', '.join(VIEWS)}")
        round_ = spec.get("around")
        if len(views) == 1 and not round_:
            return ViewDom(views.pop())
        return RoundDom(round_ or "vertical", self.axis_c, self.R)

    def cast(self, dom, uv, tree=None):
        """the outermost depth under each (u, v); nan where there is nothing"""
        o, d = dom.pos(uv, 3000.0), dom.out(uv)
        out = np.full(len(o), np.nan)
        for i, (a, b) in enumerate(zip(o, d)):
            h = (tree or self.tree).ray_cast(Vector(a), Vector(-b))
            if h[0]:
                out[i] = 3000.0 - h[3]
        return out

    def outline(self, spec, points, dom, closed=True):
        """the part's points -> its domain's; a run of points of one view stays straight in that view"""
        views = [p[0] if isinstance(p[0], str) else spec.get("view") for p in points]
        xy = [np.array(p[-2:], float) for p in points]
        if isinstance(dom, ViewDom):
            return soften(xy, closed) if spec.get("soft") else xy
        got = []
        for i in range(len(xy)):
            k = (i + 1) % len(xy)
            run = [xy[i]]
            if views[k] == views[i] and (closed or k):
                run = list(dense([xy[i], xy[k]], 30)[: max(1, round(np.linalg.norm(xy[k] - xy[i]) / 30))])
            v = ViewDom(views[i])
            t = self.cast(v, np.array(run))
            for q, dep in zip(run, t):
                if not np.isnan(dep):
                    p = v.pos([q], dep)
                    got.append((views[i], p[0]))
        if len(got) < (3 if closed else 2):
            raise Bad("most of the outline lies off the piece")
        if self.sym and spec.get("side") != "one" and len(set(views)) > 1:
            # the front shows the piece's own left on the right, the back the other way round: on a symmetric piece the
            # views' points that fell on opposite sides mean the same side
            mean = {v: float(np.mean([p[0] for w, p in got if w == v])) for v in set(views)}
            got = [(v, p * [-1, 1, 1] if mean[v] < 0 else p) for v, p in got]
        out = [dom.coords(p[None])[0][0] for _, p in got]
        if dom.axis == "vertical":   # (the arc unrolled without a jump at the back)
            turn = 2 * math.pi * dom.R
            for i in range(1, len(out)):
                out[i][0] -= round((out[i][0] - out[i - 1][0]) / turn) * turn
        return soften(out, closed) if spec.get("soft") else out

    def complete(self, pts, dom, spec):
        """side "middle": half an outline from the middle line to the middle line, finished by its mirror"""
        p = np.array(pts, float)
        if dom.mid is None:
            raise Bad('side "middle" needs the front, back or top view')
        mid = dom.mid
        if isinstance(dom, RoundDom) and dom.axis == "vertical":
            half = math.pi * dom.R
            mid = round(float(p[:, 0].mean()) / half) * half
        s = 1 if p[:, 0].mean() >= mid else -1
        p[:, 0] = mid + s * np.maximum(s * (p[:, 0] - mid), 0)
        ends = np.abs(p[[0, -1], 0] - mid)
        if ends.max() < 25:   # (its ends meant to lie on the middle line)
            p[[0, -1], 0] = mid
        q = p[::-1].copy()
        q[:, 0] = 2 * mid - q[:, 0]
        both = np.concatenate([p, q])
        keep = np.linalg.norm(both - np.roll(both, 1, 0), axis=1) > 0.5
        return list(both[keep])

    # -------------------------------------------------------------- a smooth surface under a part
    def fit(self, dom, uv, tree=None, deg=3):
        uv = np.asarray(uv, float)
        t = self.cast(dom, uv, tree)
        ok = ~np.isnan(t)
        if ok.mean() < 0.45:
            raise Bad(f"{round(100 - 100 * ok.mean())} % of it lies off the piece in this view")
        if ok.sum() < 14:
            deg = 1
        elif ok.sum() < 30:
            deg = min(deg, 2)
        c, s = uv.mean(0), np.abs(uv - uv.mean(0)).max(0) + 1e-9

        def basis(q):
            a, b = ((np.atleast_2d(q) - c) / s).T
            return np.stack([a**i * b**j for i in range(deg + 1) for j in range(deg + 1 - i)], 1)

        A = basis(uv[ok])
        y = t[ok]
        # the outer surface leads: an undercut's far hits must not pull the plate in
        w = (y > np.percentile(y, 75) - 260).astype(float)
        reg = 1e-3 * np.eye(A.shape[1])
        for _ in range(14):
            k = np.linalg.lstsq(np.vstack([A * w[:, None], reg]), np.concatenate([y * w, np.zeros(A.shape[1])]), rcond=None)[0]
            e = y - A @ k
            w = 1 / np.sqrt(1 + (e / np.where(e < 0, 4, 8)) ** 2)
        rough = float(np.median(np.abs(e)))
        lo, hi = y.min() - 20, y.max() + 20

        def depth(q):
            return np.clip(basis(q) @ k, lo, hi)

        def normal(q):
            q = np.atleast_2d(q)
            g = 3.0
            du = dom.pos(q + [g, 0], depth(q + [g, 0])) - dom.pos(q - [g, 0], depth(q - [g, 0]))
            dv = dom.pos(q + [0, g], depth(q + [0, g])) - dom.pos(q - [0, g], depth(q - [0, g]))
            n = np.cross(du, dv)
            n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
            o = dom.out(q)
            n *= np.sign((n * o).sum(1, keepdims=True) + 1e-12)
            # (a surface that turns away from the view: its height leans no more than 60 degrees off it)
            c_ = (n * o).sum(1, keepdims=True)
            n = np.where(c_ < 0.5, n + (0.5 - c_) * o, n)
            return n / np.linalg.norm(n, axis=1, keepdims=True)

        return depth, normal, rough

    def sheet(self, dom, pts, folds, tree, smooth, near=22.0, lifts=(), stiff=0.02):
        """a plate like bent sheet metal: even between its folds, free to turn at them, laid on the surface under it
        -> depth(uv), the folds as they run inside the outline"""
        s = float(np.clip(math.sqrt(abs(area(pts))) / 9, 16, 45))
        rim = dense(pts, s)
        n, q, edges, lines, up = len(rim), list(rim), [], [], []
        for m, ln in enumerate(folds):
            ln = np.array(ln, float)
            # (an end meant to lie on the rim is taken past it, so that the fold really reaches the rim)
            for i, k in ((0, 1), (-1, -2)):
                if to_edge(ln[i][None], pts)[0] < 22:
                    u = ln[i] - ln[k]
                    ln[i] = ln[i] + u / (np.linalg.norm(u) + 1e-9) * 30
            ln = np.vstack([dense([a, b], s)[:max(1, round(float(np.linalg.norm(b - a)) / s))] for a, b in zip(ln, ln[1:])] + [ln[-1:]])
            edges += [(len(q) + i, len(q) + i + 1) for i in range(len(ln) - 1)]
            lines += list(zip(ln, ln[1:]))
            up += [lifts[m] if m < len(lifts) else 0.0] * (len(ln) - 1)
            q += list(ln)
        off = lambda p: np.min([to_edge(p, [a, b]) for a, b in lines], axis=0) if lines else np.full(len(p), 1e9)
        lo, hi = rim.min(0), rim.max(0)
        g = np.stack(np.meshgrid(np.arange(lo[0] + s / 2, hi[0], s), np.arange(lo[1] + s / 2, hi[1], s)), -1).reshape(-1, 2)
        g = g[in_polygon(g, rim)]
        if len(g):
            g = g[(to_edge(g, rim) > s * 0.5) & (off(g) > s * 0.5)]
        q += list(g)
        vv, ee, ff, _, eo, _ = delaunay_2d_cdt([Vector(p) for p in q], edges, [list(range(n))], 1, 1e-4)
        vv = np.array([tuple(p) for p in vv])
        ff = [t for t in ff if in_polygon(vv[list(t)].mean(0)[None], rim)[0] and abs(area(vv[list(t)])) > 1e-3]
        if not ff:
            return smooth, []
        # (Blender numbers the constraint edges first, the face's sides after them)
        fold = {tuple(sorted(e)) for e, o in zip(ee, eo) if any(k < len(edges) for k in o)}
        sides = {}
        for t in ff:
            for i in range(3):
                sides.setdefault(tuple(sorted((t[i], t[i - 2]))), []).append(t[i - 1])
        fold = {e for e in fold if len(sides.get(e, ())) == 2}
        hinge = np.array([(a, b, *o) for (a, b), o in sides.items() if len(o) == 2 and (a, b) not in fold]).reshape(-1, 4)
        N = len(vv)
        t = self.cast(dom, vv, tree)
        z0 = smooth(vv)
        ok = ~np.isnan(t)
        # (a ray past the body's edge meets something far behind it: that says nothing about the plate)
        ok &= np.abs(np.nan_to_num(t) - z0) < 90
        y = np.where(ok, np.nan_to_num(t), z0)
        # (the body under a fold is rounded off: the facets meet above it, the higher the clearer the drawn light turns there)
        far = off(vv)
        w0 = np.where(ok, np.where(far < near, 0.12, 1.0), 0.03) / 7.0
        if lines and max(up):
            d = np.array([to_edge(vv, [a, b]) for a, b in lines])
            on = d.min(0) < 1.0
            y = y + np.where(on, np.array(up)[d.argmin(0)], 0.0)
            w0 = np.where(ok & on, 0.6 / 7.0, w0)
        # flat in space, whatever the way the surface is unrolled: the fourth corner of each two triangles lies in the plane
        # of the other three
        o3, out3 = dom.pos(vv, 0.0), dom.out(vv)
        w, z = w0.copy(), z0
        for _ in range(10):
            p3 = o3 + out3 * z[:, None]
            if len(hinge):
                a, b, c, d = p3[hinge].transpose(1, 0, 2)
                nn = np.cross(b - a, c - a) - np.cross(b - a, d - a)
                nn /= np.linalg.norm(nn, axis=1, keepdims=True) + 1e-9
                u = b - a
                ln = np.linalg.norm(u, axis=1) + 1e-9
                u = u / ln[:, None]
                side = np.cross(nn, u)
                hc, hd = ((c - a) * side).sum(1), -((d - a) * side).sum(1)
                hc, hd = np.maximum(np.abs(hc), 2.0), np.maximum(np.abs(hd), 2.0)
                sc, sd = ((c - a) * u).sum(1) / ln, ((d - a) * u).sum(1) / ln
                # (the turn at the side a-b: the two far corners' heights over their distances)
                lam = np.stack([-(1 - sc) / hc - (1 - sd) / hd, -sc / hc - sd / hd, 1 / hc, 1 / hd], 1)
                k = np.sqrt(ln * np.minimum(hc, hd)) / s / stiff
                lam *= k[:, None]
                B = np.zeros((len(hinge), N))
                np.add.at(B, (np.arange(len(hinge))[:, None], hinge), lam * np.einsum("ij,ikj->ik", nn, out3[hinge]))
                r = -(lam * np.einsum("ij,ikj->ik", nn, o3[hinge])).sum(1)
            else:
                B, r = np.zeros((0, N)), np.zeros(0)
            z = np.linalg.lstsq(np.vstack([B, np.diag(w)]), np.concatenate([r, y * w]), rcond=None)[0]
            e = y - z
            w = w0 / np.sqrt(1 + (e / np.where(e < 0, 7, 12)) ** 2)
        z = np.clip(z, z0 - 60, z0 + 60)
        T = np.array([t[:3] for t in ff])
        a, b, c = vv[T].transpose(1, 0, 2)
        det = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])

        def depth(uv):
            uv = np.atleast_2d(uv)
            out = np.empty(len(uv))
            for at in range(0, len(uv), 2000):
                p = uv[at:at + 2000, None]
                l1 = ((b[:, 0] - p[..., 0]) * (c[:, 1] - p[..., 1]) - (c[:, 0] - p[..., 0]) * (b[:, 1] - p[..., 1])) / det
                l2 = ((c[:, 0] - p[..., 0]) * (a[:, 1] - p[..., 1]) - (a[:, 0] - p[..., 0]) * (c[:, 1] - p[..., 1])) / det
                l3 = 1 - l1 - l2
                k = np.minimum(np.minimum(l1, l2), l3).argmax(1)
                i = np.arange(len(p))
                out[at:at + 2000] = l1[i, k] * z[T[k, 0]] + l2[i, k] * z[T[k, 1]] + l3[i, k] * z[T[k, 2]]
            return out

        return depth, [(vv[a], vv[b]) for a, b in fold]

    def wrap(self, spec, dom, step=6.0):
        """a plate the drawing shows in several views: on the unrolled body every place belongs to the views that look at it
        squarely, the outlines run into one another between them -> its outline, its folds"""
        middle = spec.get("side") == "middle"
        polys, some = {}, []
        for name, s in spec["views"].items():
            v = ViewDom(name)
            p = np.array(self.complete(s["outline"], v, spec) if s.get("middle") else s["outline"], float)
            polys[name] = v, p
            lo, hi = p.min(0), p.max(0)
            g = np.stack(np.meshgrid(np.linspace(lo[0], hi[0], 20), np.linspace(lo[1], hi[1], 20)), -1).reshape(-1, 2)
            g = np.vstack([dense(p, 20.0), g[in_polygon(g, p)]])
            d = self.cast(v, g)
            q = v.pos(g[~np.isnan(d)], d[~np.isnan(d)])
            some.append(q)
        some = np.vstack(some)
        if len(some) < 8:
            raise Bad("most of it lies off the piece")
        if middle:
            some = some[some[:, 0] > -5]
        uv, _ = dom.coords(some)
        lo, hi = np.percentile(uv, 1, axis=0) - 30, np.percentile(uv, 99, axis=0) + 30
        U = np.arange(dom.mid + step / 2 if middle else lo[0], hi[0], step)
        V = np.arange(lo[1], hi[1], step)
        if len(U) < 3 or len(V) < 3 or len(U) * len(V) > 60000:
            raise Bad("its views do not fit together")
        q = np.stack(np.meshgrid(U, V), -1).reshape(-1, 2)
        o, out = dom.pos(q, 3000.0), dom.out(q)
        P, n = np.zeros((len(q), 3)), np.zeros((len(q), 3))
        hit = np.zeros(len(q), bool)
        for k, (a, b) in enumerate(zip(o, out)):
            h = self.tree.ray_cast(Vector(a), Vector(-b))
            if h[0]:
                P[k], n[k], hit[k] = h[0], h[1], True
        n *= np.sign((n * out).sum(1, keepdims=True) + 1e-9)
        n = n.reshape(len(V), len(U), 3)
        for _ in range(3):
            m = np.pad(n, ((1, 1), (1, 1), (0, 0)), mode="edge")
            n = (m[1:-1, 1:-1] * 2 + m[:-2, 1:-1] + m[2:, 1:-1] + m[1:-1, :-2] + m[1:-1, 2:]) / 6
        n = n.reshape(-1, 3)
        n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-9
        weight, dist = {}, {}
        for name, (v, p) in polys.items():
            c, at = v.coords(P)
            # (what the view does not see there - a neck behind a chin - it says nothing about)
            top = np.nan_to_num(self.cast(v, c), nan=1e9)
            weight[name] = np.where(np.abs(top - at) < 30, np.clip(n @ v.d, 0, 1) ** 6 + 1e-7, 1e-12)
            dist[name] = to_edge(c, p) * np.where(in_polygon(c, p), 1, -1)
        all_ = sum(weight.values())
        # (far inside one view's outline says no more than near inside: else it would outweigh the view that looks squarely)
        sd = sum(weight[k] * np.clip(dist[k], -16, 16) for k in polys) / all_
        sd = np.where(hit & (all_ > 5e-8), sd, -6.0).reshape(len(V), len(U))
        for _ in range(3):
            m = np.pad(sd, 1, mode="edge")
            sd = (m[1:-1, 1:-1] * 2 + m[:-2, 1:-1] + m[2:, 1:-1] + m[1:-1, :-2] + m[1:-1, 2:]) / 6
        if middle:
            sd = np.hstack([sd[:, ::-1], sd])
            U = np.concatenate([2 * dom.mid - U[::-1], U])
        ln = zero_line(sd)
        if ln is None:
            raise Bad("nothing of it lies on the piece")
        ln = np.stack([U[0] + ln[:, 0] * step, V[0] + ln[:, 1] * step], 1)
        # the corners the drawing gives come back sharp where their view looks squarely
        keep, w = {}, len(U) // 2 if middle else len(U)
        for name, (v, p) in polys.items():
            for i, q in enumerate(p):
                a, b = q - p[i - 1], p[(i + 1) % len(p)] - q
                if abs(math.degrees(math.atan2(a[0] * b[1] - a[1] * b[0], a @ b))) < 18:
                    continue
                m = p.mean(0)
                d = self.cast(v, np.array([q, q + (m - q) / (np.linalg.norm(m - q) + 1e-9) * 5]))
                d = d[~np.isnan(d)]
                if not len(d):
                    continue
                c = dom.coords(v.pos(q[None], d[:1]))[0][0]
                x = abs(c[0] - dom.mid) if middle else c[0] - U[0]
                k = int(np.clip(round((c[1] - V[0]) / step), 0, len(V) - 1)) * w + int(np.clip(round(x / step - (0.5 if middle else 0)), 0, w - 1))
                r = np.linalg.norm(ln - c, axis=1)
                if weight[name][k] / all_[k] > 0.7 and r.min() < 16:
                    i = int(r.argmin())
                    if i not in keep or keep[i][0] > r[i]:
                        keep[i] = r[i], c
        if len(keep) > 1:
            at, pts = sorted(keep), []
            for i, j in zip(at, at[1:] + [at[0] + len(ln)]):
                run = np.vstack([keep[i][1], ln[np.arange(i + 1, j) % len(ln)], keep[j % len(ln)][1]])
                pts += line_plain(run, 4.0)[:-1]
        else:
            pts = plainer(ln, 3.2)
        if spec.get("soft"):
            pts = soften(pts, True, 30)
        folds, lifts, kept = [], [], np.zeros((0, 2))
        for name, s in spec["views"].items():
            v = polys[name][0]
            for f, up in zip(s.get("folds", []), s.get("lifts") or [0.0] * 99):
                f = np.vstack([dense([a, b], 9.0)[:max(1, round(float(np.linalg.norm(np.subtract(b, a))) / 9))] for a, b in zip(f, f[1:])] + [np.array(f[-1:], float)])
                d = self.cast(v, f)
                good = ~np.isnan(d)
                q3 = v.pos(f, np.nan_to_num(d))
                c, _ = dom.coords(q3)
                k = np.clip(np.round((c - [U[-1] - (len(U) - 1) * step, V[0]]) / step).astype(int), 0, [len(U) - 1, len(V) - 1])
                if middle:   # (the weights were laid out on one half)
                    k[:, 0] = np.clip(np.round((np.abs(c[:, 0] - dom.mid) - step / 2) / step).astype(int), 0, len(U) // 2 - 1)
                w = len(U) // 2 if middle else len(U)
                at = k[:, 1] * w + k[:, 0]
                good &= weight[name][at] / all_[at] > 0.42
                if len(kept):
                    good &= np.linalg.norm(c[:, None] - kept[None], axis=2).min(1) > 20
                run = []
                for p, g in list(zip(c, good)) + [(None, False)]:
                    if g:
                        run.append(p)
                        continue
                    if len(run) > 3:
                        r = np.array(run)
                        folds.append(r[[0, *[int(x) for x in np.linspace(0, len(r) - 1, max(2, round(len(r) / 6)))][1:]]])
                        lifts.append(up)
                    run = []
            kept = np.vstack([kept, *folds]) if folds else kept
        if middle:
            folds += [np.array([[2 * dom.mid - a, b] for a, b in f]) for f in folds]
        return pts, folds, lifts * 2

    # -------------------------------------------------------------- parts
    def grain(self, dom, depth, uv):
        """the widest grid step that keeps the plate within 2 px of its smooth surface"""
        for step in (170.0, 120.0, 85.0, 62.0):
            off = 0.0
            for d in ([step / 2, 0], [0, step / 2]):
                a, b = uv + d, uv - d
                off = max(off, float(np.percentile(np.linalg.norm((dom.pos(a, depth(a)) + dom.pos(b, depth(b))) / 2 - dom.pos(uv, depth(uv)), axis=1), 90)))
            if off < 2.0:
                return step
        return 46.0

    def plate(self, spec, pts, dom):
        """walls, a bevel and an even top over the outline"""
        h, b = spec.get("height", 25.0), spec.get("bevel", 7.0)
        if spec.get("side") == "middle":
            pts = self.complete(pts, dom, spec)
        pts = untangle(pts)
        if spec.get("inset"):
            pts = untangle(inset(np.array(pts), spec["inset"]))
        x = crosses(pts)
        if x:
            raise Bad(f"the outline crosses itself (its sides {x[0] + 1} and {x[1] + 1}); give the points in order round the edge")
        if abs(area(pts)) < 60:
            raise Bad("the outline is too small")
        p = np.array(pts)
        lo, hi = p.min(0), p.max(0)
        seen = np.stack(np.meshgrid(np.linspace(lo[0], hi[0], 18), np.linspace(lo[1], hi[1], 18)), -1).reshape(-1, 2)
        seen = np.vstack([dense(pts, 28.0), seen[in_polygon(seen, p)]])
        on = next((q for q in self.parts if q["id"] == spec.get("on")), None)
        if spec.get("on") and not on:
            raise Bad(f"\"on\": there is no part {spec['on']} before it")
        depth, normal, rough = self.fit(dom, seen, on and on["tree"], 3 if not on else 2)
        if rough > 14 and not on and not spec.get("cells"):
            self.notes.append(f"{spec['id']}: the surface under it is bent ({round(rough)} px off a smooth sheet): split it or flatten that place")
        step = self.grain(dom, depth, seen)
        creases = []
        if spec.get("folds") or spec.get("_folds") or rough > 9 and not on:
            lines = list(spec.get("_folds") or []) or [self.outline({**spec, "soft": False}, ln, dom, closed=False) for ln in spec.get("folds") or []]
            lifts = list(spec.get("lifts") or [0.0] * len(lines))
            if spec.get("side") == "middle" and dom.mid is not None:   # (given on one half, like the outline)
                for ln, up in list(zip(lines, lifts)):
                    twin = [np.array([2 * dom.mid - q[0], q[1]]) for q in ln]
                    if max(abs(q[0] - dom.mid) for q in ln) > 3:
                        lines.append(twin)
                        lifts.append(up)
            depth, creases = self.sheet(dom, np.array(pts), lines, on and on["tree"], depth, lifts=lifts)
            step = max(step, 62.0)
        line = dense(pts, step * 0.7)
        if area(line) < 0:   # (one way round, so the walls face outside with the top)
            line = line[::-1]
        thin = 2 * abs(area(pts)) / max(np.linalg.norm(p - np.roll(p, 1, 0), axis=1).sum(), 1)
        b = min(b, thin * 0.6)
        inn = inset(line, b)
        while b > 0.6 and (crosses(inn) or abs(area(inn)) < 10):
            b *= 0.6
            inn = inset(line, b)
        lo, hi = inn.min(0), inn.max(0)
        g = np.stack(np.meshgrid(np.arange(lo[0] + step / 2, hi[0], step), np.arange(lo[1] + step / 2, hi[1], step)), -1).reshape(-1, 2)
        if len(g):
            g = g[in_polygon(g, inn)]
        if len(g):
            g = g[to_edge(g, inn) > step * 0.4]
        # a plate's end past the body's bend follows the body instead of standing out from it like a fin
        # (measured across the plate: on the slope of a crown the same gap is much longer along the view)
        square = lambda q: np.clip(np.abs((normal(q) * dom.out(q)).sum(1)), 0.2, 1)

        def hug(q):
            d = depth(q)
            if on:
                return d
            t = self.cast(dom, q)
            low = np.minimum(d, np.nan_to_num(t) + (24.0 if creases else 12.0) / square(q))
            return np.where(np.isnan(t), d, np.maximum(low, d - 40.0))   # (a ray past the body's edge meets something far behind it)

        loose = not on and float(((depth(line) - hug(line)) * square(line)).max()) > 8
        k, N = len(inn), len(line)
        if creases:
            f_ = np.array([q for e in creases for q in e]).reshape(-1, 2)
            if len(g):
                g = g[np.min([to_edge(g, e) for e in creases], axis=0) > step * 0.35]
            g = np.vstack([f_, g])
        vv, _, ff, *_ = delaunay_2d_cdt([Vector(q) for q in np.vstack([inn, g])], [(k + 2 * i, k + 2 * i + 1) for i in range(len(creases))], [list(range(k))], 1, 1e-6)
        vv = np.array([tuple(q) for q in vv])
        if len(vv) < k or np.abs(vv[:k] - inn).max() > 1e-3 or not ff:
            raise Bad("the outline could not be filled; give fewer points, in order round the edge")
        P = lambda q, d: dom.pos(q, hug(q) if loose else depth(q)) + normal(q) * np.reshape(d, (-1, 1))
        # the walls go down to the body, however far it falls away under the rim: no slit to look into
        sink = np.full(N, 6.0 if on else 24.0)
        if not on:
            t = self.cast(dom, inset(line, min(b, 6.0)))
            fall = np.where(np.isnan(t), 70.0, depth(line) - np.nan_to_num(t) + 14)
            sink = np.clip(np.maximum(np.maximum(fall, np.roll(fall, 1)), np.roll(fall, -1)), 24.0, 130.0)
        v = np.vstack([P(line, -sink), P(line, h - b * 0.8), P(vv, h)])
        i = np.arange(N)
        j = (i + 1) % N
        faces = [(a, c, N + c, N + a) for a, c in zip(i, j)] + [(N + a, N + c, 2 * N + c, 2 * N + a) for a, c in zip(i, j)]
        kind = [0] * N + [1] * N + [0] * len(ff)
        faces += [tuple(2 * N + q for q in t) for t in ff]
        # its underside, for where the plate stands off the body (what nobody sees is taken away in join)
        _, _, under, *_ = delaunay_2d_cdt([Vector(q) for q in line], [], [list(range(N))], 1, 1e-6)
        if not on and max((max(t) for t in under), default=N) < N:
            m = len(v)
            v = np.vstack([v, v[:N]])
            faces += [tuple(m + q for q in t[::-1]) for t in under]
            kind += [0] * len(under)
        else:
            under = []
        top = np.array([2 * N + q for t in ff for q in t[:3]]).reshape(-1, 3)
        nrm = np.cross(v[top[:, 1]] - v[top[:, 0]], v[top[:, 2]] - v[top[:, 0]]).sum(0)
        flip = nrm @ normal(vv).sum(0) < 0
        d = h + 2.0
        ring = inset(line, -d)
        while d > 1.5 and (crosses(ring) or abs(area(ring)) < abs(area(line))):   # (a narrow notch: the walls take less room)
            d *= 0.6
            ring = inset(line, -d)
        return dict(v=v, faces=faces, kind=kind, flip=flip, dom=dom, line=line, depth=depth, h=h, on=bool(on), edge=P(line, h), normal=normal,
                    chart=np.vstack([ring, line, vv] + ([line + [np.ptp(ring[:, 0]) + 40, 0]] if under else [])), rim=lambda d: P(untangle(inset(line, -d)), h * 0.5))

    def turned(self, spec):
        """a turned piece: rings of a profile [[radius, height], ...] round a point"""
        dom = ViewDom(spec["view"])
        at = np.array(spec["at"], float)
        prof = [(max(0.0, float(r)), float(z)) for r, z in spec["profile"]]
        R = max(r for r, _ in prof)
        a = np.linspace(0, 2 * math.pi, 25)[:-1]
        ring = at + np.stack([np.cos(a), np.sin(a)], 1) * R * 0.95
        on = next((q for q in self.parts if q["id"] == spec.get("on")), None)
        t = self.cast(dom, np.vstack([ring, at[None]]), on and on["tree"])
        if np.isnan(t).mean() > 0.4:
            raise Bad("most of it lies off the piece in this view")
        base = float(np.nanmedian(t) if spec.get("axis") == "surface" else np.nanpercentile(t[:-1], 80))
        axis, right, up = dom.d, dom.r, dom.u
        if spec.get("axis") == "surface":
            _, normal, _ = self.fit(dom, np.vstack([ring, at[None], at + (ring - at) * 0.5]), on and on["tree"], 1)
            axis = normal([at])[0]
            right = np.cross(up, axis)
            right /= np.linalg.norm(right)
            up = np.cross(axis, right)
        c = dom.pos([at], base)[0]
        seg = 36 if R > 60 else 22 if R > 22 else 14
        fall = np.nanmin(np.where(np.isnan(t[:-1]), base, t[:-1])) - base
        prof = [(prof[0][0], min(prof[0][1], 0) - 30.0 + max(-110.0, min(0.0, float(fall))))] + prof
        if not on:   # (closed behind, where it stands off the body)
            prof = [(0.0, prof[0][0 + 1])] + prof
        v = [c + axis * z + (right * math.cos(q) + up * math.sin(q)) * r for r, z in prof for q in np.linspace(0, 2 * math.pi, seg + 1)[:-1]]
        faces, kind = [], []
        for k in range(len(prof) - 1):
            (r0, z0), (r1, z1) = prof[k], prof[k + 1]
            edge = k > (0 if on else 1) and abs(r1 - r0) <= 14 and abs(z1 - z0) <= 14
            for i in range(seg):
                j = (i + 1) % seg
                faces.append((k * seg + i, k * seg + j, (k + 1) * seg + j, (k + 1) * seg + i))
                kind.append(1 if edge else 0)
        if prof[-1][0] > 0.5:
            faces.append(tuple((len(prof) - 1) * seg + i for i in range(seg)))
            kind.append(0)
        line = at + np.stack([np.cos(a), np.sin(a)], 1) * R
        run = [prof[-1][0]]   # (the unrolled profile: each ring as far out as the way over the surface)
        for (r0, z0), (r1, z1) in zip(prof[:0:-1], prof[-2::-1]):
            run.append(run[-1] + max(0.5, math.hypot(r1 - r0, z1 - z0)))
        edge = c + axis * prof[-1][1] + (right * np.cos(a)[:, None] + up * np.sin(a)[:, None]) * R
        chart = np.array([(q * math.cos(b), q * math.sin(b)) for q in run[::-1] for b in np.linspace(0, 2 * math.pi, seg + 1)[:-1]])
        return dict(chart=chart, v=np.array(v), faces=faces, kind=kind, flip=None, dom=dom, line=line, depth=lambda q: np.full(len(np.atleast_2d(q)), base),
                    h=max(z for _, z in prof), on=bool(on), solid=True, edge=edge,
                    rim=lambda d: c + axis * prof[-1][1] * 0.5 + (right * np.cos(a)[:, None] + up * np.sin(a)[:, None]) * (R + d))

    def rivets(self, spec):
        dom = ViewDom(spec["view"])
        at = np.array(spec["at"], float).reshape(-1, 2)
        r, h = spec.get("radius", 7.0), spec.get("height", 5.0)
        on = next((q for q in self.parts if q["id"] == spec.get("on")), None)
        v, faces, chart = [], [], []
        for c in at:
            a = np.linspace(0, 2 * math.pi, 9)[:-1]
            ring = c + np.stack([np.cos(a), np.sin(a)], 1) * r
            try:
                depth, normal, _ = self.fit(dom, np.vstack([ring, c[None], c + (ring - c) * 0.5]), on and on["tree"], 1)
            except Bad:
                continue
            n = normal([c])[0]
            o = dom.pos([c], depth([c]))[0]
            x = np.cross([0, 0, 1] if abs(n[2]) < 0.9 else [1, 0, 0], n)
            x /= np.linalg.norm(x)
            y = np.cross(n, x)
            k0 = len(v)
            prof = [(1.0, -3.0), (1.0, h * 0.25), (0.72, h * 0.78)]
            v += [o + n * z + (x * math.cos(q) + y * math.sin(q)) * r * s for s, z in prof for q in a]
            v.append(o + n * h)
            m = len(a)
            k1 = len(chart) / 6.0 * r   # (one chart a rivet)
            chart += [(k1 + math.cos(q) * r * s, math.sin(q) * r * s) for s in (1.9, 1.3, 0.8) for q in a] + [(k1, 0.0)]
            for k in range(len(prof) - 1):
                faces += [(k0 + k * m + i, k0 + k * m + (i + 1) % m, k0 + (k + 1) * m + (i + 1) % m, k0 + (k + 1) * m + i) for i in range(m)]
            faces += [(k0 + (len(prof) - 1) * m + i, k0 + (len(prof) - 1) * m + (i + 1) % m, k0 + len(prof) * m) for i in range(m)]
        if not v:
            raise Bad("the rivets lie off the piece")
        return dict(v=np.array(v), faces=faces, kind=[0] * len(faces), flip=False, dom=None, on=True, h=h, chart=np.array(chart))

    def build_part(self, spec):
        kind = spec["type"]
        if kind == "plate" and spec.get("views"):
            dom = RoundDom(spec.get("around") or "vertical", self.axis_c, self.R)
            if spec["id"] not in self.wraps:
                self.wraps[spec["id"]] = self.wrap(spec, dom)
            pts, folds, lifts = self.wraps[spec["id"]]
            return self.finished(self.plate({**spec, "side": "one", "_folds": folds, "lifts": lifts}, pts if spec.get("_cut") is None else spec["_cut"], dom), spec)
        if kind == "plate":
            if not spec["outline"]:
                raise Bad("it has no outline")
            dom = self.dom_of(spec, spec["outline"])
            if spec.get("_cut") is not None:
                return self.finished(self.plate({**spec, "side": "one"}, spec["_cut"], dom), spec)
            # (half an outline is an open line: its ends meet on the middle line)
            r = self.plate(spec, self.outline(spec, spec["outline"], dom, spec.get("side") != "middle"), dom)
        elif kind == "strip":
            dom = self.dom_of(spec, spec["line"])
            if spec.get("_cut") is not None:
                return self.finished(self.plate({**spec, "side": "one"}, spec["_cut"], dom), spec)
            ln = np.array(self.outline(spec, spec["line"], dom, closed=False))
            w = spec.get("width", 16.0) / 2
            t = np.gradient(ln, axis=0) if len(ln) > 2 else np.repeat((ln[1] - ln[0])[None], 2, 0)
            t /= np.linalg.norm(t, axis=1, keepdims=True) + 1e-9
            q = np.stack([-t[:, 1], t[:, 0]], 1) * w
            r = self.plate({**spec, "side": "one" if spec.get("side") == "middle" else spec.get("side")}, list(np.vstack([ln + q, (ln - q)[::-1]])), dom)
        elif kind == "round":
            r = self.turned(spec)
        elif kind == "rivets":
            r = self.rivets(spec)
        else:
            raise Bad(f"unknown type {kind}")
        return self.finished(r, spec)

    def finished(self, r, spec):
        r.update(id=spec["id"], mat=spec.get("material"), spec=spec)
        tri = [(t[0], t[i], t[i + 1]) for t in r["faces"] for i in range(1, len(t) - 1)]
        if r["flip"] is None:   # (a closed turned piece: outwards by its volume)
            a, b, c = r["v"][np.array(tri)].transpose(1, 0, 2)
            m = r["v"].mean(0)
            r["flip"] = float(np.einsum("ij,ij->i", a - m, np.cross(b - m, c - m)).sum()) < 0
        if r["flip"]:
            r["faces"] = [t[::-1] for t in r["faces"]]
            tri = [t[::-1] for t in tri]
        if not np.isfinite(r["v"]).all() or np.abs(r["v"]).max() > 1200:
            raise Bad("its points run away from the piece; check the outline")
        r["tree"] = BVHTree.FromPolygons(r["v"].tolist(), tri)
        r["whole"] = spec.get("side") in ("middle", "one") or not self.sym
        return r

    def build(self):
        self.shape()
        self.make_hull()
        for spec in self.prog.get("parts", []):
            try:
                self.parts.append(self.build_part(spec))
            except Bad as e:
                self.notes.append(f"{spec.get('id')}: NOT BUILT - {e}")
            except (KeyError, TypeError, IndexError, ValueError, ZeroDivisionError, np.linalg.LinAlgError) as e:
                self.notes.append(f"{spec.get('id')}: NOT BUILT - bad values ({type(e).__name__}: {e})")
        self.part_ways()

    # -------------------------------------------------------------- no plate through another one
    def samples(self, p):
        lo, hi = p["line"].min(0), p["line"].max(0)
        g = np.stack(np.meshgrid(np.linspace(lo[0], hi[0], 22), np.linspace(lo[1], hi[1], 22)), -1).reshape(-1, 2)
        g = g[in_polygon(g, p["line"])]
        return p["dom"].pos(g, p["depth"](g) + p["h"] * 0.5), self.facing(p, g)

    def facing(self, p, uv):
        return p["normal"](uv) if p.get("normal") else p["dom"].out(uv)

    def over(self, a, b, s, reach=48):
        """which of a's samples lie on b (mirrored: s = -1). The surfaces are compared, not the views: a brow given from
        the front and one given from the side meet at the temple"""
        v, o = a["seen"]
        if not len(v):
            return np.zeros(0, bool)
        uv, d = b["dom"].coords(v * [s, 1, 1])
        r = in_polygon(uv, b["line"])
        if r.any():
            n = self.facing(b, uv[r])
            lean = np.abs((n * b["dom"].out(uv[r])).sum(1))
            r[r] = (np.abs(d[r] - b["depth"](uv[r]) - b["h"] * 0.5) * lean < reach) & ((o[r] * [s, 1, 1] * n).sum(1) > 0.35)
        return r

    def square(self, p, r):
        """how squarely a part's own view looks at the place"""
        if p.get("normal") is None:
            return 1.0
        uv, _ = p["dom"].coords(p["seen"][0])
        k = r if len(r) == len(uv) and r.any() else slice(None)
        return float(np.abs((p["normal"](uv[k]) * p["dom"].out(uv[k])).sum(1)).mean())

    def part_ways(self, gap=8.0):
        """plates given over one another are parted: the one seen less squarely is cut back to an even gap, a small one
        inside a big one becomes its detail, a second copy of the same plate goes"""
        flat = [p for p in self.parts if p["dom"] is not None and not p["on"]]
        for p in flat:
            p["seen"] = self.samples(p)
            p["size"] = abs(area(p["line"]))
        cuts, gone, onto = {}, set(), {}
        for i, a in enumerate(flat):
            for b in flat[i + 1:]:
                if a["id"] in gone or b["id"] in gone or a["id"] in onto or b["id"] in onto:
                    continue
                for s in (1,) if a["whole"] and b["whole"] or not self.sym else (1, -1):
                    ab, ba = self.over(a, b, s), self.over(b, a, s)
                    x, y = float(ab.mean()) if len(ab) else 0.0, float(ba.mean()) if len(ba) else 0.0
                    if max(x, y) < 0.012:
                        continue
                    small, big, z = (a, b, x) if x >= y else (b, a, y)
                    if z > 0.8 and min(x, y) < 0.45 and not small.get("solid") and s > 0:
                        onto[small["id"]] = big
                        continue
                    if min(x, y) > 0.6 and s > 0 and not a.get("solid") and not b.get("solid"):
                        gone.add((a if self.square(a, ab) < self.square(b, ba) else b)["id"])
                        continue
                    p, q = self.square(a, ab), self.square(b, ba)
                    cut_a = b.get("solid") or not a.get("solid") and (p < q if abs(p - q) > 0.08 else a["size"] > b["size"])
                    one, two = (a, b) if cut_a else (b, a)
                    if not one.get("solid"):
                        cuts.setdefault(one["id"], []).append((two, s))
        for p in flat:   # (over the middle line into its own twin)
            if not p["whole"] and p["id"] not in gone and self.over(p, p, -1).mean() > 0.012 and not p.get("solid"):
                cuts.setdefault(p["id"], []).append((None, -1))
        if not (cuts or gone or onto):
            return
        out = []
        for p in self.parts:
            name = p["id"]
            if name in gone:
                self.notes.append(f"{name}: left out, another part is the same plate; remove it")
                continue
            try:
                if name in cuts and name not in onto:
                    ln = self.trimmed(p, [(q, s) for q, s in cuts[name] if q is None or q["id"] not in gone and q["id"] not in onto], gap)
                    if ln is None:
                        self.notes.append(f"{name}: left out, its neighbours cover it; remove it or give it its own place")
                        continue
                    if ln is not False:
                        p = self.build_part({**p["spec"], "_cut": ln})
                        self.notes.append(f"{name}: cut back where it lay over {', '.join(sorted({q['id'] if q else 'its own twin' for q, _ in cuts[name]}))}; if the drawing shows another border there, correct the outline")
            except (Bad, ValueError, IndexError, np.linalg.LinAlgError) as e:
                self.notes.append(f"{name}: lies over a neighbour and could not be parted from it ({e}); correct the outline")
            out.append(p)
        self.parts = [p for p in out if p["id"] not in onto]
        for p in out:
            if p["id"] in onto:
                big = onto[p["id"]]
                spec = {**p["spec"], "on": big["id"], "height": float(np.clip(p["h"] - big["h"], 3.0, 9.0))}
                try:
                    self.parts.append(self.build_part(spec))
                    self.notes.append(f"{p['id']}: lies inside {big['id']}, so it was put on it as a detail; give it \"on\": \"{big['id']}\" and a height of 3 to 8")
                except (Bad, ValueError, IndexError, np.linalg.LinAlgError) as e:
                    self.notes.append(f"{p['id']}: NOT BUILT - {e}")

    def trimmed(self, p, others, gap):
        """a part's outline without what its neighbours take, an even gap between them -> points; None: nothing left"""
        dom, line = p["dom"], np.asarray(p["line"], float)
        if not others:
            return False
        pts, edges, taken = [Vector(q) for q in line], [], []
        lo, hi = line.min(0) - 60, line.max(0) + 60
        for q, s in others:
            if q is None:
                if dom.mid is None:
                    continue
                m = dom.mid
                if isinstance(dom, RoundDom) and dom.axis == "vertical":
                    m = round(float(line[:, 0].mean()) / (math.pi * dom.R)) * math.pi * dom.R
                side = 1 if line[:, 0].mean() >= m else -1
                x = m + side * gap / 2
                loop = np.array([[x, lo[1]], [x, hi[1]], [x - side * 900, hi[1]], [x - side * 900, lo[1]]])
            else:
                loop, _ = dom.coords(q["rim"](gap) * [s, 1, 1])
                if isinstance(dom, RoundDom):   # (the same turn of the arc as the part)
                    turn = 2 * math.pi * dom.R
                    c = 0 if dom.axis == "vertical" else 1
                    for i in range(1, len(loop)):
                        loop[i, c] -= round((loop[i, c] - loop[i - 1, c]) / turn) * turn
                    loop[:, c] -= round((loop[:, c].mean() - line[:, c].mean()) / turn) * turn
            taken.append(loop)
            m = len(pts)
            pts += [Vector(r) for r in loop]
            edges += [(m + i, m + (i + 1) % len(loop)) for i in range(len(loop))]
        if not taken:
            return False
        vv, _, ff, *_ = delaunay_2d_cdt(pts, edges, [list(range(len(line)))], 0, 1e-4)
        vv = np.array([tuple(q) for q in vv])
        ff = [t for t in ff if abs(area(vv[list(t)])) > 1e-3]
        c = np.array([vv[list(t)].mean(0) for t in ff])
        ok = in_polygon(c, line)
        for loop in taken:
            ok &= ~in_polygon(c, loop)
        ff = [t for t, k in zip(ff, ok) if k]
        if not ff:
            return None
        at = {}
        for i, t in enumerate(ff):
            for a, b in zip(t, t[1:] + t[:1]):
                at.setdefault(tuple(sorted((a, b))), []).append(i)
        seen, best = set(), (0, None)
        for i in range(len(ff)):
            if i in seen:
                continue
            todo, got = [i], [i]
            seen.add(i)
            while todo:
                t = ff[todo.pop()]
                for a, b in zip(t, t[1:] + t[:1]):
                    for j in at[tuple(sorted((a, b)))]:
                        if j not in seen:
                            seen.add(j)
                            todo.append(j)
                            got.append(j)
            size = sum(abs(area(vv[list(ff[j])])) for j in got)
            if size > best[0]:
                best = (size, got)
        if best[0] < 0.3 * abs(area(line)):
            return None
        inside = set(best[1])
        nxt = {}
        for j in best[1]:
            t = ff[j] if area(vv[list(ff[j])]) > 0 else ff[j][::-1]
            for a, b in zip(t, t[1:] + t[:1]):
                if sum(k in inside for k in at[tuple(sorted((a, b)))]) == 1:
                    nxt.setdefault(a, []).append(b)
        loops = []
        while nxt:
            a = next(iter(nxt))
            loop = [a]
            while True:
                b = nxt[loop[-1]].pop()
                if not nxt[loop[-1]]:
                    del nxt[loop[-1]]
                if b == a or b not in nxt:
                    break
                loop.append(b)
            loops.append(vv[loop])
        big = max(loops, key=lambda q: abs(area(q)) if len(q) > 2 else 0)
        return plainer(big, 2.0)

    # -------------------------------------------------------------- what the assistant is told of its own work
    def overlaps(self):
        """what still lies over one another after the parting: [(share of the smaller one, words)]"""
        flat = [p for p in self.parts if p["dom"] is not None and not p["on"]]
        for p in flat:
            p["seen"] = self.samples(p)
        out = []

        def share(a, b, s):
            r = self.over(a, b, s)
            return float(r.mean()) if len(r) else 0.0

        for i, a in enumerate(flat):
            for b in flat[i + 1:]:
                x, y = (max(share(m, n, s) for s in ((1,) if a["whole"] and b["whole"] or not self.sym else (1, -1))) for m, n in ((a, b), (b, a)))
                if max(x, y) > 0.05:
                    small, big, z = (a, b, x) if x > y else (b, a, y)
                    out.append((z, f"{small['id']} lies over {big['id']} ({round(100 * z)} % of it): pull their edges apart, drop one, or put it \"on\" the other as a detail"))
        return sorted(out, key=lambda q: -q[0])

    def bare(self, names, cells=125):
        """cover.npz: for every view a grid of what is on top there: 0 nothing, 1 the base, 2 a part"""
        g = (np.arange(cells) + 0.5) * SIZE / cells
        uv = np.stack(np.meshgrid(g, g), -1).reshape(-1, 2)
        out = {}
        for n in names:
            dom = ViewDom(n)
            o, d = dom.pos(uv, 3000.0), Vector(-dom.d)
            r = np.zeros(len(uv), np.uint8)
            for i, a in enumerate(o):
                h = self.tree_all.ray_cast(Vector(a), d)
                if h[0]:
                    r[i] = 1 if self.tri_base[h[2]] else 2
            out[n] = r.reshape(cells, cells)
        np.savez(self.dir / "cover.npz", **out)

    def outlines(self, names, tree):
        """every part's rim as each view sees it: {view: [[id, [[x, y, seen], ...]], ...]}"""
        out = {}
        for n in names:
            dom, rows = ViewDom(n), []
            for p in self.parts:
                if p.get("edge") is None:
                    continue
                for s in (1,) if p["whole"] else (1, -1):
                    e = p["edge"] * [s, 1, 1]
                    uv, _ = dom.coords(e)
                    seen = [tree.ray_cast(Vector(q + dom.d * 7), Vector(dom.d))[0] is None for q in e]
                    if sum(seen) > 1:
                        rows.append([p["id"], [[round(float(a)), round(float(b)), int(k)] for (a, b), k in zip(uv, seen)]])
            out[n] = rows
        return out

    # -------------------------------------------------------------- the base under the plates
    def refine(self, zones, longest=42.0):
        """the base's long edges under the plates halved (so the base can be pressed under them), attributes along"""
        for _ in range(4):
            ids = weld(self.v)
            e = np.concatenate([self.f[:, [0, 1]], self.f[:, [1, 2]], self.f[:, [2, 0]]])
            ln = np.linalg.norm(self.v[e[:, 0]] - self.v[e[:, 1]], axis=1).reshape(3, -1).T
            hot = np.zeros(len(self.f), bool)
            for z in zones:
                hot |= z(self.v)[self.f].any(1) | z(self.v[self.f].mean(1))
            mark = {tuple(k) for k in np.sort(ids[e], 1)[((ln > longest) & hot[:, None]).T.ravel()].tolist()}
            if not mark or len(self.f) > 60000:
                return
            mids, v, n, uv, mv = {}, [], [], [], []

            def mid(a, b):
                k = (min(a, b), max(a, b))
                if k not in mids:
                    mids[k] = len(self.v) + len(v)
                    v.append((self.v[a] + self.v[b]) / 2)
                    q = self.n[a] + self.n[b]
                    n.append(q / (np.linalg.norm(q) + 1e-12))
                    uv.append((self.uv[a] + self.uv[b]) / 2)
                    mv.append(self.moved[a] or self.moved[b])
                return mids[k]

            out = []
            touched = np.array([[tuple(sorted((ids[t[i]], ids[t[(i + 1) % 3]]))) in mark for i in range(3)] for t in self.f])
            out.append(self.f[~touched.any(1)])
            rows = []
            for t, m in zip(self.f[touched.any(1)].tolist(), touched[touched.any(1)]):
                c = int(m.sum())
                if c == 3:
                    a, b, d = t
                    p, q, r = mid(a, b), mid(b, d), mid(d, a)
                    rows += [(a, p, r), (p, b, q), (r, q, d), (p, q, r)]
                    continue
                k = int(np.argmax(m)) if c == 1 else (int(np.argmin(m)) + 1) % 3
                a, b, d = t[k], t[(k + 1) % 3], t[(k + 2) % 3]
                p = mid(a, b)
                if c == 1:
                    rows += [(a, p, d), (p, b, d)]
                else:
                    q = mid(b, d)
                    rows += [(p, b, q), (a, p, q), (a, q, d)]
            out.append(np.array(rows, np.int64).reshape(-1, 3))
            self.f = np.concatenate(out)
            self.v, self.n = np.vstack([self.v, v]), np.vstack([self.n, n])
            self.uv, self.moved = np.vstack([self.uv, uv]), np.concatenate([self.moved, mv])

    def press(self):
        """the kept base goes under every plate that covers it"""
        def zone(p, s):
            def inside(v):
                uv, d = p["dom"].coords(v * [s, 1, 1])
                r = in_polygon(uv, p["line"])
                if r.any():
                    t = p["depth"](uv[r])
                    r[r] = (d[r] > t - 40) & (d[r] < t + 90)
                return r
            return inside
        cover = [(p, s) for p in self.parts if not p["on"] for s in ((1,) if p["whole"] else (1, -1))]
        self.refine([zone(p, s) for p, s in cover])
        hit = np.zeros(len(self.v), bool)
        for p, s in cover:
            q = self.v * [s, 1, 1]
            uv, d = p["dom"].coords(q)
            r = in_polygon(uv, p["line"]) & ((self.n * [s, 1, 1] * p["dom"].out(uv)).sum(1) > -0.2)
            if not r.any():
                continue
            t = p["depth"](uv[r])
            deep = t - 3 if not p.get("solid") else t - 10
            r[r] = (d[r] > deep) & (d[r] < t + 90)
            if r.any():
                self.v[r] = p["dom"].pos(uv[r], p["depth"](uv[r]) - (3 if not p.get("solid") else 10)) * [s, 1, 1]
                hit |= r
        self.pressed = hit
        if hit.any():
            self.moved |= hit
            self.n = np.where(self.moved[:, None], vertex_normals(self.v, self.f, weld(self.v)), self.n)

    # -------------------------------------------------------------- Blender objects
    def materials(self, plain):
        """the program's materials; plain: the base repainted with one of them"""
        self.mats = {}
        given = self.prog.get("materials", {})

        def rgb(h):
            c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            return [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]

        def make(name, m, edge):
            mat = bpy.data.materials.new(name + ("_edge" if edge else ""))
            mat.use_nodes = True
            nt = mat.node_tree
            b = next(x for x in nt.nodes if x.type == "BSDF_PRINCIPLED")
            col = rgb(m["edge"] if edge and m.get("edge") else m["color"])
            tex = nt.nodes.new("ShaderNodeTexNoise")
            geo = nt.nodes.new("ShaderNodeTexCoord")
            tex.inputs["Scale"].default_value = 0.035
            tex.inputs["Detail"].default_value = 6
            nt.links.new(geo.outputs["Object"], tex.inputs["Vector"])
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            a, z = [s for s in mix.inputs if s.type == "RGBA"]
            a.default_value = (*[x * 0.86 for x in col], 1)
            z.default_value = (*[min(1, x * 1.14) for x in col], 1)
            nt.links.new(tex.outputs[0], mix.inputs[0])
            out = next(s for s in mix.outputs if s.type == "RGBA")
            nt.links.new(out, b.inputs["Base Color"])
            b.inputs["Metallic"].default_value = m["metal"]
            b.inputs["Roughness"].default_value = m["rough"]
            if m.get("glow"):
                b.inputs["Emission Color"].default_value = (*col, 1)
                b.inputs["Emission Strength"].default_value = min(0.7, m["glow"])
            mat["sf3d"] = [m["metal"], m["rough"]]
            return mat, out

        for name, m in given.items():
            self.mats[name] = (make(name, m, False), make(name, m, True))
        self.plain_mat = None
        if plain:   # (black polished metal between the plates looks like a hole)
            m = dict(given[self.prog["base_material"]])
            m["metal"], m["rough"] = min(m["metal"], 0.3), max(m["rough"], 0.6)
            c = [int(m["color"][i:i + 2], 16) for i in (1, 3, 5)]
            up = max(0, 40 - sum(c) / 3)
            m["color"] = "#" + "".join("%02x" % min(255, round(x + up)) for x in c)
            self.plain_mat = make("plain", {**m, "glow": 0}, False)
            self.mats["\0plain"] = (self.plain_mat, self.plain_mat)
        self.clay = bpy.data.materials.new("clay")
        self.clay.use_nodes = True
        b = next(x for x in self.clay.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
        b.inputs["Base Color"].default_value = (0.32, 0.33, 0.35, 1)
        b.inputs["Metallic"].default_value, b.inputs["Roughness"].default_value = 0.1, 0.5
        mat = bpy.data.materials.new("base")
        mat.use_nodes = True
        nt = mat.node_tree
        b = next(x for x in nt.nodes if x.type == "BSDF_PRINCIPLED")
        if self.drawn:
            self.base_mat, self.base_nodes = mat, self.projected(nt, b)
            return
        uv = nt.nodes.new("ShaderNodeUVMap")
        uv.uv_map = "old"
        imgs = {}
        for k in ("color", "metal", "normal"):
            t = nt.nodes.new("ShaderNodeTexImage")
            t.image = bpy.data.images.load(str(self.dir / (k + ".png")))
            if k != "color":
                t.image.colorspace_settings.name = "Non-Color"
            nt.links.new(uv.outputs[0], t.inputs[0])
            imgs[k] = t
        nt.links.new(imgs["color"].outputs[0], b.inputs["Base Color"])
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(imgs["metal"].outputs[0], sep.inputs[0])
        nt.links.new(sep.outputs[1], b.inputs["Roughness"])
        nt.links.new(sep.outputs[2], b.inputs["Metallic"])
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.uv_map = "old"
        nt.links.new(imgs["normal"].outputs[0], nm.inputs["Color"])
        nt.links.new(nm.outputs[0], b.inputs["Normal"])
        self.base_mat, self.base_nodes = mat, imgs

    def projected(self, nt, b):
        """the drawing thrown onto the carved piece from its views, each where it looks most squarely"""
        new, link = nt.nodes.new, nt.links.new

        def vec(op, *given):
            n = new("ShaderNodeVectorMath")
            n.operation = op
            for i, x in enumerate(given):
                if hasattr(x, "links"):
                    link(x, n.inputs[i])
                else:
                    n.inputs[i].default_value = x
            return n

        p = new("ShaderNodeTexCoord").outputs["Object"]
        if self.paint[1].shape[1] > len(self.paint[0]) + 7:   # (carved from its evener half: the points say where they are drawn)
            p = new("ShaderNodeAttribute")
            p.attribute_name = "at"
            p = p.outputs["Vector"]
        elif self.sym:   # (the drawing's own left half serves both)
            away = vec("ABSOLUTE", p).outputs[0]
            p = vec("ADD", vec("MULTIPLY", away, (1, 0, 0)).outputs[0], vec("MULTIPLY", p, (0, 1, 1)).outputs[0]).outputs[0]
        out = {}
        for what in ("color", "metal"):
            total = None
            for name in self.paint[0]:
                _, r, u = VIEWS[name]
                at = new("ShaderNodeCombineXYZ")
                for i, axis in enumerate((r, u)):
                    link(vec("DOT_PRODUCT", vec("ADD", vec("SCALE", p).outputs[0], tuple(axis * 0.5)).outputs[0], tuple(axis)).outputs[1], at.inputs[i])
                for ln in at.inputs[0].links[0], at.inputs[1].links[0]:
                    ln.from_node.inputs[0].links[0].from_node.inputs[0].links[0].from_node.inputs["Scale"].default_value = 0.001
                t = new("ShaderNodeTexImage")
                t.image = bpy.data.images.load(str(self.drawn / f"{'paint' if what == 'color' else 'metal'}_{name}.png"))
                t.extension = "EXTEND"
                if what != "color":
                    t.image.colorspace_settings.name = "Non-Color"
                link(at.outputs[0], t.inputs[0])
                w = new("ShaderNodeAttribute")
                w.attribute_name = "see_" + name
                s = vec("SCALE", t.outputs[0])
                link(w.outputs["Fac"], s.inputs["Scale"])
                total = vec("ADD", total.outputs[0], s.outputs[0]) if total else s
            # (seen edge-on a drawing only smears: there the colour round it)
            sure, near = new("ShaderNodeAttribute"), new("ShaderNodeAttribute")
            sure.attribute_name, near.attribute_name = "sure", "near_" + what
            rest = new("ShaderNodeMath")
            rest.operation = "SUBTRACT"
            rest.inputs[0].default_value = 1.0
            link(sure.outputs["Fac"], rest.inputs[1])
            a, s = vec("SCALE", total.outputs[0]), vec("SCALE", near.outputs["Vector"])
            link(sure.outputs["Fac"], a.inputs["Scale"])
            link(rest.outputs[0], s.inputs["Scale"])
            out[what] = vec("ADD", a.outputs[0], s.outputs[0])
        link(out["color"].outputs[0], b.inputs["Base Color"])
        sep = new("ShaderNodeSeparateColor")
        link(out["metal"].outputs[0], sep.inputs[0])
        link(sep.outputs[1], b.inputs["Roughness"])
        link(sep.outputs[2], b.inputs["Metallic"])
        return out

    def see(self, me, w):
        """how much of its colour each vertex takes from each of the drawing's views, and what it has where none shows it"""
        n = len(self.paint[0])
        for name, x in [*(("see_" + v, w[:, i]) for i, v in enumerate(self.paint[0])), ("sure", w[:, n]), ("near_color", w[:, n + 1:n + 4]), ("near_metal", w[:, n + 4:n + 7]), ("at", w[:, n + 7:n + 10])]:
            if not x.size:
                continue
            a = me.attributes.new(name, "FLOAT" if x.ndim == 1 else "FLOAT_VECTOR", "POINT")
            full = np.zeros((len(me.vertices), *x.shape[1:]), np.float32)
            full[:len(x)] = x
            a.data.foreach_set("value" if x.ndim == 1 else "vector", full.ravel())

    def thick(self, slots):
        """the carved piece in full, for the light one's maps to be baked from"""
        me = bpy.data.meshes.new("high")
        n, m = len(self.v), len(self.f)
        me.vertices.add(n)
        me.vertices.foreach_set("co", self.v.astype(np.float32).ravel())
        me.loops.add(3 * m)
        me.loops.foreach_set("vertex_index", self.f.astype(np.int32).ravel())
        me.polygons.add(m)
        me.polygons.foreach_set("loop_start", np.arange(0, 3 * m, 3, dtype=np.int32))
        me.update(calc_edges=True)
        for s in slots:
            me.materials.append(s)
        me.shade_smooth()
        me.set_sharp_from_angle(angle=math.radians(35))
        self.see(me, self.paint[1])
        o = bpy.data.objects.new("high", me)
        bpy.context.scene.collection.objects.link(o)
        return o

    def thin(self, v, f, budget):
        """a mesh of no more than so many triangles, both sides alike -> v, f"""
        me = bpy.data.meshes.new("h")
        me.from_pydata(v.tolist(), [], f.tolist())
        o = bpy.data.objects.new("h", me)
        bpy.context.scene.collection.objects.link(o)
        m = o.modifiers.new("d", "DECIMATE")
        m.ratio = min(1.0, budget / max(len(f), 1))
        m.use_symmetry, m.symmetry_axis = bool(self.sym), "X"
        m.use_collapse_triangulate = True
        bpy.context.view_layer.update()
        r = o.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        v = np.array([p.co[:] for p in r.vertices])
        f = np.array([p.vertices[:] for p in r.polygons], np.int64)
        bpy.data.objects.remove(o)
        return v, f

    def assemble(self, budget=4200, heavy=14000):
        """one object: the base (as it is, or its smooth body repainted) and the parts with their mirrored copies.
        A heavy kept base also gets a light twin: self.high is then what the light one's maps are baked from"""
        plain = self.prog.get("base") == "smooth" and self.prog.get("base_material") in self.prog.get("materials", {})
        self.materials(plain)
        slots, order = [self.base_mat], {}
        for name, (a, b) in self.mats.items():
            order[name] = len(slots)
            slots += [a[0], b[0]]
        if plain:
            self.v, self.f = self.thin(*self.hull, budget)
            self.uv = np.zeros((len(self.v), 2))
            self.n = vertex_normals(self.v, self.f, np.arange(len(self.v)))
            self.moved = np.zeros(len(self.v), bool)
        self.high = None
        if self.drawn:
            self.high = [self.thick(slots)]
            v, w = self.v, self.paint[1]
            self.v, self.f = self.thin(self.v, self.f, heavy)
            t = KDTree(len(v))
            for i, q in enumerate(v):
                t.insert(q, i)
            t.balance()
            self.paint = self.paint[0], w[[t.find(q)[1] for q in self.v]]
            self.uv, self.moved = np.zeros((len(self.v), 2)), np.zeros(len(self.v), bool)
            self.n = vertex_normals(self.v, self.f, np.arange(len(self.v)))
        self.press()
        base = order["\0plain"] if plain else 0
        self.ob, tris = self.join(slots, order, base)
        if self.drawn:
            if self.parts:
                self.high.append(self.ob.copy())
                bpy.context.scene.collection.objects.link(self.high[1])
                self.high[1].data = self.ob.data.copy()
                bm = bmesh.new()
                bm.from_mesh(self.high[1].data)
                bmesh.ops.delete(bm, geom=[q for q in bm.faces if q.verts[0].index < self.nbase], context="FACES")
                bm.to_mesh(self.high[1].data)
                bm.free()
        elif not plain and len(self.f) > heavy:
            self.high = [self.ob]
            _, first, ids = np.unique(np.round(self.v / 1e-3).astype(np.int64), axis=0, return_index=True, return_inverse=True)
            f = ids.ravel()[self.f]
            f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 2] != f[:, 0])]
            self.v, self.f = self.thin(self.v[first], f, heavy)
            self.pressed = np.zeros(len(self.v), bool)
            self.uv, self.n = np.zeros((len(self.v), 2)), vertex_normals(self.v, self.f, np.arange(len(self.v)))
            self.ob, tris = self.join(slots, order, base)
        return tris

    def join(self, slots, order, base):
        verts, faces, mats = [self.v], [tuple(t) for t in self.f.tolist()], [base] * len(self.f)
        charts = [np.zeros((len(self.v), 2))]
        off = len(self.v)
        for p in self.parts:
            m = order.get(p["mat"], None)
            if m is None:
                m = next(iter(order.values()), 0)
            edged = bool(self.prog.get("materials", {}).get(p["mat"], {}).get("edge"))
            for s in (1,) if p["whole"] else (1, -1):
                verts.append(p["v"] * [s, 1, 1])
                charts.append(p["chart"] * [s, 1])
                for t, k in zip(p["faces"], p["kind"]):
                    faces.append(tuple(off + i for i in (t if s > 0 else t[::-1])))
                    mats.append(m + (1 if k and edged else 0))
                off += len(p["v"])
        v = np.vstack(verts)
        # what nobody can see goes: the base pressed under the plates, the plates' sunk walls
        tri = [(t[0], t[i], t[i + 1]) for t in faces for i in range(1, len(t) - 1)]
        own = np.array([i for i, t in enumerate(faces) for _ in range(len(t) - 2)])
        tri = np.array(tri)
        ask = (tri >= len(self.v)).all(1) | np.append(self.pressed, np.zeros(len(v) - len(self.v), bool))[tri].all(1)
        gone = np.zeros(len(tri), bool)
        self.tree_all = BVHTree.FromPolygons(v.tolist(), tri.tolist())
        self.tri_base = (tri < len(self.v)).all(1)
        gone[ask] = hidden(v, tri[ask], self.tree_all)
        keep = np.zeros(len(faces), bool)
        keep[own[~gone]] = True
        faces, mats = [t for t, k in zip(faces, keep) if k], [m for m, k in zip(mats, keep) if k]
        used = np.zeros(len(v), bool)
        used[np.concatenate([np.array(t) for t in faces])] = True
        new = np.cumsum(used) - 1
        v, chart, faces = v[used], np.vstack(charts)[used], [tuple(new[i] for i in t) for t in faces]
        nb = int(used[: len(self.v)].sum())
        bn, buv = self.n[used[: len(self.v)]], self.uv[used[: len(self.v)]]
        me = bpy.data.meshes.new("piece")
        me.from_pydata(v.tolist(), [], faces)
        for s in slots:
            me.materials.append(s)
        me.polygons.foreach_set("material_index", mats)
        old = me.uv_layers.new(name="old")
        lv = np.empty(len(me.loops), np.int64)
        me.loops.foreach_get("vertex_index", lv)
        uv = np.zeros((len(lv), 2))
        b = lv < nb
        uv[b] = buv[lv[b]]
        old.data.foreach_set("uv", uv.ravel())
        me.uv_layers.new(name="chart", do_init=False).data.foreach_set("uv", (chart[lv] / 1000).ravel())
        old = me.uv_layers["old"]
        me.uv_layers.active = old
        old.active_render = True
        # the shading: the base keeps its own normals, a plate is flat between its edges
        sharp = np.zeros(len(me.edges), bool)
        ev = np.array([e.vertices[:] for e in me.edges])
        fn = np.array([p.normal[:] for p in me.polygons])
        side = {}
        for i, p in enumerate(me.polygons):
            if p.vertices[0] < nb:
                continue
            for k in p.edge_keys:
                side.setdefault(k, []).append(i)
        for i, k in enumerate(map(tuple, np.sort(ev, 1).tolist())):
            q = side.get(k)
            if q and (len(q) != 2 or fn[q[0]] @ fn[q[1]] < math.cos(math.radians(24))):
                sharp[i] = True
        me.polygons.foreach_set("use_smooth", [True] * len(faces))
        a = me.attributes.get("sharp_edge") or me.attributes.new("sharp_edge", "BOOLEAN", "EDGE")
        a.data.foreach_set("value", sharp)
        me.update()
        cn = np.empty(len(me.loops) * 3, np.float32)
        me.corner_normals.foreach_get("vector", cn)
        cn = cn.reshape(-1, 3)
        cn[b] = bn[lv[b]]
        me.normals_split_custom_set(cn.tolist())
        ob = bpy.data.objects.new("piece", me)
        bpy.context.scene.collection.objects.link(ob)
        self.nbase = nb
        if self.drawn:
            self.see(me, self.paint[1][used[: len(self.v)]])
        me.calc_loop_triangles()
        return ob, len(me.loop_triangles)

    # -------------------------------------------------------------- pictures
    def render(self, names, size=900):
        sc = bpy.context.scene
        for e in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
            try:
                sc.render.engine = e
                break
            except TypeError:
                pass
        sc.eevee.taa_render_samples = 16
        sc.render.resolution_x = sc.render.resolution_y = size
        sc.render.film_transparent = True
        sc.render.image_settings.color_mode = "RGBA"
        try:
            sc.view_settings.view_transform = "Standard"
        except TypeError:
            pass
        sc.world = bpy.data.worlds.new("w")
        sc.world.use_nodes = True
        bg = next(n for n in sc.world.node_tree.nodes if n.type == "BACKGROUND")
        bg.inputs[0].default_value, bg.inputs[1].default_value = (0.42, 0.44, 0.48, 1), 0.75
        cam = bpy.data.objects.new("c", bpy.data.cameras.new("c"))
        sc.collection.objects.link(cam)
        sc.camera = cam
        cam.data.type, cam.data.ortho_scale = "ORTHO", SIZE
        cam.data.clip_start, cam.data.clip_end = 1, 6000
        rig = []
        for d, e in (((-1.2, 1.1, 1.0), 2.6), ((1.4, 0.4, 0.7), 1.3), ((0, 1, -0.9), 0.9)):   # (picture right, up, to the camera)
            q = bpy.data.objects.new("l", bpy.data.lights.new("l", "SUN"))
            q.data.energy, q.data.angle = e, 0.12
            sc.collection.objects.link(q)
            rig.append((q, d))
        if self.high:   # (its light twin has no picture before the bake)
            self.ob.hide_render = True
        shown = [o.data for o in self.high or [self.ob]]
        for what in ("view", "clay"):
            # (dark metal shows what it mirrors: a dim room for the colour, an even one for the clay)
            bg.inputs[1].default_value = 0.45 if what == "view" else 0.7
            if what == "clay":
                keep = [list(me.materials) for me in shown]
                for me in shown:
                    for i in range(len(me.materials)):
                        me.materials[i] = self.clay
            for n in names:
                d, r, u = VIEWS[n]
                m = np.eye(4)
                m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = r, u, d, d * 2500
                cam.matrix_world = Matrix(m.tolist())
                for q, (a, b, c) in rig:
                    q.rotation_euler = Vector(r * a + u * b + d * c).to_track_quat("Z", "Y").to_euler()
                sc.render.filepath = str(self.dir / f"{what}_{n}.png")
                bpy.ops.render.render(write_still=True)
            if what == "clay":
                for me, own in zip(shown, keep):
                    for i, x in enumerate(own):
                        me.materials[i] = x

    # -------------------------------------------------------------- the finished piece: one unwrap, new maps
    def bake(self, res=2048):
        ob, me = self.ob, self.ob.data
        bpy.context.view_layer.objects.active = ob
        ob.select_set(True)
        m = ob.modifiers.new("t", "TRIANGULATE")
        try:
            m.keep_custom_normals = True
        except AttributeError:
            pass
        bpy.ops.object.modifier_apply(modifier="t")
        me = ob.data
        new = me.uv_layers.new(name="new", do_init=False)
        me.uv_layers.active = new
        uv = np.empty(len(me.loops) * 2)
        me.uv_layers["chart"].data.foreach_get("uv", uv)
        me.uv_layers["new"].data.foreach_set("uv", uv)
        base = np.array([p.vertices[0] < self.nbase for p in me.polygons])
        me.polygons.foreach_set("select", base)
        me.edges.foreach_set("select", np.zeros(len(me.edges), bool))
        me.vertices.foreach_set("select", np.zeros(len(me.vertices), bool))
        bpy.context.tool_settings.mesh_select_mode = (False, False, True)
        bpy.ops.object.mode_set(mode="EDIT")
        if base.any() and self.high:   # (a carved or a dense piece is all small steps: cut at each of them it falls to crumbs)
            bpy.ops.object.mode_set(mode="OBJECT")
            me = ob.data
            tri, ends = np.empty(len(me.polygons) * 3, np.int64), np.empty(len(me.edges) * 2, np.int64)
            me.polygons.foreach_get("vertices", tri)
            me.edges.foreach_get("vertices", ends)
            co = np.empty(len(me.vertices) * 3)
            me.vertices.foreach_get("co", co)
            me.edges.foreach_set("use_seam", seams(co.reshape(-1, 3), tri.reshape(-1, 3), ends.reshape(-1, 2), base))
            tri, ends, co = tri.reshape(-1, 3), ends.reshape(-1, 2), co.reshape(-1, 3)
            for _ in range(3):
                bpy.ops.object.mode_set(mode="EDIT")
                bpy.ops.uv.unwrap(method="ANGLE_BASED", fill_holes=True, margin=0.0015)
                bpy.ops.object.mode_set(mode="OBJECT")
                me = ob.data
                uv, seam = np.empty(len(me.loops) * 2), np.empty(len(me.edges), bool)
                me.uv_layers["new"].data.foreach_get("uv", uv)
                me.edges.foreach_get("use_seam", seam)
                more = squeezed(co, tri, ends, uv.reshape(-1, 3, 2), base) & ~seam
                if not more.any():
                    break
                me.edges.foreach_set("use_seam", seam | more)
            bpy.ops.object.mode_set(mode="EDIT")
        elif base.any():
            bpy.ops.uv.smart_project(angle_limit=math.radians(72), island_margin=0.0015, area_weight=0.2)
        # (seen along its own direction a horn's curl lies over the wall behind it: both would get one colour)
        bpy.ops.object.mode_set(mode="OBJECT")
        me = ob.data
        uv, lv = np.empty(len(me.loops) * 2), np.empty(len(me.loops), np.int64)
        me.uv_layers["new"].data.foreach_get("uv", uv)
        me.loops.foreach_get("vertex_index", lv)
        uv = uv.reshape(-1, 2) + np.repeat(layers(uv.reshape(-1, 3, 2), lv.reshape(-1, 3)), 3)[:, None] * [4.0, 0.0]
        me.uv_layers["new"].data.foreach_set("uv", uv.ravel())
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.select_all(action="SELECT")
        bpy.ops.uv.average_islands_scale()
        bpy.ops.uv.pack_islands(rotate=True, margin=0.0025)
        bpy.ops.object.mode_set(mode="OBJECT")
        new = me.uv_layers["new"]
        new.active_render = True
        sc = bpy.context.scene
        sc.render.engine = "CYCLES"
        sc.cycles.device = "CPU"
        sc.cycles.samples = 1
        sc.render.bake.margin = 12
        sc.render.bake.use_clear = True
        if self.high:
            for o in self.high:
                o.hide_render = False
                o.select_set(True)
            sc.render.bake.use_selected_to_active = True
            sc.render.bake.cage_extrusion, sc.render.bake.max_ray_distance = 8, 24
        targets = []
        if self.high:
            blank = bpy.data.materials.new("blank")
            blank.use_nodes = True
            for i in range(len(me.materials)):
                me.materials[i] = blank
        for mat in {m.name: m for m in me.materials}.values():
            t = mat.node_tree.nodes.new("ShaderNodeTexImage")
            mat.node_tree.nodes.active = t
            targets.append(t)

        def image(name, srgb, size=res):
            im = bpy.data.images.new(name, size, size, alpha=False, float_buffer=False)
            im.colorspace_settings.name = "sRGB" if srgb else "Non-Color"
            for t in targets:
                t.image = im
            return im

        def bake(**k):
            bpy.ops.object.bake(uv_layer="new", **k)

        def save(im, name):
            im.filepath_raw, im.file_format = str(self.dir / name), "PNG"
            im.save()

        print("PROGRESS 40", flush=True)
        # normals first: the shaders are still whole. The plates' hard edges get a hair of a round in the map alone
        for pair in self.mats.values():
            for mat, _ in pair:
                nt = mat.node_tree
                r = nt.nodes.new("ShaderNodeBevel")
                r.samples, r.inputs["Radius"].default_value = 4, 2.2
                nt.links.new(r.outputs[0], next(x for x in nt.nodes if x.type == "BSDF_PRINCIPLED").inputs["Normal"])
        sc.cycles.samples = 8
        im = image("n", False)
        bake(type="NORMAL", normal_space="TANGENT")
        save(im, "new_normal.png")
        print("PROGRESS 55", flush=True)
        sc.cycles.samples = 24
        im = image("ao", False, 1024)
        bake(type="AO")
        save(im, "new_ao.png")
        print("PROGRESS 75", flush=True)
        sc.cycles.samples = 1
        # colour, then roughness and metal, as light the materials give off
        flat = {}
        for pair in self.mats.values():
            for mat, out in pair:
                flat[mat.name] = (out, mat["sf3d"])
        for what, name in (("color", "new_color.png"), ("metal", "new_metal.png")):
            for mat in (self.high[0] if self.high else ob).data.materials:
                nt = mat.node_tree
                o = next(x for x in nt.nodes if x.type == "OUTPUT_MATERIAL")
                e = nt.nodes.get("sf3d_emit") or nt.nodes.new("ShaderNodeEmission")
                e.name = "sf3d_emit"
                for ln in list(e.inputs[0].links):
                    nt.links.remove(ln)
                if mat == self.base_mat:
                    nt.links.new(self.base_nodes[what].outputs[0], e.inputs[0])
                elif what == "color":
                    nt.links.new(flat[mat.name][0], e.inputs[0])
                else:
                    metal, rough = flat[mat.name][1]
                    e.inputs[0].default_value = (1, rough, metal, 1)
                nt.links.new(e.outputs[0], o.inputs["Surface"])
            im = image(what, what == "color")
            bake(type="EMIT")
            save(im, name)
        # one vertex per corner that differs
        me = ob.data
        n = len(me.loops)
        lv, uv, cn = np.empty(n, np.int64), np.empty(n * 2), np.empty(n * 3, np.float32)
        me.loops.foreach_get("vertex_index", lv)
        me.uv_layers["new"].data.foreach_get("uv", uv)
        me.corner_normals.foreach_get("vector", cn)
        co = np.empty(len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
        co, uv, cn = co.reshape(-1, 3), uv.reshape(-1, 2), cn.reshape(-1, 3)
        key = np.concatenate([lv[:, None], np.round(uv * 65536).astype(np.int64), np.round(cn * 4096).astype(np.int64)], 1)
        _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
        np.savez(self.dir / "mesh.npz", v=self.from_px(co[lv[first]]).astype(np.float32), n=(cn[first] * [1, -1, 1])[:, [0, 2, 1]].astype(np.float32),
                 uv=np.stack([uv[first, 0], 1 - uv[first, 1]], 1).astype(np.float32), f=inv.ravel().reshape(-1, 3).astype(np.uint32),
                 part=(lv[first] >= self.nbase))


def squeezed(v, f, edges, uv, base, least=0.4):
    """a curl laid flat in one piece may shrink to nothing at its end, and with it the picture there: cut round such places
    -> a flag for every edge"""
    area = lambda a, b: np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0])
    size = np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1)
    share = np.sqrt(area(uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]) / (size + 1e-12))
    n = len(f)
    key = lambda e: np.minimum(e[:, 0], e[:, 1]) * len(v) + np.maximum(e[:, 0], e[:, 1])
    k = key(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]))
    order = np.argsort(k, kind="stable")
    same = np.nonzero(k[order][1:] == k[order][:-1])[0]
    a, b, at = order[same] % n, order[same + 1] % n, k[order][same]
    ok = base[a] & base[b]
    a, b, at = a[ok], b[ok], at[ok]
    ln = np.linalg.norm(v[at // len(v)] - v[at % len(v)], axis=1)
    mid = np.sort(share[base])[int(base.sum() * 0.5)] if base.any() else 1.0
    low = (share < least * mid).astype(float)
    for _ in range(6):   # (whole places, not single slivers)
        t = 0.5 * low * size
        w = 0.5 * size
        for i, j in ((a, b), (b, a)):
            np.add.at(t, i, low[j] * ln * np.sqrt(size[i]))
            np.add.at(w, i, ln * np.sqrt(size[i]))
        low = t / np.maximum(w, 1e-12)
    low = (low > 0.5) & base
    if size[low].sum() < 0.002 * size[base].sum():
        return np.zeros(len(edges), bool)
    return np.isin(key(edges), at[low[a] != low[b]])


def seams(v, f, edges, base, least=0.004):
    """where a carved piece is cut for its unwrap: into large patches by the side they look to -> a flag for every edge"""
    n = len(f)
    key = lambda e: np.minimum(e[:, 0], e[:, 1]) * len(v) + np.maximum(e[:, 0], e[:, 1])
    k = key(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]))
    order = np.argsort(k, kind="stable")
    same = np.nonzero(k[order][1:] == k[order][:-1])[0]
    a, b, at = order[same] % n, order[same + 1] % n, k[order][same]
    ok = base[a] & base[b]
    a, b, at = a[ok], b[ok], at[ok]
    ln = np.linalg.norm(v[at // len(v)] - v[at % len(v)], axis=1)
    c = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]) / 2
    size = np.linalg.norm(c, axis=1)

    def spread(x):   # (what the neighbours have, by the length of the edge between)
        out = np.zeros_like(x)
        np.add.at(out, a, x[b] * ln[:, None])
        np.add.at(out, b, x[a] * ln[:, None])
        return out

    whole = np.maximum(spread(np.ones((n, 1))), 1e-9)
    m = c / np.sqrt(size[:, None] + 1e-9)
    for _ in range(40):
        m = 0.4 * m + 0.6 * spread(m) / whole
    lab = np.concatenate([m, -m], 1).argmax(1)
    for _ in range(12):   # (no frayed borders)
        lab = (spread(np.eye(6)[lab]) + 0.34 * whole * np.eye(6)[lab]).argmax(1)

    def pieces():
        own = np.arange(n)
        i, j = a[lab[a] == lab[b]], b[lab[a] == lab[b]]
        while True:
            low = np.minimum(own[i], own[j])
            new = own.copy()
            np.minimum.at(new, i, low)
            np.minimum.at(new, j, low)
            new = new[new]
            if (new == own).all():
                return np.unique(own, return_inverse=True)[1].ravel()
            own = new

    for _ in range(8):   # (a crumb goes to the neighbour it touches most)
        own = pieces()
        area = np.bincount(own, size)
        small = area < least * size[base].sum()
        i, j = np.r_[own[a], own[b]], np.r_[own[b], own[a]]
        w = np.r_[ln, ln]
        out = small[i] & (i != j)
        if not out.any():
            break
        pair, inv = np.unique(np.stack([i[out], j[out]], 1), axis=0, return_inverse=True)
        w = np.bincount(inv.ravel(), w[out])
        to = {}
        for q in np.argsort(w):   # (the longest border last: it stays; two crumbs do not swap)
            s, d = pair[q]
            if not small[d] or (area[d], d) > (area[s], s):
                to[int(s)] = int(d)
        first = np.unique(own, return_index=True)[1]
        for s in sorted(to, key=lambda s: -area[s]):
            lab[own == s] = lab[first[to[s]]]
    own = pieces()
    cut = np.unique(at[own[a] != own[b]])
    return np.isin(key(edges), cut)


def layers(uv, ids, res=2048):
    """uv [n, 3, 2] of an unwrap, the triangles' corners -> a number per triangle: triangles of one number that hang
    together never lie over one another. 0 for an island that is flat already"""
    n = len(uv)
    _, key = np.unique(np.c_[ids.ravel(), np.round(uv.reshape(-1, 2) * 1e5).astype(np.int64)], axis=0, return_inverse=True)
    key = key.reshape(-1, 3)
    near, seen = [[] for _ in range(n)], {}
    for t in range(n):
        for a, b in ((0, 1), (1, 2), (2, 0)):
            e = tuple(sorted((int(key[t, a]), int(key[t, b]))))
            for o in seen.setdefault(e, []):
                near[t].append(o)
                near[o].append(t)
            seen[e].append(t)

    def texels(t, lo, scale):
        p = (uv[t] - lo) * scale
        x0, y0 = np.maximum(np.floor(p.min(0)).astype(int), 0)
        x1, y1 = np.minimum(np.ceil(p.max(0)).astype(int) + 1, res)
        x, y = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
        s = np.stack([(b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0]) for a, b in ((p[0], p[1]), (p[1], p[2]), (p[2], p[0]))])
        i = (s > 1e-6).all(0) | (s < -1e-6).all(0)
        return (y[i] - 0.5).astype(int), (x[i] - 0.5).astype(int)

    a, b = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
    size = np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0])
    island, out, grid, count = np.full(n, -1), np.full(n, -1), np.full((res, res), -1, np.int32), {}
    place = {}
    for first in np.argsort(-size):
        if out[first] >= 0:
            continue
        if island[first] < 0:   # (all that hangs together in the unwrap)
            island[first], todo, all_ = first, [first], [first]
            while todo:
                for o in near[todo.pop()]:
                    if island[o] < 0:
                        island[o] = first
                        todo.append(o)
                        all_.append(o)
            q = uv[all_].reshape(-1, 2)
            place[int(first)] = q.min(0), res / max(1.0, float(np.ptp(q, 0).max()))
        home = int(island[first])
        no = count.get(home, 0)
        count[home] = no + 1
        mark, todo, put = int(first), deque([int(first)]), {int(first)}
        while todo:
            t = todo.popleft()
            at = texels(t, *place[home])
            if t != first and (grid[at] == mark).any():
                continue
            grid[at] = mark
            out[t] = no
            for o in near[t]:
                if out[o] < 0 and o not in put:
                    put.add(o)
                    todo.append(o)
    return out


def hidden(v, tri, tree, rays=40):
    """triangles no ray leaves from: the base under the plates, the plates' sunk walls"""
    i = np.arange(rays) + 0.5
    z, a = 1 - 2 * i / rays, np.pi * (1 + 5 ** 0.5) * i
    r = np.sqrt(1 - z * z)
    dirs = np.stack([r * np.cos(a), r * np.sin(a), z], 1)
    p = v[tri]
    n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
    out = np.ones(len(tri), bool)
    share = np.array([[1, 1, 1], [4, 1, 1], [1, 4, 1], [1, 1, 4], [12, 1, 1], [1, 12, 1], [1, 1, 12], [6, 6, 1], [1, 6, 6], [6, 1, 6]], float)
    share /= share.sum(1, keepdims=True)

    def even(m):
        """the middles of m x m small triangles: a wide one may show through a slit only here or there"""
        up = [(i + 1 / 3, j + 1 / 3) for i in range(m) for j in range(m - i)]
        w = np.array(up + [(i + 2 / 3, j + 2 / 3) for i in range(m - 1) for j in range(m - 1 - i)]) / m
        return np.vstack([share, np.c_[w, 1 - w.sum(1)]])

    shares = {m: even(m) for m in range(2, 11)}
    face = n @ dirs.T
    order = np.argsort(-face, 1)
    dirs = [Vector(d) for d in dirs]
    size = np.sqrt(((p - np.roll(p, 1, 1)) ** 2).sum(2)).max(1)
    for k in range(len(tri)):
        ways = [dirs[j] for j in order[k] if face[k, j] > 0.08]
        for w in (share[:4] if size[k] <= 16 else shares[int(min(10, max(2, size[k] // 8)))]) @ p[k] + n[k] * 0.4:
            o = Vector(w)
            if any(tree.ray_cast(o, d)[0] is None for d in ways):
                out[k] = False
                break
    return out


def main():
    folder, mode = sys.argv[sys.argv.index("--") + 1:][:2]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    import time
    t0 = time.time()
    k = Kit(folder)
    if mode == "views":
        k.prog = {}
        k.make_hull()
        np.savez(k.dir / "hull.npz", v=k.even[0].astype(np.float32), f=k.even[1].astype(np.int32))   # (what carve.py works on)
    else:
        k.build()
    print("PROGRESS 20", flush=True)
    t1 = time.time()
    tris = k.assemble()
    t2 = time.time()
    over = []
    if mode == "finish":
        k.bake()
    else:
        names = ["front", "left", "back", "top"] if k.sym else list(VIEWS)
        if mode == "build":
            over = k.overlaps()
            k.bare(names)
            (Path(folder) / "outlines.json").write_text(json.dumps(k.outlines(names, k.tree_all)), encoding="utf-8")
        k.render(names)
    (Path(folder) / "report.json").write_text(json.dumps({
        "triangles": tris, "built": [p["id"] for p in k.parts], "notes": k.notes + [w for _, w in over[:14]], "overlap": over[0][0] if over else 0, "size": [round(float(x), 5) for x in k.hi - k.lo]},
        ensure_ascii=False), encoding="utf-8")
    print("PROGRESS 100", flush=True)
    print("KIT_OK", tris, len(k.parts), "seconds: parts %.1f, mesh %.1f, pictures %.1f" % (t1 - t0, t2 - t1, time.time() - t2), flush=True)


if __name__ == "__main__":
    main()
