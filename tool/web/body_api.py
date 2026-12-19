"""Preview and download the same goblin with different default GLB weights."""
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from fastapi import HTTPException, Query, Response
from i18n import t
import goblin_body as gb
import body_morph as bm
from goblin_reference import REFERENCES

_lock = Lock()


# //#GPT: reuse a prepared mesh until the rig or pilot registration changes.
@lru_cache(maxsize=1)
def prepared(src, reg, versions, references, lids):
    with TemporaryDirectory() as temp:
        path = Path(temp)/"base.glb"
        gb.build(src, reg, path, references, lids=lids)
        return bm.GLB(path)


# //#GPT: only the pilot rig is supported. Never write into the character folder.
def mount(app, config):
    @app.get("/api/char/body.glb")
    def body(lean: int = Query(0, ge=0, le=100), full: int = Query(0, ge=0, le=100),
             muscle: int = Query(0, ge=0, le=100), download: bool = False,
             reference: str = "", amount: int = Query(0, ge=0, le=100)):
        if (reference and any((lean, full, muscle))) or (amount and not reference):
            raise HTTPException(422, t("web.body_mode"))
        if lean and full:
            raise HTTPException(422, t("web.body_opposite"))
        cfg = config()
        src = Path(cfg["export_dir"])/"character"/gb.BASE/f"{gb.BASE}_landmarks_rigged.glb"
        reg = Path(cfg["work_dir"])/"body_morph"/"reg_tool"/"reg.npz"
        try:
            candidates = [(key, reg.parent.parent/folder/"reg.npz") for key, folder in REFERENCES.items()]
            refs = tuple((key, path) for key, path in candidates if path.is_file())
            if reference and reference not in dict(refs):
                raise HTTPException(422, t("web.body_mode"))
            versions = tuple(p.stat().st_mtime_ns for p in (src, reg, *(path for _, path in refs)))
            # //#GPT: invalidate preview and export together when the pilot's eyelids are rebuilt.
            lids = reg.parent.parent/"lid_pilot"/"model_eyes.glb"
            if lids.is_file():
                versions += (lids.stat().st_mtime_ns,)
            else:
                lids = None
            with _lock, TemporaryDirectory() as temp:
                g = prepared(src, reg, versions, refs, lids)
                mesh = g.j["meshes"][bm.body_of(g)]
                # //#GPT: reset every build weight per request so a previous export cannot leak into preview.
                names = mesh["extras"]["targetNames"]
                weights = dict(zip(gb.KEYS, (lean, full, muscle)))
                weights.update({key: amount if reference == key else 0 for key, _ in refs})
                for key, value in weights.items():
                    mesh["weights"][names.index(key)] = value/100
                suffix = f"{reference}_{amount}" if reference else f"{lean}_{full}_{muscle}"
                path = Path(temp)/f"goblin_{suffix}.glb"
                g.save(path)
                headers = {"Cache-Control": "no-store"}
                if download:
                    headers["Content-Disposition"] = f'attachment; filename="{path.name}"'
                return Response(path.read_bytes(), media_type="model/gltf-binary", headers=headers)
        except (FileNotFoundError, ValueError, KeyError) as error:
            raise HTTPException(409, t("web.body_missing")) from error
