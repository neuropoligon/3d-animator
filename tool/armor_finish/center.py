from unwrap import badfaces, connected, unwrap
from chart import geometry
import numpy as np, igl


def straighten(name, charts):
    m = geometry(name)

    for idx, (label, sel, t) in enumerate(charts):
        if len(sel) < 500:
            continue
        ids, f = np.unique(m.faces[sel], return_inverse=True)
        f = f.reshape(-1, 3)
        v = np.ascontiguousarray(m.vertices[ids])
        mid = m.bounds.mean(0)[0]
        boundary = igl.boundary_loop(f)
        b = boundary[np.abs(v[boundary, 0] - mid) < 0.001]
        if len(b) < 2:
            continue
        pins = b[[v[b, 1].argmin(), v[b, 1].argmax()]]
        xy, _ = igl.lscm(v, f, pins, np.array([[0.0, 0.0], [0.0, 1.0]]))
        uv = xy[f]
        area = np.cross(uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0])
        uv *= np.sqrt(m.area_faces[sel].sum() * 2 / abs(area).sum())
        bad = badfaces(uv)
        if len(bad) < 16:
            keep = np.ones(len(sel), bool)
            keep[bad] = False
            charts[idx] = (label, sel[keep], uv[keep])
            for piece in connected(m, sel[bad]):
                charts.extend((label, i, u) for i, u in unwrap(m, piece))
    return charts
