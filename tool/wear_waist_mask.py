"""Reversible overlap of a closed mail waist over trousers in a fitted outfit."""
import numpy as np


# //#GPT: Only consider a continuous band. Keep the fly and both leg openings intact.
def covered_band(cloth, shell, joints):
    width = np.linalg.norm(np.subtract(joints["leftupleg"],joints["rightupleg"]))
    if not np.isfinite(width) or width < .001:
        return []
    def local(points):
        q = (points-joints["hips"])/width
        angle = np.arctan2(q[:,0], q[:,2])
        return q, np.floor((angle%(2*np.pi))*24/(2*np.pi)).astype(int)
    outer, sectors = local(shell)
    q, bins = local(cloth)
    keep = (q[:,1] > -.23) & (q[:,1] < .28) & (q[:,2] < .16)
    if not keep.any():
        return []
    distance = np.linalg.norm(q[:,[0,2]],axis=1)
    for key in range(24):
        zone = outer[sectors == key]
        if len(zone) < 24:
            return []
        low, high = np.percentile(zone[:,1],[2,98])
        if low > -.30 or high < .35:
            return []
        # Don't bridge a cut-out or a missing strip between the belt and the mail.
        if not np.histogram(zone[:,1], bins=np.linspace(-.27,.32,9))[0].all():
            return []
        radius = np.percentile(np.linalg.norm(zone[:,[0,2]],axis=1),95)
        keep &= (bins != key) | (distance < radius+.08)
    return np.unique(np.rint(cloth[keep]*1000).astype(int),axis=0).tolist()


# //#GPT: Use the existing conditional layer mask. Removing the waist piece restores the original garment.
def append_masks(layers, project):
    import json
    import logging
    import wear_files as wf
    from wear_rim_fit import geometry

    path = project/"under.json"
    by_kind = {}
    for item, level in layers:
        by_kind.setdefault(wf.fitted_kind(item),[]).append((item,level))
    if len(by_kind.get("brayette",[])) != 1:
        return
    outer, level = by_kind["brayette"][0]
    if outer.with_suffix(".clearance.json").exists():
        return
    try:
        data = json.loads(path.read_bytes())
        shell, bones = geometry(outer)
        for kind in ("trousers","undercloth"):
            for item, inner in by_kind.get(kind,[]):
                if inner >= level or item.with_suffix(".clearance.json").exists():
                    continue
                cloth, joints = geometry(item)
                if any(np.linalg.norm(joints[k]-bones[k]) > .001 for k in ("leftupleg","rightupleg","hips")):
                    continue
                rows = covered_band(cloth,shell,bones)
                if rows:
                    data.setdefault(item.stem,{}).setdefault(outer.stem,[]).extend(rows)
                    logging.info("SF3D waist overlap %s under %s: %d points",item.stem,outer.stem,len(rows))
        path.write_bytes(json.dumps(data,separators=(",",":")).encode())
    except (ValueError,TypeError,KeyError,IndexError,OSError,np.linalg.LinAlgError) as exc:
        logging.warning("SF3D waist overlap skipped: %s",exc)
