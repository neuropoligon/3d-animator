"""Blender counterpart of the editor's radial clearance pass (no external dependencies)."""
import math


# //#GPT: Apply the same bounded field as fit_gap.js to measured inner walls only.
def solve(wall, support, gap, edited=None, times=None):
    n, m = len(wall), len(wall[0])
    measured = [(r,s) for row,line in zip(wall,support) for r,s in zip(row,line)
                if r and s and r>0 and s>0 and math.isfinite(r+s)]
    if (measured and 4*sum(r<.92*s for r,s in measured)>=len(measured)
            and 4*sum(r>1.08*s+gap for r,s in measured)>=len(measured)):
        return wall
    raw = [[0.] * m for _ in range(n)]
    for i, row in enumerate(wall):
        for j, r in enumerate(row):
            s = support[i][j]
            if not (r and s and s > 0 and .75*s < r < 1.6*s and math.isfinite(s+r)):
                continue
            diff = s + gap - r
            allowance = max(.035*s, .35*gap)
            raw[i][j] = min(diff,.04*s) if diff>0 else max(-.045*s,.55*min(0,diff+allowance))
    result = [list(row) for row in wall]
    for i in range(1,n-1):
        t = times[i] if times is not None else (i+.5)/n
        taper = max(0,min(1,(min(t,1-t)-.10)/.15))
        if not taper:
            continue
        for j,d in enumerate(raw[i]):
            if not d or (edited is not None and edited[i][j]>0):
                continue
            window = [(raw[i+di][(j+dj)%m],(1 if di else 2)*(1 if dj else 2))
                      for di in (-1,0,1) for dj in (-1,0,1)]
            if d<0 and any(v>=0 for v,_ in window):
                continue
            smooth = sum(v*w for v,w in window)/16
            change = max(d,min(0,smooth)) if d<0 else min(d,max(d*.5,smooth))
            result[i][j] += change*taper
    return result


# //#GPT: Never undo the original fit's minimum expansion or trust a missing ray.
def refine(grid, need, skin, inner, wall, edited, gap, t0, t1):
    n = len(grid)
    times = [t0+(i+.5)*(t1-t0)/n for i in range(n)]
    current = [[min(a,b)*v if a and b else None for a,b,v in zip(ir,wr,row)]
               for ir,wr,row in zip(inner,wall,grid)]
    target = solve(current,skin,gap,edited,times)
    return [[max(floor,v*new/r) if r else v for floor,v,r,new in zip(low,row,old,out)]
            for low,row,old,out in zip(need,grid,current,target)]
