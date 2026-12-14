"""Runs INSIDE Blender (background): a piece put on, checked in the character's animations — where the skin comes
out through it and where the body taken away under it (its mask) shows a hole.

    blender -b -P blender_wear_qa.py -- job.json

job.json: {"character": the animated character GLB (the fitting room's: procedural or Mixamo clips),
           "piece": the piece's GLB (skinned to the same skeleton), "mask": its mask JSON or null, "out": report JSON,
           "step": every how many frames (3)}

Check the rest coverage, then track the pressed skin and hidden points over time.
"""
import json
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

job = json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text(encoding="utf-8"))
PARTS = ("Eye_", "EyeSocket", "Teeth_", "Gum_", "Tongue", "MouthCavity", "Icosphere")


def fail(msg):
    print("WEAR_QA_FAIL " + msg, flush=True)
    sys.exit(1)


bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=job["character"])
arm = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
if arm is None:
    fail("no skeleton")
body = [o for o in bpy.data.objects if o.type == "MESH" and o.vertex_groups and not o.name.startswith(PARTS)]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import body_mask as _BMF  # noqa: E402
_BMF.flatten(body)   # (the masks' places: the world's at rest, as they were made)
actions = [a for a in bpy.data.actions if any(fc.data_path.startswith("pose.bones") for fc in getattr(a, "fcurves", []))] or list(bpy.data.actions)
before = set(bpy.data.objects)
bpy.ops.import_scene.gltf(filepath=job["piece"])
new = [o for o in bpy.data.objects if o not in before]
pieces = [o for o in new if o.type == "MESH" and not o.name.startswith(PARTS)]   # (not the importer's bone shape: a 1 m Icosphere round the origin)
for o in pieces:   # onto the character's skeleton, by the bones' names
    for m in o.modifiers:
        if m.type == "ARMATURE":
            m.object = arm
    o.parent = arm
for o in new:
    if o.type == "ARMATURE":
        bpy.data.objects.remove(o)
for a in [a for a in bpy.data.actions if a not in actions]:   # the piece's own (none, or its rest)
    bpy.data.actions.remove(a)
if not pieces or not body:
    fail("no piece or no body")

import wear_qa_mask as masks
mask, press, conflicts = masks.read_mask(job.get("mask"))


def see_through(o):
    """The material slots of a piece cut by an alpha (glTF MASK - a fringe's threads, a lozenge's strokes, stubble): their
    faces hide no skin (2026-11-28: a coat's fringe below its hem counted as cloth, the knees behind it «came through»)."""
    out = set()
    for i, ms in enumerate(o.material_slots):
        m = ms.material
        b = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if m and m.node_tree else None
        if b is not None and b.inputs["Alpha"].is_linked:
            out.add(i)
    return out


SEE = {o.name: see_through(o) for o in pieces}


# //#GPT: read only sampled body vertices during animation. Use native BVH for one opaque world-space mesh.
def snapshot(sample=None):
    """The body's vertices (world, normals) and the piece's tree in the current frame."""
    dg = bpy.context.evaluated_depsgraph_get()
    verts = []
    for o in body:
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        W, N = ev.matrix_world, ev.matrix_world.to_3x3().inverted().transposed()
        if sample is None:
            verts.append([(W @ v.co, (N @ v.normal).normalized()) for v in me.vertices])
        else:
            ids = sample[len(verts)]
            verts.append({i: (W @ me.vertices[i].co, (N @ me.vertices[i].normal).normalized()) for i in ids})
        ev.to_mesh_clear()
    if sample is not None and len(pieces) == 1 and not SEE[pieces[0].name]:
        obj = pieces[0]
        if obj.evaluated_get(dg).matrix_world == Matrix.Identity(4):
            return verts, BVHTree.FromObject(obj, dg), []
    pv, pf = [], []
    for o in pieces:
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        base = len(pv)
        pv += [ev.matrix_world @ v.co for v in me.vertices]
        pf += [tuple(base + i for i in p.vertices) for p in me.polygons if p.material_index not in SEE[o.name]]
        ev.to_mesh_clear()
    return verts, BVHTree.FromPolygons(pv, pf), pv


def set_clip(act):
    arm.animation_data.action = act
    if hasattr(arm.animation_data, "action_slot") and act.slots:
        try:
            arm.animation_data.action_slot = act.slots[0]
        except Exception:   # noqa: BLE001
            pass
    return (int(x) for x in act.frame_range)


def held_check():
    """A held thing (job "held": {"skip": the holding arm's bones, "fore", "hips": those bones' names in either naming, "shield": bool}):
    where the body (not the arm holding it) has gone into it — a shield: or through it, to its front — or it into the
    body (a blade through a leg), in each clip's frames, and how far it would have to move out along its face for none of it to (a shield: also the frames it faces
    the body). The face: the thing's thinnest axis, away from the arm. Per clip {worst_frame, through (vertices),
    need (the shift, metres), facing (frames)}."""
    h = job["held"]
    skip = set(h.get("skip") or [])
    hips = next((arm.pose.bones[n] for n in h.get("hips") or [] if n in arm.pose.bones), None)   # either naming
    fore = next((arm.pose.bones[n] for n in h.get("fore") or [] if n in arm.pose.bones), None)
    keep = []   # per body object: the vertices that count (their strongest bone not the holding arm's)
    for o in body:
        names = {g.index: g.name for g in o.vertex_groups}
        ks = []
        for v in o.data.vertices:
            g = max(v.groups, key=lambda x: x.weight, default=None)
            if g is None or names.get(g.group) not in skip:
                ks.append(v.index)
        keep.append(ks)

    kept_faces = []   # per body object: its faces all of whose corners count (the holding hand round a grip is not)
    for o, ks in zip(body, keep):
        kk = set(ks)
        kept_faces.append([tuple(pl.vertices) for pl in o.data.polygons if all(v in kk for v in pl.vertices)])

    def in_body(verts, pv):   # which of the thing's points are inside the body (a blade through a leg)
        pts, faces = [], []
        for vs, fs in zip(verts, kept_faces):
            base = len(pts)
            pts += [p for p, _ in vs]
            faces += [tuple(base + i for i in f) for f in fs]
        if not faces:
            return []
        bt = BVHTree.FromPolygons(pts, faces)
        up = Vector((0, 0, 1))
        out = []
        for i, p in enumerate(pv):
            hit = bt.ray_cast(p, up, 10.0)
            if hit[0] is not None and hit[1].dot(up) > 0 and bt.find_nearest(p)[3] > tol:   # inside: going out meets the skin first
                out.append(i)
        return out

    def frame_state():
        verts, tree, pv = snapshot()
        frame_state.pv = pv
        P = np.array([[p.x, p.y, p.z] for p in pv])
        c = P.mean(axis=0)
        w, V = np.linalg.eigh(np.cov((P - c).T))
        A = Vector(V[:, 0])   # its thinnest axis: the face
        W = arm.matrix_world
        if fore is not None:   # away from the arm holding it
            j = W @ fore.head
            if A.dot(Vector(c) - j) < 0:
                A = -A
        return verts, tree, Vector(c), A, float(np.sqrt(w[-1]) * 2.5)

    def need_at(tree, p, A, far):   # how far the thing must move along A for p to be behind it, or None
        hit = tree.ray_cast(p, -A, far)
        if hit[0] is None:
            return None
        if hit[1].dot(A) < 0:   # inside it
            return hit[3]
        if not h.get("shield"):   # a blade's flat: the body beside it is not in it
            return None
        d = hit[3]   # in front of it: on through it
        q = hit[0] - A * e
        for _ in range(8):
            nh = tree.ray_cast(q, -A, far)
            if nh[0] is None:
                return None
            d += nh[3] + e
            if nh[1].dot(A) < 0:
                return d
            q = nh[0] - A * e
        return None

    # unlike a worn piece, a held one is placed by its sliders: what is wrong at rest counts too
    arm.animation_data_create()
    arm.animation_data.action = None
    for pb in arm.pose.bones:
        pb.matrix_basis.identity()
    bpy.context.view_layer.update()
    rest = frame_state()
    rest_pv = list(frame_state.pv)
    e = 1e-4 * rest[4]
    zs = [p.z for vs in rest[0] for p, _ in vs]
    tol = .005 * (max(zs) - min(zs))   # a strap lying close on the body grazes it as the body moves: only deeper counts
    clips, out_pts, need_all = [], set(), []
    step = max(1, int(job.get("step", 3)))
    for act in actions:
        if any(act.name.lower().startswith(x + "_") for x in job.get("skip_clips") or []):   # (another weapon's clip)
            continue
        f0, f1 = set_clip(act)
        worst, need, facing = (0, f0), 0.0, 0
        for f in range(f0, f1 + 1, step):
            bpy.context.scene.frame_set(f)
            verts, tree, c, A, size = frame_state()
            if h.get("shield") and hips is not None and A.dot(c - arm.matrix_world @ hips.head) < 0:
                facing += 1
            n, fn = 0, 0.0
            for oi, ks in enumerate(keep):
                for vi in ks:
                    p = verts[oi][vi][0]
                    if (p - c).length > size:
                        continue
                    d = need_at(tree, p, A, .3 * size)
                    if d is None or d < tol:
                        continue
                    n += 1
                    fn = max(fn, d)
                    co = body[oi].data.vertices[vi].co
                    out_pts.add((round(co.x, 4), round(co.z, 4), round(-co.y, 4)))
            inside = in_body(verts, frame_state.pv)
            n += len(inside)
            for i in inside:   # marked where the thing is at rest (glTF axes)
                q = rest_pv[i]
                out_pts.add((round(q.x, 4), round(q.z, 4), round(-q.y, 4)))
            if n > worst[0]:
                worst = (n, f)
            need = max(need, fn)
        need_all.append(need)
        clips.append({"clip": act.name, "frames": [f0, f1], "worst_frame": worst[1], "through": worst[0],
                      "need": round(need, 4), "facing": facing})
    report = {"inputs": job.get("inputs"), "held": True, "clips": clips, "need": round(max(need_all, default=0), 4),
              "points": [list(x) for x in sorted(out_pts)][:3000]}
    Path(job["out"]).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("WEAR_QA_OK " + json.dumps({k: report[k] for k in ("clips", "need")}), flush=True)
    sys.exit(0)


if job.get("held"):
    held_check()

# at rest: what the piece covers, what the mask takes away
arm.animation_data_create()
arm.animation_data.action = None
for pb in arm.pose.bones:
    pb.matrix_basis.identity()
bpy.context.view_layer.update()
verts0, tree0, pv0 = snapshot()
lo = Vector((min(p[i] for p in pv0) for i in range(3)))
hi = Vector((max(p[i] for p in pv0) for i in range(3)))
size = (hi - lo).length
reach, depth, e, far = .06 * size, .08 * size, 1e-4 * size, .1 * size   # far: the mask's own reach (body_mask)


def poked(tree, p, n):   # the piece behind the skin and not in front of it: the skin has come out
    return tree.ray_cast(p - n * e, -n, depth)[0] is not None and tree.ray_cast(p + n * e, n, reach)[0] is None


# only what is right at rest is watched: what goes wrong in motion is the piece's, not the fit's
covered, hidden = [], []   # (object, vertex)
for oi, (o, vs) in enumerate(zip(body, verts0)):
    me = o.data
    for vi, (p, n) in enumerate(vs):
        if not all(lo[i] - far <= p[i] <= hi[i] + far for i in range(3)):
            continue
        if mask and any(k in mask for k in masks.candidates(me.vertices[vi].co)):
            if tree0.ray_cast(p + n * e, n, far)[0] is not None:
                hidden.append((oi, vi))
        elif tree0.ray_cast(p + n * e, n, reach)[0] is not None and not poked(tree0, p, n):
            covered.append((oi, vi))

# Separate rim crossings from the centre of a plate.
from mathutils.kdtree import KDTree
free = [(oi, vi) for oi, vs in enumerate(verts0) for vi, (p, n) in enumerate(vs)
        if all(lo[i] - far <= p[i] <= hi[i] + far for i in range(3))]
cov_set = set(covered) | set(hidden)
free = [x for x in free if x not in cov_set]
kd = KDTree(max(1, len(free)))
for k, (oi, vi) in enumerate(free):
    kd.insert(verts0[oi][vi][0], k)
kd.balance()
edge_r = .025 * size
edge = {x for x in covered if free and kd.find(verts0[x[0]][x[1]][0])[2] < edge_r}

sample = [[] for _ in body]
for oi, vi in cov_set:
    sample[oi].append(vi)
core = masks.supported(body, set(covered) - edge, job["motion"]) if job.get("motion") else set()
original = masks.apply_press(body, press)
print("QA_MASK", len(mask), len(original), conflicts, flush=True)
step = max(1, int(job.get("step", 1)))
clips, out_pts, worst_mid, hole_pts = [], set(), {}, set()
for act in actions:
    f0, f1 = set_clip(act)
    worst = (0, f0, 0, 0)   # pokes in the middle, frame, holes, pokes by the edge
    holes_max, hole_frame, edge_max, edge_frame = 0, f0, 0, f0
    for f in sorted(set(range(f0, f1 + 1, step)) | {f1}):
        bpy.context.scene.frame_set(f)
        verts, tree, _ = snapshot(sample)
        if core:
            masks.retain(core, verts, tree, reach)
        pokes = []
        for oi, vi in covered:
            if poked(tree, *verts[oi][vi]):
                pokes.append((oi, vi))
        # (a hole: hidden skin with the piece neither in front of it nor behind it - one that came out through the piece is
        # not drawn, the piece behind it is seen: no hole; counted so, a mask hiding more read as more holes)
        hl = [(oi, vi) for oi, vi in hidden if tree.ray_cast(verts[oi][vi][0] + verts[oi][vi][1] * e, verts[oi][vi][1], far)[0] is None
              and not poked(tree, *verts[oi][vi])]
        holes = len(hl)
        for oi, vi in hl:
            c = original.get((oi, vi), body[oi].data.vertices[vi].co)
            hole_pts.add((round(c.x, 4), round(c.z, 4), round(-c.y, 4)))
        if holes > holes_max:
            holes_max, hole_frame = holes, f
        mid = [x for x in pokes if x not in edge]
        if len(pokes) - len(mid) > edge_max:
            edge_max, edge_frame = len(pokes) - len(mid), f
        if len(mid) > worst[0] or (worst[0] == 0 and len(pokes) - len(mid) > worst[3]):
            worst = (len(mid), f, holes, len(pokes) - len(mid))
            if mid:
                worst_mid[act.name] = (f, [verts[oi][vi] for oi, vi in mid])
        for oi, vi in pokes:
            c = original.get((oi, vi), body[oi].data.vertices[vi].co)   # the rest position, glTF axes, mesh-local as the editor's
            out_pts.add((round(c.x, 4), round(c.z, 4), round(-c.y, 4)))
    n_mid = max(1, len(covered) - len(edge))
    clips.append({"clip": act.name, "frames": [f0, f1], "worst_frame": worst[1], "pokes": worst[0], "edge_pokes": edge_max,
                  "edge_frame": edge_frame, "hole_frame": hole_frame,
                  "poke_share": round(worst[0] / n_mid, 4), "edge_share": round(edge_max / max(1, len(edge)), 4),
                  "holes": holes_max, "hole_share": round(holes_max / max(1, len(hidden)), 4)})
shots = []
if job.get("shots", True) and worst_mid:
    import wear_qa_shots
    shots = wear_qa_shots.render(job, worst_mid, clips, body, pieces, actions, set_clip, size)
report = {"inputs": job.get("inputs"), "shifted": len(original), "conflicts": conflicts, "covered": len(covered), "edge": len(edge), "hidden": len(hidden), "clips": clips, "shots": shots,
          "points": [list(x) for x in sorted(out_pts)][:3000], "hole_points": [list(x) for x in sorted(hole_pts)][:3000]}
if job.get("motion"):
    report["interior"] = masks.interior(body, core, original)
Path(job["out"]).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print("WEAR_QA_OK " + json.dumps({k: report[k] for k in ("covered", "hidden", "clips")}), flush=True)
