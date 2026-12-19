"""Fit one T-pose to a second skin and export a single animated transition."""
import argparse
from pathlib import Path
import numpy as np
from scipy.interpolate import RBFInterpolator
from scipy.spatial import cKDTree
from scipy.ndimage import gaussian_filter, map_coordinates
import body_morph as b
import glb_fix
import orc_face
import orc_detail
import orc_evolved
import orc_hands
import orc_support
import orc_torso


# //#GPT: match anatomical landmarks by bone name, irrespective of skin order.
def read(g):
    i = b.body_of(g)
    q = g.prim(i, 0)
    w = next(g.node_world()[0][j] for j, node in enumerate(g.j['nodes']) if node.get('mesh') == i)
    names, joints, _, _ = b.skin_joints(g)
    def world(v):
        return v @ w[:3, :3].T + w[:3, 3]
    v = world(q['POSITION'])
    low = np.array([0., v[:, 1].min(), 0.])
    height = np.ptp(v[:, 1])
    bones = {n.split(':')[-1]: (pt-low)/height for n, pt in zip(names, world(joints))}
    return (v-low)/height, q['indices'], bones, w, low, height


# //#GPT: area-weighted skin samples avoid overfitting densely tessellated faces.
def samples(v, f):
    rng = np.random.default_rng(42)
    normal = b.vnormals(v, f)[1]
    area = np.linalg.norm(normal, axis=1)
    ids = rng.choice(len(f), 34000, p=area/area.sum())
    points = np.einsum('ij,ijk->ik', rng.dirichlet([1]*3, len(ids)), v[f[ids]])
    return points, normal[ids]/area[ids,None]


# //#GPT: spread bidirectional skin matches over one volume so eyes, teeth and seams follow.
def step(v, f, target, radius, all_points, normal_weight=.028):
    a, na = samples(v, f)
    c, nc = target
    x, y = np.c_[a, na*normal_weight], np.c_[c, nc*normal_weight]
    i = cKDTree(x).query(y)[1]
    j = cKDTree(y).query(x)[1]
    p = np.vstack([a, a[i]])
    d = np.vstack([c[j]-a, c-a[i]])
    d *= np.minimum(1, .035/np.maximum(1e-8, np.linalg.norm(d, axis=1)))[:, None]
    origin = p.min(0) - 3*radius
    pitch = radius*.62
    grid = np.rint((p-origin)/pitch).astype(int).T
    shape = grid.max(1)+6
    idx = np.ravel_multi_index(grid, shape)
    def blur(w):
        data = np.bincount(idx, weights=w, minlength=int(shape.prod())).reshape(shape)
        return gaussian_filter(data, radius/pitch)
    mass = blur(np.ones(len(p)))
    delta = np.stack([map_coordinates(blur(w)/(mass+.002), ((all_points-origin)/pitch).T,
                                      order=3) for w in d.T], axis=1)
    return delta


# //#GPT: refine the face separately, excluding the two protruding tusk zones.
def refine_face(current, f, t, tf):
    def region(v, faces):
        x,y,z = v[faces].mean(1).T
        tusks = (abs(x) > .018) & (abs(x) < .043) & (y < .909) & (z > .076)
        return faces[(abs(x)<.098) & (y>.839) & (z>-.034) & ~tusks]
    src = region(current, f)
    target = samples(t, region(t, tf))
    tree = cKDTree(target[0])
    def distance():
        return tree.query(samples(current,src)[0])[0].mean()*100
    before = distance()
    x,y,z = current.T.copy()
    mask = (y>.822) & (abs(x)<.12) & (z>-.05)
    # Keep eyeballs and the eyelid rims together, taper into the neck.
    eye = np.exp(-((abs(x)-.024)/.019)**4-((y-.927)/.017)**4)
    # Anchor the nasal tip above the lip, before closest-point matching.
    nose = np.exp(-(x/.014)**2-((y-.904)/.015)**2-((z-.103)/.020)**2)
    current[:,1] += .007*nose
    current[:,2] -= .004*nose
    falloff = np.clip((y-.841)/.029,0,1)*np.clip((z+.025)/.045,0,1)*(1-.96*eye)
    for radius in [.013,.010,.008,.006,.005,.004]:
        shift = step(current,src,target,radius,current[mask],.006)
        current[mask] += shift*falloff[mask,None]*.55
    print('face samples',len(target[0]),'distance % height',before,distance())


# //#GPT: keep the fitted orc features on the matching pilot pair only.
def fit(src, dst, out):
    g = b.GLB(src)
    v, f, bones, w, low, height = read(g)
    donor = b.GLB(dst)
    t, tf, other, *_ = read(donor)
    orc = (len(v) == 28270 and len(t) == 11845 and
           any(node.get('name') == 'tripo_node_640ff2c2-82e8-4c86-91c0-4475c990bb08'
               for node in donor.j['nodes']))
    keys = sorted(k for k in bones.keys() & other.keys()
                  if k.endswith(('Hips','Arm','Hand','Leg','Foot','Head','Neck','Spine2','ToeBase')))
    if len(keys) < 14:
        raise ValueError('Need matching humanoid T-pose landmarks')
    src_pts, dst_pts = [np.array([a[k] for k in keys]) for a in (bones, other)]
    src_pts = np.vstack([src_pts, [0,1,0],[0,0,0]])
    dst_pts = np.vstack([dst_pts, [0,1,0],[0,0,0]])
    warp = RBFInterpolator(src_pts, dst_pts-src_pts, smoothing=.0005)
    chunks = []
    for mi, mesh in enumerate(g.j['meshes']):
        for pi, prim in enumerate(mesh['primitives']):
            data = g.prim(mi, pi)
            pts = (data['POSITION'] @ w[:3,:3].T+w[:3,3]-low)/height
            chunks.append((prim, pts, data['indices']))
    if b.body_of(g) != 0:
        raise ValueError('Source requires body first')
    start = np.vstack([p for _,p,_ in chunks])
    current = start + warp(start)
    target = samples(t, tf)
    valid = f[np.linalg.norm(b.vnormals(v, f)[1], axis=1) > 1e-9]
    def error(cur):
        pts = samples(cur[:len(v)], f)[0]
        return np.mean(cKDTree(target[0]).query(pts)[0])*100
    print('landmarks',len(keys),'initial distance % height',error(start))
    for radius in [.055,.043,.033,.026,.022,.018,.016,.014]:
        delta = step(current[:len(v)], f, target, radius, current)
        gain = .88
        while gain > .02:
            trial = current+gain*delta
            if b.flipped(v, trial[:len(v)]-v, valid).sum() < 150:
                break
            gain *= .6
        if gain > .02:
            current = trial
        print(radius, round(gain,3), round(error(current),3))
    if orc:
        orc_hands.fit(start, current)
    refine_face(current, f, t, tf)
    # Move each inserted eye with its socket, keeping the sphere and lid rim rigid.
    for prim, pts, _ in chunks:
        if not any(prim is item for mesh in g.j['meshes'] if mesh.get('name') in ('Eye_L','Eye_R')
                   for item in mesh['primitives']):
            continue
        center = (pts.min(0)+pts.max(0))/2
        dist = np.linalg.norm(start-center, axis=1)
        translation = (current-start)[dist<.009].mean(0)
        blend = np.clip((.034-dist)/.024,0,1)
        current += (start+translation-current)*(blend*blend*(3-2*blend))[:,None]
    offset = 0
    for prim, pts, faces in chunks:
        end = current[offset:offset+len(pts)]
        offset += len(pts)
        # Reuse the fitted eyelid arcs on the pilot to narrow the gaze.
        keys = g.j['meshes'][0]['extras']['targetNames']
        if len(prim.get('targets', [])) == len(keys):
            for name, target in zip(keys, prim['targets']):
                if name.startswith('eyeBlink'):
                    weight = .78 if name.endswith('_arc') else .27
                    end += weight*g.acc(target['POSITION'])/height
                elif orc and name.startswith('eyeSquint'):
                    end += .44*g.acc(target['POSITION'])/height
        if orc and any(prim is g.j['meshes'][0]['primitives'][i] for i in (0,3,4)):
            end = orc_face.fitted_endpoint(pts, end, faces)
        if orc and prim is g.j['meshes'][0]['primitives'][0]:
            pts, end, faces = orc_detail.refine(g, prim, pts, end, faces)
            end = orc_detail.roll_lip(pts, end, faces)
            end = orc_torso.fit(pts, end, faces, t, tf)
            seams = orc_support.close_slits(pts,end,faces)
            dn = orc_detail.normals(g, prim, pts, end, faces)
            rest_normals = g.acc(prim['attributes']['NORMAL'])
            for ids in seams:
                shared = (rest_normals[ids]+dn[ids]).mean(0)
                dn[ids] = shared/np.linalg.norm(shared)-rest_normals[ids]
        else:
            dn = b.vnormals(end, faces)[0]-b.vnormals(pts, faces)[0]
        prim['targets'] = [{'POSITION': g.add_accessor((end-pts) @ w[:3,:3]*height, minmax=True),
                            'NORMAL': g.add_accessor(dn @ w[:3,:3])}]
    for mesh in g.j['meshes']:
        mesh.setdefault('extras', {})['targetNames'] = ['evolution']
        mesh['weights'] = [0.]
    if orc:
        orc_face.add_tusks(g)
    times = np.linspace(0, 1, 49)[:,None]
    stamps = g.add_accessor(times*2, minmax=True)
    values = g.add_accessor(times**2*(3-2*times))
    for index in (stamps, values):
        g.j['bufferViews'][g.j['accessors'][index]['bufferView']].pop('target',None)
    channels = [{'sampler':0, 'target':{'node':i,'path':'weights'}}
                for i,node in enumerate(g.j['nodes']) if 'mesh' in node]
    g.j['animations'] = [{'name':'Evolution','channels':channels,
                          'samplers':[{'input':stamps,'output':values,'interpolation':'LINEAR'}]}]
    g.save(out)
    if orc:
        # The base skin's unwelded slits (3-15 mm on the wrists, the fingers, the neck, the waist) get faces of their
        # own, both ways: shut at rest, they opened as black cracks under the proportions and the builds. The mouth's
        # corners and the tusks' sockets (the front of the face) stay open. The endpoint below inherits the faces.
        def skin(mesh, prim, points):
            x, y, z = points.mean(0)
            return mesh == 0 and prim == 0 and not (y > .86 and z > .02 and abs(x) < .05)
        glb_fix.fill_holes(out, where=skin, two_sided=True)
    # //#GPT: publish the matching editable base whenever the editor clip is rebuilt.
    if orc and Path(out).name == 'evolution.glb':
        orc_evolved.build(out,Path(out).with_name('evolved.glb'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('source','target','output'):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    fit(args.source, args.target, args.output)
