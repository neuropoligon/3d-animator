"""Read-only structural diagnostics for the equipment release screen."""
from pathlib import Path
import struct
import numpy as np
import glb_edit as ge
import wear_files as wf


# //#GPT: Account for both four and eight influences, including quantized weights.
def check_mesh(doc, views, node, known, shoulder):
    issues = set()
    skin = doc["skins"][node["skin"]]
    names = [doc["nodes"][i].get("name","") for i in skin["joints"]]
    used = np.zeros(len(names), dtype=bool)
    for p in doc["meshes"][node["mesh"]]["primitives"]:
        attrs = p["attributes"]
        pos = ge.get(doc, views, attrs["POSITION"], 3)
        if not len(pos) or not np.isfinite(pos).all():
            issues.add("geometry")
            continue
        if p.get("mode",4)==4 and "indices" in p:
            faces = ge.indices(doc, views, p["indices"])
            if not len(faces) or faces.max() >= len(pos):
                issues.add("geometry")
            elif shoulder:
                x = pos[faces,0]
                if np.any((x.min(1)<=0) & (x.max(1)>=0)):
                    issues.add("joined")
        total = np.zeros(len(pos))
        for slot in ("0","1"):
            if slot=="1" and "WEIGHTS_1" not in attrs and "JOINTS_1" not in attrs:
                break
            if "WEIGHTS_"+slot not in attrs or "JOINTS_"+slot not in attrs:
                issues.add("weights")
                break
            w = ge.get(doc,views,attrs["WEIGHTS_"+slot],4)
            j = ge.get(doc,views,attrs["JOINTS_"+slot],4)
            if w.shape != j.shape or len(w)!=len(pos) or not np.isfinite(w).all() or (w<0).any():
                issues.add("weights")
                break
            total += w.sum(1)
            ids = j[w>0]
            if (ids>=len(names)).any() or (ids<0).any():
                issues.add("bones")
            else:
                used[ids.astype(int)] = True
        if np.any(np.abs(total-1)>.001):
            issues.add("weights")
    if any(flag and name not in known for flag,name in zip(used,names)):
        issues.add("bones")
    return issues


# //#GPT: A broken accessory should not suppress diagnostics for the rest of the wardrobe.
def inspect_piece(path, known, kind):
    try:
        doc, views = ge.TT.read_glb(path)
        nodes = [n for n in doc["nodes"] if "skin" in n and "mesh" in n]
        if not nodes:
            return ["unskinned"]
        issues = set()
        for node in nodes:
            issues.update(check_mesh(doc,views,node,known,kind=="pauldron"))
        return sorted(issues)
    except (struct.error,OSError,ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError):
        return ["unreadable"]


# //#GPT: Scan the same saved files without migrating or changing the character directory.
def scan(rigged):
    model = Path(rigged)
    doc, _ = ge.TT.read_glb(model)
    known = {doc["nodes"][j].get("name","") for skin in doc["skins"] for j in skin["joints"]}
    return {item:inspect_piece(path, known, wf.fitted_kind(path))
            for item,path,_ in wf.items_in(model.parent) if path}
