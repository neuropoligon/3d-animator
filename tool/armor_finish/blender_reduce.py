"""Blender headless: welded symmetric QEM pass. Input GLBs use Y-up."""

import bpy, numpy as np
from pathlib import Path

b = bpy.ops
data = np.load("input_mesh.npz")
# //#GPT: Blender gets raw bind-space coordinates, never the evaluated character.
for i in range(int(data["count"])):
    name = "piece" if i == 0 else f"piece_{i}"
    b.wm.read_factory_settings(use_empty=True)
    v = data["v" + str(i)]
    f = data["f" + str(i)]
    mid = (v[:, 0].min() + v[:, 0].max()) * 0.5 / 1000
    v[:, 0] -= mid * 1000
    m = bpy.data.meshes.new(name)
    m.from_pydata((v[:, [0, 2, 1]] * [1, -1, 1]).tolist(), [], f.tolist())
    m.update()
    o = bpy.data.objects.new(name, m)
    bpy.context.scene.collection.objects.link(o)
    bpy.context.view_layer.objects.active = o
    o.select_set(True)
    b.object.mode_set(mode="EDIT")
    b.mesh.select_all(action="SELECT")
    b.mesh.remove_doubles(threshold=0.00005)
    b.object.mode_set(mode="OBJECT")
    # //#GPT: preserve the symmetry plane while reducing planar areas and retaining folds.
    mod = o.modifiers.new("Reduction", "DECIMATE")
    protected = Path(name + "_pin.npy").is_file()
    if protected:
        pins = np.load(name + "_pin.npy")
        if len(pins):
            from mathutils.kdtree import KDTree

            kd = KDTree(len(pins))
            for ix, (x, y, z) in enumerate(pins):
                kd.insert((x - mid * 1000, -z, y), ix)
            kd.balance()
            group = o.vertex_groups.new(name="Simplify")
            group.add([v.index for v in m.vertices if kd.find(v.co)[2] > 6.5], 1, "REPLACE")
            mod.vertex_group = group.name
            mod.vertex_group_factor = 100
    mod.use_symmetry = bool(data["mirrored"])
    mod.symmetry_axis = "X"
    mod.use_collapse_triangulate = True
    for ratio in [0.32]:
        mod.ratio = ratio
        bpy.context.view_layer.update()
        me = o.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        v = np.array([p.co[:] for p in me.vertices])[:, [0, 2, 1]] * [1, 1, -1]
        v[:, 0] += mid * 1000
        f = np.array([p.vertices[:] for p in me.polygons])
        print(name, ratio, len(v), len(f), flush=True)
        np.savez(name + ("pin" if protected else "") + str(round(ratio * 100)) + ".npz", v=v, f=f)
