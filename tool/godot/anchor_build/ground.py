from motion import out, np
import json

cfg = json.loads((out / "index.json").read_text())
ar = np.memmap(out / "shapes.f32", dtype="f", mode="r").reshape(-1, 5, 4, 4)
MM = np.memmap(out / "poses.f32", dtype="f", mode="r").reshape(-1, 5, 55, 3, 4)


# //#GPT: match the original gait clearance (including airborne frames) at each stage.
def heights(i, k):
    p = cfg["parts"][i]
    a = ar[p["offset"] : p["offset"] + p["count"], k]
    if i == 8:
        a = a[a[:, 0, 1] < 0.32]
    x = a[:, 0].copy()
    x[:, 3] = 1
    j = a[:, 2].astype(int)
    packed = np.zeros((len(a), 9, 4), "f")
    idx = np.arange(len(a))
    for s in range(4):
        assert np.max(j[:, s]) <= 8
        packed[idx, j[:, s]] += x * a[:, 3, s, None]
    return MM[:, k, :9, 1, :].reshape(len(MM), -1) @ packed.reshape(len(a), -1).T


def gain(p):
    u = 2 * p - 1
    a = abs(u)
    b = a if a >= 0.2 else a * a * (10 - 25 * a)
    return np.array([0.5 * (b - u), 1 - b, 0.5 * (u + b)], "f")


H = np.stack([np.hstack([heights(i, k) for i in [22, 23]]) for k in range(5)])
B = np.stack([heights(8, k).min(1) for k in range(5)])
result = np.zeros((2, 21, len(MM)), dtype="f")
for n in range(2):
    ids = [0, 1 + 2 * n, 2 + 2 * n]
    print("before", n, H[ids].min() * 1000, flush=True)
    for i in range(21):
        a = gain(i / 20)
        actual = (a[0] * H[0] + a[1] * H[ids[1]] + a[2] * H[ids[2]]).min(1)
        goal = np.clip(a @ B[ids], 0, 0.003)
        result[n, i] = np.maximum(goal - actual, 0)
    print("largest shift mm", np.abs(result[n]).max() * 1000, flush=True)
from scipy.ndimage import gaussian_filter1d

for k in range(6):
    part = result[:, :, 129 * k : 129 * (k + 1)]
    part[:] = np.maximum(part, gaussian_filter1d(part, 1.8, axis=-1))
result.tofile(out / "floor.f32")
