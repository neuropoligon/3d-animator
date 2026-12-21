"""Count strict non-coplanar triangle crossings in the SF3D Mixamo head region."""
import json
import sys
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree
from report_face_matrix import Mesh


# //#GPT: exclude shared corners and UV seams. Count only segments piercing
# triangle interiors, not boundary contacts or coplanar overlap.
def pierces(a,b):
    e,f=b[:,1]-b[:,0],b[:,2]-b[:,0]
    normal=np.cross(e,f)
    sides=np.einsum('ijk,ik->ij',a-b[:,:1],normal)
    result=np.zeros(len(a),bool)
    dot=lambda x,y:np.einsum('ij,ij->i',x,y)
    for i in range(3):
        j=(i+1)%3
        sel=np.flatnonzero(sides[:,i]*sides[:,j]<0)
        if not len(sel):
            continue
        x,y=sides[sel,i],sides[sel,j]
        t=x/(x-y)
        n=normal[sel]
        p=a[sel,i]+t[:,None]*(a[sel,j]-a[sel,i])-b[sel,0]
        u=dot(np.cross(p,f[sel]),n)
        v=dot(np.cross(e[sel],p),n)
        area=dot(n,n)
        result[sel]|=(u>area*1e-6)&(v>area*1e-6)&(u+v<area*(1-1e-6))&(t>1e-6)&(t<1-1e-6)
    return result


# //#GPT: an intersecting pair's centroid separation cannot exceed
# twice the larger bounding radius. Query from that triangle.
def crossings(p,tri,weld):
    xyz=p[tri]
    center=xyz.mean(1)
    radii=np.linalg.norm(xyz-center[:,None,:],axis=2).max(1)
    lists=cKDTree(center).query_ball_point(center,radii*2+1e-9)
    i=np.repeat(np.arange(len(tri)),[len(a) for a in lists])
    j=np.concatenate(lists)
    use=(radii[i]>radii[j])|((i>j)&(radii[i]==radii[j]))
    i,j=i[use],j[use]
    low,high=xyz.min(1),xyz.max(1)
    use=((low[i]<=high[j])&(low[j]<=high[i])).all(1)
    i,j=i[use],j[use]
    corners=weld[tri]
    use=~(corners[i,:,None]==corners[j,None,:]).any((1,2))
    a,b=xyz[i[use]],xyz[j[use]]
    return int(np.count_nonzero(pierces(a,b)|pierces(b,a)))


def scan(folder,prior):
    mesh=Mesh(folder/'face_morph.glb')
    p=mesh.array(mesh.prim['attributes']['POSITION']).astype('d')
    change=mesh.array(mesh.prim['targets'][-1]['POSITION']).astype('d')
    indices=mesh.array(mesh.prim['indices']).reshape(-1,3)
    # These four FBXs use Z-up mesh coordinates before the root transform.
    lo,hi=p[:,2].min(),p[:,2].max()
    assert abs(lo)<1e-4 and hi>1.5
    use=(p[:,2]>.795*hi)&(abs(p[:,0])<.15*hi)
    tri=indices[use[indices].all(1)]
    weld=np.unique(np.round(p/hi,6),axis=0,return_inverse=True)[1].reshape(-1)
    scores={}
    for step in [0,25,50,75,100]:
        x=p+change*(step/100)
        new=crossings(x,tri,weld)
        old=new
        if step:
            control=Mesh(prior/(folder.name+'_'+str(step)+'.glb'))
            old=crossings(control.array(control.prim['attributes']['POSITION']).astype('d'),tri,weld)
        scores[step]=[old,new]
    print(folder.name,len(tri),scores,flush=True)
    (folder/'crossings.json').write_text(json.dumps(scores),encoding='utf-8')


if __name__=='__main__':
    root,prior=map(Path,sys.argv[1:3])
    for name in sys.argv[3:] or sorted(f.parent.name for f in root.glob('?_?/report.json')):
        scan(root/name,prior)
