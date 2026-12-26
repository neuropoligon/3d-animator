"""The assistant's piece in and out of a GLB (its own process, on armor_finish's libraries):

    python -I pack.py prepare <folder>   source.glb -> base.npz + color/metal/normal.png + piece.json
    python -I pack.py publish <folder>   mesh.npz + new_*.png + source.glb -> out/: the files of a finished run (result.glb,
                                         stats.json, the maps, and what repainting the unwrap needs)

The skeleton, its bind matrices and the clips of a worn piece are carried over as they are; the weights are read off the
old surface, so a new plate moves with the place it covers."""
import io
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "armor_finish"
sys.path[:0] = [str(ROOT), str(ROOT / "_deps")]
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from asset import Asset  # noqa: E402

MAX_TRIANGLES = 250_000
FLIP = np.array([-1.0, 1, 1])


def node_matrix(n):
    if "matrix" in n:
        return np.array(n["matrix"], float).reshape(4, 4).T
    m = np.eye(4)
    x, y, z, w = n.get("rotation", [0, 0, 0, 1])
    m[:3, :3] = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                          [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                          [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]) * n.get("scale", [1, 1, 1])
    m[:3, 3] = n.get("translation", [0, 0, 0])
    return m


def placed(src):
    """(mesh index, its matrix) for every mesh as the scene shows it"""
    nodes, out = src.g["nodes"], []

    def walk(i, m):
        m = m @ node_matrix(nodes[i])
        if "mesh" in nodes[i]:
            out.append((nodes[i]["mesh"], m))
        for c in nodes[i].get("children", []):
            walk(c, m)

    for r in src.g["scenes"][src.g.get("scene", 0)]["nodes"]:
        walk(r, np.eye(4))
    return out


def symmetric(v):
    """how far a mirrored copy lies from the piece, in shares of its size (the median)"""
    from scipy.spatial import cKDTree
    c = (v[:, 0].min() + v[:, 0].max()) / 2
    q = v * [-1, 1, 1] + [2 * c, 0, 0]
    d, _ = cKDTree(v).query(q[:: max(1, len(q) // 6000)])
    return float(np.median(d) / np.ptp(v, 0).max()), float(np.percentile(d, 90) / np.ptp(v, 0).max())


def pair(src):
    """a worn pair (bracers, boots, greaves): two meshes, one the mirror image of the other, on one unwrap -> which of them
    is worked on (the character's left), which is made from it; None: not a pair"""
    if len(src.parts) != 2:
        return None
    (_, v, f, uv), (_, w, g, ow) = src.parts
    if v.shape != w.shape or f.shape != g.shape or np.abs(uv - ow).max() > 1e-4 or (np.sort(f, 1) != np.sort(g, 1)).any():
        return None
    return (0, 1) if v[:, 0].mean() > w[:, 0].mean() else (1, 0)


def twin(src, one, other, v, n):
    """the worked piece as its twin on the other arm or leg: mirrored, then laid as the old twin lay (each was fitted to its
    own limb, some millimetres and degrees off an exact mirror image)"""
    import igl
    import trimesh
    _, a, f, _ = src.parts[one]
    a, b = a.astype(float), src.parts[other][1].astype(float)
    m = a * FLIP
    U, _, W = np.linalg.svd((b - b.mean(0)).T @ (m - m.mean(0)))
    turn = U @ np.diag([1, 1, np.sign(np.linalg.det(U @ W))]) @ W
    move = b.mean(0) - turn @ m.mean(0)
    left = b - (m @ turn.T + move)
    _, hit, at = igl.point_mesh_squared_distance(v.astype(float), a, f.astype(np.int64))
    tri = f[hit]
    share = trimesh.triangles.points_to_barycentric(a[tri], at).clip(0, 1)
    return (v * FLIP) @ turn.T + move + (left[tri] * share[:, :, None]).sum(1), (n * FLIP) @ turn.T


def prepare(folder):
    src = Asset(folder / "source.glb")
    rigged = bool(src.g.get("skins"))
    two = pair(src) if rigged else None
    if rigged and len(src.parts) > 1 and not two:
        raise ValueError("a rigged piece of several meshes")
    if sum(len(p[2]) for p in src.parts) > MAX_TRIANGLES:
        raise ValueError("unsupported mesh size")
    V, N, U, F, off = [], [], [], [], 0
    for i, m in [(two[0] if two else 0, np.eye(4))] if rigged else placed(src):
        att, v, f, uv = src.parts[i]
        r = m[:3, :3]
        n = src.arr(att["NORMAL"]) @ np.linalg.inv(r)
        V.append(v @ r.T + m[:3, 3])
        N.append(n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9))
        U.append(uv * [1, -1] + [0, 1])   # (Blender's v goes up)
        F.append(np.asarray(f, np.int64)[:, ::-1 if np.linalg.det(r) < 0 else 1] + off)
        off += len(v)
    v = np.vstack(V)
    np.savez(folder / "base.npz", v=v, n=np.vstack(N), uv=np.vstack(U), f=np.vstack(F))
    for a, k in zip(src.maps, ("color", "metal", "normal")):
        Image.fromarray(a).save(folder / (k + ".png"))
    mid, far = symmetric(v)
    (folder / "piece.json").write_text(json.dumps({
        "triangles": sum(len(f) for f in F) * (2 if two else 1), "rigged": rigged, "pair": bool(two), "symmetric": mid < 0.012 and far < 0.05, "mirror": [mid, far],
        "size": np.ptp(v, 0).tolist()}), encoding="utf8")


def coverage(uv, f, N):
    """the texels of the unwrap, its triangles' lines"""
    import cv2
    p = np.round(uv[f] * N * 16 - 8).astype(np.int32)
    mask, wire = np.zeros((N, N), np.uint8), np.full((N, N, 3), 255, np.uint8)
    for t in p:
        cv2.fillConvexPoly(mask, t, 255, cv2.LINE_8, 4)
    cv2.polylines(wire, list(p), True, (60, 64, 72), 1, cv2.LINE_AA, 4)
    return mask, wire


def islands(uv, f):
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    _, ids = np.unique(np.round(uv * 65536).astype(np.int64), axis=0, return_inverse=True)
    g = ids.ravel()[f]
    e = np.concatenate([g[:, [0, 1]], g[:, [1, 2]]])
    n, lab = connected_components(coo_matrix((np.ones(len(e)), e.T), shape=(g.max() + 1,) * 2), False)
    return len(np.unique(lab[g[:, 0]]))


def publish(folder):
    import skin
    out = folder / "out"
    (out / "piece").mkdir(parents=True, exist_ok=True)
    src = Asset(folder / "source.glb")
    z = np.load(folder / "mesh.npz")
    v, n, uv, f = z["v"], z["n"], z["uv"], z["f"]
    n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
    if not np.isfinite(v).all() or len(f) < 50:
        raise ValueError("invalid mesh")
    area = np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1)
    f = f[area > 1e-14]
    col = np.asarray(Image.open(folder / "new_color.png").convert("RGB")).astype(np.float32)
    ao = Image.open(folder / "new_ao.png").convert("L").resize(col.shape[1::-1], Image.BICUBIC)
    col = (col * (0.62 + 0.38 * np.asarray(ao, np.float32)[..., None] / 255)).clip(0, 255).astype(np.uint8)
    pics = [col, np.asarray(Image.open(folder / "new_metal.png").convert("RGB")), np.asarray(Image.open(folder / "new_normal.png").convert("RGB"))]
    N = col.shape[0]
    mask, wire = coverage(uv, f, N)
    import cv2
    from scipy.ndimage import distance_transform_edt
    inside = cv2.erode(mask, np.ones((3, 3), np.uint8)) > 0   # (the outline's own texels are half background)
    near = distance_transform_edt(~inside, return_distances=False, return_indices=True)
    pics = [np.ascontiguousarray(a[tuple(near)]) for a in pics]   # (no black round the charts: it bleeds into the seams far away)
    blob, views, acc = bytearray(), [], []

    def view(data, **k):
        blob.extend(b"\0" * (-len(blob) % 4))
        views.append(dict(buffer=0, byteOffset=len(blob), byteLength=len(data), **k))
        blob.extend(data)
        return len(views) - 1

    def access(a, ctype, kind, **k):
        acc.append(dict(bufferView=view(a.tobytes(), target=34963 if kind == "SCALAR" else 34962), componentType=ctype, count=len(a), type=kind, **k))
        return len(acc) - 1

    doc = {"asset": {"version": "2.0", "generator": "SF3D"}, "scene": 0}
    two = pair(src) if src.g.get("skins") else None
    made = {two[0] if two else 0: (v, n, f)}
    if two:
        made[two[1]] = *twin(src, *two, v, n), f[:, ::-1]
    where, meshes = access(uv.clip(0, 1).astype("<f4"), 5126, "VEC2"), []
    for i in sorted(made):
        p, q, t = made[i]
        p, q = p.astype("<f4"), q.astype("<f4")
        att = {"POSITION": access(p, 5126, "VEC3", min=p.min(0).tolist(), max=p.max(0).tolist()), "NORMAL": access(q, 5126, "VEC3"), "TEXCOORD_0": where}
        if src.g.get("skins"):
            j, w = skin.transfer(src, i, p)
            att["JOINTS_0"] = access(j.astype("<u2"), 5123, "VEC4")
            att["WEIGHTS_0"] = access(w.astype("<f4"), 5126, "VEC4")
        meshes.append({"name": "piece" if not i else f"piece_{i}",
                       "primitives": [{"attributes": att, "indices": access(t.astype("<u4").ravel(), 5125, "SCALAR"), "material": 0}]})
    if src.g.get("skins"):
        doc.update({k: json.loads(json.dumps(src.g[k])) for k in ("scenes", "scene", "nodes", "skins", "animations") if k in src.g})
        skin.rebind(doc, src, acc, view)
    else:
        doc.update(scenes=[{"nodes": [0]}], nodes=[{"mesh": 0, "name": "piece"}])
    images = []
    for a in pics:
        b = io.BytesIO()
        Image.fromarray(a).save(b, "PNG")
        images.append({"mimeType": "image/png", "bufferView": view(b.getvalue())})
    # (seen from both sides: a plate's end that turns under itself on a sharp bend must not be see-through)
    mat = {"name": "piece", "doubleSided": True, "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicRoughnessTexture": {"index": 1}, "metallicFactor": 1, "roughnessFactor": 1}, "normalTexture": {"index": 2}}
    doc.update(meshes=meshes, materials=[mat], images=images, samplers=[{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}],
               textures=[{"source": i, "sampler": 0} for i in range(3)], accessors=acc, bufferViews=views, buffers=[{"byteLength": len(blob)}])
    blob.extend(b"\0" * (-len(blob) % 4))
    doc["buffers"][0]["byteLength"] = len(blob)
    head = json.dumps(doc, separators=(",", ":")).encode()
    head += b" " * (-len(head) % 4)
    (out / "result.glb").write_bytes(struct.pack("<4s4I", b"glTF", 2, len(head) + len(blob) + 28, len(head), 0x4E4F534A) + head + struct.pack("<II", len(blob), 0x4E4942) + bytes(blob))
    check = Asset(out / "result.glb")   # (the rest of the step must be able to read it)
    if check.g.get("skins") and len(check.g["skins"][0]["joints"]) != len(src.g["skins"][0]["joints"]):
        raise ValueError("skin mismatch")
    for a, k in zip((*pics, mask, wire), ("color", "metal", "normal", "mask", "wire")):
        Image.fromarray(a).save(out / (k + ".png"))
    np.savez(out / "piece" / "mesh.npz", position=v, faces=f, uv=uv * [1, -1] + [0, 1], normal=n)
    with (out / "edit.obj").open("w", encoding="utf8") as fp:
        fp.write("mtllib edit.mtl\no Armor\n")
        fp.write("usemtl Armor\n")
        for k, i in enumerate(sorted(made)):
            p, q, t = made[i]
            fp.writelines(f"v {x:.7g} {y:.7g} {w:.7g}\n" for x, y, w in p)
            fp.writelines(f"vt {x:.7g} {1 - y:.7g}\n" for x, y in uv)
            fp.writelines(f"vn {x:.5g} {y:.5g} {w:.5g}\n" for x, y, w in q)
            fp.writelines("f " + " ".join(f"{i + 1}/{i + 1}/{i + 1}" for i in c) + "\n" for c in t + k * len(v))
    (out / "edit.mtl").write_text("newmtl Armor\nKd 1 1 1\nmap_Kd color.png\n", encoding="utf8")
    n_islands = islands(uv, f)
    (out / "uv.json").write_text(json.dumps(dict(islands=n_islands, after=len(f) * len(made))), encoding="utf8")
    (out / "stats.json").write_text(json.dumps(dict(
        before=json.loads((folder / "piece.json").read_text(encoding="utf8"))["triangles"], after=len(f) * len(made), mirrored=False, guarded=False, details=False,
        caps=0, pits=0, lines=0, arcs=0, seams=None, rigged=bool(src.g.get("skins")), meshes=len(made), canTailor=False, tailored=True, islands=n_islands,
        assistant=True)), encoding="utf8")


if __name__ == "__main__":
    {"prepare": prepare, "publish": publish}[sys.argv[1]](Path(sys.argv[2]))