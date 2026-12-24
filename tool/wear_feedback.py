"""Try bounded clearance on prepared outfits. Only verified plans reach preview and export."""
import hashlib
import json
import logging
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile

import numpy as np

FILE = "fit_feedback.json"


# //#GPT: Bind to the actual animated character, selected baked meshes and their masks, not item names alone.
# //#GPT: Invalidate feedback when knee or thigh clearance changes.
def cache_path(root, project, selected, strength, volume=True):
    digest = hashlib.sha256(json.dumps([sorted(selected), strength, volume, 1]).encode())
    paths = [project/name for name in ("character.glb", "sf3d_equip.gd", "sf3d_wardrobe.gd",
                                      "sf3d_joints.gd", "sf3d_knee.gd", "sf3d_buckle.gd", "sf3d_thigh_support.gd", "sf3d_band.gd", "sf3d_arm_rim.gd", "sf3d_press.gd", "sf3d_edges.gd", "sf3d_mount.gd", "sf3d_contact.gd", "sf3d_pouch.gd", "sf3d_mail_support.gd", "sf3d_rise_skin.gd", "sf3d_head_clearance.gd", "sf3d_collar.gd",
                                      "sf3d_mantle.gd", "sf3d_mantle_grid.gd", "sf3d_mantle_fit.gd", "sf3d_waist_overlap.gd", "sf3d_sleeve.gd", "sf3d_lining.gd", "head_fit.json", "thigh_fit.json")]
    for item in sorted(selected):
        paths.extend(project/("wear_"+item+ext) for ext in (".glb",".mask.json",".clearance.json",".weld.json",".cloth.json"))
    for path in paths:
        digest.update(path.name.encode())
        if path.is_file():
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    for name in ("layers","kinds","buckles","belt_layers"):
        path = project/(name+".json")
        if path.is_file():
            data = json.loads(path.read_bytes())
            digest.update(json.dumps({k:v for k,v in data.items() if k in selected or
                                      Path(k).stem.removeprefix("wear_") in selected},sort_keys=True).encode())
    return Path(root)/"feedback"/(digest.hexdigest()+".json")


# //#GPT: Restore only the last verified complete fit. Never carry data from another selection.
def restore(root, project, selected, strength, volume=True):
    target = project/FILE
    target.unlink(missing_ok=True)
    if not selected or not (Path(root)/"feedback").is_dir():
        return
    path = cache_path(root,project,selected,strength,volume)
    if path.is_file():
        try:
            plan = json.loads(path.read_bytes())
            if plan["items"] == sorted(selected) and set(plan["axes"]) <= set(selected):
                target.write_bytes(json.dumps(plan,allow_nan=False).encode())
        except (ValueError,TypeError,KeyError,OSError) as exc:
            logging.warning("Invalid motion feedback: %s",exc)


# //#GPT: Cache the verified plan only after checking that the original outfit is unchanged.
def persist(cfg,project,selected,result,preview):
    feedback = project/FILE
    if feedback.exists():
        plan = json.loads(feedback.read_bytes())
        result["feedback"] = sorted(plan["axes"])
        if "feedbackBefore" in result:
            cache = cache_path(Path(cfg["work_dir"])/"motion_fit",project,selected,result["strength"],
                                             "--novolume" not in preview["flags"])
            save(cache, plan)


def save(path, plan):
    path.parent.mkdir(parents=True,exist_ok=True)
    with NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(json.dumps(plan,allow_nan=False).encode())
    Path(f.name).replace(path)


# //#GPT: Compare the same camera samples, never accept a new conflict or a disappearing item.
def better(before, after):
    if (after["unseen"] or after["cropped"] > before["cropped"] or
            after["flagged"] > before["flagged"] or before["views"] != after["views"]):
        return False
    # A second, unrelated alert can keep the same frame flagged after a confirmed fix.
    if (after["flagged"] == before["flagged"] and
            after.get("crossingViews",np.inf) >= before.get("crossingViews",0)):
        return False
    # //#GPT: Do not trade fewer silhouettes for new confirmed crossings.
    if "triangleChecks" in before:
        def confirmed(report):
            return {(h["index"],h["outer"],h["inner"]) for h in report["triangleChecks"] if h["trianglePairs"]}
        if "triangleChecks" not in after or not confirmed(after).issubset(confirmed(before)):
            return False
    if before.get("joints"):
        def resolved(report):
            return {(j["outer"],j["inner"],p["index"]) for j in report.get("joints",[])
                    for p in j["poses"] if p["status"] in ("covered","clear")}
        if not resolved(before).issubset(resolved(after)):
            return False
    old = {(h["outer"],h["inner"]): h for h in before["hits"]}
    for hit in after["hits"]:
        previous = old.get((hit["outer"],hit["inner"]))
        if not previous or hit["count"] > previous["count"] or hit["pixels"] > previous["pixels"]:
            return False
    return True

# //#GPT: Use local bone lengths, with a hard cap. Don't expand a lone boot or push a thigh into the leg.
def propose(project, result, kinds, focus):
    from wear_rim_fit import geometry
    axes = {}
    for hit in result["hits"]:
        item = hit["outer"]
        if "triangleChecks" in result and not any(
                h["outer"]==item and h["inner"]==hit["inner"] and h["trianglePairs"]
                for h in result["triangleChecks"]):
            continue
        if item in axes or (focus and focus not in (item,hit["inner"])):
            continue
        if kinds.get(item) == "footwear" and hit["inner"] is None and any(kinds.get(x) == 'greave' for x in result['selected']):
            sides, start, end, rate = ["left","right"], "leg", "foot", .0023
        elif hit["count"] < 2:
            continue
        elif kinds.get(item) == "belt" and kinds.get(hit["inner"]) in ("cuirass","torso"):
            sides, start, end, rate = [""], "hips", "neck", .015
        elif hit.get("trianglePairs") and kinds.get(item)=="cuisse" and kinds.get(hit["inner"])=="trousers":
            sides, start, end, rate = ["left","right"], "upleg", "leg", .007
        elif hit.get("trianglePairs") and kinds.get(item)=="rerebrace" and kinds.get(hit["inner"])=="undercloth":
            sides, start, end, rate = ["left","right"], "arm", "forearm", .006
        elif kinds.get(item) == "greave" and hit["inner"] is None:
            sides, start, end, rate = ["left","right"], "leg", "foot", .009
        else:
            continue
        _, joints = geometry(project/("wear_"+item+".glb"))
        rows = []
        for side in sides:
            if side+start not in joints or side+end not in joints:
                continue
            origin = joints[side+start]
            axis = joints[side+end] - origin
            length = float(np.linalg.norm(axis))
            if length > .001 and np.isfinite(length):
                gap = min(.005, max(.0001, round(length*rate*2000)/2000))
                rows.append([*origin.tolist(),*(axis/length).tolist(),gap])
        if rows:
            axes[item] = rows
    return dict(items=sorted(result["selected"]),axes=axes)


# //#GPT: Prefer the smallest verified local adjustment. Keep unrelated legacy trials independent.
def verify(cfg, req, preview, root, baseline, kinds, capture, progress):
    from i18n import t
    project = Path(preview["project"])
    target = project/FILE
    _, result, frames = baseline
    if target.exists() or not result["hits"] or result["unseen"] or not req.get("strap_strength",100):
        return baseline
    keep = False
    try:
        import wear_arm_motion as arm
        focus = req.get("focus")
        options = list(arm.candidates(project,result,kinds,focus))
        legacy = propose(project,result,kinds,focus)
        if options:
            result["armLimit"] = options[0]["plates"]
            for item in options[0]["plates"]:
                legacy["axes"].pop(item,None)
        if legacy["axes"]:
            options.append(legacy)
        for plan in options:
            if progress:
                progress(t("web.feedback_trial"))
            target.write_bytes(json.dumps(plan,allow_nan=False).encode())
            trial = capture(cfg,preview,req["selected"],root)
            _, after, replay = trial
            if (frames == replay and better(result,after) and
                    (plan is legacy or arm.improved(result,after,plan,kinds))):
                after["feedbackBefore"] = result["flagged"]
                if plan is not legacy:
                    after["confirmedBefore"] = result["crossingViews"]
                elif result.get("armLimit"):
                    after["armLimit"] = result["armLimit"]
                keep = True
                logging.info("Verified motion correction %s",list(plan["axes"]))
                return trial
            logging.info("Rejected clearance trial %s -> %s", result["flagged"],after["flagged"])
    except (ImportError,ValueError,TypeError,KeyError,IndexError,OSError,RuntimeError,subprocess.TimeoutExpired) as exc:
        logging.warning("Motion feedback skipped: %s",exc)
    finally:
        if not keep:
            target.unlink(missing_ok=True)
    return baseline
