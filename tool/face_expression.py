"""An additional full jaw pose for strong expressions, scaled by the mouth landmarks."""
import math
import numpy as np


# //#GPT: the dental arch moves rigidly. Soft tissue follows the existing smoothed jaw field.
def wide_delta(name, pos, delta, center, hinge, width):
    def ease(t):
        u = np.clip(t, 0, 1)
        return u*u*(3-2*u)

    x,y,z = ((pos - center) / width).T
    depth = ease((z + .95)/.71)
    out = delta.copy()
    if name.startswith(("Teeth_Lower", "Gum_Lower", "Tongue")):
        tongue = name.startswith("Tongue")
        if tongue:
            out[:,0] -= .28*x*width
            out[:,1] += (.14*(1-depth) - .16*ease((z+.87)/.38))*width
        angle = .24 if tongue else .30
        cy = y + out[:,1]/width + .05
        cz = (pos[:,2] + out[:,2] - hinge[2])/width
        out[:,1] += width * (cy*(math.cos(angle)-1) - cz*math.sin(angle) - .195)
        out[:,2] += width * (cz*(math.cos(angle)-1) + cy*math.sin(angle) + (.05 if tongue else .106))
        if tongue:
            # Keep the tongue root below the line of sight without pushing the floor through the chin.
            upper = y + out[:,1]/width
            out[:,1] -= .68*width*np.maximum(0., upper+.49)
            out[:,2] += .106*width*np.clip((-.41-z)/.445, 0, 1)
    elif not name.startswith(("Teeth_Upper","Gum_Upper")):
        influence = np.clip(np.linalg.norm(delta,axis=1)/(.35*width),0,1)
        if name.startswith("MouthCavity"):
            influence = .54*ease((.11-y)/.28)
            out[:,0] -= .24*x*width*influence
        out[:,1] -= .36*width*influence*(.63+.37*depth)
        out[:,2] += .15*width*influence
    return out

# //#GPT: sample after mouth fitting and keep only a pose that clears the final facial surface.
def install(objects, face, center, hinge, width, scan, rim):
    from mathutils import Vector
    if width <= 1e-6 or not any(o.name.startswith("Teeth_Lower") for o in objects):
        return {}
    created = []
    for obj in objects:
        blocks = obj.data.shape_keys.key_blocks if obj.data.shape_keys else None
        if not blocks or "jawOpen" not in blocks or "jawExpress" in blocks:
            continue
        mw = obj.matrix_world
        base = np.array([tuple(mw @ v.co) for v in blocks[0].data])
        opened = np.array([tuple(mw @ v.co) for v in blocks["jawOpen"].data])
        # Blender (+Z up, -Y forward) to glTF (+Y up, +Z forward).
        axes = np.array([[1.,0.,0.],[0.,0.,-1.],[0.,1.,0.]])
        delta = wide_delta("" if obj is face else obj.name, base @ axes, (opened-base) @ axes,
                           np.asarray(tuple(center)) @ axes, np.asarray(tuple(hinge)) @ axes, width) @ axes.T
        kb = obj.shape_key_add(name="jawExpress", from_mix=False)
        created.append((obj, kb, opened, base+delta-opened))
    if not created:
        return {}
    for amount in (1., .8, .6):
        for obj, kb, opened, extra in created:
            inv = obj.matrix_world.inverted()
            for pt, xyz in zip(kb.data, opened+extra*amount):
                pt.co = inv @ Vector(tuple(xyz))
        if rim:
            import face_lip_arc
            face_lip_arc.shape(face, rim, center, width, "jawExpress")
        hits = scan(["jawExpress"])
        if not hits:
            print("SF3D_JAW_EXPRESS", amount, flush=True)
            return {"amount": amount, "through_skin": 0}
    for obj, kb, _, _ in created:
        obj.shape_key_remove(kb)
    print("SF3D_JAW_EXPRESS_SKIP", len(hits), flush=True)
    return {"amount": 0, "rejected_hits": len(hits)}

# //#GPT: cap only unsafe smiles, preserving the left/right balance and original rest surface.
def fit_smile(face, hits, scan, report):
    if not any(key.startswith("mouthSmile") for *_, key in hits):
        return hits
    blocks = face.data.shape_keys.key_blocks
    names = [name for name in ("mouthSmileLeft","mouthSmileRight") if name in blocks]
    if not names:
        return hits
    samples = [(kb, i, v.co.copy()-blocks[0].data[i].co)
               for kb in (blocks[k] for k in names) for i,v in enumerate(kb.data)
               if (v.co-blocks[0].data[i].co).length_squared>0]
    best = [h for h in hits if h[-1] in names]
    factor = 1.
    def set_scale(scale):
        for kb,i,d in samples:
            kb.data[i].co = blocks[0].data[i].co + d*scale
    for scale in (.9, .8, .7, .6, .5):
        set_scale(scale)
        now = scan(names)
        if len(now) < len(best):
            best, factor = now, scale
        if not best:
            break
    set_scale(factor)
    report["smile_scale"] = factor
    print("SF3D_SMILE_SCALE", factor, len(best), flush=True)
    return [h for h in hits if h[-1] not in names] + best
