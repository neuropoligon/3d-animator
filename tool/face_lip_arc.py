"""Smooth the central lip line while retaining the corner positions and asymmetry."""
import numpy as np


# //#GPT: sample by horizontal distance so cut slivers and UV duplicates cannot bias the arc.
def arc_offset(x, z, samples, limit=.052):
    ok = np.abs(x) < .43
    if ok.sum() < 7 or min(x[ok]) > -.26 or max(x[ok]) < .26:
        return np.zeros_like(samples)
    u, h = x[ok], z[ok]
    order = np.argsort(u)
    axis, at = np.unique(u[order].round(4), return_index=True)
    if len(axis) < 7:
        return np.zeros_like(samples)
    grid = np.linspace(axis[0], axis[-1], 61)
    profile = np.interp(grid, axis, h[order][at])
    curve = np.polyfit(grid, profile, 2)
    # A softly rounded centre, with the original slope across an asymmetric expression.
    curve[0] = np.clip(curve[0], -.50, .58)
    residual = np.polyval(curve, grid) - profile
    # Keep neighbouring rings together, never snapping individual points onto an ideal line.
    smoothed = np.convolve(np.pad(residual, 2, mode="edge"), [1,2,3,2,1], "valid") / 9
    fade = np.clip((.43-np.abs(samples))/.14, 0, 1)
    return np.clip(np.interp(samples, grid, smoothed), -limit, limit)*fade*fade*(3-2*fade)


# //#GPT: move the entire lip band, including inner rolls. Closed lips get identical offsets.
def shape(face, rim, center, width, target="Basis"):
    from mathutils import Vector
    blocks = face.data.shape_keys.key_blocks
    base = blocks[0]
    key = blocks[target]
    mw = face.matrix_world
    xyz = np.array([tuple(mw @ v.co) for v in base.data])
    local = (xyz - np.array(tuple(center))) / width
    x,depth,z = local.T
    chosen = np.asarray(list(rim), dtype=int)
    if not len(chosen):
        return 0
    chosen = chosen[(np.abs(z[chosen])<.18) & (depth[chosen]<.38)]
    if not len(chosen):
        return 0
    zone = np.where((np.abs(x)<.43)&(np.abs(z)<.33)&(np.abs(depth)<.47))[0]
    opened = target != "Basis"
    if opened:
        q = np.array([tuple(mw @ key.data[i].co) for i in chosen])
        line = (q[:,2]-center.z)/width
    else:
        line = z[chosen]
    delta = arc_offset(x[chosen], line, x[zone])
    def ease(t):
        t = np.clip(t,0,1)
        return t*t*(3-2*t)
    delta *= ease((.33-np.abs(z[zone]))/.21)*ease((.47-np.abs(depth[zone]))/.22)
    if opened:
        travel = np.array([(mw @ key.data[i].co - mw @ base.data[i].co).length for i in zone])
        delta *= ease(travel/(.19*width))
    direction = mw.inverted().to_3x3() @ Vector((0,0,width))
    changed = 0
    for i, t in zip(zone, delta):
        if abs(t)<.00001:
            continue
        offset = direction*float(t)
        if opened:
            key.data[i].co += offset
        else:
            for kb in blocks:
                kb.data[i].co += offset
            face.data.vertices[i].co = base.data[i].co
        changed += 1
    return changed


# //#GPT: use the outside edge shared by the lip roll and skin, excluding the deep inner rim.
def lower_rim(face):
    tags = face.data.attributes.get("lip_side")
    if tags is None:
        return set()
    skin, roll = set(), set()
    mats = {i for i,m in enumerate(face.data.materials) if m and m.name.startswith("lip_inner")}
    for p in face.data.polygons:
        (roll if p.material_index in mats else skin).update(p.vertices)
    return {i for i in roll & skin if tags.data[i].value < 0}
