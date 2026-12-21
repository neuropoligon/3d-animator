from rig import Rig, d, names, live, base, clips, v
import numpy as np, json
from scipy.spatial.transform import Rotation as R, Slerp
from scipy.interpolate import interp1d

out = d / "models"
N = 128


def stream(g, acc):
    s = g.doc["accessors"][acc]
    off = g.start + g.doc["bufferViews"][s["bufferView"]].get("byteOffset", 0) + s.get("byteOffset", 0)
    return (
        np.frombuffer(g.data, "<f4", count=s["count"] * 16, offset=off)
        .reshape(-1, 4, 4)
        .transpose(0, 2, 1)
        .astype(float)
    )


# //#GPT: sample original glTF local motion, including node scale and root channels.
def pose(r, c):
    h = r.g.doc
    sk = h["skins"][0]
    nodes = h["nodes"]
    animated = {}
    f = np.arange(N + 1) / N
    if c != "Rest":
        anim = next(a for a in h["animations"] if a["name"] == c)
        for ch in anim["channels"]:
            sa = anim["samplers"][ch["sampler"]]
            time = r.g.array(sa["input"]).ravel().astype(float)
            x = r.g.array(sa["output"]).astype(float)
            key = ch["target"]["path"]
            u = f * time[-1]
            if key == "rotation":
                q = Slerp(time, R.from_quat(x))(u).as_quat()
            else:
                q = interp1d(time, x, axis=0)(u)
            animated[ch["target"]["node"], key] = q

    def node(i):
        a = nodes[i]
        m = np.tile(np.eye(4), (N + 1, 1, 1))
        m[:, :3, 3] = animated.get((i, "translation"), a.get("translation", [0, 0, 0]))
        m[:, :3, :3] = R.from_quat(
            animated.get((i, "rotation"), a.get("rotation", [0, 0, 0, 1]))
        ).as_matrix() * np.array(a.get("scale", [1] * 3))
        return m

    root = node(h["scenes"][0]["nodes"][0])
    world = []
    for k, i in enumerate(sk["joints"]):
        m = (root if r.parent[k] < 0 else world[r.parent[k]]) @ node(i)
        world.append(m)
    return (np.stack(world, axis=1) @ stream(r.g, sk["inverseBindMatrices"]))[:, :, :3].astype("f")


def skin(M, pos, j, w):
    x = np.zeros((len(M), len(pos), 3), dtype="f")
    for i in range(4):
        b = M[:, j[:, i]]
        x += (np.einsum("fvij,vj->fvi", b[:, :, :, :3], pos) + b[:, :, :, 3]) * w[:, i, None]
    return x


def patchlist(n):
    return json.loads((live / (n + "_filter.json")).read_text())


def build():
    groups = [patchlist(n) for n in ("06", "03")]
    data = []
    corrs = []
    for i, n in enumerate(names):
        r = Rig(n)
        arr = np.vstack([pose(r, c) for c in clips] + [pose(r, "Rest")[:1]])
        data.append(arr)
        pts = np.memmap(base / (n + ".bin"), dtype="<f4", mode="r").reshape(96, len(v), 3)
        test = skin(
            arr[:-1].reshape(6, N + 1, 55, 3, 4)[:, :N:8].reshape(-1, 55, 3, 4),
            r.v.astype("f") * 0.001,
            r.j,
            r.w,
        )
        err = abs(test - pts).max()
        print(n, "matrix max mm", err * 1000, flush=True)
        assert err < 0.00005
        for b, graph in enumerate(groups):
            if i not in (0, b * 2 + 1, b * 2 + 2):
                continue
            ids, ix = np.unique([k for j, _, a in graph for k in [j] + a], return_inverse=True)
            samples = skin(arr, r.v[ids].astype("f") * 0.001, r.j[ids], r.w[ids])
            delta = np.zeros((len(arr), len(graph), 4), "f")
            for k, (j, w, around) in enumerate(graph):
                delta[:, k, :3] = w * (
                    samples[:, np.searchsorted(ids, around)].mean(1)
                    - samples[:, np.searchsorted(ids, j)]
                )
            corrs.append((b, i, delta))
    np.stack(data, axis=1).tofile(out / "poses.f32")
    np.concatenate([a[2] for a in sorted(corrs)], axis=1).tofile(out / "delta.f32")
    print("dimensions", len(arr), len(groups[0]), len(groups[1]))


if __name__ == "__main__":
    build()
