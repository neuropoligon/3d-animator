"""Prepare independent rigid thigh plates for deep flexion in an isolated wardrobe."""
import json
import logging
from pathlib import Path
import shutil
import subprocess

import numpy as np
import wear_files as wf


# //#GPT: No track for a missing neighbour, a manual bake or a continuous skirt.
def prepare(project, pieces, selected):
    output = project/"thigh_fit.json"
    output.unlink(missing_ok=True)
    worn = [p for p in pieces if p.stem in (selected or [])]
    plates = [p for p in worn if wf.fitted_kind(p) == "cuisse"]
    waists = [p for p in worn if wf.fitted_kind(p) == "brayette"]
    if len(plates) != 1 or len(waists) != 1:
        return
    plate, waist = plates[0], waists[0]
    if wf.layer_value(plate) <= wf.layer_value(waist) or any(
            p.with_suffix(".clearance.json").is_file() for p in (plate,waist)):
        return
    dest = project/("wear_"+plate.name)
    if dest.resolve() == plate.resolve():
        raise ValueError("isolated copy required")
    scratch = project/"thigh_fit.tmp"
    scratch.unlink(missing_ok=True)
    try:
        import anim_fix
        import wear_shoulders
        from wear_rim_fit import geometry
        from wear_shell_fit import contact
        v, joints = geometry(plate)
        lining, other = geometry(waist)
        if any(np.linalg.norm(joints[k]-other[k]) > .001 for k in ("hips","leftupleg","rightupleg")):
            return
        span = np.linalg.norm(joints["leftupleg"]-joints["rightupleg"])
        if not contact(v,lining,span):
            return
        shutil.copy2(plate,dest)
        if not wear_shoulders.separate(dest,thighs=True):
            return
        run = subprocess.run([anim_fix._node(),str(Path(__file__).with_suffix(".mjs")),
                              str(project/"character.glb"),plate.stem,waist.stem,str(scratch),".024"],
                             capture_output=True,timeout=180,encoding="utf-8",errors="replace",
                             creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        if run.returncode or "THIGH_FIT_OK" not in run.stdout:
            raise RuntimeError(run.stderr[-500:])
        if not json.loads(scratch.read_bytes())["layer"]["clips"]:
            return
        scratch.replace(output)
        logging.info("SF3D %s %s",plate.stem,run.stdout.strip())
    except (OSError,ValueError,TypeError,KeyError,IndexError,RuntimeError,ImportError,
            np.linalg.LinAlgError,subprocess.TimeoutExpired) as exc:
        logging.warning("SF3D thigh motion skipped: %s",exc)
    finally:
        scratch.unlink(missing_ok=True)
        if not output.exists() and dest.is_file():
            shutil.copy2(plate,dest)
