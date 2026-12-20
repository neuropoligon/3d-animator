"""Anatomical mask for the closed, joined trouser pattern only."""
import math


# //#GPT: Use the lowest waist point and highest cuff, after fitting and pinches.
# A punched-out vertex on an open boundary would expose the inside of a leg.
def interior_band(points, rims, height):
    if not isinstance(rims, list) or len(rims) != 3 or not 0 < height < math.inf:
        return None
    levels = []
    for rim in rims:
        if not isinstance(rim, list) or len(rim) < 12:
            return None
        if any(type(i) is not int or not 0 <= i < len(points) for i in rim):
            return None
        z = [points[i][2] for i in rim]
        if not all(map(math.isfinite, z)):
            return None
        levels.append(z)
    low = max(max(row) for row in levels[1:]) + .013 * height
    high = min(levels[0]) - .018 * height
    return (low, high) if high - low > .035 * height else None


# //#GPT: Only the continuous cloth between the waist and cuffs replaces skin.
# Keep feet, hands, props and unrelated meshes out of the anatomical mask.
def interior_keys(body, names, points, rims):
    from body_mask import where

    zs = [(obj.matrix_world @ v.co).z for obj in body for v in obj.data.vertices]
    band = interior_band(points, rims, max(zs) - min(zs))
    if band is None:
        return set()
    low, high = band
    bones = {names[k] for k in ("hips", "spine", "upleg_L", "upleg_R", "leg_L", "leg_R") if names.get(k)}
    return {tuple(key) for key in where(body, bones, lambda p: low < p.z < high, share=.95)}

# //#GPT: A continuous mail tube can replace the narrow body band behind
# the waistband. Test coverage beyond the band before committing any cut.
def covered_waist(body, garment, arm, names, height):
    from body_mask import _bvh, where
    from mathutils import Vector

    bone = arm.data.bones.get(names.get("hips", ""))
    if bone is None or height <= 0:
        return set()
    hip = arm.matrix_world @ bone.head_local
    tree = _bvh([garment])
    for step in range(17):
        centre = hip + Vector((0, 0, height * (-.080 + .01 * step)))
        for sector in range(72):
            angle = sector * math.tau / 72
            normal = Vector((math.cos(angle), math.sin(angle), 0))
            dist = tree.ray_cast(centre, normal, .28 * height)[3]
            if dist is None or dist < .025 * height:
                return set()
    bones = {names[k] for k in ("hips", "spine", "spine1", "upleg_L", "upleg_R") if names.get(k)}
    return {tuple(key) for key in where(body, bones, lambda p: abs(p.z - hip.z) < .049 * height, share=.95)}
