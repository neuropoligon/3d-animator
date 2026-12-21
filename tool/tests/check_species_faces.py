"""Check the actual morph GLBs from species_faces.cjs. Run with the output directory."""
import json
from pathlib import Path
import sys
import numpy as np
from report_face_matrix import Mesh


# //#GPT: compare the linear shape at both endpoints. A bend is reported
# only when a welded edge exceeds both 60° and its original angle by 40°.
def check(folder, pair):
    src = Mesh(folder/f'base{pair[0]}.glb')
    before = Mesh(folder/f'body{pair}.glb')
    morph = Mesh(folder/f'morph{pair}.glb')
    final = Mesh(folder/f'face{pair}.glb')
    assert all(v.doc['skins'][0]['joints']==src.doc['skins'][0]['joints'] for v in (morph,final))
    assert [a['name'] for a in final.doc['animations']]==[a['name'] for a in src.doc['animations']]
    report=[]
    for mid,mesh in enumerate(morph.doc['meshes']):
        for part,pr in enumerate(mesh['primitives']):
            end = final.doc['meshes'][mid]['primitives'][part]
            p=morph.array(pr['attributes']['POSITION']).astype('d')
            d=morph.array(pr['targets'][-1]['POSITION']).astype('d')
            q=final.array(end['attributes']['POSITION']).astype('d')
            assert np.allclose(p+d,q,rtol=2e-6,atol=1e-6)
            tri=morph.array(pr['indices']).reshape(-1,3)
            assert np.array_equal(tri,final.array(end['indices']).reshape(-1,3))
            if mid<len(src.doc['meshes']):
                start=src.doc['meshes'][mid]['primitives'][part]
                assert np.array_equal(src.array(start['indices']).reshape(-1,3),tri)
                assert np.array_equal(src.array(start['attributes']['POSITION']),p)
                if 'TEXCOORD_0' in start['attributes']:
                    assert np.array_equal(src.array(start['attributes']['TEXCOORD_0']),final.array(end['attributes']['TEXCOORD_0']))
            if not mid and not part:height=np.ptp(p[:,1])
            def edges(v):
                a,b,c=(v[x] for x in tri.T)
                return b-a,c-a
            u,v=edges(p)
            a,b=edges(d)
            dot=lambda x,y:np.einsum('ij,ij->i',x,y)
            n=np.cross(u,v)
            norm=dot(n,n)
            good=norm>1e-21*height**4
            coeff=lambda x:dot(x,n)[good]/norm[good]
            c1,c2=coeff(np.cross(a,v)+np.cross(u,b)),coeff(np.cross(a,b))
            t=np.clip(np.divide(-c1,2*c2,where=c2>0,out=np.ones_like(c1)),0,1)
            area=np.minimum(1+c1+c2,1+t*(c1+t*c2))
            row=dict(mesh=mesh['name'],part=part,vertices=len(p),triangles=len(tri),
                     inverted=int((area<=0).sum()),tested=int(good.sum()))
            if not mid and not part:
                mask=(p[:,1]>.812*height)&(abs(p[:,0])<.115*height)
                subset=tri[mask[tri].all(1)]
                control=before.array(before.prim['attributes']['POSITION']).astype('d')
                row['faceBends']=bends(p,d,subset,height)
                row['bodyOnlyBends']=bends(p,control-p,subset,height)
            if mesh.get('name')=='SF3D_Ears':
                assert row['inverted']==0
                assert mesh['extras']['targetNames']==morph.mesh['extras']['targetNames'][-1:]
                for model,primitive in ((morph,pr),(final,end)):
                    attr=primitive['attributes']
                    weights=model.array(attr['WEIGHTS_0'])
                    assert len(weights)==len(p) and np.allclose(weights[:,0],1) and not weights[:,1:].any()
                    slots=np.unique(model.array(attr['JOINTS_0'])[:,0])
                    assert len(slots)==1
                    node=next(n for n in model.doc['nodes'] if n.get('mesh')==mid)
                    head=model.doc['skins'][node['skin']]['joints'][int(slots[0])]
                    assert 'head' in model.doc['nodes'][head]['name'].lower()
                if 'TEXCOORD_0' in pr['attributes']:
                    uv=morph.array(pr['attributes']['TEXCOORD_0'])
                    assert len(uv)==len(p) and np.isfinite(uv).all()
                    assert np.array_equal(uv,final.array(end['attributes']['TEXCOORD_0']))
            report.append(row)
    result={'parts':report,'inverted':sum(v['inverted'] for v in report)}
    print(pair,'inverted',result['inverted'],'head creases',report[0]['bodyOnlyBends'],'->',report[0]['faceBends'])
    (folder/f'check{pair}.json').write_text(json.dumps(result),encoding='utf-8')


# //#GPT: independent evaluation at twenty fractions, limited to head skin.
def bends(p,d,tri,h):
    ids=np.unique(np.round(p/h,6),axis=0,return_inverse=True)[1].reshape(-1)
    pairs=[]
    edges={}
    for i,face in enumerate(ids[tri]):
        for a,b in zip(face,(face[1],face[2],face[0])):
            key=(min(a,b),max(a,b))
            if key in edges:pairs.append((edges[key],i))
            else:edges[key]=i
    l,r=np.array(pairs).T
    def angles(x):
        a,b,c=x[tri].transpose((1,0,2))
        n=np.cross(b-a,c-a)
        n/=np.maximum(1e-14,np.linalg.norm(n,axis=1)[:,None])
        return np.arccos(np.clip((n[l]*n[r]).sum(1),-1,1))*180/np.pi
    original=angles(p)
    return int(max(np.sum((original<140)&(angles(p+d*(k/20))>np.maximum(60,original+40))) for k in range(1,21)))


if __name__=='__main__':
    folder=Path(sys.argv[1])
    for name in sys.argv[2:]:check(folder,name)
