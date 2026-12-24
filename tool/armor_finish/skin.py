"""Transfer joint influences in bind space, independently for each mesh."""

import igl
import numpy as np
import trimesh


# //#GPT: interpolate influences per original triangle and share weights across UV cuts.
def transfer(src, index, vertices):
    att, v, f, _ = src.parts[index]
    joints = src.arr(att["JOINTS_0"])
    weights = src.arr(att["WEIGHTS_0"])
    skins = [src.g["skins"][n["skin"]] for n in src.g["nodes"] if n.get("mesh") == index and "skin" in n]
    if not skins or joints.max() >= min(len(s["joints"]) for s in skins) or np.any(weights < 0):
        raise ValueError("Invalid skin binding")
    q, inverse = np.unique(vertices, axis=0, return_inverse=True)
    _, hit, nearest = igl.point_mesh_squared_distance(q.astype(float), v.astype(float), f.astype(np.int64))
    tri = f[hit]
    bc = trimesh.triangles.points_to_barycentric(v[tri].astype(float), nearest).clip(0, 1)
    ids = joints[tri].reshape(-1, 12)
    values = (weights[tri] * bc[:, :, None]).reshape(-1, 12)
    # Combine repeated joint IDs without allocating a dense vertex-by-skeleton array.
    total = np.zeros_like(values)
    for k in range(12):
        first = (ids == ids[:, k, None]).argmax(1)
        total[np.arange(len(q)), first] += values[:, k]
    top = np.argsort(-total, axis=1, kind="stable")[:, :4]
    j = np.take_along_axis(ids, top, axis=1)
    w = np.take_along_axis(total, top, axis=1)
    if not np.isfinite(w).all() or np.any(w.sum(1) <= 0):
        raise ValueError("Invalid projected weights")
    w /= w.sum(1, keepdims=True)
    return j[inverse.ravel()], w[inverse.ravel()]


# //#GPT: retain the original inverse bind matrices and animation curves byte for byte.
def rebind(doc, src, attrs, view):
    copied = {}

    def copy_access(i):
        if i not in copied:
            a = src.g["accessors"][i].copy()
            b = src.g["bufferViews"][a["bufferView"]]
            if "byteStride" in b or "sparse" in a:
                raise ValueError("Unsupported rig buffer")
            start = b.get("byteOffset", 0)
            a["bufferView"] = view(src.data[start : start + b["byteLength"]])
            copied[i] = len(attrs)
            attrs.append(a)
        return copied[i]

    for skin in doc.get("skins", []):
        if "inverseBindMatrices" in skin:
            skin["inverseBindMatrices"] = copy_access(skin["inverseBindMatrices"])
    for animation in doc.get("animations", []):
        for sampler in animation["samplers"]:
            for key in ("input", "output"):
                sampler[key] = copy_access(sampler[key])
