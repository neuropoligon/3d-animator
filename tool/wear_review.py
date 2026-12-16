"""Reopen an exact motion-fit result without rebuilding the wardrobe."""
import hashlib
import json
from pathlib import Path
import re
import subprocess

from i18n import t
from wear_layer_advice import sources


# //#GPT: The motion project is shared between checks. A later fit must invalidate old camera links.
def stamp(project):
    digest = hashlib.sha256()
    for f in sorted(project.iterdir()):
        if f.is_file() and f.suffix in (".glb", ".json", ".gd", ".tscn", ".godot"):
            st = f.stat()
            digest.update(f"{f.name}/{st.st_size}/{st.st_mtime_ns}".encode())
    return digest.hexdigest()


# //#GPT: Trust only the stored hit and a verified local project. No command arguments from the UI.
def command(cfg, req):
    token = req.get("report")
    if not isinstance(token,str) or not re.fullmatch(r"outfit_[a-zA-Z0-9_-]+", token):
        raise ValueError("report")
    work = Path(cfg["work_dir"]).resolve()
    data = json.loads((work/"layer_scans"/token/"report.json").read_bytes())
    rigged = Path(req["rigged"])
    if sources(rigged,data["selected"])[2] != data["sourceStamp"]:
        raise ValueError("source")
    project = (work/"motion_fit"/"wardrobe"/data["projectName"]).resolve()
    if project.parent != work/"motion_fit"/"wardrobe" or stamp(project) != data["projectStamp"]:
        raise ValueError("project")
    args = [str(cfg["godot_exe"]), "--path",str(project),"--",*data["flags"]]
    if req.get("outfit") is True:
        return args
    index = req["hit"]
    if type(index) is not int or index < 0:
        raise ValueError("hit")
    hit = data["hits"][index]
    return [*args,
            "--anim="+hit["clip"], "--review_frame="+str(hit["frame"]), "--yaw="+str(hit["yaw"])]


# //#GPT: A stale report remains readable, but cannot open a different outfit.
def open_hit(cfg, req):
    try:
        args = command(cfg,req)
    except (OSError,ValueError,TypeError,KeyError,IndexError):
        return dict(ok=False,log=t("web.order_stale"))
    subprocess.Popen(args,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    return dict(ok=True)
