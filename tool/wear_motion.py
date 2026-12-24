"""Experimental motion-fit previews. Only the isolated wardrobe receives new masks."""
import json
from pathlib import Path
import subprocess
from i18n import t
import wear_files as wf
import wear_hem
from wear_qa_inputs import signature


# //#GPT: use fresh copies for every motion preview, avoiding cumulative belt adjustments.
def prepare_tracks(project, pieces, interior, selected, strap_strength=100):
    import logging
    import shutil
    # //#GPT: reset even when switched off. Reusing the previous preview would accumulate weight edits.
    # //#GPT: Pair-specific rim offsets are shared by motion preview and portable export.
    import wear_rim_fit
    wear_rim_fit.prepare(project, pieces, selected)
    # //#GPT: The portable project and preview consume the same baked thigh pivots.
    import wear_thigh_fit
    wear_thigh_fit.prepare(project, pieces, selected)
    report = {}
    jobs = []
    for piece in pieces:
        kind = wf.fitted_kind(piece)
        if kind not in ("cuirass","pauldron","footwear","hauberk","helmet","coif","pelerine") or piece.stem not in (selected or []):
            continue
        dest = project / ("wear_" + piece.name)
        if piece.resolve() == dest.resolve():
            raise ValueError("Expected an isolated motion preview")
        shutil.copy2(piece, dest)
        # //#GPT: Relax mail across the shoulder before the preview and portable export diverge.
        if kind in ("coif","pelerine"):
            try:
                import wear_mantle
                count = wear_mantle.prepare(piece, dest)
                if count:
                    logging.info("SF3D mantle %s: %d vertices",piece.stem,count)
            except (ImportError,ValueError,IndexError,KeyError,TypeError,OSError) as exc:
                shutil.copy2(piece,dest)
                logging.warning("SF3D mantle skipped for %s: %s",piece.stem,exc)
            continue
        # //#GPT: The aventail follows the torso at its lower edge, separate from the rigid helmet.
        if kind == "helmet":
            if not piece.with_suffix(".clearance.json").exists():
                try:
                    import wear_helmet_mail
                    count = wear_helmet_mail.prepare(piece,dest)
                    if count:
                        logging.info("SF3D helmet mail %s: %d vertices",piece.stem,count)
                except (ImportError,ValueError,IndexError,KeyError,TypeError,OSError) as exc:
                    shutil.copy2(piece,dest)
                    logging.warning("SF3D helmet mail skipped for %s: %s",piece.stem,exc)
            continue
        # //#GPT: Bake the same long-mail weights for the checked wardrobe and the portable project.
        if kind == "hauberk":
            try:
                wear_hem.prepare(piece,dest,long_mail=True)
            except (ImportError,ValueError,IndexError,KeyError,TypeError,OSError) as exc:
                shutil.copy2(piece,dest)
                logging.warning("SF3D long mail skipped for %s: %s",piece.stem,exc)
            continue
        if kind == "cuirass" and piece.stem in interior:
            try:
                import wear_belt_fit
                from tempfile import TemporaryDirectory
                with TemporaryDirectory() as temp:
                    source = wear_hem.prepared(piece, Path(temp) / piece.name)
                    if source != piece:
                        shutil.copy2(source, dest)
                    wear_belt_fit.prepare(source, dest)
            except (ImportError, ValueError, IndexError, KeyError, OSError) as exc:
                logging.warning("SF3D belt fit skipped for %s: %s", piece.stem, exc)
        # //#GPT: Use the same elbow clearance for collision tracks and the rendered copy.
        if kind == "pauldron":
            try:
                import wear_elbow_fit
                wear_elbow_fit.prepare(dest)
            except (ImportError, ValueError, IndexError, KeyError, TypeError, OSError) as exc:
                shutil.copy2(piece, dest)
                if piece.with_suffix(".mask.json").is_file():
                    shutil.copy2(piece.with_suffix(".mask.json"), dest.with_suffix(".mask.json"))
                logging.warning("SF3D elbow fit skipped for %s: %s", piece.stem, exc)
        jobs.append((piece,dest,kind))
    # Bake arm/head tracks against the unchanged collision hull. Skin weights alter
    # torso sample membership, even when every plate vertex stays in place.
    for target, kind, names in [("arm", "cuirass", interior), ("head", "pauldron", selected)]:
        output = project / (target + "_fit.json")
        output.unlink(missing_ok=True)
        items = [p for p in pieces if p.stem in (names or []) and wf.fitted_kind(p) == kind]
        if len(items) != 1:
            continue
        piece = items[0]
        if target == "head":
            # //#GPT: Split only the collision copy here. Painted zones still need original indices.
            import wear_shoulders
            dest = project / ("wear_" + piece.name)
            try:
                split = wear_shoulders.separate(dest)
            except (ValueError, KeyError, TypeError, IndexError, OSError, AttributeError) as exc:
                logging.warning("SF3D shoulder split skipped: %s", exc)
                split = False
            try:
                _bake_tracks(project, piece, target, output)
            finally:
                if split:
                    shutil.copy2(piece, dest)
        else:
            # //#GPT: validate only against the bracers in this outfit.
            bracers = [project / ("wear_" + p.name) for p in pieces
                       if p.stem in (selected or []) and wf.fitted_kind(p) == "bracer"]
            _bake_tracks(project, piece, target, output, bracers)
    for piece,dest,kind in jobs:
        if strap_strength:
            try:
                import wear_fasteners
                report[piece.stem] = wear_fasteners.prepare(dest,kind,strap_strength/100)
                import wear_zones
                report[piece.stem].update(wear_zones.apply(piece,dest,strap_strength/100))
            except (ImportError, ValueError, IndexError, KeyError, OSError) as exc:
                logging.warning("SF3D strap fit skipped for %s: %s",piece.stem,exc)
                report[piece.stem] = {"skipped":True}
        if kind == "pauldron" and (project / "head_fit.json").exists():
            import wear_shoulders
            try:
                wear_shoulders.separate(dest)
            except (ValueError, KeyError, TypeError, IndexError, OSError, AttributeError) as exc:
                logging.warning("SF3D shoulder split skipped: %s", exc)
    (project / "fasteners.json").write_bytes(json.dumps(report,indent=2).encode())
    return report


# //#GPT: explicitly identify single-material or unsupported items that received no adjustment.
def strap_note(report):
    if not report:
        return ""
    bands = sum(row.get("bands", 0) for row in report.values())
    frames = sum(row.get("frames", 0) for row in report.values())
    skipped = [name for name, row in report.items() if not row.get("bands") and not row.get("painted")]
    painted = sum(row.get("painted",0) for row in report.values())
    stale = [name for name,row in report.items() if row.get("stale")]
    return ((" " + t("web.zone_applied",painted) if painted else "")
            + (" " + t("web.zone_stale") + " " + ", ".join(stale) if stale else "")
            + " " + t("web.strap_counts", bands, frames)) + (
        " " + t("web.strap_skip", ", ".join(skipped)) if skipped else "")


# //#GPT: only bake for the selected item. Godot switches the prepared data on visibility changes.
def _bake_tracks(project, piece, target, output, bracers=()):
    import anim_fix
    import logging
    script = Path(__file__).with_name("wear_" + target + "_fit.mjs")
    temp = output.with_suffix(".tmp")
    try:
        job = [anim_fix._node(), str(script), str(project / "character.glb"),
               str(project / ("wear_" + piece.name)), str(temp), piece.stem]
        if target == "arm":
            job.extend(map(str, bracers))
        # //#GPT: provide the filtered arm tracks to the shoulder calculation.
        arm = project / "arm_fit.json"
        if target == "head" and arm.is_file():
            try:
                chest = json.loads(arm.read_bytes())["item"]
                job.extend([str(project / ("wear_" + chest + ".glb")), str(arm)])
                # //#GPT: Evaluate shoulder motion on the already fitted crown, once per clip.
                clearance = project / ("wear_" + piece.stem + ".clearance.json")
                if clearance.is_file():
                    job.append(str(clearance))
            except (KeyError, TypeError, ValueError, OSError) as exc:
                logging.warning("SF3D shoulder layer unavailable: %s", exc)
        run = subprocess.run(job, capture_output=True, timeout=180, encoding="utf-8", errors="replace",
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if run.returncode or target.upper() + "_FIT_OK" not in run.stdout:
            raise RuntimeError(run.stderr[-700:])
        temp.replace(output)
        logging.info("SF3D %s %s", piece.stem, run.stdout.strip())
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        logging.warning("SF3D %s fit skipped for %s: %s", target, piece.stem, exc)
    finally:
        temp.unlink(missing_ok=True)


# //#GPT: open shoes can use painted weights without running the closed-shoe masking pass.
def preview(cfg, req, open_window=True, *, release_dir=None):
    import landmarks as lm
    rigged = Path(req["rigged"])
    selected = req.get("selected")
    if not isinstance(selected, list):
        raise ValueError(t("web.motion_empty"))
    pieces = [p for p in wf.pieces(rigged) if p.stem in selected]
    shells = [p for p in pieces if wf.fitted_kind(p) in ("cuirass", "footwear") and not wf.open_shoe(p)]
    # //#GPT: Use the same effective layer as the fitting room, including helmets and belts.
    layered = any(wf.layer_value(p) is not None for p in pieces)
    strength = req.get("strap_strength",100)
    if type(strength) is not int or not 0 <= strength <= 100:
        raise ValueError("strap_strength")
    if not layered or len({wf.fitted_kind(p) for p in shells}) != len(shells):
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
        # //#GPT: An old mask computed on a rigid hem is unsafe after changing the skin.
        mesh = wear_hem.prepared(p, work / p.name) if wf.fitted_kind(p) == "cuirass" else p
        job = {"piece": str(mesh), "character": str(anim), "mask": str(source), "shots": False,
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
    # //#GPT: Export reuses the measured masks and the exact motion preparation path.
    result = lm.wardrobe(local, rigged, open_window=open_window, selected=selected, interior=checks, release_dir=release_dir,
                         motion_source=anim, strap_strength=strength)
    if not checks:
        return result
    result["log"] = t("web.motion_done", ", ".join(f"{k} ({len(v)})" for k, v in checks.items())) + " " + result["log"]
    return result
