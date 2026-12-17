"""Non-destructive sensitivity check on the source GLBs before posed corrections."""
import json
from pathlib import Path
import numpy as np
from glb_edit import load
from wear_rim_fit import geometry
from wear_triangles import bounds, pairs, crossings


# //#GPT: Apply a controlled shape change in bind coordinates, leaving anchors fixed.
def perturb(v, joints, kind, amount):
    trial = v.copy()
    if kind == "codpiece":
        trial[:,0] *= 1-amount
        return trial
    wrist = kind=="bracer"
    for side in ("left","right"):
        start = joints[side+("forearm" if wrist else "arm")]
        axis = joints[side+("hand" if wrist else "forearm")]-start
        if axis@axis<1e-10:
            raise ValueError("Degenerate limb")
        t = ((v-start)@axis)/(axis@axis)
        fraction = np.clip(t if wrist else 1-t,0,1)
        weight = fraction*fraction*(3-2*fraction)
        trial += ((v[:,0]*start[0]>0)*weight*amount)[:,None]*axis*(-1 if wrist else 1)
    return trial


# //#GPT: Keep disconnected parts separate and reject mismatched bind skeletons.
def mesh(path):
    v, joints = geometry(path)
    _,_,parts = load(path)
    faces = []
    offset = 0
    for part in parts:
        faces.append(part["F"].reshape(-1,3).astype(np.int64)+offset)
        offset += len(part["V"])
    return v.astype(float), np.concatenate(faces),joints


def audit(project):
    kinds = json.loads((project/"kinds.json").read_bytes())
    for slot, fixed in (("rerebrace","pauldron"),("bracer","glove"),("codpiece","cuisse")):
        for a in [k for k in kinds if kinds[k]==slot]:
            for b in [k for k in kinds if kinds[k]==fixed]:
                v,f,joints = mesh(project/("wear_"+a+".glb"))
                w,g,other = mesh(project/("wear_"+b+".glb"))
                common = joints.keys() & other.keys()
                if not common or any(np.linalg.norm(joints[k]-other[k])>.001 for k in common):
                    raise ValueError("Different bind skeletons")
                static = w[g]
                tree = bounds(static)
                series = []
                for percent in ([0,5,10,15,20] if slot=="codpiece" else [0,3,6,9,12]):
                    moving = perturb(v,joints,slot,percent/100)[f]
                    i,j = pairs(bounds(moving),tree)
                    count,length = 0,0.
                    for k in range(0,len(i),32768):
                        _,p,q = crossings(moving[i[k:k+32768]],static[j[k:k+32768]],eps=1e-5)
                        count += len(p)
                        length += float(np.linalg.norm(q-p,axis=1).sum())
                    series.append(dict(percent=percent,segments=count,length=length))
                yield dict(item=a,other=b,kind=slot,series=series)


if __name__=="__main__":
    import sys
    print(json.dumps(list(audit(Path(sys.argv[1]))),indent=2))
