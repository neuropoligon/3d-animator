"""An improved piece goes back to the folder its model came from (the user, 2026-12-25: the app is not where models are
kept): beside it as <name>_improved.glb, or in its place.

Nothing is overwritten for good: a replaced file goes to the Windows Recycle Bin, a name that is taken gets a number.
A character's own piece (export/character/<model>/armor) is only replaced, with its body mask: every GLB in that folder
is worn, a second one beside it would be put on over the first.

The working folder of a run (work/armor_finish/<id>, tens of megabytes) is needed by the open page alone once the version
it shows is saved: it goes to the Recycle Bin when another model is chosen (drop) or a day later (sweep), and with it the
earlier attempts at the same model, which no page can open any more. A model with nothing saved keeps its runs.

origin.json  in every run: the model it was made from, and the first run of its line (a repaint continues a run)
saved.json   in the first run of a line: what was saved where, and the sums of the files put in the model's place
"""

import hashlib, json, os, re, shutil, time, uuid
from pathlib import Path

import remove as RM

WORN = ("armor", "clothes", "weapons")
DAY = 86400


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(path):
    try:
        return json.loads(path.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return {}


def worn(src):
    return src.parent.name in WORN and src.parent.parent.parent.name == "character"


def note(folder, src, parent=None):
    """Which model a run was made from. src: None when a repaint does not know it (a run made before this file)."""
    org = load(parent / "origin.json") if parent else {}
    org = {"path": org.get("path") or (str(src) if src else None), "root": org.get("root") or (parent or folder).name}
    (folder / "origin.json").write_text(json.dumps(org), encoding="utf8")


def _put(made, dest, free=False):
    """A copy written whole under a name of its own, then named: a half-written model is never seen. free: only to a
    name nobody has (False when it is taken)."""
    part = dest.with_name(f".{dest.stem}.{uuid.uuid4().hex[:8]}.part")
    try:
        shutil.copyfile(made, part)
        if free:
            try:
                os.rename(part, dest)
            except FileExistsError:
                return False
        else:
            os.replace(part, dest)
        return True
    finally:
        part.unlink(missing_ok=True)


def save(folder, how, path=None):
    """how: «beside» or «replace». path: the model, for a run with no origin.json. -> where it was saved.
    ValueError(<a key of finish_lang>) when it may not be."""
    org = load(folder / "origin.json")
    if not org.get("path"):
        org = {"path": path, "root": org.get("root") or folder.name}
    if not org["path"]:
        raise ValueError("invalid")
    src, root, made = Path(org["path"]), folder.parent / org["root"], folder / "result.glb"
    if not src.parent.is_dir():
        raise ValueError("saveGone")
    done = load(root / "saved.json") or {"ids": {}, "sums": []}
    mine, new = done["ids"].setdefault(folder.name, {}), digest(made)
    if how == "beside":
        if worn(src):
            raise ValueError("saveWorn")
        dest = Path(mine["beside"]) if mine.get("beside") else None
        if not dest or not dest.is_file() or digest(dest) != new:   # (pressed twice: the same file)
            stem, n = re.sub(r"_improved(_\d+)?$", "", src.stem), 1
            while True:
                dest = src.with_name(f"{stem}_improved{'' if n == 1 else f'_{n}'}.glb")
                if not dest.exists() and _put(made, dest, free=True):
                    break
                n += 1
    else:
        dest = src
        if not src.is_file() or digest(src) != new:
            known = {digest(root / "source.glb"), *done["sums"]} if (root / "source.glb").is_file() else set(done["sums"])
            if src.is_file() and digest(src) not in known:
                raise ValueError("saveChanged")   # (fitted or made again since: that work is not thrown away)
            mask = folder / "result.mask.json"
            old = [src]
            if worn(src):   # (what was measured on the old mesh goes with it)
                old.append(src.with_suffix(".clearance.json"))
                if mask.is_file():
                    old += [src.with_suffix(".mask.json"), src.with_suffix(".base_mask.json")]
            RM.to_bin([p for p in old if p.is_file()])
            _put(made, src)
            if worn(src) and mask.is_file():
                _put(mask, src.with_suffix(".mask.json"))
            done["sums"].append(new)
    mine[how] = str(dest)
    (root / "saved.json").write_text(json.dumps(done), encoding="utf8")
    return dest


def _line(base, root):
    return [d for d in base.iterdir() if d.is_dir() and (d.name == root or load(d / "origin.json").get("root") == root)]


def drop(folder, busy=()):
    """The working folders of a line whose shown version is saved, with the earlier attempts at the same model, into the
    Recycle Bin. busy: the runs tasks work on."""
    org = load(folder / "origin.json")
    root, when = org.get("root") or folder.name, (folder / "result.glb").stat().st_mtime
    kept = load(folder.parent / root / "saved.json").get("ids", {}).get(folder.name, {})
    new = digest(folder / "result.glb") if kept else None
    if not any(Path(p).is_file() and digest(p) == new for p in kept.values()):
        return []
    line = _line(folder.parent, root)
    if any(d.name in busy for d in line):
        return []
    line += [d for d in folder.parent.iterdir() if d not in line and d.name not in busy and org.get("path")
             and load(d / "origin.json").get("path") == org["path"]
             and (d / "result.glb").is_file() and (d / "result.glb").stat().st_mtime < when]
    RM.to_bin(line)
    return [d.name for d in line]


def sweep(base, busy=()):
    """The lines saved over a day ago whose page was closed without choosing another model; the last run must be saved."""
    for f in list(base.glob("*/saved.json")):
        try:
            if time.time() - f.stat().st_mtime > DAY:
                line = [d for d in _line(base, f.parent.name) if (d / "result.glb").is_file()]
                drop(max(line, key=lambda d: (d / "result.glb").stat().st_mtime), busy)
        except (OSError, ValueError):
            pass   # (a file still open somewhere: next time)
