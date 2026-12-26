"""Sample radial clearances in the moving joint frames from real Godot traces."""

import argparse
import csv
import json
import struct
import sys
from pathlib import Path

import numpy as np
from evolution_legs import pose_leg, settings
from weapon_surface import skin

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "godot" / "anchor_build"))
from hero_clearance import RIG_MM, RULES, frame, geometry, lining, section, sides


def read(path):
    with path.open("rb") as stream:

        def block():
            return stream.read(struct.unpack("<I", stream.read(4))[0])

        if stream.read(9) != b"SF3DTREE1":
            raise ValueError(path)
        meta = json.loads(block())
        rest = np.frombuffer(block(), "<f4").reshape(5, 55, 3)
        data = np.frombuffer(block(), "<f2").reshape(-1, 5, 4, 4).astype("f")
        for _ in meta["textures"]:
            block()
        groups = {}
        for p in meta["parts"]:
            start = p["offset"]
            groups.setdefault(p["slot"], []).append(
                (p, block(), data[start : start + p["count"]])
            )
    meshes = {}
    for slot, parts in groups.items():
        v, t = geometry(parts)
        if slot in ("body", "shirt", "pants"):
            v = lining(slot, v, rest)
        meshes[slot] = v, t
    return rest, meshes, meta.get("clearance", {}).get("rig_mm", RIG_MM)


# //#GPT: Recover a common cross-section axis from the blended joints. Select
# limbs in the reference pose, so crossed arms never exchange their surfaces.
def sample(rest, meshes, mm, row, cfg=None):
    b = int(row[0])
    w = row[4:7]
    mat = row[38:].reshape(3, 55, 3, 4)
    refs = rest[[0, 1 + 2 * b, 2 + 2 * b]]
    r = np.einsum("i,ijk->jk", w, refs) * mm
    pos = np.einsum("i,ijkl,ijl->jk", w, mat[:, :, :, :3], refs) + np.einsum(
        "i,ijk->jk", w, mat[:, :, :, 3]
    )
    # //#GPT: Use the same corrected pose for radial distances and triangle tests.
    posed = {}
    kinds = {"pants": 4, "greave": 2, "cuisse": 1}
    for key, (v, _) in meshes.items():
        if cfg and key in kinds:
            posed[key] = pose_leg(v, mat, b, w, *cfg, kinds[key]) * mm
        else:
            posed[key] = skin(v, mat, b, w) * mm
    for slot, (_, _, src) in RULES.items():
        gaps = []
        for sign in sides(slot):
            _, _, joint = frame(slot, r, sign)
            transform = np.einsum("i,ijk->jk", w, mat[:, joint, :, :3])
            u, _, vh = np.linalg.svd(transform)
            rot = u @ vh

            def local(name, slot=slot, sign=sign, joint=joint, rot=rot):
                v, t = meshes[name]
                p = v[:, 0, 0, :3]
                select = sign * p[:, 0] >= 0
                if name in ("body", "shirt"):
                    if slot == "helmet":
                        select &= p[:, 1] > 0.77
                    elif slot == "shoe":
                        select &= p[:, 1] < 0.21
                    elif slot in ("cuff", "pauldron"):
                        select &= (p[:, 1] > 0.62) & (
                            abs(p[:, 0]) > (0.19 if slot == "cuff" else 0.042)
                        )
                    else:
                        select &= abs(p[:, 0]) < 0.17
                ids = np.flatnonzero(select)
                index = np.full(len(p), -1)
                index[ids] = np.arange(len(ids))
                tri = index[t[select[t].all(1)]]
                return (posed[name][ids] - mm * pos[joint]) @ rot + r[joint], tri

            result = section(slot, r, sign, *local(slot), *local(src), pitch=16.0)
            if result is None:
                raise ValueError((slot, sign))
            gap = result[1]
            gaps.extend(gap[np.isfinite(gap)])
        if not gaps:
            raise ValueError(f"No valid section in {slot}")
        yield slot, len(gaps), *np.round(np.percentile(gaps, [10, 50, 90]), 2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--static", action="store_true", help="Ignore angle correction")
    args = parser.parse_args()
    model = read(args.pack)
    cfg = None if args.static else settings(args.pack)
    with args.output.open("x", encoding="utf-8", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(
            [
                "weapon",
                "branch",
                "phase",
                "frame",
                "morph",
                "slot",
                "rays",
                "p10_mm",
                "median_mm",
                "p90_mm",
            ]
        )
        traces = sorted(args.folder.glob("*.poses"))
        if not traces:
            raise ValueError("No motion traces")
        for path in traces:
            rows = np.fromfile(path, "<f4").reshape(-1, 2018)
            if len(rows) != 480 or not np.isfinite(rows).all():
                raise ValueError(path)
            for b in range(2):
                for i in [
                    0,
                    32,
                    50,
                    60,
                    69,
                    75,
                    86,
                    98,
                    111,
                    131,
                    140,
                    151,
                    192,
                    218,
                    239,
                ]:
                    row = rows[240 * b + i]
                    if int(row[0]) != b:
                        raise ValueError("Wrong branch")
                    for result in sample(*model, row, cfg):
                        writer.writerow(
                            [
                                path.stem,
                                b,
                                int(row[1]),
                                int(row[2]) + 1,
                                round(float(row[3]), 4),
                                *result,
                            ]
                        )
            print("ARMOR_POSES", path.stem, flush=True)


if __name__ == "__main__":
    main()
