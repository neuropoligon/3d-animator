"""Check the shape of the rigid shin shell against the same morph without correction."""

import argparse
from pathlib import Path

import numpy as np
from audit_thigh_plate import read_layers
from evolution_legs import pose_leg, settings
from weapon_surface import skin


# //#GPT: Use only the rigid shin portion. The articulated cap rotates separately.
def shell_edges(plate, triangles):
    # FP16 may round the first weight to 1 while leaving a small cup influence.
    rigid = np.all(
        np.isin(plate[:, :, 2, 0], [2, 6]) & (plate[:, :, 3, 0] == 1), axis=1
    )
    rigid &= np.all(plate[:, :, 3, 1:] == 0, axis=(1, 2))
    faces = triangles[rigid[triangles].all(axis=1)]
    edges = np.column_stack((faces.ravel(), np.roll(faces, 1, axis=1).ravel()))
    return np.unique(np.sort(edges, axis=1), axis=0)


def lengths(v, edges):
    return np.linalg.norm(v[edges[:, 0]] - v[edges[:, 1]], axis=1)


# //#GPT: Compare with identical joint matrices and shape weights, so growth
# of the hero is never counted as stretching the armour.
def errors(plate, edges, cfg, row, deform=pose_leg):
    args = row[38:].reshape(3, 55, 3, 4), int(row[0]), row[4:7]
    before = lengths(skin(plate, *args), edges)
    after = lengths(deform(plate, *args, *cfg, 2), edges)
    stable = before > 0.00055
    return np.max(abs(after - before)) * 1800, np.percentile(
        after[stable] / before[stable], [5, 95]
    )


def check(pack, trace):
    cfg = settings(pack)
    if not cfg:
        raise ValueError("Requires a fitted pack")
    _, (plate, faces) = read_layers(pack, "greave")
    edges = shell_edges(plate, faces)
    rows = np.fromfile(trace, "<f4").reshape(-1, 2018)
    if len(rows) != 480 or not len(edges):
        raise ValueError("Empty shell or invalid trace")
    peak = 0.0
    for branch in [0, 1]:
        run = rows[(rows[:, 0] == branch) & (rows[:, 1] == 2)]
        if len(run) != 36:
            raise ValueError("Expected 36 running frames per branch")
        for row in run:
            delta, ratios = errors(plate, edges, cfg, row)
            if not np.isfinite(delta):
                raise ValueError("Non-finite shape")
            peak = max(peak, delta)
            if int(row[2]) in (8, 9, 10):
                print(
                    "SHIN", branch, int(row[2]) + 1, "p05/p95", ratios, "max_mm", delta
                )
    print("SHIN_EDGES", len(edges), "frames", 72, "max_mm", peak)
    return peak > 0.001


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path)
    parser.add_argument("trace", type=Path)
    args = parser.parse_args()
    raise SystemExit(int(check(args.pack, args.trace)))
