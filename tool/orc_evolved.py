"""Bake the evolution endpoint and add editable relative physique targets."""
import argparse
from pathlib import Path
import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates
import body_morph as b
import orc_hands
import orc_skin
import orc_support
import orc_muscle
from orc_body import ramp, shape
from orc_torso import front_surface
from orc_proportions import adjust, fit_lean_reference, fit_wrist, full_contour

NAMES = ('lean', 'full', 'muscle')


def unit(n):
    return n/np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


# //#GPT: suppress the carved chest and abdominal grooves as the body loses muscle or gains fat.
def soften(v, f, d):
    x,y,z = v.T*1000
    a = abs(x)
    width = 54+50*ramp(y,685,753)
    mask = ramp(z,48,76)*ramp(y,608,633)*(1-ramp(y,776,818))*(1-ramp(a,width-13,width+12))
    ids = mask>0
    front = front_surface(v, f)
    softened = gaussian_filter(front, 16)
    target = map_coordinates(softened,[y[ids]-520,x[ids]+150],order=1)
    strength = 1.21
    d[ids,2] += strength*mask[ids]*(target-z[ids])*.001


# //#GPT: require positive projected area for both slider axes over the entire unit square.
def unsafe(v, f, first, second):
    def edges(p):
        a,b0,c = p[f].transpose(1,0,2)
        return b0-a,c-a
    a,c = edges(v)
    u,w = edges(first)
    r,s = edges(second)
    n = np.cross(a,c)
    def dot(p):
        return np.einsum('ij,ij->i',p,n)
    base = dot(n)
    dx = dot(np.cross(u,c)+np.cross(a,w))
    dy = dot(np.cross(r,c)+np.cross(a,s))
    xy = dot(np.cross(u,s)+np.cross(r,w))
    xx,yy = dot(np.cross(u,w)),dot(np.cross(r,s))
    worst = np.minimum.reduce([base+.5*i*dx+.5*j*dy+.25*i*j*xy+(i==2)*xx+(j==2)*yy
                               for i in range(3) for j in range(3)])
    return worst<.02*base


# //#GPT: start with the baked body and apply the two reference contours in world space.
def targets(glb, positions, faces):
    first, inv = b.weld(positions,tol=1e-8)
    v = positions[first].astype(float)
    f = inv[faces]
    f = f[np.linalg.norm(b.vnormals(v,f)[1],axis=1)>1e-9]
    scale = .8225098
    local = v*scale+[0,.00198359,0]
    ds = [shape(local,name)/scale for name in NAMES]
    # Keep the delt connected to the clavicle when mass and strength are both high.
    a,y,_ = local.T
    shoulder = ramp(abs(a),.067,.13)*(1-ramp(abs(a),.14,.21))*ramp(y,.535,.62)
    for d in ds[1:]:
        d[:,1] *= 1-.62*shoulder
        d[:,0] *= 1-.28*shoulder
        d *= (1-.18*(1-ramp(y,.33,.46)))[:,None]
    soften(v,f,ds[1])
    ds[0] = adjust(v,ds[0],False)
    ds[1] = adjust(v,ds[1],True)
    ds[2] = orc_muscle.sculpt(v,ds[2],ds[1],f)
    orc_support.upper_back(v,ds[0],ds[2])
    # Fade out the broad arm deformation before fitting the wrist around its own axis.
    for delta in ds:
        delta *= (1-ramp(abs(v[:,0]),.376,.423))[:,None]
    # Each build shades only its own extensions beyond the original shared region.
    shared = np.any(np.stack(ds)!=0,axis=(0,2))
    fit_lean_reference(v,ds[0])
    full_contour(v,ds[1])
    fit_wrist(v,ds[1],heavy=True)
    fit_wrist(v,ds[2],heavy=False)
    active = np.any(np.stack(ds)!=0,axis=(0,2))
    check = f[active[f].any(1)]
    bad = unsafe(v,check,ds[0],ds[2]) | unsafe(v,check,ds[1],ds[2])
    if bad.any():
        raise ValueError(f'{bad.sum()} unsafe orc triangles near {v[check[bad]].mean(1)[:2]}')
    normal = b.vnormals(v,f)[0]
    result = []
    for name,d in zip(NAMES,ds):
        n = b.vnormals(v+d,f)[0]
        if name != 'muscle':
            weight = ramp(np.linalg.norm(d,axis=1),0,.013)[:,None]
            heavy = name == 'full'
            smooth = unit(b.smooth_on(v,f,n,iters=8 if heavy else 4))
            n = unit(n+(smooth-n)*weight*(.76 if heavy else .45))
        dn = n-normal
        if name == 'muscle':
            # Match the base skin's smoothing at the new chest and abdominal contours.
            x,y,z = v.T
            front = ramp(z,.018,.065)*(1-ramp(abs(x),.102,.152))
            front *= ramp(y,.58,.625)*(1-ramp(y,.78,.825))
            filtered = b.smooth_on(v,f,dn,iters=3,lam=.45)
            dn += (filtered-dn)*front[:,None]
        dn[~shared & ~np.any(d!=0,axis=1)] = 0
        result.append({'POSITION':glb.add_accessor(d[inv],minmax=True),
                       'NORMAL':glb.add_accessor(dn[inv])})
        print(name, 'max displacement',round(np.linalg.norm(d,axis=1).max(),4))
    return result


# //#GPT: retain only the used mesh, skin and texture data after dropping the transition clip.
def compact(glb):
    j = glb.j
    old_accessors, old_views, data = j['accessors'], j['bufferViews'], glb.bin
    j['accessors'],j['bufferViews'],glb.bin = [],[],bytearray()
    views, accs = {},{}
    def view(obj):
        key = obj['bufferView']
        if key not in views:
            src = old_views[key]
            start = src.get('byteOffset',0)
            end = start+src['byteLength']
            idx = glb.add_buffer_view(np.frombuffer(data[start:end],dtype=np.uint8),src.get('target'))
            if 'byteStride' in src:
                j['bufferViews'][idx]['byteStride'] = src['byteStride']
            views[key] = idx
        obj['bufferView'] = views[key]
    def remap(obj, field):
        key = obj[field]
        if key not in accs:
            a = old_accessors[key]
            if 'bufferView' in a:
                view(a)
            if 'sparse' in a:
                view(a['sparse']['indices'])
                view(a['sparse']['values'])
            accs[key] = len(j['accessors'])
            j['accessors'].append(a)
        obj[field] = accs[key]
    for mesh in j['meshes']:
        for p in mesh['primitives']:
            remap(p,'indices')
            for group in [p['attributes'], *p.get('targets',[])]:
                for key in group:
                    remap(group,key)
    for skin in j['skins']:
        remap(skin,'inverseBindMatrices')
    for image in j['images']:
        view(image)


# //#GPT: follow the narrowing cheek with the back teeth and gums. Keep the exposed tusks fixed.
def dental_target(glb, mesh, pi, p, faces):
    name = mesh['name']
    shift = np.zeros_like(p)
    dn = np.zeros_like(p)
    if pi == 0:
        def inward(points):
            x, _, z = points.T
            return -.0056*np.sign(x)*ramp(abs(x),.010,.023)*(1-ramp(z,.054,.080))

        if name.startswith('Teeth_'):
            # One translation per connected tooth preserves crown shape and normals.
            first, inv = b.weld(p)
            a, c, d = inv[faces].T
            graph = b.sp.csr_matrix((np.ones(2*len(a)), (np.r_[a,c], np.r_[c,d])),
                                    shape=(len(first),len(first)))
            count, labels = b.connected_components(graph,directed=False)
            centers = np.array([p[first[labels==i]].mean(0) for i in range(count)])
            shift[:,0] = inward(centers)[labels[inv]]
        else:
            shift[:,0] = inward(p)
            dn = b.vnormals(p+shift,faces)[0]-b.vnormals(p,faces)[0]
    mesh['extras']['targetNames'] = ['lean']
    mesh['weights'] = [0.]
    return [{'POSITION':glb.add_accessor(shift,minmax=True),'NORMAL':glb.add_accessor(dn)}]


# //#GPT: bake all primitives, including eyelids, oral cavity and tusks, before replacing the targets.
def build(source, destination):
    glb = b.GLB(source)
    j = glb.j
    if j['meshes'][0].get('extras',{}).get('targetNames') != ['evolution']:
        raise ValueError('Expected evolution.glb')
    j.pop('animations',None)
    for node in j['nodes']:
        node.pop('weights',None)
    for mi,mesh in enumerate(j['meshes']):
        mesh.pop('weights',None)
        mesh['extras'].pop('targetNames',None)
        for pi,prim in enumerate(mesh['primitives']):
            data = glb.prim(mi,pi)
            delta, = data['targets']
            p = data['POSITION']+delta['POSITION']
            n = unit(data['NORMAL']+delta['NORMAL'])
            prim['attributes'].update(POSITION=glb.add_accessor(p,minmax=True), NORMAL=glb.add_accessor(n))
            prim.pop('targets')
            if mi == 0:
                if pi == 0:
                    prim['targets'] = targets(glb,p,data['indices'])
                else:
                    zero = glb.add_accessor(np.zeros_like(p),minmax=True)
                    prim['targets'] = [{'POSITION':zero,'NORMAL':zero} for _ in NAMES]
            elif mesh.get('name') in ('Gum_Lower','Gum_Upper','Teeth_Lower','Teeth_Upper'):
                prim['targets'] = dental_target(glb,mesh,pi,p,data['indices'])
    body = j['meshes'][0]
    body['weights'] = [0.]*len(NAMES)
    body['extras']['targetNames'] = list(NAMES)
    orc_hands.bind(glb)
    destination = Path(destination)
    orc_skin.align_legs(glb)
    orc_skin.skin_weights(glb)
    compact(glb)
    tmp = destination.with_suffix('.tmp')
    glb.save(tmp)
    tmp.replace(destination)
    print(destination)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('clip',type=Path)
    args = parser.parse_args()
    build(args.clip,args.clip.with_name('evolved.glb'))
