"""Validate and summarize an SF3D face matrix. Run with the directory from check_face_matrix.cjs."""
import csv
import json
import struct
import sys
from pathlib import Path
import numpy as np

ZONES = {'brow':'Надбровья', 'eye':'Глаза и веки', 'nose':'Нос', 'lip':'Губы',
         'jaw':'Челюсть', 'ear':'Уши', 'cheek':'Скулы'}


# //#GPT: read the actual exported streams, independent of the JS solver.
class Mesh:
    def __init__(self, path):
        self.data = path.read_bytes()
        n = struct.unpack_from('<I', self.data, 12)[0]
        self.doc = json.loads(self.data[20:20+n])
        self.start = n + 28
        self.mesh = self.doc['meshes'][0]
        self.prim = self.mesh['primitives'][0]

    def array(self, key):
        acc = self.doc['accessors'][key]
        view = self.doc['bufferViews'][acc['bufferView']]
        cols = {'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[acc['type']]
        dtype = np.dtype({5121:'u1',5123:'<u2',5125:'<u4',5126:'<f4'}[acc['componentType']])
        offset = self.start + view.get('byteOffset', 0) + acc.get('byteOffset', 0)
        return np.ndarray((acc['count'], cols), dtype, self.data, offset,
                          (view.get('byteStride',cols*dtype.itemsize), dtype.itemsize))


# //#GPT: the projected signed area of a linearly blended triangle is a
# quadratic. Check its endpoints and its interior minimum for the entire slider.
def verify(folder):
    g = Mesh(folder/'face_morph.glb')
    end = Mesh(folder/'fit_100.glb')
    indices = g.array(g.prim['indices']).reshape(-1,3)
    assert np.array_equal(indices, end.array(end.prim['indices']).reshape(-1,3))
    for k in ['JOINTS_0','WEIGHTS_0','TEXCOORD_0']:
        assert np.array_equal(g.array(g.prim['attributes'][k]),end.array(end.prim['attributes'][k])), (folder,k)
    pos = g.array(g.prim['attributes']['POSITION']).astype('d')
    delta = g.array(g.prim['targets'][-1]['POSITION']).astype('d')
    final = end.array(end.prim['attributes']['POSITION'])
    assert np.isfinite(pos+delta).all() and np.isfinite(final).all()
    assert np.allclose(pos+delta, final, atol=1e-6, rtol=2e-6)
    def edges(points):
        a,b,c = (points[ids] for ids in indices.T)
        return b-a,c-a
    u,v = edges(pos)
    x,y = edges(delta)
    n = np.cross(u,v)
    dot = lambda a,b: np.einsum('ij,ij->i',a,b)
    norm = dot(n,n)
    good = norm > 1e-21*np.ptp(pos[:,1])**4
    def coeff(vec):
        return dot(vec,n)[good]/norm[good]
    c1,c2 = coeff(np.cross(u,y)+np.cross(x,v)),coeff(np.cross(x,y))
    t = np.clip(np.divide(-c1,2*c2,where=c2>0,out=np.ones_like(c1)),0,1)
    area = np.minimum(1, np.minimum(1+c1+c2,1+t*(c1+t*c2)))
    return dict(triangles=len(indices), tested=int(good.sum()), inverted=int((area<=0).sum()),
                minArea=float(area.min()),vertices=len(pos))


def region(name):
    key = name.split('.')[1 if name.startswith(('L.', 'R.')) else 0]
    return {'lid':'eye','nostril':'nose','chin':'jaw'}.get(key,key)


# //#GPT: compare changes within each ordered pair. Raw millimetres are in
# target scale, so report relative change as well as a pooled diagnostic.
def summarize(folder):
    data = json.loads((folder/'report.json').read_text(encoding='utf-8'))
    distances = data['distances']
    def errors(group):
        return [round(float(np.mean([m[key] for m in group])),4) for key in ['before','after']]
    zones = {label:errors([x for x in distances if region(x['name'])==key]) for key,label in ZONES.items()}
    for key in (region(x['name']) for x in distances):
        assert key in ZONES,key
    crossings=json.loads((folder/'crossings.json').read_text(encoding='utf-8'))
    assert set(crossings)=={'0','25','50','75','100'}
    return dict(id=folder.name, mean=errors(distances), zones=zones,crossings=crossings,
                regressed=sum(m['after']>m['before'] for m in distances),
                layered=data['face'].get('layered',False),
                landmarks=len(distances), grid=data['face']['samples'], views=data['metrics'],
                source=data['source'], target=data['target'], sourceHeight=data['sourceHeight'],
                targetHeight=data['targetHeight'], bones=data['bones'], folds=data['folds'],
                creases=data['creases'], outside=data['outside'], check=verify(folder))


def main(root):
    results=[]
    for f in sorted(root.glob('[0-3]_[0-3]/report.json')):
        folder=f.parent
        corrected=root/'layers'/folder.name
        if (corrected/'crossings.json').is_file() and (corrected/'report.json').is_file():
            folder=corrected
        r=summarize(folder)
        r['folder']=folder.relative_to(root).as_posix()
        if folder==corrected:
            r['initialCrossings']=json.loads((f.parent/'crossings.json').read_text(encoding='utf-8'))
        results.append(r)
        print(r['id'], *r['mean'], 'depth',*[round(v['after']['depthMM']-v['before']['depthMM'],2) for v in r['views']],
              'iou',*[round(100*(v['after']['iou']-v['before']['iou']),1) for v in r['views']],
              'bad',r['folds'],r['creases'],r['check']['inverted'],[k for k,(a,b) in r['zones'].items() if b>a])
    if len(results)!=12:
        print('Incomplete',len(results))
        return
    assert {r['id'] for r in results}=={f'{i}_{j}' for i in range(4) for j in range(4) if i!=j}
    for r in results:
        assert r['landmarks']==80 and r['grid']==2401
        assert not (r['folds'] or r['creases'] or r['check']['inverted']) and r['outside']<1e-6
        assert all(new<=old for old,new in r['crossings'].values()),r['id']
        assert len(r['views'])==3 and all((root/r['folder']/('step%d.jpg'%i)).is_file() for i in range(21))
    payload=json.dumps(results,ensure_ascii=False,allow_nan=False)
    (root/'summary.json').write_text(payload,encoding='utf-8')
    with (root/'observations.csv').open('w',encoding='utf-8',newline='') as stream:
        writer=csv.writer(stream)
        writer.writerow(['source','target','angle','landmarks_before_mm','landmarks_after_mm',
                         'depth_before_mm','depth_after_mm','iou_before','iou_after','inverted','creases'])
        for r in results:
            for v in r['views']:
                writer.writerow([r['source'],r['target'],v['angle'],*r['mean'],v['before']['depthMM'],
                                 v['after']['depthMM'],v['before']['iou'],v['after']['iou'],
                                 r['check']['inverted'],r['creases']])
    print('Landmarks',np.mean([r['mean'] for r in results],axis=0),'worse',sum(r['regressed'] for r in results))
    for k in range(3):
        print('View',k,np.mean([[r['views'][k][variant][m] for variant in ('before','after')
                       for m in ('iou','depthMM')] for r in results],axis=0))
    template=Path(__file__).with_name('face_matrix.html').read_text(encoding='utf-8')
    (root/'index.html').write_text(template.replace('/*DATA*/[]',payload.replace('<',r'\u003c')),encoding='utf-8')


if __name__=='__main__':
    main(Path(sys.argv[1]))
