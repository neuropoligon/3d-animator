"""Proportion-aware clavicle swing with a two-bone wrist constraint."""
from mathutils import Quaternion
from math import sqrt

# //#GPT: compare the socket lever to the two arm segments, independent of file units.
def chains(target, source, prefix, source_name):
    result = []
    for side in ('Left', 'Right'):
        names = [prefix + side + key for key in ('Shoulder', 'Arm', 'ForeArm', 'Hand')]
        if any(n not in target or source_name(n) not in source for n in names):
            continue
        bones = [target[n] for n in names]
        if not bones[0].parent or any(b.parent != a for a,b in zip(bones,bones[1:])):
            continue
        def segments(items):
            return [b.head_local-a.head_local for a,b in zip(items,items[1:])]
        vectors = segments(bones)
        src = segments([source[source_name(n)] for n in names])
        if min(d.length for d in src+vectors) < 1e-7:
            continue
        def ratio(v):
            return v[0].length / (v[1].length+v[2].length)
        gain = min(.4, max(0., 1-ratio(src)/ratio(vectors)))
        if gain > .001:
            result.append((names,bones[0].parent.name,vectors,gain))
    return result

# //#GPT: attenuate large collarbone swings only as far as the original wrist remains reachable.
def solve(chain, world, basis, local):
    names, parent, vectors, gain = chain
    c,a,f,h = names
    old,upper,lower = [world[k]@v for k,v in zip(names,vectors)]
    rest = world[parent]@vectors[0]
    t = min(1.,max(0.,(old.angle(rest)-.33)/.65))
    weight = gain*t*t*(3-2*t)
    if weight < .00001:
        return 0.
    wrist = old+upper+lower
    l,r = upper.length, lower.length
    swing = old.rotation_difference(rest)
    def candidate(w):
        turn = Quaternion().slerp(swing,w)
        return turn, wrist-turn@old
    limit = min(l+r-(upper+lower).length, (upper+lower).length-abs(l-r))
    if limit < (l+r)*.0001:
        return 0.
    margin = min(limit*.5,.001*(l+r))
    lo,hi = 0.,weight
    for _ in range(14):
        turn,axis = candidate(weight)
        if abs(l-r)+margin < axis.length < l+r-margin:
            lo=weight
            if weight==hi:break
        else:hi=weight
        weight=(lo+hi)*.5
    if lo < .00001:return 0.
    turn,axis=candidate(lo)
    d=axis.length
    u=axis.normalized()
    pole=(upper+lower).rotation_difference(axis)@upper
    pole= (pole-u*pole.dot(u)).normalized()
    x=(l*l-r*r+d*d)/(2*d)
    elbow=u*x+pole*sqrt(max(0.,l*l-x*x))
    fixed=[turn.to_matrix()@world[c], upper.rotation_difference(elbow).to_matrix()@world[a],
           lower.rotation_difference(axis-elbow).to_matrix()@world[f], world[h]]
    prev=world[parent]
    for k,m in zip(names,fixed):
        local[k]=(basis[k].inverted()@prev.inverted()@m@basis[k]).to_quaternion()
        prev=m
    return lo
