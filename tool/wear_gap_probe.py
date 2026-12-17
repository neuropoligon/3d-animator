"""Sample bind-pose clearance along radial rays. No source GLB is changed."""
import json
from pathlib import Path
import numpy as np
from glb_edit import load
from wear_rim_fit import geometry

AXES = {"bracer":("forearm","hand"),"rerebrace":("arm","forearm"),"cuisse":("upleg","leg"),
        "greave":("leg","foot")}


# //#GPT: Intersect each ring plane with triangles before casting rays in that plane.
def radii(tris,origin,axis,along,outermost=False):
    axis=axis/np.linalg.norm(axis)
    u=np.cross(axis,np.eye(3)[np.argmin(np.abs(axis))])
    u/=np.linalg.norm(u)
    basis=np.stack((u,np.cross(axis,u)),axis=1)
    z=(tris-origin)@axis
    keep=(z.min(1)<=along)&(z.max(1)>along)
    w=z[keep]-along
    points=(tris[keep]-origin)@basis
    angle=np.arange(48)*np.pi/24
    rays=np.stack((np.cos(angle),np.sin(angle)),axis=1)
    if not len(w):return np.full(48,np.nan)
    single=(w>0).sum(1)==1
    i=np.where(single,w.argmax(1),w.argmin(1))
    row=np.arange(len(i))
    def cut(j):
        a=w[row,i]/(w[row,i]-w[row,j])
        return points[row,i]+a[:,None]*(points[row,j]-points[row,i])
    a=cut((i+1)%3)
    v=cut((i+2)%3)-a
    def cross(a,b):
        return a[...,0]*b[...,1]-a[...,1]*b[...,0]
    den=cross(rays[:,None],v)
    with np.errstate(divide="ignore",invalid="ignore"):
        distance=cross(a,v)/den
        t=cross(a,rays[:,None])/den
    valid=(distance>0)&(t>=-1e-8)&(t<=1+1e-8)
    r=(np.where(valid,distance,-np.inf).max(1) if outermost
       else np.where(valid,distance,np.inf).min(1))
    return np.where(np.isfinite(r),r,np.nan)


def panels(path, suffix=None):
    doc,_,parts=load(path)
    if suffix is None: parts=[max(parts,key=lambda p:len(p["V"]))]
    else: parts=[p for p in parts if doc["materials"][p["p"]["material"]].get("name","").endswith(suffix)]
    if not parts:return None
    return np.concatenate([p["V"][p["F"].reshape(-1,3)] for p in parts]).astype(float)


# //#GPT: Use the unpressed skin and include only fabric physically present on the same ray.
def scan(project):
    kinds=json.loads((project/"kinds.json").read_bytes())
    skin=panels(project/"character.glb")
    height=np.ptp(skin[:,:,1])
    mm=1750/height
    def src(item):return project/("wear_"+item+".glb")
    for item,kind in kinds.items():
        if kind not in AXES:continue
        shell=panels(src(item),"_plate")
        if shell is None: continue
        _,joints=geometry(src(item))
        backing="undercloth" if kind in ("bracer","rerebrace") else "trousers"
        fabric=[panels(src(k),("_plate","_mail")) for k,v in kinds.items() if v==backing]
        fabric.append(panels(src(item),"_mail"))
        cloth=[p for p in fabric if p is not None]
        rows=[]
        for side in ("left","right"):
            a,b=(joints[side+s] for s in AXES[kind])
            delta=b-a
            length=np.linalg.norm(delta)
            if length<1e-6:continue
            for t in np.linspace(.2,.8,7):
                def cast(mesh,last=False):
                    return radii(mesh,a,delta,length*t,last)
                body=cast(skin)
                inside=cast(shell)
                lower=body.copy()
                for mesh in cloth:
                    r=cast(mesh,True)
                    lower=np.where((r>=lower)&(r<body+.035*height),r,lower)
                ok=(body>0)&(body<length*.65)&(inside>0)&(inside<length*.75)
                rows.extend(zip((inside[ok]-body[ok])*mm,(inside[ok]-lower[ok])*mm))
        if not rows:continue
        gaps=np.array(rows)
        yield dict(item=item,kind=kind,rays=len(rows),
                   skin=np.round(np.percentile(gaps[:,0],[10,50,90]),2).tolist(),
                   support=np.round(np.percentile(gaps[:,1],[10,50,90]),2).tolist(),
                   tight=int((gaps[:,1]<=0).sum()),fabric=int((gaps[:,0]-gaps[:,1]>.01).sum()))


if __name__=="__main__":
    import sys
    print(json.dumps(list(scan(Path(sys.argv[1]))),indent=2))
