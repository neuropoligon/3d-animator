"""Local in-place motion checks for the evolved archer rig."""
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation as R, Slerp
import body_morph as b

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT/'work/body_morph/orc'
SOURCE = ROOT/'export/character/archer_wiry_1/archer_wiry_1_fbx.glb'


def unit(v):
    return v/np.maximum(np.linalg.norm(v,axis=-1,keepdims=True),1e-10)


def turn(a,b0):
    a,b0 = unit(a),unit(b0)
    return R.from_quat(np.r_[np.cross(a,b0),1+a@b0]).as_matrix()


# //#GPT: FK in the original GLB's rest axes with the orc's actual segment lengths.
class Rig:
    def __init__(self,g):
        self.g = g
        skin = g.j['skins'][0]
        self.ids = skin['joints']
        self.names, self.rest, _, self.parents = b.skin_joints(g)
        self.index = {n.split(':')[-1]:i for i,n in enumerate(self.names)}
        nodes = [g.j['nodes'][i] for i in self.ids]
        self.offset = np.array([n['translation'] for n in nodes])
        self.local = R.from_quat([n['rotation'] for n in nodes]).as_matrix()
        self.inverse = g.acc(skin['inverseBindMatrices']).reshape(-1,4,4).transpose(0,2,1)
        self.bind = np.linalg.inv(self.inverse)[:,:3,:3]
        self.body = g.prim(0,0)
        self.p = self.body['POSITION'].astype(float)
        self.j = self.body['JOINTS_0']
        self.w = self.body['WEIGHTS_0']
        self.feet = np.flatnonzero(self.p[:,1]<.136)
        assert all(i>j for i,j in self.parents.items())

    def fk(self,rot,root):
        pos = np.empty_like(self.offset)
        world = np.empty_like(rot)
        pos[0],world[0] = root,rot[0]
        for i in range(1,len(self.names)):
            parent = self.parents[i]
            world[i] = world[parent]@rot[i]
            pos[i] = pos[parent]+world[parent]@self.offset[i]
        return pos,world

    def pose(self,rot,root,ids):
        p,r = self.fk(rot,root)
        matrix = np.concatenate([r,p[:,:,None]],axis=2)@self.inverse
        blend = np.einsum('ijkl,ij->ikl',matrix[self.j[ids]],self.w[ids])
        return np.einsum('ijk,ik->ij',blend[:,:,:3],self.p[ids])+blend[:,:,3]

    # //#GPT: direct rotation transfer only between matching rest axes. Reject a different source.
    def motion(self,source,name):
        clip = next(c for c in source.j['animations'] if c['name']==name)
        channels = {}
        for ch in clip['channels']:
            target = ch['target']
            node = source.j['nodes'][target['node']]
            if node['name'] not in self.names:
                continue
            idx = self.names.index(node['name'])
            sampler = clip['samplers'][ch['sampler']]
            if target['path']=='rotation':
                assert np.allclose(self.local[idx],R.from_quat(node['rotation']).as_matrix(),atol=1e-4)
            channels[idx,target['path']] = (source.acc(sampler['input']).ravel(),source.acc(sampler['output']))
        t,root = channels[0,'translation']
        rotations = np.tile(self.local,(len(t),1,1,1))
        for i in range(len(self.names)):
            if (i,'rotation') not in channels:
                continue
            times,quats = channels[i,'rotation']
            if len(times)>2:
                rotations[:,i] = Slerp(times,R.from_quat(quats))(t.clip(times[0],times[-1])).as_matrix()
            else:
                rotations[:,i] = R.from_quat(quats[0]).as_matrix()
        return t-t[0],root.astype(float),rotations

    # //#GPT: analytic two-link solve. The knee pole stays outside the abdomen during deep flexion.
    def leg(self,rot,root,side,ankle,pole,foot):
        i = self.index[side+'UpLeg']
        pos,world = self.fk(rot,root)
        axis = unit(ankle-pos[i])
        dist = np.linalg.norm(ankle-pos[i])
        upper,lower = np.linalg.norm(self.offset[i+1:i+3],axis=1)
        along = (upper**2-lower**2+dist**2)/(2*dist)
        perp = unit(pole-axis*(axis@pole))
        knee = pos[i]+axis*along+perp*np.sqrt(max(0,upper**2-along**2))
        for k,goal in ((i,knee),(i+1,ankle)):
            pos,world = self.fk(rot,root)
            delta = turn(pos[k+1]-pos[k],goal-pos[k])
            rot[k] = world[self.parents[k]].T@delta@world[k]
        _,world = self.fk(rot,root)
        rot[i+2] = world[i+1].T@foot

    def squat(self):
        time = np.linspace(0,2.4,73)
        roots = np.tile(self.offset[0],(len(time),1))
        rotations = np.tile(self.local,(len(time),1,1,1))
        for t,root,rot in zip(time,roots,rotations):
            amount = np.sin(np.pi*t/time[-1])**2
            root += [0,-.015-.209*amount,-.009-.138*amount]
            for joint,degrees in [('Spine',14),('Spine1',9),('Spine2',5),('Neck',-14),('Head',-9)]:
                i = self.index[joint]
                _,w = self.fk(rot,root)
                rot[i] = w[self.parents[i]].T@R.from_euler('x',amount*degrees,degrees=True).as_matrix()@w[i]
            for side,sign in [('Left',1),('Right',-1)]:
                i = self.index[side+'Foot']
                self.leg(rot,root,side,self.rest[i],[sign*.48,0,1],self.bind[i])
                i = self.index[side+'Arm']
                _,w = self.fk(rot,root)
                direction = np.array([sign*.38,-.9+.99*amount,.29+.65*amount])
                rot[i] = w[self.parents[i]].T@turn(w[i]@self.offset[i+1],direction)@w[i]
                _,w = self.fk(rot,root)
                target = [sign*.08,-.59+.9*amount,.89]
                rot[i+1] = w[i].T@turn(w[i+1]@self.offset[i+2],target)@w[i+1]
        return time,roots,rotations


# //#GPT: animation buffer views have no GPU vertex target.
def bake(g,rig,name,t,root,rot,translations=None):
    def acc(data):
        idx = g.add_accessor(data,minmax=True)
        g.j['bufferViews'][g.j['accessors'][idx]['bufferView']].pop('target',None)
        return idx
    clip = {'name':name,'channels':[],'samplers':[]}
    stamp = acc(t[:,None])
    def add(i,path,values):
        target = {'node':rig.ids[i],'path':path}
        clip['channels'].append({'sampler':len(clip['samplers']),'target':target})
        clip['samplers'].append({'input':stamp,'output':acc(values),'interpolation':'LINEAR'})
    add(0,'translation',root)
    for i,positions in (translations or {}).items():
        add(i,'translation',positions)
    for i in range(len(rig.names)):
        if np.max(abs(rot[:,i]-rig.local[i]))<1e-5:
            continue
        quat = R.from_matrix(rot[:,i]).as_quat()
        for k in range(1,len(quat)):
            if quat[k]@quat[k-1]<0:
                quat[k]*=-1
        add(i,'rotation',quat)
    g.j.setdefault('animations',[]).append(clip)

