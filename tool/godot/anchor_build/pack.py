from wear import src, items, mapped, fit, step, unit, warp_normals, joints
from rig import Mesh
import numpy as np
from motion import out, N, patchlist, Rig, names, clips
from rig import v
import json


def arr(shape):
    return np.zeros((shape, 5, 4, 4), dtype="<f4")


def color(g, p):
    m = g.doc["materials"][p["material"]]
    pb = m.get("pbrMetallicRoughness", {})
    tex = ""
    if "baseColorTexture" in pb:
        k = g.doc["textures"][pb["baseColorTexture"]["index"]]["source"]
        img = g.doc["images"][k]
        view = g.doc["bufferViews"][img["bufferView"]]
        ofs = g.start + view.get("byteOffset", 0)
        tex = slot + "_" + str(k) + (".png" if "png" in img["mimeType"] else ".jpg")
        (out / tex).write_bytes(g.data[ofs : ofs + view["byteLength"]])
    return dict(texture=tex, tint=pb.get("baseColorFactor", [1, 1, 1, 1])[:3])


# //#GPT: split faces into reversible coverage groups instead of removing geometry.
def groups(slot, P, t):
    x, y, z = P[t].mean(1).T
    x = abs(x)
    m = np.zeros(len(t), int)
    if slot == "body":
        arm = (x > 235) & (y > 1150)
        m[(y < 1518) & (y > 885) & ~arm] |= 1
        m[(x > 82) & (y < 1556) & (y > 1350) & (x < 310)] |= 1
        m[arm & (x < 693)] |= 1
        m[(y < 1430) & (y > 1135) & (x < 166)] |= 2
        m[(y < 1028) & (y > 157)] |= 4
        m[(x > 535) & (x < 691) & arm] |= 8
        m[y < 175] |= 16
    if slot == "shirt":
        m[(x < 72) & (y > 638) & (y < 729)] |= 2
        m[y < 553] |= 4
        m[(x > 263) & (x < 343)] |= 8
    if slot == "pants":
        m[y < 94] |= 16
    return m


def add(g, p, V, mask=True):
    global offset
    idx = g.array(p["indices"]).reshape(-1, 3).astype("<i4")
    uv = (
        g.array(p["attributes"]["TEXCOORD_0"])
        if "TEXCOORD_0" in p["attributes"]
        else np.zeros((len(V), 2))
    )
    raw = V[:, 0, 0, :3] * 1000
    if slot != "body":
        raw = g.array(p["attributes"]["POSITION"]) * 1000
    m = groups(slot, raw, idx) if mask else np.zeros(len(idx), int)
    filename = "part" + str(len(parts)) + ".meshbin"
    layers = []
    with (out / filename).open("wb") as f:
        V[:, 0, 0, :3].tofile(f)
        uv.astype("<f4").tofile(f)
        for key in np.unique(m):
            tri = idx[m == key][:, ::-1].copy()
            tri.tofile(f)
            layers.append([int(key), int(tri.size)])
    parts.append(
        dict(file=filename, slot=slot, offset=offset, count=len(V), layers=layers, **color(g, p))
    )
    offset += len(V)
    blocks.append(V)


blocks = []
parts = []
offset = 0
rigs = [Rig(n) for n in names]
slot = "body"
patches = [patchlist(n) for n in ("06", "03")]
for a, mesh in enumerate(rigs[0].g.doc["meshes"]):
    for b, p in enumerate(mesh["primitives"]):
        count = rigs[0].g.doc["accessors"][p["attributes"]["POSITION"]]["count"]
        V = arr(count)
        for k, r in enumerate(rigs):
            attrs = r.g.doc["meshes"][a]["primitives"][b]["attributes"]
            for i, f in enumerate(["POSITION", "NORMAL", "JOINTS_0", "WEIGHTS_0"]):
                A = r.g.array(attrs[f])
                V[:, k, i, : A.shape[1]] = A
            V[:, k, 0:2, 3] = -1
            if count == len(v):
                for group, graph in enumerate(patches):
                    for i, (j, _, _) in enumerate(graph):
                        V[j, k, group, 3] = i
        add(rigs[0].g, p, V, count == len(v))
for slot, item in items.items():
    g = Mesh(next(src.glob("*/" + item + ".glb")))
    for p in g.doc["meshes"][0]["primitives"]:
        t0 = g.array(p["indices"]).reshape(-1, 3)
        P = g.array(p["attributes"]["POSITION"]).astype(float) * 1000
        norm = g.array(p["attributes"]["NORMAL"])
        J, W = joints(slot, P, *mapped(g, p))
        V = arr(len(P))
        for k in range(5):
            Q = fit(slot, P, k)
            V[:, k, 0, :3] = Q * 0.001
            V[:, k, 1, :3] = warp_normals(P, Q, t0, norm)
            V[:, k, :2, 3] = -1
            if slot == "shirt":
                sleeve = step(130, 87, abs(P[:, 0])) * step(604, 655, P[:, 1]) * step(860, 814, P[:, 1])
                V[:, k, 0, 3] = -2.0
                V[:, k, 1, 3] = -1 - sleeve * 0.3
            V[:, k, 2] = J
            V[:, k, 3] = W
        add(g, p, V)
    print(slot, offset, flush=True)
from belt import make

for b in range(2):
    for k in range(5):
        P, T = make(k)[b]
        if k == 0:
            V = arr(len(P))
        V[:, k, 0, :3] = P / 1000
        V[:, k, :2, 3] = -1
        normals = np.zeros_like(P)
        a, c, e = P[T].transpose(1, 0, 2)
        for i in range(3):
            np.add.at(normals, T[:, i], np.cross(c - a, e - a))
        V[:, k, 1, :3] = unit(normals)
        V[:, k, 2, 1] = 9
        V[:, k, 3, 0] = 0.89
        V[:, k, 3, 1] = 0.11
    filename = "belt" + str(b) + ".meshbin"
    with (out / filename).open("wb") as f:
        V[:, 0, 0, :3].tofile(f)
        np.zeros((len(P), 2), "<f4").tofile(f)
        T[:, ::-1].astype("<i4").tofile(f)
    parts.append(
        dict(
            file=filename,
            slot="pants",
            offset=offset,
            count=len(V),
            layers=[[0, int(T.size)]],
            texture="",
            tint=[0.085, 0.034, 0.014] if not b else [0.64, 0.32, 0.075],
        )
    )
    offset += len(V)
    blocks.append(V)
rows = (offset + 199) // 200
np.concatenate(blocks + [arr(rows * 200 - offset)]).tofile(out / "shapes.f32")
meta = {
    "rows": rows,
    "parts": parts,
    "frames": N,
    "clips": clips + ["Rest"],
    "durations": [
        float(max(rigs[0].g.array(a["input"]).max() for a in c["samplers"]))
        for c in rigs[0].g.doc["animations"]
    ]
    + [1.0],
    "sizes": list(map(len, patches)),
}
(out / "index.json").write_bytes(json.dumps(meta).encode())
