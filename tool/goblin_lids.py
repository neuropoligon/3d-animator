"""Rebuild the pilot's integrated eyelids from its pre-eye rig and the hero's eye proportions."""
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
import body_morph as bm

TOOL = Path(__file__).resolve().parent


# //#GPT: constrain the alternative topology to the face, preserving the registered body and joint centres.
def validate(path, reg, src):
    g = bm.GLB(path)
    original = bm.GLB(src)
    names, pivots, _, _ = bm.skin_joints(g)
    old_names, old_pivots, _, _ = bm.skin_joints(original)
    mesh = g.j["meshes"][bm.body_of(g)]
    keys = mesh["extras"]["targetNames"]
    if names != old_names or not np.allclose(pivots, old_pivots, atol=2e-6):
        raise ValueError("Incompatible eyelid rig")
    if not {"eyeBlinkLeft_arc", "eyeBlinkRight_arc"}.issubset(keys):
        raise ValueError("Integrated eyelids missing")
    v = g.acc(mesh["primitives"][0]["attributes"]["POSITION"])
    for a, b in ((v, reg["V"]), (reg["V"], v)):
        outside = (a[:, 1] < .91) | (a[:, 1] > .95) | (abs(a[:, 0]) > .045) | (a[:, 2] < .025)
        if bm.cKDTree(b).query(a[outside])[0].max() > 1e-5:
            raise ValueError("Eyelid patch changed the body")


# //#GPT: apply the hero outline relative to each eyeball, never copying hero coordinates or overwriting exports.
def rebuild(cfg):
    work = Path(cfg["work_dir"])
    rigs = work/"landmark_rig"
    pilot = rigs/"man-muscul2-no-segment-no-rig_20261122_184530"
    hero = rigs/"hero_goblin_undercloth_20261205_165116"
    job = json.loads((pilot/"eyes_job.json").read_text(encoding="utf-8"))
    ref = json.loads((hero/"eyes_job.json").read_text(encoding="utf-8"))
    for side, item in job["sides"].items():
        target = ref["sides"][side]
        relative = np.array(target["outline"])-target["ball"]
        item["outline"] = (item["ball"]+relative*(item["ball_r"]/target["ball_r"])).tolist()
    root = work/"body_morph"/"lid_pilot"
    root.mkdir(exist_ok=True, parents=True)
    job.pop("preview", None)
    with TemporaryDirectory(dir=root) as temp:
        path = Path(temp)/"model_eyes.glb"
        job.update(out=str(path), report=str(root/"eyes_report.json"), lid_topo=True)
        spec = Path(temp)/"eyes_job.json"
        spec.write_text(json.dumps(job), encoding="utf-8")
        subprocess.run([cfg["blender_exe"], "-b", "-t", "4", "--python-exit-code", "1",
                        "-P", str(TOOL/"blender_eye_insert.py"), "--", str(spec)], check=True)
        original = Path(cfg["export_dir"])/"character/archer_wiry_1/archer_wiry_1_landmarks_rigged.glb"
        with np.load(work/"body_morph/reg_tool/reg.npz") as reg:
            validate(path, reg, original)
        path.replace(root/"model_eyes.glb")


if __name__ == "__main__":
    rebuild(json.loads((TOOL/"config.json").read_text(encoding="utf-8")))
