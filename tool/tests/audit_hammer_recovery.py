"""Regression check for the war hammer, normal attack recovery, both SF3DTREE1 branches."""

import argparse
import json
from pathlib import Path

import numpy as np
from audit_weapon_arms import block
from evolution_sleeve import fit_seat
from weapon_surface import skin


# //#GPT: Use actual mesh edges near the centre seam, excluding the hem and waistband.
def seam(path):
    with path.open("rb") as f:
        assert f.read(9) == b"SF3DTREE1"
        meta = json.loads(block(f))
        block(f)  # bind joints
        data = np.frombuffer(block(f), "<f2").reshape(-1, 5, 4, 4).astype("f")
        for _ in meta["textures"]:
            block(f)
        groups = []
        for part in meta["parts"]:
            raw = block(f)
            if part["slot"] != "pants":
                continue
            t = (
                np.frombuffer(raw, "<i4", offset=20 * part["count"]).reshape(-1, 3)
                + part["offset"]
            )
            x, y, _ = data[t, 0, 0, :3].mean(axis=1).T
            groups.append(t[(abs(x) < 0.05) & (y > 0.38) & (y < 0.535)])
    ids, inv = np.unique(np.concatenate(groups), return_inverse=True)
    t = inv.reshape(-1, 3)
    edges = np.vstack([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    return data[ids], edges.T


# //#GPT: Compare deformed lengths to each branch's own bind pose, not to the starting goblin.
def stretch(shapes, edges, frame):
    a, b = edges
    pose = frame[38:].reshape(3, 55, 3, 4)
    branch = int(frame[0])
    rest = shapes[:, 2 + branch * 2, 0, :3]
    moved = skin(shapes, pose, branch, frame[4:7])
    length = np.linalg.norm(rest[a] - rest[b], axis=1)
    valid = length > 1e-5
    return (np.linalg.norm(moved[a] - moved[b], axis=1)[valid] / length[valid]).max()


# //#GPT: The wrist and elbow have settled by frame 44. Check all remaining frames.
def check(pack, folder):
    base, edges = seam(pack)
    fixed = base.copy()
    fit_seat(fixed)
    rows = np.fromfile(folder / "war_hammer.poses", "<f4").reshape(480, 2018)
    for branch in range(2):
        window = rows[(rows[:, 0] == branch) & (rows[:, 1] == 3) & (rows[:, 2] >= 43)]
        assert np.array_equal(window[:, 2], np.arange(43, 54)) and np.all(
            window[:, 6] == 1
        )
        pose = window[:, 38:].reshape(-1, 3, 55, 3, 4)[:, 2]
        for joint in (14, 38):
            rotation = pose[:, joint, :, :3].astype(float)
            cos = (np.trace(rotation @ rotation[0].T, axis1=1, axis2=2) - 1) / 2
            drift = np.degrees(np.arccos(cos.clip(-1, 1))).max()
            print(f"branch={branch} forearm={joint} max_turn_deg={drift:.3f}")
            assert drift < 2.0
        raw = stretch(base, edges, window[-1])
        current = stretch(fixed, edges, window[-1])
        print(f"branch={branch} seam_raw={raw:.2f} seam_fixed={current:.2f}")
        assert current < 3.0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    check(args.pack, args.folder)
