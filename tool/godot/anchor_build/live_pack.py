"""Build the opt-in game visual. Only mesh, material and rest data, no baked actions."""

import argparse
import json
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from report_face_matrix import Mesh
from torso_fit import fit_torso


# //#GPT: bind game-joint names to the five normalized skin rest poses in stable order.
def joints(source):
    meta = []
    rests = []
    for name in ["04_clean", "06_half", "06_end", "03_half", "03_end"]:
        mesh = Mesh(source / (name + ".glb"))
        doc = mesh.doc
        sk = doc["skins"][0]
        bones = sk["joints"]
        row = []
        for i, b in enumerate(bones):
            parent = next(
                (
                    k
                    for k, p in enumerate(bones)
                    if b in doc["nodes"][p].get("children", [])
                ),
                -1,
            )
            assert parent < i and (parent >= 0 or i == 0)
            row.append(
                [doc["nodes"][b]["name"].replace("mixamorig", "mixamorig_"), parent]
            )
        if meta:
            assert meta == row
        meta = row
        acc = doc["accessors"][sk["inverseBindMatrices"]]
        offset = (
            mesh.start
            + doc["bufferViews"][acc["bufferView"]].get("byteOffset", 0)
            + acc.get("byteOffset", 0)
        )
        inv = (
            np.frombuffer(mesh.data, "<f4", count=16 * len(bones), offset=offset)
            .reshape(-1, 4, 4)
            .transpose(0, 2, 1)
        )
        rests.append(np.linalg.inv(inv)[:, :3, 3])
    return meta, np.stack(rests)


# //#GPT: Fit armour and belt against all five references before half-float quantization.
def build(results, dest):
    src = results / "SF3D_Evolution_Godot" / "models"
    info = json.loads((src / "index.json").read_text(encoding="utf-8"))
    bones, rest = joints(results / "clone2_torso")
    assert len(bones) == 55
    h = 1.885302
    parts = info["parts"]
    tex = sorted({p["texture"] for p in parts} - {""})
    meta = {"parts": parts, "bones": bones, "rows": info["rows"], "textures": tex}

    def block(b):
        output.write(struct.pack("<I", len(b)))
        output.write(b)

    data = np.fromfile(src / "shapes.f32", "<f4").reshape(-1, 5, 4, 4)
    data[:, :, 0, :3] /= h
    edge = fit_torso(src, parts, data, rest / h)
    extra = {}
    if edge is not None:
        trim, faces = edge
        start = max(p["offset"] + p["count"] for p in parts)
        meta["rows"] = (start + len(trim) + 199) // 200
        data = np.concatenate(
            [
                data[:start],
                trim,
                np.zeros((meta["rows"] * 200 - start - len(trim), 5, 4, 4), "<f4"),
            ]
        )
        parts.append(
            {
                "file": "plate_edge.meshbin",
                "slot": "plate",
                "offset": start,
                "texture": "",
                "count": len(trim),
                "layers": [[0, faces.size]],
                "tint": [0.098, 0.041, 0.022],
            }
        )
        extra["plate_edge.meshbin"] = (
            (trim[:, 0, 0, :3] * h).astype("<f4").tobytes()
            + bytes(len(trim) * 8)
            + faces.astype("<i4").tobytes()
        )
    with dest.open("xb") as output:
        output.write(b"SF3DTREE1")
        block(json.dumps(meta, ensure_ascii=True, separators=(",", ":")).encode())
        block((rest / h).astype("<f4").tobytes())
        block(data.astype("<f2").tobytes())
        for file in tex:
            block((src / file).read_bytes())
        for part in parts:
            key = part["file"]
            block(extra[key] if key in extra else (src / key).read_bytes())
    print(dest, dest.stat().st_size, "bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    build(args.results, args.dest)
