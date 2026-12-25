"""Equipment finishing. Inputs are read-only and each version gets its own directory."""

import asyncio, json, os, shutil, subprocess, sys, uuid, zipfile
from pathlib import Path
from fastapi import HTTPException, Request
import sf3d_tool as T
from finish_lang import label
from finish_correction import apply_correction
import finish_fit
import finish_save

ROOT = Path(__file__).resolve().parents[1] / "armor_finish"
KINDS = {
    "cuirass",
    "helmet",
    "belt",
    "skirt",
    "groin_guard",
    "boot",
    "bracer",
    "glove",
    "cuisse",
    "greave",
    "pauldron",
    "poleyn",
    "other",
}
STYLES = {
    "steel": "Graphite gunmetal, subtle brushed grain and sparse silver edge nicks.",
    "mixed": "Cool hammered steel, cognac leather, brass rivets and woven linen lining. Preserve material boundaries.",
}


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


# //#GPT: stay in the app queue and let its cancellation hook own each child process.
def execute(t, folder, cmd):
    env = dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="2", PYTHONUTF8="1")
    t.check()
    with subprocess.Popen(
        cmd,
        cwd=folder,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf8",
        errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as p:
        for line in p.stdout:
            line = line.strip()
            if line.startswith("PROGRESS "):
                value = float(line.split()[1]) / 100
                if folder.name == "fitted":
                    value = 0.988 + max(0, value - 0.96) * 0.05
                t.set_progress(value)
            elif line:
                t.set_lines([*t.lines, line[:1200]])
        t.check()
        if p.wait():
            raise RuntimeError("worker")


def worker(t, folder, phase):
    execute(t, folder, [sys.executable, "-I", "-u", str(ROOT / "worker.py"), phase])


def blender(t, folder, phase):
    exe = T.load_config().get("blender_exe")
    if not exe:
        raise RuntimeError("blender")
    execute(
        t,
        folder,
        [
            exe,
            "-b",
            "--factory-startup",
            "--python-exit-code",
            "1",
            "-t",
            "6",
            "-P",
            str(ROOT / ("blender_" + phase + ".py")),
            "--",
            "piece",
        ],
    )


def tailor(t, folder, stats):
    if not stats["canTailor"]:
        raise ValueError("ineligible")
    shutil.copyfile(folder / "result.glb", folder / "piece.detail.glb")
    worker(t, folder, "prepare")
    blender(t, folder, "reduce")
    t.set_progress(0.68)
    worker(t, folder, "pin")
    blender(t, folder, "reduce")
    t.set_progress(0.72)
    worker(t, folder, "layout")
    blender(t, folder, "validate")
    t.set_progress(0.81)
    worker(t, folder, "bake")
    dest = folder / "piece"
    for name in ["color.png", "normal.png", "metal.png", "mask.png", "wire.png", "edit.obj", "edit.mtl"]:
        shutil.copyfile(dest / name, folder / name)
    shutil.copyfile(dest / "cuirass.glb", folder / "result.glb")
    stats.update(read(folder / "uv.json"))
    stats["tailored"] = True


# //#GPT: only a separate explicit action may send a color atlas to Codex.
def repaint(t, folder, parent, style, atlas):
    import numpy as np
    from PIL import Image

    base = folder / "input"
    base.mkdir()
    for name in ["color.png", "normal.png", "metal.png"]:
        shutil.copyfile(parent / name, base / name)
    for name in ["mask.png", "wire.png", "edit.obj", "edit.mtl"]:
        shutil.copyfile(parent / name, folder / name)
    shutil.copyfile(parent / "result.glb", folder / "original.glb")
    if atlas:
        with Image.open(atlas) as im:
            if im.format != "PNG" or im.width != im.height or not 512 <= im.width <= 4096:
                raise ValueError("image size")
            im.convert("RGB").save(folder / "atlas.png")
    else:
        import refgen

        prompt = (
            "Repaint this flat square UV atlas of a piece of armor strictly in place. Keep all silhouettes, seams, holes, rivets and tiny islands at their exact positions. No new shapes, lights, text, emblems or directional shading. Diffuse albedo only. "
            + STYLES[style]
        )
        refgen.codex_image(prompt, [base / "color.png"], folder / "atlas.png")
    with Image.open(folder / "atlas.png") as im:
        if im.width != im.height or not 512 <= im.width <= 4096:
            raise ValueError("atlas size")
    t.set_progress(0.55)
    if style == "mixed":
        with np.load(parent / "piece" / "mesh.npz") as data:
            v, f, u = data["position"], data["faces"], data["uv"]
            a, b, c = v[f].transpose(1, 0, 2)
            # //#GPT: classify the lining relative to each part's own center.
            groups = data["part"] if "part" in data else np.zeros(len(f), int)
            center = np.empty_like(a)
            for i in np.unique(groups):
                pts = v[f[groups == i].ravel()]
                center[groups == i] = (pts.min(0) + pts.max(0)) / 2
            score = (np.cross(b - a, c - a) * (a - center) * [1, 0, 1]).sum(1)
            x, y = np.clip((u[f].mean(1) * [1, -1] + [0, 1]) * 2048, 0, 2047).astype(int).T
            votes = np.zeros((2048, 2048), dtype="<f4")
            np.add.at(votes, (y, x), score)
            votes.tofile(folder / "votes.bin")
    execute(t, folder, ["node", str(ROOT / (style + ".mjs"))])
    worker(t, folder, "paint")


# //#GPT: bind only saved pieces to the character that owns their rest-space mask.
def rebuild_mask(t, folder, source, stats, allowed):
    if not stats.get("rigged"):
        return
    stats["bodyMask"] = "maskUnbound"
    owner = source.parent.parent
    if source.parent.name not in ("armor", "clothes") or owner.parent.name != "character":
        return
    stats["bodyMask"] = "maskFailed"
    try:
        body = next(
            allowed(str(path))
            for suffix in ("_landmarks_rigged.glb", "_rigged.glb")
            if (path := owner / (owner.name + suffix)).is_file()
        )
        mask = source.with_suffix(".mask.json")
        if mask.is_file():
            shutil.copyfile(allowed(str(mask)), folder / "source.mask.json")
        shutil.copyfile(body, folder / "body.glb")
        t.set_progress(0.95)
        blender(t, folder, "mask")
        info = read(folder / "mask_stats.json")
        (folder / "body_mask.json").replace(folder / "result.mask.json")
        stats.update(bodyMask="maskReady", maskStats=info)
    except Exception as exc:
        t.check()
        t.set_lines([*t.lines, "BODY_MASK " + repr(exc)])


# //#GPT: scan the saved character's clips separately so an unavailable animation cannot discard the mask.
def check_motion(t, folder, source, stats, allowed):
    if stats.get("bodyMask") != "maskReady":
        return
    owner = source.parent.parent
    stats["motionStatus"] = "motionFailed"
    try:
        paths = [
            str(allowed(str(p)))
            for suffix in ("_anim", "_fbx", "_anim_fix", "_fbx_fix")
            if (p := owner / (owner.name + suffix + ".glb")).is_file()
        ]
        if not paths:
            stats["motionStatus"] = "motionMissing"
            return
        (folder / "clips.json").write_text(json.dumps(paths), encoding="utf8")
        t.set_progress(0.96)
        blender(t, folder, "motion")
        report = read(folder / "motion.json")
        stats["motion"] = {k: report[k] for k in ("clips", "poses", "flagged", "rest", "tested")}
        stats["motion"]["worst"] = next(iter(report["hits"]), None)
        apply_correction(folder, stats, report)
        stats["motionStatus"] = "motionReady"
    except Exception as exc:
        t.check()
        t.set_lines([*t.lines, "MASK_SCAN " + repr(exc)])


# //#GPT: keep the GLB and its Godot sidecar under matching names in each archive.
def result(folder, stats, source):
    files = [
        "result.glb",
        "result.mask.json",
        "edit.obj",
        "edit.mtl",
        "color.png",
        "metal.png",
        "normal.png",
        "wire.png",
        "mask.png",
        "stats.json",
    ]
    if stats.get("motionStatus") == "motionReady":
        files.append("motion.json")
        if stats.get("correction", {}).get("restored"):
            files.append("rest.mask.json")
    if stats.get("fitStatus") == "fitReady":
        files.extend(["geometry.json", "before_fit/result.glb", "before_fit/result.mask.json"])
    write = folder / "stats.json"
    write.write_text(json.dumps(stats, indent=2), encoding="utf8")
    with zipfile.ZipFile(folder / "armor.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for name in files:
            if (folder / name).is_file():
                z.write(folder / name, name)
    return dict(folder=folder.as_posix(), id=folder.name, source=source.as_posix(), **stats)


def mount(app, tasks, Task, allowed):
    def base():
        return Path(T.load_config()["work_dir"]).resolve() / "armor_finish"

    def version(key):
        key = str(key or "")
        if len(key) != 32 or not all(c in "0123456789abcdef" for c in key) or not (base() / key / "result.glb").is_file():
            raise HTTPException(400, "finish.invalid")
        return base() / key

    def busy():
        return [t.meta.get("finish") for t in list(getattr(tasks, "tasks", {}).values()) if t.status in ("queued", "running")]

    # the improved piece back into the folder its model came from, and the run's working folder away (finish_save.py)
    @app.post("/api/equip/finish/save")
    async def save(req: Request):
        """{id, how: beside | replace, path: the model} -> {path: the file written}"""
        r = await req.json()
        folder = version(r.get("id"))
        if r.get("how") not in ("beside", "replace"):
            raise HTTPException(400, "finish.invalid")
        src = str(allowed(r["path"])) if r.get("path") else None
        try:
            return {"path": (await asyncio.to_thread(finish_save.save, folder, r["how"], src)).as_posix()}
        except ValueError as e:
            raise HTTPException(400, "finish." + str(e)) from None
        except OSError:
            raise HTTPException(400, "finish.saveFailed") from None

    @app.post("/api/equip/finish/drop")
    async def drop(req: Request):
        """{id}: another model is chosen - the working folders of a saved version, into the Recycle Bin"""
        folder = version((await req.json()).get("id"))
        try:
            return {"dropped": await asyncio.to_thread(finish_save.drop, folder, busy())}
        except OSError:
            return {"dropped": []}   # (a file still open: swept a day later)

    @app.post("/api/equip/finish")
    async def finish(req: Request):
        r = await req.json()
        op = r.get("op", "improve")
        kind = r.get("kind", "other")
        style = r.get("style", "steel")
        if op not in ("improve", "paint", "generate") or kind not in KINDS or style not in STYLES:
            raise HTTPException(400, "finish.invalid")
        root = base()
        folder = root / uuid.uuid4().hex
        parent = None
        atlas = None
        if op == "improve":
            src = allowed(r.get("path") or "")
            if not src.is_file() or src.suffix.lower() != ".glb" or src.stat().st_size > 100_000_000:
                raise HTTPException(400, "finish.invalid")
        else:
            key = str(r.get("id", ""))
            if len(key) != 32 or not all(c in "0123456789abcdef" for c in key):
                raise HTTPException(400, "finish.invalid")
            parent = root / key
            if (
                not (parent / "uv.json").is_file()
                or not (parent / "armor.zip").is_file()
                or not read(parent / "stats.json").get("tailored")
            ):
                raise HTTPException(400, "finish.invalid")
            src = parent / "result.glb"
            if op == "paint":
                atlas = allowed(r.get("atlas") or "")
                if not atlas.is_file() or atlas.suffix.lower() != ".png":
                    raise HTTPException(400, "finish.png")
        model = allowed(r["path"]) if op != "improve" and r.get("path") else None   # (a repaint: what its run was made from)
        opts = {k: r.get(k, True) is True for k in ("symmetry", "details", "materials")}
        opts["kind"] = kind
        opts["seams"] = r.get("seams") is True   # (straight, even plate edges: armor_finish/seams.py)

        def job(t):
            folder.mkdir(parents=True, exist_ok=False)
            t.set_progress(0.01)
            finish_save.note(folder, src if op == "improve" else model, parent)
            if op == "improve":
                finish_save.sweep(root, busy())
                shutil.copyfile(src, folder / "source.glb")
                (folder / "options.json").write_text(json.dumps(opts), encoding="utf8")
                try:
                    worker(t, folder, "improve")
                except Exception:
                    t.check()
                    raise RuntimeError(label("unsupported")) from None
                stats = read(folder / "stats.json")
                if r.get("tailor") is True:
                    try:
                        tailor(t, folder, stats)
                    except Exception as e:
                        t.check()
                        t.set_lines([*t.lines, str(e)])
                        stats["warning"] = "ineligible" if not stats["canTailor"] else "uvFailed"
                rebuild_mask(t, folder, src, stats, allowed)
                if r.get("motion", True) is True:
                    check_motion(t, folder, src, stats, allowed)
                    if r.get("fitMotion") is True:
                        finish_fit.correct(t, folder, stats, blender, worker)
            else:
                try:
                    repaint(t, folder, parent, style, atlas)
                except Exception as e:
                    t.check()
                    t.set_lines([*t.lines, str(e)])
                    raise RuntimeError(label("paintFailed")) from None
                stats = dict(read(parent / "stats.json"), painted=True)
                if stats.get("bodyMask") == "maskReady":
                    shutil.copyfile(parent / "result.mask.json", folder / "result.mask.json")
                if stats.get("motionStatus") == "motionReady":
                    shutil.copyfile(parent / "motion.json", folder / "motion.json")
                    if stats.get("correction", {}).get("restored"):
                        shutil.copyfile(parent / "rest.mask.json", folder / "rest.mask.json")
                if stats.get("fitStatus") == "fitReady":
                    (folder / "before_fit").mkdir()
                    for name in ("geometry.json", "before_fit/result.glb", "before_fit/result.mask.json"):
                        shutil.copyfile(parent / name, folder / name)
            t.set_progress(0.99)
            return result(folder, stats, src)

        task = tasks.submit(
            Task("equip", label("title") + " · " + src.stem, job, gpu=False, meta={"finish": folder.name})
        )
        return {"id": task.id, "token": folder.name}
