"""Body builder for the one-metre archer_wiry_1 rest mesh."""
from pathlib import Path
from tempfile import TemporaryDirectory
import logging
import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates
import body_morph as bm
from goblin_face_full import full_face
from goblin_reference import transfer
import goblin_lids
import glb_fix

BASE = "archer_wiry_1"
KEYS = ("lean", "full", "muscle")


# //#GPT: shape the torso and limbs around separate axes, protecting the head and extremities.
def shapes(reg):
    v, mask = reg["V"], reg["mask"][:, None]
    x, y, z = v.T
    a = abs(x)

    def ramp(t):
        u = np.clip(t, 0, 1)
        return u*u*(3-2*u)

    arm = ramp((a-.08)/.07) * ramp((y-.67)/.065)
    leg = ramp((.56-y)/.10)
    waist = np.exp(-((y-.62)/.092)**2)
    belly = waist * ramp((z+.035)/.085) * np.exp(-(x/.105)**4)
    center = np.interp(y, [.09, .336, .546], [.128, .085, .076])
    depth = np.interp(y, [.09, .336, .55, .68, .84], [-.041, -.008, -.016, -.017, -.033])
    zero = np.zeros_like(y)
    torso = np.column_stack((x, zero, z-depth))
    thigh = np.column_stack((x-np.sign(x)*center, zero, z-depth))
    sleeve = np.column_stack((zero, y-np.interp(a, [.097,.233,.38], [.81,.781,.778]), z+.04))
    radial = torso*(1-arm-leg)[:, None] + thigh*leg[:, None] + sleeve*arm[:, None]
    lean = -radial*(.235-.055*waist)[:, None]
    full = radial*(.33+.38*waist)[:, None]
    # Add mass to thighs and upper arms without pushing the legs apart.
    bulk = np.exp(-((y-.435)/.085)**2)*leg + .75*arm*np.exp(-((a-.178)/.095)**2)
    full += .30*radial*bulk[:, None]
    full[:, 2] += .059*belly
    full[:, 1] -= .014*belly
    protect = ramp(bm.cKDTree(v[mask[:, 0] == 0]).query(v)[0]/.035)[:, None]

    densities = {}

    def soften(field, radius):
        grid = (v-v.min(0))/radius*2 + 5
        shape = tuple(np.ceil(grid.max(0)).astype(int)+6)
        indices = tuple(grid.round().astype(int).T)
        def interp(values):
            data = np.zeros(shape)
            np.add.at(data, indices, values)
            return map_coordinates(gaussian_filter(data, 2), grid.T, order=1)
        if radius not in densities:
            densities[radius] = interp(1)
        density = densities[radius]
        return protect * np.column_stack([interp(col)/density for col in field.T])

    # Blend the front of the abdominal wall into a rounded, continuous surface.
    chest = np.exp(-((y-.736)/.056)**2)
    front = ramp((z-depth)/.038) * ramp((y-.55)/.055)*ramp((.81-y)/.066)
    side = x/(.087+.023*chest)
    blend = (front*ramp((.95-abs(side))/.34))[:, None]
    curve = np.sqrt(np.maximum(0, 1-side**2))
    slim = soften(lean*mask, .012)
    heavy = soften(full*mask, .019)
    for field, surface, strength in [(slim, .046+.014*chest, .66),
                                     (heavy, .085+.013*chest+.083*waist, .87)]:
        goal = depth + surface*curve
        field[:, 2] += (goal-z-field[:, 2])*blend[:, 0]*strength*protect[:, 0]
    # Round the flanks and let the widest part of the belly hang just above the waistband.
    band = np.exp(-((y-.61)/.082)**2) * (1-arm) * (1-leg)
    heavy[:, 0] += .026 * band * np.tanh(x/.055)*protect[:, 0]
    heavy[:, 0] -= .016 * np.tanh(x/.075)*np.exp(-((y-.53)/.043)**2)
    heavy[:, 2] += .012 * np.exp(-((y-.57)/.035)**2)*ramp((z+.01)/.05)*np.exp(-(x/.099)**4)
    # Keep inner thighs on their own side of the centre seam.
    heavy[:, 0] *= 1-ramp((.55-y)/.08)*(1-ramp(a/.069))
    heavy *= protect
    # Remove local muscle ridges by moving along the low-frequency surface normal.
    f = reg["F"]
    n = bm.vnormals(v, f)[0]
    wide = bm.smooth_on(v, f, n, iters=28)
    wide /= np.maximum(np.linalg.norm(wide, axis=1, keepdims=True), 1e-8)
    mean = bm.smooth_on(v, f, v, iters=22)
    offset = ((mean-v)*wide).sum(1)
    detail = offset-bm.smooth_on(v, f, offset[:, None], iters=48)[:, 0]
    relief = soften(wide * detail[:, None] * (1-blend), .006)
    # Keep the waistband free of the muscle donor's different clothing folds.
    muscle = soften(reg["d"], .006)
    muscle *= (1-.72*np.exp(-((y-.565)/.048)**2))[:, None]
    return [slim+.78*relief, heavy+1.15*relief, muscle]


# //#GPT: reuse the pilot's GLB writer for seam mapping and normal deltas.
def build(src, registration, dst, references=(), *, lids=None):
    with np.load(registration) as reg, TemporaryDirectory() as temp:
        fields = shapes(reg)
        fields[1] = full_face(src, reg, fields[1])
        rig = src   # (the registered rig: the eyelid rebuild below keeps the body and the joints)
        # //#GPT: compute jaw corrections on the registered base, then transfer to the eye-only rebuild.
        if lids is not None:
            goblin_lids.validate(lids, reg, src)
            src = lids
        targets = dict(zip(KEYS, fields))
        for key, file in references:
            with np.load(file) as donor:
                targets[key] = transfer(donor, reg, rig)
        for name, d in targets.items():
            np.savez(Path(temp)/"reg.npz", V=reg["V"], F=reg["F"], d=d)
            out = Path(temp)/f"{name}.glb"
            stats = bm.body(src, out, temp, name, smooth_shading={"lean": 11, "full": 21}.get(name, 0))
            main = stats["prims"][0]
            if lids is None and main["found"] != main["verts"]:
                raise ValueError("archer_wiry_1 geometry mismatch")
            logging.info("Prepared %s: %s", name, main)
            src = out
        Path(dst).write_bytes(src.read_bytes())
        logging.info("Closed %d slits in the skin", close_slits(dst, Path(temp)/"closed.glb"))


# the body's own skin, not the mouth's corners (the rig's rest frame, a 1 m body)
def body_skin(points):
    x, y, z = points.mean(0)
    return not (y > .86 and z > .02 and abs(x) < .05)


def close_slits(path, scratch):
    """The small open slits of the generated skin closed in the constructor's copy (archer_wiry_1: about forty unwelded
    edges 3-15 mm long on the wrists, the fingers, the neck and the waist; shut at rest, they open as dark cracks when
    the build or the proportions change). Triangles over the slit's own vertices (glb_fix.fill_holes), given as a new
    index list: no vertex, target or byte of the source moves. The mouth's corners are left: they open with the jaw."""
    g = bm.GLB(path)
    body = bm.body_of(g)

    def skin(mesh, prim, points):
        return mesh == body and prim == 0 and body_skin(points)
    holes, _ = glb_fix.fill_holes(path, scratch, where=skin, two_sided=True)
    if holes:
        done = bm.GLB(scratch)
        faces = done.acc(done.j["meshes"][body]["primitives"][0]["indices"]).astype(np.uint32)
        prim = g.j["meshes"][body]["primitives"][0]
        g.j["accessors"].append({"bufferView": g.add_buffer_view(faces, 34963), "componentType": 5125,
                                 "count": int(faces.size), "type": "SCALAR"})
        prim["indices"] = len(g.j["accessors"])-1
        g.save(path)
    return holes
