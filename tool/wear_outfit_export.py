"""Build a portable, fitted Godot project without changing source assets."""
from pathlib import Path
import logging
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

from i18n import t
import wear_files as wf
import wear_motion


# //#GPT: Refuse stale selections and incomplete imports before publishing the directory.
def run(cfg, req):
    rigged = Path(req["rigged"])
    selected = req.get("selected")
    if (not isinstance(selected, list) or not selected or
            not all(isinstance(s, str) and s for s in selected) or
            len(set(selected)) != len(selected) or
            not set(selected).issubset({name for name, glb, _ in wf.items_in(rigged.parent) if glb})):
        raise ValueError(t("web.pack_changed"))
    parent = Path(cfg["export_dir"]).resolve() / "outfits"
    parent.mkdir(exist_ok=True, parents=True)
    target = parent / ("outfit_" + uuid4().hex[:12])
    with TemporaryDirectory(dir=parent, prefix=".build_") as tmp:
        stage = Path(tmp) / "project"
        wear_motion.preview(cfg, req, open_window=False, release_dir=stage)
        if ({p.stem[5:] for p in stage.glob("wear_*.glb")} != set(selected) or
                not all((stage / f).is_file() for f in ("character.glb", "project.godot", "wardrobe.tscn",
                                                        "outfit.json", "lining.json", "under.json"))):
            raise RuntimeError(t("web.pack_changed"))
        check = subprocess.run([cfg["godot_exe"], "--headless", "--path", str(stage), "--quit-after", "5"],
                               capture_output=True, timeout=180, encoding="utf-8", errors="replace",
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        log = check.stdout + check.stderr
        if check.returncode or "SCRIPT ERROR:" in log or "ERROR:" in log:
            logging.error("SF3D outfit launch failed %s", log[-1800:])
            raise RuntimeError(t("web.pack_failed") + " " + log[-500:])
        stage.rename(target)
    logging.info("SF3D outfit %s %s", target, selected)
    return dict(ok=True, folder=str(target), log=t("web.pack_ready", len(selected)))
