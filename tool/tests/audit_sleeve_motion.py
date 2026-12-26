"""Compare moving shirt panels with the back of the cuirass on full-kit Godot poses."""

import argparse
import json
import struct
from pathlib import Path

import numpy as np
from evolution_sleeve import adjust, smooth
from weapon_surface import bounds, hits, layout, skin


# //#GPT: Only inspect the fitted shirt and torso. Ignore belt, buckles and rolled edging.
def load_panel(path):
    def size():
        return struct.unpack("<I", stream.read(4))[0]

    with path.open("rb") as stream:
        if stream.read(9) != b"SF3DTREE1":
            raise ValueError("Expected an SF3DTREE1 pack")
        meta = json.loads(stream.read(size()))
        rest = np.frombuffer(stream.read(size()), "<f4").reshape(5, 55, 3)
        length = size()
        raw = np.memmap(
            path,
            dtype="<f2",
            mode="r",
            offset=stream.tell(),
            shape=(length // 160, 5, 4, 4),
        )
        stream.seek(length, 1)
        for _ in meta["textures"]:
            stream.seek(size(), 1)
        meshes = {}
        for part in meta["parts"]:
            length = size()
            n, slot = part["count"], part["slot"]
            if slot not in ("plate", "shirt") or n <= meshes.get(slot, (0,))[0]:
                stream.seek(length, 1)
                continue
            start = part["offset"]
            q = raw[start : start + n].astype("f")
            adjust(slot, q, rest)
            triangles = np.frombuffer(
                stream.read(length), "<i4", offset=20 * n
            ).reshape(-1, 3)
            if slot == "shirt":
                show = np.concatenate(
                    [
                        np.full(count // 3, (flag & 29) == 0)
                        for flag, count in part["layers"]
                    ]
                )
                triangles = triangles[show]
                c = np.where(q[:, :, 0, 3] == -2, -1 - q[:, :, 1, 3], 0)
                p = q[:, :, 0]
                p[:, :, 2] += (-0.02652 - p[:, :, 2]) * c
                p[:, :, 1] += (
                    (
                        (1.43 + np.array([0, 0.03, 0.07, 0, 0.03])) / 1.885302
                        - p[:, :, 1]
                    )
                    * c
                    * 0.34
                )
            meshes[slot] = n, q, triangles
    return rest, meshes["shirt"][1:], meshes["plate"][1:]


# //#GPT: Match sleeve_slack in evolution_body.gdshader, after plated compression.
def allowance(q, rest):
    p = q[:, :, 0]
    x, y, z = p[:, :, :3].transpose(2, 0, 1)
    dx = abs(x) - rest[:, 13, 0]
    dy = y - rest[:, 13, 1]
    dz = z - rest[:, 13, 2]
    zone = (
        smooth(-0.075, -0.043, dx)
        * smooth(0.007, -0.021, dx)
        * smooth(-0.082, -0.040, dy)
        * smooth(0.014, -0.012, dy)
        * smooth(-0.021, -0.044, dz)
    )
    zone *= (
        (p[:, :, 3] == -2)
        & (q[:, :, 2, 0] == 10)
        & ((q[:, :, 2, 2] == 12) | (q[:, :, 2, 2] == 36))
    )
    return zone * np.clip((-1 - q[:, :, 1, 3]) * 0.088, 0, 0.009)


# //#GPT: The pose matrix at joint 10 transports the cloth with the chest alone.
# Subtract that motion before applying the correction to each anchor.
def offset(shirt, amount, pose, branch, weights):
    result = np.zeros((len(shirt), 3))
    basis = np.eye(3, dtype="f")
    totals = shirt[:, :, 3].sum(axis=2)
    for i, w in enumerate(weights):
        if w == 0:
            continue
        k = 0 if i == 0 else branch * 2 + i
        forward = pose[i, 10, :, 2]
        reference = shirt[:, k, 0, :3] @ pose[i, 10, :, :3].T + pose[i, 10, :, 3]
        current = skin(shirt, pose, branch, basis[i])
        travel = (current - reference * totals[:, k, None]) @ forward
        result -= forward * (amount[:, k] * smooth(0.003, 0.014, travel) * w)[:, None]
    return result


def surface(q, triangles):
    ids, faces = np.unique(triangles, return_inverse=True)
    return q[ids], faces.reshape(-1, 3)


# //#GPT: Compare triangle IDs rather than subtracting counts. A cleared crossing
# must never cancel out a new crossing somewhere else on the same frame.
def check(pack, traces):
    rest, (shirt, t), (shell, g) = load_panel(pack)
    rate = allowance(shirt, rest)
    cloth, f = surface(shirt, t[(rate[t] > 0).any(axis=(1, 2))])
    if not len(f):
        raise ValueError("No shoulder panels in pack")
    amount = allowance(cloth, rest)
    p = shell[g, 0, 0, :3]
    x, y, z = p.transpose(1, 0, 2)
    normal = np.cross(z - x, y - x)
    # Back-facing outside leather only. Contacts with the inner lining are expected.
    outside = (
        (normal[:, 2] < -0.10 * np.linalg.norm(normal, axis=1))
        & (p[:, :, 2].mean(1) < -0.038)
        & (p[:, :, 1].mean(1) > 0.61)
    )
    armour, g = surface(shell, g[outside])
    if not len(g):
        raise ValueError("No outer back surface")
    tree, order = layout(armour[g, 0, 0, :3])
    g = g[order]
    failed = False
    for path in traces:
        rows = np.fromfile(path, "<f4").reshape(-1, 2018)
        if len(rows) != 480 or not np.isfinite(rows).all() or set(rows[:, 0]) != {0, 1}:
            raise ValueError(f"Incomplete trace {path}")
        extra = []
        peaks = []
        existing = []
        changed_hits = []
        for frame, row in enumerate(rows):
            args = row[38:].reshape(3, 55, 3, 4), int(row[0]), row[4:7]
            tris = skin(armour, *args)[g]
            boxes = bounds(tree, tris)
            v = skin(cloth, *args)
            change = offset(cloth, amount, *args)
            peaks.append(np.linalg.norm(change, axis=1).max())
            old = hits(v, f, tree, boxes, tris)[:, 0]
            new = hits(v + change, f, tree, boxes, tris)[:, 0]
            if len(old):
                existing.append(frame)
            if len(new):
                touched = np.any(
                    np.linalg.norm(change[f[new.astype(int)]], axis=2) > 1e-8, axis=1
                )
                if touched.any():
                    changed_hits.append(frame)
            if np.setdiff1d(new, old).size:
                extra.append(frame)
        print(
            path.stem,
            "frames",
            len(rows),
            "prior frames",
            len(existing),
            "contact frames on moved triangles",
            len(changed_hits),
            "new frames",
            len(extra),
            extra[:8],
            "max shift",
            round(max(peaks), 6),
            flush=True,
        )
        failed |= bool(extra) or max(peaks) == 0
    return failed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path)
    parser.add_argument("traces", nargs="+", type=Path)
    args = parser.parse_args()
    raise SystemExit(int(check(args.pack, args.traces)))
