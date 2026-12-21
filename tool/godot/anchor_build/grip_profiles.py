"""Fit two cylindrical grips per hand for the five normalized SF3D anchors.
Run with clone2_torso as the source directory and a new .gd path as destination.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from live_pack import Mesh
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation as R
from scipy.spatial.transform import Slerp

RADII_MM = (14, 22, 38, 52)
NAMES = ["04_clean", "06_half", "06_end", "03_half", "03_end"]


# //#GPT: sample the reference Grip clip in the common bind-pose frame used by EvolutionPose.
class Rig:
    def __init__(self, path):
        g = Mesh(path)
        attrs = g.doc["meshes"][-1]["primitives"][0]["attributes"]
        self.v = g.array(attrs["POSITION"]).astype(float) * 1000
        self.j = g.array(attrs["JOINTS_0"]).astype(int)
        self.w = g.array(attrs["WEIGHTS_0"]).astype(float)
        sk = g.doc["skins"][0]
        nodes = g.doc["nodes"]
        if len(sk["joints"]) != 55 or not all(
            nodes[sk["joints"][h]]["name"].endswith(name)
            for h, name in [(15, "LeftHand"), (39, "RightHand")]
        ):
            raise ValueError(f"Unexpected rig {path}")
        s = g.doc["accessors"][sk["inverseBindMatrices"]]
        ofs = (
            g.start
            + g.doc["bufferViews"][s["bufferView"]].get("byteOffset", 0)
            + s.get("byteOffset", 0)
        )
        B = np.linalg.inv(
            np.frombuffer(g.data, "<f4", count=55 * 16, offset=ofs)
            .astype(float)
            .reshape(-1, 4, 4)
            .transpose(0, 2, 1)
        )
        self.center = B[:, :3, 3] * 1000
        self.basis = R.from_matrix(
            B[:, :3, :3] / np.linalg.norm(B[:, :3, :3], axis=1)[:, None, :]
        ).as_matrix()
        self.rest = R.from_quat(
            [nodes[i].get("rotation", [0, 0, 0, 1]) for i in sk["joints"]]
        ).as_matrix()
        self.parent = np.array(
            [
                next(
                    (
                        k
                        for k, l in enumerate(sk["joints"])
                        if id in nodes[l].get("children", [])
                    ),
                    -1,
                )
                for id in sk["joints"]
            ]
        )
        self.parentR = self.basis @ self.rest.transpose(0, 2, 1)
        self.tracks = {}
        for c in g.doc["animations"]:
            if c["name"] != "Grip":
                continue
            tracks = {}
            for ch in c["channels"]:
                if ch["target"]["path"] != "rotation":
                    continue
                ix = sk["joints"].index(ch["target"]["node"])
                s = c["samplers"][ch["sampler"]]
                key = g.array(s["input"]).ravel().astype(float)
                q = g.array(s["output"]).astype(float)
                tracks[ix] = (key, Slerp(key, R.from_quat(q)), s)
            self.tracks[c["name"]] = tracks

    def sample(self, clip, phase):
        raw = np.broadcast_to(np.eye(3), (len(phase), 55, 3, 3)).copy()
        for i, (times, interp, _) in self.tracks[clip].items():
            raw[:, i] = (
                self.parentR[i]
                @ interp(phase * times[-1]).as_matrix()
                @ self.basis[i].T
            )
        return raw

    # //#GPT: parent-relative changes expressed in a common bind-pose coordinate frame.
    def skin(self, raw, ids, vertices):
        L = len(raw)
        world = np.broadcast_to(np.eye(3), (L, 55, 3, 3)).copy()
        shift = np.zeros((L, 55, 3))
        for i in ids:
            pi = self.parent[i]
            world[:, i] = world[:, pi] @ raw[:, i]
            shift[:, i] = shift[:, pi] + (world[:, pi] - world[:, i]) @ self.center[i]
        return self.apply(world, shift, vertices)

    def apply(self, world, shift, vertices):
        acc = np.zeros((len(world), len(vertices), 3))
        for k in range(4):
            weights = self.w[vertices, k]
            use = weights > 0
            if not use.any():
                continue
            jj = self.j[vertices[use], k]
            acc[:, use] += (
                np.einsum("qnij,nj->qni", world[:, jj], self.v[vertices[use]])
                + shift[:, jj]
            ) * weights[use, None]
        return acc


def flex(ref, side, x):
    a = ref.copy()
    a[:12] *= np.repeat(x[2:6], 3)[:, None]
    a[12:] += x[6:].reshape(3, 3) * [1, side, side]
    return R.from_rotvec(a, degrees=True)


# //#GPT: sample the previously validated Grip shape; adjust finger flexion and thumb opposition to the actual section.
def solve(r, h, rad):
    side = 1 if h == 15 else -1
    ids = np.where((r.j[:, 0] >= h) & (r.j[:, 0] <= h + 15))[0]
    grp = (r.j[ids, 0] - h + 2) // 3
    masks = [np.flatnonzero(grp == k) for k in range(6)]
    q = r.sample("Grip", np.array([0.5]))
    ref = R.from_matrix(q[0, h + 1 : h + 16]).as_rotvec(degrees=True)

    def state(x):
        rot = flex(ref, side, x)
        q[0, h + 1 : h + 16] = rot.as_matrix()
        p = (r.skin(q, range(h + 1, h + 16), ids)[0] - r.center[h]) * [side, 1, 1]
        dist = np.linalg.norm(p[:, :2] - x[:2], axis=1) - rad
        return rot, np.array([dist[m].min() for m in masks])

    t = (rad - 22) / 16
    guess = np.r_[
        118 + t * 4,
        -57 - 18 * t,
        np.repeat(0.99 - 0.24 * t, 4),
        0,
        0,
        -12 * t,
        0,
        0,
        -6 * t,
        0,
        0,
        0,
    ]

    def cost(x):
        _, err = state(x)
        return np.r_[
            err.clip(max=0) * 3,
            err.clip(min=0) * [0.24, 1, 1, 1, 1, 1],
            (x - guess) * np.r_[0.07, 0.1, np.repeat(10, 4), np.repeat(0.07, 9)],
        ]

    sol = least_squares(cost, guess, max_nfev=32, diff_step=0.0001)
    rot, err = state(sol.x)
    print(h, rad, sol.x[:2].round(1), err.round(1), flush=True)
    return [
        *[
            round(float(x), 7)
            for x in [sol.x[0] * side / 1885.302, sol.x[1] / 1885.302, 0.012]
        ],
        *rot.as_quat().round(7).ravel().tolist(),
    ]


# //#GPT: three-finger hook around the V-shaped string at full draw. Free thumb and little finger.
def hook(r):
    h = 39
    ids = np.where((r.j[:, 0] >= h) & (r.j[:, 0] <= h + 15))[0]
    grp = (r.j[ids, 0] - h + 2) // 3
    masks = [np.flatnonzero(grp == k) for k in range(6)]
    q = r.sample("Grip", np.array([0.5]))
    ref = R.from_matrix(q[0, h + 1 : h + 16]).as_rotvec(degrees=True)
    ref[12:] *= 0.57
    guess = np.r_[
        162.0,
        -53.0,
        22.0,
        77.0,
        50.0,
        26.0,
        76.0,
        55.0,
        44.0,
        45.0,
        33.0,
        20.0,
        73.0,
        52.0,
    ]
    rays = np.array([[-0.59, -0.16, 1.0], [-0.71, -0.19, -1.0]])
    rays /= np.linalg.norm(rays, axis=1)[:, None]

    def state(x):
        ref[:12, 2] = x[2:]
        rot = R.from_rotvec(ref, degrees=True)
        q[0, h + 1 : h + 16] = rot.as_matrix()
        grip = np.array([-x[0], x[1], 57.0])
        p = r.skin(q, range(h + 1, h + 16), ids)[0] - r.center[h] - grip
        depths = np.maximum(0.0, p @ rays.T).max(axis=1)
        dist = np.sqrt(np.maximum(0.0, np.sum(p * p, axis=1) - depths**2)) - 3.1
        return rot, grip, np.array([dist[m].min() for m in masks])

    def cost(x):
        err = state(x)[2]
        return np.r_[err.clip(max=0) * 3, err[[1, 2, 4]], (x - guess) * 0.14]

    sol = least_squares(cost, guess, max_nfev=40, diff_step=0.0001)
    rot, grip, err = state(sol.x)
    print("Hook", grip.round(1), err.round(1), flush=True)
    return (grip / 1885.302).round(7).tolist() + rot.as_quat().round(7).ravel().tolist()


def build(source, dest):
    rows = []
    hooks = []
    for name in NAMES:
        rig = Rig(source / (name + ".glb"))
        print(name)
        hooks.append(hook(rig))
        for wrist in (15, 39):
            for radius in RADII_MM:
                rows.append(solve(rig, wrist, radius))
    if not np.isfinite(rows + hooks).all():
        raise ValueError("Non-finite hand calibration")
    header = (
        "extends RefCounted\n## Generated by SF3D, five anchors x left/right x radius. Socket XYZ then 15 local XYZW rotations.\n"
        f"const RADII_MM := {json.dumps(RADII_MM)}\nconst DATA := [\n"
    )
    with dest.open("x", encoding="utf-8", newline="\n") as f:
        f.write(header)
        for row in rows:
            f.write("\t" + json.dumps(row, separators=(",", ":")) + ",\n")
        f.write("]\nconst HOOK := [\n")
        for row in hooks:
            f.write("\t" + json.dumps(row, separators=(",", ":")) + ",\n")
        f.write("]\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    build(args.source, args.dest)
