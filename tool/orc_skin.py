"""Adjust the final orc skeleton and skin without changing the bind-pose shape or morphs."""
import numpy as np
from orc_body import ramp
from orc_support import support


# //#GPT: place pivots at the evolved skin's joint bands, preserving the local bone axes.
def align_legs(g):
    skin = g.j['skins'][0]
    js = skin['joints']
    world, parent = g.node_world()
    pos = np.array([m[:3,3] for m in world])
    pivots = {'UpLeg':(.077,.536,-.007), 'Leg':(.099,.296,-.012),
              'Foot':(.121,.081,-.036),'ToeBase':(.146,.027,.073),'Heel':(.122,.007,-.082)}
    moves = []
    for i,idx in enumerate(js):
        name = g.j['nodes'][idx]['name'].split(':')[-1]
        key = name.removeprefix('Left').removeprefix('Right')
        if key in pivots:
            pos[idx] = pivots[key]
            if name.startswith('Right'):
                pos[idx,0] *= -1
            moves.append((i,idx))
    matrices = g.acc(skin['inverseBindMatrices']).reshape(-1,4,4)
    for i,idx in moves:
        prev = parent[idx]
        g.j['nodes'][idx]['translation'] = np.linalg.solve(world[prev][:3,:3],pos[idx]-pos[prev]).tolist()
        world[idx][:3,3] = pos[idx]
        matrices[i] = np.linalg.inv(world[idx]).T
    acc = g.j['accessors'][skin['inverseBindMatrices']]
    acc['bufferView'] = g.add_buffer_view(matrices)
    acc['byteOffset'] = 0


# //#GPT: blend on either side of the joint, leaving all other local influences in place.
def hinge(w, parent, child, distance, radius):
    mass = w[:,parent]+w[:,child]
    blend = .76*ramp(mass,.86,.995)*(1-ramp(abs(distance),radius,1.35*radius))
    shift = (mass*ramp(distance,-radius,radius)-w[:,child])*blend
    w[:,child] += shift
    w[:,parent] -= shift


# //#GPT: keep the lip line and eyelid rim on the moving head; retain jaw and lip weights.
def skin_weights(g):
    skin = g.j['skins'][0]
    index = {g.j['nodes'][n]['name'].split(':')[-1]:i for i,n in enumerate(skin['joints'])}
    for pi,prim in enumerate(g.j['meshes'][0]['primitives']):
        data = g.prim(0,pi)
        x,y,z = data['POSITION'].T
        w = np.zeros((len(x),len(index)))
        row = np.arange(len(x))[:,None]
        np.add.at(w,(row,data['JOINTS_0']),data['WEIGHTS_0'])
        mask = ramp(y,.822,.847)*ramp(z,.017,.053)*(1-ramp(abs(x),.055,.084))
        for key in ['Neck','LeftShoulder','RightShoulder','Spine2']:
            amount = w[:,index[key]]*mask
            w[:,index['Head']] += amount
            w[:,index[key]] -= amount
        if pi==0:
            for side,sign in [('Left',1),('Right',-1)]:
                hinge(w,index[side+'UpLeg'],index[side+'Leg'],.296-y,.076)
                hinge(w,index[side+'Arm'],index[side+'ForeArm'],x*sign-.291,.076)
                hinge(w,index[side+'Shoulder'],index[side+'Arm'],x*sign-.155,.077)
            support(w,index,data['POSITION'])
        ids = np.argsort(-w,axis=1)[:,:4]
        weights = w[row,ids]
        weights /= weights.sum(1,keepdims=True)
        for key,array in [('JOINTS_0',ids),('WEIGHTS_0',weights)]:
            acc = g.j['accessors'][prim['attributes'][key]]
            view = g.j['bufferViews'][acc['bufferView']]
            dtype = {5121:'u1',5123:'<u2',5126:'<f4'}[acc['componentType']]
            buf = np.frombuffer(g.bin,dtype=dtype,offset=view.get('byteOffset',0)+acc.get('byteOffset',0),
                                count=array.size).reshape(array.shape)
            buf[:] = array
            del buf
