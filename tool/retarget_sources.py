"""Blender import helpers for animation retargeting."""
import re
import bpy


# //#GPT: preserve the caller's export frame rate across FBX imports.
def import_fbx(path, FPS):
    before = set(bpy.context.scene.objects)
    bpy.ops.import_scene.fbx(filepath=str(path))
    # the importer sets the scene to the file's frame rate and keys one frame per file frame: the rate kept on the
    # skeleton (the clip is sampled by it) and the scene put back to FPS - the GLB is written at the scene's rate, so a
    # 24 fps recording among Mixamo's 30 fps clips played 1.25 times too fast (or all of them too slow)
    sc = bpy.context.scene.render
    rate = sc.fps / sc.fps_base
    sc.fps, sc.fps_base = FPS, 1.0
    new = [o for o in bpy.context.scene.objects if o not in before]
    arm = next(o for o in new if o.type == "ARMATURE")
    arm["sf3d_fps"] = rate
    for o in new:
        if o.type != "ARMATURE":
            bpy.data.objects.remove(o)
    return arm


_glb_cache = {}


# //#GPT: keep the GLB source cache with its importer.
def import_glb(path):
    """a GLB with many clips, imported once: its armature (meshes dropped) and its actions by name"""
    if path not in _glb_cache:
        before = set(bpy.context.scene.objects)
        acts_before = set(bpy.data.actions)
        bpy.ops.import_scene.gltf(filepath=str(path))
        new = [o for o in bpy.context.scene.objects if o not in before]
        arm = next(o for o in new if o.type == "ARMATURE")
        for o in new:
            if o.type != "ARMATURE":
                bpy.data.objects.remove(o)
        if arm.animation_data is None:
            arm.animation_data_create()
        for t in list(arm.animation_data.nla_tracks):
            arm.animation_data.nla_tracks.remove(t)
        # a second GLB with the same clip names gets them as name.001 from Blender: look them up by the GLB's names
        _glb_cache[path] = (arm, {re.sub(r"\.\d{3}$", "", a.name): a for a in bpy.data.actions if a not in acts_before})
    return _glb_cache[path]
