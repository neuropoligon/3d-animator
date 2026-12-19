"""Check exported pilot animations in bind space and at every translation key."""
from pathlib import Path
import sys
import numpy as np
from orc_motion import b, Rig
from motion_geometry import raycast, skin


# //#GPT: sample the moving forearm and fingers against the torso and thighs in chest axes.
def check(file):
    g = b.GLB(file)
    rig = Rig(g)
    meta = g.j['meshes'][0]['extras']['sf3dProportions']
    height = meta['height'] / 100
    assert abs(np.ptp(rig.p[:, 1]) - height) < .005
    pts, rot = rig.fk(rig.local, rig.offset[0])
    world = np.concatenate([rot, pts[:, :, None]], axis=2)
    assert np.max(abs(world @ rig.inverse - np.eye(4)[:3])) < .00004
    feet = np.flatnonzero(rig.p[:, 1] < height * .14)
    flags = np.array([any(k in n for k in ('Arm', 'Hand')) for n in rig.names])
    arm = (flags[rig.j] * rig.w).sum(1)
    sides = np.array(['Left' in n for n in rig.names])
    left = (sides[rig.j] * rig.w).sum(1)
    distal = np.array([any(k in n for k in ('ForeArm', 'Hand')) for n in rig.names])
    mask = ((distal[rig.j] * rig.w).sum(1) > .85)
    ids = np.flatnonzero(mask)[::5]
    body = (arm < .18) & (rig.p[:, 1] > .22 * height) & (rig.p[:, 1] < .81 * height)
    faces = rig.body['indices']
    tri = faces[body[faces].all(1)]
    subset, inv = np.unique(np.r_[tri.ravel(), ids], return_inverse=True)
    tf = inv[:tri.size].reshape(-1, 3)
    ai = inv[tri.size:]
    chest = rig.index['Spine2']
    names = {c['name'] for c in g.j['animations']}
    assert names == {'Walk', 'Run', 'Punch', 'Squat'}
    total, lowest, worst, slide = 0, np.inf, np.inf, 0
    worst_key = None
    for clip in g.j['animations']:
        name = clip['name']
        time, roots, rotations = rig.motion(g, name)
        offsets = {}
        for channel in clip['channels']:
            target = channel['target']
            if target['path'] != 'translation':
                continue
            i = rig.ids.index(target['node'])
            if i:
                offsets[i] = g.acc(clip['samplers'][channel['sampler']]['output'])
        assert set(offsets) == {rig.index[s+'Arm'] for s in ('Left','Right')}
        total += len(time)
        for k, (root, turn) in enumerate(zip(roots, rotations)):
            for i, track in offsets.items():
                rig.offset[i] = track[k]
            pos, rot = rig.fk(turn, root)
            matrix = np.concatenate([rot, pos[:, :, None]], axis=2) @ rig.inverse
            assert np.isfinite(matrix).all()
            sole = skin(rig.p, matrix, rig.j, rig.w, feet)[:, 1].min()
            lowest = min(lowest, sole)
            if name == 'Squat':
                ankles = pos[[rig.index[s+'Foot'] for s in ('Left','Right')]][:, [0,2]]
                if not k:
                    start = ankles
                slide = max(slide, np.linalg.norm(ankles-start, axis=1).max())
            pts = skin(rig.p, matrix, rig.j, rig.w, subset)
            aligned = (pts-pos[chest]) @ rot[chest] @ rig.bind[chest].T / height + [0,.75,0]
            for sign in (1, -1):
                sample = aligned[ai[(left[ids]-.5)*sign > 0]]
                gap = raycast(sample, aligned[tf], sign).min()*height
                if gap < worst:
                    worst, worst_key = gap, (name, k, sign)
    print(file.stem, total, 'ground, slide, gap mm', np.round([lowest,slide,worst], 5)*1000,
          worst_key, flush=True)
    return lowest > -.002 and slide < .002 and worst > -.001


if __name__ == '__main__':
    assert sys.argv[1:]
    assert all([check(Path(f)) for f in sys.argv[1:]])
