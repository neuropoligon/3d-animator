"""Audit the trousers against all thigh guards on SF3D full-kit Godot traces."""

import argparse
import json
import struct
from pathlib import Path

import numpy as np
from evolution_legs import pose_leg, settings
from evolution_sleeve import fit_seat
from weapon_surface import bounds, hits, layout, skin


# //#GPT: Both single-mesh paired guards and separate left/right GLBs are supported.
def read_layers(pack, slot_name="cuisse", *, continuous=False):
    def size():
        return struct.unpack("<I", stream.read(4))[0]

    groups = {"pants": [], slot_name: []}
    with pack.open("rb") as stream:
        if stream.read(9) != b"SF3DTREE1":
            raise ValueError("Not a live evolution pack")
        meta = json.loads(stream.read(size()))
        stream.seek(size(), 1)
        length = size()
        data = np.memmap(
            pack,
            dtype="<f2",
            mode="r",
            offset=stream.tell(),
            shape=(length // 160, 5, 4, 4),
        )
        stream.seek(length, 1)
        for _ in meta["textures"]:
            stream.seek(size(), 1)
        for part in meta["parts"]:
            length = size()
            slot = part["slot"]
            if slot not in groups:
                stream.seek(length, 1)
                continue
            raw = stream.read(length)
            indices = np.frombuffer(raw, "<i4", offset=20 * part["count"]).reshape(
                -1, 3
            )
            visible = np.concatenate(
                [
                    np.full(
                        n // 3,
                        flag == 0 or (continuous and slot == "pants" and flag == 256),
                    )
                    for flag, n in part["layers"]
                ]
            )
            groups[slot].append(indices[visible] + part["offset"])

    def layer(slot):
        if not groups[slot]:
            raise ValueError("Missing " + slot)
        t = np.vstack(groups[slot])
        ids, f = np.unique(t, return_inverse=True)
        return data[ids].astype("f"), f.reshape(-1, 3)

    return layer("pants"), layer(slot_name)


# //#GPT: Test every visible trouser triangle, including the rear of the thigh.
# The same pose rows can occur in different weapon clips. Only cache identical leg matrices.
# //#GPT: Include shin armour as a distinct check, especially at full knee flexion.
def audit(pack, traces, slot_name="cuisse", static=False, report=None):
    cfg = None if static else settings(pack)
    kind = 1 if slot_name == "cuisse" else 2
    samples = []
    (cloth, faces), (plate, guards) = read_layers(pack, slot_name, continuous=bool(cfg))
    fit_seat(cloth)
    if not len(faces) or not len(guards):
        raise ValueError("Empty mesh")
    tree, order = layout(plate[guards, 0, 0, :3])
    guards = guards[order]
    joints = np.unique(np.r_[cloth[:, :, 2].ravel(), plate[:, :, 2].ravel()]).astype(
        int
    )
    if cfg:
        joints = np.union1d(joints, [0, 1, 2, 3, 5, 6, 7])
    cache = {}
    failed = False
    for path in traces:
        rows = np.fromfile(path, "<f4").reshape(-1, 2018)
        if (
            rows.shape[0] != 480
            or not np.isfinite(rows).all()
            or set(rows[:, 0]) != {0, 1}
        ):
            raise ValueError("Invalid trace " + str(path))
        counts = []
        for row in rows:
            mat = row[38:].reshape(3, 55, 3, 4)
            args = mat, int(row[0]), row[4:7]
            key = (args[1], args[2].tobytes(), mat[:, joints].tobytes())
            if key not in cache:
                if cfg:
                    tris = pose_leg(plate, *args, *cfg, kind)[guards]
                    lining = pose_leg(cloth, *args, *cfg, 4)
                else:
                    tris = skin(plate, *args)[guards]
                    lining = skin(cloth, *args)
                crossings = hits(lining, faces, tree, bounds(tree, tris), tris)
                cache[key] = len(crossings)
            counts.append(cache[key])
            if report:
                samples.append(
                    f"{path.stem},{int(row[0])},{int(row[1])},{int(row[2]) + 1},{row[3]:.5f},{cache[key]}"
                )
        errors = np.flatnonzero(counts)
        print(
            path.stem,
            "frames",
            len(rows),
            "crossed",
            len(errors),
            "peak",
            max(counts),
            "attack45",
            [counts[i] for i in [131, 371]],
            "first",
            errors[:10].tolist(),
            flush=True,
        )
        failed |= bool(len(errors))
    if report:
        report.write_text(
            "weapon,branch,phase,frame,morph,crossings\n" + "\n".join(samples) + "\n",
            encoding="utf-8",
        )
    return failed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path)
    parser.add_argument("traces", nargs="+", type=Path)
    parser.add_argument("--slot", choices=("cuisse", "greave"), default="cuisse")
    parser.add_argument(
        "--static",
        action="store_true",
        help="Disable angle correction for the baseline",
    )
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    raise SystemExit(
        int(audit(args.pack, args.traces, args.slot, args.static, args.report))
    )
