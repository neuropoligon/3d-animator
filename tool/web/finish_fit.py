"""Stage geometry changes separately from the already usable improved copy."""

import shutil
from finish_correction import read, apply_correction


# //#GPT: compare the same body samples, clips, frames and parts, including the rest pose.
def assess(report):
    before, after = report["before"], report["after"]
    if not before or len(before) != len(after) or any(x[:3] != y[:3] for x, y in zip(before, after)):
        raise ValueError("Motion sample mismatch")
    a, b = [sum(r[3] for r in rows) for rows in (before, after)]
    da, db = [sum(r[4] for r in rows) for rows in (before, after)]
    worse = sum(y[3] > x[3] for x, y in zip(before, after))
    ok = report["valid"] and a > 0 and b < a * 0.99 and db < da
    for j in {x[2] for x in before}:
        for col in (3, 4):
            p, q = [[row[col] for row in rows if row[2] == j] for rows in (before, after)]
            ok &= sum(q) <= sum(p) and max(q) <= max(p)
    for x, y in zip(before, after):
        # Never increase the count in any sampled pose. Bound the depth sum separately.
        ok &= y[3] <= x[3] and y[4] <= x[4] * 1.05 + 0.1
    return dict(
        accepted=ok,
        before=a,
        after=b,
        worse=worse,
        poses=len({tuple(x[:2]) for x in before}),
        maxMm=round(report["maximum"], 3),
    )


# //#GPT: calculate new coverage from the previous geometry and its final mask.
def stage(t, folder, blender, worker):
    summary = assess(read(folder / "geometry.json"))
    if not summary["accepted"]:
        return None
    worker(t, folder, "fit_export")
    dest = folder / "fitted"
    dest.mkdir()
    for origin, target in [
        ("fit.glb", "result.glb"),
        ("result.glb", "source.glb"),
        ("result.mask.json", "source.mask.json"),
        ("body.glb", "body.glb"),
        ("clips.json", "clips.json"),
    ]:
        shutil.copyfile(folder / origin, dest / target)
    blender(t, dest, "mask")
    (dest / "body_mask.json").replace(dest / "result.mask.json")
    blender(t, dest, "motion")
    report = read(dest / "motion.json")
    previous = read(folder / "motion.json")
    if (
        report["poses"] != previous["poses"]
        or report["flagged"] > previous["flagged"]
        or report["correction"]["facesAfter"] > previous["correction"]["facesAfter"]
    ):
        return None
    info = dict(maskStats=read(dest / "mask_stats.json"))
    apply_correction(dest, info, report)
    info["motion"] = {k: report[k] for k in ("clips", "poses", "flagged", "rest", "tested")}
    info["motion"]["worst"] = next(iter(report["hits"]), None)
    info["fit"] = summary
    return info


# //#GPT: replace outputs only once all stages succeed. Roll back even partial file swaps.
def publish(folder, updates):
    dest = folder / "fitted"
    files = {name: dest / name for name in ("result.glb", "result.mask.json", "motion.json")}
    if updates["correction"]["restored"]:
        files["rest.mask.json"] = dest / "rest.mask.json"
    if (folder / "edit.obj").is_file():
        files.update({"edit.obj": folder / "fit.obj", "piece/mesh.npz": folder / "fit_mesh.npz"})
    backup = folder / "before_fit"
    backup.mkdir()
    for name in files:
        if (folder / name).is_file():
            (backup / name).parent.mkdir(exist_ok=True)
            shutil.copyfile(folder / name, backup / name)
    try:
        for name, path in files.items():
            path.replace(folder / name)
    except Exception:
        for name in files:
            if (backup / name).exists():
                shutil.copyfile(backup / name, folder / name)
        raise


# //#GPT: an optional fit failure leaves the improved skinned GLB available.
def correct(t, folder, stats, blender, worker):
    if stats.get("motionStatus") != "motionReady":
        return
    stats["fitStatus"] = "fitFailed"
    try:
        blender(t, folder, "fit")
        updates = stage(t, folder, blender, worker)
        if updates is None:
            stats["fitStatus"] = "fitKept"
            return
        t.check()
        publish(folder, updates)
        stats.update(updates, fitStatus="fitReady")
    except Exception as exc:
        t.check()
        t.set_lines([*t.lines, "MOTION_FIT " + repr(exc)])
