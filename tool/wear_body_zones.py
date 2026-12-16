"""Additional body regions for motion-tested equipment. No Blender imports here."""

# //#GPT: Match exact bone suffixes so a thigh cannot become part of a greave.
REGIONS = {
    "bracer": ("forearm","lowerarm"), "rerebrace": ("arm","upperarm"),
    "greave": ("leg","lowerleg","shin","calf"), "cuisse": ("upleg","upperleg","thigh"),
    "glove": ("hand",), "pauldron": ("arm","upperarm","shoulder"),
    "poleyn": ("upleg","upperleg","leg","lowerleg"), "elbow": ("arm","upperarm","forearm","lowerarm"),
    "brayette": ("hips","pelvis"), "fauld": ("hips","pelvis"), "tassets": ("upleg","upperleg"),
    "hauberk": ("hips","pelvis","spine","spine1","spine2","chest","upperchest"),
    "coif": ("neck",)
}


# //#GPT: Reserve mixed joint weights, face and fingers. Never bridge two limbs.
def region(kind, labels, groups):
    allowed = REGIONS.get(kind, ())
    sums = {}
    for g in groups:
        label = labels[g.group].lower().split(":")[-1].split("_")[-1]
        side = "left" if label.startswith("left") else "right" if label.startswith("right") else ""
        if label[len(side):] in allowed:
            sums[side] = sums.get(side,0.) + g.weight
    return max(sums.values(),default=0.) >= .98

# //#GPT: Cache the batch by actual prepared geometry, animations, masks and classifier.
def calculate(cfg, project, pieces, selected):
    import hashlib
    import json
    import logging
    import subprocess
    from pathlib import Path
    from tempfile import TemporaryDirectory
    import wear_files as wf

    items = {}
    character = project / "character.glb"
    worker = Path(__file__).with_name("blender_wear_zones.py")
    sources = [worker, Path(__file__), worker.with_name("wear_qa_mask.py"),
               worker.with_name("body_mask.py"), character]
    for p in pieces:
        if p.stem not in selected:
            continue
        kind = wf.fitted_kind(p)
        if kind not in REGIONS or p.with_suffix(".weld.json").is_file():
            continue
        mesh = project / ("wear_" + p.name)
        mask = mesh.with_suffix(".mask.json")
        items[p.stem] = dict(kind=kind, piece=str(mesh), mask=str(mask))
        sources.extend((mesh, mask))
    if not items:
        return {}
    digest = hashlib.sha256(json.dumps(items, sort_keys=True).encode())
    for path in sources:
        digest.update(hashlib.sha256(path.read_bytes() if path.exists() else b"").digest())
    cache_dir = Path(cfg["work_dir"]) / "body_zones"
    cache_dir.mkdir(parents=True,exist_ok=True)
    cache = cache_dir / (digest.hexdigest()+".json")
    if not cache.is_file():
        with TemporaryDirectory(dir=cache_dir) as tmp:
            out = Path(tmp)/"zones.json"
            job = Path(tmp)/"job.json"
            job.write_bytes(json.dumps(dict(items=items,character=str(character),out=str(out))).encode())
            cmd = [cfg["blender_exe"],"-b","--factory-startup","--python-exit-code","1","-P",str(worker),"--",str(job)]
            run = subprocess.run(cmd,capture_output=True,timeout=7200,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            if run.returncode or b"ZONE_OK" not in run.stdout or not out.is_file():
                raise RuntimeError((run.stdout+run.stderr).decode("utf8","replace")[-800:])
            out.replace(cache)
    result = json.loads(cache.read_bytes())
    masks = {k:v for k,v in result["masks"].items() if v}
    logging.info("SF3D body zones %s frames %s",result["frames"],{k:len(v) for k,v in masks.items()})
    return masks
