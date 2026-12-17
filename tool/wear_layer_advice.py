"""Evaluate proposed outfit order against a second render, never by item name."""
import hashlib
import json
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

import wear_files as wf
from i18n import t


# //#GPT: Use the same limits for the wardrobe, exported outfits and diagnostic trials.
def outer_layer(kind, base):
    level = round(max(4.8 if kind == "belt" else 5.0, base + .1), 2)
    return level if base < level <= 9 else None


# //#GPT: Bake belt support levels in the application. Godot selects the visible supports.
def belt_supports(pieces):
    result = {}
    for p in pieces:
        if wf.fitted_kind(p) not in ("cuirass", "torso"):
            continue
        base = wf.layer_value(p)
        if base is None or base < wf.LAYER["belt"]:
            continue
        level = outer_layer("belt", base)
        if level is not None:
            result["res://wear_" + p.name] = level
    return result


# //#GPT: Trial only well-defined pairs, starting with the most frequently flagged inversion.
# //#GPT: Reserve layer-order advice for pairs without a confirmed geometry conflict.
def candidate(report, kinds):
    for hit in sorted(report["hits"],key=lambda h:(-h["count"],-h["pixels"])):
        inner,outer = hit["inner"],hit["outer"]
        # //#GPT: A layer swap cannot separate triangles.
        if any(c["trianglePairs"] and (c["inner"],c["outer"])==(inner,outer)
               for c in report.get("triangleChecks",())):
            continue
        # //#GPT: Avoid proposing unrelated layer changes from an individual item's editor.
        if report.get("focus") and report["focus"] not in (inner,outer):
            continue
        if not inner or hit["count"] < 2:
            continue
        kind = kinds.get(inner)
        if kinds.get(outer) not in ("cuirass","torso") or kind not in ("belt","pauldron"):
            continue
        target = outer_layer(kind, hit["outerLayer"])
        if target is None or target<=hit["innerLayer"]:
            continue
        if any(abs(v-target)<.001 for k,v in report["layers"].items()
               if k!=inner and kinds.get(k)==kind):
            continue
        return hit,target
    return None


# //#GPT: A layer swap reverses the order in the report. Compare unordered pairs, including body hits.
def compare(before,after,hit,target):
    def pairs(report):
        return {frozenset((h["inner"],h["outer"])):h for h in report["hits"]}
    old,new = pairs(before),pairs(after)
    item,base = hit["inner"],hit["outer"]
    key = frozenset((item,base))
    if after["layers"].get(item)!=target or after["views"]!=before["views"]:
        raise ValueError("Layer trial was not applied")
    count = new.get(key,{}).get("count",0)
    safe = (not after["unseen"] and after["cropped"]<=before["cropped"]
            and after["flagged"]<=before["flagged"] and count<hit["count"]
            and all(k in old and h["count"]<=old[k]["count"] and
                    h["pixels"]<=old[k]["pixels"]+max(3,old[k]["pixels"]*.05) for k,h in new.items()))
    return dict(item=item,base=base,previous=hit["innerLayer"],target=target,
                before=hit["count"],after=count,flagged=after["flagged"],improved=safe,
                view=after["after"],original=hit["view"],clip=hit["clip"],frame=hit["frame"],yaw=hit["yaw"])


# //#GPT: Fingerprint the actual selected sources, including manual layer edits and mask changes.
def sources(rigged,selected,item=None,override=None):
    paths = {name:p for name,p,_ in wf.items_in(rigged.parent) if p and name in selected}
    if set(paths)!=set(selected) or (item is not None and item not in paths):
        raise ValueError("Selection changed")
    fit = paths[item].with_suffix(".fit.json") if item else None
    doc = json.loads(fit.read_bytes()) if fit else {}
    if not isinstance(doc,dict):
        raise ValueError("Invalid fit")
    stamp = hashlib.sha256(str(rigged.resolve()).encode())
    for path in [rigged]+[p.with_suffix(ext) for p in paths.values()
                          for ext in (".glb",".mask.json",".fit.json",".weld.json",".zones.json")]:
        stamp.update(str(path).encode())
        if path.is_file():
            if path.suffix==".json" and path.name.endswith(".fit.json"):
                value = (override if override is not None else doc) if path==fit else json.loads(path.read_bytes())
                stamp.update(json.dumps(value,sort_keys=True).encode())
            else:
                stat=path.stat()
                stamp.update(f"{stat.st_size}/{stat.st_mtime_ns}".encode())
    return fit,doc,stamp.hexdigest()


# //#GPT: Resolve the target from the saved server report, not from arbitrary client paths or values.
def save(cfg,req):
    token = req.get("report","")
    if not isinstance(token,str) or not re.fullmatch(r"outfit_[a-zA-Z0-9_-]+",token):
        return {"ok":False,"log":t("web.order_stale")}
    directory=Path(cfg["work_dir"])/"layer_scans"/token
    try:
        report=json.loads((directory/"report.json").read_bytes())
        proposal=report["advice"]
        undo=req.get("undo") is True
        fit,doc,stamp=sources(Path(req["rigged"]),report["selected"],proposal["item"])
        if not proposal["improved"] or stamp!=report.get("undoStamp" if undo else "stamp"):
            raise ValueError("Stale report")
        if undo and report["manual"] is None:
            doc.pop("layer",None)
        else:
            doc["layer"]=report["manual"] if undo else proposal["target"]
        expected=report["stamp" if undo else "undoStamp"]
        if sources(Path(req["rigged"]),report["selected"],proposal["item"],doc)[2]!=expected:
            raise ValueError("Invalid change")
        payload=json.dumps(doc,ensure_ascii=False,indent=1).encode()
        with NamedTemporaryFile(dir=fit.parent,delete=False) as f:
            temp=Path(f.name)
            f.write(payload)
        try:
            if sources(Path(req["rigged"]),report["selected"],proposal["item"])[2]!=stamp:
                raise ValueError("Concurrent edit")
            temp.replace(fit)
        finally:
            temp.unlink(missing_ok=True)
        return {"ok":True,"log":t("web.order_undone" if undo else "web.order_saved")}
    except (OSError,ValueError,TypeError,KeyError):
        return {"ok":False,"log":t("web.order_stale")}
