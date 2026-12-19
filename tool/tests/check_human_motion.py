"""Sample the deformed body against both arms in the moving chest frame."""
from motion_geometry import raycast, skin
import numpy as np
from orc_motion import b, Rig, unit
from human_body import ROOT
from human_motion import CLIPS
from pathlib import Path
import json
from scipy.spatial.transform import Rotation, Slerp

g=b.GLB(ROOT/'male_motion.glb')
h=Rig(g)
v=h.p
a,y,z=abs(v).T
f=h.body['indices']
shapes={'regular':v}
for name,t in zip(g.j['meshes'][0]['extras']['targetNames'],h.body['targets']):
 shapes[name]=v+t['POSITION']
chest=h.index['spine01']
names=np.array(h.names)
arms=np.array([any(k in n for k in ('upperarm','lowerarm','wrist','metacarpal','finger')) for n in names])
armweight=(arms[h.j]*h.w).sum(1)
body=(armweight<.2)&(y<1.46)&(y>.25)
mask=(armweight>.96)&(a>.27)
tri=f[body[f].all(1)]
idx,inv=np.unique(np.r_[tri.ravel(),np.where(mask)[0]],return_inverse=True)
tf=inv[:tri.size].reshape(-1,3)
ai=inv[tri.size:]
def clear(pts,sign):
    ids=ai[v[idx[ai],0]*sign>0]
    P=pts[ids]
    trs=pts[tf]

    widths=raycast(P,trs,sign)
    groups=a[idx[ids]]
    bands=[(.27,.33),(.33,.39),(.39,.48),(.48,.62)]
    return np.array([widths[(groups>lo)&(groups<=hi)].min() for lo,hi in bands])*1000
def check(p,m,loc):
 P,R0=h.fk(m,loc)
 pts=(skin(p,np.concatenate([R0,P[:,:,None]],axis=2)@h.inverse,h.j,h.w,idx)-P[chest])@R0[chest]@h.bind[chest].T+[0,1.3,0]
 return np.stack([clear(pts,s) for s in [1,-1]])


# //#GPT: read the actual exported shoulder translations as well as local rotation keys.
def verify(file,name):
    source=b.GLB(file)
    rig=Rig(source)
    assert np.allclose(shapes[name],rig.p,atol=1.e-6)
    assert np.array_equal(h.body['indices'],rig.body['indices'])
    report={}
    for clip in CLIPS:
        anim=next(item for item in source.j['animations'] if item['name']==clip)
        t,root,rot=rig.motion(source,clip)
        density=2 if clip in ('Walk','Run') else 3
        tt=np.sort(np.concatenate([t]+[t[:-1]+np.diff(t)*(i/density) for i in range(1,density)]))
        frames=np.stack([Slerp(t,Rotation.from_matrix(rot[:,i]))(tt).as_matrix() for i in range(len(h.names))],axis=1)
        locations=np.stack([np.interp(tt,t,x) for x in root.T],axis=1)
        positions={}
        for channel in anim['channels']:
            target=channel['target']
            if target['path']=='translation' and target['node']!=0:
                data=source.acc(anim['samplers'][channel['sampler']]['output'])
                positions[target['node']]=np.stack([np.interp(tt,t,x) for x in data.T],axis=1)
        assert sorted(positions)==[h.index['upperarm01.'+side] for side in 'LR']
        gaps=[]
        heights=[]
        for k,(m,loc) in enumerate(zip(frames,locations)):
            for i,data in positions.items():
                h.offset[i]=data[k]
            gaps.append(check(rig.p,m,loc))
            p,q=h.fk(m,loc)
            matrix=np.concatenate([q,p[:,:,None]],axis=2)@h.inverse
            heights.append(skin(rig.p,matrix,h.j,h.w,h.feet)[:,1].min()*1000)
        gap=np.array(gaps).min(axis=(1,2))
        print(file.stem,clip,len(tt),'min gap',gap.min().round(1),'key',gap.argmin()/density,
              'ground',np.round([min(heights),max(heights)],1),flush=True)
        report[clip]=dict(samples=len(tt),min_lateral_mm=float(gap.min()),min_y_mm=float(min(heights)),max_y_mm=float(max(heights)))
    return report


if __name__=='__main__':
    folder=Path('output/human_motion/animated')
    builds={'lean':'lean','normal':'regular','athletic':'athletic','builder':'muscle','full':'full','strong':'strong'}
    results={file:verify(folder/(file+'.glb'),shape) for file,shape in builds.items()}
    (ROOT/'motion_report.json').write_bytes(json.dumps(results,indent=2).encode())
    assert all(clip['min_lateral_mm']>0 for clips in results.values() for clip in clips.values())

