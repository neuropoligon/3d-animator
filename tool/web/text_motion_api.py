"""«Character → Animations → By description» in the web UI: a phrase -> takes on the character -> the chosen one kept
(tool/text_motion.py). mount(...) is called by server.py once its own helpers exist."""
from pathlib import Path

from fastapi import HTTPException, Request

import i18n
import sf3d_tool as T
import sf3d_ui as UI
import text_motion as TM
from i18n import t as _t


def said(e: TM.Refused) -> str:
    return _t("web." + e.key) + (f"\n{e.detail}" if e.detail else "")


def mount(app, char, char_task, page_or_note):
    import fbxanim as FA
    from pages import inject

    def rigged(v: str) -> Path:
        r = UI._rigged_path(v)
        if not r or not Path(r).exists():
            raise HTTPException(404, _t("cc.none"))
        return Path(r)

    def clips_glb(v: str) -> Path:
        return Path(UI._clips_file(rigged(v), "text"))

    def who(v: str) -> str:
        return v.split("/", 1)[-1]

    def task(v: str, fn, what: str, key: str):
        def run(t):
            try:
                return fn(t)
            except TM.Refused as e:
                raise RuntimeError(said(e)) from None
        return char_task(key, v, run, what)

    @app.get("/api/anim/text/state")
    def text_state(id: str):
        v, cfg = char(id), T.load_config()
        d = TM.draft(cfg, who(v))
        try:
            on = set(TM.on_character(clips_glb(v)))
        except HTTPException:
            on = set()
        ru = i18n.LANG == "ru"
        return {"missing": TM.missing(), "home": str(TM.home()), "translators": TM.translators(cfg), "folder": str(TM.CLIPS),
                "longest": TM.LONGEST,
                "book": [{"id": b["id"], "text": b["ru" if ru else "en"], "seconds": b["seconds"], "loop": b["loop"]} for b in TM.BOOK],
                "draft": d and {k: d.get(k) for k in ("text", "en", "seconds", "loop", "place", "when")} | {
                    "takes": [{"name": t["name"], "seconds": round(t["frames"] / TM.FPS, 1)} for t in d["takes"]]},
                "kept": [{"name": c["name"], "text": c["text"], "label": c["label"], "loop": c["loop"], "on": c["name"] in on} for c in TM.library()]}

    @app.post("/api/anim/text/make")
    async def text_make(req: Request):
        p = await req.json()
        v = char(p.get("id") or "")
        rig = rigged(v)

        def run(t):
            lines = []

            def say(key, *a):
                lines.append(_t("web." + key, *a))
                t.set_lines(list(lines))
            UI.unload_model()   # (the picture's model leaves the card)
            s = TM.make(T.load_config(), rig, who(v), p, say)
            return {"en": s["en"], "takes": len(s["takes"])}
        return task(v, run, "text_make", "web.task_tm_make")

    @app.post("/api/anim/text/keep")
    async def text_keep(req: Request):
        p = await req.json()
        v = char(p.get("id") or "")
        rig, glb = rigged(v), clips_glb(v)

        def run(t):
            t.set_lines([_t("web.tm_s_body")])
            r = TM.keep(T.load_config(), rig, who(v), glb, str(p.get("take") or ""), str(p.get("name") or ""))
            t.set_lines([_t("web.tm_kept_as", r["name"])])
            return r
        return task(v, run, "text_keep", "web.task_tm_keep")

    @app.post("/api/anim/text/put")
    async def text_put(req: Request):
        """A kept clip put onto this character, or taken off him (it stays in the folder)"""
        p = await req.json()
        v = char(p.get("id") or "")
        rig, glb, name, on = rigged(v), clips_glb(v), str(p.get("name") or ""), bool(p.get("on"))
        if name not in {c["name"] for c in TM.library()}:
            raise HTTPException(404, _t("web.tm_no_take"))

        def run(t):
            t.set_lines([_t("web.tm_s_body")])
            have = [n for n in TM.on_character(glb) if n != name]
            return {"clips": TM.rebuild(T.load_config(), rig, glb, have + [name] if on else have)}
        return task(v, run, "text_put", "web.task_tm_put" if on else "web.task_tm_off")

    @app.post("/api/anim/text/delete")
    async def text_delete(req: Request):
        """A kept clip into the Recycle Bin (its FBX and its note), off this character too"""
        import remove
        p = await req.json()
        v, name = char(p.get("id") or ""), str(p.get("name") or "")
        c = next((x for x in TM.library() if x["name"] == name), None)
        if not c:
            raise HTTPException(404, _t("web.tm_no_take"))
        rig, glb = rigged(v), clips_glb(v)

        def run(t):
            t.set_lines([_t("web.tm_s_body")])
            have = TM.on_character(glb)
            if name in have:
                TM.rebuild(T.load_config(), rig, glb, [n for n in have if n != name])
            f = Path(c["path"])
            remove.to_bin([x for x in (f, f.with_suffix(".json")) if x.exists()])
            return {"name": name}
        return task(v, run, "text_delete", "web.task_tm_delete")

    @app.get("/editor/textmotion")
    def editor_textmotion(id: str):
        v = char(id)

        def page():
            cfg = T.load_config()
            d = TM.draft(cfg, who(v))
            if not d:
                raise ValueError(_t("web.tm_no_draft"))
            clips = [{"name": t["name"], "label": _t("web.tm_take", i + 1), "group": _t("web.tm_takes"), "loop": d["loop"]}
                     for i, t in enumerate(d["takes"])]
            return inject(FA.viewer_html(TM.draft_dir(cfg, who(v)) / "takes.glb", {"clips": clips, "travel": True, "replay": True}))
        return page_or_note(page)
