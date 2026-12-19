"""Build the native orc endpoint for the character editor."""
import argparse
from pathlib import Path
import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates
import body_morph as b


def ramp(x, low, high):
    t = np.clip((x-low)/(high-low), 0, 1)
    return t*t*(3-2*t)


def bell(x, center, width):
    return np.exp(-((x-center)/width)**2)


# //#GPT: shape in bind-pose world space around the orc's own limb axes.
def field(points, name):
    x, y, z = points.T
    a = abs(x)
    arm = ramp(a, .095, .161)*ramp(y, .534, .61)
    leg = 1-ramp(y, .35, .45)
    torso = 1-arm-leg
    chest = bell(y, .608, .056)
    belly = bell(y, .496, .070)
    front = ramp(z, -.03, .065)
    upper = bell(a, .184, .061)
    thigh = bell(y, .333, .08)
    calf = bell(y, .17, .044)
    if name == 'lean':
        trunk, limb, lower = -.27-.09*chest, -.37, -.21-.12*thigh-.10*calf
    elif name == 'full':
        trunk, limb, lower = .15+.42*belly, .19, .10+.15*thigh
    else:
        trunk = .045+.173*chest-.09*belly
        limb, lower = .13+.24*upper+.11*bell(a, .279, .03), .03+.22*thigh+.21*calf
    axis_y = np.interp(a, [.128, .239, .357], [.66, .645, .639])
    axis_z = np.interp(a, [.128, .239, .357], [-.029, -.033, -.005])
    hip = np.interp(y, [.063, .239, .442], [.101, .082, .059])
    shin = np.interp(y, [.063, .239, .442], [-.029, .002, -.006])
    dx = x*trunk*torso + np.sign(x)*(a-hip)*leg*lower*ramp(a, 0, .046)
    dy = (y-axis_y)*limb*arm
    dz = (z+.012)*trunk*torso + (z-axis_z)*limb*arm + (z-shin)*leg*lower
    if name == 'full':
        dz += .036*belly*torso*front
        dy -= .019*belly*torso*front
    elif name == 'muscle':
        dz += .024*chest*front*bell(a, .057, .045)
        dy += .014*bell(a, .126, .043)*bell(y, .67, .044)
    return np.stack((dx, dy, dz), axis=-1)


# //#GPT: sample a continuous volume across UV seams and clothing layers.
def shape(v, name):
    origin = np.array([-.53, -.03, -.20])
    grid = np.indices((180, 150, 70)).reshape(3, -1).T*.006+origin
    raw = field(grid, name)
    d = np.column_stack([map_coordinates(gaussian_filter(c.reshape(180, 150, 70), 2),
                         ((v-origin)/.006).T, order=1) for c in raw.T])
    x, y, _ = v.T
    keep = ramp(y, .085, .159)*(1-ramp(abs(x), .28, .349))
    keep *= 1-ramp(y, .607, .680)*(1-ramp(abs(x), .074, .146))
    return d*keep[:, None]


# //#GPT: preserve skin, UVs and embedded maps, validate simultaneous slider extremes.
def build(src, dst):
    glb = b.GLB(src)
    m = glb.prim(0, 0)
    if m['POSITION'].shape != (11845, 3) or m['targets']:
        raise ValueError('Expected the original orc.glb mesh')
    world = glb.node_world()[0][3]
    rot = world[:3, :3]
    first, inv = b.weld(m['POSITION'])
    v = m['POSITION'][first] @ rot.T + world[:3, 3]
    f = inv[m['indices']]
    f = f[~b.flipped(v, 0*v, f)]
    names = ['lean', 'full', 'muscle']
    ds = [shape(v, name) for name in names]
    for _ in range(40):
        bad = np.zeros(len(f), bool)
        for d in [*ds, ds[0]+ds[2], ds[1]+ds[2]]:
            bad |= b.flipped(v, d, f)
        if not bad.any():
            break
        ids = np.unique(f[bad])
        for d in ds:
            d[ids] = b.smooth_on(v, f, d, iters=2)[ids]
    else:
        raise ValueError(f'{bad.sum()} inverted faces')
    mesh = glb.j['meshes'][0]
    mesh.setdefault('extras', {})['targetNames'] = names
    mesh['weights'] = [0.]*3
    targets = mesh['primitives'][0]['targets'] = []
    normal = b.vnormals(v, f)[0]
    for name, d in zip(names, ds):
        n = b.vnormals(v+d, f)[0]
        if name != 'muscle':
            soft = b.smooth_on(v, f, n, iters=6)
            soft /= np.maximum(np.linalg.norm(soft, axis=1, keepdims=True), 1e-8)
            n += (soft-n)*ramp(np.linalg.norm(d, axis=1), 0, .012)[:, None]*.86
        targets.append({'POSITION': glb.add_accessor((d[inv] @ rot).astype('f4'), minmax=True),
                        'NORMAL': glb.add_accessor(((n-normal)[inv] @ rot).astype('f4'))})
        print(name, np.round(np.ptp(v+d, axis=0), 4))
    dst.parent.mkdir(parents=True, exist_ok=True)
    glb.save(dst)
    print(dst)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--out', type=Path, default=Path(__file__).resolve().parents[1]/'work/body_morph/orc/orc.glb')
    args = parser.parse_args()
    build(args.source, args.out)
