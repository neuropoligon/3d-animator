"""Weight only the flexible skirt of a helmet, never the rigid visor or lining."""
import numpy as np
import glb_edit as ge


# //#GPT: Release the lower mail rows toward the upper spine while keeping the top anchored.
def release(part, span):
    names = [name.split(":")[-1].split("_")[-1].lower() for name in part["names"]]
    if "head" not in names or "neck" not in names or not np.isfinite(span) or span <= .001:
        return 0
    target = next((names.index(k) for k in ("spine2","upperchest","chest") if k in names),None)
    if target is None:
        return 0
    ids, weights = part["J"], part["W"]
    height = part["V"][:,1]
    length = np.ptp(height)
    if not .04*span < length < .45*span:
        return 0
    # Leave existing artist weights or a fully occupied four-bone binding alone.
    if not np.isin(ids[weights>0],[names.index("head"),names.index("neck")]).all():
        return 0
    if np.any(weights.min(axis=1)>0):
        return 0
    t = np.clip((height.max()-height)/length,0,1)
    amount = .48*t*t*(3-2*t)
    slot = (np.arange(len(t)),weights.argmin(axis=1))
    ids[slot] = target
    weights *= 1-amount[:,None]
    weights[slot] = amount
    return int(np.count_nonzero(amount))


# //#GPT: Work exclusively on a freshly copied preview or export.
def prepare(source,dest):
    if source.resolve()==dest.resolve():
        raise ValueError("isolated copy required")
    doc,buffers,parts=ge.load(source)
    mats=doc.get("materials",[])
    if not any(m.get("name","").lower().endswith("_mail") for m in mats):
        return 0
    from wear_rim_fit import geometry
    _,joints=geometry(source)
    span=np.linalg.norm(joints["leftarm"]-joints["rightarm"])
    total=0
    for part in parts:
        primitive=part["p"]
        index=primitive.get("material")
        if index is None or not mats[index].get("name","").lower().endswith("_mail"):
            continue
        attrs=primitive["attributes"]
        if "JOINTS_1" in attrs or "targets" in primitive:
            continue
        # Shared accessors would also alter the visor. Skip rather than rewriting the mesh layout.
        if any(other is not part and any(other["p"]["attributes"].get(key)==attrs[key]
               for key in ("JOINTS_0","WEIGHTS_0")) for other in parts):
            continue
        if doc["accessors"][attrs["JOINTS_0"]]["componentType"]==5121 and len(part["names"])>256:
            continue
        count=release(part,span)
        if not count:
            continue
        for attribute,key in [("JOINTS_0","J"),("WEIGHTS_0","W")]:
            ge.put(doc,buffers,attrs[attribute],part[key],4)
        total+=count
    if total:
        ge.TT.write_glb(dest,doc,buffers)
    return total
