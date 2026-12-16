"""Blender background pass: test independent garment masks together on one animated body."""
import json
from pathlib import Path
import sys
import bpy
from mathutils import Matrix
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import body_mask
from wear_qa_mask import candidates, interior, read_mask
from wear_body_zones import region

job = json.loads(Path(sys.argv[sys.argv.index("--")+1]).read_bytes())
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=job["character"])

body = [o for o in bpy.data.objects if o.type == "MESH" and o.vertex_groups and
        not o.name.startswith(("Eye", "Teeth", "Gum", "Tongue", "MouthCavity", "Icosphere"))]
arm = max(body, key=lambda o: len(o.data.vertices)).find_armature()
if arm is None:
    raise ValueError("Body has no armature")
body = [o for o in body if o.find_armature() == arm]
body_mask.flatten(body)
actions = list(bpy.data.actions)
height = max(o.dimensions.z for o in body)
arm.animation_data_create()
arm.animation_data.action = None
for bone in arm.pose.bones:
    bone.matrix_basis.identity()


# //#GPT: Alpha cutouts cannot guarantee coverage. Ignore their entire surface.
def opaque(obj):
    for slot in obj.material_slots:
        m = slot.material
        if not m or not m.node_tree:
            return False
        for n in m.node_tree.nodes:
            if n.type == "BSDF_PRINCIPLED":
                alpha = n.inputs["Alpha"]
                if alpha.is_linked or alpha.default_value < .999:
                    return False
    return True


# //#GPT: Evaluate all items against the character armature; never count a neighbour as backing.
def load_item(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    added = set(bpy.data.objects)-before
    meshes = []
    for obj in added:
        if obj.type != "MESH" or not obj.vertex_groups or obj.name.startswith("Icosphere"):
            continue
        modifiers = [m for m in obj.modifiers if m.type == "ARMATURE"]
        if not modifiers or not opaque(obj):
            continue
        for mod in modifiers:
            mod.object = arm
        obj.parent = arm
        meshes.append(obj)
    for obj in added:
        if obj.type == "ARMATURE":
            bpy.data.objects.remove(obj)
    return meshes


# //#GPT: Keep a margin on both sides of the cloth and exclude gaps at the rest rim.
def covered(trees, p, n, reach, rest):
    if n.length_squared < .9:
        return False
    for tree in trees:
        if tree.ray_cast(p, n, reach)[0] is not None:
            if not rest:
                return True
            u = n.orthogonal().normalized() * (.006*height)
            v = n.cross(u)
            if all(tree.ray_cast(p+d, n, reach)[0] is not None for d in (u,-u,v,-v)):
                return True
        elif not rest and tree.ray_cast(p,-n,reach*.45)[0] is not None:
            return True
    return False


# //#GPT: Only probe previously visible skin. Authored removals remain untouched.
zones = {}
for name, info in job["items"].items():
    meshes = load_item(info["piece"])
    if not meshes:
        continue
    hidden, _, _ = read_mask(info["mask"])
    eligible = set()
    for i, obj in enumerate(body):
        labels = [g.name for g in obj.vertex_groups]
        for vertex in obj.data.vertices:
            if region(info["kind"], labels, vertex.groups) and not any(k in hidden for k in candidates(vertex.co)):
                eligible.add((i, vertex.index))
    if eligible:
        zones[name] = (meshes, eligible)


# //#GPT: Sample the current evaluated mesh once per frame, even for overlapping items.
def narrow(rest=False):
    dg = bpy.context.evaluated_depsgraph_get()
    surfaces = [obj.evaluated_get(dg).data.vertices for obj in body]
    for name,(objects,keys) in zones.items():
        if not keys:
            continue
        trees = [BVHTree.FromObject(o,dg) for o in objects
                 if o.evaluated_get(dg).matrix_world == Matrix.Identity(4)]
        reach = height*.032
        for i,j in tuple(keys):
            vertex = surfaces[i][j]
            if not covered(trees,vertex.co,vertex.normal,reach,rest):
                keys.discard((i,j))
        if rest:
            print("ZONE_REST", name,len(keys),flush=True)


narrow(True)
frames = 0
for action in actions:
    if not any(keys for _, keys in zones.values()):
        break
    arm.animation_data.action = action
    if hasattr(arm.animation_data,"action_slot") and action.slots:
        arm.animation_data.action_slot = action.slots[0]
    start, end = action.frame_range
    for frame in range(int(start),int(end)+1):
        bpy.context.scene.frame_set(frame)
        narrow()
        frames += 1
    print("ZONE_POSE",action.name,frames,flush=True)
result = {name:interior(body, keys, {}) for name,(_,keys) in zones.items() if keys and frames}
Path(job["out"]).write_bytes(json.dumps(dict(frames=frames, masks=result)).encode())
print("ZONE_OK",frames,{k:len(v) for k,v in result.items()},flush=True)
