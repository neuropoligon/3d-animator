"""The assistant's builder (tool/armor_chat/kit.py) in Blender on a ball: plates given over one another are parted, a copy
goes, a small plate inside a big one becomes its detail, a fold makes flat facets, nothing is left open.
Run: python tool/tests/test_armor_chat_kit.py (starts Blender by itself, about 20 seconds)"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1]


def ball(folder):
    """an oblong ball as the piece, with plain maps"""
    import numpy as np
    n, m = 48, 32
    a, b = np.meshgrid(np.linspace(0, 2 * np.pi, n + 1), np.linspace(0, np.pi, m + 1))
    v = np.stack([np.sin(b) * np.sin(a) * 0.8, np.cos(b), np.sin(b) * np.cos(a)], -1).reshape(-1, 3)   # (y up, as in a GLB)
    i = (np.arange(m)[:, None] * (n + 1) + np.arange(n)).ravel()
    f = np.concatenate([np.stack([i, i + n + 1, i + 1], 1), np.stack([i + 1, i + n + 1, i + n + 2], 1)])
    p = v[f]
    c = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    f = f[np.linalg.norm(c, axis=1) > 1e-9]
    p = v[f]
    turn = (np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]) * p.mean(1)).sum(1) < 0
    f[turn] = f[turn][:, ::-1]
    normal = v / np.linalg.norm(v, axis=1, keepdims=True)
    np.savez(folder / "base.npz", v=v.astype(np.float32), n=normal.astype(np.float32),
             uv=np.stack([a / 2 / np.pi, b / np.pi], -1).reshape(-1, 2).astype(np.float32), f=f.astype(np.uint32))
    import bpy
    for name, c in (("color", (0.4, 0.4, 0.4, 1)), ("metal", (0, 0.5, 0.5, 1)), ("normal", (0.5, 0.5, 1, 1))):
        im = bpy.data.images.new(name, 16, 16)
        im.generated_color = c
        im.filepath_raw, im.file_format = str(folder / f"{name}.png"), "PNG"
        im.save()


def plate(name, outline, view="front", **more):
    return {"id": name, "type": "plate", "side": "one", "view": view, "material": "steel", "outline": outline, "height": 20, "bevel": 5, **more}


def inside():
    """runs in Blender"""
    import numpy as np
    sys.path.insert(0, str(TOOL / "armor_chat"))
    import kit
    folder = Path(sys.argv[sys.argv.index("--") + 1])
    ball(folder)
    steel = {"color": "#62656b", "edge": "#b4b8be", "metal": 0.75, "rough": 0.42}
    parts = [
        plate("big", [[400, 300], [640, 300], [640, 520], [400, 520]]),
        plate("copy", [[405, 305], [636, 303], [638, 516], [402, 517]]),
        plate("badge", [[480, 380], [540, 380], [540, 430], [480, 430]]),
        plate("low", [[420, 480], [620, 480], [600, 700], [440, 700]]),
        plate("cheek", [[180, 320], [420, 320], [420, 500], [180, 500]], view="left"),
        plate("nose", [[420, 730], [580, 730], [560, 840], [440, 840]], folds=[[[500, 730], [500, 840]]]),
        {"id": "ear", "type": "round", "side": "one", "view": "left", "material": "steel", "at": [560, 500], "axis": "view",
         "profile": [[90, 0], [90, 24], [70, 30], [40, 30]]},
        plate("lost", [[20, 20], [60, 20], [60, 60]]),
    ]
    (folder / "program.json").write_text(json.dumps({"base": "smooth", "base_material": "dark", "symmetric": False, "shape": [],
                                                     "materials": {"steel": steel, "dark": {"color": "#050505", "metal": 1, "rough": 0.1}}, "parts": parts}))
    k = kit.Kit(folder)
    k.build()
    got = {p["id"]: p for p in k.parts}
    said = "\n".join(k.notes)

    def check(ok, what):
        print("PASS" if ok else "FAIL", what, flush=True)

    check(len({"big", "copy"} & set(got)) == 1 and "is the same plate" in said, "a second copy of a plate goes")
    check(got.get("badge") and got["badge"]["on"] and "put on it as a detail" in said, "a small plate inside a big one lies on it")
    check("lost" not in got and "lost: NOT BUILT" in said, "a plate off the piece is told of")
    left = k.overlaps()
    check(not left or left[0][0] < 0.05, f"no plate through another one {left[:2]}")
    check("low" in got and "cheek" in got and "cut back" in said, "parted plates are still there")
    # the fold: every triangle of the top looks one of two ways
    p = got["nose"]
    tops = [t for t, kind in zip(p["faces"], p["kind"]) if len(t) == 3 and not kind]
    t = p["v"][np.array(tops)]
    c = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    size = np.linalg.norm(c, axis=1)
    c = (c / size[:, None])[(c[:, 1] < 0) & (size > 60)]   # (towards the front: not the underside)
    l, r = c[c[:, 0] < 0], c[c[:, 0] > 0]
    spread = max(float(np.degrees(np.arccos(np.clip(s @ s.mean(0) / np.linalg.norm(s.mean(0)), -1, 1))).max()) for s in (l, r))
    bend = float(np.degrees(np.arccos(np.clip(l.mean(0) @ r.mean(0) / np.linalg.norm(l.mean(0)) / np.linalg.norm(r.mean(0)), -1, 1))))
    check(spread < 5 and bend > 5, f"a fold makes two flat facets (each within {spread:.1f} degrees, {bend:.1f} between them)")
    # a band wound twice round in the unwrap: laid over itself, it falls into flat pieces; one turn stays whole
    def band(turns, n=60):
        a = np.linspace(0, 2 * np.pi * turns, n + 1)
        ring = np.stack([0.5 + np.outer([0.2, 0.4], np.cos(a)), 0.5 + np.outer([0.2, 0.4], np.sin(a))], -1)   # [2, n + 1, 2]
        i = np.arange(n)
        ids = np.concatenate([np.stack([i, i + 1, i + n + 1], 1), np.stack([i + 1, i + n + 2, i + n + 1], 1)])
        return ring.reshape(-1, 2)[ids], ids

    def shared(uv, res=512):
        g = np.zeros((res, res), int)
        y, x = np.mgrid[0:res, 0:res] / res + 0.5 / res
        for t in uv:
            s = [(q[0] - p_[0]) * (y - p_[1]) - (q[1] - p_[1]) * (x - p_[0]) for p_, q in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0]))]
            g += (np.min(s, 0) > 1e-9) | (np.max(s, 0) < -1e-9)
        return int((g > 1).sum())

    uv, ids = band(1.9)
    no = kit.layers(uv, ids)
    check(shared(uv) > 1000 and max(shared(uv[no == j]) for j in set(no)) == 0 and len(set(no)) <= 4, f"an unwrap laid over itself falls into flat pieces ({len(set(no))})")
    uv, ids = band(0.95)
    check(set(kit.layers(uv, ids)) == {0}, "a flat unwrap stays whole")
    k.assemble()
    me = k.ob.data
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    tree = BVHTree.FromPolygons([v.co[:] for v in me.vertices], [q.vertices[:] for q in me.polygons])
    rng, back, hits = np.random.default_rng(1), 0, 0
    for _ in range(6000):   # (rays from all round: one that meets the back of a face looks into a hole)
        d = rng.normal(size=3)
        d /= np.linalg.norm(d)
        u = np.cross(d, rng.normal(size=3))
        u /= np.linalg.norm(u)
        o = d * 1500 + u * rng.uniform(0, 420)
        h = tree.ray_cast(Vector(o), Vector(-d))
        if h[0]:
            hits += 1
            back += h[1] @ Vector(-d) > 1e-3
    check(hits > 2000 and back / hits < 0.0015, f"nothing is open ({back} of {hits} rays look into a hole)")
    base = k.plain_mat[0]["sf3d"]
    check(base[0] <= 0.3 and base[1] >= 0.6, "the base between the plates is not black polished metal")
    print("KIT_TEST_END", flush=True)


def main():
    sys.path.insert(0, str(TOOL))
    import sf3d_paths
    exe = sf3d_paths.blender()
    if not exe or not Path(exe).exists():
        print("no Blender here: skipped")
        return 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        r = subprocess.run([sys.executable, str(TOOL / "blender_queue.py"), "--wait-minutes", "10", "--", "-b", "--factory-startup", "-P", str(Path(__file__).resolve()), "--", d],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
    rows = [x for x in r.stdout.splitlines() if x.startswith(("PASS", "FAIL"))]
    print("\n".join(rows))
    ok = "KIT_TEST_END" in r.stdout and not any(x.startswith("FAIL") for x in rows)
    if "KIT_TEST_END" not in r.stdout:
        print((r.stdout + r.stderr)[-2500:])
    print("OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    if "bpy" in sys.modules or "--" in sys.argv:
        inside()
    else:
        sys.exit(main())
