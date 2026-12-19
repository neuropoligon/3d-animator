"""Bake the #8 overpower scan onto the archer_wiry_1 giant endpoint.
Inputs: uncorrected 300 cm animated giant GLB, reference GLB, output JSON.
No external assets are needed at runtime. Both meshes face +Z in a Y-up T pose.
"""
import argparse
import base64
import json
import struct
from pathlib import Path

import numpy as np


def mesh(file):
    buf = file.read_bytes()
    size = struct.unpack_from('<I', buf, 12)[0]
    doc = json.loads(buf[20:20+size])
    prim = doc['meshes'][0]['primitives'][0]

    def array(i):
        acc = doc['accessors'][i]
        view = doc['bufferViews'][acc['bufferView']]
        assert 'byteStride' not in view and 'sparse' not in acc
        offset = 28+size+view.get('byteOffset', 0)+acc.get('byteOffset', 0)
        width = 3 if acc['type'] == 'VEC3' else 1
        dtype = {5126:'<f4', 5123:'<u2', 5125:'<u4'}[acc['componentType']]
        return np.frombuffer(buf, dtype, width*acc['count'], offset).reshape(-1, 3)

    pos = array(prim['attributes']['POSITION']).astype(float)
    pos[:, 1] -= pos[:, 1].min()
    pos /= np.ptp(pos[:, 1])
    return pos, array(prim['indices']), array(prim['attributes']['NORMAL'])


def smooth(v, a, b):
    t = np.clip((v-a)/(b-a), 0, 1)
    return t*t*(3-2*t)


def unit(x):
    return x/np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-10)


def dot(a, b):
    return np.einsum('ij,ij->i', a, b)


# //#GPT: sample the first outward-facing triangle of the same cross section.
# A separate axis for each leg avoids snapping the inner thigh to the other leg.
def sample(target, origin, ray, axis=1):
    pos, tri, normals = target
    a, b, c = pos[tri].transpose(1, 0, 2)
    lo = np.min(pos[tri, axis], axis=1)
    hi = np.max(pos[tri, axis], axis=1)
    u, v = b-a, c-a
    out = np.zeros_like(ray)
    normal = np.zeros_like(ray)
    slices = {}
    for i, (o, r) in enumerate(zip(origin, ray)):
        band = int(np.floor(o[axis]*200))
        if band not in slices:
            slices[band] = np.where((lo <= (band+1)/200) & (hi >= band/200))[0]
        ids = slices[band]
        h = np.cross(r, v[ids])
        det = dot(u[ids], h)
        s = o-a[ids]
        k = np.cross(s, u[ids])
        det[np.abs(det)<1e-14] = np.nan
        f, g, t = dot(s, h)/det, (k*r).sum(1)/det, dot(v[ids], k)/det
        hit = np.where((f>=-1e-6) & (g>=-1e-6) & (f+g<=1.000001) & (t>0))[0]
        if not len(hit):
            continue
        j = hit[np.argmin(t[hit])]
        out[i] = o+t[j]*r
        normal[i] = np.array([1-f[j]-g[j], f[j], g[j]]) @ normals[tri[ids[j]]]
    return out, unit(normal)


# //#GPT: match the chest and abdomen around the midline, and register leg
# sections relative to the knee rather than stretching the existing skeleton.
def fit(source, reference):
    p, faces, normals = source
    x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
    sign = np.sign(p[:, 0])
    torso = smooth(y, .564, .62)*(1-smooth(y, .798, .845))
    torso *= 1-smooth(x, .085, .133)*smooth(y, .70, .754)
    leg = smooth(y, .12, .195)*(1-smooth(y, .469, .525))
    leg *= smooth(x, .006, .038)
    leg *= 1-smooth(-z, .045, .078)*smooth(y,.445,.49)*(1-smooth(x,.035,.075))
    # Blend higher on the back than the front. A single short falloff leaves
    # a ridge at the upper edge of the shoulder blades.
    rear = (1-smooth(z, -.058, -.012))*(1-smooth(x, .075, .13))
    torso = np.maximum(torso, rear*smooth(y,.72,.786)*(1-smooth(y,.85,.904)))
    # Keep the pilot belly button and avoid creating a second cavity.
    torso *= 1-.86*(1-smooth(np.hypot(x,y-.644),.008,.023))*smooth(z,.01,.045)
    w = torso+leg
    ids = np.where(w>0)[0]
    levels = [.12,.20,.25,.30,.34,.38,.43,.48,.53]
    def axis(xs, zs):
        return np.column_stack((sign*np.interp(y, levels, xs), y, np.interp(y, levels, zs)))
    start = axis([.134,.127,.121,.11,.094,.084,.084,.08,.08],
                 [-.044,-.05,-.052,-.04,-.019,-.012,-.011,-.01,-.01])
    goal = axis([.13,.12,.116,.11,.099,.09,.084,.08,.08],
                [-.038,-.039,-.038,-.026,-.008,-.008,-.009,-.01,-.01])
    start[torso>0, 0] = goal[torso>0, 0] = 0
    start[torso>0, 2] = goal[torso>0, 2] = -.016
    ray = unit(p[ids]-start[ids])
    hit, ns = sample(reference, goal[ids], ray)
    # Reject rays reaching a neighbouring limb, clothing, or the inside of a fold.
    valid = (dot(ns, ray)>.10) & (np.linalg.norm(hit-p[ids], axis=1)<.054)
    w[ids[~valid]] = 0
    delta = np.zeros_like(p)
    delta[ids] = hit-p[ids]
    # Bring the shoulder blades in and continue the curve down to the lumbar spine.
    back = (1-smooth(z, -.065, -.011))*torso
    delta[:,2] += back*.009*np.exp(-((y-.797)/.061)**2)
    # Round off the top of the scapulae, preserve a shallow spinal groove.
    arc = np.interp(y, [.69,.75,.80,.818,.84,.86,.88,.90],
                    [-.104,-.116,-.118,-.116,-.11,-.098,-.084,-.062])
    arc += .009*(x/.075)**2 + .003*np.exp(-(x/.017)**2)
    mix = rear*smooth(y,.774,.833)*(1-smooth(y,.86,.893))*smooth(-z,.065,.096)
    delta[:,2] += mix*(arc-z-delta[:,2])
    delta[:,2] += torso*smooth(z,.008,.04)*.005
    delta *= w[:,None]
    # Use arm cross sections for the deltoid. Torso rays cannot see the front
    # cap distinctly where the shoulder and pectoral meet.
    cap = smooth(x,.079,.12)*(1-smooth(x,.181,.227))*smooth(y,.772,.802)
    cap *= 1-smooth(y,.886,.91)
    ix = np.where(cap>0)[0]
    arm = p[ix].copy()
    arm[:,1] = .803
    arm[:,2] = -.035
    direction = unit(p[ix]-arm)
    shoulder, sn = sample(reference,arm,direction,axis=0)
    keep = (dot(sn,direction)>.14) & (np.linalg.norm(shoulder-p[ix],axis=1)<.043)
    ix, shoulder, sn = ix[keep], shoulder[keep], sn[keep]
    raised = smooth(z[ix],-.035,.013)*np.exp(-((x[ix]-.129)/.038)**2-((y[ix]-.816)/.031)**2)
    shoulder[:,2] += .010*raised
    # Match the lighting of the added anterior volume to its new curvature.
    sn[:,0] += sign[ix]*.36*raised*(x[ix]-.129)/.038
    sn[:,1] += .43*raised*(y[ix]-.816)/.031
    sn = unit(sn)
    # Blend into a round lateral dome, not a local peak above the upper arm.
    dome = .87-5.3*(x[ix]-.132)**2-9*(z[ix]+.041)**2
    top = smooth(y[ix],.83,.861)*(1-smooth(x[ix],.181,.203))
    shoulder[:,1] += .54*top*(dome-shoulder[:,1])
    delta[ix] += cap[ix,None]*(shoulder-p[ix]-delta[ix])
    w[ix] += cap[ix]*(1-w[ix])
    # Reinforce shallow separations that otherwise fall between the pilot rings.
    # Work in the front plane and derive the normal change from the same field.
    def definition(u,v):
        anterior = smooth(z,-.012,.018)*np.exp(-((u-.131)/.047)**2)
        seam = v-(.793+.31*(.14-u))
        shoulder_line = -.0065*anterior*np.exp(-(seam/.011)**2)
        thigh = smooth(z,.009,.05)*np.exp(-((v-.445)/.052)**2)
        ridge = u-(.084+.63*(.455-v))
        quad = thigh*(.004*np.exp(-((ridge+.029)/.023)**2)
                      -.0065*np.exp(-(ridge/.010)**2))
        centre = smooth(z,.024,.052)*np.exp(-((v-.705)/.08)**4)
        return shoulder_line+quad-.0038*centre*np.exp(-(u/.007)**2)
    extra = definition(x,y)
    delta[:,2] += w*extra
    # Share one displacement across any duplicated positions on UV seams.
    _, rev = np.unique(np.round(p, 5), axis=0, return_inverse=True)
    rev = rev.reshape(-1)
    links = rev[faces]
    i, j = np.unique(np.concatenate([links[:,[k,(k+1)%3]] for k in range(3)]),axis=0).T
    n = np.bincount(rev)
    def average(data, ix, count):
        return np.array([np.bincount(ix,c, minlength=len(count)) for c in data.T]).T / count[:,None]
    shift = average(delta, rev, n)
    mask = average(w[:,None], rev, n)
    for alpha in [.40,.26]:
        mean = average(shift[j], i, np.maximum(1,np.bincount(i,minlength=len(n))))
        shift += alpha*mask*(mean-shift)
    # Relax only problematic rings. Preserve the navel and narrow seams where
    # a radial projection alone can turn small triangles inside out.
    def cross(points):
        a,b,c = points[faces].transpose(1,0,2)
        return np.cross(b-a,c-a)
    original = cross(p)
    area = dot(original,original)
    for _ in range(32):
        actual = cross(p+shift[rev])
        bad = (dot(actual,original)<.23*area) & (area>1e-20)
        if not bad.any():
            break
        zone = np.zeros(len(n))
        zone[links[bad]] = 1
        for ring in [.65,.32]:
            np.maximum.at(zone,i,ring*zone[j])
        mean = average(shift[j],i,np.maximum(1,np.bincount(i,minlength=len(n))))
        shift += zone[:,None]*.64*(mean-shift)
    delta = shift[rev]
    # These open boundary pairs coincide on the registered evolved rig. Close
    # their gap at the giant endpoint without adding triangles or changing UVs.
    for a,b in [(4352,4357),(1958,1960),(13435,13436),(14863,14865),
                (15409,15411),(2496,15630),(25481,25482),(4884,25860),(25949,25951)]:
        assert np.linalg.norm(p[a]-p[b]) < .016
        centre = (p[a]+delta[a]+p[b]+delta[b])*.5
        for key in [a,b]:
            delta[rev==rev[key]] = centre-p[key]
    # A sampled normal retains the muscle grooves lost between sparse pilot rings.
    shade = normals.copy()
    shade[ids] = ns
    shade[ix] += (sn-shade[ix])*np.minimum(1,cap[ix,None]/w[ix,None])
    # Recover the sampled local contrast after interpolating across the lower
    # resolution mesh. Keep broad changes of curvature and seams continuous.
    broad = average(shade,rev,n)
    for _ in range(6):
        broad += .55*(average(broad[j],i,np.maximum(1,np.bincount(i,minlength=len(n))))-broad)
    shade += (.44+.22*leg[:,None])*(shade-unit(broad[rev]))
    shade[:,0] -= sign*shade[:,2]*(definition(x+.001,y)-definition(x-.001,y))/.002
    shade[:,1] -= shade[:,2]*(definition(x,y+.001)-definition(x,y-.001))/.002
    # Retain oblique and quadriceps detail when downsampling the dense sculpt.
    blend = .97*w[:,None]
    # Store magnitude as blend strength. Each renderer supplies its own
    # uncorrected normal after combining the height and physique channels.
    return delta, unit(shade)*blend


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ['baseline','reference','output']:
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    source = mesh(args.baseline)
    delta, shading = fit(source,mesh(args.reference))
    # Fail the bake if any substantial triangle reverses on the way to 100%.
    def cross(points):
        a,b,c = points[source[1]].transpose(1,0,2)
        return np.cross(b-a,c-a)
    original = cross(source[0])
    for t in [.25,.5,.75,1.]:
        assert np.min(dot(original,cross(source[0]+delta*t)))>=-1e-18
    assert len(delta)==28270 and np.isfinite(delta).all() and np.isfinite(shading).all()
    ids = np.where((np.linalg.norm(delta,axis=1)>1e-5)|(np.linalg.norm(shading,axis=1)>.001))[0]
    data = np.column_stack([ids, np.rint(delta[ids]*500000), np.rint(shading[ids]*16000)])
    assert np.abs(data).max()<32768
    raw = data.astype('<i2').tobytes()
    args.output.write_text(json.dumps({'count':len(delta),'samples':base64.b64encode(raw).decode()})+'\n', encoding='utf-8')
    print(len(ids), 'sampled vertices', len(raw), 'bytes')


if __name__ == '__main__':
    main()
