"""Experimental motion-fit previews. Only the isolated wardrobe receives new masks."""
import json
from pathlib import Path
import subprocess
from i18n import t
import wear_files as wf
from wear_qa_inputs import signature


# //#GPT: run the existing checker against each selected opaque shell, then launch an isolated preview.
def preview(cfg, req, open_window=True):
    import landmarks as lm
    rigged = Path(req["rigged"])
    selected = req.get("selected")
    if not isinstance(selected, list):
        raise ValueError(t("web.motion_empty"))
    pieces = [p for p in wf.pieces(rigged) if p.stem in selected]
    shells = [p for p in pieces if wf.fitted_kind(p) in ("cuirass", "footwear") and not wf.open_shoe(p)]
    flex = [p for p in pieces if wf.fitted_kind(p) in ["hauberk","undercloth","trousers","skirt","tassets","bracer","rerebrace","elbow","greave","cuisse","poleyn"]]
    if (not shells and not flex) or len({wf.fitted_kind(p) for p in shells}) != len(shells):
        raise ValueError(t("web.motion_empty"))
    root = Path(cfg["work_dir"]) / "motion_fit"
    local = dict(cfg, work_dir=str(root))
    slug = lm._slug(lm._stem(rigged))
    work = root / "checks" / slug
    work.mkdir(parents=True, exist_ok=True)
    anim = lm._animated_model(cfg, rigged, Path(cfg["work_dir"]) / "wardrobe" / slug)
    checks = {}
    versions = {p: signature(cfg, rigged, p) for p in shells}
    for p in shells:
        source = p.with_suffix(".mask.json")
        job = {"piece": str(p), "character": str(anim), "mask": str(source), "shots": False,
               "motion": wf.fitted_kind(p), "step": 1, "out": str(work / (p.stem + ".qa.json"))}
        job["inputs"] = versions[p]
        path = work / (p.stem + ".job.json")
        try:
            previous = json.loads(path.read_bytes())
            cached = json.loads(Path(job["out"]).read_bytes())
            if previous == job and cached.get("inputs") == versions[p] and cached.get("clips") and "interior" in cached:
                checks[p.stem] = cached["interior"]
                continue
        except (OSError, ValueError, AttributeError):
            pass
        path.write_text(json.dumps(job), encoding="utf-8")
        command = [cfg.get("blender_exe") or lm._P.blender(), "-b", "--factory-startup", "-P",
                   str(Path(__file__).with_name("blender_wear_qa.py")), "--", str(path)]
        run = subprocess.run(command, capture_output=True, timeout=7200, encoding="utf-8", errors="replace",
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        (work / (p.stem + ".log")).write_text(run.stdout + run.stderr, encoding="utf-8")
        if run.returncode or "WEAR_QA_OK " not in run.stdout:
            raise RuntimeError(t("ag.failed") + (run.stdout + run.stderr)[-900:])
        result = json.loads(Path(job["out"]).read_bytes())
        if not result["clips"]:
            raise RuntimeError(t("web.motion_no_clips"))
        checks[p.stem] = result["interior"]
    if any(signature(cfg, rigged, p) != versions[p] for p in shells):
        raise RuntimeError(t("web.eq_qa_stale"))
    result = lm.wardrobe(local, rigged, open_window=open_window, selected=selected, interior=checks,
                         motion_source=anim)
    if not checks:
        return result
    result["log"] = t("web.motion_done", ", ".join(f"{k} ({len(v)})" for k, v in checks.items())) + " " + result["log"]
    return result
