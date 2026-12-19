"""Local tessellation of the transition skin, shared by both endpoints."""
import numpy as np
import body_morph as b
from orc_face import ramp, bell, prevent_folds


# //#GPT: split common edges once, including the neighbour across the selection boundary.
def split_edges(p, f):
    pairs, inverse = np.unique(np.sort(f[:, [[0,1],[1,2],[2,0]]], axis=2).reshape(-1,2),
                               axis=0, return_inverse=True)
    mid = p[pairs].mean(1)*1000
    x,y,z = mid.T
    size = np.linalg.norm(p[pairs[:,0]]-p[pairs[:,1]], axis=1)*1000
    torso = (y>573)&(y<822)&(z>36)&(abs(x)<124)&(size>5)
    lip = (y>862)&(y<898)&(z>56)&(abs(x)<47)&(size>1.3)
    ids = np.full(len(pairs),-1)
    pairs = pairs[torso|lip]
    ids[torso|lip] = np.arange(len(pairs))+len(p)
    mids = ids[inverse.ravel()].reshape(-1,3)
    counts = (mids>=0).sum(1)
    all_faces = [f[counts==0]]
    def add(*trios):
        all_faces.extend(np.column_stack(t) for t in trios)
    a,c,d = f[counts==3].T
    i,j,k = mids[counts==3].T
    add((a,i,k),(i,c,j),(j,d,k),(i,j,k))
    for rot in range(3):
        m = np.roll(mids,-rot,axis=1)
        tri = np.roll(f,-rot,axis=1)
        single = (counts==1)&(m[:,0]>=0)
        a,c,d = tri[single].T
        i = m[single,0]
        add((a,i,d),(i,c,d))
        double = (counts==2)&(m[:,2]<0)
        a,c,d = tri[double].T
        i,j = m[double,:2].T
        add((a,i,d),(i,j,d),(i,c,j))
    return pairs, np.vstack(all_faces)


# //#GPT: keep the original T-pose surface, UV seams and four strongest joint weights.
def refine(g, prim, points, end, faces):
    attrs = prim['attributes']
    data = {k:g.acc(i) for k,i in attrs.items()}
    for _ in range(2):
        pairs, faces = split_edges(end, faces)
        end = np.vstack([end,end[pairs].mean(1)])
        points = np.vstack([points,points[pairs].mean(1)])
        joints = data['JOINTS_0'][pairs].reshape(-1,8)
        weights = data['WEIGHTS_0'][pairs].reshape(-1,8)
        merged = np.zeros((len(pairs),len(g.j['skins'][0]['joints'])))
        rows = np.arange(len(pairs))[:,None]
        np.add.at(merged,(rows,joints),weights)
        use = np.argsort(-merged,axis=1)[:,:4]
        w = merged[rows,use]
        for key, array in data.items():
            if key=='JOINTS_0':
                extra = use
            elif key=='WEIGHTS_0':
                extra = w/w.sum(1,keepdims=True)
            else:
                extra = array[pairs].mean(1)
                if key=='NORMAL':
                    extra /= np.maximum(np.linalg.norm(extra,axis=1,keepdims=True),1e-10)
            data[key] = np.vstack([array,extra.astype(array.dtype)])
    def unsigned(values, kind, target):
        view = g.add_buffer_view(values,target)
        g.j['accessors'].append({'bufferView':view, 'type':kind, 'count':len(values),
                                 'componentType':5123 if values.itemsize==2 else 5125})
        return len(g.j['accessors'])-1
    for key, array in data.items():
        if key=='JOINTS_0':
            attrs[key] = unsigned(array.astype('<u2'),'VEC4',34962)
        else:
            attrs[key] = g.add_accessor(array,minmax=key=='POSITION')
    prim['indices'] = unsigned(faces.astype('<u2' if len(end)<65536 else '<u4').ravel(),'SCALAR',34963)
    print('Orc transition skin',len(end),'vertices',len(faces),'triangles')
    return points,end,faces


# //#GPT: round the lip continuously across UV seams, including the outer return behind the tooth.
def roll_lip(start, end, faces):
    first, inv = b.weld(start, tol=1e-8)
    p = end[first]*1000
    x,y,z = p.T.copy()
    a = abs(x)
    weight = (ramp(a,14,26)*(1-ramp(a,40,47))*ramp(z,61,83)
              *ramp(y,862,874)*(1-ramp(y,890,899)))
    local = faces[(weight[inv][faces]>0).any(1)]
    f = inv[local]
    for _ in range(5):
        smooth = b.smooth_on(p,f,p,iters=3,lam=.52)
        p += (weight[:,None]*(smooth-p))*.84
    x,y,z = p.T.copy()
    a = abs(x)
    p[:,1] -= weight*(5.25*bell(a,29,7)*bell(y,882,13)+1.6*bell(a,38,5))
    p[:,2] += weight*(2.25*bell(y,881+7*ramp(a,29,38),3.7)-3.45*ramp(a,20,34))
    smooth = b.smooth_on(p,f,p,iters=4,lam=.5)
    p += (weight[:,None]*(smooth-p))*.8
    adjusted = end+(p*.001-end[first])[inv]
    return prevent_folds(start,adjusted,local)


# //#GPT: use the new surface normals where the baked goblin relief would double the folds.
def normals(g, prim, points, end, faces):
    x,y,z = end.T*1000
    lip = (1-ramp(abs(x),37,47))*ramp(y,862,872)*(1-ramp(y,884,892))
    torso = (1-ramp(abs(x),97,121))*ramp(y,577,598)*(1-ramp(y,785,820))
    mask = (ramp(z,41,66)*np.maximum(lip,torso))[:,None]
    first, inv = b.weld(points, tol=1e-8)
    smooth = b.vnormals(end[first],inv[faces])[0]
    smooth = b.smooth_on(end[first],inv[faces],smooth,iters=3,lam=.45)
    smooth /= np.maximum(np.linalg.norm(smooth,axis=1,keepdims=True),1e-10)
    smooth = smooth[inv]
    original = g.acc(prim['attributes']['NORMAL'])
    delta = b.vnormals(end,faces)[0]-b.vnormals(points,faces)[0]
    return delta*(1-mask)+(smooth-original)*mask
