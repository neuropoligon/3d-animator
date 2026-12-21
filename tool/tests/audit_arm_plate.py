"""Check both bracers, hands and distal arms against a moving breastplate on a full-kit trace."""

import argparse
from pathlib import Path

import numpy as np
from audit_weapon_arms import ZONES, load_arms
from weapon_surface import bounds, hits, layout, skin


# //#GPT: Check both branches through recovery, including attack frame 54.
# The upper sleeve intentionally overlaps the plate. Test the elbow and below.
def contact(pack, folder, names):
    shapes, triangles, labels = load_arms(pack, include_plate=True)
    zone = labels // 2
    distal = abs(shapes[triangles, 0, 0, 0].mean(1)) > 0.226
    arm = (zone < len(ZONES)) & (distal | (zone == 1) | (zone == 3))
    vertices, faces = np.unique(triangles[arm], return_inverse=True)
    faces = faces.reshape(-1, 3)
    arms = shapes[vertices]
    vertices, plate = np.unique(triangles[zone == len(ZONES)], return_inverse=True)
    plate = plate.reshape(-1, 3)
    if not len(plate):
        raise ValueError("Missing chest armour")
    armour = shapes[vertices]
    tree, order = layout(armour[plate, 0, 0, :3])
    plate = plate[order]
    failed = []
    for name in names:
        rows = np.fromfile(folder / (name + ".poses"), "<f4").reshape(-1, 2018)
        if rows.shape[0] != 480 or not np.isfinite(rows).all():
            raise ValueError(f"Incomplete trace {name}")
        counts = []
        for row in rows:
            pose = row[38:].reshape(3, 55, 3, 4), int(row[0]), row[4:7]
            tris = skin(armour, *pose)[plate]
            h = hits(skin(arms, *pose), faces, tree, bounds(tree, tris), tris)
            indices = h[:, 0].astype(int)
            counts.append(np.bincount(zone[arm][indices], minlength=len(ZONES)))
        result = np.array(counts)
        np.savetxt(
            folder / (name + "_plate.csv"),
            result,
            delimiter=",",
            fmt="%i",
            header=",".join(ZONES),
            comments="",
        )
        if result.any():
            failed.append(name)
        print(
            name,
            "arm cuff sleeve hand",
            (result > 0).sum(0),
            "peak",
            result.max(0),
            "run 25",
            result[[75, 315]].tolist(),
            "attack 54",
            result[(rows[:, 1] == 3) & (rows[:, 2] == 53)].tolist(),
            flush=True,
        )
    return failed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("names", nargs="+")
    parser.add_argument("--require-clear", action="store_true", help="Fail if any frame intersects")
    args = parser.parse_args()
    failures = contact(args.pack, args.folder, args.names)
    if args.require_clear and failures:
        raise SystemExit("Arm / plate crossings: " + ", ".join(failures))
