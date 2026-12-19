"""Final facial landmarks of the archer_wiry_1 -> orc.glb evolution."""
import numpy as np
import body_morph as b


def ramp(v, low, high):
    q = np.clip((v-low)/(high-low), 0, 1)
    return q*q*(3-2*q)


def bell(v, middle, radius):
    return np.exp(-((v-middle)/radius)**2)


# //#GPT: reshape the endpoint only, in thousandths of the pilot's standing height.
def sculpt(points):
    p = points*1000
    x, y, z = p.T.copy()
    a = abs(x)
    front = ramp(z, 69, 88)
    # Rotate the overhanging underside into view and pinch the central bulb.
    region = bell(y, 916, 11)*(1-ramp(a, 16, 29))*front
    tip = ramp(z, 88, 98)
    p[:, 0] -= x*(.38+.10*tip)*region
    p[:, 1] += (3.45*tip + 3.65*bell(a, 14, 7))*region
    # Open the nostril vaults towards the viewer under the raised alar rims.
    wing = bell(a, 11, 8)*bell(y, 915, 8)
    p[:, 1] += .47*(z-92)*wing*ramp(z, 74, 84)
    p[:, 2] += (1.4*bell(a, 16, 5)-1.2*bell(a, 9, 4))*region
    p[:, 2] -= (2.1*tip+1.6*bell(a, 14, 6))*region
    # Lift the outer arc of the ala around each opening, rounding only the central tip.
    nx, ny, nz = p.T.copy()
    lateral = abs(nx)
    arc = 916.5+1.6*bell(lateral, 11, 3.8)
    rim = bell(lateral, 11.6, 4.2)*bell(ny, arc, 6.3)*ramp(nz, 81, 89)
    dome = bell(nx, 0, 6.3)*bell(ny, 918, 5.5)*ramp(nz, 87, 95)
    p[:, 1] += 3.25*rim+.42*dome
    p[:, 2] += 1.65*rim+2.25*dome
    p[:, 0] += .30*nx*dome
    # Round off the step beneath the tip along the donor's midsagittal contour.
    midline = bell(p[:,0], 0, 6.7)*bell(p[:,1], 914, 8.5)*ramp(p[:,2], 82, 90)
    p[:, 1] -= 3.7*midline*(1-.89*ramp(p[:,2], 92, 98))
    p[:, 2] += 2.1*midline*(1-ramp(p[:,2], 89, 96))
    p[:, 2] += 1.22*bell(p[:,0], 0, 7)*bell(p[:,1], 927, 4)*front
    p[:, 0] += .23*p[:, 0]*midline
    # Brow ridge folds down at the glabella, rises over the outer orbit.
    ridge = 936+7*ramp(a, 10, 31)
    arch = bell(y, ridge, 8.5)*ramp(z, 69, 88)*(1-ramp(a, 32, 46))
    p[:, 1] -= (1.1+4.4*bell(a, 11, 7)-2*bell(a, 0, 4))*arch
    p[:, 2] += (1.2+3.1*bell(a, 12, 10)-3.4*bell(a, 0, 4))*arch
    # Raise and roll the upper lip, push out the middle of the lower one.
    mouth = ramp(z, 62, 86)*(1-ramp(a, 28, 40))
    middle = 887-3*ramp(a, 12, 30)
    upper = ramp(y, middle-1, middle+2)
    p[:, 1] += mouth*bell(y, middle, 9)*(1.05*upper+.85-3.1*ramp(a, 18, 30))
    p[:, 2] += mouth*(2.8*bell(y, middle+5, 4)+2.3*bell(y, middle-6, 5)
                      -2.0*bell(y, middle, 2.8)+8.8*bell(a, 29, 10)*bell(y, 876, 5))
    p[:, 1] += 1.1*mouth*bell(a, 29, 8)*bell(y, 876, 6)
    lip = bell(a, 33, 7)*bell(y, 878, 6)*ramp(z, 52, 74)
    p[:, 2] += 7.2*lip
    p[:, 1] += 1.25*lip
    p[:, 2] -= 1.1*bell(y, middle, 2.3)*mouth
    p[:, 1] += 1.45*bell(y, middle-5, 5)*mouth
    p[:, 2] += 1.4*bell(a, 26, 7)*bell(y, 885, 12)*mouth
    # Turn the lower lip up around the outer wall of each tooth.
    p[:, 2] += 3.2*bell(a, 35, 7)*bell(y, 884, 8)*ramp(z, 52, 72)
    p[:, 1] += 2.4*bell(a, 36, 5)*bell(y, 881, 8)*ramp(z, 52, 72)
    # Wrap the lateral vermilion up the outer side of the tusk, with a dip at its base.
    edge = abs(p[:,0])
    lateral = ramp(edge, 26, 37)*(1-ramp(edge, 37, 48))
    corner = lateral*bell(p[:,1], 880, 14)*ramp(p[:,2], 57, 78)
    p[:, 1] += 10.2*corner-2.8*bell(edge, 29, 5)*bell(p[:,1], 879, 9)*front
    p[:, 2] += 10.5*corner
    p[:, 0] += np.sign(x)*2.1*corner
    return p*.001


# //#GPT: enforce positive projected area at both ends and throughout the linear morph.
def fitted_endpoint(start, end, triangles):
    result = sculpt(end)
    select = ((end[:,1]>.84) & (end[:,1]<.98) & (end[:,2]>.04) & (abs(end[:,0])<.06))
    f = triangles[select[triangles].any(1)]
    if not len(f):
        return result
    return prevent_folds(start, result, f, smooth_lip=True)


# //#GPT: reuse the same area constraint when transferring the donor's abdomen.
def prevent_folds(start, result, f, smooth_lip=False):
    # Weld the displacement correction at coincident UV seams.
    first, inv = b.weld(start, tol=1e-8)
    base = start[first]
    mapped = result[first].copy()
    f = inv[f]
    if smooth_lip:
        blend_corners(mapped, f)
    n = b.vnormals(base, f)[1]
    area = np.linalg.norm(n,axis=1)
    keep = area>1e-9
    f, normal, area = f[keep], n[keep]/area[keep,None], area[keep]
    return constrain(result, mapped, first, inv, base, f, normal, area)


def blend_corners(mapped, f):
    # Blend sharp corners of the stretched bulb and the lip at both tusk sockets.
    x, y, z = mapped.T*1000
    nose = bell(y, 916, 7)*(1-ramp(abs(x), 12, 19))*ramp(z, 82, 91)
    socket = bell(y, 880, 6)*bell(abs(x), 31, 8)*ramp(z, 73, 87)
    weight = (.48*nose+.57*socket)[:,None]
    smooth = b.smooth_on(mapped, f, mapped, iters=3, lam=.42)
    active = np.unique(f)
    mapped[active] += (weight*(smooth-mapped))[active]


def constrain(result, mapped, first, inv, base, f, normal, area):
    a, c, d = base[f].transpose(1,0,2)
    u, w = c-a, d-a
    for _ in range(220):
        a, c, d = mapped[f].transpose(1,0,2)
        r, s = c-a, d-a
        mid = ((np.cross(u,s)+np.cross(r,w))*normal).sum(1)*.5
        final = (np.cross(r,s)*normal).sum(1)
        bad = np.minimum(mid,final)<.04*area
        if not bad.any():
            return result+(mapped-result[first])[inv]
        # Correct the weaker Bernstein coefficient along its local area gradient.
        mid_bad = (mid[bad]<final[bad])[:,None]
        gc = np.cross(np.where(mid_bad, .5*w[bad], s[bad]), normal[bad])
        gd = np.cross(normal[bad], np.where(mid_bad, .5*u[bad], r[bad]))
        grad = np.stack([-gc-gd,gc,gd],axis=1)
        diff = .10*area[bad]-np.minimum(mid,final)[bad]
        scale = diff/np.maximum((grad*grad).sum((1,2)),1e-24)
        np.add.at(mapped,f[bad],grad*scale[:,None,None]*.7)
    raise ValueError(f'Fold in orc evolution on {bad.sum()} triangles')


# //#GPT: two closed, blunt lower canines, hidden inside the jaw in the starting pose.
def teeth():
    rest, end, faces = [], [], []
    count, rings = 20, 25
    for side in (-1, 1):
        first = len(rest)
        for j in range(rings):
            t = j/rings
            curve = 1-(1-t)**2.4
            radius = (1-t**1.6)**.57*(.85+.22*curve)
            for i in range(count):
                phi = 2*np.pi*i/count
                c, s = np.cos(phi)*radius, np.sin(phi)*radius
                rest.append([side*(13+2*curve)+1.4*c, 879+6*t, 51+4*curve+1.4*s])
                end.append([side*(21.9+12.1*curve)+7.65*c, 869+39*t,
                            71+18.0*(1-(1-t)**4)+.4*t*t+6.6*s])
        tip = len(rest)
        rest.append([side*15, 885, 55])
        end.append([side*34, 908, 90])
        for j in range(rings):
            for i in range(count):
                a = first+j*count+i
                d = first+j*count+(i+1)%count
                if j == rings-1:
                    faces.append((a, tip, d))
                else:
                    faces.extend([(a, a+count, d), (d, a+count, d+count)])
        for i in range(1, count-1):
            faces.append((first, first+i, first+i+1))
    return np.array(rest)*.001, np.array(end)*.001, np.array(faces, dtype=np.uint16)


# //#GPT: give the new primitive the same evolution track and jaw binding as the lower teeth.
def attach(g, name, joint, geometry, material):
    mesh = next(m for m in g.j['meshes'] if m.get('name') == name)
    joints = g.j['skins'][0]['joints']
    bone = next(i for i, n in enumerate(joints) if g.j['nodes'][n]['name'].endswith(':'+joint))
    def integer(data, kind, target):
        view = g.add_buffer_view(data.astype('<u2'), target)
        g.j['accessors'].append({'bufferView': view, 'componentType': 5123,
                                 'count': len(data), 'type': kind})
        return len(g.j['accessors'])-1
    rest, end, faces = geometry
    normals = b.vnormals(rest, faces)[0]
    g.j['materials'].append(material)
    mesh['primitives'].append({
        'material': len(g.j['materials'])-1,
        'indices': integer(faces.ravel(), 'SCALAR', 34963),
        'attributes': {'POSITION': g.add_accessor(rest, minmax=True),
                       'NORMAL': g.add_accessor(normals),
                       'JOINTS_0': integer(np.tile([bone,0,0,0], (len(rest),1)), 'VEC4', 34962),
                       'WEIGHTS_0': g.add_accessor(np.tile([1,0,0,0], (len(rest),1)))},
        'targets': [{'POSITION': g.add_accessor(end-rest, minmax=True),
                     'NORMAL': g.add_accessor(b.vnormals(end, faces)[0]-normals)}]})
    if joint == 'Jaw':
        # The lowest visible rings sit in shadow inside the lip.
        light = ramp(end[:,1], .877, .892)[:,None]
        shade = np.array([.42,.315,.23])
        attrs = mesh['primitives'][-1]['attributes']
        attrs['COLOR_0'] = g.add_accessor(shade+(1-shade)*light)
    print(material['name'],len(faces),'triangles, joint',bone)


# //#GPT: recessed linings stay beneath the skin until the nostril rims turn up.
def recesses():
    rest, end, faces = [], [], []
    for side in (-1, 1, 0):
        first = len(end)
        for j in range(13):
            for i in range(41):
                s, t = i/20-1, j/6-1
                if side:
                    u = side*s
                    rest.append([side*(6+4*u), 905+2*t, 61])
                    end.append([side*(7.8+5.25*u), 917+2.7*t+2.45*u-1.25*u*u,
                                87.45+2.6*u-1.6*u*u+1.4*t-3.05*t*t-2.2*t**4-3.8*u**6])
                else:
                    rest.append([15*s, 882+2*t, 53-6*s*s])
                    end.append([26*s, 888+5*t-4*s*s, 90.5-9*s*s-3.5*t*t-3.5*s**8-4*t**6])
                if i and j:
                    k = first+41*j+i
                    faces.extend([(k-42,k-41,k), (k-42,k,k-1)])
    return np.array(rest)*.001, np.array(end)*.001, np.array(faces, dtype=np.uint16)


# //#GPT: the same evolution weight drives the growing teeth and their surrounding tissue.
def add_tusks(g):
    attach(g, 'Teeth_Lower', 'Jaw', teeth(), {'name':'tusk_ivory', 'pbrMetallicRoughness': {
        'baseColorFactor': [.77,.66,.47,1], 'metallicFactor': 0, 'roughnessFactor': .42}})
    attach(g, 'MouthCavity', 'Head', recesses(), {'name':'recess', 'pbrMetallicRoughness': {
        'baseColorFactor': [.018,.008,.004,1], 'metallicFactor': 0, 'roughnessFactor': .92}})
