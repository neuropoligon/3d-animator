"""Body coordinates for the Blender motion check, in SF3DEquip's glTF space."""
from itertools import product
from math import floor, copysign
from pathlib import Path
import json


# //#GPT: match Godot roundi, including half-way cases and the adjacent cell near a boundary.
def candidates(co):
    axes = []
    for q in (co.x * 1000, co.z * 1000, -co.y * 1000):
        r = int(copysign(floor(abs(q) + .5), q))
        axes.append((r, r + (1 if q > r else -1)) if abs(q - r) > .3 else (r,))
    return product(*axes)


# //#GPT: keep the largest displacement for a split seam, independent of JSON order.
def read_mask(path):
    hide, press, conflicts = set(), {}, set()
    for row in json.loads(Path(path).read_bytes()) if path and Path(path).is_file() else []:
        k = tuple(row[:3])
        if len(row) == 3:
            hide.add(k)
        elif len(row) >= 6:
            v = tuple(row[3:6])
            if k in press and v != press[k]:
                conflicts.add(k)
                v = max(v, press[k], key=lambda x: (sum(a*a for a in x), x))
            press[k] = v
    return hide, press, len(conflicts)


# //#GPT: exclude mixed shoulder/neck and knee influences from automatic cuts.
def supported(body, indices, kind):
    allowed = ("spine", "chest", "hips", "pelvis") if kind == "cuirass" else ("leg", "calf", "shin", "foot", "toe", "heel")
    masks = []
    for obj in body:
        groups = set()
        for g in obj.vertex_groups:
            name = g.name.lower()
            if any(k in name for k in allowed) and not any(k in name for k in ("upleg", "upperleg", "thigh")):
                groups.add(g.index)
        masks.append(groups)
    return {(i, j) for i, j in indices
            if sum(g.weight for g in body[i].data.vertices[j].groups if g.group in masks[i]) >= .98}


# //#GPT: require the plate to stay near each point, on either side, across all sampled poses.
def retain(core, verts, tree, distance):
    for oi, vi in tuple(core):
        p, n = verts[oi][vi]
        if tree.ray_cast(p, n, distance)[0] is None and tree.ray_cast(p, -n, distance)[0] is None:
            core.discard((oi, vi))


# //#GPT: one-ring reserve around failed probes and UV duplicates. Output rest-space coordinates.
def interior(body, core, original):
    accepted, rejected = set(), set()
    for oi, obj in enumerate(body):
        mesh = obj.data
        ids = {vi for i, vi in core if i == oi}
        if not ids:
            continue
        border = set()
        for edge in mesh.edges:
            a, b = edge.vertices
            if (a in ids) != (b in ids):
                border.update((a, b))
        for v in mesh.vertices:
            key = next(candidates(original.get((oi, v.index), v.co)))
            (accepted if v.index in ids and v.index not in border else rejected).add(key)
    return sorted(accepted - rejected)


# //#GPT: move the basis and all absolute shape keys together. Retain the original editor locations.
def apply_press(body, press):
    from mathutils import Vector
    original = {}
    if not press:
        return original
    for oi, obj in enumerate(body):
        mesh = obj.data
        for vertex in mesh.vertices:
            d = next((press[k] for k in candidates(vertex.co) if k in press), None)
            if d is None:
                continue
            original[oi, vertex.index] = vertex.co.copy()
            delta = Vector((d[0], -d[2], d[1])) * .001
            vertex.co += delta
            if mesh.shape_keys:
                for block in mesh.shape_keys.key_blocks:
                    block.data[vertex.index].co += delta
        mesh.update()
    return original
