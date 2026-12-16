"""On-demand cache for joint envelopes. Never bake or modify animation sources here."""
from pathlib import Path
import hashlib
import json
import subprocess
from tempfile import TemporaryDirectory


# //#GPT: Both editors share the same model, clip and solver stamp.
def get(cfg, req):
    import anim_fix
    import landmarks as lm
    rig = Path(req["rigged"]).resolve()
    if not rig.is_file() or rig.suffix.lower() != ".glb" or not lm.is_rig(rig):
        raise ValueError("Invalid character")
    name = lm._stem(rig)
    paths = [rig.parent/(name+suffix) for suffix in ("_fbx.glb","_anim.glb")]
    paths.append(Path(cfg["work_dir"])/"wardrobe"/(lm._slug(name)+"_anim.glb"))
    anim = max((p for p in paths if p.is_file() and p.stat().st_mtime_ns >= rig.stat().st_mtime_ns),
               default=None,key=lambda p:p.stat().st_mtime_ns)
    script = Path(__file__).with_suffix(".mjs")
    inputs = [rig,script,script.with_name("anim_fix_core.mjs")] + ([anim] if anim else [])
    key = hashlib.sha256(repr([(str(p),p.stat().st_size,p.stat().st_mtime_ns) for p in inputs]).encode()).hexdigest()
    folder = Path(cfg["work_dir"])/"fit_maps"
    folder.mkdir(exist_ok=True,parents=True)
    target = folder/(key+".json")
    if target.exists():
        try:
            return json.loads(target.read_bytes())
        except ValueError:
            pass
    with TemporaryDirectory(dir=folder) as temp:
        out=Path(temp)/"map.json"
        args=[anim_fix._node(),str(script),str(rig),str(out)]
        if anim:
            args.append(str(anim))
        run=subprocess.run(args,capture_output=True,timeout=60,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        if run.returncode:
            raise RuntimeError(run.stderr.decode("utf8","replace")[-500:])
        result=json.loads(out.read_bytes())
        out.replace(target)
        return result
