"""Automated tailoring around both sides, with relief cuts for non-developable features."""

from relax import relax
from chart import components, geometry, overlap, patches, unfold
import numpy as np


def connected(m, sel):
    adj = m.face_adjacency
    mask = np.zeros(len(m.faces), bool)
    mask[sel] = 1
    g = components(len(mask), adj[mask[adj].all(1)])[sel]
    for i in np.unique(g)[np.argsort(-np.bincount(g)[np.unique(g)])]:
        if np.sum(g == i):
            yield sel[g == i]


def badfaces(t):
    bad = np.where(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]) <= 1e-10)[0]
    i, j = overlap(t)
    if len(i):
        free = ~(np.isin(i, bad) | np.isin(j, bad))
        bad = np.unique(np.r_[bad, i[free], j[free]])
    return bad


def divide(m, sel):
    v = m.triangles_center[sel]
    d = (v - v.mean(0)) @ np.linalg.svd(v - v.mean(0), full_matrices=False)[2][0]
    return np.array_split(sel[d.argsort()], 2)


# //#GPT: split dense loops away from the torso and recurse only on unresolved fragments.
def unwrap(m, sel, depth=0):
    if len(sel) == 1:
        v = m.vertices[m.faces[sel[0]]]
        e = v[1] - v[0]
        e /= np.linalg.norm(e)
        return [(sel, ((v - v[0]) @ np.stack([e, np.cross(m.face_normals[sel[0]], e)], 1))[None])]
    if depth > 16:
        return sum([unwrap(m, np.array([i]), depth + 1) for i in sel], [])
    uv, a = unfold(m, sel)

    def parts(groups):
        return [
            item for group in groups for chunk in connected(m, group) for item in unwrap(m, chunk, depth + 1)
        ]

    if not np.isfinite(uv).all():
        return parts(divide(m, sel))
    if depth == 0 and np.mean(a < 0) > 0.02:
        x, y, _ = (m.triangles_center[sel] - m.bounds.mean(0)).T
        w = np.percentile(abs(x[a < 0]), 80)
        if w < 0.12 * m.extents[0]:
            w = max(w * 1.35, m.extents[0] * 0.032)
            # Find the spatial limit of the lower overlap from the side charts.
            cut = y.min()
            candidates = sel[x > w]
            side = next(connected(m, candidates))
            sample, _ = unfold(m, side)
            bad = badfaces(sample)
            if len(bad) > 0.05 * len(side):
                limits = m.triangles_center[side[bad], 1] - m.bounds.mean(0)[1]
                if np.percentile(limits, 85) < -0.2 * m.extents[1]:
                    cut = np.percentile(limits, 97) + 0.025 * m.extents[1]
            keys = (x > w).astype(int) - (x < -w).astype(int) + 3 * (y < cut)
            return parts([sel[keys == k] for k in np.unique(keys)])
    if len(sel) > 80 and np.mean(a <= 0) < 0.025:
        relaxed = relax(m, sel, uv, 12)
        for t in [0.6, 0.4, 0.2]:
            candidate = uv * (1 - t) + relaxed * t
            if (
                np.sum(np.cross(candidate[:, 1] - candidate[:, 0], candidate[:, 2] - candidate[:, 0]) <= 0)
                <= np.sum(a <= 0) + 1
            ):
                uv = candidate
                break
    bad = badfaces(uv)
    if not len(bad):
        return [(sel, uv)]
    if len(bad) > 0.1 * len(sel) or len(sel) < 12:
        return parts(divide(m, sel))
    keep = np.ones(len(sel), bool)
    keep[bad] = False
    # (without the overlapping faces a chart may hang together by a corner only: such parts are charts of their own)
    rest = [(chunk, uv[np.isin(sel, chunk)]) for chunk in connected(m, sel[keep])]
    return rest + parts([sel[bad]])


def build(name):
    m = geometry(name)
    charts = []
    for label, sel in patches(m):
        charts.extend([(label, ss, uv) for ss, uv in unwrap(m, sel)])
    charts.sort(key=lambda i: -m.area_faces[i[1]].sum())
    print(name, len(charts), flush=True)
    for label, sel, uv in charts[:15]:
        print(
            label, len(sel), round(m.area_faces[sel].sum() / m.area, 3), np.ptp(uv.reshape(-1, 2), 0).round()
        )
    return charts
