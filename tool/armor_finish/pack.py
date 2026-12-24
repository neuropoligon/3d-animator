from chart import geometry, overlap
import numpy as np


# //#GPT: reserve the upper row for the exterior and pack fine trim separately.
def atlas(name, charts, N=2048):
    m = geometry(name)

    rects = []
    for label, sel, t in charts:
        t -= t.min((0, 1))
        rects.append((label, sel, t, t.max((0, 1))))
    front = [e for e in rects if e[0] == 3 and len(e[1]) > 500]
    front.sort(key=lambda e: m.triangles_center[e[1], 0].mean())
    outer = front + [e for e in rects if e[0] == 2 and len(e[1]) > 500]
    inner = [e for e in rects if e[0] < 2 and len(e[1]) > 500]
    small = [e for e in rects if len(e[1]) <= 500]
    assert len(outer) + len(inner) + len(small) == len(rects)
    uv = np.zeros((len(m.faces), 3, 2))
    labels = np.full(len(m.faces), -1)
    pad = 6

    def place(e, x, y, k, i):
        _, sel, t, _ = e
        uv[sel] = (t * k + [x + pad, y + pad]) / N
        labels[sel] = i

    split = int(0.58 * N) if len(small) > 50 else int(0.55 * N)

    def row(group, bottom, height, width, idx):
        k = min(
            (width - len(group) * 2 * pad) / sum(e[3][0] for e in group),
            (height - 2 * pad) / max(e[3][1] for e in group),
        )
        x = (width - len(group) * 2 * pad - k * sum(e[3][0] for e in group)) / 2
        for i, e in enumerate(group):
            place(e, x, bottom + (height - e[3][1] * k - 2 * pad) / 2, k, i + idx)
            x += e[3][0] * k + 2 * pad
        return k

    k = row(outer, N - split, split, N, 0)
    limit = int(N * (0.54 if len(small) > 50 else 0.86))
    row(inner, 0, N - split, limit, len(outer))
    for _, sel, t, size in small:
        if size[1] > size[0]:
            t[:] = np.stack([t[:, :, 1], size[0] - t[:, :, 0]], 2)
            size[:] = size[::-1]
    small.sort(key=lambda e: -e[3][1])
    for s in np.linspace(k, 0.2, 120):
        x = limit
        y = 0
        h = 0
        for j, e in enumerate(small):
            w, hh = e[3] * s + 2 * pad
            if x + w > N:
                x = limit
                y += h
                h = 0
            if w > N - limit or y + hh > N - split:
                break
            place(e, x, y, s, len(outer) + len(inner) + j)
            x += w
            h = max(h, hh)
        else:
            break
    else:
        raise RuntimeError("No packing")
    assert labels.min() >= 0 and uv.min() > 0 and uv.max() < 1
    print(name, len(charts), "main density", k, "trim", s, "range", uv.min(), uv.max())
    # Check at final single precision.
    uv = uv.astype("f").astype(float)
    assert np.all(np.cross(uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]) > 0)
    i, j = overlap(uv * N)
    print("overlap", len(i))
    assert not len(i)
    np.savez(name + "_atlas.npz", v=m.vertices, f=m.faces, uv=uv, labels=labels)
