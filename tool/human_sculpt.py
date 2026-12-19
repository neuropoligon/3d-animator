"""Anatomy refinements for the adult male HM08 profile, in MakeHuman decimetres."""
import numpy as np
from scipy.sparse import csr_matrix, diags, eye, vstack
from orc_body import bell, ramp


# //#GPT: one common subdivision stencil preserves UV seams, rig and vertex correspondence.
def refine(points,uv,faces,rig):
    def split(q,n,smooth):
        pairs = np.stack([q,np.roll(q,-1,axis=1)],axis=2)
        edges,idx = np.unique(np.sort(pairs.reshape(-1,2),axis=1),axis=0,return_inverse=True)
        idx = idx.reshape(q.shape)
        def averages(indices):
            rows = np.repeat(np.arange(len(indices)),indices.shape[1])
            return csr_matrix((np.full(len(rows),1/indices.shape[1]),(rows,indices.ravel())),shape=(len(indices),n))
        def inverse(m):
            return diags(1/np.maximum(np.asarray(m.sum(0)).ravel(),1.e-10))@m.T
        corners = eye(n,format='csr')
        mids,centres = averages(edges),averages(q)
        if smooth:
            degree = np.bincount(q.ravel(),minlength=n)
            corners += diags(1/np.maximum(degree,1))@(inverse(centres)@centres+2*inverse(mids)@mids-3*corners)
            mids = .5*(mids+inverse(averages_of_edges(idx,len(edges)))@centres)
        mat = vstack([corners,mids,centres],format='csr')
        center = np.broadcast_to(np.arange(len(q))[:,None]+n+len(edges),q.shape)
        quads = np.stack([q,idx+n,center,np.roll(idx,1,axis=1)+n],axis=-1).reshape(-1,4)
        return mat,quads[:,[0,1,2,0,2,3]].reshape(-1,3)
    def averages_of_edges(index,count):
        return csr_matrix((np.ones(index.size),(np.repeat(np.arange(len(index)),4),index.ravel())),shape=(len(index),count))
    q = np.concatenate([faces[::2],faces[1::2,2:]],axis=1)
    n = q[:,:,0].max()+1
    mat,tri = split(q[:,:,0],n,True)
    tex,ti = split(q[:,:,1],len(uv),False)
    p = np.stack([mat@item[:n] for item in points])
    joints,weights = rig
    w = csr_matrix((weights[:n].ravel(),(np.repeat(np.arange(n),4),joints[:n].ravel())),shape=(n,int(joints.max())+1))
    w = (mat@w).toarray()
    ids = np.argpartition(-w,3,axis=1)[:,:4]
    reduced = np.take_along_axis(w,ids,axis=1)
    return p,tex@uv,np.stack([tri,ti],axis=-1),(ids,reduced/reduced.sum(1,keepdims=True))


# //#GPT: keep the ribcage continuous with the pelvis and protect the medial thigh at high mass.
def sculpt(p):
    x,y,z = p[0].T*10
    a = abs(x)
    front = ramp(z,.24,1.12)*(1-ramp(a,1.30,1.81))
    pelvis = 1-ramp(a,1.85,2.55)
    hip = bell(y,9.78,.53)*ramp(a,.67,1.49)*pelvis
    p[1,:,0] -= np.sign(x)*.016*hip
    p[1,:,0] += .011*x*bell(y,10.43,.60)*pelvis
    p[1,:,2] -= .015*front*bell(y,11.76,.72)
    # Three broad paired rectus pads, obliques and shallow sternal separation.
    pads = sum(bell(y,h,.236) for h in (11.03,11.56,12.05))
    relief = .113*bell(a,.32,.28)*pads-.039*bell(a,0,.086)*bell(y,11.6,1.1)
    relief += .065*bell(a,.99,.22)*bell(y,11.8,.93)
    relief -= .048*bell(a,0,.135)*bell(y,12.98,.59)
    for i,level in [(2,.70),(3,1.),(6,.57)]:
        p[i,:,2] += .1*level*front*relief
    for i in (4,5):
        belly = bell(y,10.86,1.03)*front
        p[i,:,2] += (.032 if i==4 else .049)*belly
        p[i,:,1] -= .022*belly
    for q in p[1:]:
        # Lock finger lengths and preserve a gradual transition through the wrist.
        q += (p[0]-q)*ramp(a,4.0,4.95)[:,None]
        gap = np.sign(x)*q[:,0]
        safe = .019*np.tanh(a/.25)
        q[:,0] += np.sign(x)*np.maximum(0,safe-gap)*(1-ramp(y,8.0,8.54))
    return p


# //#GPT: require positive projected area for every convex mixture of the body shapes.
def validate(p,faces):
    f = faces[:,:,0]
    def cross(a,b):
        return np.cross(a[:,0],b[:,1])
    edges = p[:,f[:,1:]]-p[:,f[:,:1]]
    normal = cross(edges[0],edges[0])
    limit = .02*np.sum(normal*normal,axis=1)
    for step in range(32):
        bad = np.zeros(len(f),bool)
        for i,e in enumerate(edges):
            for other in edges[:i+1]:
                dot = np.einsum('ij,ij->i',normal,cross(e,other)+cross(other,e))
                bad |= (dot<2*limit)
        if not bad.any():
            print('Checked all body blend pairs, smoothing passes',step)
            return
        ids = np.unique(f[bad])
        if step==0:
            pairs = np.vstack([f[:,[0,1]],f[:,[1,2]],f[:,[2,0]]])
            adj = csr_matrix((np.ones(len(pairs)),pairs.T),shape=(p.shape[1],)*2)
            adj = diags(1/np.maximum(np.asarray(adj.sum(1)).ravel(),1))@adj
        for target in p[1:]:
            delta = target-p[0]
            target[ids] += .75*(adj[ids]@delta-delta[ids])
        touches = np.isin(f,ids).any(1)
        edges[:,touches] = p[:,f[touches,1:]]-p[:,f[touches,:1]]
    raise ValueError(f'Unsafe blend near {p[0,ids[:3]]}')
