"""Cross-check layer alerts against posed garment triangles, independent of render bias."""
import json

import numpy as np


# //#GPT: Clip each triangle against the other plane. A nonzero overlap of the two
# resulting intervals is a transverse crossing. Touches and coplanar faces are not.
def crossings(a, b, eps=2/65536):
    def normals(t):
        n = np.cross(t[:, 1]-t[:, 0], t[:, 2]-t[:, 0])
        return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-14)

    def cut(t, origin, n):
        d = np.einsum("ijk,ik->ij", t-origin[:, None], n)
        return d, (d.min(1) < -eps) & (d.max(1) > eps)

    na, nb = normals(a), normals(b)
    da, xa = cut(a, b[:, 0], nb)
    db, xb = cut(b, a[:, 0], na)
    take = np.flatnonzero(xa & xb)

    def interval(t, d):
        # The vertex alone on its side of the plane has two crossing edges.
        v = t[take]
        w = d[take]
        single = (w < 0).sum(1) == 1
        i = np.where(single, w.argmin(1), w.argmax(1))
        row = np.arange(len(i))
        def edge(j):
            u = w[row, i] / (w[row, i]-w[row, j])
            return v[row, i] + (v[row, j]-v[row, i])*u[:, None]
        return edge((i+1)%3), edge((i+2)%3)

    a0, a1 = interval(a, da)
    b0, b1 = interval(b, db)
    vec = a1-a0
    size = np.linalg.norm(vec, axis=1)
    axis = vec / np.maximum(size[:, None], 1e-14)
    p = ((b0-a0)*axis).sum(1)
    q = ((b1-a0)*axis).sum(1)
    start = np.maximum(0, np.minimum(p, q))
    end = np.minimum(size, np.maximum(p, q))
    good = end-start > eps
    return (take[good], (a0+start[:, None]*axis)[good], (a0+end[:, None]*axis)[good])


class CaptureError(ValueError):
    """Readback failed. Keep the screen-space diagnostic available."""


# //#GPT: Reject corrupted GPU samples instead of reporting untested areas as clear.
class Posed:
    def __init__(self, path, palette):
        self.path = path
        meta = json.loads((path/"triangles.json").read_bytes())
        self.count = meta["vertices"]
        self.item_ids = {v["item"]:k for k,v in palette.items()}
        self.item_ids[None] = 8
        self.views = np.asarray(meta["cameras"])
        ids = np.fromfile(path/"faces.bin", "<i4")
        self.pieces = {}
        cursor = 0
        for item, offset, count, n, material in meta["surfaces"]:
            local = ids[cursor:cursor+n]
            if local.size != n or n % 3 or local.min() < 0 or local.max() >= count:
                raise CaptureError("Invalid triangle indices")
            key = None if item == 8 else palette[item]["item"]
            self.pieces.setdefault(key, []).append((local+offset).reshape(-1, 3))
            cursor += n
        if cursor != len(ids):
            raise CaptureError("Unexpected topology")
        self.pieces = {k: np.concatenate(v) for k, v in self.pieces.items()}
        self.pose = -1
        bind = path/"bind.bin"
        self.bind = None
        if bind.is_file() and bind.stat().st_size == 12*self.count:
            self.bind = np.fromfile(bind,"<f4").reshape(-1,3)

    def vertices(self, view):
        index = view-view%3
        if self.pose != index:
            raw = np.fromfile(self.path/f"{index:03d}.xyz", np.uint8)
            if raw.size != 9*self.count:
                raise CaptureError("Incomplete coordinate atlas")
            raw = raw.reshape(3,self.count,3)
            if np.any(raw % 4 != 2):
                raise CaptureError("Invalid coordinate atlas")
            self.xyz = ((raw.astype(np.int32)//4 @ [1,64,4096]).T-131072)/65536
            self.pose = index
        return self.xyz

    # //#GPT: Compute intersections locally in calibrated orthographic view space.
    # //#GPT: Retain the outer faces actually intersecting inside the camera patch.
    def inspect(self, view, hit, width, depth):
        cam = self.views[view]
        pts = self.vertices(view) @ cam[:, :3].T + cam[:, 3]
        pts[:, 2] *= -1  # Godot looks down negative Z
        x, y, w, h = hit["box"]
        scale = width/1.6
        centre = np.array([x+w/2-width/2, width/2-y-h/2])/scale
        radius = (np.array([w, h])/2+2)/scale
        roi = depth[y:y+h, x:x+w].astype(np.int32)
        z = (((roi[:,:,1]+2)//4)*64+(roi[:,:,0]+2)//4)
        mask = ((roi[:,:,2]+4)//8)==self.item_ids[hit["inner"]]
        visible = z[mask & (z>1) & (z<4094)]/2048+0.6
        if not len(visible) or hit["inner"] not in self.pieces or hit["outer"] not in self.pieces:
            return dict(segments=None, length=None)
        low = np.r_[centre-radius, visible.min()-0.012]
        high = np.r_[centre+radius, visible.max()+0.012]

        def candidates(key):
            t = pts[self.pieces[key]]
            mask = ((t.max(1)>=low) & (t.min(1)<=high)).all(1)
            return t[mask], self.pieces[key][mask]

        (a, outer), (b, inner) = candidates(hit["outer"]), candidates(hit["inner"])
        affected = []
        starts, ends = [], []
        bmin, bmax = b.min(1), b.max(1)
        for k in range(0, len(a), 128):
            chunk = a[k:k+128]
            rows, cols = np.where(((chunk.min(1)[:,None]<=bmax) &
                                   (chunk.max(1)[:,None]>=bmin)).all(2))
            if not len(rows):
                continue
            take, p, q = crossings(chunk[rows], b[cols])
            # Clip intersection segments to the marked patch (not just triangle bounds).
            delta = q-p
            parallel = np.abs(delta)<1e-12
            inside = (~parallel | ((p>=low)&(p<=high))).all(1)
            u = (low-p)/np.where(parallel,1,delta)
            v = (high-p)/np.where(parallel,1,delta)
            t0 = np.maximum(0,np.where(parallel,0,np.minimum(u,v)).max(1))
            t1 = np.minimum(1,np.where(parallel,1,np.maximum(u,v)).min(1))
            good = inside & (t1>t0)
            affected.extend(k+rows[take[good]])
            starts.append((p+delta*t0[:,None])[good])
            ends.append((p+delta*t1[:,None])[good])
        if not starts:
            return dict(segments=0, length=0.0)
        lines = np.stack([np.concatenate(starts),np.concatenate(ends)],axis=1)
        length = np.linalg.norm(lines[:,1]-lines[:,0],axis=1).sum()
        anchor = {}
        if affected and getattr(self,"bind",None) is not None:
            centres = self.bind[outer[np.unique(affected)]].mean(1)
            if np.isfinite(centres).all():
                anchor["bindCenter"] = np.median(centres,axis=0).tolist()
        if affected and getattr(self,"bind",None) is not None and len(b):
            # Aim the soft layer at the visible cloth patch, not at the metal rim.
            distance = np.linalg.norm(b.mean(1)-.5*(low+high),axis=1)
            ids = inner[np.argsort(distance)[:8]]
            centre_bind = np.median(self.bind[ids].mean(1),axis=0)
            if np.isfinite(centre_bind).all():
                anchor["liningCenter"] = centre_bind.tolist()
        return dict(**anchor,segments=len(lines), length=round(float(length)*1750,2),
                    lines=np.round(lines[:,:,:2]*[scale,-scale]+width/2,2).tolist())

# //#GPT: Hierarchical bounds over Morton-ordered faces. The narrow phase uses
# the original triangles, including hidden faces outside the screen-space alerts.
def bounds(t):
    lo, hi = t.min(1), t.max(1)
    p = (lo+hi)*0.5
    xyz = ((p-p.min(0))/np.maximum(np.ptp(p,axis=0),1e-8)*1023).astype(np.uint32)
    for shift, mask in ((16,0x030000ff),(8,0x0300f00f),(4,0x030c30c3),(2,0x09249249)):
        xyz = (xyz | (xyz << shift)) & mask
    order = np.argsort(xyz[:,0] | xyz[:,1]<<1 | xyz[:,2]<<2)
    lo, hi = lo[order], hi[order]
    levels = [(lo,hi)]
    while len(lo)>1:
        idx = np.arange(0,len(lo),2)
        lo, hi = np.minimum.reduceat(lo,idx), np.maximum.reduceat(hi,idx)
        levels.append((lo,hi))
    return order, levels


# //#GPT: Split the taller tree first, then split both until the original faces.
def pairs(left, right):
    ai, a = left
    bi, b = right
    i, j = np.zeros(1, int), np.zeros(1, int)
    for level in reversed(range(max(len(a),len(b)))):
        al, ah = a[min(level,len(a)-1)]
        bl, bh = b[min(level,len(b)-1)]
        if level < len(a)-1:
            i = i.repeat(2)*2
            i[1::2] += 1
            j = j.repeat(2)
        if level < len(b)-1:
            j = j.repeat(2)*2
            j[1::2] += 1
            i = i.repeat(2)
        valid = (i<len(al)) & (j<len(bl))
        i, j = i[valid], j[valid]
        valid = ((al[i]<=bh[j]) & (bl[j]<=ah[i])).all(1)
        i,j = i[valid],j[valid]
        if not len(i):
            break
    return ai[i],bi[j]


# //#GPT: Report seam length in nominal millimetres, not penetration depth.
def measure(posed, view, targets, observe=None):
    xyz = posed.vertices(view)
    trees = {}
    for first, second in targets:
        for key in (first,second):
            if key not in trees:
                trees[key] = bounds(xyz[posed.pieces[key]])
        a,b = pairs(trees[first],trees[second])
        total, length = 0, 0.0
        for n in range(0,len(a),32768):
            sa = xyz[posed.pieces[first][a[n:n+32768]]]
            sb = xyz[posed.pieces[second][b[n:n+32768]]]
            _,p,q = crossings(sa,sb)
            if observe is not None:
                observe(first,second,p,q)
            total += len(p)
            length += np.linalg.norm(q-p,axis=1).sum()*1750
        yield dict(outer=first,inner=second,segments=total,length=round(length,2))

# //#GPT: Offline whole-mesh verification for named pairs, including off-camera regions.
def audit(path, targets):
    data = json.loads((path/"scan.json").read_bytes())
    posed = Posed(path, {int(k):v for k,v in data["palette"].items()})
    frames = data["frames"]
    if len(frames) != len(posed.views) or len(frames)%3:
        raise ValueError("Unexpected view count")
    for start in range(0,len(frames),3):
        frame = frames[start]
        if any((v["clip"],v["frame"])!=(frame["clip"],frame["frame"])
               for v in frames[start:start+3]):
            raise ValueError("Expected three views per pose")
        for contact in measure(posed,start,targets):
            yield dict(contact,index=start,clip=frame["clip"],frame=frame["frame"])


if __name__ == "__main__":
    from pathlib import Path
    import argparse
    parser = argparse.ArgumentParser(description="Check triangle intersections in an SF3D --triangles capture")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--pair", nargs=2, action="append", required=True,
                        help="outer and inner item names, use @body for skin")
    args = parser.parse_args()
    pairs_to_check = [(a,None if b=="@body" else b) for a,b in args.pair]
    print(json.dumps(list(audit(args.folder,pairs_to_check)),indent=2))

