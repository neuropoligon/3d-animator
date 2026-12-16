"""Separate disconnected left/right shells in a disposable wardrobe GLB."""
from copy import deepcopy
from pathlib import Path
import numpy as np
import glb_edit as ge

WIDTH = {"SCALAR":1, "VEC2":2, "VEC3":3, "VEC4":4}


# //#GPT: Preserve each raw attribute, including normalized weights, UVs and tangents.
def subset(doc, views, index, ids, position=False):
    a = deepcopy(doc["accessors"][index])
    if "sparse" in a:
        raise ValueError("sparse shoulder attributes")
    width = WIDTH[a["type"]]
    _, dtype, stride, offset = ge._view(doc, views, index, width)
    size = np.dtype(dtype).itemsize
    data = np.ndarray((a["count"], width), dtype, views[a["bufferView"]],
                      offset, (stride, size))[ids]
    a.update(bufferView=len(views), byteOffset=0, count=len(ids))
    if position or "min" in a or "max" in a:
        a.update(min=data.min(0).tolist(), max=data.max(0).tolist())
    doc["bufferViews"].append(dict(buffer=0, byteLength=data.nbytes, target=34962))
    views.append(data.tobytes())
    doc["accessors"].append(a)
    return len(doc["accessors"])-1


# //#GPT: Never slice a triangle or break a connected collar. Only handle a single skinned pair.
def separate(path, *, thighs=False):
    with Path(path).open("rb") as source:
        if source.read(4) != b"glTF":
            return False
    doc, views, parts = ge.load(path)
    nodes = doc["nodes"]
    ids = [i for i,n in enumerate(nodes) if "mesh" in n and "skin" in n]
    if len(ids) != 1 or not parts or doc.get("animations"):
        return False
    i = ids[0]
    node = nodes[i]
    mesh = doc["meshes"][node["mesh"]]
    if node.get("children") or len(parts) != len(mesh["primitives"]):
        return False
    sides = [[], []]
    for part in parts:
        p = part["p"]
        if p.get("mode",4) != 4 or p.get("targets") or p.get("extensions"):
            return False
        # //#GPT: The inner lip can cross X=0. Only split triangles unanimously led by one leg.
        if thighs:
            roles = {"leftupleg":1,"leftupperleg":1,"rightupleg":-1,"rightupperleg":-1}
            signs = np.array([roles.get(n.split(":")[-1].split("_")[-1].lower(),0) for n in part["names"]])
            scores = (signs[part["J"]] * part["W"]).sum(axis=1)
            if np.any(abs(scores)<.5):
                return False
            x = scores[part["F"]]
        else:
            x = part["V"][part["F"],0]
        if np.any((x.min(1)<=0) & (x.max(1)>=0)):
            return False
        for side, keep in enumerate((x.min(1)>0,x.max(1)<0)):
            if np.any(keep):
                sides[side].append((p,part["F"][keep]))
    if not all(sides):
        return False
    parents = [n["children"] for n in nodes if i in n.get("children",[])]
    parents += [s["nodes"] for s in doc.get("scenes",[]) if i in s.get("nodes",[])]
    if not parents:
        return False
    for side, group in zip(("L","R"),sides):
        primitives = []
        for original, faces in group:
            vertices, remap = np.unique(faces.ravel(), return_inverse=True)
            p = deepcopy(original)
            p["attributes"] = {k:subset(doc,views,j,vertices,k=="POSITION")
                               for k,j in original["attributes"].items()}
            p["indices"] = len(doc["accessors"])
            doc["accessors"].append({"type":"SCALAR"})
            ge.set_indices(doc,views,{"p":p},remap)
            primitives.append(p)
        name = node.get("name","Wear") + "_" + side
        new = dict(node, name=name, mesh=len(doc["meshes"]))
        doc["meshes"].append(dict(mesh,name=name,primitives=primitives))
        if side=="L":
            nodes[i]=new
        else:
            for parent in parents:
                parent.append(len(nodes))
            nodes.append(new)
    temp = Path(path).with_suffix(".split.tmp")
    try:
        ge.TT.write_glb(temp,doc,views)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    return True
