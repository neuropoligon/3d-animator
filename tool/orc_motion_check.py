"""Create independent QA takes. Run after generating unarmed_source.glb with the local Blender retargeter."""
import json
import numpy as np
from orc_motion import b, FOLDER, SOURCE, Rig, bake, unit, turn
from orc_body import ramp


def sole(rig,root,rot):
    return np.array([rig.pose(m,p,rig.feet)[:,1].min() for p,m in zip(root,rot)])


# //#GPT: keep the bulky triceps below the shoulder on the backswing, preserving arm length and timing.
def backswing(rig, root, rot):
    for p,m in zip(root,rot):
        pos,world = rig.fk(m,p)
        for side in ('Left','Right'):
            i = rig.index[side+'Arm']
            axis = unit(pos[i+1]-pos[i])
            angle = np.arcsin(np.clip(axis[1],-1,1))
            amount = ramp(-axis[2],.22,.78)*ramp(angle,-1.15,.42)
            target = angle-.40*amount
            direction = unit(axis*[1,0,1])*np.cos(target)+[0,np.sin(target),0]
            m[i] = world[rig.parents[i]].T@turn(axis,direction)@world[i]


# //#GPT: preserve the flight clearance in a run, and close the loop one sampling step after its last frame.
def ground(name,rig,t,root,rot,reference):
    if name=='Run':
        backswing(rig,root,rot)
    low = sole(rig,root,rot)
    altitude = np.maximum(0,reference-.006) if name=='Run' else np.zeros(len(t))
    root[:,1] += altitude-low
    if name in ('Walk','Run'):
        t = np.r_[t,t[-1]+np.median(np.diff(t))]
        root = np.concatenate([root,root[:1]])
        rot = np.concatenate([rot,rot[:1]])
    return t,root,rot


# //#GPT: measure edges crossing the bends against each build's own neutral pose.
def strain(rig,root,rot):
    tri = rig.body['indices']
    edges = np.unique(np.sort(np.vstack([tri[:,[0,1]],tri[:,[1,2]],tri[:,[2,0]]]),axis=1),axis=0)
    p = rig.p
    a,c = edges.T
    valid = np.linalg.norm(p[a]-p[c],axis=1)>.001
    edges = edges[valid]
    x,y,z = abs(p[edges].mean(1)).T
    regions = {'knee':abs(y-.296)<.047,'hip':(abs(y-.49)<.056),
               'elbow':(abs(x-.291)<.043)&(y>.68),'shoulder':(abs(x-.156)<.048)&(y>.71),
               'wrist':(abs(x-.434)<.025)&(y>.68),'neck':(y>.817)&(y<.881)&(x<.075)}
    selected = np.logical_or.reduce(list(regions.values()))
    ids,inv = np.unique(edges[selected],return_inverse=True)
    i,j = inv.reshape(-1,2).T
    base = np.linalg.norm(p[ids[i]]-p[ids[j]],axis=1)
    ratios = []
    for m,r in zip(rot,root):
        pts = rig.pose(m,r,ids)
        ratios.append(np.linalg.norm(pts[i]-pts[j],axis=1)/base)
    ratio = np.array(ratios)
    return {k:np.quantile(ratio[:,v[selected]],[.01,.99]).round(3).tolist() for k,v in regions.items()}


# //#GPT: keep the test tracks separate so ordinary character downloads remain animation-free.
def save_tracks(g, destination=FOLDER/'orc_clips.glb'):
    for key in ('textures','samplers','extensionsUsed','skins','materials','meshes','images'):
        g.j.pop(key,None)
    for node in g.j['nodes']:
        node.pop('skin',None)
        node.pop('mesh',None)
    old = g.bin
    g.bin = bytearray()
    accessors,views = g.j['accessors'],g.j['bufferViews']
    g.j['accessors'],g.j['bufferViews'] = [],[]
    used = {}
    for anim in g.j['animations']:
        for sample in anim['samplers']:
            for key in ('input','output'):
                i = sample[key]
                if i not in used:
                    a = accessors[i]
                    view = views[a['bufferView']]
                    start = view['byteOffset']
                    a['bufferView'] = g.add_buffer_view(np.frombuffer(old,dtype=np.uint8,offset=start,count=view['byteLength']))
                    used[i] = len(g.j['accessors'])
                    g.j['accessors'].append(a)
                sample[key] = used[i]
    g.save(destination)


# //#GPT: reuse the shared motion axes but solve feet and squat on the original goblin.
def goblin_tracks(glb, destination=FOLDER/'goblin_clips.glb'):
    rig = Rig(glb)
    source = b.GLB(FOLDER/'orc_clips.glb')
    evolved = Rig(b.GLB(FOLDER/'evolved.glb'))
    glb.j['animations'] = []
    for name in ['Walk','Run','Punch','Squat']:
        if name == 'Squat':
            t, root, rot = rig.squat()
            altitude = 0.
        else:
            t, root, rot = rig.motion(source, name)
            altitude = np.maximum(0,sole(evolved, root, rot)) if name == 'Run' else 0.
        root[:,1] += altitude-sole(rig, root, rot)
        bake(glb,rig,name,t,root,rot)
    save_tracks(glb, destination)


def build():
    source = b.GLB(SOURCE)
    free = b.GLB(FOLDER/'unarmed_source.glb')
    report = {}
    refs = {}
    for take in ('before','motion'):
        glb = b.GLB(FOLDER/('rig_baseline.glb' if take=='before' else 'evolved.glb'))
        rig = Rig(glb)
        report[take] = {}
        for name in ['Walk','Run','Punch','Squat']:
            t,root,rot = rig.squat() if name=='Squat' else rig.motion(source if name=='Punch' else free,name)
            if take=='before':
                refs[name] = sole(rig,root,rot)
            else:
                t,root,rot = ground(name,rig,t,root,rot,refs[name])
            heights = sole(rig,root,rot)*1000
            stats = strain(rig,root,rot)
            stats.update(ground=[round(float(heights.min()),3),round(float(heights.max()),3)],
                         seconds=round(float(t[-1]),3),frames=len(t))
            report[take][name] = stats
            print(take,name,stats,flush=True)
            bake(glb,rig,name,t,root,rot)
        glb.save(FOLDER/f'orc_{take}.glb')
    save_tracks(glb)
    pilot = SOURCE.parent/'archer_wiry_1_landmarks_rigged.glb'
    if pilot.exists():
        goblin_tracks(b.GLB(pilot))
    (FOLDER/'motion_check.json').write_bytes(json.dumps(report,indent=2).encode())


if __name__=='__main__':
    build()
