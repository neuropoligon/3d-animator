from motion import out, np
import json

cfg = json.loads((out / "index.json").read_text())
ar = np.memmap(out / "shapes.f32", dtype="f", mode="r").reshape(-1, 5, 4, 4)
MM = np.memmap(out / "poses.f32", dtype="f", mode="r").reshape(-1, 5, 55, 3, 4)
lift = np.fromfile(out / "floor.f32", "f").reshape(2, 21, 775)


# //#GPT: sample between both the baked phases and the fitted shoe correction keys.
def sole(i, k):
    p = cfg["parts"][i]
    a = ar[p["offset"] : p["offset"] + p["count"], k]
    x = a[:, 0].copy()
    x[:, 3] = 1
    j = a[:, 2].astype(int)
    packed = np.zeros((len(a), 9, 4), "f")
    idx = np.arange(len(a))
    for s in range(4):
        packed[idx, j[:, s]] += x * a[:, 3, s, None]
    m = MM[:, k, :9, 1, :].reshape(len(MM), -1)
    return m @ packed.reshape(len(a), -1).T


A = np.stack([np.hstack([sole(i, k) for i in [22, 23]]) for k in range(5)])
for n in range(2):
    for half in [0, 0.5]:
        minimum = []
        floors = []
        rows = np.array([129 * c + f for c in range(6) for f in range(0, 128, 2)])
        for i in range(21 - int(half > 0)):
            u = (i + half) / 10 - 1
            a = abs(u)
            b = a if a >= 0.2 else a * a * (10 - 25 * a)
            data = (b - u) * 0.5 * A[0] + (1 - b) * A[n * 2 + 1] + (b + u) * 0.5 * A[n * 2 + 2]
            offset = lift[n, i]
            if half:
                offset = 0.5 * (offset + lift[n, i + 1])
                y0 = (data[rows, :] + data[rows + 1, :]).min(1) * 0.5
                y0 += (offset[rows] + offset[rows + 1]) * 0.5
            else:
                y0 = data[rows].min(1) + offset[rows]
            floors.append(y0)
            minimum.append(y0.min())
        print(
            n,
            half,
            "count",
            len(rows) * len(floors),
            "minimum/mm",
            min(minimum) * 1000,
            "flight mm",
            np.max(floors) * 1000,
            flush=True,
        )
