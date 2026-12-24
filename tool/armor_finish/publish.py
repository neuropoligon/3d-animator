"""Indexed GLB and mixed edit copy with the same atlas."""

import numpy as np, trimesh, cv2, json, struct
from pathlib import Path
from PIL import Image


# //#GPT: package the tangent basis and maps in glTF coordinates.
def glb(folder, V, F, U, N, T, hand, part):
    from asset import Asset
    import skin, copy

    src = Asset("piece.detail.glb")
    doc = copy.deepcopy(src.g)
    views = []
    attrs = []
    blob = bytearray()

    def view(data):
        views.append(dict(buffer=0, byteOffset=len(blob), byteLength=len(data)))
        blob.extend(data)
        blob.extend(b"\0" * (-len(data) % 4))
        return len(views) - 1

    def acc(data, kind, code=5126):
        out = dict(
            bufferView=view(data.astype({5126: "<f4", 5123: "<u2", 5125: "<u4"}[code]).tobytes()),
            componentType=code,
            count=len(data),
            type=kind,
        )
        if kind == "VEC3" and code == 5126:
            out.update(min=data.astype("f").min(0).tolist(), max=data.astype("f").max(0).tolist())
        attrs.append(out)
        return len(attrs) - 1

    for i, mesh in enumerate(doc["meshes"]):
        ids, rev = np.unique(F[part == i], return_inverse=True)
        att = dict(
            POSITION=acc(V[ids], "VEC3"),
            NORMAL=acc(N[ids], "VEC3"),
            TANGENT=acc(np.c_[T[ids], hand[ids]], "VEC4"),
            TEXCOORD_0=acc(U[ids] * [1, -1] + [0, 1], "VEC2"),
        )
        if "JOINTS_0" in src.parts[i][0]:
            j, w = skin.transfer(src, i, V[ids])
            att.update(JOINTS_0=acc(j, "VEC4", 5123), WEIGHTS_0=acc(w, "VEC4"))
        mesh["primitives"][0].update(
            attributes=att, indices=acc(rev.ravel(), "SCALAR", 5123 if len(ids) < 65536 else 5125), material=0
        )
    skin.rebind(doc, src, attrs, view)
    images = [
        dict(bufferView=view((folder / (s + ".png")).read_bytes()), mimeType="image/png")
        for s in ("color", "metal", "normal")
    ]
    mat = doc["materials"][0]
    pbr = mat["pbrMetallicRoughness"]
    pbr.update(baseColorTexture=dict(index=0), metallicRoughnessTexture=dict(index=1))
    if src.constant_mr:
        pbr.update(roughnessFactor=1, metallicFactor=1)
    mat["normalTexture"]["index"] = 2
    if "occlusionTexture" in mat:
        mat["occlusionTexture"]["index"] = 1
    if "emissiveTexture" in mat:
        raise ValueError("Unsupported emissive map")
    doc.update(
        accessors=attrs,
        bufferViews=views,
        buffers=[dict(byteLength=len(blob))],
        images=images,
        textures=[dict(source=i) for i in range(3)],
        materials=[mat],
    )
    j = json.dumps(doc, separators=(",", ":")).encode()
    j += b" " * (-len(j) % 4)
    (folder / "cuirass.glb").write_bytes(
        struct.pack("<4s4I", b"glTF", 2, 28 + len(j) + len(blob), len(j), 0x4E4F534A)
        + j
        + struct.pack("<II", len(blob), 0x4E4942)
        + blob
    )


# //#GPT: pair adjacent coplanar triangles only when both the UV and 3D quad are convex.
def quads(V, F, U):
    m = trimesh.Trimesh(V, F, process=False)
    adj = m.face_adjacency
    edges = m.face_adjacency_edges
    free = m.face_adjacency_unshared
    poly = np.column_stack([free[:, 0], edges[:, 0], free[:, 1], edges[:, 1]])
    cross = (
        np.cross(V[poly[:, 1]] - V[poly[:, 0]], V[poly[:, 2]] - V[poly[:, 1]]) * m.face_normals[adj[:, 0]]
    ).sum(1)
    poly[cross < 0] = poly[cross < 0][:, [0, 3, 2, 1]]

    def quality(p):
        e = np.roll(p, -1, axis=1) - p
        le = np.linalg.norm(e, axis=2)
        e = e / le[:, :, None].clip(1e-12)
        other = np.roll(e, -1, axis=1)
        turn = np.cross(e, other)
        if p.shape[2] == 3:
            turn = (turn * m.face_normals[adj[:, 0], None]).sum(2)
        else:
            turn *= np.sign(turn[:, :1])
        return turn.min(1), le.min(1) / le.max(1)

    angle, aspect = quality(V[poly])
    ua, _ = quality(U[poly])
    score = angle + 0.52 * aspect - 0.85 * m.face_adjacency_angles
    valid = (angle > 0.26) & (ua > 0.18) & (aspect > 0.13) & (m.face_adjacency_angles < 0.52)
    from scipy.optimize import milp, LinearConstraint, Bounds
    from scipy.sparse import coo_matrix

    pairs = adj[valid]
    size = len(pairs)
    if not size:
        return list(F), 0
    incidence = coo_matrix(
        (np.ones(size * 2), (pairs.ravel(), np.repeat(np.arange(size), 2))), shape=(len(F), size)
    ).tocsc()
    choice = milp(
        -2 - score[valid],
        integrality=1,
        bounds=Bounds(0, 1),
        constraints=LinearConstraint(incidence, 0, 1),
        options=dict(time_limit=8),
    )
    if choice.x is None:
        return list(F), 0
    used = np.zeros(len(F), bool)
    out = []
    for i in np.flatnonzero(valid)[choice.x > 0.5]:
        if valid[i] and not used[adj[i]].any():
            out.append(poly[i])
            used[adj[i]] = True
    count = len(out)
    out.extend(F[~used])
    return out, count


# //#GPT: separate coincident parts in the static edit copy.
def export(name):
    folder = Path(name)
    d = np.load(folder / "mesh.npz")
    V, F, U, N, T = [d[k] for k in ("position", "faces", "uv", "normal", "tangent")]
    glb(folder, V, F, U, N, T, d["hand"], d["part"])
    polys, num = quads(V, F, U)
    owner = np.zeros(len(V), dtype=int)
    owner[F] = d["part"][:, None]
    points, inv = np.unique(np.c_[V, owner], axis=0, return_inverse=True)
    points = points[:, :3]
    ids = inv.ravel() + 1
    with (folder / "edit.obj").open("w", encoding="utf8") as fp:
        fp.write("mtllib edit.mtl\no Armor\n")
        for tag, arr in [("v", points), ("vt", U), ("vn", N)]:
            np.savetxt(fp, arr, fmt=tag + " " + " ".join(["%.10f"] * arr.shape[1]))
        fp.write("usemtl Armor\ns 1\n")
        for poly in polys:
            fp.write("f " + " ".join(f"{ids[i]}/{i + 1}/{i + 1}" for i in poly) + "\n")
    (folder / "edit.mtl").write_text("newmtl Armor\nKd 1 1 1\nmap_Kd color.png\n", encoding="utf8")
    wire = np.zeros((2048, 2048, 4), np.uint8)
    xy = np.int32(U * [2048, -2048] + [0, 2048])
    cv2.polylines(wire, [xy[p] for p in polys], True, (241, 175, 65, 180), 1, cv2.LINE_AA)
    Image.fromarray(wire).save(folder / "wire.png")
    print(name, len(F), num, len(polys) - num, round(100 * num / len(polys), 1))
