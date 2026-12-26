"""Layer the hero's fitted GLBs over a live SF3DTREE1 evolution pack without editing source files."""

import argparse
import json
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from hero_clearance import RIG_MM, fit
from hero_plate_fit import shape
from report_face_matrix import Mesh
from torso_fit import normals, step, unit

KIT = {
    "cuirass_plate_mail": "plate",
    "belt_knight3": "belt",
    "pauldron": "pauldron",
    "bracer": "cuff",
    "cuisse": "cuisse",
    "poleyn": "greave",
    "greave": "greave",
    "boot_3": "shoe",
    "helmet": "helmet",
}

ALT_KIT = {
    "character_hero_02": "plate",
    "belt_knight3": "belt",
    "character_hero_03": "pauldron",
    "character_hero_06": "cuff",
    "cuisse_leather": "cuisse",
    "character_hero_14": "greave",
    "character_hero_16": "shoe",
    "helmet_pack_02": "helmet",
}


def block(stream):
    return stream.read(struct.unpack("<I", stream.read(4))[0])


# //#GPT: Inner thigh vertices can cross x=0 as the legs thicken. Use the same
# continuous centreline in all five anchors, before moving the base vertices.
def leg_side(base):
    x, y = base[:, :2].T
    width = 0.005 + 0.039 * step(0.395, 0.437, y)
    return 2.0 * step(-width, width, x) - 1.0


# //#GPT: Preserve body, trousers and sleeves. Only hide regions backed by an equipped piece.
def underlayer(part, raw, q, rest, short_plate=False):
    layers = part["layers"]
    start = part["count"] * 20
    t = np.frombuffer(raw, "<i4", offset=start).reshape(-1, 3)
    flags = np.concatenate([np.full(n // 3, i) for i, n in layers])
    x, y, _z = q[t, 0, 0, :3].mean(axis=1).T
    x = abs(x)
    slot = part["slot"]
    if slot == "body":
        flags[(y > 0.88) | ((y > 0.837) & (x > 0.06))] |= 32
        # The steel vambrace is closed. Limit the skin cut to the interior
        # between its flared elbow and the hand in the common reference pose.
        flags[(x > 0.268) & (x < 0.353) & (y > 0.675)] = 9
        flags[(x >= 0.353) & (y > 0.675)] = 0
        part["fitted"] = True
    if slot == "shirt":
        part["fitted"] = True
        part["tint"] = [0.115, 0.123, 0.14]
        flags[(x > 0.272) & (x < 0.369) & (y > 0.675)] |= 8
        flags[(y > (0.605 if short_plate else 0.51)) & (y < 0.754) & (x < 0.094)] |= 2
    if slot == "pants":
        # Keep a continuous padded leg underneath open-backed knee cups.
        part["tint"] = [0.185, 0.235, 0.32]
        flags[(y > 0.113) & (y < 0.218)] |= 256
        side = leg_side(q[:, 0, 0])
        for k, r in enumerate(rest):
            px, py, pz = q[:, k, 0, :3].T
            centre = r[[3, 2, 1]]
            cx = np.interp(py, centre[:, 1], centre[:, 0]) * side
            cz = np.interp(py, centre[:, 1], centre[:, 2])
            leg = step(r[1, 1] + 0.016, r[1, 1] - 0.096, py)
            shin = step(r[2, 1] + 0.026, r[2, 1] - 0.060, py)
            # Weight the lining to the shin rather than the boot above the ankle.
            toe = step(0.12, 0.078, py)
            use = (py < r[2, 1] - 0.06) & (q[:, k, 2, 1] == np.where(px > 0, 2, 6))
            q[use, k, 3] = np.column_stack([toe * 0, 1 - toe, toe, toe * 0])[use]
            pz -= shin * 0.004 + leg * 0.009
            px -= side * (0.007 * leg)
            # //#GPT: Keep the volume of the knee behind the open cup. Blend
            # back to the original lining under the leather thigh straps.
            padding = 0
            if short_plate:
                padding = step(r[2, 1] + 0.092, r[2, 1] - 0.015, py)
                padding *= step(r[2, 1] - 0.070, r[2, 1] + 0.012, py)
            px += (cx - px) * leg * (0.27 - 0.22 * padding)
            pz += (cz - pz) * leg * (0.31 - 0.22 * padding)
            waist = step(r[0, 1] - 0.075, r[0, 1] - 0.018, py)
            px *= 1 - 0.15 * waist
            pz += (r[0, 2] - pz) * waist * 0.23
            if not short_plate:
                # The rear waistband rotates under the rigid belt in a lunge.
                pz += (
                    0.022 * step(-0.026, 0.028, py - r[0, 1]) * step(-0.016, -0.051, pz)
                )
            if short_plate:
                # The narrow rear return lies on the upper calf of the long-arm rig.
                narrow = step(0.101, 0.090, r[2, 0])
                u = (py - r[3, 1]) / (r[2, 1] - r[3, 1])
                calf = step(0.47, 0.62, u) * step(0.83, 0.69, u) * narrow
                px += (cx - px) * 0.12 * calf
                pz += (cz - pz) * 0.21 * calf
                # The leather cuisses wrap around the inner thigh, unlike the open steel shells.
                guard = step(r[2, 1] - 0.015, r[2, 1] + 0.040, py) * step(
                    r[1, 1] + 0.022, r[1, 1] - 0.068, py
                )
                px += (cx - px) * (0.17 * guard)
                pz += (cz - pz) * (0.22 * guard)
    part["layers"] = []
    out = bytearray(raw[:start])
    for key in np.unique(flags):
        faces = t[flags == key]
        part["layers"].append([int(key), int(faces.size)])
        out.extend(faces.tobytes())
    return bytes(out)


def albedo(g, primitive, tag, images):
    mat = g.doc["materials"][primitive["material"]]["pbrMetallicRoughness"]
    image_id = g.doc["textures"][mat["baseColorTexture"]["index"]]["source"]
    image = g.doc["images"][image_id]
    view = g.doc["bufferViews"][image["bufferView"]]
    pos = g.start + view.get("byteOffset", 0)
    name = (
        tag
        + "_"
        + str(image_id)
        + (".png" if image["mimeType"] == "image/png" else ".jpg")
    )
    images[name] = g.data[pos : pos + view["byteLength"]]
    return name


# //#GPT: Transplant onto existing skeleton anchors, including mirrored meshes in distinct GLB nodes.
def piece(g, p, item, rest, images, number, slot):
    attr = p["attributes"]
    v = g.array(attr["POSITION"]).astype(float)
    uv = g.array(attr["TEXCOORD_0"])
    n = g.array(attr["NORMAL"])
    tri = g.array(p["indices"]).reshape(-1, 3).astype("<i4")[:, ::-1]
    material = g.doc["materials"][p["material"]].get("name", "")
    mail = item == "cuirass_plate_mail" and material.endswith("_mail")
    ref = normals(v, tri)
    q = np.stack(
        [
            shape(v * 1000, joints * 1000, k, item, mail=mail)
            for k, joints in enumerate(rest)
        ],
        axis=1,
    )
    for k in range(5):
        if item == "cuirass_plate_mail" and material.endswith(("_strap", "_detail")):
            # Back straps ride just above the chain mail.
            q[:, k, 0, 2] += 0.010 * step(-0.044, -0.11, q[:, k, 0, 2])
        q[:, k, 1, :3] = unit(n + normals(q[:, k, 0, :3], tri) - ref)
    tex = albedo(g, p, item, images)
    leather = item in (
        "belt_knight3",
        "cuisse_leather",
        "character_hero_16",
    ) or material.endswith("_strap")
    part = {
        "slot": slot,
        "file": f"{item}_{number}.meshbin",
        "count": len(v),
        "fitted": True,
        "texture": tex,
        "tint": [0.74, 0.76, 0.8] if not leather else [1.0, 1.0, 1.0],
        "rough": 0.64 if leather else 0.48,
        "metal": 0.05 if leather else 0.32,
        "layers": [[0, int(tri.size)]],
    }
    blob = (
        (q[:, 0, 0, :3] * 1.885302).astype("<f4").tobytes()
        + uv.astype("<f4").tobytes()
        + tri.tobytes()
    )
    return part, blob, q


# //#GPT: A second pass over an already fitted lining would shrink it again.
def build(base, source, target, kit="plate", *, mm=RIG_MM, gaps=None):
    selected = {"plate": KIT, "alternate": ALT_KIT}[kit]
    chunks = []
    images = {}
    with base.open("rb") as f:
        if f.read(9) != b"SF3DTREE1":
            raise ValueError(base)
        meta = json.loads(block(f))
        if any(part.get("fitted") for part in meta["parts"]):
            raise ValueError("Use the original five-layer pack from live_pack.py")
        if not {"body", "shirt", "pants"}.issubset({p["slot"] for p in meta["parts"]}):
            raise ValueError("Missing hero body or lining")
        if len(meta["bones"]) != 55 or meta["bones"][13][0] != "mixamorig_LeftArm":
            raise ValueError("Expected the five-anchor Mixamo hero rig")
        raw_rest = block(f)
        rest = np.frombuffer(raw_rest, "<f4").reshape(5, 55, 3)
        data = np.frombuffer(block(f), "<f2").reshape(-1, 5, 4, 4)
        textures = {key: block(f) for key in meta["textures"]}
        for part in meta["parts"]:
            raw = block(f)
            if part["slot"] not in ("body", "shirt", "pants") or part[
                "file"
            ].startswith("belt"):
                continue
            i = part["offset"]
            q = data[i : i + part["count"]].astype("f")
            if part["texture"]:
                images[part["texture"]] = textures[part["texture"]]
            chunks.append((part, underlayer(part, raw, q, rest, kit == "alternate"), q))
    for item, slot in selected.items():
        folder = source
        if item == "cuisse_leather":
            folder = source.parents[1] / "man-young-no-segment-no-rig" / "armor"
        g = Mesh(folder / (item + ".glb"))
        for mesh in g.doc["meshes"]:
            for primitive in mesh["primitives"]:
                chunks.append(
                    piece(g, primitive, item, rest, images, len(chunks), slot)
                )
    # //#GPT: Solve after all primitives have been registered to the skeleton.
    meta["clearance"] = {"rig_mm": mm, "slots": fit(chunks, rest, mm, gaps)}
    meta["parts"] = []
    total = 0
    for part, _, q in chunks:
        part["offset"] = total
        meta["parts"].append(part)
        if not np.isfinite(q).all() or not np.allclose(
            q[:, :, 3].sum(2), 1, atol=0.003
        ):
            raise ValueError(part["file"])
        total += len(q)
    meta["rows"] = (total + 199) // 200
    meta["textures"] = sorted(images)
    if meta["rows"] > 1024 or len(images) > 32 or len(chunks) > 64:
        raise ValueError("Exceeded pack limits")
    with target.open("xb") as f:

        def write(buf):
            f.write(struct.pack("<I", len(buf)))
            f.write(buf)

        f.write(b"SF3DTREE1")
        write(json.dumps(meta, separators=(",", ":")).encode())
        write(raw_rest)
        f.write(struct.pack("<I", meta["rows"] * 32000))
        for _, _, q in chunks:
            f.write(q.astype("<f2").tobytes())
        f.write(bytes((meta["rows"] * 200 - total) * 160))
        for key in meta["textures"]:
            write(images[key])
        for _, raw, _ in chunks:
            write(raw)
    print("HERO_PLATE", target, len(chunks), total, len(images), target.stat().st_size)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument(
        "--source",
        type=Path,
        default=Path(__file__).resolve().parents[3]
        / "export/character/hero_goblin_undercloth/armor",
    )
    parser.add_argument("--kit", choices=("plate", "alternate"), default="plate")
    parser.add_argument("--rig-mm", type=float, default=RIG_MM)
    parser.add_argument(
        "--gaps", type=Path, help="JSON object of target millimetres by slot"
    )
    args = parser.parse_args()
    gaps = json.loads(args.gaps.read_text(encoding="utf-8")) if args.gaps else None
    build(args.base, args.source, args.target, args.kit, mm=args.rig_mm, gaps=gaps)
