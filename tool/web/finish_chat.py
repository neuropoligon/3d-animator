"""«Improve equipment» -> Assistant: the user writes what to correct and shows pictures, an AI (Claude, Codex or a model of
OpenRouter) answers with a program of parts, Blender builds it, the AI looks at the renders and corrects itself.

The reference is a step of its own (the user, 2026-12-26): the app takes the piece from every side, Codex or a picture model
of OpenRouter draws it clean, the user looks at the proposal and only his button carves it into the piece.

    work/armor_chat/<id>/      a talk about one model
        session.json           what was said, the program, the versions
        source.glb base.npz    the piece as the talk took it (tool/armor_chat/pack.py)
        view_*.png clay_*.png  the piece now; ref_*.png the user's drawing laid over the same grid
        sample_<n>.png         the n-th proposal of the artist, sample_<n>_sheet.png what it was drawn from
        drawn_<n>/             the piece carved by the n-th drawing (tool/armor_chat/carve.py)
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
from finish_lang import TEXTS, label

ROOT = Path(__file__).resolve().parents[1] / "armor_chat"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import carve as carving  # noqa: E402
import cells  # noqa: E402
import engines  # noqa: E402
import pics  # noqa: E402
import program as PG  # noqa: E402

PASSES = (1, 6)
PAINTERS = ("codex", "openrouter")
# what the drawing should be like, unless the user wrote his own (finish_lang: aiBrief, the same in his language)
BRIEF = ("A clean hard-surface concept. Every plate gets straight or evenly curved crisp edges with a thin worn bevel, flat even surfaces, clean "
         "dark gaps between plates, and small details drawn sharply. No dents, no melted shapes, no new parts. The model came out of a "
         "generator, so it has defects that are not the design: a crumpled, torn or sagging rim, a bent corner, a rivet melted or missing in a "
         "row, a place that differs from its twin on the other side. Repair them.")
SIDES = {"front": "from the front", "left": "from its left side", "back": "from the back", "right": "from its right side",
         "top": "from straight above with its front towards the bottom edge"}
COUNT = {4: "four", 5: "five"}
PICTURES = (".png", ".jpg", ".jpeg", ".webp")
KEEP_DAYS = 14
BODIES = ("smooth", "drawn")   # (bases that differ from the piece as it came)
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


def order(s, views, brief="", theirs=0, again=False, remark=""):
    """what the artist is told: the sheet as it is taken, how it should look, what the user wants"""
    cells_ = ("top left", "top right", "bottom left", "bottom right") if len(views) < 5 else (
        "top left", "top middle", "top right", "bottom left", "bottom middle")
    out = [f"The first attached picture shows one piece of game equipment{'' if s['kind'] == 'other' else ' (' + s['kind'].replace('_', ' ') + ')'} "
           f"{COUNT[len(views)]} times: " + ", ".join(f"{SIDES[v]} ({c})" for v, c in zip(views, cells_)) + ". Redraw the same sheet: the same "
           f"{COUNT[len(views)]} views in the same places, turned the same way, all of them showing the same details, the same size, silhouette, "
           "proportions, plates, openings and colours on the same flat dark background. No text, no frames, no shadows on the background, "
           "nothing but the piece." + (" The left and the right side are the same unless they are clearly meant to differ." if "right" not in views else
                                       " It is worn on one side of the body: its left and its right side differ, keep each as it is.")]
    own = brief.strip()
    out.append("What the drawing should be like: " + (BRIEF if not own or own in TEXTS["aiBrief"] else own))
    n = 2
    if again:
        out.append("The second attached picture is your drawing of it from before. Keep it as it is, in every view, and change only what the user asks now.")
        n = 3
    if theirs:
        out.append(f"The attached picture{'s' * (theirs > 1)} from number {n} on are the user's. Where they show the piece drawn anew, that is the design: "
                   "keep exactly its plates, lines, details and colours in every view, and work out the views it does not show so that they fit it. Where "
                   "they are screenshots of the piece with marks, the marked places are what to put right (do not draw the marks).")
    wish = "\n".join(m["text"] for m in s["messages"] if m["who"] == "you" and m["text"] and not m.get("own"))[-1500:]
    if remark:
        out.append("What the user asks to change now: " + remark[-1500:])
    elif wish:
        out.append("What the user wants: " + wish)
    return "\n\n".join(out)


def question(s, first, report, wrong, last_pass):
    prog = {k: v for k, v in s["program"].items() if v}
    if prog.get("parts"):   # (what was read off the drawing by the cells' numbers is not repeated)
        prog["parts"] = [{k: v for k, v in p.items() if k not in (("outline", "folds", "soft", "inset", "views", "lifts") if p.get("cells") else ("inset",))} for p in prog["parts"]]
    out = ["# The piece\n" + f"{s['kind']}; " + ("symmetric: describe the piece's own left, the twin is made by itself."
                                                if s["symmetric"] else "NOT symmetric: every part is built as given, once.")]
    out.append("# The talk\n" + history(s))
    out.append("# The program so far\n" + (json.dumps(prog, ensure_ascii=False, separators=(",", ":")) if prog.get("parts") or prog.get("shape") or prog.get("base") in BODIES
                                          else "empty: the piece is as the generator made it"))
    if s["refs"] and s["program"].get("base") != "drawn":
        out.append("# The drawing's cells\nNumbered in the close-ups of the " + ", ".join(s["refs"]) + " view" + "s" * (len(s["refs"]) > 1) + "."
                   + ("\n" + "\n".join(s["rounds"]) if s.get("rounds") else ""))
    if report:
        out.append(f"# The last build\n{report['triangles']} triangles, {len(report['built'])} parts built."
                   + ("\nTo correct:\n- " + "\n- ".join([*wrong, *report["notes"]][:40]) if wrong or report["notes"] else "\nEvery part was built."))
    elif wrong:
        out.append("# Your last answer\n- " + "\n- ".join(wrong[:20]))
    if s["program"].get("base") == "drawn" and not prog.get("parts"):
        out.append("The program has just carved the piece by the drawing; the pictures show it so. Do what the user's last message asks beyond that. "
                   "If it is only to follow the drawing, look whether something that stands out from the body is flat or torn in the clay, and leave the rest alone: "
                   "no parts and \"done\": true is a good answer. In \"say\" tell the user what now follows the drawing and what still differs. Answer with the JSON object only.")
    elif first:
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

    def carve(t, folder, s):
        """the piece carved by the drawing, the talk's program from now on; False: it did not come out, plates it is"""
        n = 1 + max([int(p.name[6:]) for p in folder.glob("drawn_*") if p.is_dir() and p.name[6:].isdigit()], default=0)
        try:
            if not (folder / "hull.npz").is_file():   # (a talk from before there was carving)
                kit(t, folder, "views")
            FA.execute(t, folder, [sys.executable, "-u", str(ROOT / "carve.py"), str(folder), f"drawn_{n}"])
        except Exception as e:
            t.check()
            print("armor_chat: the drawing is not carved in:", repr(e)[:300], flush=True)
            return False
        s["program"] = {**PG.EMPTY, "base": "drawn", "drawing": n, "symmetric": s["symmetric"]}
        (folder / "program.json").write_text(json.dumps(s["program"]), encoding="utf-8")
        return True

    def pictures(s, folder, boxes=None):
        built = bool(s["program"].get("parts") or s["program"].get("shape") or s["program"].get("base") in BODIES)
        close = [q for v in s["refs"] for q in cells.tiles(folder, s["refs"], v, built)] if s["program"].get("base") != "drawn" else []
        return pics.sheet(folder, s["refs"], built, boxes) + close + [("a picture from the user, not laid over the grid", folder / f) for f in s["loose"][-3:]]

    def take(s, folder, files, views=()):
        """the user's pictures: laid over our views when they show the piece's views on a flat background. views: how they lie on
        a drawing made from our own sheet"""
        laid = 0
        for f in files:
            tag = Path(f).stem
            try:
                got = pics.align(folder / f, folder, tag, s["symmetric"], views=views)
            except Exception as e:   # (no cutter's weights, a broken file: it is still shown as a picture)
                print("armor_chat: a picture is not laid over the views:", repr(e)[:200], flush=True)
                got = []
            for g in got:
                s["refs"][g["view"]] = g["file"]
                for p in s["program"].get("parts", []):   # (the numbers were those of the drawing before)
                    if g["view"] in (p["cells"] if isinstance(p.get("cells"), dict) else (p.get("view"),)):
                        p.pop("cells", None)
                (folder / f"cells_{g['view']}.npz").unlink(missing_ok=True)
            if got:
                laid += 1
            else:
                s["loose"].append(f)
        store(folder, s)
        return laid

    def ready(t, folder, s):
        """the piece taken apart and seen from every side, once for a talk"""
        if (folder / "base.npz").is_file():
            return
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

    def propose(t, folder, painter, model, brief, again, remark):
        """a clean drawing of the piece from our own renders of it and the user's pictures; it waits for the user's word"""
        import refgen
        s = load(folder)
        t.set_progress(0.01)
        ready(t, folder, s)
        n = 1 + max([m["proposal"] for m in s["messages"] if m.get("proposal")], default=0)
        views, sheet, out = pics.sheet_views(folder), folder / f"sample_{n}_sheet.png", folder / f"sample_{n}.png"
        pics.model_sheet(folder, sheet, views)
        theirs = [folder / p for m in s["messages"] if m["who"] == "you" for p in m.get("pics", []) if (folder / p).is_file()][-2:]
        before = [folder / f"sample_{again}.png"] if again else []
        words = order(s, views, brief, len(theirs), bool(before), remark)
        (folder / f"sample_{n}.txt").write_text(words, encoding="utf-8")
        who = "Codex" if painter == "codex" else model
        s["messages"].append({"who": "app", "text": label("aiSheet").format(who), "time": time.strftime("%Y-%m-%dT%H:%M:%S"), "pics": [sheet.name]})
        stage(t, folder, s, label("aiDraws").format(who))
        t.set_progress(0.1)
        if painter == "codex":
            refgen.codex_image(words, [sheet, *before, *theirs], out)
        else:
            refgen.openrouter_image(T.load_config().get("openrouter_key"), model, words, [sheet, *before, *theirs], out, "1:1" if len(views) < 5 else "3:2")
            s["cost"] = round((s.get("cost") or 0) + (refgen.spent(model)["last"] or 0), 4)
        t.check()
        t.set_progress(0.9)
        # laid over the views at once: one that does not fit is told now, not after the user has said yes to it
        seen = [g["view"] for g in pics.align(pics.tidy(out), folder, out.stem, s["symmetric"], "first_view_", views)]
        say(folder, s, "app", label("aiDrawn" if seen else "aiDrawnBad"), pics=[out.name], proposal=n, sheet=sheet.name, by=who,
            views=[v for v in views if v in seen], missing=[v for v in views if v not in seen])
        return {"chat": folder.name, "result": None, "sample": (folder / out.name).as_posix(), "sheet": sheet.as_posix()}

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

    def turn(t, folder, files, engine, model, passes, accepted):
        s = load(folder)
        t.set_progress(0.01)
        ready(t, folder, s)
        if files:
            if accepted:   # (the user has said yes to this one: every view is taken from it)
                s["refs"] = {}
                s["loose"] += files[1:]
            for f in folder.glob("first_view_*.png"):
                shutil.copyfile(f, folder / f.name[6:])
            laid = take(s, folder, files[:1] if accepted else files, pics.sheet_views(folder) if accepted else ())
            if laid and not accepted:
                say(folder, s, "app", label("aiLaid"))
            if s["program"].get("parts") or s["program"].get("shape"):   # (the views again show the piece as it is now)
                kit(t, folder, "build", 0.04, 0.06)
        report, wrong, built, cost, dud, boxes = None, [], False, 0.0, 0, {}
        if s["refs"] and not all((folder / f"cells_{v}.npz").is_file() for v in s["refs"]):
            stage(t, folder, s, label("aiCarves"))
            worn = json.loads((folder / "piece.json").read_text(encoding="utf-8")).get("rigged")
            cells.make(folder, s["refs"], s["symmetric"])
            pics.follow(folder, s["refs"], s["symmetric"], 12.0 if worn else 60.0)
            s["rounds"] = cells.words(folder, s["refs"])
            t.set_progress(0.06)
            if carve(t, folder, s):
                report = kit(t, folder, "build", 0.12, 0.2)
                built = True
                shot = f"shot_{len(s['messages'])}.jpg"
                pics.glance(folder, folder / shot)
                bare = "top" not in s["refs"] and carving.closed_above(folder)
                say(folder, s, "app", label("aiCarved") + (" " + label("aiNoTop") if bare else ""), pics=[shot])
            store(folder, s)
        system = (ROOT / "rules.md").read_text(encoding="utf-8")
        start = 0.2 if built else 0.08
        step = (0.84 - start) / passes
        n = 0
        while n < passes:
            a = start + step * n
            t.set_progress(a)
            stage(t, folder, s, label("aiLooks").format(n + 1, passes))
            try:
                text, more = engines.ask(engine, system, question(s, n == 0, report, wrong, n == passes - 1), pictures(s, folder, boxes), folder, model)
            except engines.Refused as e:
                t.check()
                if not built:
                    raise
                t.set_lines([*t.lines, e.detail])   # (the drawing is carved in already: the user gets that)
                say(folder, s, "app", label(e.key) + " " + label("aiUnchecked"))
                break
            t.check()
            cost += more.get("cost") or 0
            (folder / f"answer_{len(s['messages'])}.txt").write_text(text, encoding="utf-8")
            try:
                got = PG.extract(text)
            except ValueError:
                dud += 1
                if dud > 1:
                    if not built:
                        raise RuntimeError(label("aiWords")) from None
                    say(folder, s, "app", label("aiWords") + " " + label("aiUnchecked"))
                    break
                wrong = ["it was not one JSON object: answer with the JSON object only"]
                continue   # (asked again, the pass is not spent)
            before = json.dumps(s["program"], sort_keys=True)
            s["program"], wrong = PG.merge(s["program"], got)
            s["program"]["symmetric"] = s["symmetric"]
            changed = json.dumps(s["program"], sort_keys=True) != before
            words = str(got.get("say") or "").strip()[:1500]
            if changed:
                wrong += pics.close_middle(folder, s["refs"], s["program"])
                wrong += cells.apply(folder, s["refs"], s["program"], s["symmetric"])
                stage(t, folder, s, label("aiBuilds").format(n + 1, passes))
                (folder / "program.json").write_text(json.dumps(s["program"], ensure_ascii=False), encoding="utf-8")
                report = kit(t, folder, "build", a + step * 0.7, a + step)
                built = True
                missing, boxes = pics.judge(folder, s["refs"], s["program"].get("base"))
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
        return {**await asyncio.to_thread(engines.available, cfg), "signed_out": await asyncio.to_thread(engines.signed_out),
                "openrouter_model": cfg.get("assistant_openrouter_model") or engines.OPENROUTER_MODEL,
                "openrouter_image_model": cfg.get("openrouter_image_model") or "google/gemini-2.5-flash-image"}

    @app.get("/api/equip/finish/chat/{key}")
    async def look(key: str):
        return await asyncio.to_thread(show, room(key))

    @app.post("/api/equip/finish/chat")
    async def send(req: Request):
        """{chat | path + run, kind, text, images: [paths]} and what to do -> {id: the task, token, chat}
        draw: a proposal of the artist {painter, painter_model, brief, again: the proposal to change by the text}
        otherwise the piece is corrected {engine, model, passes, accept: the proposal to do it by}"""
        r = await req.json()
        text, wants = str(r.get("text") or "").strip()[:4000], r.get("draw") is True
        engine = r.get("painter" if wants else "engine")
        if engine not in (PAINTERS if wants else engines.ASK) or not isinstance(r.get("passes", 3), int):
            raise HTTPException(400, "finish.invalid")
        if not engines.available(T.load_config())[engine]:
            raise HTTPException(400, "finish." + {"claude": "noClaude", "codex": "noCodex", "openrouter": "noRouter"}[engine])
        images = [allowed(p) for p in (r.get("images") or [])[:6]]
        if any(p.suffix.lower() not in PICTURES or not p.is_file() or p.stat().st_size > 40_000_000 for p in images):
            raise HTTPException(400, "finish.aiPicture")
        if not text and not images and not wants and not r.get("accept"):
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
        drawn = {m["proposal"]: m for m in s["messages"] if m.get("proposal") and (folder / m["pics"][0]).is_file()}
        accept, again = r.get("accept"), r.get("again") if wants else None
        if accept is not None and (wants or not drawn.get(accept, {}).get("views")) or again is not None and again not in drawn:
            raise HTTPException(400, "finish.invalid")
        model = str(r.get("painter_model" if wants else "model") or "").strip()[:120] or None
        if wants and engine == "openrouter":
            model = model or T.load_config().get("openrouter_image_model") or "google/gemini-2.5-flash-image"
        if not wants:
            s["engine"], s["model"] = engine, model
        s["stage"] = label("aiReads")
        files = []
        for p in images:
            name = f"in_{len(s['messages'])}_{len(files)}{p.suffix.lower()}"
            shutil.copyfile(p, folder / name)
            files.append(name)
        # (own: the button's words, not a wish of the user's for the artist)
        words = text or (label("aiAccepted").format(accept) if accept else "" if files or not wants else label("aiRedraw" if again else "aiSample"))
        say(folder, s, "you", words, pics=files, **({} if text or files else {"own": True}))
        passes = max(PASSES[0], min(PASSES[1], r.get("passes", 3)))
        brief = str(r.get("brief") or "")[:3000]
        if accept:
            files = [drawn[accept]["pics"][0], *files]

        def job(t):
            try:
                if wants:
                    return propose(t, folder, engine, model, brief, again if text else None, text if again else "")
                return turn(t, folder, files, engine, model, passes, bool(accept))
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
