"""Blender-only motion scan for exposed cutouts on a fitted item."""

import json
import sys
import re
from collections import Counter, defaultdict
from pathlib import Path
import bpy
from mathutils import Matrix
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_mask import meshes, bm
import wear_qa_mask as masks
from motion_repair import propose, verify


# //#GPT: bind imported action slots to the actual body, keeping fixed clips in preference to raw clips.
def actions(arm):
    result = {}
    for file in json.loads(Path("clips.json").read_bytes()):
        old = set(bpy.data.actions)
        objects = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=file)
        for action in set(bpy.data.actions) - old:
            for slot in action.slots:
                paths = [
                    fc.data_path
                    for layer in action.layers
                    for strip in layer.strips
                    for bag in strip.channelbags
                    if bag.slot_handle == slot.handle
                    for fc in bag.fcurves
                ]
                names = {p.split('"')[1] for p in paths if p.startswith('pose.bones["')}
                if names and names.issubset(arm.pose.bones.keys()):
                    name = re.sub(r"\.\d{3}$", "", action.name)
                    result[name] = (action, slot, Path(file).stem)
        for obj in set(bpy.data.objects) - objects:
            bpy.data.objects.remove(obj, do_unlink=True)
    if not result:
        raise ValueError("No compatible actions")
    return result


# //#GPT: build connected triangles in the masked area once, using the same body coordinates as the mask.
def surface(body, hidden):
    samples = {}
    adjacent = defaultdict(set)
    edges = defaultdict(list)
    for i, o in enumerate(body):
        keys = {v.index: tuple(k for k in masks.candidates(v.co) if k in hidden) for v in o.data.vertices}
        for face in o.data.polygons:
            ids = tuple(face.vertices)
            if not all(keys[j] for j in ids):
                continue
            key = (i, face.index)
            influences = Counter()
            for j in ids:
                for w in o.data.vertices[j].groups:
                    influences[o.vertex_groups[w.group].name] += w.weight
            bone = max(influences, key=influences.get) if influences else o.name
            samples[key] = (bone, keys[ids[0]][0], tuple(keys[j] for j in ids))
            for a, b in face.edge_keys:
                edge = tuple(sorted((keys[a][0], keys[b][0])))
                for other in edges[edge]:
                    adjacent[key].add(other)
                    adjacent[other].add(key)
                edges[edge].append(key)
    # Only the border of an actual cut can expose the inside of a closed body.
    rim = {face for edge, group in edges.items() if len(group) == 1 for face in group}
    return samples, adjacent, rim


# //#GPT: use native BVHs for identity transforms and world coordinates for transformed meshes.
def tree(obj, dg):
    ev = obj.evaluated_get(dg)
    if ev.matrix_world == Matrix.Identity(4):
        return BVHTree.FromObject(obj, dg)
    return BVHTree.FromPolygons(
        [ev.matrix_world @ v.co for v in ev.data.vertices], [tuple(f.vertices) for f in ev.data.polygons]
    )


# //#GPT: reject occlusion by another body part and require two unobstructed view directions.
def visible(body, pieces, samples, epsilon, blocked):
    dg = bpy.context.evaluated_depsgraph_get()
    armor = [tree(o, dg) for o in pieces]
    skin = None
    meshes = []
    for o in body:
        ev = o.evaluated_get(dg)
        meshes.append((ev.data.polygons, ev.matrix_world, ev.matrix_world.to_3x3().inverted().transposed()))
    exposed = set()
    for key in samples:
        i, j = key
        polys, world, normal = meshes[i]
        face = polys[j]
        n = (normal @ face.normal).normalized()
        p = world @ face.center + n * epsilon
        if any(t.ray_cast(p, n)[0] is not None for t in armor):
            continue
        # A hidden foot or ear outside a closed shell still has an opaque plate behind it.
        if any(t.ray_cast(p - 2 * epsilon * n, -n, epsilon * 400)[0] is not None for t in armor):
            blocked.add(key)
            continue
        if skin is None:
            skin = [tree(o, dg) for o in body]
        if any(t.ray_cast(p, n)[0] is not None for t in skin):
            continue
        tangent = n.orthogonal().normalized() * 0.35
        for delta in (tangent, -tangent, n.cross(tangent), -n.cross(tangent)):
            direction = (n + delta).normalized()
            if all(t.ray_cast(p, direction)[0] is None for t in armor + skin):
                exposed.add(key)
                break
    return exposed


# //#GPT: visibility is independent of the mask. Replay all poses against both sets of hidden faces.
def summarize(frames, patches, samples):
    hits = []
    for info, groups in zip(frames, patches, strict=True):
        if not groups:
            continue
        patch = groups[0]
        bone = Counter(samples[k][0] for k in patch).most_common(1)[0][0]
        hits.append(
            dict(
                **info,
                bone=bone,
                faces=len(patch),
                point=next(samples[k][1] for k in sorted(patch) if samples[k][0] == bone),
            )
        )
    return sorted(hits, key=lambda h: -h["faces"])


# //#GPT: stage a separate mask only when replay confirms an improvement.
def scan():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = 30
    body = meshes("body.glb")
    bm.flatten(body)
    arm = body[0].find_armature()
    if arm is None or any(o.find_armature() != arm for o in body):
        raise ValueError("Body rig")
    pieces = meshes("result.glb")
    for o in pieces:
        for mod in o.modifiers:
            if mod.type == "ARMATURE":
                mod.object = arm
        o.parent = arm
        if o.find_armature() != arm:
            raise ValueError("Piece rig")
    hidden, press, _ = masks.read_mask("result.mask.json")
    samples, neighbors, rim = surface(body, hidden)
    if not samples:
        raise ValueError("No hidden faces")
    masks.apply_press(body, press)
    clips = actions(arm)
    anim = arm.animation_data_create()
    anim.action = None
    anim.use_nla = False
    for pb in arm.pose.bones:
        pb.matrix_basis.identity()
    bpy.context.view_layer.update()
    zs = [v.co.z for obj in body for v in obj.data.vertices]
    eps = max(1e-6, (max(zs) - min(zs)) * 0.0001)
    blocked = set()
    rest = visible(body, pieces, samples, eps, blocked)
    arm.data.pose_position = "POSE"
    poses = []
    timeline = []
    total = 0
    for name, (action, slot, source) in sorted(clips.items()):
        anim.action = None
        for pb in arm.pose.bones:
            pb.matrix_basis.identity()
        anim.action = action
        anim.action_slot = slot
        start, end = action.frame_range
        frames = sorted({round(start + (end - start) * i / 9) for i in range(10)})
        for frame in frames:
            scene.frame_set(frame)
            total += 1
            poses.append(visible(body, pieces, samples, eps, blocked) - rest)
            timeline.append(
                dict(clip=name, source=source, frame=frame, seconds=round((frame - start) / 30, 4))
            )
        print("MASK_SCAN", name, len(frames), flush=True)
        print("PROGRESS", 96 + 2 * total // (10 * len(clips)), flush=True)
    trial = propose(samples, neighbors, rim, poses, blocked, set(press), len(hidden))
    accepted, removed, before, after = verify(samples, neighbors, rim, poses, trial, blocked)
    print("MASK_TRIAL", len(trial), len(blocked), len(removed), accepted, flush=True)
    if not accepted:
        trial = set()
        removed = set()
        after = before
    if trial:
        rows = json.loads(Path("result.mask.json").read_bytes())
        revised = [row for row in rows if len(row) != 3 or tuple(row) not in trial]
        Path("candidate.mask.json").write_text(json.dumps(revised), encoding="utf8")
    initial = summarize(timeline, before, samples)
    hits = summarize(timeline, after, samples)
    correction = dict(
        restored=len(trial),
        before=len(initial),
        after=len(hits),
        facesBefore=sum(len(g) for groups in before for g in groups),
        facesAfter=sum(len(g) for groups in after for g in groups),
        beforeHits=initial,
        keys=sorted(trial),
    )
    report = dict(
        clips=len(clips),
        poses=total,
        flagged=len(hits),
        rest=len(rest - removed),
        tested=len(samples) - len(removed),
        correction=correction,
        threshold=4,
        fps=30,
        hits=hits,
    )
    Path("motion.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf8")


if __name__ == "__main__":
    scan()
