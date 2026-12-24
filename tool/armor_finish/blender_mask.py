"""Re-evaluate covered body points in the same rest space as the Godot fitting room."""

import json
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import body_mask as bm

PARTS = ("Eye_", "EyeSocket", "Teeth_", "Gum_", "Tongue", "MouthCavity", "Icosphere")


# //#GPT: use actual skin groups and the rest transform, ignoring importer helpers.
def meshes(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path))
    objects = set(bpy.data.objects) - before
    for o in objects:
        if o.type == "ARMATURE":
            o.data.pose_position = "REST"
    bpy.context.view_layer.update()
    result = [o for o in objects if o.type == "MESH" and o.vertex_groups and not o.name.startswith(PARTS)]
    if not result:
        raise ValueError("No skinned surfaces for mask")
    return result


# //#GPT: test the final coverage against the original to retain deliberate openings and closed boots.
def rebuild():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    body = meshes("body.glb")
    bm.flatten(body)
    final = meshes("result.glb")
    groups = {g.name for o in body for g in o.vertex_groups}
    used = {
        o.vertex_groups[w.group].name
        for o in final
        for v in o.data.vertices
        for w in v.groups
        if w.weight > 0.05
    }
    if not used or not used.issubset(groups):
        raise ValueError("Unmatched skeleton")
    original = Path("source.mask.json")
    rows = json.loads(original.read_bytes()) if original.exists() else []
    if any(len(row) not in (3, 6) for row in rows):
        raise ValueError("Unknown mask format")
    old = {tuple(row) for row in rows if len(row) == 3}
    moves = [row for row in rows if len(row) == 6]
    fixed = {tuple(row[:3]) for row in moves}
    candidates = {tuple(k) for k in bm.body_mask(body, final, cover=30, erode=1)} - fixed
    covered = set(map(tuple, bm.seen_kept(body, final, list(old | candidates), 60)[0]))
    if original.exists():
        source = meshes("source.glb")
        prior = set(map(tuple, bm.seen_kept(body, source, list(old | candidates), 60)[0]))
        # Keep custom fit decisions where the piece still occludes the same surface.
        hidden = (old - (prior - covered)) | ((candidates & covered) - prior)
    else:
        hidden = covered
    if not hidden and not moves and (old or not original.exists()):
        raise ValueError("No matching mask coverage")
    stats = dict(
        before=len(old),
        after=len(hidden),
        restored=len(old - hidden),
        added=len(hidden - old),
        moves=len(moves),
    )
    Path("mask_stats.json").write_text(json.dumps(stats), encoding="utf8")
    Path("body_mask.json").write_text(json.dumps(sorted(hidden) + moves), encoding="utf8")
    print("BODY_MASK", stats, flush=True)


if __name__ == "__main__":
    rebuild()
