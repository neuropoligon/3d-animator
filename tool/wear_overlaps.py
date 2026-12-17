"""Separate covered sliding joints from unverified or exposed contacts."""
from collections import Counter
import numpy as np
from wear_triangles import measure

# Only deliberate adjacent layers can receive a provisional covered rating.
JOINTS = (("pauldron","rerebrace"), ("glove","bracer"), ("cuisse","codpiece"),
          ("pauldron","cuirass"), ("helmet","coif"), ("cuisse","brayette"))


# //#GPT: Include both endpoints and sample at intervals of at most half a pixel.
def samples(p, q, scale):
    steps = np.maximum(1,np.ceil(np.linalg.norm(q-p,axis=1)*scale*2).astype(int))
    ids = np.repeat(np.arange(len(p)),steps+1)
    offset = np.repeat(np.cumsum(steps+1)-steps-1,steps+1)
    t = (np.arange(len(ids))-offset)/steps[ids]
    return p[ids]+(q-p)[ids]*t[:,None]


# //#GPT: Compare unbiased physical Z with the frontmost rendered surface.
# Unknown pixels, silhouette edges and shallow contacts cannot certify coverage.
def covered(points, cameras, buffers, owners):
    if not len(points) or len(cameras)!=3 or len(buffers)!=3:
        return False
    witnessed = np.zeros(len(points),bool)
    for cam, image in zip(cameras,buffers):
        w = len(image)
        v = points @ cam[:,:3].T + cam[:,3]
        uv = np.floor(v[:,:2]*[w/1.6,-w/1.6]+w/2).astype(int)
        if np.any((uv<1)|(uv>=w-1)):
            return False
        for dx,dy in ((0,0),(-1,0),(1,0),(0,-1),(0,1)):
            pixels = image[uv[:,1]+dy,uv[:,0]+dx].astype(np.int32)
            item = (pixels[:,2]+4)//8
            z = ((pixels[:,1]+2)//4)*64+(pixels[:,0]+2)//4
            if np.any((item<1)|(item>26)|(z<=1)|(z>=4094)):
                return False
            if np.any((-v[:,2]-.6)*2048-z<=4):
                return False
            if dx==dy==0:
                witnessed |= (item==owners[0])|(item==owners[1])
    return bool(witnessed.all())


# //#GPT: A single alert vetoes the entire joint in that pose. Preserve every
# original alert and count recurring contacts by pose rather than camera count.
def classify(posed, frames, kinds, checked, read_image):
    targets = [(a,b) for top,base in JOINTS
               for a in posed.pieces if a and kinds.get(a)==top
               for b in posed.pieces if b and kinds.get(b)==base]
    if not targets or len(frames)%3 or len(posed.views)!=len(frames):
        return []
    alerts = {}
    for h in checked:
        key = (h["index"]//3,frozenset((h["outer"],h["inner"])))
        alerts[key] = alerts.get(key,False) or bool(h["trianglePairs"])
    rows = {k:[] for k in targets}
    for i in range(0,len(frames),3):
        group = frames[i:i+3]
        if len({(f["clip"],f["frame"]) for f in group})!=1 or len({f["yaw"] for f in group})!=3:
            return []
        buffers = []
        hidden = {}
        def observe(a,b,p,q):
            if not len(p) or (i//3,frozenset((a,b))) in alerts or not hidden.get((a,b),True):
                return
            if not buffers:
                buffers.extend(read_image(posed.path/f"{j:03d}_front.png") for j in range(i,i+3))
            points = samples(p,q,len(buffers[0])/1.6)
            hidden[a,b] = covered(points,posed.views[i:i+3],buffers,(posed.item_ids[a],posed.item_ids[b]))
        for hit in measure(posed,i,targets,observe):
            pair = hit["outer"],hit["inner"]
            alert = alerts.get((i//3,frozenset(pair)))
            status = "review"
            if alert:
                status = "crossing"
            elif alert is None:
                if not hit["segments"]:
                    status = "clear"
                elif hidden.get(pair):
                    status = "covered"
            rows[pair].append(dict(index=i,status=status,clip=group[0]["clip"],
                                   frame=group[0]["frame"],length=hit["length"],segments=hit["segments"]))
    return [summary(pair, observations) for pair,observations in rows.items()]


# //#GPT: Persistent intersections suggest limited room, without claiming physical impossibility.
def summary(pair, rows):
    counts = Counter(r["status"] for r in rows)
    unresolved = [r for r in rows if r["segments"] and r["status"] in ("review","crossing")]
    persistent = len(unresolved)>=.8*len(rows) and len({r["clip"] for r in unresolved})>=3
    return dict(outer=pair[0],inner=pair[1],poses=rows,counts=dict(counts),persistent=persistent)
