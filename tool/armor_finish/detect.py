from asset import raster
import numpy as np, cv2
from scipy.spatial import cKDTree
from scipy.sparse.csgraph import connected_components


# //#GPT: group saturated pixels in 3D even when UV islands are disjoint.
def groups(a, part, original=None):
    att, v, f, uv = part
    h, w = a.maps[0].shape[:2]
    xyz = raster(v * 1000, f, uv * [w, h] - 0.5, h, w)
    hsv = cv2.cvtColor(a.maps[0] if original is None else original, cv2.COLOR_RGB2HSV)
    ok = np.isfinite(xyz[:, :, 0])
    step = np.median(np.linalg.norm(v[f[:, 1]] - v[f[:, 0]], axis=1)) * 1000
    for hue in range(0, 180, 30):
        mask = (
            ok
            & (hsv[:, :, 1] > 90)
            & (hsv[:, :, 2] > 45)
            & (abs((hsv[:, :, 0].astype(int) - hue + 90) % 180 - 90) < 15)
        )
        p = xyz[mask]
        if len(p) < 50 or len(p) > 0.16 * ok.sum():
            continue
        bins, idx = np.unique(np.round(p / max(0.15, step * 0.22)), axis=0, return_inverse=True)
        tree = cKDTree(bins)
        _, labs = connected_components(
            tree.sparse_distance_matrix(tree, 3.8, output_type="coo_matrix"), directed=False
        )
        labels = labs[idx.ravel()]
        for k, n in enumerate(np.bincount(labels)):
            if n < 85:
                continue
            yield xyz, hue, p[labels == k], step
