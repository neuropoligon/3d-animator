"""Transfer base color, roughness/metal and tangent normal via closest points in 3D."""

import numpy as np, igl, cv2
from scipy.ndimage import distance_transform_edt
from asset import Asset
from shape import normals, unit
from PIL import Image
from pathlib import Path
from numba import njit

cv2.setNumThreads(2)


# //#GPT: sample all UV interiors, including narrow seams, without projecting a camera.
@njit(cache=True)
def texels(uv, N):
    faces = np.full((N, N), -1, np.int32)
    bary = np.zeros((N, N, 2), np.float32)
    for i in range(len(uv)):
        x, y = uv[i, 0]
        u, v = uv[i, 1]
        q, r = uv[i, 2]
        den = (u - x) * (r - y) - (v - y) * (q - x)
        for t in range(int(min(y, v, r)), int(max(y, v, r)) + 1):
            for j in range(int(min(x, u, q)), int(max(x, u, q)) + 1):
                m = ((j - x) * (r - y) - (t - y) * (q - x)) / den
                l = ((t - y) * (u - x) - (j - x) * (v - y)) / den
                if m >= -1e-8 and l >= -1e-8 and m + l <= 1.00000001:
                    faces[t, j] = i
                    bary[t, j, 0] = m
                    bary[t, j, 1] = l
    return faces, bary


def tangent(v, f, t, n):
    e1 = v[f[:, 1]] - v[f[:, 0]]
    e2 = v[f[:, 2]] - v[f[:, 0]]
    a = t[f[:, 1]] - t[f[:, 0]]
    b = t[f[:, 2]] - t[f[:, 0]]
    det = np.cross(a, b)
    direction = np.where(det < 0, -1.0, 1.0)
    T = unit((b[:, 1, None] * e1 - a[:, 1, None] * e2) * direction[:, None])
    acc = np.zeros_like(v)
    np.add.at(acc, f.ravel(), np.repeat(T, 3, axis=0))
    acc = unit(acc - n * (acc * n).sum(1)[:, None])
    return acc, direction


def blend(data, f, bc):
    return np.einsum("ijk,ij->ik", data[f], bc)


def frame(n, t, sign, f, bc):
    z = unit(blend(n, f, bc))
    x = blend(t, f, bc)
    x = unit(x - z * (x * z).sum(1)[:, None])
    return np.stack([x, np.cross(z, x) * sign[:, None], z], 1)


def dot(a, b):
    return (a * b).sum(1)


def soften(img, shape, ok):
    """A hard edge baked texel by texel is a staircase: where the normal jumps from one texel to the next the two are
    blended over a texel or two, so the edge is a clean line with a hair of a bevel. shape: the normals of the detailed
    mesh alone - only its edges count, a rib or a scratch of the normal map is as thin and stays as it is."""
    n = img.astype(np.float32) / 127.5 - 1
    g = shape.astype(np.float32) / 127.5 - 1
    w = ok.astype(np.float32)
    low = cv2.erode(np.where(ok[:, :, None], g, 9).astype(np.float32), np.ones((3, 3), "uint8"))
    high = cv2.dilate(np.where(ok[:, :, None], g, -9).astype(np.float32), np.ones((3, 3), "uint8"))
    jump = ((high - low).max(2) > 0.22) & ok
    edge = cv2.GaussianBlur(cv2.dilate(jump.astype(np.float32), np.ones((3, 3), "uint8")), (3, 3), 0)[:, :, None]
    mean = cv2.GaussianBlur(n * w[:, :, None], (0, 0), 1.1) / cv2.GaussianBlur(w, (0, 0), 1.1).clip(1e-3)[:, :, None]
    out = unit((n * (1 - edge) + mean * edge).reshape(-1, 3)).reshape(n.shape)
    img[ok] = (127.5 * (out[ok] + 1)).clip(0, 255).round()


# //#GPT: keep vertex normals shared across charts and texture lookups isolated by part.
def bake(name, N=2048):
    folder = Path(name)
    folder.mkdir(exist_ok=True)
    d = np.load(name + "_atlas.npz")
    p, g, atlas = d["v"], d["f"], d["uv"]
    normal = np.zeros_like(p)
    np.add.at(normal, g.ravel(), np.repeat(normals(p, g), 3, axis=0))
    normal = unit(normal)
    # //#GPT: split tangent handedness at mirrored charts without duplicating skin calculations.
    winding = np.sign(np.cross(atlas[:, 1] - atlas[:, 0], atlas[:, 2] - atlas[:, 0]))
    unique, remap = np.unique(
        np.column_stack([g.ravel(), atlas.reshape(-1, 2), np.repeat(winding, 3)]), axis=0, return_inverse=True
    )
    ids = unique[:, 0].astype(int)
    f = remap.reshape(-1, 3)
    uv = unique[:, 1:3]
    q = p[ids]
    n = normal[ids]
    t, sign = tangent(q, f, uv, n)
    from parts import groups

    src = Asset("piece.detail.glb")
    labels = groups(src, d)
    np.savez(
        folder / "mesh.npz",
        position=q / 1000,
        faces=f,
        uv=uv,
        normal=n,
        tangent=t,
        hand=-unique[:, 3],
        part=labels,
    )
    # //#GPT: space meshes apart for nearest-triangle queries only; local data may coincide.
    distance = max(1.0, np.max(abs(p)), *(np.max(abs(part[1])) * 1000 for part in src.parts)) * 8
    offsets = np.arange(len(src.parts))[:, None] * np.array([[distance, 0, 0]])
    verts = []
    indices = []
    coords = []
    source_normals = []
    count = 0
    for offset, (att, raw, faces, old) in zip(offsets, src.parts, strict=True):
        verts.append(raw.astype(float) * 1000 + offset)
        indices.append(faces.astype(np.int64) + count)
        coords.append(old.astype(float) * [1, -1] + [0, 1])
        source_normals.append(src.arr(att["NORMAL"]).astype(float))
        count += len(raw)
    v, index, old, sn = map(np.vstack, (verts, indices, coords, source_normals))
    st, ssign = tangent(v, index, old, sn)
    tree = igl.AABB()
    tree.init(v, index)
    face, bary = texels((atlas * [1, -1] + [0, 1]) * N - 0.5, N)
    ok = face >= 0
    y, x = np.where(ok)
    maps = [np.zeros((N, N, 3), np.uint8) for _ in range(3)]
    shape = np.zeros((N, N, 3), np.uint8)
    errors = []
    mismatches = 0
    for start in range(0, len(y), 60000):
        yy, xx = y[start : start + 60000], x[start : start + 60000]
        idx = face[yy, xx]
        bc = bary[yy, xx].astype(float)
        bc = np.c_[1 - bc.sum(1), bc]
        points = blend(p, g[idx], bc) + offsets[labels[idx]]
        err, hit, nearest = tree.squared_distance(v, index, points)
        errors.append(np.sqrt(err))
        tri = index[hit]
        a, b, c = v[tri].transpose(1, 0, 2)
        b = b - a
        c = c - a
        r = nearest - a
        i, j, k, h, l = dot(b, b), dot(b, c), dot(c, c), dot(b, r), dot(c, r)
        den = (i * k - j * j).clip(1e-22)
        u = (k * h - j * l) / den
        w = (i * l - j * h) / den
        weights = np.stack([1 - u - w, u, w], 1).clip(0, 1)
        weights /= weights.sum(1, keepdims=True)
        tex = blend(old, tri, weights)
        samples = []
        for im in src.maps:
            coords = ((tex * [1, -1] + [0, 1]) * [im.shape[1], im.shape[0]] - 0.5).astype("f")
            # cv2.remap accepts image dimensions below 32767.
            samples.append(
                np.concatenate(
                    [
                        cv2.remap(im, z[:, None, :], None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[
                            :, 0
                        ]
                        for z in np.array_split(coords, 3)
                    ]
                )
            )
        maps[0][yy, xx] = samples[0]
        maps[1][yy, xx] = samples[1]
        hi = frame(sn, st, ssign[hit], tri, weights)
        low = frame(n, t, sign[idx], f[idx], bc)
        world = unit(np.einsum("ij,ijk->ik", samples[2] / 127.5 - 1, hi))
        local = np.einsum("ijk,ik->ij", low, world)
        mismatches += np.sum(local[:, 2] < 0)
        local[:, 2] = local[:, 2].clip(0.06)
        maps[2][yy, xx] = (127.5 * (unit(local) + 1)).clip(0, 255).round()
        shape[yy, xx] = (127.5 * (np.einsum("ijk,ik->ij", low, hi[:, 2]) + 1)).clip(0, 255).round()
    soften(maps[2], shape, ok)
    dist, coord = distance_transform_edt(~ok, return_indices=True)
    pad = (dist <= 5) & ~ok
    for key, img, fill in zip(
        ["color", "metal", "normal"], maps, [[35, 38, 44], [255, 110, 135], [128, 128, 255]]
    ):
        img[~ok] = fill
        img[pad] = img[tuple(coord[:, pad])]
        Image.fromarray(img).save(folder / (key + ".png"))
    Image.fromarray(ok.astype("uint8") * 255).save(folder / "mask.png")
    Image.fromarray(maps[0]).resize((660, 660)).save(folder / "preview.jpg", quality=93)
    print(name, len(f), len(y), np.percentile(np.concatenate(errors), [95, 99, 100]), mismatches, flush=True)
