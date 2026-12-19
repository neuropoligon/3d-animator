"""Motion QA for SF3D HM08 proportion exports, run with paths to the animated GLBs."""
import sys
from pathlib import Path
import numpy as np
from check_human_motion import b, Rig, CLIPS, h as original, idx, chest, clear, skin


# //#GPT: a uniformly scaled export can pass both stature and bind checks.
# Compare segment lengths to shoulder breadth with only the height slider active.
def check_growth(rig, meta):
    if any(v for k, v in meta.items() if k != 'height') or meta['height'] == 175:
        return

    def lengths(model):
        points, _ = model.fk(model.local, model.offset[0])
        def segment(*names):
            chain = points[[model.index[n] for n in names]]
            return np.linalg.norm(np.diff(chain, axis=0), axis=1).sum()
        return np.array([
            segment('upperarm01.L', 'upperarm01.R'),
            segment('upperleg01.L', 'lowerleg01.L', 'foot.L'),
            segment('spine05', 'spine04', 'spine03', 'spine02', 'spine01', 'clavicle.L'),
            segment('upperarm01.L', 'lowerarm01.L', 'wrist.L'),
        ])

    ratios = lengths(rig) / lengths(original)
    direction = np.sign(meta['height'] - 175)
    assert np.all(direction * (ratios[1:] - ratios[0]) > 0), ratios


# //#GPT: use the original vertex selection with the exported rig's own inverse binds.
def check(file):
    glb=b.GLB(file)
    rig=Rig(glb)
    meta=glb.j['meshes'][0]['extras']['sf3dProportions']
    assert np.array_equal(rig.body['indices'],original.body['indices'])
    pos,rot=rig.fk(rig.local,rig.offset[0])
    world=np.concatenate([rot,pos[:,:,None]],axis=2)
    assert np.max(abs(world@rig.inverse-np.eye(4)[:3]))<2e-6
    check_growth(rig, meta)
    height=np.ptp(rig.p[:,1])
    assert abs(height-meta['height']*.01)<.006
    print(file.stem,round(height,4),'m')
    rest=rig.offset.copy()
    feet=original.feet
    worst=1.
    for name in CLIPS:
        anim=next(item for item in glb.j['animations'] if item['name']==name)
        times,root,rots=rig.motion(glb,name)
        offsets={}
        for channel in anim['channels']:
            target=channel['target']
            if target['path']=='translation' and target['node']!=0:
                offsets[target['node']]=glb.acc(anim['samplers'][channel['sampler']]['output'])
        gap=[]
        sole=[]
        for k,m in enumerate(rots):
            rig.offset=rest.copy()
            for node,values in offsets.items():
                rig.offset[node]=values[k]
            p,q=rig.fk(m,root[k])
            matrix=np.concatenate([q,p[:,:,None]],axis=2)@rig.inverse
            sole.append(skin(rig.p,matrix,rig.j,rig.w,feet)[:,1].min()*1000)
            pts=skin(rig.p,matrix,rig.j,rig.w,idx)
            aligned=(pts-p[chest])@q[chest]@rig.bind[chest].T+[0,1.3,0]
            gap.append([clear(aligned,s) for s in (1,-1)])
        gap=np.array(gap)
        print(name,len(times),'foot mm',np.round([min(sole),max(sole)],2),
              'gaps mm',gap.min(axis=(0,1)).round(2),'frame',gap.min(axis=(1,2)).argmin(),flush=True)
        worst=min(worst,min(sole),gap.min())
    return worst


if __name__=='__main__':
    assert sys.argv[1:]
    values=[check(Path(p)) for p in sys.argv[1:]]
    if min(values)<-1.5:
        raise ValueError('Check measured clearance and sole height in the report')

