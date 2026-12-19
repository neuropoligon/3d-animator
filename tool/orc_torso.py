"""Transfer anterior muscle contours from the normalized orc T-pose."""
import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates
from orc_face import ramp, bell, prevent_folds


# //#GPT: sample the frontmost surface so the other side of a fold cannot pull the chest back.
def front_surface(vertices, triangles):
    image = np.zeros((321, 301))
    xyz = vertices*1000 - [-150, 520, 0]
    x, y, z = xyz[triangles].transpose(2, 0, 1)
    use = (x.max(1)>0) & (x.min(1)<300) & (y.max(1)>0) & (y.min(1)<320) & (z.max(1)>0)
    for tri in xyz[triangles[use]]:
        xy = tri[:, :2]
        left, low = np.maximum(0, np.floor(xy.min(0)).astype(int))
        right, high = np.minimum([301,321], np.ceil(xy.max(0)).astype(int)+1)
        edges = (xy[1:]-xy[0]).T
        if abs(np.linalg.det(edges)) < 1e-8:
            continue
        coords = np.mgrid[left:right, low:high].reshape(2,-1)
        r, s = np.linalg.solve(edges, coords-xy[0,:,None])
        height = tri[0,2]+r*(tri[1,2]-tri[0,2])+s*(tri[2,2]-tri[0,2])
        height[(r<0)|(s<0)|(r+s>1)] = 0
        block = image[low:high, left:right]
        np.maximum(block, height.reshape(right-left, high-low).T, out=block)
    return gaussian_filter((image+image[:,::-1])*.5, 2.4)


# //#GPT: recover the pectoral shelf and paired abdominal volumes lost to whole-body smoothing.
def fit(start, points, triangles, donor, faces):
    p = points*1000
    x, y, z = p.T.copy()
    a = abs(x)
    chest = ramp(y, 691, 753)
    width = 64+47*chest
    mask = (1-ramp(a,width-13,width+12))*ramp(z,41,66)*ramp(y,566,605)*(1-ramp(y,789,820))
    ids = mask>0
    donor_z = front_surface(donor, faces)
    lift = 10*bell(y,723,38)*ramp(a,12,53)
    sample = map_coordinates(donor_z, [y[ids]+lift[ids]-520, x[ids]+150], order=1)
    margin = 712+11*bell(a, 0, 16)+.0065*(a-48)**2
    pec = bell(y, margin+31, 39)*ramp(y, margin-4, margin+15)
    shape = 14*pec*ramp(a, 1, 25)*(1-ramp(a, 74, 117))
    shape -= 3.6*bell(y, margin, 7)*ramp(a, 7, 22)
    shape -= 2.7*bell(x, 0, 8)*bell(y, 676, 59)
    for center, peak in [(696,7), (661,8), (625,7)]:
        shape += peak*bell(a, 21, 16)*bell(y, center-5*ramp(a,18,44)+.05*x, 15)
    shape -= 2.5*bell(a, 42, 6)*bell(y, 665, 58)
    p[ids,2] += mask[ids]*(sample+shape[ids]-z[ids])
    region = triangles[ids[triangles].any(1)]
    return prevent_folds(start, p*.001, region)
