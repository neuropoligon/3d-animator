"""Runs INSIDE Blender (background, through tool/blender_queue.py): the maps of a generated character's skin baked
into the clean body's own UVs (tool/clean_body.py; pilot 2026-12-19).

    blender -b -P blender_clean_body.py -- bake <rigged.glb> <clean body.obj> <out dir> [size=2048] [reach=0.012] [out=0.003]
    blender -b -P blender_clean_body.py -- face <model.glb> <out.png> [at=x,y,z] [size=0.22] [px=1024]     (see face())

The skin (the model's biggest mesh, every material of it) is the source, the clean body (triangles and UVs exactly as
they go into the GLB: clean_body.py bakeobj) the target: selected to active, rays from `out` metres outside the clean
surface inwards, `reach` metres at most. Passes: base colour, roughness, metallic (each through an emission, so no
light is baked in) and the tangent-space normal - the relief the lighter mesh has lost, the source's own normal map
included; then colour, roughness and metallic once more from further out ([out2=0.009] [reach2=0.022]) as *2.npy. Writes <out>/color.npy (linear), rough.npy, metal.npy, normal.npy, hit.npy; clean_body.py maps pads them
(tex_pad) and writes the PNGs.
"""
import sys
from pathlib import Path

import bpy
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:]


def face():
    """face <model.glb> <out.png> [at=x,y,z] [size=0.22] [px=1024]: the model straight from the front, orthographic,
    the texture's own colours with no light (Workbench) - the picture an image model repaints round the mouth and
    clean_body_lips.py lays back into the texture. `at` (glTF: y up, z to the viewer) is the frame's middle, `size`
    the metres across it."""
    from mathutils import Vector
    src, out = Path(argv[1]).resolve(), Path(argv[2]).resolve()      # (Blender takes a relative render path from the drive's root)
    o = dict(a.split("=", 1) for a in argv[3:] if "=" in a)
    x, y, z = (float(v) for v in o.get("at", "0,0.845,0.05").split(","))
    px = int(o.get("px", 1024))
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    bpy.ops.import_scene.gltf(filepath=str(src))
    for ob in bpy.data.objects:
        if ob.type == "MESH":
            for pl in ob.data.polygons:
                pl.use_smooth = True
    sc = bpy.context.scene
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = px, px, 100
    sc.render.film_transparent = False
    sc.render.image_settings.file_format = "PNG"
    if "Standard" in [t.identifier for t in sc.view_settings.bl_rna.properties["view_transform"].enum_items]:
        sc.view_settings.view_transform = "Standard"
    sc.world = sc.world or bpy.data.worlds.new("world")
    sc.world.use_nodes = False
    sc.world.color = (0.0242, 0.0242, 0.0284)
    sc.render.engine = "BLENDER_WORKBENCH"
    sh = sc.display.shading
    sh.light, sh.color_type, sh.show_cavity, sh.show_backface_culling = "FLAT", "TEXTURE", False, False
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.type = "ORTHO"
    cam.data.clip_start, cam.data.clip_end = .01, 50
    cam.location = Vector((x, -z, y)) + Vector((0, -5, 0))
    cam.rotation_euler = (1.5707963267948966, 0, 0)
    cam.data.ortho_scale = float(o.get("size", .22))
    out.parent.mkdir(parents=True, exist_ok=True)
    sc.render.filepath = str(out)
    bpy.ops.render.render(write_still=True)
    print("FACE_OK", out)


if argv[0] == "face":
    face()
    sys.exit(0)
SRC, TGT, OUT = Path(argv[1]).resolve(), Path(argv[2]).resolve(), Path(argv[3]).resolve()
OPT = dict(a.split("=", 1) for a in argv[4:] if "=" in a)
SIZE = int(OPT.get("size", 2048))
OUT.mkdir(parents=True, exist_ok=True)

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
bpy.ops.import_scene.gltf(filepath=str(SRC))
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
src = max(meshes, key=lambda o: len(o.data.vertices))
for o in meshes:
    if o is not src:
        o.hide_render = True
if src.data.shape_keys:
    for k in src.data.shape_keys.key_blocks:
        k.value = 0
before = set(bpy.data.objects)
bpy.ops.wm.obj_import(filepath=str(TGT))
tgt = next(o for o in bpy.data.objects if o not in before and o.type == "MESH")
for p in tgt.data.polygons:
    p.use_smooth = True

sc = bpy.context.scene
sc.render.engine = "CYCLES"
sc.cycles.device = "CPU"
sc.cycles.samples = 1
sc.cycles.use_denoising = False
bk = sc.render.bake
bk.use_selected_to_active = True
bk.use_cage = False
bk.cage_extrusion = float(OPT.get("out", .003))
bk.max_ray_distance = float(OPT.get("reach", .012))
bk.margin = 0
bk.use_clear = False
bk.normal_space = "TANGENT"


def bsdf_of(m):
    return next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


def out_of(m):
    outs = [n for n in m.node_tree.nodes if n.type == "OUTPUT_MATERIAL"]
    return next((n for n in outs if n.is_active_output), outs[0])


src_mats = [s.material for s in src.material_slots if s.material]
surface = {m.name: out_of(m).inputs["Surface"].links[0].from_socket for m in src_mats}


def wire(kind):
    """each source material's surface: an emission of its colour / roughness / metallic, or its own shader (normal)"""
    for m in src_mats:
        nt, b = m.node_tree, bsdf_of(m)
        if kind == "normal":
            nt.links.new(surface[m.name], out_of(m).inputs["Surface"])
            continue
        em = nt.nodes.get("cb_em") or nt.nodes.new("ShaderNodeEmission")
        em.name = "cb_em"
        for l in list(em.inputs[0].links):
            nt.links.remove(l)
        sock = b.inputs[{"color": "Base Color", "metal": "Metallic", "rough": "Roughness"}[kind]]
        if sock.is_linked:
            nt.links.new(sock.links[0].from_socket, em.inputs[0])
        else:
            v = sock.default_value
            em.inputs[0].default_value = tuple(v) if kind == "color" else (v, v, v, 1)
        nt.links.new(em.outputs[0], out_of(m).inputs["Surface"])


mat = bpy.data.materials.new("clean_body")
mat.use_nodes = True
tgt.data.materials.clear()
tgt.data.materials.append(mat)
node = mat.node_tree.nodes.new("ShaderNodeTexImage")
mat.node_tree.nodes.active = node


def bake(kind, tag=""):
    im = bpy.data.images.new(f"cb_{kind}{tag}", SIZE, SIZE, alpha=True, float_buffer=True)
    im.colorspace_settings.name = "Non-Color"
    im.pixels.foreach_set(np.zeros(SIZE * SIZE * 4, np.float32))      # alpha 0: what no ray reaches stays 0
    node.image = im
    wire(kind)
    bpy.ops.object.select_all(action="DESELECT")
    src.select_set(True)
    tgt.select_set(True)
    bpy.context.view_layer.objects.active = tgt
    bpy.ops.object.bake(type="NORMAL" if kind == "normal" else "EMIT")
    px = np.empty(SIZE * SIZE * 4, np.float32)
    im.pixels.foreach_get(px)
    px = px.reshape(SIZE, SIZE, 4)[::-1]                              # (Blender's rows go up)
    np.save(OUT / f"{kind}{tag}.npy", px[..., :3] if kind in ("color", "normal") else px[..., 0])
    if kind == "color":
        np.save(OUT / f"hit{tag}.npy", px[..., 3] > .5)
    bpy.data.images.remove(im)


for kind in ("color", "rough", "metal", "normal"):
    bake(kind)
# a far pass for what the near one missed (the clean body a few millimetres under the skin, or inside fingers grown
# together): rays from further out; its colour and roughness only - a normal taken from there would be another place's
bk.cage_extrusion = float(OPT.get("out2", .009))
bk.max_ray_distance = float(OPT.get("reach2", .022))
for kind in ("color", "rough", "metal"):
    bake(kind, "2")
print("BAKE_OK", SIZE)
