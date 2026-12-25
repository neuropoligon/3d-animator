import numpy as np, trimesh, igl, shapely
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components, maximum_flow, breadth_first_order


# //#GPT: weld the positive side and its exact reflection along the fixed midline.
def geometry(name):
    a = np.load(name + "pin32.npz")
    p, g = a["v"], a["f"]
    mid = (p[:, 0].max() + p[:, 0].min()) * 0.5
    p[:, 0] -= mid
    p[abs(p[:, 0]) < 0.02, 0] = 0  # (mm: the reduction leaves the plane by a few hundredths)
    assert p[g[p[g, 0].mean(1) > 0], 0].min() == 0
    use = g[p[g, 0].mean(1) > 0]
    m = trimesh.Trimesh(np.vstack([p, p * [-1, 1, 1]]), np.vstack([use, use[:, ::-1] + len(p)]))
    m.vertices[:, 0] += mid
    assert m.is_volume
    return m


def components(n, edges):
    return connected_components(csr_matrix((np.ones(len(edges)), edges.T), shape=(n, n)), directed=False)[1]


# //#GPT: prefer seams inside folds and classify shell versus lining by min-cut.
def split(m):
    c = m.triangles_center
    radial = (c - m.bounds.mean(0)) * [1, 0, 1]
    radial /= np.linalg.norm(radial, axis=1)[:, None]
    normal = m.face_normals
    dot = (radial * normal).sum(1)
    score = dot * m.area_faces
    n = len(c)
    adj = m.face_adjacency
    l, r = adj.T
    edge = m.vertices[m.face_adjacency_edges]
    w = (
        np.linalg.norm(edge[:, 0] - edge[:, 1], axis=1)
        * 3
        * (0.05 + np.cos(m.face_adjacency_angles / 2) ** 4)
    )
    i = np.arange(n)
    g = csr_matrix(
        (
            (1000 * np.r_[w, w, score.clip(0), (-score).clip(0)]).astype("int32"),
            (np.r_[l, r, i * 0 + n, i], np.r_[r, l, i, i * 0 + n + 1]),
        ),
        shape=(n + 2, n + 2),
    )
    out = maximum_flow(g, n, n + 1)
    residual = g - out.flow
    residual.eliminate_zeros()
    ids = breadth_first_order(residual, n, return_predecessors=False)
    shell = np.zeros(n, bool)
    shell[ids[ids < n]] = True
    labels = shell * 2 + (radial[:, 2] > 0)
    return labels


def overlap(t):
    p = shapely.polygons(t)
    i, j = shapely.STRtree(p).query(p)
    ok = i < j
    i, j = i[ok], j[ok]
    # disallow both intersections and full containment
    bad = shapely.area(shapely.intersection(p[i], p[j])) > 1e-10
    return i[bad], j[bad]


def unfold(m, sel):
    ids, f = np.unique(m.faces[sel], return_inverse=True)
    f = f.reshape(-1, 3)
    v = np.ascontiguousarray(m.vertices[ids])
    b = igl.boundary_loop(f)
    far = b[np.argmax(np.linalg.norm(v[b] - v[b[0]], axis=1))]
    pin = b[np.argmax(np.linalg.norm(v[b] - v[far], axis=1))]
    pins = np.array([far, pin], dtype="int64")
    xy, _ = igl.lscm(v, f, pins, np.array([[0.0, 0.0], [1.0, 0.0]]))
    y = v[:, 1] - v[:, 1].mean()
    up = y @ xy
    up /= np.linalg.norm(up)
    xy = xy @ np.stack([[up[1], -up[0]], up], 1)
    uv = xy[f]
    area = np.cross(uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0])
    uv *= np.sqrt(m.area_faces[sel].sum() * 2 / abs(area).sum())
    return uv, area


def patches(m):
    lab = split(m)
    adj = m.face_adjacency
    groups = components(len(lab), adj[lab[adj[:, 0]] == lab[adj[:, 1]]])
    for i in np.argsort(-np.bincount(groups, weights=m.area_faces)):
        sel = np.where(groups == i)[0]
        yield lab[sel[0]], sel
