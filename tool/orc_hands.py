"""Preserve the pilot's finger spacing and carry the armature to the evolved hands."""
import numpy as np
from scipy.spatial.transform import Rotation
from orc_body import ramp


# //#GPT: give the palm and all five digits the same transform instead of skin-nearest warping.
def hand(points):
    side = np.where(points[:,0:1]<0,-1.,1.)
    local = points.copy()
    local[:,0:1] *= side
    rotation = Rotation.from_euler('xyz',[10,-13,-9],degrees=True)
    offsets = (local-[.352,.782,-.031])*[1.13,1.24,1.31]
    mapped = rotation.apply(offsets)+[.434,.774,-.007]
    mapped[:,0:1] *= side
    return mapped


# //#GPT: fade over the distal forearm, before the first thumb weights.
def fit(start, current):
    ids = abs(start[:,0])>.27
    weight = ramp(abs(start[ids,0]),.27,.35)
    current[ids] += (hand(start[ids])-current[ids])*weight[:,None]


# //#GPT: move pivots and inverse binds together, leaving the baked skin in its rest pose.
def bind(glb):
    skin = glb.j['skins'][0]
    joints = skin['joints']
    nodes = glb.j['nodes']
    world, parent = glb.node_world()
    positions = np.array([mat[:3,3] for mat in world])
    moved = set()
    for idx in joints:
        name = nodes[idx]['name'].split(':')[-1]
        if 'Hand' in name:
            positions[idx] = hand(positions[idx:idx+1])[0]
        elif name.endswith('ForeArm'):
            positions[idx] = [np.sign(positions[idx,0])*.291,.782,-.040]
        elif name.endswith('Arm'):
            positions[idx] = [np.sign(positions[idx,0])*.156,.800,-.035]
        else:
            continue
        moved.add(idx)
    for idx in moved:
        prev = parent[idx]
        local = np.linalg.solve(world[prev][:3,:3], positions[idx]-positions[prev])
        nodes[idx]['translation'] = local.tolist()
    world, _ = glb.node_world()
    accessor = glb.j['accessors'][skin['inverseBindMatrices']]
    view = glb.j['bufferViews'][accessor['bufferView']]
    matrices = np.frombuffer(glb.bin, dtype='<f4', offset=view.get('byteOffset',0)+accessor.get('byteOffset',0),
                             count=16*len(joints)).reshape(-1,4,4)
    for i, idx in enumerate(joints):
        if idx in moved:
            matrices[i] = np.linalg.inv(world[idx]).T
    print('Rebound arm and hand joints',len(moved))
