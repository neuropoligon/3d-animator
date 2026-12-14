"""Blender workbench previews of the three most affected clips."""
from pathlib import Path
import bpy
from mathutils import Matrix, Vector


# //#GPT: isolate rendering from geometry checks so the motion pass never creates cameras or materials.
def render(job, worst_mid, clips, body, pieces, actions, set_clip, size):
    shots = []
    import bmesh
    sc = bpy.context.scene
    try:
        sc.render.engine = "BLENDER_WORKBENCH"
        sc.display.shading.light = "STUDIO"
        sc.display.shading.color_type = "MATERIAL"
    except (TypeError, AttributeError):
        pass
    sc.render.resolution_x, sc.render.resolution_y = 420, 420
    sc.world = bpy.data.worlds.new("qa_bg")
    sc.world.color = (0.82, 0.8, 0.77)
    for o, col in [(o, (0.72, 0.68, 0.62, 1)) for o in body] + [(o, (0.35, 0.45, 0.6, 1)) for o in pieces]:
        m = bpy.data.materials.new("qa_" + o.name)
        m.diffuse_color = col
        o.data.materials.clear()
        o.data.materials.append(m)
    red = bpy.data.materials.new("qa_red")
    red.diffuse_color = (0.9, 0.08, 0.05, 1)
    cam = bpy.data.objects.new("qa_cam", bpy.data.cameras.new("qa_cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.type = "ORTHO"
    cam.data.clip_end = size * 100
    by_clip = {c["clip"]: c for c in clips}
    for name in sorted(worst_mid, key=lambda k: -by_clip[k]["pokes"])[:3]:
        f, pts = worst_mid[name]
        act = next(a for a in actions if a.name == name)
        set_clip(act)
        sc.frame_set(f)
        mk = bpy.data.meshes.new("qa_marks")
        bm = bmesh.new()
        r = .011 * size
        for p_, n_ in pts[:400]:
            bmesh.ops.create_icosphere(bm, subdivisions=1, radius=r, matrix=Matrix.Translation(p_ + n_ * r))
        bm.to_mesh(mk)
        bm.free()
        mo = bpy.data.objects.new("qa_marks", mk)
        mo.data.materials.append(red)
        mo.show_in_front = True   # (seen through what is in front: an armpit's skin under the arm)
        sc.collection.objects.link(mo)
        c = sum((p_ for p_, _ in pts), Vector()) / len(pts)
        nn = sum((n_ for _, n_ in pts), Vector())
        d = nn.normalized() if nn.length > 1e-9 else Vector((0, -1, 0))
        d = (d + Vector((0, 0, .25))).normalized()
        span = max(max((p_ - c).length for p_, _ in pts) * 2.6, .25 * size)
        cam.data.ortho_scale = span
        cam.location = c + d * size * 4
        cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
        fn = str(Path(job["out"]).with_name("qa_" + "".join(ch if ch.isalnum() else "_" for ch in name)[:40] + ".png"))
        sc.render.filepath = fn
        bpy.ops.render.render(write_still=True)
        shots.append([fn, f"{name} · {f}"])
        bpy.data.objects.remove(mo, do_unlink=True)
    return shots
