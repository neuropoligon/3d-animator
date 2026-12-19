"""The clip editor in the web UI («Character → Animations → Edit»): the page tool/anim_fix_editor.html at
/editor/animfix (its layers' code /editor/animfix/core.mjs = tool/anim_fix_core.mjs, the same the bake runs), its
requests /api/animfix/* answered by tool/anim_fix.py (layers beside the clip file, the bake into <stem>_<kind>_fix.glb).
mount(app, allowed, char) is called by server.py once its own helpers exist."""
import json
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse

import i18n
from i18n import t as _t

TOOL = Path(__file__).resolve().parent.parent
PAGE = TOOL / "anim_fix_editor.html"
CORE = TOOL / "anim_fix_core.mjs"


def mount(app, allowed, char, tasks=None, Task=None):
    import anim_fix as AF
    import anims as AN
    import sf3d_ui as UI
    from pages import inject

    def rigged(cid: str) -> Path:
        r = UI._rigged_path(char(cid))
        if not r or not Path(r).exists():
            raise HTTPException(404, _t("cc.none"))
        return Path(r)

    def src_of(cid: str, kind: str):
        """the clips to edit: the character's clip file (anim / fbx) or a gallery block «gal:<group>» on its model"""
        if kind.startswith("gal:"):
            c = AF.gallery(rigged(cid), kind[4:])
            if not c.clips.exists() or not Path(str(c.clips) + ".done").exists():
                raise HTTPException(404, _t("af.gal_missing", kind[4:]))
            allowed(str(c.clips))
            return c
        v = char(cid)
        p = AN._files(v).get("anim" if kind == "anim" else "fbx")
        if not p:
            raise HTTPException(404, _t("cc.none"))
        return Path(allowed(str(p)))

    def weapons(cid: str) -> list:
        """What the character can hold while a clip is fixed: its OWN weapons first (export/.../weapons/<item>.glb, skinned
        to its skeleton - the page binds them to the model's bones, so they sit as in the game), then the viewer's
        standard sword / shield / two-hander for the kinds it has none of, put by its own hand (fbxanim's goblin presets).
        [{id, label, url, own}] + for a standard one {bone, scale, grip, fit, ref_height}."""
        import fbxanim as FA
        import wear_files as WF
        from glbfix import set_metallic
        tx = i18n.catalog()
        out, have = [], set()
        try:
            r = rigged(cid)
        except HTTPException:
            return out
        for item, glb, fit in WF.items_in(r.parent):
            if glb is None or glb.parent.name != "weapons":
                continue
            style = ""
            try:
                style = (json.loads(fit.read_text(encoding="utf-8")).get("procedural") or {}).get("style") or "" if fit else ""
            except (OSError, ValueError):
                pass
            label = tx.get("ag.style_" + style) or item
            if style.startswith("shield_") and label != item:
                label = f"{_t('ag.held_shield')}: {label.lower()}"
            have.add("shield" if style.startswith("shield_") else style.replace("weapon_", ""))
            try:
                out.append({"id": item, "label": label, "url": "/file=" + Path(allowed(str(glb))).as_posix(), "own": True})
            except HTTPException:
                continue
        seen = {}
        for w in out:   # (two of one kind: told apart by their file names)
            seen[w["label"]] = seen.get(w["label"], 0) + 1
        for w in out:
            if seen[w["label"]] > 1:
                w["label"] = f"{w['label']} ({w['id']})"
        sets = FA.WEAPON_SETS
        std = (("sword", "ag.style_weapon_sword", sets[_t("anim.goblin_sword_and_shield")][0]),
               ("shield", "ag.held_shield", sets[_t("anim.goblin_sword_and_shield")][1]),
               ("greatsword", "ag.style_weapon_greatsword", sets[_t("anim.goblin_two_handed_sword")][0]))
        for wid, key, p in std:
            src = None if wid in have else FA._weapon_glb(p["model"])
            if src is None:
                continue
            try:
                tmp = AF._work() / "weapons" / f"{p['model']}.glb"
                if not tmp.exists() or tmp.stat().st_mtime < src.stat().st_mtime:
                    tmp.parent.mkdir(parents=True, exist_ok=True)
                    tmp.write_bytes(src.read_bytes())
                    set_metallic(tmp, 0.25, 0.85)   # (the item GLBs lack metallicFactor: a mirror otherwise)
                    tmp.write_bytes(FA.shrink_glb(tmp, 512))
                out.append({"id": "std_" + wid, "label": _t(key), "url": "/file=" + Path(allowed(str(tmp))).as_posix(), "own": False,
                            "bone": p["bone"], "scale": p["scale"], "grip": p["grip"], "ref_height": 1.0,
                            "fit": "forearm" if p["bone"].endswith("ForeArm") else "grip"})
            except Exception:  # noqa: BLE001  (a broken item file: the clip opens without that weapon)
                continue
        return out

    def page(cid: str, kind: str, clip: str) -> str:
        src = src_of(cid, kind)
        st = AF.state(src)
        gal = isinstance(src, AF.Clips)
        data = {"id": cid, "kind": kind if gal else ("anim" if kind == "anim" else "fbx"),
                "glb": "/file=" + (src.model if gal else src).as_posix(), "clipsGlb": "/file=" + src.clips.as_posix() if gal else None,
                "clip": clip, "clips": AF.glb_clips(AF._clips(src)), "fix": {n: e["layers"] for n, e in st.items()},
                "time": {n: e["time"] for n, e in st.items() if e.get("time")},
                "baked": {n: e["baked"] for n, e in st.items() if e.get("baked") is not None},
                "baked_time": {n: e["baked_time"] for n, e in st.items() if e.get("baked") is not None},
                "fist": AF.fist_of(src) or None, "game": AF.load(src).get("game") or "", "weapons": weapons(cid),
                "core": "/editor/animfix/core.mjs", "api": "/api/animfix",
                "tx": {k: v for k, v in i18n.catalog().items() if k.startswith("af.")}}
        text = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
        return inject(i18n.fill(PAGE.read_text(encoding="utf-8")).replace("@@DATA@@", text))

    @app.get("/editor/animfix")
    def editor_animfix(id: str, kind: str = "fbx", clip: str = ""):
        try:
            return HTMLResponse(page(id, kind, clip), headers={"Cache-Control": "no-store"})
        except HTTPException as e:
            return HTMLResponse(f"<!doctype html><meta charset=utf-8><body style='background:#1d2126;color:#dde1e5;"
                                f"font:14px system-ui;display:grid;place-items:center;height:100vh;margin:0'>{e.detail}</body>")

    @app.get("/editor/animfix/core.mjs")
    def editor_animfix_core():
        return FileResponse(CORE, media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @app.get("/api/animfix/state")
    def animfix_state(id: str):
        out = {}
        for kind in AF.KINDS:
            try:
                src = src_of(id, kind)
            except HTTPException:
                continue
            st = AF.state(src)
            out[kind] = {"clips": {n: {"layers": len(e["layers"]), "time": bool(e.get("time")),
                                       "baked": e.get("baked") is not None and e["baked"] == e["layers"] and e["baked_time"] == e["time"]}
                                   for n, e in st.items()},
                         "file": AF.fix_glb(src).name if AF.fix_glb(src).exists() else None}
        return out

    @app.get("/api/animfix/gallery")
    def animfix_gallery(id: str):
        """the character's gallery groups: made (editable) or not, how many of their clips are fixed"""
        import anim_gallery as AG
        import sf3d_tool as T
        r = rigged(id)
        out = []
        for b in AG.blocks(T.load_config(), r):
            c = AF.gallery(r, b["key"])
            made = c.clips.exists() and Path(str(c.clips) + ".done").exists()
            st = AF.state(c) if made else {}
            out.append({"key": b["key"], "label": b["label"], "clips": len(b["clips"]), "made": made, "fresh": bool(b.get("ready")),
                        "fixed": len([n for n, e in st.items() if e.get("layers") or e.get("time")])})
        return {"groups": out}

    @app.post("/api/animfix/build_block")
    async def animfix_build_block(req: Request):
        """a gallery group made on the character (Blender retargets its clips, ~1 min per 50) - in the app's queue"""
        import anim_gallery as AG
        import sf3d_tool as T
        p = await req.json()
        cid, group = p.get("id") or "", str(p.get("group") or "")
        r = rigged(cid)

        def run(task):
            task.set_lines([_t("af.gal_building", group)])
            glb = AG.build_block(T.load_config(), r, group, log=lambda m: task.set_lines([str(m)]))
            return {"glb": str(glb), "group": group}
        if tasks is None or Task is None:
            return {"error": "no task queue"}
        t = tasks.submit(Task("char", _t("af.gal_task") + " · " + group, run, meta={"char": cid, "what": "anim_block", "group": group}))
        return {"ok": True, "task": t.summary()}

    @app.post("/api/animfix/save")
    async def animfix_save(req: Request):
        p = await req.json()
        src = src_of(p.get("id") or "", p.get("kind") or "fbx")
        return {"ok": True, "state": AF.save(src, p.get("clips") or {}, p.get("times") or {})}

    @app.post("/api/animfix/apply")
    async def animfix_apply(req: Request):
        import asyncio
        p = await req.json()
        src = src_of(p.get("id") or "", p.get("kind") or "fbx")
        AF.save(src, p.get("clips") or {}, p.get("times") or {})
        try:
            res = await asyncio.to_thread(AF.bake, src)
        except RuntimeError as e:
            return {"error": str(e)}
        return {"ok": True, **res}

    @app.post("/api/animfix/to_game")
    async def animfix_to_game(req: Request):
        import asyncio
        p = await req.json()
        src = src_of(p.get("id") or "", p.get("kind") or "fbx")
        try:
            res = await asyncio.to_thread(AF.to_game, src, str(p.get("target") or ""))
        except (ValueError, RuntimeError, OSError) as e:
            return {"error": str(e)}
        return {"ok": True, **res}

    @app.post("/api/animfix/revert")
    async def animfix_revert(req: Request):
        import asyncio
        p = await req.json()
        src = src_of(p.get("id") or "", p.get("kind") or "fbx")
        try:
            res = await asyncio.to_thread(AF.revert, src, str(p.get("clip") or ""))
        except RuntimeError as e:
            return {"error": str(e)}
        return {"ok": True, **res}
