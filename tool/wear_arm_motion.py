"""Bounded local relief of a confirmed animated sleeve contact."""
import json
import logging
import numpy as np


# //#GPT: The atlas is deleted after a scan. Keep only the contact measurements.
def record(project, folder, report, kinds):
    import wear_feedback as fb
    try:
        feedback = project/fb.FILE
        if feedback.exists():
            plan = json.loads(feedback.read_bytes())
            items = set(plan.get("plates",[]))
        else:
            items = {h["outer"] for h in report.get("triangleChecks",[])
                     if h.get("bindCenter") and kinds.get(h["outer"])=="rerebrace"
                     and kinds.get(h["inner"])=="undercloth"}
        measure(folder,report,kinds,items)
    except (ValueError,TypeError,OSError,KeyError,IndexError) as exc:
        logging.warning("SF3D sleeve verification unavailable: %s",exc)


# //#GPT: Use the offending faces in bind space, not the current hand or camera position.
def candidates(project, report, kinds, focus):
    from wear_rim_fit import geometry
    patches, linings, rigs = {}, {}, {}
    chosen = set(report["selected"])
    for h in report.get("triangleChecks", []):
        item, layer = h["outer"], h["inner"]
        if item not in chosen or layer not in chosen or (focus and focus not in (item,layer)):
            continue
        if kinds.get(item)!="rerebrace" or kinds.get(layer)!="undercloth":
            continue
        if not h.get("trianglePairs") or not h.get("bindCenter"):
            continue
        point = np.asarray(h["bindCenter"],float)
        if point.shape!=(3,) or not np.isfinite(point).all():
            continue
        if item not in rigs:
            rigs[item] = geometry(project/("wear_"+item+".glb"))[1]
        bones = rigs[item]
        possible = []
        for side in ("left","right"):
            a,b = bones.get(side+"arm"), bones.get(side+"forearm")
            if a is None or b is None:
                continue
            length = float(np.linalg.norm(b-a))
            if not (.001 < length < np.inf):
                continue
            axis = (b-a)/length
            t = (point-a)@axis
            radius = np.linalg.norm(point-a-axis*t)
            if -.05*length<t<1.05*length and .03*length<radius<.75*length:
                possible.append((radius, a, axis, length))
        if not possible:
            continue
        _,a,axis,length = min(possible,key=lambda x:x[0])
        entries = patches.setdefault(item,[])
        if len(entries)<6 and not any(np.linalg.norm(point-c)<length*.1 for _,_,_,c in entries):
            entries.append((a,axis,length,point))
            if h.get("liningCenter"):
                centre = np.asarray(h["liningCenter"],float)
                if centre.shape==(3,) and np.linalg.norm(centre-point)<.18*length:
                    linings.setdefault(layer,[]).append((a,axis,length,centre))
    if patches:
        # Try the soft sleeve before flaring metal. Only one layer changes per trial.
        for group,lift,extent in ((linings,-.035,.21),(patches,.012,.23)):
            if not group:
                continue
            axes = {item:[[*a.tolist(), *axis.tolist(),length*lift,*point.tolist(),length*extent]
                          for a,axis,length,point in rows] for item,rows in group.items()}
            yield dict(items=sorted(chosen),axes=axes,plates=sorted(patches))


# //#GPT: Screen-space improvements must remove a confirmed target, without exposing other layers.
def improved(before, after, plan, kinds):
    def contacts(report):
        return {(h["index"],h["outer"],h["inner"]) for h in report.get("triangleChecks",[])
                if h["outer"] in plan["plates"] and kinds.get(h["inner"])=="undercloth" and h["trianglePairs"]}
    return (contacts(after) < contacts(before) and
            after.get("openingViews",0)<=before.get("openingViews",0) and
            not after.get("triangleError") and safe(before,after,plan))

# //#GPT: The atlas is temporary. Check full meshes, including hidden contacts, before it closes.
def measure(path, report, kinds, items):
    from wear_triangles import audit
    pairs = [(item,other) for item in sorted(items) for other in [None,*report["selected"]]
             if other is None or kinds.get(other) in {"undercloth","pauldron","cuirass","elbow","bracer"}]
    if pairs:
        pairs.extend((s,None) for s in report["selected"] if kinds.get(s)=="undercloth")
        report["armContacts"] = list(audit(path,pairs))


# //#GPT: Do not replace one visible fault with new hidden contact or a worse peak.
def safe(before, after, plan):
    def series(report):
        result = {}
        for row in report.get("armContacts",[]):
            if row["outer"] in plan["axes"] or row["outer"] in plan["plates"]:
                pair = row["outer"],row["inner"]
                result.setdefault(pair,{})[row["index"]] = row["length"]
        return result
    old,new = series(before),series(after)
    if not old or old.keys()!=new.keys() or not all((item,None) in old for item in plan["axes"]):
        return False
    for pair,a in old.items():
        b = new[pair]
        if a.keys()!=b.keys() or len(a)*3!=before["views"]:
            return False
        if any(not np.isfinite(b[i]) or (not a[i] and b[i]) for i in a):
            return False
        if sum(b.values())>sum(a.values())*1.005 or max(b.values())>max(a.values())*1.01:
            return False
    return True
