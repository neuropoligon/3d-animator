"""«Improve equipment» -> Assistant: the user writes what to correct and shows pictures, an AI (Claude, Codex or a model of
OpenRouter) answers with a program of parts, Blender builds it, the AI looks at the renders and corrects itself.

    work/armor_chat/<id>/      a talk about one model
        session.json           what was said, the program, the versions
        source.glb base.npz    the piece as the talk took it (tool/armor_chat/pack.py)
        view_*.png clay_*.png  the piece now; ref_*.png the user's drawing laid over the same grid
    work/armor_finish/<id>/    every finished version: an ordinary run of the step, so the preview, saving beside the model
                               or in its place and repainting work as for any improvement

The user's own file is never written here."""
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from fastapi import HTTPException, Request

import sf3d_tool as T
from finish_lang import label

ROOT = Path(__file__).resolve().parents[1] / "armor_chat"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import engines  # noqa: E402
import program as PG  # noqa: E402

PASSES = (1, 6)
PICTURES = (".png", ".jpg", ".jpeg", ".webp")
KEEP_DAYS = 14
_write = threading.Lock()


def load(folder):
    return json.loads((folder / "session.json").read_text(encoding="utf-8"))


def store(folder, s):
    with _write:
        part = folder / "session.part"
        part.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(part, folder / "session.json")


def say(folder, s, who, text, **more):
    s["messages"].append({"who": who, "text": text, "time": time.strftime("%Y-%m-%dT%H:%M:%S"), **more})
    store(folder, s)


def stage(t, folder, s, text):
    """what is going on, for the talk and the task's log"""
    t.set_lines([*t.lines, text])
    s["stage"] = text
    store(folder, s)


def history(s, most=14):
    """the talk so far, for an AI that sees each question afresh"""
    rows = [f"{'User' if m['who'] == 'you' else 'You'}: {m['text'][:700]}" for m in s["messages"] if m["who"] in ("you", "ai") and m["text"]]
    return "\n".join(rows[-most:])


def question(s, first, report, wrong, last_pass):
    prog = {k: v for k, v in s["program"].items() if v}
    out = ["# The piece\n" + f"{s['kind']}; " + ("symmetric: describe the piece's own left, the twin is made by itself."
                                                if s["symmetric"] else "NOT symmetric: every part is built as given, once.")]
    out.append("# The talk\n" + history(s))
    out.append("# The program so far\n" + (json.dumps(prog, ensure_ascii=False, separators=(",", ":")) if prog.get("parts") or prog.get("shape") or prog.get("base") == "smooth"
                                          else "empty: the piece is as the generator made it"))
    if report:
        out.append(f"# The last build\n{report['triangles']} triangles, {len(report['built'])} parts built."
                   + ("\nTo correct:\n- " + "\n- ".join([*wrong, *report["notes"]][:40]) if wrong or report["notes"] else "\nEvery part was built."))
    elif wrong:
        out.append("# Your last answer\n- " + "\n- ".join(wrong[:20]))
    if first:
        out.append("Do what the user's last message asks. Answer with the JSON object only.")
    else:
        out.append("Compare the piece now with the drawing" + (" and with what the user asked" if s["refs"] else ": there is no drawing, so with what the user asked")
                   + ". Go through the outlines drawn over it one by one: where a line is off, give that part its right points. Then overlaps, missing plates, wrong colours. The worst first. Answer with the JSON object only, only the changes."
                   + (" This is the last pass: only sure corrections." if last_pass else ""))
    return "\n\n".join(out)


def mount(app, tasks, Task, allowed, FA):
    """FA: the finish_api module (its queue helpers, the body mask, the run's folders)"""

    def base():
        return Path(T.load_config()["work_dir"]).resolve() / "armor_chat"

    def room(key):
        key = str(key or "")
        if not re.fullmatch(r"[0-9a-f]{32}", key) or not (base() / key / "session.json").is_file():
            raise HTTPException(400, "finish.invalid")
        return base() / key

    def busy(key=None):
        ids = [t.meta.get("chat") for t in list(getattr(tasks, "tasks", {}).values()) if t.status in ("queued", "running")]
        return ids if key is None else key in ids

    def kit(t, folder, mode, a=0.0, b=1.0):
        """Blender on the program; the task's progress between a and b"""
        exe = T.load_config().get("blender_exe")
        if not exe:
            raise RuntimeError("blender")
        own = t.set_progress
        try:
            t.set_progress = lambda v: own(a + (b - a) * v)
            FA.execute(t, folder, [exe, "-b", "--factory-startup", "--python-exit-code", "1", "-t", "6", "-P", str(ROOT / "kit.py"), "--", str(folder), mode])
        finally:
            t.set_progress = own
        return json.loads((folder / "report.json").read_text(encoding="utf-8"))

    def pack(t, folder, what):
        FA.execute(t, folder, [sys.executable, "-I", "-u", str(ROOT / "pack.py"), what, str(folder)])

    def pictures(s, folder, boxes=None):
        import pics
        return pics.sheet(folder, s["refs"], bool(s["program"].get("parts") or s["program"].get("shape") or s["program"].get("base") == "smooth"), boxes) + [("a picture from the user, not laid over the grid", folder / f) for f in s["loose"][-3:]]

    def take(s, folder, files):
        """the user's pictures: laid over our views when they show the piece's views on a flat background"""
        import pics
        laid = 0
        for f in files:
            tag = Path(f).stem
            try:
                got = pics.align(folder / f, folder, tag, s["symmetric"])
            except Exception as e:   # (no cutter's weights, a broken file: it is still shown as a picture)
                print("armor_chat: a picture is not laid over the views:", repr(e)[:200], flush=True)
                got = []
            for g in got:
                s["refs"][g["view"]] = g["file"]
            if got:
                laid += 1
            else:
                s["loose"].append(f)
        store(folder, s)
        return laid

    def draw(t, s, folder):
        """a clean drawing of the piece by Codex, from our own renders of it"""
        import pics
        import refgen
        own, n = folder / "_sheet.png", sum(m.get("drawn", 0) for m in s["messages"]) + 1
        pics.model_sheet(folder, own)
        out = folder / f"drawn_{n}.png"
        wish = "\n".join(m["text"] for m in s["messages"] if m["who"] == "you")[-1500:]
        refgen.codex_image(
            "The attached picture shows one piece of game equipment three times: from the front, from its left side, from the back. "
            "Redraw the same sheet as a clean hard-surface concept: the same three views in the same places, the same size, "
            "silhouette, proportions, plates, openings and colours on the same flat dark background. Every plate gets straight or evenly curved crisp "
            "edges with a thin worn bevel, flat even surfaces, clean dark gaps between plates, and small details drawn sharply. No dents, "
            "no melted shapes, no new parts, no text, no shadows on the background."
            + (f"\nWhat the user wants: {wish}" if wish else ""), [own], out)
        return out.name

    def finish(t, s, folder, a):
        """the version the user gets: one unwrap, baked maps, the skeleton's weights, the body mask -> a run of the step"""
        report = kit(t, folder, "finish", a, a + (1 - a) * 0.75)
        pack(t, folder, "publish")
        run = FA_base() / uuid.uuid4().hex
        shutil.copytree(folder / "out", run)
        shutil.copyfile(folder / "source.glb", run / "source.glb")
        src = Path(s["path"])
        FA.finish_save.note(run, src, FA_base() / s["root"] if s.get("root") and (FA_base() / s["root"]).is_dir() else None)
        stats = FA.read(run / "stats.json")
        FA.rebuild_mask(t, run, src, stats, allowed)
        t.set_progress(0.985)
        out = FA.result(run, stats, src)
        s["root"] = s.get("root") or run.name
        return report, out

    def FA_base():
        return Path(T.load_config()["work_dir"]).resolve() / "armor_finish"

    def turn(t, folder, files, engine, model, passes, wants_drawing):
        s = load(folder)
        t.set_progress(0.01)
        if not (folder / "base.npz").is_file():
            try:
                pack(t, folder, "prepare")
            except Exception:
                t.check()
                raise RuntimeError(label("unsupported")) from None
            info = json.loads((folder / "piece.json").read_text(encoding="utf-8"))
            s["symmetric"], s["program"]["symmetric"] = info["symmetric"], info["symmetric"]
            (folder / "program.json").write_text(json.dumps(s["program"]), encoding="utf-8")
            kit(t, folder, "views", 0.01, 0.04)
            for f in folder.glob("view_*.png"):   # (the references are laid over the piece as it came)
                shutil.copyfile(f, folder / f"first_{f.name}")
            store(folder, s)
        if wants_drawing:
            stage(t, folder, s, label("aiDraws"))
            name = draw(t, s, folder)
            t.check()
            say(folder, s, "app", label("aiDrawn"), pics=[name], drawn=1)
            files = [*files, name]
        if files:
            for f in folder.glob("first_view_*.png"):
                shutil.copyfile(f, folder / f.name[6:])
            laid = take(s, folder, files)
            if laid:
                say(folder, s, "app", label("aiLaid"))
            if s["program"].get("parts") or s["program"].get("shape"):   # (the views again show the piece as it is now)
                kit(t, folder, "build", 0.04, 0.06)
        system = (ROOT / "rules.md").read_text(encoding="utf-8")
        import pics
        report, wrong, built, cost, dud, boxes = None, [], False, 0.0, 0, {}
        step = 0.76 / passes
        n = 0
        while n < passes:
            a = 0.08 + step * n
            t.set_progress(a)
            stage(t, folder, s, label("aiLooks").format(n + 1, passes))
            text, more = engines.ask(engine, system, question(s, n == 0, report, wrong, n == passes - 1), pictures(s, folder, boxes), folder, model)
            t.check()
            cost += more.get("cost") or 0
            (folder / f"answer_{len(s['messages'])}.txt").write_text(text, encoding="utf-8")
            try:
                got = PG.extract(text)
            except ValueError:
                dud += 1
                if dud > 1:
                    raise RuntimeError(label("aiWords")) from None
                wrong = ["it was not one JSON object: answer with the JSON object only"]
                continue   # (asked again, the pass is not spent)
            before = json.dumps(s["program"], sort_keys=True)
            s["program"], wrong = PG.merge(s["program"], got)
            s["program"]["symmetric"] = s["symmetric"]
            changed = json.dumps(s["program"], sort_keys=True) != before
            words = str(got.get("say") or "").strip()[:1500]
            if changed:
                wrong += pics.close_middle(folder, s["refs"], s["program"])
                stage(t, folder, s, label("aiBuilds").format(n + 1, passes))
                (folder / "program.json").write_text(json.dumps(s["program"], ensure_ascii=False), encoding="utf-8")
                report = kit(t, folder, "build", a + step * 0.7, a + step)
                built = True
                missing, boxes = pics.judge(folder, s["refs"], s["program"].get("base") == "smooth")
                wrong += missing
                shot = f"shot_{len(s['messages'])}.jpg"
                pics.glance(folder, folder / shot)
                say(folder, s, "ai", words, pics=[shot], parts=len(report["built"]), triangles=report["triangles"])
            else:
                say(folder, s, "ai", words)
            n += 1
            if not changed or got.get("done") is True and not wrong and not any("NOT BUILT" in x for x in report["notes"]) and report["overlap"] < 0.12:
                break
        out = None
        if built:
            stage(t, folder, s, label("aiFinish"))
            _, out = finish(t, s, folder, 0.86)
            s["versions"].append({"run": out["id"], "program": s["program"], "triangles": out["after"], "message": len(s["messages"]) - 1})
            s["messages"][-1]["version"] = len(s["versions"])
        if cost:
            s["cost"] = round((s.get("cost") or 0) + cost, 4)
        store(folder, s)
        return {"chat": folder.name, "result": out}

    def show(folder):
        s = load(folder)
        return {"id": folder.name, "folder": folder.as_posix(), "messages": s["messages"], "engine": s.get("engine"), "model": s.get("model"),
                "cost": s.get("cost"), "stage": s.get("stage"), "refs": s["refs"], "symmetric": s["symmetric"],
                "versions": [{"n": i + 1, "triangles": v["triangles"], "result": version(s, v)} for i, v in enumerate(s["versions"])]}

    def version(s, v):
        run = FA_base() / v["run"]
        return dict(folder=run.as_posix(), id=run.name, source=s["path"], **FA.read(run / "stats.json")) if (run / "result.glb").is_file() else None

    @app.get("/api/equip/finish/engines")
    async def ways():
        cfg = T.load_config()
        return {**await asyncio.to_thread(engines.available, cfg), "signed_out": await asyncio.to_thread(engines.signed_out), "openrouter_model": cfg.get("assistant_openrouter_model") or engines.OPENROUTER_MODEL}

    @app.get("/api/equip/finish/chat/{key}")
    async def look(key: str):
        return await asyncio.to_thread(show, room(key))

    @app.post("/api/equip/finish/chat")
    async def send(req: Request):
        """{chat | path + run, kind, text, images: [paths], engine, model, passes, draw} -> {id: the task, token, chat}"""
        r = await req.json()
        text, engine = str(r.get("text") or "").strip()[:4000], r.get("engine")
        if engine not in engines.ASK or not isinstance(r.get("passes", 3), int):
            raise HTTPException(400, "finish.invalid")
        if not engines.available(T.load_config())[engine]:
            raise HTTPException(400, "finish." + {"claude": "noClaude", "codex": "noCodex", "openrouter": "noRouter"}[engine])
        images = [allowed(p) for p in (r.get("images") or [])[:6]]
        if any(p.suffix.lower() not in PICTURES or not p.is_file() or p.stat().st_size > 40_000_000 for p in images):
            raise HTTPException(400, "finish.aiPicture")
        if not text and not images and r.get("draw") is not True:
            raise HTTPException(400, "finish.aiEmpty")
        new = not r.get("chat")
        if new:
            src = allowed(r.get("path") or "")
            start = src
            if r.get("run"):   # (the talk goes on from an improved version)
                if not re.fullmatch(r"[0-9a-f]{32}", str(r["run"])) or not (FA_base() / r["run"] / "result.glb").is_file():
                    raise HTTPException(400, "finish.invalid")
                start = FA_base() / r["run"] / "result.glb"
            if not start.is_file() or start.suffix.lower() != ".glb" or start.stat().st_size > 100_000_000:
                raise HTTPException(400, "finish.invalid")
            folder = base() / uuid.uuid4().hex
            folder.mkdir(parents=True)
            shutil.copyfile(start, folder / "source.glb")
            s = {"path": str(src), "kind": r.get("kind") if r.get("kind") in FA.KINDS else "other", "symmetric": True, "program": dict(PG.EMPTY),
                 "messages": [], "versions": [], "refs": {}, "loose": [],
                 "root": FA.finish_save.load(FA_base() / r["run"] / "origin.json").get("root") if r.get("run") else None}
        else:
            folder = room(r["chat"])
            if busy(folder.name):
                raise HTTPException(409, "finish.aiBusy")
            s = load(folder)
        model = str(r.get("model") or "").strip()[:120] or None
        s["engine"], s["model"], s["stage"] = engine, model, label("aiReads")
        files = []
        for p in images:
            name = f"in_{len(s['messages'])}_{len(files)}{p.suffix.lower()}"
            shutil.copyfile(p, folder / name)
            files.append(name)
        say(folder, s, "you", text, pics=files)
        passes = max(PASSES[0], min(PASSES[1], r.get("passes", 3)))
        wants = r.get("draw") is True

        def job(t):
            try:
                return turn(t, folder, files, engine, model, passes, wants)
            except engines.Refused as e:
                t.check()
                t.set_lines([*t.lines, e.detail])
                why = label(e.key)
            except Exception as e:
                t.check()
                t.set_lines([*t.lines, repr(e)[:900]])
                why = str(e) if isinstance(e, RuntimeError) and str(e) not in ("worker", "blender") else label("failed")
            say(folder, load(folder), "app", why, error=True)
            raise RuntimeError(why)

        task = tasks.submit(Task("equip", label("aiTitle") + " · " + Path(s["path"]).stem, job, gpu=False, meta={"finish": folder.name, "chat": folder.name}))
        if new:
            sweep(folder.name)
        return {"id": task.id, "token": folder.name, "chat": folder.name}

    @app.post("/api/equip/finish/chat/{key}/back")
    async def back(key: str, req: Request):
        """{version} -> the talk goes on from that version; what was built after it is off the list"""
        folder = room(key)
        if busy(folder.name):
            raise HTTPException(409, "finish.aiBusy")
        s, n = load(folder), (await req.json()).get("version")
        if not isinstance(n, int) or not 1 <= n <= len(s["versions"]) or not (FA_base() / s["versions"][n - 1]["run"] / "result.glb").is_file():
            raise HTTPException(400, "finish.invalid")
        v = s["versions"][n - 1]
        s["program"] = v["program"]
        (folder / "program.json").write_text(json.dumps(s["program"], ensure_ascii=False), encoding="utf-8")
        say(folder, s, "app", label("aiBack").format(n))

        def job(t):
            kit(t, folder, "build")   # (the pictures the next question shows)
            return {"chat": folder.name, "result": version(s, v)}

        task = tasks.submit(Task("equip", label("aiTitle") + " · " + Path(s["path"]).stem, job, gpu=False, meta={"finish": folder.name, "chat": folder.name}))
        return {"id": task.id, "token": folder.name, "chat": folder.name}

    def sweep(but):
        """talks nobody touched for two weeks go to the Recycle Bin (their finished versions are runs of their own)"""
        old = []
        for f in base().glob("*/session.json"):
            try:
                if f.parent.name != but and not busy(f.parent.name) and time.time() - f.stat().st_mtime > KEEP_DAYS * 86400:
                    old.append(f.parent)
            except OSError:
                pass
        if old:
            try:
                FA.finish_save.RM.to_bin(old)
            except OSError:
                pass
