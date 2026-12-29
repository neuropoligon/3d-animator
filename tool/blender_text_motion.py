"""Runs INSIDE Blender (background): movements made by Kimodo (text_motion.py) -> FBX files with Mixamo's bone names, the
input of blender_retarget_fbx.py.

    blender -b -P blender_text_motion.py -- job.json
    job: {"skeleton": folder of kimodo.cpp's export_bvh.py, "clips": [{"npz": pos F x 3, rot F x 30 x 4 (x y z w), "fbx": out}]}

The model's skeleton is SOMA's 30 joints, Y up, facing +Z; its rest is a T-pose. Its second neck bone has no partner in
Mixamo's skeleton: it stays between the neck and the head, so the head keeps its turn.
Prints TEXT_MOTION_DONE.
"""
import json
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

job = json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text(encoding="utf-8"))
sys.path.insert(0, job["skeleton"])
from export_bvh import SOMA30_NAMES as N, SOMA30_OFFSETS as O, SOMA30_PARENTS as PAR   # noqa: E402

P = "mixamorig:"
TO = {"Hips": "Hips", "Spine1": "Spine", "Spine2": "Spine1", "Chest": "Spine2", "Neck1": "Neck", "Neck2": "NeckB", "Head": "Head"}
KID = {"Hips": "Spine1", "Spine1": "Spine2", "Spine2": "Chest", "Chest": "Neck1", "Neck1": "Neck2", "Neck2": "Head"}
for s in ("Left", "Right"):
    TO.update({f"{s}Shoulder": f"{s}Shoulder", f"{s}Arm": f"{s}Arm", f"{s}ForeArm": f"{s}ForeArm", f"{s}Hand": f"{s}Hand",
               f"{s}Leg": f"{s}UpLeg", f"{s}Shin": f"{s}Leg", f"{s}Foot": f"{s}Foot", f"{s}ToeBase": f"{s}ToeBase"})
    KID.update({f"{s}Shoulder": f"{s}Arm", f"{s}Arm": f"{s}ForeArm", f"{s}ForeArm": f"{s}Hand", f"{s}Hand": f"{s}HandMiddleEnd",
                f"{s}Leg": f"{s}Shin", f"{s}Shin": f"{s}Foot", f"{s}Foot": f"{s}ToeBase"})
C = Matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0)))   # Y up, front +Z -> Z up, front -Y
SOLE = .02                                       # the ball joint over the sole, metres
rest = []
for i, p in enumerate(PAR):
    rest.append(Vector((0, 0, 0)) if p < 0 else rest[p] + Vector(O[i]))
floor = min(rest[N.index(x)].y for x in ("LeftToeBase", "RightToeBase")) - SOLE
rest = [C @ (r - Vector((0, floor, 0))) for r in rest]
USED = [(i, n) for i, n in enumerate(N) if n in TO]

for clip in job["clips"]:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.fps = 30
    data = np.load(clip["npz"])
    pos, rot = data["pos"], data["rot"]
    arm = bpy.data.objects.new("Armature", bpy.data.armatures.new("Armature"))
    sc.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    eb = {}
    for i, n in USED:
        b = arm.data.edit_bones.new(P + TO[n])
        b.head = rest[i]
        b.tail = rest[N.index(KID[n])] if n in KID else rest[i] + (Vector((0, 0, .18)) if n == "Head" else Vector((0, -.07, 0)))
        if PAR[i] >= 0:
            b.parent = eb[N[PAR[i]]]
        eb[n] = b
    bpy.ops.object.mode_set(mode="OBJECT")
    arm.animation_data_create().action = bpy.data.actions.new(Path(clip["fbx"]).stem)
    bones, last = {}, {}
    for i, n in USED:
        pb = bones[n] = arm.pose.bones[P + TO[n]]
        pb.rotation_mode = "QUATERNION"
        pb.keyframe_insert("rotation_quaternion", frame=0)   # frame 0 = the T-pose: see below
    bones["Hips"].keyframe_insert("location", frame=0)
    for f in range(len(pos)):
        for i, n in USED:
            pb = bones[n]
            M = pb.bone.matrix_local.to_3x3()
            x, y, z, w = (float(v) for v in rot[f, i])
            q = (M.inverted() @ (C @ Quaternion((w, x, y, z)).to_matrix() @ C.transposed()) @ M).to_quaternion()
            if n in last and last[n].dot(q) < 0:
                q.negate()
            last[n] = pb.rotation_quaternion = q
            pb.keyframe_insert("rotation_quaternion", frame=f + 1)
            if n == "Hips":
                pb.location = M.inverted() @ (C @ Vector(pos[f].tolist()) - rest[0])
                pb.keyframe_insert("location", frame=f + 1)
    sc.frame_start, sc.frame_end = 1, len(pos)
    sc.frame_set(0)   # Blender's FBX writes an armature's rest from its pose in the current frame: it must be the T-pose
    out = Path(clip["fbx"])
    out.parent.mkdir(parents=True, exist_ok=True)
    arm.select_set(True)
    bpy.ops.export_scene.fbx(filepath=str(out), use_selection=True, object_types={"ARMATURE"}, add_leaf_bones=False, bake_anim=True,
                             bake_anim_use_nla_strips=False, bake_anim_use_all_actions=False, bake_anim_simplify_factor=0.0)
print("TEXT_MOTION_DONE", len(job["clips"]))
