"""Visible layer intrusions in an isolated SF3D motion preview."""
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory, mkdtemp

import cv2
import numpy as np
from i18n import t
from wear_triangles import Posed, CaptureError

ROOT = Path(__file__).parent
SKIN = 8


# //#GPT: A projected pocket can close the silhouette under a belt. Require an
# actual tagged rim and a path to the exterior when only the pocket is removed.
def pocket_gap(mask, backing, outer, x, y, region, component):
    slots = backing[y:y+mask.shape[0],x:x+mask.shape[1],2]
    pouch = (mask != 0) & (slots == outer*8 - 2)
    if not pouch.any():
        return False
    rim = cv2.dilate(component.astype(np.uint8), np.ones((3,3),np.uint8)).astype(bool)
    if np.count_nonzero(rim & pouch[region]) < 2:
        return False
    if np.count_nonzero(rim & (slots[region] == outer*8 + 2) & (mask[region] != 0)) < 2:
        return False
    bare = np.pad(np.where(pouch, 0, mask).astype(np.uint8),1)
    cv2.floodFill(bare,None,(0,0),2,flags=8)
    return bool(np.all(bare[1:-1,1:-1][region][component] == 2))


# //#GPT: Enclosed islands only. Exposed hems and unconnected single pixels are not evidence.
def islands(ids, palette, depth=None, openings=None, cuts=None, skin_depth=None):
    for outer, info in palette.items():
        mask = (ids == outer).astype(np.uint8)
        x,y,w,h = cv2.boundingRect(mask)
        if not w:
            continue
        crop = np.pad(mask[y:y+h,x:x+w],1)
        cv2.floodFill(crop,None,(0,0),2,flags=8)
        inside = crop[1:-1,1:-1] == 0
        block = ids[y:y+h,x:x+w]
        for inner in np.unique(block[inside]):
            if inner != SKIN and (inner not in palette or palette[inner]["layer"] >= info["layer"]):
                continue
            # //#GPT: Use only a pass with the outer panel present and the inner item absent.
            backing = depth if inner == SKIN else None
            if cuts and openings is not None:
                lower = -np.inf if inner == SKIN else palette[inner]["layer"]
                level = max((k for k in cuts if lower < k <= info["layer"]), default=None)
                if level is not None:
                    backing = cuts[level]()
            patch = (inside & (block==inner)).astype(np.uint8)
            _, labels, stats, _ = cv2.connectedComponentsWithStats(patch, connectivity=8)
            # Classify before picking the largest. A gap and a real poke can coexist in one view.
            best = {}
            for label, row in enumerate(stats[1:], 1):
                left, top, width, height, size = map(int, row)
                if size < 4:
                    continue
                gap = False
                if backing is not None and openings is not None:
                    region = np.s_[top-1:top+height+1, left-1:left+width+1]
                    roi = backing[y+top-1:y+top+height+1, x+left-1:x+left+width+1]
                    front = None
                    surface = skin_depth if inner == SKIN else depth
                    if surface is not None:
                        front = surface[y+top-1:y+top+height+1, x+left-1:x+left+width+1]
                    belt = info.get("belt") or info.get("autoBelt")
                    component = labels[region] == label
                    pocket = (belt and inner != SKIN and
                              pocket_gap(mask[y:y+h,x:x+w], backing, outer, x,y,region,component))
                    gap = is_opening(component, block[region] == outer, roi, outer, front, inner,
                                     allow_straps=not belt, pocket=pocket)
                if gap not in best or size > best[gap]["pixels"]:
                    best[gap] = dict(outer=info["item"], inner=None if inner == SKIN else palette[inner]["item"],
                                     pixels=size, box=[x+left, y+top, width, height])
            if True in best:
                openings.append(best[True])
            if False in best:
                yield best[False]


# //#GPT: A tagged strap may frame an opening in front of the opposite wall of a limb.
# Require clearance on every ray. Skin and untagged plates retain the conservative test.
def is_opening(component, outer_mask, depth, outer, front=None, inner=SKIN, *, allow_straps=True, pocket=False):
    rim = cv2.dilate(component.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool) & outer_mask
    if not rim.any():
        return False
    pixels = depth.astype(np.int32)
    ids = (pixels[:, :, 2] + 4) // 8
    z = ((pixels[:, :, 1] + 2) // 4) * 64 + (pixels[:, :, 0] + 2) // 4
    if not np.all(ids[rim] == outer) or z[rim].min() <= 1 or z[rim].max() >= 4094:
        return False
    behind = component & (pixels != 0).any(axis=2)
    if not behind.any():
        return True
    # A distant item behind an opening is valid too. Magenta marks unsupported materials.
    if ids[behind].min() < 1 or ids[behind].max() > 26 or z[behind].max() >= 4094:
        return False
    # Compare the closest backing pixel to the farthest rim, with 2.5% of character height in reserve.
    if front is None or (inner == SKIN and z[behind].min() > z[rim].max() + 52):
        return bool(z[behind].min() > z[rim].max() + 52)
    strap = np.count_nonzero(pixels[:, :, 2][rim] == outer*8 + 2)
    pixels = front[behind].astype(np.int32)
    visible = ((pixels[:, 1]+2)//4)*64 + (pixels[:, 0]+2)//4
    separation = z[behind] - visible
    if not np.all((pixels[:, 2]+4)//8 == inner) or visible.min() <= 1:
        return False
    closest = separation.min()
    # //#GPT: A recessed view through a visor or between panels. Require the
    # entire exposed patch behind the front rim, and every backing ray farther
    # away still. Mixed foreground contacts, belts and skin stay conservative.
    if allow_straps and inner != SKIN and closest > 20 and behind.sum() == component.sum():
        if visible.min() > z[rim].max() + 20 and z[behind].min() > visible.max() + 20:
            return True
    # Keep ambiguous contacts, even at an attachment. Only a clear opening
    # or a distant opposite wall can pass the additional topology check.
    if pocket and inner != SKIN and closest > 20 and np.all(ids[behind] == outer):
        if behind.sum() < component.sum() or np.median(separation) > 32:
            return True
    if allow_straps and inner != SKIN and strap >= 2 and closest > 12 and np.all(ids[behind] == outer):
        # Depth is quantized in 1/2048 heights. Require ~0.6% at the closest ray
        # and either open sky or twice that clearance over most of the aperture.
        # A tiny exposed strap fragment beside hardware needs stronger evidence.
        if strap * 4 >= rim.sum():
            if behind.sum() * 4 <= component.sum() * 3 or np.median(separation) > 24:
                return True
        elif closest > 24 and np.median(separation) > 52:
            return True
    return bool(z[behind].min() > z[rim].min() + 32
                and closest > 32 and np.median(separation) > 52)


# //#GPT: Reject unreadable frames rather than silently reporting zero hits.
def read_image(path):
    img = cv2.imdecode(np.fromfile(path,dtype=np.uint8),cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(str(path))
    return img


def decode(img):
    levels = ((img.astype(np.uint16)+64)//128).astype(np.uint8)
    b,g,r = cv2.split(levels)
    return r*9+g*3+b


# //#GPT: Save an annotated view and a magnified crop for the strongest example of each pair.
def annotate(folder, out, hit):
    image = read_image(folder / ("%03d.png" % hit.pop("index")))
    x,y,w,h = hit["box"]
    for line in hit.pop("_segments", []):
        a, b = np.rint(line).astype(int)
        cv2.line(image, tuple(a), tuple(b), (36, 44, 255), 1, cv2.LINE_AA)
    radius = max(55,w,h)
    cx,cy = x+w//2,y+h//2
    crop = image[max(0,cy-radius):cy+radius,max(0,cx-radius):cx+radius].copy()
    cv2.rectangle(image,(x-6,y-6),(x+w+5,y+h+5),(0,0,0),5)
    cv2.rectangle(image,(x-6,y-6),(x+w+5,y+h+5),(0,170,255),2)
    for key,mat in (("view",image),("crop",crop)):
        path = out.with_name(out.name+"_"+key+".png")
        cv2.imencode(".png",mat)[1].tofile(path)
        hit[key] = str(path)


# //#GPT: Lazy load only the extra depth passes needed by enclosed pairs in this view.
def depth_cuts(folder, index, levels, shape):
    cache = {}

    def read(n):
        if n not in cache:
            image = read_image(folder/f"{index:03d}_cut{n}.png")
            if image.shape[:2] != shape:
                raise ValueError(t("web.scan_incomplete"))
            cache[n] = image
        return cache[n]

    return {level: (lambda n=n: read(n)) for n, level in enumerate(levels)}


# //#GPT: Keep likely gaps in the report without using them for layer advice.
# //#GPT: Add local triangle confirmation without hiding unresolved projection alerts.
def summarize(folder, out, selected, kinds=None):
    data = json.loads((folder/"scan.json").read_bytes())
    palette = {int(k):v for k,v in data["palette"].items()}
    frames = data["frames"]
    if not frames or {v["item"] for v in palette.values()} != set(selected):
        raise ValueError(t("web.scan_incomplete"))
    # //#GPT: Keep projection alerts, but distinguish confirmed physical crossings.
    posed = Posed(folder,palette) if (folder/"triangles.json").exists() else None
    checked = []
    best, visible, counts = {}, set(), {}
    cropped = flagged = gap_views = 0
    for i,frame in enumerate(frames):
        ids = decode(read_image(folder/f"{i:03d}_id.png"))
        found = set(np.unique(ids)) & palette.keys()
        if not found or not (folder/f"{i:03d}.png").is_file():
            raise ValueError(t("web.scan_incomplete"))
        visible.update(palette[k]["item"] for k in found)
        cropped += int(bool(ids[[0,-1]].any() or ids[:,[0,-1]].any()))
        depth = read_image(folder/f"{i:03d}_depth.png") if data.get("depth") == 1 else None
        if depth is not None and depth.shape[:2] != ids.shape:
            raise ValueError(t("web.scan_incomplete"))
        openings = []
        cuts = depth_cuts(folder, i, data.get("cuts", []), ids.shape)
        skin = read_image(folder/f"{i:03d}_front.png") if data.get("skinDepth") else None
        if skin is not None and skin.shape[:2] != ids.shape:
            raise ValueError(t("web.scan_incomplete"))
        hits = list(islands(ids, palette, depth, openings, cuts, skin))
        if posed is not None:
            for hit in hits:
                geometry = posed.inspect(i,hit,len(ids),skin if hit["inner"] is None else depth)
                hit["_segments"] = geometry.pop("lines", [])
                hit["trianglePairs"] = geometry["segments"]
                hit["crossingLengthMm"] = geometry["length"]
                checked.append(dict(index=i,**{k:v for k,v in hit.items() if k!="_segments"}))
        flagged += int(bool(hits))
        gap_views += int(bool(openings))
        for hit in openings:
            hit["opening"] = True
        for hit in hits + openings:
            key = hit["outer"],hit["inner"],hit.get("opening", False)
            counts[key] = counts.get(key,0)+1
            if key not in best or hit["pixels"]>best[key]["pixels"]:
                best[key] = dict(hit,**frame,index=i)
    # //#GPT: Preserve the actual runtime layer order and count repeated views separately.
    layers = {v["item"]:v["layer"] for v in palette.values()}
    for key,hit in best.items():
        hit.update(count=counts[key],outerLayer=layers[key[0]],innerLayer=layers.get(key[1]))
    hits = sorted(best.values(),key=lambda h:(h["inner"] is None,-h["pixels"]))
    for i,hit in enumerate(hits):
        annotate(folder,out/str(i),hit)
    openings = [h for h in hits if h.get("opening")]
    hits = [h for h in hits if not h.get("opening")]
    # //#GPT: Keep automatic layers separate from saved manual settings.
    auto_belts = {v["item"]:v["layer"] for v in palette.values() if v.get("autoBelt")}
    result = dict(openings=openings, openingViews=gap_views, layers=layers, autoBelts=auto_belts,
                  views=len(frames),clips=len({r["clip"] for r in frames}),cropped=cropped,
                  flagged=flagged,hits=hits,selected=sorted(selected),unseen=sorted(set(selected)-visible))
    if posed is not None:
        result.update(triangleChecks=checked,crossingViews=len({v["index"] for v in checked if v["trianglePairs"]}))
        if kinds:
            from wear_overlaps import classify
            result["joints"] = classify(posed,frames,kinds,checked,read_image)
    (out/"report.json").write_bytes(json.dumps(result,ensure_ascii=False).encode())
    return result

# //#GPT: Reuse the motion adjustments. Scratch renders never enter the exported character folder.
def capture(cfg, preview, selected, root, extra=(), example=None):
    project = Path(preview["project"])
    with TemporaryDirectory(dir=root) as tmp:
        args = [cfg["godot_exe"],"--path",str(project),"--disable-vsync","--resolution","1050x1050","--position","-2200,-2200",
                "--audio-driver","Dummy","--script","res://sf3d_layer_scan.gd","--",tmp,*preview["flags"],*extra]
        if (project/"sf3d_tri_capture.gd").exists(): args.append("--triangles")
        proc = subprocess.run(args,capture_output=True,timeout=420,encoding="utf-8",errors="replace",
                              creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        if proc.returncode or "LAYER_SCAN_OK" not in proc.stdout:
            raise RuntimeError(t("web.scan_incomplete")+" "+proc.stderr[-400:])
        folder = Path(tmp)
        frames = json.loads((folder/"scan.json").read_bytes())["frames"]
        out = Path(mkdtemp(dir=root,prefix="outfit_"))
        try:
            result = summarize(folder,out,selected,json.loads((project/"kinds.json").read_bytes()))
        except CaptureError as exc:
            (folder/"triangles.json").rename(folder/"invalid_triangles.json")
            result = summarize(folder,out,selected)
            result["triangleError"] = str(exc)
        if example:
            index = next(i for i,f in enumerate(frames) if all(f[k]==example[k] for k in ("clip","frame","yaw")))
            shutil.copyfile(folder/f"{index:03d}.png",out/"after.png")
            result["after"] = str(out/"after.png")
        return out, result, frames

# //#GPT: Compare the same sampled poses, changing only a single layer in the second process.
def run(cfg, req, progress=None):
    import wear_motion
    import wear_files as wf
    selected = req.get("selected")
    if (not isinstance(selected,list) or not 1 <= len(selected) <= 24
            or not all(isinstance(s,str) and s for s in selected) or len(set(selected)) != len(selected)):
        raise ValueError(t("web.scan_count"))
    # //#GPT: Editor scans diagnose the whole selection but trial only pairs involving the edited item.
    focus = req.get("focus")
    if focus is not None and focus not in selected:
        raise ValueError(t("web.order_stale"))
    import wear_layer_advice as advice
    import logging
    rigged = Path(req["rigged"])
    try:
        initial = advice.sources(rigged,selected)[2]
    except (OSError,ValueError,TypeError):
        initial = None
    if progress: progress(t("web.auto_prepare"))
    preview = wear_motion.preview(cfg,req,open_window=False)
    project = Path(preview["project"])
    for name in ("sf3d_qa_probe.gd","sf3d_layer_scan.gd","sf3d_tri_capture.gd"):
        shutil.copy2(ROOT/"godot"/name,project/name)
    root = Path(cfg["work_dir"]).resolve()/"layer_scans"
    root.mkdir(exist_ok=True,parents=True)
    if progress: progress(t("web.auto_verify"))
    out,result,frames = capture(cfg,preview,selected,root)
    kinds = json.loads((project/"kinds.json").read_bytes())
    # //#GPT: Test physical clearance first, then evaluate layer order against the winning geometry.
    import wear_feedback
    out,result,frames = wear_feedback.verify(cfg,req,preview,root,(out,result,frames),kinds,capture,progress)
    if focus:
        result["focus"] = focus
    trial = advice.candidate(result,kinds)
    if trial:
        if progress: progress(t("web.auto_trial"))
        hit,level = trial
        flags = ["--scan-item="+hit["inner"],"--scan-layer="+str(level)]
        try:
            _,other,replay = capture(cfg,preview,selected,root,flags,hit)
            if frames != replay:
                raise ValueError("Mismatched frames")
            result["advice"] = advice.compare(result,other,hit,level)
        except (ValueError,OSError,RuntimeError,StopIteration,subprocess.TimeoutExpired) as exc:
            logging.warning("SF3D layer trial skipped: %s",exc)
            result["trialFailed"] = True
    if result.get("advice",{}).get("improved"):
        try:
            fit,doc,stamp = advice.sources(rigged,selected,hit["inner"])
            if stamp==initial and wf.layer_value(fit.with_suffix("").with_suffix(".glb")) == hit["innerLayer"]:
                updated = dict(doc,layer=level)
                undo = advice.sources(rigged,selected,hit["inner"],updated)[2]
                result.update(report=out.name,stamp=stamp,undoStamp=undo,manual=doc.get("layer"))
        except (OSError,ValueError,TypeError):
            pass
    # //#GPT: Bind pose links to the finished project and the exact selection.
    import wear_review
    if initial is None or advice.sources(rigged,selected)[2] != initial:
        raise ValueError(t("web.order_stale"))
    result.update(report=out.name, sourceStamp=initial, projectStamp=wear_review.stamp(project),
                  projectName=project.name, flags=preview["flags"], fit=preview.get("fit",{}))
    result["strength"] = req.get("strap_strength",100)
    feedback = project/wear_feedback.FILE
    if feedback.exists():
        plan = json.loads(feedback.read_bytes())
        result["feedback"] = sorted(plan["axes"])
        if "feedbackBefore" in result:
            cache = wear_feedback.cache_path(Path(cfg["work_dir"])/"motion_fit",project,selected,result["strength"],
                                             "--novolume" not in preview["flags"])
            wear_feedback.save(cache, plan)
    result["log"] = t("web.scan_summary",result["views"],result["flagged"])
    (out/"report.json").write_bytes(json.dumps(result,ensure_ascii=False).encode())
    return result
