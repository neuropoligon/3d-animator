"""Evaluate motion contacts on the final skinned surfaces in Blender."""

import json, sys
from collections import defaultdict
from pathlib import Path
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.kdtree import KDTree
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_motion import actions, meshes, bm, masks


# //#GPT: bind to the same rig and clip set as the body mask check.
def setup():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = 30
    body = meshes("body.glb")
    bm.flatten(body)
    arm = body[0].find_armature()
    if arm is None or any(o.find_armature() != arm for o in body):
        raise ValueError("Body rig")
    parts = sorted(meshes("result.glb"), key=lambda o: o.name)
    for o in parts:
        for mod in o.modifiers:
            if mod.type == "ARMATURE":
                mod.object = arm
        o.parent = arm
        if o.find_armature() != arm:
            raise ValueError("Piece rig")
    hidden, press, _ = masks.read_mask("result.mask.json")
    free = [
        np.array(
            [v.index for v in o.data.vertices if not any(k in hidden for k in masks.candidates(v.co))], int
        )
        for o in body
    ]
    masks.apply_press(body, press)
    clips = actions(arm)
    anim = arm.animation_data_create()
    anim.action = None
    anim.use_nla = False
    for pb in arm.pose.bones:
        pb.matrix_basis.identity()
    bpy.context.view_layer.update()
    if any(o.matrix_world != Matrix.Identity(4) for o in body + parts):
        raise ValueError("Nonidentity rest transform")
    return body, parts, arm, free, clips


# //#GPT: evaluate actual Blender skinning, including pose-dependent rotations.
def frames(arm, clips):
    anim = arm.animation_data
    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
    yield "rest", 0
    arm.data.pose_position = "POSE"
    for name, (action, slot, _) in sorted(clips.items()):
        anim.action = None
        for pb in arm.pose.bones:
            pb.matrix_basis.identity()
        anim.action = action
        anim.action_slot = slot
        start, end = action.frame_range
        for f in sorted({round(start + (end - start) * i / 9) for i in range(10)}):
            bpy.context.scene.frame_set(f)
            yield name, f


def coords(obj, attr="co"):
    a = np.empty(3 * len(obj.data.vertices), np.float32)
    obj.data.vertices.foreach_get(attr, a)
    return a.reshape(-1, 3)


# //#GPT: use a fixed set of exposed body vertices near this part at rest.
class Plate:
    def __init__(self, obj, points, height):
        self.obj = obj
        self.v = coords(obj)
        self.faces = np.array([p.vertices[:] for p in obj.data.polygons])
        self.normals = [p.normal.copy() for p in obj.data.polygons]
        self.h = height
        self.depth = min(0.026 * height, np.linalg.norm(np.ptp(self.v, axis=0)) * 0.09)
        tree = BVHTree.FromPolygons(self.v.tolist(), self.faces.tolist(), all_triangles=True)
        self.ids = [
            i for i, p in enumerate(points.tolist()) if tree.find_nearest(p, self.depth * 1.35)[0] is not None
        ]
        self.rest = points
        self.baseline = {}
        self.freeze = set()
        self.pass_index = 0
        self.mirror = None
        if Path("stats.json").is_file() and json.loads(Path("stats.json").read_bytes()).get("mirrored"):
            kd = KDTree(len(self.v))
            for i, p in enumerate(self.v):
                kd.insert(p, i)
            kd.balance()
            q = self.v.copy()
            q[:, 0] = self.v[:, 0].min() + self.v[:, 0].max() - q[:, 0]
            match = [kd.find(p) for p in q]
            if max(m[2] for m in match) > height * 0.0001:
                raise ValueError("Unmatched symmetric vertices")
            self.mirror = np.array([m[1] for m in match])
        self.support = defaultdict(list)
        self.delta = np.zeros_like(self.v)
        print("PLATE", obj.name, len(self.ids), self.depth, flush=True)

    def contacts(self, dg, points, normals, collect, pose):
        obj = self.obj.evaluated_get(dg)
        if obj.matrix_world != Matrix.Identity(4):
            raise ValueError("Moving mesh node")
        tree = BVHTree.FromObject(self.obj, dg)
        out = {}
        faces = {}
        for i, x, y in zip(self.ids, points[self.ids].tolist(), normals[self.ids].tolist()):
            p, n = Vector(x), Vector(y)
            hit, direction, face, distance = tree.ray_cast(p, -n, self.depth)
            if hit is None or direction.dot(n) < 0.2:
                continue
            if tree.ray_cast(p, n, self.depth * 1.5)[0] is not None:
                continue
            out[i] = distance
            faces[i] = face
            if (
                collect
                and (self.v[self.faces[face, 0]] - self.rest[i]).dot(
                    self.v[self.faces[face, 0]] - self.rest[i]
                )
                < (self.depth * 3) ** 2
            ):
                self.support[face].append(distance)
        if collect:
            self.baseline[pose] = out
        else:
            old = self.baseline[pose]
            if self.pass_index >= 2 and (
                len(out) > len(old) or sum(out.values()) > sum(old.values()) * 1.05 + 0.0001
            ):
                self.freeze.update(faces.values())
            elif len(out) > len(old) or sum(out.values()) > sum(old.values()) * 1.015 + 0.0001:
                for i, d in out.items():
                    if i not in old or d > old[i] + 0.0005:
                        self.freeze.add(faces[i])
        return out

    # //#GPT: diffuse pressure in rest space through both walls and across duplicate UV vertices.
    def validate_start(self):
        self.base_pairs = self.crossings(self.v)

    def crossings(self, v):
        pts, ids = np.unique(v, axis=0, return_inverse=True)
        tri = ids.ravel()[self.faces]
        tree = BVHTree.FromPolygons(pts.tolist(), tri.tolist(), all_triangles=True)
        return {(i, j) for i, j in tree.overlap(tree) if i < j and not set(tri[i]) & set(tri[j])}

    def propose(self):
        self.validate_start()
        tree = KDTree(len(self.v))
        for i, p in enumerate(self.v):
            tree.insert(p, i)
        tree.balance()
        radius = self.h * 0.035
        acc = np.zeros_like(self.v, dtype=float)
        weights = np.zeros(len(self.v))
        for face, depths in self.support.items():
            pos = self.v[self.faces[face]].mean(0)
            hits = tree.find_range(pos, radius)
            ids = np.array([i for _, i, _ in hits], int)
            d = np.array([x for _, _, x in hits]) / radius
            w = (1 - d * d) ** 3 * min(6, len(depths))
            shift = min(self.h * 0.006, np.percentile(depths, 80) + 0.001 * self.h)
            acc[ids] += w[:, None] * np.array(self.normals[face]) * shift
            weights[ids] += w
        self.delta = (acc / (weights[:, None] + 2)).astype("f")
        if self.mirror is not None:
            self.delta[:] = (self.delta + self.delta[self.mirror] * [-1, 1, 1]) * 0.5
        print("SHIFT", len(self.support), np.linalg.norm(self.delta, axis=1).max(), flush=True)

    # //#GPT: freeze the entire contact triangle and taper corrections around it.
    def protect(self):
        stop = self.v[np.unique(self.faces[sorted(self.freeze)])]
        kd = KDTree(len(stop))
        for i, p in enumerate(stop):
            kd.insert(p, i)
        kd.balance()
        blend = np.clip(np.array([kd.find(p)[2] for p in self.v]) / (0.014 * self.h), 0.0, 1.0)
        if self.mirror is not None:
            blend = np.minimum(blend, blend[self.mirror])
        self.delta *= blend[:, None]
        self.freeze.clear()

    def apply(self):
        from fit_limits import limit

        self.delta = limit(self.v, self.faces, self.delta, self.mirror, self.h)
        self.obj.data.vertices.foreach_set("co", (self.v + self.delta).ravel())
        self.obj.data.update()


def measure(body, arm, free, clips, parts, collect):
    result = []
    for index, (name, f) in enumerate(frames(arm, clips)):
        if index % 30 == 0:
            progress = 0 if collect else 1 + parts[0].pass_index
            print("PROGRESS", 98 + 0.8 * (progress + index / (1 + 10 * len(clips))) / 6, flush=True)
        dg = bpy.context.evaluated_depsgraph_get()
        bs = [o.evaluated_get(dg) for o in body]
        if any(o.matrix_world != Matrix.Identity(4) for o in bs):
            raise ValueError("Moving body node")
        p, n = [np.vstack([coords(o, a)[idx] for o, idx in zip(bs, free)]) for a in ("co", "normal")]
        for j, part in enumerate(parts):
            hit = part.contacts(dg, p, n, collect, (name, f))
            result.append((name, f, j, len(hit), round(1000 * sum(hit.values()), 3)))
    return result


# //#GPT: replay local corrections and reject new intersections on the welded rest surface.
def main():
    body, objs, arm, free, clips = setup()
    rest = np.vstack([coords(o)[idx] for o, idx in zip(body, free)])
    h = np.ptp(np.vstack([coords(o) for o in body])[:, 2])
    parts = [Plate(o, rest, h) for o in objs]
    before = measure(body, arm, free, clips, parts, True)
    for part in parts:
        part.propose()
        part.apply()
    for step in range(5):
        for p in parts:
            p.pass_index = step
        after = measure(body, arm, free, clips, parts, False)
        print("CHECK", step, [len(p.freeze) for p in parts], sum(x[3] for x in after), flush=True)
        if not any(p.freeze for p in parts) or step == 4:
            break
        if step >= 2 and all(y[3] <= x[3] and y[4] <= x[4] * 1.05 + 0.1 for x, y in zip(before, after)):
            break
        for p in parts:
            if p.freeze:
                p.protect()
                p.apply()
    valid = all(not (p.crossings(p.v + p.delta) - p.base_pairs) for p in parts)
    print("NO_NEW_CROSSINGS", valid, flush=True)
    print(
        "SUMMARY",
        [
            (sum(x[3] for x in rows), sum(x[4] for x in rows), max(x[3] for x in rows))
            for rows in [before, after]
        ],
        flush=True,
    )
    Path("geometry.json").write_text(
        json.dumps(
            dict(
                before=before,
                after=after,
                valid=valid,
                maximum=float(max(np.linalg.norm(p.delta, axis=1).max() for p in parts) * 1000),
            )
        ),
        encoding="utf8",
    )
    np.savez("shifts.npz", **{str(i): np.c_[p.v, p.delta] for i, p in enumerate(parts)})


if __name__ == "__main__":
    main()
