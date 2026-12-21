"""Measure body shapes in neutral, height-normalised space for SF3D Mixamo GLBs."""
from pathlib import Path
import json
import struct
import sys
import cv2
import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

folder=Path(sys.argv[1])
meta=json.loads((folder/'matrix.json').read_text(encoding="utf-8"))
cv2.setNumThreads(1)


# //#GPT: sample the same bound rest triangles as the viewer, not a local FBX axis box.
def body(key):
    b=(folder/(key+'.glb')).read_bytes()
    length=struct.unpack_from('<I',b,12)[0]
    doc=json.loads(b[20:20+length])
    def read(index,width):
        acc=doc['accessors'][index]
        view=doc['bufferViews'][acc['bufferView']]
        off=28+length+view.get('byteOffset',0)+acc.get('byteOffset',0)
        dt=np.dtype({5126:'<f4',5125:'<u4',5123:'<u2',5121:'u1'}[acc['componentType']])
        return np.ndarray((acc['count'],width),dtype=dt,buffer=b,offset=off,
                          strides=(view.get('byteStride',dt.itemsize*width),dt.itemsize))
    mats={}
    def visit(i,base):
        n=doc['nodes'][i]
        m=np.eye(4)
        m[:3,:3]=Rotation.from_quat(n.get('rotation',[0,0,0,1])).as_matrix()*n.get('scale',[1]*3)
        m[:3,3]=n.get('translation',[0]*3)
        mats[i]=base@m
        for child in n.get('children',[]):visit(child,mats[i])
    for i in doc['scenes'][doc.get('scene',0)]['nodes']:visit(i,np.eye(4))
    skin=doc['skins'][0]
    m=mats[skin['joints'][0]]@read(skin['inverseBindMatrices'],16)[0].reshape(4,4).T
    pr=max((p for mesh in doc['meshes'] for p in mesh['primitives']),
           key=lambda p:doc['accessors'][p['attributes']['POSITION']]['count'])
    x=read(pr['attributes']['POSITION'],3)@m[:3,:3].T+m[:3,3]
    x[:,1]-=x[:,1].min()
    x/=x[:,1].max()
    # Match the coordinate system of anatomy.ts. Do not penalise different
    # pivot positions in FBX files as though they were differences in build.
    x[:,0]-=(x[:,0].min()+x[:,0].max())*.5
    waist=x[(x[:,1]>.56)&(x[:,1]<.64)&(abs(x[:,0])<.075),2]
    x[:,2]-=np.percentile(waist,[5,95]).mean()
    indices=read(pr['indices'],1).reshape(-1,3)
    return x,indices


def masks(x,tri):
    for axis in (0,2):
        img=np.zeros((1024,1800),np.uint8)
        xy=np.rint(x[:,[axis,1]]*1000+[900,10]).astype(np.int32)
        assert xy.min()>=0 and xy[:,0].max()<1800
        for t in xy[tri]:cv2.fillConvexPoly(img,t,1)
        yield img


def measure(key):
    x,tri=body(key)
    # Bidirectional distances at vertices and triangle centroids, in parts per thousand of height.
    points=np.vstack([np.unique(x,axis=0),x[tri].mean(1)])
    return list(masks(x,tri)),points,cKDTree(points)


def compare(a,b):
    iou=[float((x&y).sum()/(x|y).sum()) for x,y in zip(a[0],b[0])]
    dist=np.r_[a[2].query(b[1])[0],b[2].query(a[1])[0]]*1000
    return dict(front=iou[0],side=iou[1],median=float(np.median(dist)),p95=float(np.percentile(dist,95)))


bases=[measure('base'+str(i)) for i in range(4)]
result={}
for key in sorted(meta['pairs']):
    i,j=map(int,key.split('_'))
    score=[compare(bases[i],bases[j])]
    for k in meta['levels']:
        score.append(compare(measure(key+'_'+str(k)),bases[j]))
    result[key]=score
    print(key,' '.join('%.3f/%.3f'%(s['front'],s['side']) for s in score),'p95 %.2f'%score[-1]['p95'],flush=True)
    (folder/'shape.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
