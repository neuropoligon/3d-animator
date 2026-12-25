"""Private subprocess entry point. Jobs run in an isolated output directory."""

import sys, json, shutil, struct, traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT), str(ROOT / "_deps")]
import numpy as np
from PIL import Image
from asset import Asset


def progress(value):
    print(f"PROGRESS {value}", flush=True)


def read(name):
    return json.loads(Path(name).read_text(encoding="utf8"))


def write(name, data):
    Path(name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")


# //#GPT: geometry stages reuse the measured Tripo pipeline without changing source paths.
def improve(options):
    import restore, plates, details

    src = Asset("source.glb")
    total = sum(len(p[2]) for p in src.parts)
    if total > 250000 or total < 100:
        raise ValueError("unsupported mesh size")
    for att, points, faces, uv in src.parts:
        if points.ndim != 2 or len(points) < 3 or len(faces) < 8:
            raise ValueError("empty mesh")
        if "JOINTS_0" in att:
            if len(src.arr(att["JOINTS_0"])) != len(points) or len(src.arr(att["WEIGHTS_0"])) != len(points):
                raise ValueError("skin")
    progress(6)
    allowed = options["symmetry"] and len(src.parts) == 1
    restore.run("source.glb", options["kind"] if allowed else None, options["materials"])
    progress(38)
    stages = read("source.auto.json")
    plates.run("source")
    progress(55)
    result = "source.plate.glb"
    small = {}
    if options["details"] and len(src.parts) == 1:
        details.run("source")
        small = read("source.detail.json")
        result = "source.detail.glb"
    if not options["materials"]:
        out = Asset(result)
        out.maps = src.maps
        out.save("result.glb")
    else:
        shutil.copyfile(result, "result.glb")
    # (straight edges go from the shape as it was generated, mirrored but not smoothed: the stages above soften the very
    # folds the edges are found by, 2026-12-25. Their colours and maps are kept - the UVs are the same.)
    straight = []
    if options.get("seams"):
        import mirror, seams
        from shape import commit

        progress(58)
        base = Asset("source.glb")
        axis = mirror.prepare(base) if stages[0]["mirrored"] else None
        for part in base.parts:
            v, ids = np.unique(part[1].astype(float) * 1000, axis=0, return_inverse=True)
            commit(base, part, v, ids.ravel(), ids.ravel()[part[2]])
        base.maps = Asset("result.glb").maps
        base.save("straight.glb")
        straight = seams.run("straight.glb", "result.glb", axis)
        write("seams.json", straight)
    check = Asset("result.glb")
    if check.g.get("skins") != src.g.get("skins"):
        raise ValueError("skin mismatch")
    for att, v, f, uv in check.parts:
        if not np.isfinite(v).all() or not np.isfinite(check.arr(att["NORMAL"])).all():
            raise ValueError("invalid normals")
        if "WEIGHTS_0" in att and not np.allclose(check.arr(att["WEIGHTS_0"]).sum(1), 1, atol=0.002):
            raise ValueError("weights")
    for m, n in zip(check.maps, ["color", "metal", "normal"]):
        Image.fromarray(m).save(n + ".png")
    stats = dict(
        before=total,
        after=sum(len(p[2]) for p in check.parts),
        mirrored=stages[0]["mirrored"],
        guarded=stages[0]["hardware"],
        details=bool(small),
        caps=small.get("caps", 0),
        pits=small.get("pits", 0),
        lines=sum(r["creases"]["line"] for r in stages),
        arcs=sum(r["creases"]["arc"] for r in stages),
        seams=dict(
            edges=sum(r["outlines"] for r in straight),
            lines=sum(r["lines"] for r in straight),
            arcs=sum(r["arcs"] for r in straight),
            slopes=sum(r["slopes"] for r in straight),
        )
        if straight
        else None,
        rigged=bool(src.g.get("skins")),
        meshes=len(src.parts),
        canTailor=all(len(f) >= 100 for _, _, f, _ in check.parts),
    )
    write("stats.json", stats)
    progress(65)


# //#GPT: use the vest cut for centered cuirasses and a shared packed layout for other items.
def layout():
    import parts as pieces

    pieces.better()
    if not read("layout_mode.json")["vest"]:
        import parts

        parts.layout()
        progress(77)
        return
    import unwrap, center, pack

    charts = center.straighten("piece", unwrap.build("piece"))
    progress(77)
    pack.atlas("piece", charts)


# //#GPT: verify the packed skeleton, geometry and weights before publishing the simplified copy.
def verify_copy(src, output):
    if src.g.get("nodes") != output.g.get("nodes") or len(src.parts) != len(output.parts):
        raise ValueError("Changed mesh bindings")
    for before, after in zip(src.parts, output.parts, strict=True):
        att, v, _, _ = after
        if set(att) != set(before[0]) or not np.isfinite(v).all():
            raise ValueError("Invalid vertex attributes")
        if "WEIGHTS_0" in att:
            w = output.arr(att["WEIGHTS_0"])
            if len(w) != len(v) or not np.allclose(w.sum(1), 1, atol=1e-5):
                raise ValueError("Invalid skin weights")


# //#GPT: validate each part separately and check the exported copy before accepting it.
def bake():
    import bake as baking, publish
    import trimesh, parts

    data = np.load("piece_atlas.npz")
    f = data["f"]
    src = Asset("piece.detail.glb")
    p95 = parts.check(src, data)
    baking.bake("piece")
    progress(91)
    publish.export("piece")
    verify_copy(src, Asset("piece/cuirass.glb"))
    from chart import components

    with np.load("piece/mesh.npz") as output:
        result = trimesh.Trimesh(output["position"], output["faces"], process=False)
    islands = len(np.unique(components(len(f), result.face_adjacency)))
    write("uv.json", dict(islands=islands, after=len(f), p95=p95))


# //#GPT: replace only embedded maps, retaining all original geometry buffers.
def paint():
    raw = Path("original.glb").read_bytes()
    n = struct.unpack_from("<I", raw, 12)[0]
    doc = json.loads(raw[20 : 20 + n])
    views = doc["bufferViews"]
    offsets = [views[i["bufferView"]]["byteOffset"] for i in doc["images"]]
    assert (
        len(offsets) == 3
        and offsets == sorted(offsets)
        and min(offsets)
        >= max(
            views[i["bufferView"]].get("byteOffset", 0) + views[i["bufferView"]]["byteLength"]
            for i in doc["accessors"]
        )
    )
    data = bytearray(raw[28 + n : 28 + n + min(offsets)])
    for key, im in zip(("color", "metal", "normal"), doc["images"]):
        contents = Path(key + ".png").read_bytes()
        assert struct.unpack_from(">2I", contents, 16) == (2048, 2048)
        views[im["bufferView"]].update(byteOffset=len(data), byteLength=len(contents))
        data += contents + b"\0" * (-len(contents) % 4)
    doc["buffers"][0]["byteLength"] = len(data)
    j = json.dumps(doc, separators=(",", ":")).encode()
    j += b" " * (-len(j) % 4)
    Path("result.glb").write_bytes(
        struct.pack("<4s4I", b"glTF", 2, len(j) + len(data) + 28, len(j), 0x4E4F534A)
        + j
        + struct.pack("<II", len(data), 0x4E4942)
        + data
    )


if __name__ == "__main__":
    try:
        if sys.argv[1] == "improve":
            improve(read("options.json"))
        else:
            import parts, fit_export

            {
                "fit_export": fit_export.export,
                "prepare": parts.prepare,
                "layout": layout,
                "pin": parts.pin,
                "bake": bake,
                "paint": paint,
            }[sys.argv[1]]()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
