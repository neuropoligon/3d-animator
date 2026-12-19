"""Blender side of the «Improve» step (model_improve.py): one Blender run for the steps that need it.

blender -b --factory-startup -P blender_improve.py -- <in.glb> <out> [bake=<dense.ply>] [sym=pos|neg] [uv=<npz>]
                                                     [size=2048] [cage=0.004] [ray=0.012]
  bake  (D) the dense mesh's relief baked into a tangent-space normal map of the model's own unwrap (Cycles on the CPU,
        selected -> active; cage / ray in parts of the model's size), hooked into its material
  uv    (F) a clear unwrap: each face's piece (uv=<npz>: the pieces' face centres and labels, model_improve.uv_parts)
        cut between the pieces and where the surface folds back (a hem: over 155 degrees), unwrapped (angle based; uvmethod=MINIMUM_STRETCH for SLIM) - squeezed or folded runs (a skirt over the legs) cut off
        into pieces of their own and unwrapped again -, scales evened, each piece turned upright (the model's up
        along the picture's up; a sole: its toes up), packed without turning; the textures baked across
  sym   (C) the mirror plane x = x0 found from the mesh (each vertex's mirror image against its nearest vertex,
        golden-section), the model moved so it is x = 0, then Symmetrize keeping the +X half (pos: the model's own left)
        or the -X half (neg); the mirrored half takes the kept half's UVs, so its texture (and normal map) too
  fingers (G) the fingers cut apart (fingers=<npz>: model_improve.finger_cutter's slabs - V, F, per gap its frame and
        middle line): the model's seam-split vertices joined, the slabs taken away (Boolean, exact; the new walls
        marked by a material of their own), each gap's side unwrapped flat on the gap's plane at the texture's own
        density and laid where the atlas is empty; walls=<npy>: the walls' triangle centres (glTF) for the fill
        with model_improve.finger_rounds's rh: the fingers (the pieces past the webs) rounded - round_enough=0.15
        (how boxy a finger must be), round_relax=3,2, round_unfold=1, round_debug=<npy> (the turned faces)
  -> <out> GLB (its pictures as they were, the baked normal map added)
blender ... -- <in.glb> <prefix> render=back,left,right,top [w=864] [h=1152]
                                  render=head_front,head_left,... frame=<x,y,z (glTF),side> [shape=1: also <prefix>_<view>_shape.png, grey]
  (E) the model in EEVEE under Blender's courtyard light, orthographic, framed by its own bounds like the app's
  previews -> <prefix>_<view>.png
Prints IMPROVE_OK {json} at the end."""
import json
import math
import os
import sys
import time

import bpy
from mathutils import Vector
from mathutils.kdtree import KDTree

argv = sys.argv[sys.argv.index("--") + 1:]
src, out = argv[:2]
opt = dict(a.split("=", 1) for a in argv[2:] if "=" in a)
T = {}
t0 = time.time()
bpy.ops.wm.read_factory_settings(use_empty=True)   # (the factory scene's cube, camera and light out of the export)
sc = bpy.context.scene
bpy.ops.import_scene.gltf(filepath=src)
for o in sc.objects:   # Godot's collision proxies (<name>-colonly / -convcolonly): not the model
    if o.type == "MESH" and "colonly" in o.name.lower():
        o.hide_render = True
meshes = [o for o in sc.objects if o.type == "MESH" and not o.hide_render]
info = {}


def bounds(objs):
    dg = bpy.context.evaluated_depsgraph_get()
    pts = []
    for o in objs:
        ev = o.evaluated_get(dg)
        pts += [ev.matrix_world @ v.co for v in ev.to_mesh().vertices]
        ev.to_mesh_clear()
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return lo, hi


if "render" in opt:
    W, H = int(opt.get("w", 864)), int(opt.get("h", 1152))
    sc.render.resolution_x, sc.render.resolution_y = W, H
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.type = "ORTHO"
    world = bpy.data.worlds.new("hdri")
    world.use_nodes = True
    nt = world.node_tree
    bg = next(n for n in nt.nodes if n.type == "BACKGROUND")
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    env.image = bpy.data.images.load(os.path.join(os.path.dirname(bpy.app.binary_path), "%d.%d" % bpy.app.version[:2],
                                                  "datafiles", "studiolights", "world", "courtyard.exr"))
    nt.links.new(env.outputs["Color"], bg.inputs["Color"])
    flat = nt.nodes.new("ShaderNodeBackground")
    flat.inputs["Color"].default_value = (0.16, 0.16, 0.16, 1)
    lp = nt.nodes.new("ShaderNodeLightPath")
    mix = nt.nodes.new("ShaderNodeMixShader")
    wo = next(n for n in nt.nodes if n.type == "OUTPUT_WORLD")
    nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs[0])
    nt.links.new(bg.outputs[0], mix.inputs[1])
    nt.links.new(flat.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], wo.inputs["Surface"])
    sc.world = world
    engines = [i.identifier for i in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    sc.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines else "BLENDER_EEVEE"
    sc.view_settings.view_transform = "Standard"
    try:
        sc.eevee.taa_render_samples = 32
    except AttributeError:
        pass
    lo, hi = bounds(meshes)
    c = (lo + hi) / 2
    side_scale = max(hi.z - lo.z, max(hi.x - lo.x, hi.y - lo.y) * H / W) * 1.08
    # (from above: the head and the shoulders framed - 45 % of the height across, the arms cut - so the crown is big)
    big = max(W, H)
    top_scale = max(0.45 * (hi.z - lo.z) * big / W, (hi.y - lo.y) * big / H) * 1.08
    done = []
    for view in opt["render"].split(","):
        if view == "top":   # (looking down; the picture's up is the model's back, its right the model's left)
            cam.location = c + Vector((0.0, 0.0, 10.0))
            cam.rotation_euler = (0.0, 0.0, 0.0)
            cam.data.ortho_scale = top_scale
        elif view == "free":   # (a close-up framed by the user: its axes and middle in glTF, the side)
            from mathutils import Matrix
            f = [float(x) for x in opt["free"].split(",")]
            gl = lambda a: Vector((a[0], -a[2], a[1]))   # noqa: E731  (glTF -> Blender)
            dd, rr, uu, cc = gl(f[0:3]), gl(f[3:6]), gl(f[6:9]), gl(f[9:12])
            cam.location = cc + dd * 10
            cam.rotation_euler = Matrix((rr, uu, dd)).transposed().to_euler()
            cam.data.ortho_scale = f[12]
        elif view.startswith("head_"):   # (the head close up: the frame Python gives - its middle (glTF), the side)
            fx, fy, fz, fs = (float(x) for x in opt["frame"].split(","))
            ch = Vector((fx, -fz, fy))
            yaw = {"head_front": 0, "head_back": 180, "head_left": 90, "head_right": -90}[view]
            r = math.radians(yaw)
            cam.location = ch + Vector((math.sin(r), -math.cos(r), 0.0)) * 10
            cam.rotation_euler = (math.radians(90), 0, r)
            cam.data.ortho_scale = fs
        else:
            yaw = {"front": 0, "back": 180, "left": 90, "right": -90}[view]
            r = math.radians(yaw)
            cam.location = c + Vector((math.sin(r), -math.cos(r), 0.0)) * 10
            cam.rotation_euler = (math.radians(90), 0, r)
            cam.data.ortho_scale = side_scale
        cam.data.clip_end = 100
        sc.render.filepath = f"{out}_{view}.png"
        bpy.ops.render.render(write_still=True)
        if "shape" in opt:   # (the same view, the shape alone: plain grey - where the surface really has a feature)
            if "shape_mat" not in bpy.data.materials:
                gm = bpy.data.materials.new("shape_mat")
                gm.use_nodes = True
                gb = next(n for n in gm.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
                gb.inputs["Base Color"].default_value = (0.55, 0.55, 0.55, 1)
                gb.inputs["Roughness"].default_value = 0.7
            bpy.context.view_layer.material_override = bpy.data.materials["shape_mat"]
            sc.render.filepath = f"{out}_{view}_shape.png"
            bpy.ops.render.render(write_still=True)
            bpy.context.view_layer.material_override = None
        done.append(view)
    print("IMPROVE_OK" + json.dumps({"rendered": done, "seconds": round(time.time() - t0, 1)}))
    raise SystemExit(0)

ob = meshes[0]
if len(meshes) > 1:
    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.join()
me = ob.data

if "fingers" in opt:   # ---- G: the fingers cut apart
    import collections
    import bmesh
    import numpy as np
    t = time.time()
    z = np.load(opt["fingers"])

    def gl(p):   # (glTF: y up -> Blender: z up)
        return Vector((float(p[0]), -float(p[2]), float(p[1])))
    wall_mat = bpy.data.materials.new("finger_wall")

    def closed(name, V, F):
        m_ = bpy.data.meshes.new(name)
        m_.from_pydata([tuple(gl(p)) for p in V], [], [tuple(int(i) for i in f) for f in F])
        m_.update()
        b_ = bmesh.new()
        b_.from_mesh(m_)
        bmesh.ops.recalc_face_normals(b_, faces=b_.faces)
        b_.to_mesh(m_)
        b_.free()
        m_.materials.append(wall_mat)
        o_ = bpy.data.objects.new(name, m_)
        sc.collection.objects.link(o_)
        return o_

    def boolean(target, tool, op="DIFFERENCE", hole=False, guard=False, solver="EXACT"):
        """the Boolean applied; with guard (the model itself) a cut that throws most of it away (the exact solver
        misled) is undone -> whether it held"""
        before = len(target.data.polygons)
        keep = target.data.copy() if guard else None
        md = target.modifiers.new("b", "BOOLEAN")
        md.operation, md.object, md.solver, md.material_mode = op, tool, solver, "TRANSFER"
        if hole:
            md.use_hole_tolerant = True
        bpy.ops.object.select_all(action="DESELECT")
        bpy.context.view_layer.objects.active = target
        target.select_set(True)
        bpy.ops.object.modifier_apply(modifier=md.name)
        if keep is not None:
            if len(target.data.polygons) < 0.6 * before:
                broken = target.data
                target.data = keep
                bpy.data.meshes.remove(broken)
                return False
            bpy.data.meshes.remove(keep)
        return True

    cutters, bad_pieces, turned_pieces, open_pieces = [], [], [], []
    if "piece_V" in z.files and len(z["piece_role"]):   # (the fingers as tubes: per gap its hull less its two tubes)
        PV, PF, Pof = z["piece_V"], z["piece_F"], z["piece_of"]
        objs = {}
        for k in range(len(z["piece_role"])):
            fk = PF[Pof == k]
            used = np.unique(fk)
            remap = {int(u): i for i, u in enumerate(used)}
            objs[k] = closed(f"finger_piece_{k}", PV[used], [[remap[int(i)] for i in f] for f in fk])
        for g in sorted(set(int(x) for x in z["piece_gap"])):   # (a hand: its slots' pieces joined, its fingers' tubes taken out)
            ks = [k for k in objs if int(z["piece_gap"][k]) == g]
            hulls = [objs[k] for k in ks if int(z["piece_role"][k]) == 0]
            if not hulls:
                continue
            cut = hulls[0]
            nf = len(cut.data.polygons)
            # (the hand's volume from its grid: dense - thinned, its shape kept, before the cut; for fingers built anew
            # it is a few plain slopes, most of them inside the new fingers)
            lim = int(opt.get("cutfaces", 40000 if "nf_V" in z.files else 160000))
            if nf > lim:
                dm = cut.modifiers.new("d", "DECIMATE")
                dm.ratio = lim / nf
                bpy.ops.object.select_all(action="DESELECT")
                bpy.context.view_layer.objects.active = cut
                cut.select_set(True)
                bpy.ops.object.modifier_apply(modifier=dm.name)
            for h in hulls[1:]:
                boolean(cut, h, "UNION")
                bpy.data.objects.remove(h)
            # each finger's tube: its segments joined (piece_finger), then taken out of the hand's piece once
            fins = {}
            for k in ks:
                if int(z["piece_role"][k]):
                    fins.setdefault(int(z["piece_finger"][k]) if "piece_finger" in z.files else k, []).append(objs[k])
            for segs in fins.values():
                tube = segs[0]
                for o_ in segs[1:]:
                    boolean(tube, o_, "UNION")
                    bpy.data.objects.remove(o_)
                boolean(cut, tube)
                bpy.data.objects.remove(tube)
            # (a piece the Boolean made inside out takes the hand away, or leaves its wedge standing: turned right; one
            # not quite closed is still cut with, «hole tolerant» - the model's guard undoes a cut that goes wrong)
            cb = bmesh.new()
            cb.from_mesh(cut.data)
            if not cb.faces:
                cb.free()
                bad_pieces.append(g)
                bpy.data.objects.remove(cut)
                continue
            if any(not e.is_manifold for e in cb.edges):
                open_pieces.append(g)
            if cb.calc_volume(signed=True) < 0:
                bmesh.ops.reverse_faces(cb, faces=cb.faces)
                cb.to_mesh(cut.data)
                turned_pieces.append(g)
            cb.free()
            cutters.append(cut)
    else:
        cutters.append(closed("finger_cutter", z["V"], z["F"]))
    mw = ob.matrix_world
    sz = max((mw @ Vector(a) - mw @ Vector(b)).length for a in ob.bound_box for b in ob.bound_box)
    bm = bmesh.new()   # (one surface where the glTF split its vertices along the UV seams: the cut closes)
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6 * sz / max(mw.to_scale()))
    # ---- the knuckles and the tendons (finger_build.py's rl_*), before any cut - on the hand as it came: behind each
    # finger's base the hand's own skin is raised, a bump where the knuckle is and from it a narrow ridge toward the
    # wrist, fading out. The skin there is made denser first (a generator's hand has faces a few millimetres across);
    # its unwrap and picture are its own - only the points move, along the hand's «up». The cut then goes through it
    relief = None
    if "rl_Q" in z.files and len(z["rl_Q"]) and opt.get("relief", "1") != "0":
        RQ, RS, RSK, RR, RUP = z["rl_Q"], z["rl_S"], z["rl_sk"], z["rl_r"], z["rl_up"]
        k_amp, t_amp = (float(x) for x in z["rl_amp"])
        k_amp, t_amp = k_amp * float(opt.get("knuckles_k", 1.0)), t_amp * float(opt.get("tendons_k", 1.0))
        Mr = np.array(mw)
        Mri = np.linalg.inv(Mr)

        def field(G):
            """-> how far each point (glTF) is raised, along which direction"""
            amp, upv = np.zeros(len(G)), np.zeros((len(G), 3))
            for k in range(len(RQ)):
                Q, S_, r0, sk = RQ[k], RS[k], float(RR[k]), float(RSK[k])
                box = (G > Q.min(0) - 1.5 * r0).all(1) & (G < Q.max(0) + 1.5 * r0).all(1)
                ids = np.nonzero(box)[0]
                if not len(ids):
                    continue
                P_ = G[ids]
                dmin, sv = np.full(len(ids), np.inf), np.zeros(len(ids))
                for j in range(len(Q) - 1):
                    ab = Q[j + 1] - Q[j]
                    tt = np.clip((P_ - Q[j]) @ ab / max(float(ab @ ab), 1e-12), 0, 1)
                    dd = np.linalg.norm(P_ - (Q[j] + tt[:, None] * ab), axis=1)
                    m = dd < dmin
                    dmin[m], sv[m] = dd[m], S_[j] + tt[m] * (S_[j + 1] - S_[j])
                lt = sk - float(S_[0])
                q0 = np.clip((sv - S_[0] - 0.05 * lt) / (0.4 * lt), 0, 1)
                tend = q0 * q0 * (3 - 2 * q0)
                a_ = r0 * (t_amp * tend * np.exp(-(dmin / (0.24 * r0)) ** 2)
                           + k_amp * np.exp(-((sv - sk) / (0.8 * r0)) ** 2) * np.exp(-(dmin / (0.7 * r0)) ** 2))
                a_[a_ < 0.005 * r0] = 0.0      # (a ridge's far skirt is nothing: the skin there is left as it is)
                m = a_ > amp[ids]
                amp[ids[m]] = a_[m]
                upv[ids[m]] = RUP[k]
            return amp, upv

        def gl_of():
            L_ = np.array([v.co[:] for v in bm.verts], float).reshape(-1, 3)
            W_ = L_ @ Mr[:3, :3].T + Mr[:3, 3]
            return np.stack([W_[:, 0], W_[:, 2], -W_[:, 1]], 1)
        fine = 0.12 * float(np.mean(RR)) / max(mw.to_scale())
        cuts_made = 0
        for _ in range(5):   # (the longest edges in the raised places halved, again and again)
            bm.verts.ensure_lookup_table()
            bm.verts.index_update()
            G_ = gl_of()
            ev = np.array([[e.verts[0].index, e.verts[1].index] for e in bm.edges], np.int64).reshape(-1, 2)
            el = np.linalg.norm(G_[ev[:, 0]] - G_[ev[:, 1]], axis=1)
            cand = np.nonzero(el > fine * max(mw.to_scale()))[0]
            # (an edge is in a raised place by its ends or by any point along it: a tendon's ridge is narrower than a
            # generator's face - a long edge crossing it has both ends outside, and left whole it stood out as a shard)
            hot_e = np.zeros(len(cand), bool)
            for t_ in (0.0, 0.25, 0.5, 0.75, 1.0):
                hot_e |= field(G_[ev[cand, 0]] * (1 - t_) + G_[ev[cand, 1]] * t_)[0] > 0.02 * float(np.mean(RR))
            bm.edges.ensure_lookup_table()
            long_ = [bm.edges[int(i)] for i in cand[hot_e]]
            if not long_:
                break
            # (use_single_edge: a triangle with one edge halved becomes two triangles - left as it was it is a four-
            # cornered face with three corners in a line, and triangulating that gave faces of no area: 56 open edges,
            # and the Booleans after it tore the surface)
            bmesh.ops.subdivide_edges(bm, edges=long_, cuts=1, use_single_edge=True, use_grid_fill=True)
            bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
            cuts_made += len(long_)
        bm.verts.ensure_lookup_table()
        bm.verts.index_update()
        bm.normal_update()
        G = gl_of()
        amp, upv = field(G)
        moved, raised_v = 0, []
        for v in bm.verts:
            a_ = amp[v.index]
            if a_ <= 0:
                continue
            nw = (mw.to_3x3() @ v.normal).normalized()
            facing = float(np.array([nw.x, nw.z, -nw.y]) @ upv[v.index])
            if facing < 0.25:   # (the back of the hand only: not its side, not the palm)
                continue
            g = G[v.index] + upv[v.index] * a_ * min(1.0, (facing - 0.25) / 0.35)
            v.co = Vector(np.array([g[0], -g[2], g[1]]) @ Mri[:3, :3].T + Mri[:3, 3])
            moved += 1
            raised_v.append(v)
        if raised_v:   # (evened out a little: the ridges stay, the facets of the old faces under them go)
            bmesh.ops.smooth_vert(bm, verts=raised_v, factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
            bmesh.ops.smooth_vert(bm, verts=raised_v, factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
        relief = {"raised": moved, "edges_cut": cuts_made}
    open_edges = sum(1 for e in bm.edges if not e.is_manifold)
    bm.to_mesh(me)
    from mathutils.bvhtree import BVHTree
    bm.normal_update()
    orig = BVHTree.FromBMesh(bm)   # (the surface before the cut: a wall the cut made out of it is junk - below)
    src_bm = bm   # (kept: its faces' UVs for the walls that only graze the skin - below)
    src_bm.faces.ensure_lookup_table()
    keep_mat = collections.Counter(p.material_index for p in me.polygons).most_common(1)[0][0] if me.polygons else 0
    undone = []
    for i_, co in enumerate(cutters):   # (one at a time: a hand's piece, or the gaps' slabs)
        if not boolean(ob, co, hole=bool(open_edges) or bool(open_pieces), guard=True):   # (holes: the exact solver told to take them as closed)
            # a surface that is no closed solid (a kit's glove of plates: 4360 faces -> 5 by the exact solver) is cut
            # by the float one, which takes it face by face (4360 -> 4482: the slots cut)
            fl = next((i.identifier for i in bpy.types.BooleanModifier.bl_rna.properties["solver"].enum_items
                       if i.identifier in ("FLOAT", "FAST")), None)
            if not (fl and boolean(ob, co, guard=True, solver=fl)):
                undone.append(i_)
        bpy.data.objects.remove(co)
    me = ob.data   # (a cut undone put the kept copy in its place: the mesh it had is gone - «Invalid Mesh pointer»)
    slot = next((i for i, s in enumerate(ob.material_slots) if s.material == wall_mat), None)
    junk = grazed = 0
    if slot is not None:
        # a cutter's faces OUT of the body that stayed as walls (a piece the Boolean took inside out; a mesh with holes
        # cut «hole tolerant») - a wedge stood on hero_goblin's fingers where the slot's piece reached over them. A wall
        # the cut really makes lies inside the old surface: the ones over it (past a millimetre or so) go
        tol = 6e-4 * sz / max(mw.to_scale())
        jb = bmesh.new()
        jb.from_mesh(me)
        out_f = []
        for f in jb.faces:
            if f.material_index != slot:
                continue
            c = f.calc_center_median()
            loc, nrm, _, dist = orig.find_nearest(c)
            if loc is not None and (c - loc).dot(nrm) > tol:
                out_f.append(f)
        if out_f:
            bmesh.ops.delete(jb, geom=out_f, context="FACES")
            loose = [v for v in jb.verts if not v.link_faces]
            if loose:
                bmesh.ops.delete(jb, geom=loose, context="VERTS")
            jb.to_mesh(me)
        junk = len(out_f)
        jb.free()
        # a wall that only grazes the skin (the cut's surface all but on the old one, facing as it does: the thin
        # ragged strips along a slot's rim on the back of the fingers) is the skin again - its material and its UVs
        # the uncut surface's under it (from the face nearest its middle, so a strip never spans an atlas seam)
        from mathutils.geometry import barycentric_transform
        tol_s = 4e-4 * sz / max(mw.to_scale())
        sb = bmesh.new()
        sb.from_mesh(me)
        sb.normal_update()
        suv = sb.loops.layers.uv.active
        ouv = src_bm.loops.layers.uv.active
        for f in sb.faces:
            if f.material_index != slot or suv is None or ouv is None:
                continue
            loc, nrm, fi, _ = orig.find_nearest(f.calc_center_median())
            if loc is None or f.normal.dot(nrm) < 0.6:
                continue
            if any(orig.find_nearest(v.co)[3] > tol_s for v in f.verts):
                continue
            of = src_bm.faces[fi]
            if len(of.verts) != 3:
                continue
            a, b, c = (x.vert.co for x in of.loops)
            ua, ub, uc = (Vector((*x[ouv].uv, 0.0)) for x in of.loops)
            for l in f.loops:
                l[suv].uv = barycentric_transform(l.vert.co, a, b, c, ua, ub, uc).to_2d()
            f.material_index = of.material_index
            grazed += 1
        if grazed:
            sb.to_mesh(me)
        sb.free()
    src_bm.free()
    # ---- the fingers built anew (finger_build.py, nf_*): the cut took the old ones off the hand - each hand's new
    # fingers (closed, reaching into the palm) are joined to it (Boolean union: the seam is where they come out of the
    # hand); a union that goes wrong leaves them as closed pieces of their own standing in the hand. Their faces carry
    # their place on the finger in the unwrap for now (u: finger * 1000 + row, v: column) - the tiles are laid below
    new_mat, union = None, None
    if "nf_V" in z.files and len(z["nf_V"]):
        new_mat = bpy.data.materials.new("finger_new")
        uvname = me.uv_layers.active.name if me.uv_layers.active else "UVMap"
        NV, NF, NC, NOF = z["nf_V"], z["nf_F"], z["nf_C"], z["nf_of"]
        union = {"joined": 0, "apart": 0}
        tb_ = bmesh.new()   # (how open the surface is after the cut: a union must not open it further)
        tb_.from_mesh(me)
        bmesh.ops.remove_doubles(tb_, verts=tb_.verts, dist=1e-6 * sz / max(mw.to_scale()))
        open_cut = sum(1 for e in tb_.edges if e.is_boundary)
        tb_.free()
        union["open_cut"] = open_cut
        # (a finger at a time: by their roots two neighbours run into each other - one finger a closed piece, the
        # five together would cross themselves)
        for h in range(len(z["nf_hand"])):
            fsel = np.nonzero(NOF == h)[0]
            used = np.unique(NF[fsel][NF[fsel] >= 0])
            remap = -np.ones(len(NV), np.int64)
            remap[used] = np.arange(len(used))
            m_ = bpy.data.meshes.new(f"fingers_{h}")
            m_.from_pydata([tuple(gl(p)) for p in NV[used]], [], [tuple(int(remap[i]) for i in f if i >= 0) for f in NF[fsel]])
            m_.update()
            uv_ = m_.uv_layers.new(name=uvname)
            for pi_, pg in enumerate(m_.polygons):
                fi = int(fsel[pi_])
                for c_, li in enumerate(pg.loop_indices):
                    uv_.data[li].uv = (float(NOF[fi]) * 1000.0 + float(NC[fi][c_][0]), float(NC[fi][c_][1]))
            m_.materials.append(new_mat)
            for pg in m_.polygons:
                pg.use_smooth = True
            o_ = bpy.data.objects.new(m_.name, m_)
            sc.collection.objects.link(o_)
            keep_ = ob.data.copy()
            n_body = len(ob.data.polygons)
            good = False
            if opt.get("union", "1") != "0":
                try:
                    boolean(ob, o_, "UNION", hole=bool(open_edges))
                    si = next((i for i, s_ in enumerate(ob.material_slots) if s_.material == new_mat), None)
                    n_new = sum(1 for pg in ob.data.polygons if pg.material_index == si) if si is not None else 0
                    n_old = len(ob.data.polygons) - n_new
                    good = n_new > 0.3 * len(fsel) and n_old > 0.6 * n_body
                    if good:   # (a union that tore the surface open - an edge with one face where there was none)
                        tb_ = bmesh.new()
                        tb_.from_mesh(ob.data)
                        bmesh.ops.remove_doubles(tb_, verts=tb_.verts, dist=1e-6 * sz / max(mw.to_scale()))
                        n_open = sum(1 for e in tb_.edges if e.is_boundary)
                        good = n_open <= open_cut
                        union.setdefault("open", []).append(n_open)
                        tb_.free()
                except RuntimeError:
                    good = False
            if good:
                bpy.data.meshes.remove(keep_)
                bpy.data.objects.remove(o_)
                union["joined"] += 1
            else:   # (as it was before the union, the fingers' own closed pieces put in)
                broken = ob.data
                ob.data = keep_
                bpy.data.meshes.remove(broken)
                bpy.ops.object.select_all(action="DESELECT")
                o_.select_set(True)
                ob.select_set(True)
                bpy.context.view_layer.objects.active = ob
                bpy.ops.object.join()
                union["apart"] += 1
        me = ob.data
        slot = next((i for i, s_ in enumerate(ob.material_slots) if s_.material == wall_mat), None)
    new_slot = next((i for i, s_ in enumerate(ob.material_slots) if new_mat is not None and s_.material == new_mat), None)
    blended, folds_left = 0, 0
    if new_slot is not None and opt.get("blend", "1") != "0":
        # where a new finger comes out of the hand (the seam between its faces, the cut's walls and the old skin) the
        # surface is evened out: the cut's walls (the slopes between and behind the fingers - a grid's surface, thinned
        # and cut again: crumpled) and the points within half of a finger's radius of the seam relaxed, the nearer the
        # seam the more - the cut's edge on the old skin and the finger's root run into each other, no step, no torn rim
        jb = bmesh.new()
        jb.from_mesh(me)
        sc_ = max(mw.to_scale())
        r_f = float(np.mean(z["nf_dV"])) * int(z["nf_nth"]) / (2 * math.pi)
        bmesh.ops.dissolve_degenerate(jb, dist=0.012 * r_f / sc_, edges=jb.edges)
        bmesh.ops.triangulate(jb, faces=[f for f in jb.faces if len(f.verts) > 3])
        kind = lambda f: 2 if f.material_index == new_slot else 1 if f.material_index == slot else 0  # noqa: E731
        seam = [v for v in jb.verts if len({kind(f) for f in v.link_faces}) > 1]
        if seam:
            # (by a wall the seam is relaxed half a radius wide; where a finger's root only rises out of the old skin -
            # no wall there - a narrow band)
            walled = [v for v in seam if any(kind(f) == 1 for f in v.link_faces)]
            kds = []
            for vs in (walled, seam):
                kd = KDTree(max(len(vs), 1))
                for i, v in enumerate(vs):
                    kd.insert(v.co, i)
                kd.balance()
                kds.append(kd if vs else None)
            rad = float(opt.get("blend_r", 0.5)) * r_f / sc_
            rad_s = float(opt.get("blend_rs", 0.14)) * r_f / sc_
            reg, wts = [], []
            for v in jb.verts:
                on_wall = all(kind(f) == 1 for f in v.link_faces)
                dw = kds[0].find(v.co)[2] if kds[0] else 1e9
                ds_ = kds[1].find(v.co)[2]
                if on_wall or dw < rad or ds_ < rad_s:
                    q = 1.0 if on_wall else max(1 - dw / rad, 0.6 * (1 - ds_ / rad_s), 0.0)
                    reg.append(v)
                    wts.append(q * q * (3 - 2 * q))
            for _ in range(int(opt.get("blend_n", 24))):
                before = [v.co.copy() for v in reg]
                bmesh.ops.smooth_vert(jb, verts=reg, factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
                for v, b0, wi in zip(reg, before, wts):
                    v.co = b0 + wi * (v.co - b0)
            blended = len(reg)
            # (what is still folded there - two faces turning over 70 degrees on their edge: the Boolean's slivers
            # where a slope, a finger and the old skin meet in one corner - relaxed on, a ring round it too)
            in_reg = set(reg)
            cos_f = math.cos(math.radians(float(opt.get("blend_fold", 70))))
            for _ in range(16):
                jb.normal_update()
                bad = {v for e in jb.edges if len(e.link_faces) == 2 and e.verts[0] in in_reg and e.verts[1] in in_reg
                       and e.link_faces[0].normal.dot(e.link_faces[1].normal) < cos_f for v in e.verts}
                if not bad:
                    break
                bad |= {e.other_vert(v) for v in bad for e in v.link_edges if e.other_vert(v) in in_reg}
                bmesh.ops.smooth_vert(jb, verts=list(bad), factor=0.6, use_axis_x=True, use_axis_y=True, use_axis_z=True)
            folds_left = len(bad)
        jb.to_mesh(me)
        jb.free()
    if slot is not None and "piece_V" in z.files:   # (the tubes' walls are curved: shaded smooth, not in facets)
        for pg in me.polygons:
            if pg.material_index == slot:
                pg.use_smooth = True
    # the walls' unwrap: each gap's side flat on the gap's own plane (along it x through the hand), at the texture's
    # own density, laid where the atlas is empty (a grid of 4-pixel cells: the old pieces' triangles marked, 2 cells
    # round them kept free)
    img = None
    for s in ob.material_slots:
        if s.material and s.material.use_nodes and s.material != wall_mat:
            bsdf = next((n for n in s.material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            lk = bsdf.inputs["Base Color"].links if bsdf else []
            if lk and lk[0].from_node.type == "TEX_IMAGE" and lk[0].from_node.image:
                img = lk[0].from_node.image
                break
    W_, H_ = img.size if img else (2048, 2048)
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
    bm.faces.ensure_lookup_table()
    uvl = bm.loops.layers.uv.active
    walls = [f for f in bm.faces if slot is not None and f.material_index == slot]
    newf = [f for f in bm.faces if new_slot is not None and f.material_index == new_slot]
    rest = [f for f in bm.faces if (slot is None or f.material_index != slot) and (new_slot is None or f.material_index != new_slot)]
    T3 = np.array([[l[uvl].uv[:] for l in f.loops] for f in rest], float)   # (k, 3, 2)
    P3 = np.array([[(mw @ l.vert.co)[:] for l in f.loops] for f in rest], float)
    a3 = 0.5 * np.linalg.norm(np.cross(P3[:, 1] - P3[:, 0], P3[:, 2] - P3[:, 0]), axis=1)
    au = 0.5 * np.abs((T3[:, 1, 0] - T3[:, 0, 0]) * (T3[:, 2, 1] - T3[:, 0, 1]) - (T3[:, 2, 0] - T3[:, 0, 0]) * (T3[:, 1, 1] - T3[:, 0, 1])) * W_ * H_
    ok = (a3 > 0) & (au > 0)
    D = float(np.median(np.sqrt(au[ok] / a3[ok]))) if ok.any() else 1000.0   # (pixels per unit)
    cell = 2   # (the atlas's pieces lie close: its empty room is in narrow gaps, so a fine grid)
    gw, gh = W_ // cell, H_ // cell
    occ = np.zeros((gh, gw), bool)
    lat = np.array([(i, j, 8 - i - j) for i in range(9) for j in range(9 - i)], float) / 8
    pts = np.einsum("lk,tkc->tlc", lat, T3).reshape(-1, 2)
    occ[np.clip((pts[:, 1] * H_ / cell).astype(int), 0, gh - 1), np.clip((pts[:, 0] * W_ / cell).astype(int), 0, gw - 1)] = True
    occ = occ | np.roll(occ, 1, 0) | np.roll(occ, -1, 0) | np.roll(occ, 1, 1) | np.roll(occ, -1, 1)
    frames = [[gl(x) for x in fr] for fr in z["frames"]]   # (per gap: its start, along, through the hand, across)
    mids = [[gl(x) for x in m] for m in z["mids"]]
    groups = collections.defaultdict(list)
    for f in walls:
        c = mw @ f.calc_center_median()
        nrm = (mw.to_3x3() @ f.normal).normalized()
        k = min(range(len(mids)), key=lambda i: min((c - m).length for m in mids[i]))
        dn = nrm.dot(frames[k][3])
        groups[(k, 0 if dn > 0.5 else 1 if dn < -0.5 else 2)].append(f)
    # (the walls between the fingers are hardly seen: a little under the texture's density; each wall cut across into
    # pieces a few pixels wide along the gap - the wall's triangles run from the back to the palm - so they fit the
    # gaps between the atlas's pieces)
    D_w = D * float(opt.get("walldens", 0.7))
    strip = float(opt.get("strip", 24))   # (pixels)
    pieces = []
    for (k, side), fs in groups.items():
        o, g_, v_, n_ = frames[k]
        a_, b_ = (g_, v_) if side < 2 else (n_, v_)
        if side == 1:
            a_ = -a_
        fv = {f: (mw @ f.calc_center_median()).dot(a_) for f in fs}
        lo_v, hi_v = min(fv.values()), max(fv.values())
        nb = max(1, int(math.ceil((hi_v - lo_v) * D_w / strip)))
        bins = collections.defaultdict(list)
        for f, x in fv.items():
            bins[min(nb - 1, int((x - lo_v) / max(hi_v - lo_v, 1e-12) * nb))].append(f)
        for fl in bins.values():
            pieces.append({l: ((mw @ l.vert.co).dot(a_), (mw @ l.vert.co).dot(b_)) for f in fl for l in f.loops})
    pieces.sort(key=lambda q: -len(q))
    placed, shrunk, lost = 0, 0, 0

    def spot(h_c, w_c):
        if h_c >= gh or w_c >= gw:
            return None
        S = np.pad(occ.astype(np.int32).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
        win = S[h_c:, w_c:] - S[:-h_c, w_c:] - S[h_c:, :-w_c] + S[:-h_c, :-w_c]
        free = np.argwhere(win == 0)
        return (int(free[0][0]), int(free[0][1])) if len(free) else None

    for q in pieces:
        us = [x[0] for x in q.values()]
        vs = [x[1] for x in q.values()]
        u0, v0 = min(us), min(vs)
        dens = D_w
        got = None
        for _ in range(5):
            w_c = int(math.ceil((max(us) - u0) * dens / cell)) + 2
            h_c = int(math.ceil((max(vs) - v0) * dens / cell)) + 2
            for turn in (False, True):   # (along the atlas's rows, or turned a quarter)
                at = spot(*((w_c, h_c) if turn else (h_c, w_c)))
                if at:
                    got = (at, turn)
                    break
            if got:
                break
            dens *= 0.75
            shrunk += 1
        if not got:
            lost += len(q)
            continue
        (y0, x0), turn = got
        hh, ww = (w_c, h_c) if turn else (h_c, w_c)
        occ[max(0, y0 - 1): y0 + hh + 1, max(0, x0 - 1): x0 + ww + 1] = True
        for l, (pu, pv) in q.items():
            du, dv = (pu - u0) * dens, (pv - v0) * dens
            if turn:
                du, dv = dv, du
            l[uvl].uv = (((x0 + 1) * cell + du) / W_, ((y0 + 1) * cell + dv) / H_)
        placed += 1
    # ---- the new fingers' unwrap: by the finger's own grid (along it x round it), in tiles laid where the atlas is
    # empty - the back of a finger whole and its palm side in two halves if they fit, else cut in two again and again
    # (at a row or a column of the grid), at last made smaller
    tiles_out, tiles_lost = [], 0
    if newf:
        NU, NROWS, NDV, NFIRST = z["nf_U"], z["nf_rows"], z["nf_dV"], z["nf_first"]
        nth = int(z["nf_nth"])
        D_f = D * float(opt.get("fingerdens", float(z["nf_dens"])))

        def place(k, i0, i1, j0, j1, dens, depth=0):
            wu, wv = (NU[k][i1] - NU[k][i0]) * dens, (j1 - j0) * NDV[k] * dens
            w_c, h_c = int(math.ceil(wu / cell)) + 2, int(math.ceil(wv / cell)) + 2
            for turn in (False, True):
                at = spot(*((w_c, h_c) if turn else (h_c, w_c)))
                if at:
                    y0, x0 = at
                    hh, ww = (w_c, h_c) if turn else (h_c, w_c)
                    occ[max(0, y0 - 1): y0 + hh + 1, max(0, x0 - 1): x0 + ww + 1] = True
                    tiles_out.append({"finger": k, "i0": i0, "i1": i1, "j0": j0, "j1": j1, "x": x0, "y": y0, "turn": turn, "dens": dens})
                    return 0
            if wu >= wv and i1 - i0 >= 8:
                m = (i0 + i1) // 2
                return place(k, i0, m, j0, j1, dens, depth + 1) + place(k, m, i1, j0, j1, dens, depth + 1)
            if j1 - j0 >= 4:
                m = (j0 + j1) // 2
                return place(k, i0, i1, j0, m, dens, depth + 1) + place(k, i0, i1, m, j1, dens, depth + 1)
            if i1 - i0 >= 8:
                m = (i0 + i1) // 2
                return place(k, i0, m, j0, j1, dens, depth + 1) + place(k, m, i1, j0, j1, dens, depth + 1)
            if dens > 0.45 * D_f:
                return place(k, i0, i1, j0, j1, dens * 0.8, depth + 1)
            return 1
        q4 = nth // 4
        for k in range(len(NROWS)):
            i0, i1 = int(NFIRST[k]), int(NROWS[k]) - 1
            for j0, j1 in ((q4, nth - q4), (0, q4), (nth - q4, nth)):
                tiles_lost += place(k, i0, i1, j0, j1, D_f)
        by_f = collections.defaultdict(list)
        for t_ in tiles_out:
            by_f[t_["finger"]].append(t_)
        for f in newf:
            pr = [(l, l[uvl].uv.x, l[uvl].uv.y) for l in f.loops]
            k = int((pr[0][1] + 100.0) // 1000.0)
            i0, i1 = int(NFIRST[k]), int(NROWS[k]) - 1
            rc = [(min(max(u_ - 1000.0 * k, i0), i1), min(max(v_, 0.0), float(nth))) for _, u_, v_ in pr]
            cr, cc = sum(x[0] for x in rc) / len(rc), sum(x[1] for x in rc) / len(rc)
            t_ = next((t for t in by_f[k] if t["i0"] <= cr <= t["i1"] and t["j0"] <= cc <= t["j1"]), None)
            if t_ is None:   # (a tile that found no room: its faces on one texel of the finger's first tile, if any)
                t_ = by_f[k][0] if by_f[k] else None
                if t_ is None:
                    continue
                rc = [(t_["i0"], t_["j0"])] * len(rc)
            u0, v0 = NU[k][t_["i0"]], t_["j0"] * NDV[k]
            for (l, _, _), (r_, c_) in zip(pr, rc):
                r_ = min(max(r_, t_["i0"]), t_["i1"])
                c_ = min(max(c_, t_["j0"]), t_["j1"])
                lo_ = min(int(r_), int(NROWS[k]) - 2)
                du = (NU[k][lo_] + (NU[k][lo_ + 1] - NU[k][lo_]) * (r_ - lo_) - u0) * t_["dens"]
                dv = (c_ * NDV[k] - v0) * t_["dens"]
                if t_["turn"]:
                    du, dv = dv, du
                l[uvl].uv = (((t_["x"] + 1) * cell + du) / W_, ((t_["y"] + 1) * cell + dv) / H_)
        if opt.get("tiles"):
            with open(opt["tiles"], "w", encoding="utf-8") as fh:
                json.dump({"cell": cell, "W": W_, "H": H_, "px_per_unit": D, "tiles": tiles_out, "lost": tiles_lost}, fh)
    # ---- the fingers rounded (model_improve.finger_rounds): past the farthest web the slots part every finger from the
    # next, so each finger is a piece of the surface of its own there. A piece along the hand, about a finger wide (not
    # two fingers stuck together, not a thumb pointing elsewhere) is evened out: along its own axis in slices, each
    # slice's points pulled onto an ellipse round the slice's own middle, as wide and as thick as the slice is (no more
    # than 1.25 times thicker than wide), a little wider at the knuckles, a rounded tip - from nothing at the web to all
    # of it a fifth of the finger out. The hand is made denser there first, the surface relaxed and pulled again. The
    # texture goes with the surface: the unwrap is the one it had
    rnd = None
    if "rh" in z.files and len(z["rh"]):
        Mw = np.array(mw)
        Minv = np.linalg.inv(Mw)
        RH = z["rh"]

        def to_g(co):   # (local -> world -> glTF)
            w_ = co @ Mw[:3, :3].T + Mw[:3, 3]
            return np.stack([w_[:, 0], w_[:, 2], -w_[:, 1]], 1)

        def from_g(g):
            w_ = np.stack([g[:, 0], -g[:, 2], g[:, 1]], 1)
            return w_ @ Minv[:3, :3].T + Minv[:3, 3]

        def finger_pieces():
            """-> [(vertex indices, hand row)] - the fingers: the pieces of the surface past each hand's s_cut"""
            bm.verts.ensure_lookup_table()
            bm.verts.index_update()
            G = to_g(np.array([vv.co[:] for vv in bm.verts], float))
            hv = np.argmin(np.stack([np.linalg.norm(G - r[0:3], axis=1) for r in RH], 1), 1)
            cand = np.zeros(len(G), bool)
            for h, r in enumerate(RH):
                O, e, a, v = r[0:3], r[3:6], r[6:9], r[9:12]
                L = G - O
                s, x, y = L @ e, L @ a, L @ v
                cand |= (hv == h) & (s > r[12]) & (x > r[13]) & (x < r[14]) & (y > r[15]) & (y < r[16])
            par = list(range(len(G)))

            def root(i):
                while par[i] != i:
                    par[i] = par[par[i]]
                    i = par[i]
                return i
            for ed in bm.edges:
                i, j = ed.verts[0].index, ed.verts[1].index
                if cand[i] and cand[j]:
                    ri, rj = root(i), root(j)
                    if ri != rj:
                        par[ri] = rj
            comp = {}
            for i in np.nonzero(cand)[0].tolist():
                comp.setdefault(root(i), []).append(i)
            out = []
            for ids in comp.values():
                if len(ids) < 24:
                    continue
                ids = np.array(ids)
                r = RH[hv[ids[0]]]
                e = r[3:6]
                P = G[ids]
                c = P.mean(0)
                w_, U = np.linalg.eigh(np.cov((P - c).T))
                ax = U[:, -1] * np.sign(U[:, -1].dot(e))
                length = float(np.ptp((P - c) @ ax))
                width = float(np.ptp((P - c) @ (r[6:9] - r[6:9].dot(ax) * ax)))
                if ax.dot(e) < 0.75 or width > 1.7 * r[17] or length < 1.2 * min(width, r[17]):
                    continue   # (not a finger along the hand: two stuck together, a thumb, a scrap)
                out.append((ids, hv[ids[0]], ax))
            return G, out

        def frames_of(G, fing):
            """per finger: its axis and half-widths along a and v as smooth curves along it (a parabola through its slices'
            middles and extents - a generator's hand has a dozen points round a finger, a slice alone is noisy), the
            knuckles' bumps on them; and how square it is now (the share of its points past the web's fade that stand
            out of that ellipse by over 18 %, a box's corners: a finger already round is left as it is)"""
            res = []
            for ids, h, ax in fing:
                r = RH[h]
                a = r[6:9] - r[6:9].dot(ax) * ax
                a /= np.linalg.norm(a)
                v = np.cross(ax, a)
                Pr = G[ids] - r[0:3]
                s, X, Y = Pr @ ax, Pr @ a, Pr @ v
                s0, s1 = float(r[12]), float(s.max())
                nb = 8
                edges_ = np.linspace(s0, s1, nb + 1)
                rows = []
                for b in range(nb):
                    m = (s >= edges_[b]) & (s <= edges_[b + 1])
                    if m.sum() < 4:
                        continue
                    rows.append(((edges_[b] + edges_[b + 1]) / 2, (X[m].max() + X[m].min()) / 2, (Y[m].max() + Y[m].min()) / 2,
                                 (X[m].max() - X[m].min()) / 2, (Y[m].max() - Y[m].min()) / 2, m.sum()))
                if len(rows) < 4:
                    continue
                q = np.array(rows)
                fit = lambda col: np.polyfit(q[:, 0], q[:, col], 2, w=np.sqrt(q[:, 5]))  # noqa: E731
                sc = np.linspace(s0, s1, 24)
                xc, yc = np.polyval(fit(1), sc), np.polyval(fit(2), sc)
                ra, rt = np.polyval(fit(3), sc), np.polyval(fit(4), sc)
                ra = np.maximum(ra, 0.3 * np.median(q[:, 3]))
                rt = np.maximum(rt, 0.3 * np.median(q[:, 4]))
                rho_ = np.sqrt(((X - np.interp(s, sc, xc)) / np.interp(s, sc, ra)) ** 2 + ((Y - np.interp(s, sc, yc)) / np.interp(s, sc, rt)) ** 2)
                far_ = (s > s0 + 0.25 * (s1 - s0)) & (s < s1 - 0.15 * (s1 - s0))
                square = float((rho_[far_] > 1.18).mean()) if far_.any() else 0.0
                rt = np.minimum(rt, 1.25 * ra)
                ra = np.minimum(ra, 1.25 * rt)
                f = (sc - s0) / max(s1 - s0, 1e-9)
                bump = 1 + sum(hh * np.exp(-((f - cc) / 0.07) ** 2) for cc, hh in ((0.42, 0.06), (0.72, 0.05)))
                res.append((ids, r[0:3], ax, a, v, sc, xc, yc, ra * bump, rt * bump, s0, s1, square))
            return res

        def sstep(a0, a1, x):
            q = np.clip((x - a0) / (a1 - a0), 0, 1)
            return q * q * (3 - 2 * q)

        def pull(G, fr):
            tgt, wt = G.copy(), np.zeros(len(G))
            for ids, O, ax, a, v, sc, xc, yc, ra, rt, s0, s1, _ in fr:
                P = G[ids] - O
                s, x, y = P @ ax, P @ a, P @ v
                cx, cy = np.interp(s, sc, xc), np.interp(s, sc, yc)
                Ra, Rt = np.interp(s, sc, ra), np.interp(s, sc, rt)
                dx, dy = x - cx, y - cy
                rho = np.maximum(np.sqrt((dx / Ra) ** 2 + (dy / Rt) ** 2), 1e-6)
                ts, tx, ty = s.copy(), cx + dx / rho, cy + dy / rho
                Rc = float(min(np.interp(s1 - 0.1 * (s1 - s0), sc, ra), np.interp(s1 - 0.1 * (s1 - s0), sc, rt)))
                sk = s1 - Rc
                cap = s > sk
                if cap.any():   # (the tip: half an ellipsoid)
                    a0, b0 = np.interp(sk, sc, xc), np.interp(sk, sc, yc)
                    ra0, rt0 = np.interp(sk, sc, ra), np.interp(sk, sc, rt)
                    qs, qx, qy = s[cap] - sk, x[cap] - a0, y[cap] - b0
                    r3 = np.maximum(np.sqrt((qs / Rc) ** 2 + (qx / ra0) ** 2 + (qy / rt0) ** 2), 1e-6)
                    ts[cap], tx[cap], ty[cap] = sk + qs / r3, a0 + qx / r3, b0 + qy / r3
                w = np.clip((s - s0) / (0.2 * max(s1 - s0, 1e-9)), 0, 1)
                tgt[ids] = O + np.outer(ts, ax) + np.outer(tx, a) + np.outer(ty, v)
                wt[ids] = w
            return tgt, wt

        G0, fing = finger_pieces()
        # (the boolean's slivers along the cut lines - a fraction of a millimetre wide - collapsed first: pulled round,
        # such a face turns over and glints)
        wb0 = float(np.median(RH[:, 17]))
        if fing and wb0 > 0:
            on0 = set(int(i) for ids, _, _ in fing for i in ids)
            sc_ = max(mw.to_scale())
            short = [ed for ed in bm.edges if (ed.verts[0].index in on0 or ed.verts[1].index in on0)
                     and ed.calc_length() * sc_ < 0.06 * wb0]
            if short:
                bmesh.ops.dissolve_degenerate(bm, dist=0.06 * wb0 / sc_, edges=short)
                bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
            G0, fing = finger_pieces()
        sq = {id(x[0]): x[-1] for x in frames_of(G0, fing)}
        devs = [round(sq.get(id(f_[0]), 0.0), 3) for f_ in fing]
        ROUND_ENOUGH = float(opt.get("round_enough", 0.15))   # (the share of «corner» points that makes a finger worth it)
        fing = [f_ for f_, dv_ in zip(fing, devs) if dv_ >= ROUND_ENOUGH]
        near = set(int(i) for ids, _, _ in fing for i in ids)
        faces = [f for f in bm.faces if any(vv.index in near for vv in f.verts)]
        edges = list({ed for f in faces for ed in f.edges})
        Ev = np.array([[ed.verts[0].co[:], ed.verts[1].co[:]] for ed in edges], float).reshape(-1, 2, 3)
        el = float(np.median(np.linalg.norm(to_g(Ev[:, 0]) - to_g(Ev[:, 1]), axis=1))) if len(Ev) else 0.0
        wb = float(np.median(RH[:, 17]))
        cuts = int(np.clip(round(el / (0.2 * wb)) - 1, 0, 3)) if wb > 0 else 0
        if cuts and edges:
            bmesh.ops.subdivide_edges(bm, edges=edges, cuts=cuts, use_grid_fill=True)
            bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
        G, fing = finger_pieces() if near else (G0, [])
        fr = [x for x in frames_of(G, fing) if x[-1] >= ROUND_ENOUGH * 0.7] if fing else []
        on_f = set(int(i) for x in fr for i in x[0])
        reg = [f for f in bm.faces if any(vv.index in on_f for vv in f.verts)]
        n_before = {f: f.normal.copy() for f in reg}   # (to find the faces the pull turned over)
        moved = 0
        # (pulled, relaxed - the points spread evenly round the fingers -, pulled again, a lighter relax, pulled last)
        r1, r2 = (int(x) for x in opt.get("round_relax", "3,2").split(","))
        for rel, fac in ((r1, 0.5), (r2, 0.3), (0, 0.0)):
            bm.verts.ensure_lookup_table()
            G = to_g(np.array([vv.co[:] for vv in bm.verts], float))
            tg, w = pull(G, fr)
            onv = np.nonzero(w > 0)[0]
            newco = from_g(G[onv] + w[onv, None] * (tg[onv] - G[onv]))
            for i, c in zip(onv.tolist(), newco):
                bm.verts[i].co = c
            moved = len(onv)
            if rel and len(onv):   # (relaxed as much as pulled: by the web, where the pull is weak, hardly at all)
                vs = [bm.verts[i] for i in onv.tolist()]
                before = np.array([vv.co[:] for vv in vs], float)
                for _ in range(rel):
                    bmesh.ops.smooth_vert(bm, verts=vs, factor=fac, use_axis_x=True, use_axis_y=True, use_axis_z=True)
                after = np.array([vv.co[:] for vv in vs], float)
                for vv, b0, a0, wi in zip(vs, before, after, w[onv]):
                    vv.co = b0 + wi * (a0 - b0)
        # (a face the pull turned over - a boolean's sliver by a slot's end - straightened: its corners relaxed)
        flipped = 0
        for _ in range(4):
            bm.normal_update()
            bad = [f for f in reg if f.is_valid and f.normal.dot(n_before[f]) < 0.2]
            if not bad:
                break
            flipped = max(flipped, len(bad))
            if opt.get("round_unfold", "1") == "0":
                break
            vs = list({vv for f in bad for vv in f.verts})
            bmesh.ops.smooth_vert(bm, verts=vs, factor=0.7, use_axis_x=True, use_axis_y=True, use_axis_z=True)
        bm.normal_update()
        left = sum(1 for f in reg if f.is_valid and f.normal.dot(n_before[f]) < 0.2)
        if opt.get("round_debug"):   # (the turned faces: centre (glTF), a wall or not, the finger's s share)
            dbg = []
            for f in reg:
                if f.is_valid and f.normal.dot(n_before[f]) < 0.2:
                    c_ = to_g(np.array([f.calc_center_median()[:]]))[0]
                    dbg.append([*c_, float(f.material_index == slot), float(f.calc_area()), float(len(f.verts))])
            np.save(opt["round_debug"], np.array(dbg, float).reshape(-1, 6))
        rnd = {"fingers": len(fr), "pieces_seen": len(devs), "off_round": devs, "edge_cuts": cuts if near else 0, "moved_vertices": moved,
               "turned_over": flipped, "still_turned": left, "faces": len(reg)}
    # ---- the knuckles (the tubes' own nodes - model_improve.tube_cutter's kn_*): a finger evened out by its tube is a
    # sausage; a person's swells at each joint on its back and sides, and on the palm side has a crease at the joint and
    # a soft pad between two. Each finger's points moved out from its axis (or in), by its own radius there, fading in
    # from its base (the web and the palm stay as they are)
    kn = None
    if "kn_P" in z.files and len(z["kn_P"]) and opt.get("knuckles", "1") != "0":
        Mk = np.array(mw)
        Mki = np.linalg.inv(Mk)
        bm.verts.ensure_lookup_table()
        Lc = np.array([vv.co[:] for vv in bm.verts], float)
        Wc = Lc @ Mk[:3, :3].T + Mk[:3, 3]
        G = np.stack([Wc[:, 0], Wc[:, 2], -Wc[:, 1]], 1)   # (glTF)
        KP, KR, KF, KK, KU = z["kn_P"], z["kn_R"], z["kn_f"], z["kn_k"], z["kn_up"]
        H_KN = float(opt.get("knuckle", 0.15))   # (the first joint's swelling, of the finger's radius; the next one's 0.7 of it)
        best = np.full(len(G), np.inf)
        disp = np.zeros(len(G))
        rad = np.zeros((len(G), 3))
        for f_ in range(len(KU)):
            P, R, K = KP[KF == f_], KR[KF == f_], KK[KF == f_]
            if len(P) < 2:
                continue
            seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
            cum = np.r_[0, np.cumsum(seg)]
            Lf = float(cum[-1]) or 1e-9
            box = (G > P.min(0) - 2 * R.max()).all(1) & (G < P.max(0) + 2 * R.max()).all(1)
            ids = np.nonzero(box)[0]
            if not len(ids):
                continue
            Q = G[ids]
            dmin = np.full(len(ids), np.inf)
            sv, ax_pt, axd = np.zeros(len(ids)), np.zeros((len(ids), 3)), np.zeros((len(ids), 3))
            behind = np.zeros(len(ids), bool)
            for j in range(len(P) - 1):
                ab = P[j + 1] - P[j]
                L2 = float(ab @ ab) or 1e-12
                tr = (Q - P[j]) @ ab / L2
                tt = np.clip(tr, 0, 1)
                C = P[j] + tt[:, None] * ab
                dd = np.linalg.norm(Q - C, axis=1)
                m = dd < dmin
                dmin[m], sv[m], ax_pt[m] = dd[m], cum[j] + tt[m] * seg[j], C[m]
                axd[m] = ab / np.sqrt(L2)
                behind[m] = (tr[m] < 0) if j == 0 else False
            Rs = np.interp(sv, cum, R)
            ratio = dmin / np.maximum(Rs, 1e-9)
            ok = (ratio < 1.8) & ~behind & (ratio < best[ids])
            if not ok.any():
                continue
            u = Q - ax_pt
            u -= (u * axd).sum(1, keepdims=True) * axd
            u /= np.maximum(np.linalg.norm(u, axis=1, keepdims=True), 1e-12)
            up = KU[f_] - (axd @ KU[f_])[:, None] * axd
            up /= np.maximum(np.linalg.norm(up, axis=1, keepdims=True), 1e-12)
            c = (u * up).sum(1)
            dors, side, palm = np.clip(c, 0, 1), 1 - np.abs(c), np.clip(-c, 0, 1)
            js = [i for i in range(len(P)) if K[i] == 1]
            dd_ = np.zeros(len(ids))
            for n_, i in enumerate(js):   # (the joints: swollen on the back and sides, a crease on the palm side)
                h = H_KN * (0.7 ** n_)
                dd_ += R[i] * np.exp(-((sv - cum[i]) / (0.55 * R[i])) ** 2) * (h * (dors + 0.6 * side) - 0.35 * h * palm)
            for i in range(len(P) - 1):   # (the pads between two of them, on the palm side)
                mid, ln = (cum[i] + cum[i + 1]) / 2, max(seg[i], 1e-9)
                dd_ += 0.06 * (R[i] + R[i + 1]) / 2 * np.exp(-((sv - mid) / (0.3 * ln)) ** 2) * palm
            q_ = np.clip(sv / (0.12 * Lf), 0, 1)
            dd_ *= q_ * q_ * (3 - 2 * q_)
            w_ = ids[ok]
            best[w_] = ratio[ok]
            disp[w_] = dd_[ok]
            rad[w_] = u[ok]
        on = np.nonzero(np.isfinite(best) & (np.abs(disp) > 0))[0]
        if len(on):
            Gn = G[on] + rad[on] * disp[on, None]
            Wn = np.stack([Gn[:, 0], -Gn[:, 2], Gn[:, 1]], 1)
            Ln = Wn @ Mki[:3, :3].T + Mki[:3, 3]
            for i, co in zip(on.tolist(), Ln):
                bm.verts[i].co = co
        kn = {"moved": int(len(on)), "max": round(float(np.abs(disp).max()) if len(on) else 0.0, 5), "fingers": int(len(KU))}
    walls = [f for f in bm.faces if slot is not None and f.material_index == slot]
    for f in walls:
        f.material_index = keep_mat
    cen = np.array([(lambda c: (c.x, c.z, -c.y))(mw @ f.calc_center_median()) for f in walls], float).reshape(-1, 3)
    np.save(opt.get("walls", out + ".walls.npy"), cen)
    newf = [f for f in bm.faces if new_slot is not None and f.material_index == new_slot]
    for f in newf:
        f.material_index = keep_mat
    if new_slot is not None and opt.get("newf"):
        np.save(opt["newf"], np.array([(lambda c: (c.x, c.z, -c.y))(mw @ f.calc_center_median()) for f in newf], float).reshape(-1, 3))
    bm.to_mesh(me)
    bm.free()
    for mat_ in (wall_mat, new_mat):   # (the marking materials out of the file)
        si = next((i for i, s_ in enumerate(ob.material_slots) if mat_ is not None and s_.material == mat_), None)
        if si is not None:
            ob.active_material_index = si
            bpy.ops.object.material_slot_remove()
    # (the normals from the surface as it is now: the file's own ones were for the mitten)
    try:
        bpy.ops.mesh.customdata_custom_splitnormals_clear()
    except RuntimeError:
        pass
    for p_ in me.polygons:
        p_.use_smooth = True
    info["fingers"] = {"wall_faces": len(walls), "islands": placed, "of": len(pieces), "shrunk": shrunk, "lost_loops": lost,
                       "px_per_unit": round(D, 1), "open_edges": open_edges, "junk_walls": junk, "grazing_walls": grazed, "pieces_left_out": bad_pieces, "pieces_turned": turned_pieces, "pieces_open": open_pieces, "cuts_undone": undone, "round": rnd, "knuckles": kn,
                       "new_fingers": None if union is None else {**union, "faces": len(newf), "tiles": len(tiles_out), "tiles_lost": tiles_lost, "blended": blended, "folds_left": folds_left, "relief": relief, "all_faces": len(me.polygons)},
                       "seconds": round(time.time() - t, 1)}

if "bake" in opt:   # ---- D
    t = time.time()
    before = set(sc.objects)
    # (the dense mesh is written in glTF's axes - Y up, the model facing +Z - like the model itself: read it so, or it
    #  lies on its back beside the model and almost no ray finds it - 98 % of the map stayed flat, 2026-12-08)
    bpy.ops.wm.ply_import(filepath=opt["bake"], forward_axis="NEGATIVE_Z", up_axis="Y")
    hi_ob = next(o for o in sc.objects if o not in before)
    size = int(opt.get("size", 2048))
    img = bpy.data.images.new("relief_normal", size, size, alpha=False, float_buffer=False)
    img.colorspace_settings.name = "Non-Color"
    for slot in ob.material_slots:
        nt = slot.material.node_tree
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = img
        n.name = "bake_target"
        nt.nodes.active = n
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"   # (the GPU stays with the generators)
    sc.cycles.samples = 1
    bb = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
    diag = max((a - b).length for a in bb for b in bb)
    bk = sc.render.bake
    bk.use_selected_to_active = True
    bk.cage_extrusion = float(opt.get("cage", 0.004)) * diag
    bk.max_ray_distance = float(opt.get("ray", 0.012)) * diag
    bk.normal_space = "TANGENT"
    bk.margin = 8
    bk.margin_type = "EXTEND"
    bpy.ops.object.select_all(action="DESELECT")
    hi_ob.select_set(True)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.bake(type="NORMAL")
    for slot in ob.material_slots:
        nt = slot.material.node_tree
        nt.nodes.remove(nt.nodes["bake_target"])
        bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = img
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.space = "TANGENT"
        nt.links.new(tex.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    img.pack()
    bpy.data.objects.remove(hi_ob)
    info["bake"] = {"seconds": round(time.time() - t, 1), "size": size}

if "sym" in opt:   # ---- C
    t = time.time()
    mw = ob.matrix_world
    P = [mw @ v.co for v in me.vertices]
    xs = [p.x for p in P]
    size = max(max(p.z for p in P) - min(p.z for p in P), max(xs) - min(xs))
    sample = P[::max(1, len(P) // 6000)]
    kd = KDTree(len(P))
    for i, p in enumerate(P):
        kd.insert(p, i)
    kd.balance()

    def score(x0):
        return sum(kd.find(Vector((2 * x0 - p.x, p.y, p.z)))[2] for p in sample) / len(sample)

    c = (max(xs) + min(xs)) / 2
    a_, b_ = c - 0.03 * size, c + 0.03 * size
    g = 0.6180339887
    x1, x2 = b_ - g * (b_ - a_), a_ + g * (b_ - a_)
    f1, f2 = score(x1), score(x2)
    for _ in range(30):
        if f1 < f2:
            b_, x2, f2 = x2, x1, f1
            x1 = b_ - g * (b_ - a_); f1 = score(x1)
        else:
            a_, x1, f1 = x1, x2, f2
            x2 = a_ + g * (b_ - a_); f2 = score(x2)
    x0 = (a_ + b_) / 2
    err = score(x0)
    shift = mw.inverted().to_3x3() @ Vector((-x0, 0, 0))
    for v in me.vertices:
        v.co += shift
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.symmetrize(direction="POSITIVE_X" if opt["sym"] == "pos" else "NEGATIVE_X", threshold=0.0005 * size)
    bpy.ops.object.mode_set(mode="OBJECT")
    info["sym"] = {"x0": round(x0, 5), "mirror_err": round(err / size, 5), "kept": opt["sym"],
                   "seconds": round(time.time() - t, 1)}

if "uv" in opt:   # ---- F: a clear unwrap by the body's parts
    import bmesh
    import numpy as np
    t = time.time()
    z = np.load(opt["uv"])
    cen, labs = z["centres"], z["labels"]
    kd = KDTree(len(cen))   # (the pieces were found on the glTF mesh: y up -> Blender's z up)
    for i, c in enumerate(cen):
        kd.insert(Vector((float(c[0]), -float(c[2]), float(c[1]))), i)
    kd.balance()
    mw = ob.matrix_world
    flab = [int(labs[kd.find(mw @ p.center)[1]]) for p in me.polygons]
    old = me.uv_layers.active
    old.name = "UVold"
    new = me.uv_layers.new(name="UVnew")
    bb = [mw @ Vector(c) for c in ob.bound_box]
    diag = max((a - b).length for a in bb for b in bb)
    bm = bmesh.new()
    bm.from_mesh(me)
    li = bm.faces.layers.int.new("uvpart")
    bm.faces.ensure_lookup_table()
    for f, lb in zip(bm.faces, flab):
        f[li] = lb
    # (one surface where the old unwrap had split its vertices; the cuts: between the pieces and the open edges)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5 * diag)
    # (a cut where the surface folds back on itself - a hem, a cloth's edge, the outer and the inner layer meeting:
    # each layer then lies flat on its own instead of the fold being squeezed)
    refine = opt.get("uvrefine", "1") != "0"   # (0: the plain cut by the pieces, nothing cut off after)
    fold = math.radians(float(opt.get("uvfold", 155))) if refine else 10.0
    nfold = 0
    for e in bm.edges:
        fs = e.link_faces
        cut = len(fs) != 2 or fs[0][li] != fs[1][li]
        if not cut and fs[0].normal.length > 0 and fs[1].normal.length > 0 and e.calc_face_angle(0.0) > fold:
            cut = True
            nfold += 1
        e.seam = cut
    bm.to_mesh(me)
    bm.free()
    me.uv_layers.active = me.uv_layers["UVnew"]
    me.uv_layers["UVnew"].active_render = True

    def unwrap():   # (least stretch - SLIM -, no face turned over; angle based when asked)
        m_ = opt.get("uvmethod", "ANGLE_BASED")
        if m_ == "MINIMUM_STRETCH":
            bpy.ops.uv.unwrap(method=m_, margin=0.0, no_flip=True, iterations=int(opt.get("uviters", 20)))
        else:
            bpy.ops.uv.unwrap(method=m_, margin=0.0)
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    sc.tool_settings.use_uv_select_sync = True
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    unwrap()
    bpy.ops.object.mode_set(mode="OBJECT")
    # a piece unwrapped with something hanging on it (a skirt over the legs, a strand of hair) comes out squeezed or
    # folded there: those faces (their unwrap area under a fifth of the whole model's, the pieces' scales evened; or turned over; runs of 50 faces or more) are cut off into
    # their own pieces and everything unwrapped again - up to three times
    refined = 0
    for it in range(5 if refine else 0):
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.average_islands_scale()   # (each piece's area as its surface's: one density to judge by)
        bpy.ops.object.mode_set(mode="OBJECT")
        bm = bmesh.new()
        bm.from_mesh(me)
        uvl = bm.loops.layers.uv["UVnew"]
        li = bm.faces.layers.int.get("uvpart")
        bm.faces.ensure_lookup_table()
        seen = set()
        bad_all = []
        dens = []
        for f in bm.faces:
            uv = [lp[uvl].uv for lp in f.loops]
            a_uv = sum((uv[k].x - uv[0].x) * (uv[k + 1].y - uv[0].y) - (uv[k + 1].x - uv[0].x) * (uv[k].y - uv[0].y)
                       for k in range(1, len(uv) - 1))
            dens.append(abs(a_uv) / 2 / max(f.calc_area(), 1e-12))
        gmed = float(np.median(dens))
        for f0 in bm.faces:
            if f0.index in seen:
                continue
            isl, stack = [], [f0]
            seen.add(f0.index)
            while stack:
                f = stack.pop()
                isl.append(f)
                for e in f.edges:
                    if not e.seam:
                        for g in e.link_faces:
                            if g.index not in seen:
                                seen.add(g.index)
                                stack.append(g)
            if len(isl) < 40:
                continue
            r, sg = [], []
            for f in isl:
                uv = [lp[uvl].uv for lp in f.loops]
                a_uv = 0.0
                for k in range(1, len(uv) - 1):
                    a_uv += (uv[k].x - uv[0].x) * (uv[k + 1].y - uv[0].y) - (uv[k + 1].x - uv[0].x) * (uv[k].y - uv[0].y)
                a3 = f.calc_area()
                r.append(abs(a_uv) / 2 / max(a3, 1e-12))
                sg.append(1 if a_uv >= 0 else -1)
            r = np.asarray(r)
            sg = np.asarray(sg)
            major = 1 if (sg > 0).sum() >= (sg < 0).sum() else -1
            bad = [f for f, ri, si in zip(isl, r, sg) if ri < float(opt.get("uvsqueeze", 0.2)) * gmed or si != major]
            if len(bad) >= 20:
                bad_all.append(set(b.index for b in bad))
        if not bad_all:
            bm.free()
            break
        before_ref = refined
        nxt = max(f[li] for f in bm.faces) + 1
        for bset in bad_all:   # (each connected run of such faces: a piece of its own)
            left = set(bset)
            while left:
                s0 = left.pop()
                grp, stack = [s0], [s0]
                while stack:
                    f = bm.faces[stack.pop()]
                    for e in f.edges:
                        for g in e.link_faces:
                            if g.index in left:
                                left.discard(g.index)
                                grp.append(g.index)
                                stack.append(g.index)
                if len(grp) < 50:   # (a few squeezed faces: left where they are)
                    continue
                for gi in grp:
                    bm.faces[gi][li] = nxt
                nxt += 1
                refined += 1
        if refined == before_ref:
            bm.free()
            break
        for e in bm.edges:
            fs = e.link_faces
            e.seam = e.seam or len(fs) != 2 or fs[0][li] != fs[1][li]
        bm.to_mesh(me)
        bm.free()
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        unwrap()
        bpy.ops.object.mode_set(mode="OBJECT")
    # (a piece the least-stretch unwrap collapsed - faces of no area left - unwrapped again angle based)
    bm = bmesh.new()
    bm.from_mesh(me)
    uvl = bm.loops.layers.uv["UVnew"]
    bm.faces.ensure_lookup_table()
    zero = set()
    for f in bm.faces:
        uv = [lp[uvl].uv for lp in f.loops]
        a_uv = sum((uv[k].x - uv[0].x) * (uv[k + 1].y - uv[0].y) - (uv[k + 1].x - uv[0].x) * (uv[k].y - uv[0].y)
                   for k in range(1, len(uv) - 1))
        if abs(a_uv) < 1e-12 and f.calc_area() > 0:
            zero.add(f.index)
    redo = set()
    for z0 in (zero if refine else ()):
        if z0 in redo:
            continue
        stack = [z0]
        redo.add(z0)
        while stack:
            f = bm.faces[stack.pop()]
            for e in f.edges:
                if not e.seam:
                    for g in e.link_faces:
                        if g.index not in redo:
                            redo.add(g.index)
                            stack.append(g.index)
    bm.free()
    if redo:
        for pl in me.polygons:
            pl.select = pl.index in redo
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.uv.unwrap(method="ANGLE_BASED", margin=0.0)
        bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.average_islands_scale()
    bpy.ops.object.mode_set(mode="OBJECT")
    # each piece upright, as a person reads it: the model's up along the picture's up (a sole, with no up in it: its
    # toes up); packed then without turning them
    bm = bmesh.new()
    bm.from_mesh(me)
    uvl = bm.loops.layers.uv["UVnew"]
    bm.faces.ensure_lookup_table()
    seen = set()
    turned = 0
    for f0 in bm.faces:
        if f0.index in seen:
            continue
        isl, stack = [], [f0]
        seen.add(f0.index)
        while stack:
            f = stack.pop()
            isl.append(f)
            for e in f.edges:
                if e.seam:
                    continue
                for g in e.link_faces:
                    if g.index not in seen:
                        seen.add(g.index)
                        stack.append(g)
        U, Pw = [], []
        for f in isl:
            for lp in f.loops:
                U.append(tuple(lp[uvl].uv))
                Pw.append(tuple(mw @ lp.vert.co))
        U = np.asarray(U, float)
        Pw = np.asarray(Pw, float)
        if len(U) < 6:
            continue
        A = np.c_[U - U.mean(0), np.ones(len(U))]
        ext = float(np.ptp(Pw, 0).max()) or 1.0
        best = None
        for ax, sg in ((2, 1.0), (1, -1.0)):   # (Blender's z: up; -y: the model's front, a sole's toes)
            g = np.linalg.lstsq(A, sg * Pw[:, ax], rcond=None)[0][:2]
            span = float(np.linalg.norm(g) * np.ptp(U, 0).max()) / ext
            if best is None and span > 0.25 or ax == 1 and best is None:
                best = g
        ang = math.atan2(best[1], best[0])
        rot = math.pi / 2 - ang
        if abs(rot) < 1e-3:
            continue
        c_, s_ = math.cos(rot), math.sin(rot)
        m0 = U.mean(0)
        for f in isl:
            for lp in f.loops:
                u, v = lp[uvl].uv
                du, dv = u - m0[0], v - m0[1]
                lp[uvl].uv = (m0[0] + c_ * du - s_ * dv, m0[1] + s_ * du + c_ * dv)
        turned += 1
    bm.to_mesh(me)
    bm.free()
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.pack_islands(rotate=False, margin=float(opt.get("uvmargin", 0.004)))
    bpy.ops.object.mode_set(mode="OBJECT")
    # the textures baked across: each image the materials read (colour, metal/roughness: their colour as light; the
    # normal map: Cycles' tangent-space normal of the material as it shades - read on the old unwrap, written for the
    # new one's tangents), the same size as before
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 4
    bk = sc.render.bake
    bk.use_selected_to_active = False
    bk.margin = 16
    bk.margin_type = "EXTEND"
    bk.normal_space = "TANGENT"
    mats = [s.material for s in ob.material_slots if s.material and s.material.use_nodes]
    jobs = {}   # image name -> (kind, [(material, node)])
    for m in mats:
        nt = m.node_tree
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        for n in [n for n in nt.nodes if n.type == "TEX_IMAGE" and n.image]:
            uvn = nt.nodes.new("ShaderNodeUVMap")   # (every picture read through the old unwrap while baking)
            uvn.uv_map = "UVold"
            uvn.name = "uv_old_tmp"
            nt.links.new(uvn.outputs["UV"], n.inputs["Vector"])
            kind = "color"
            for l in n.outputs["Color"].links:
                if l.to_node.type == "NORMAL_MAP":
                    kind = "normal"
            jobs.setdefault(n.image.name, [kind, []])[1].append((m, n))
        for n in nt.nodes:
            if n.type == "NORMAL_MAP":
                n.uv_map = "UVold"
    done = {}
    for name, (kind, users) in jobs.items():
        src_img = users[0][1].image
        w, h_ = src_img.size
        img = bpy.data.images.new(name + "_uv", w, h_, alpha=False, float_buffer=False)
        img.colorspace_settings.name = src_img.colorspace_settings.name
        saved = []
        for m in mats:   # (each material: the target picture active)
            nt = m.node_tree
            tgt = nt.nodes.new("ShaderNodeTexImage")
            tgt.image = img
            tgt.name = "uv_bake_target"
            nt.nodes.active = tgt
            if kind == "color":   # (that picture alone, as light)
                outn = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
                prev = [(l.from_socket, l.to_socket) for l in outn.inputs["Surface"].links]
                em = nt.nodes.new("ShaderNodeEmission")
                em.name = "uv_bake_emit"
                node = next((nn for mm, nn in users if mm == m), None)
                if node is not None:
                    nt.links.new(node.outputs["Color"], em.inputs["Color"])
                nt.links.new(em.outputs["Emission"], outn.inputs["Surface"])
                saved.append((m, outn, prev))
        bpy.ops.object.bake(type="EMIT" if kind == "color" else "NORMAL")
        for m, outn, prev in saved:
            nt = m.node_tree
            nt.nodes.remove(nt.nodes["uv_bake_emit"])
            for a, b in prev:
                nt.links.new(a, b)
        for m in mats:
            nt = m.node_tree
            nt.nodes.remove(nt.nodes["uv_bake_target"])
        img.pack()
        done[name] = img
    for m in mats:   # (the baked pictures in place of the old ones, read through the new unwrap)
        nt = m.node_tree
        for n in list(nt.nodes):
            if n.name.startswith("uv_old_tmp"):
                nt.nodes.remove(n)
        for n in nt.nodes:
            if n.type == "TEX_IMAGE" and n.image and n.image.name in done:
                n.image = done[n.image.name]
            if n.type == "NORMAL_MAP":
                n.uv_map = ""
    me.uv_layers.remove(me.uv_layers["UVold"])
    me.uv_layers["UVnew"].name = "UVMap"
    islands = len(set(flab))
    info["uv"] = {"pieces_labelled": islands, "fold_cuts": nfold, "cut_off": refined, "redone_faces": len(redo), "upright": turned, "images": list(done), "seconds": round(time.time() - t, 1)}

t = time.time()
bpy.ops.export_scene.gltf(filepath=out, export_format="GLB", export_image_format="AUTO", export_yup=True)
info["export_s"] = round(time.time() - t, 1)
info["faces"] = len(me.polygons)
info["seconds"] = round(time.time() - t0, 1)
print("IMPROVE_OK" + json.dumps(info))
