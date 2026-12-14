"""Anatomical fitting in glTF coordinates (+Y up, +Z forward). No asset-specific data."""
import numpy as np


# //#GPT: sample a narrow strip through the limb, ignoring isolated tips and loose points.
def section(v, center, height, axis=2):
    ix = [i for i in range(3) if i != axis]
    for width in (.014, .022, .032):
        pts = v[(np.abs(v[:, ix] - center[ix]) < width * height).all(axis=1), axis]
        if len(pts) >= 12:
            lo, hi = np.percentile(pts, [5, 95])
            if .018 * height < hi - lo < .215 * height and lo <= center[axis] <= hi:
                return float(lo), float(hi)
    return None


# //#GPT: scale socket spacing to thigh thickness and leg length, keeping manual and reverse joints.
def fit(vertices, joints, marks, locked=(), bend=None):
    v = np.asarray(vertices, float)
    j = {k: np.array(p, float) for k, p in joints.items()}
    h = float(np.ptp(v[:, 1]))
    bend = bend or {}
    if h < 1e-6 or any(bend.get("leg_"+s, 1) != 1 for s in "LR"):
        return {}, {}
    if any(k not in j for k in ("hips", "neck", "spine", "spine1", "spine2",
                               "leg_L", "leg_R", "upleg_L", "upleg_R", "foot_L", "foot_R")):
        return {}, {}
    changed, sizes = {}, {}

    def put(key, axis, x):
        if key not in locked and abs(x - j[key][axis]) <= .09*h:
            j[key][axis] = x
            changed[key] = j[key].tolist()

    groin = marks.get("groin")
    if groin is not None:
        gy = groin[1]
        span = gy - np.mean([j["leg_"+s][1] for s in "LR"])
        samples = []
        for side in "LR":
            probe = j["upleg_"+side].copy()
            probe[1] = gy + .2*span
            bounds = section(v, probe, h)
            if bounds:
                samples.append(bounds[1]-bounds[0])
        if len(samples)==2 and .09*h < span < .36*h and j["neck"][1] - gy > .21*h:
            depth = min(np.mean(samples), .16*h)
            socket = gy + np.clip(.37*depth, .14*span, .28*span)
            root = socket + min(.23*depth, .16*span)
            if root < j["spine"][1]-.012*h and socket < j["spine"][1]-.03*h:
                old_root = j["hips"][1]
                put("hips", 1, root)
                lift = j["hips"][1]-old_root
                for key, fraction in [("spine", .52), ("spine1", .26), ("spine2", .13)]:
                    put(key, 1, j[key][1]+lift*fraction)
                for side in "LR":
                    key = "upleg_"+side
                    if socket < j["hips"][1]-.005*h:
                        put(key, 1, socket)
    for side in "LR":
        for prefix in ("leg", "upleg", "forearm", "arm", "foot"):
            key = prefix+"_"+side
            if key not in j:
                continue
            bounds = section(v, j[key], h)
            if not bounds:
                continue
            lo, hi = bounds
            width = hi-lo
            sizes[key] = float(width)
            if prefix == "leg":
                if not j["foot_"+side][1] < j[key][1] < j["upleg_"+side][1]:
                    continue
                target = lo + .53*width
                put(key, 2, np.clip(target, j[key][2]-.42*width, j[key][2]+.42*width))
            if prefix == "upleg" and key in changed:
                put(key, 2, lo+.57*width)
            if prefix == "arm" and "shoulder_"+side in j:
                collar = "shoulder_"+side
                # A clavicle starts inside the thorax, not at its front surface.
                depth = section(v,j[collar],h)
                if depth and width < .14*h:
                    low,high = depth
                    put(collar,2,np.clip(j[key][2],low+.25*(high-low),high-.25*(high-low)))
                    put(collar,0,j["neck"][0]+.30*(j[key][0]-j["neck"][0]))
            if prefix == "foot":
                ground = v[:, 1].min()
                shin = j["leg_"+side][1]-ground
                if .16*h < shin < .42*h and j[key][1]-ground < .18*shin:
                    put(key, 1, ground+.22*shin)
    if any(j[a][1] >= j[b][1] for a,b in zip(("hips","spine","spine1","spine2"),("spine","spine1","spine2","neck"))):
        return {}, {}
    return changed, sizes


# //#GPT: keep the front of the knee with the thigh and the back of the pelvis with the hips.
def refine(v, weights, keys, joints, sizes):
    w = weights.copy()
    j = {k: np.array(p, float) for k,p in joints.items()}

    def pair(a, b, goal, strength):
        if a not in keys or b not in keys:
            return
        x,y = keys[a],keys[b]
        mass = w[:, x]+w[:, y]
        t = strength * smooth((mass-.20)/.60)
        w[:, x] += (goal*mass-w[:, x])*t
        w[:, y] = np.maximum(0, mass-w[:, x])

    def smooth(x):
        t = np.clip(x,0,1)
        return t*t*(3-2*t)

    for side in "LR":
        arm, elbow = "arm_"+side, "forearm_"+side
        if elbow in sizes and arm in j and "hand_"+side in j:
            axis = j["hand_"+side]-j[arm]
            axis /= max(np.linalg.norm(axis),1e-10)
            delta = (v-j[elbow])/sizes[elbow]
            along = delta@axis
            outer = smooth((.20-delta[:,2])/.55)
            zone = smooth((1.10-np.abs(along))/.4)
            goal = smooth((along+.62-.22*outer)/1.32)
            pair(elbow,arm,goal,.80*zone)
        thigh,knee = "upleg_"+side,"leg_"+side
        if knee in sizes:
            x,y,z = ((v-j[knee])/sizes[knee]).T
            front = smooth((z+.1)/.4)
            zone = smooth((.92-np.abs(y))/.44)*smooth((1.05-np.abs(x))/.42)
            pair(thigh,knee,smooth((y+.54+.18*front)/1.08),.80*front*zone)
        if thigh in sizes:
            x,y,z = ((v-j[thigh])/sizes[thigh]).T
            back = smooth((-z+.07)/.32)
            zone = smooth((1.13-np.abs(y))/.40)*smooth((.83-np.abs(x))/.35)
            target = smooth((y+1.00)/1.38)
            pair("hips",thigh,target,.94*back*zone)
            pair("hips","spine",np.ones(len(y)),.73*back*zone*smooth((.63-y)/.28))
    return w
