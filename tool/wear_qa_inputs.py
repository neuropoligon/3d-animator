"""The versioned inputs to a single-piece motion check."""
from pathlib import Path


# //#GPT: invalidate reports on refits, animation changes, and changes to the checker.
def signature(cfg, rigged, glb):
    import landmarks as lm
    stem = lm._stem(rigged)
    names = {lm._slug(n) for n in (rigged.stem.replace("_rigged", ""), stem)}
    clips = {rigged.parent / (stem + x) for x in ("_anim.glb", "_fbx.glb")}
    clips.update(Path(cfg["export_dir"]) / "character" / n / (n + x)
                 for n in names for x in ("_anim.glb", "_fbx.glb"))
    if not any(f.is_file() for f in clips):
        clips.add(Path(cfg["work_dir"]) / "wardrobe" / (lm._slug(stem) + "_anim.glb"))
    deps = [rigged, glb, *sorted(clips), glb.with_suffix(".mask.json"), glb.with_suffix(".weld.json"),
            glb.with_suffix(".fit.json"), *(Path(__file__).with_name(x) for x in
            ("wear_hem.py", "wear_qa_mask.py", "blender_wear_qa.py", "wear_qa_inputs.py", "body_mask.py"))]
    return [[str(p), st.st_size, st.st_mtime_ns] for p in deps if p.is_file() and (st := p.stat())]


# //#GPT: distinguish a missing sample from a clean one.
def warning(row):
    return row.get("poke_share", 0) > .02 or row.get("hole_share", 0) > .05 or row.get("edge_share", 0) > .05
