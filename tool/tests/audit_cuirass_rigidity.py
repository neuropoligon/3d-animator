"""Check breastplate rigidity on the hero evolution traces."""

import argparse
import json
import struct
from pathlib import Path

import numpy as np
from weapon_surface import skin


# //#GPT: Use matching points on the same piece throughout each branch, ignoring
# mail and straps. Compare distances with the same morph in the neutral pose.
def load_plate(path):
    with path.open("rb") as f:

        def block():
            return f.read(struct.unpack("<I", f.read(4))[0])

        if f.read(9) != b"SF3DTREE1":
            raise ValueError(path)
        meta = json.loads(block())
        block()
        data = np.frombuffer(block(), "<f2").reshape(-1, 5, 4, 4)
        piece = next(
            p for p in meta["parts"] if p["slot"] == "plate" and p.get("fitted")
        )
        start = piece["offset"]
        entire = data[start : start + piece["count"]].astype("f")
    order = np.argsort(entire[:, 0, 0, 1])
    return entire[np.r_[order[:512:8], order[:-513:-8]]], meta["clearance"]["rig_mm"]


def spans(x):
    return np.linalg.norm(x[:64, None, :] - x[None, 64:, :], axis=2)


# //#GPT: A constant torso rotation must preserve top-to-bottom distances.
def check(pack, trace):
    points, scale = load_plate(pack)
    rows = np.fromfile(trace, "<f4").reshape(-1, 2018)
    if len(rows) != 480 or not np.isfinite(rows).all():
        raise ValueError(trace)
    identity = np.tile(np.eye(4)[:3], (3, 55, 1, 1))
    errors = []
    for row in rows:
        args = int(row[0]), row[4:7]
        neutral = skin(points, identity, *args)
        posed = skin(points, row[38:].reshape(3, 55, 3, 4), *args)
        errors.append(np.max(np.abs(spans(posed) - spans(neutral))) * scale)
    delta = np.array(errors)
    fixed = (rows[:, 3] == 1) & (rows[:, 1] == 3)
    print(
        pack.stem,
        trace.stem,
        "max_mm",
        round(float(delta.max()), 4),
        "full_attack_mm",
        round(float(delta[fixed].max()), 4),
        "frame25_mm",
        delta[[111, 351]].round(4),
    )
    return not np.isfinite(delta).all() or delta[fixed].max() > 0.01


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("packs", nargs="+", type=Path)
    args = parser.parse_args()
    failures = [check(pack, args.trace) for pack in args.packs]
    raise SystemExit(any(failures))
