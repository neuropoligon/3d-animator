"""The assistant's program of parts: what an AI may answer, checked and merged (no Blender, no network here).

The AI never runs code: it answers with one JSON object, {say, done, base, base_material, materials, shape, set, remove};
merge() puts it over the program so far, keeps what is right and tells what is wrong in words the AI can act on."""
import json
import re

VIEWS = ("front", "left", "back", "right", "top")
SIDES = ("both", "middle", "one")
MAX_PARTS, MAX_POINTS, MAX_SHAPE = 90, 60, 24
EMPTY = {"base": "keep", "drawing": 0, "base_material": None, "materials": {}, "shape": [], "parts": []}


def extract(text):
    """the JSON object of an answer, with whatever stands round it (a fence, a sentence) -> dict"""
    s = text or ""
    i = s.find("{")
    while i >= 0:
        try:
            v, _ = json.JSONDecoder().raw_decode(s[i:])
            if isinstance(v, dict) and any(k in v for k in ("say", "set", "done", "shape", "materials", "base", "remove")):
                return v
        except ValueError:
            pass
        i = s.find("{", i + 1)
    raise ValueError("no JSON object")


def _num(v, lo, hi):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
        raise ValueError(f"{v!r} is not a number")
    return round(max(lo, min(hi, float(v))), 2)


def _point(p, view):
    """[x, y] or [view, x, y]"""
    if not isinstance(p, (list, tuple)) or len(p) not in (2, 3):
        raise ValueError(f"a point is [x, y] or [view, x, y], not {json.dumps(p)[:60]}")
    if len(p) == 3:
        if p[0] not in VIEWS:
            raise ValueError(f"unknown view {p[0]!r}")
        return [p[0], _num(p[1], -200, 1200), _num(p[2], -200, 1200)]
    if view not in VIEWS:
        raise ValueError('a "view" is missing')
    return [_num(p[0], -200, 1200), _num(p[1], -200, 1200)]


def _points(v, view, least):
    if not isinstance(v, list) or not least <= len(v) <= MAX_POINTS:
        raise ValueError(f"needs a list of {least} to {MAX_POINTS} points")
    out = []
    for p in (_point(p, view) for p in v):
        if not out or p != out[-1]:
            out.append(p)
    if len(out) > least and out[0] == out[-1]:
        out.pop()
    if len(out) < least:
        raise ValueError(f"needs at least {least} different points")
    return out


def _side(p):
    s = p.get("side", "both")
    if s not in SIDES:
        raise ValueError(f"side is one of {', '.join(SIDES)}")
    return s


def part(p, materials):
    """one part as the kit takes it"""
    kind = p.get("type")
    if kind not in ("plate", "strip", "round", "rivets"):
        raise ValueError(f"unknown type {kind!r}; use plate, strip, round or rivets")
    view = p.get("view")
    out = {"id": p["id"], "type": kind, "side": _side(p)}
    if view is not None:
        if view not in VIEWS:
            raise ValueError(f"unknown view {view!r}")
        out["view"] = view
    if p.get("material") is not None:
        if p["material"] not in materials:
            raise ValueError(f"no material {p['material']!r}; define it in \"materials\"")
        out["material"] = p["material"]
    if p.get("on"):
        out["on"] = str(p["on"])[:40]
    if kind in ("plate", "strip"):
        key = "outline" if kind == "plate" else "line"
        if kind == "plate" and p.get("cells"):   # (its outline and folds are read off the drawing: cells.py)
            got = p["cells"] if isinstance(p["cells"], dict) else {view: p["cells"]}
            if not all(v in VIEWS for v in got):
                raise ValueError('"cells" need a "view", or are {"front": [...], "left": [...]}')
            for ids in got.values():
                if not isinstance(ids, list) or not 1 <= len(ids) <= 40 or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
                    raise ValueError("cells is a list of cell numbers")
            out.update(cells=dict(got) if len(got) > 1 else next(iter(got.values())), plain=p.get("plain") is True, outline=[])
            if len(got) == 1:
                out["view"] = next(iter(got))
            around = p.get("around") if len(got) > 1 else None
            p = {k: v for k, v in p.items() if k not in ("folds", "around")} | ({"around": around} if around else {})
        else:
            out[key] = _points(p.get(key), view, 3 if kind == "plate" else 2)
        if len({q[0] for q in out[key] if len(q) == 3}) + any(len(q) == 2 for q in out[key]) > 1 or p.get("around"):
            out["around"] = p.get("around") if p.get("around") in ("vertical", "across") else "vertical"
        out["height"] = _num(p.get("height", 22), 1, 90)
        out["bevel"] = _num(p.get("bevel", 6), 0.5, 40)
        out["soft"] = p.get("soft") is True
        if kind == "plate" and p.get("folds"):
            if not isinstance(p["folds"], list) or len(p["folds"]) > 16:
                raise ValueError("folds is a list of lines, each a list of points")
            out["folds"] = [_points(ln, view, 2) for ln in p["folds"]]
        if kind == "strip":
            out["width"] = _num(p.get("width", 16), 3, 200)
    else:
        if view not in VIEWS:
            raise ValueError('a "view" is missing')
        if kind == "round":
            out["at"] = _point(p.get("at"), view)[-2:]
            prof = p.get("profile")
            if not isinstance(prof, list) or not 2 <= len(prof) <= 24 or not all(isinstance(q, list) and len(q) == 2 for q in prof):
                raise ValueError("profile is a list of 2 to 24 [radius, height]")
            out["profile"] = [[_num(r, 0, 500), _num(h, -60, 200)] for r, h in prof]
            if max(r for r, _ in out["profile"]) < 2:
                raise ValueError("the profile has no radius")
            out["axis"] = "surface" if p.get("axis") == "surface" else "view"
        else:
            at = p.get("at")
            at = [at] if isinstance(at, list) and at and isinstance(at[0], (int, float)) else at
            if not isinstance(at, list) or not 1 <= len(at) <= MAX_POINTS:
                raise ValueError("at is a list of [x, y]")
            out["at"] = [_point(q, view)[-2:] for q in at]
            out["radius"], out["height"] = _num(p.get("radius", 7), 1.5, 40), _num(p.get("height", 5), 0.5, 40)
    return out


def shape_op(p):
    kind, view = p.get("type"), p.get("view")
    out = {"type": kind, "side": _side(p)}
    if kind in ("smooth", "flatten"):
        if p.get("outline") is not None or kind == "flatten":
            if view not in VIEWS:
                raise ValueError('a "view" is missing')
            out.update(view=view, outline=[q[-2:] for q in _points(p.get("outline"), view, 3)])
        if kind == "smooth":
            out["amount"] = _num(p.get("amount", 30), 1, 200)
        return out
    if kind == "pull":
        if view not in VIEWS:
            raise ValueError('a "view" is missing')
        m = p.get("move")
        if not isinstance(m, list) or len(m) != 3:
            raise ValueError("move is [right, down, towards the camera]")
        out.update(view=view, at=_point(p.get("at"), view)[-2:], radius=_num(p.get("radius", 80), 10, 600), move=[_num(x, -200, 200) for x in m])
        return out
    raise ValueError(f"unknown shape type {kind!r}; use smooth, flatten or pull")


def material(m):
    out = {}
    for k in ("color", "edge"):
        c = m.get(k)
        if c is None and k == "edge":
            continue
        if not isinstance(c, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", c):
            raise ValueError(f"{k} is \"#rrggbb\"")
        out[k] = c.lower()
    out["metal"], out["rough"] = _num(m.get("metal", 0.9), 0, 1), _num(m.get("rough", 0.4), 0.05, 1)
    if m.get("glow"):
        out["glow"] = _num(m["glow"], 0, 5)
    return out


def merge(old, a):
    """an answer over the program so far -> (program, what was wrong). The good half of an answer is kept."""
    new = json.loads(json.dumps({**EMPTY, **{k: v for k, v in (old or {}).items() if k in EMPTY}}))
    bad = []
    for name, m in (a.get("materials") or {}).items() if isinstance(a.get("materials"), dict) else ():
        try:
            new["materials"][str(name)[:30]] = material(m)
        except (ValueError, AttributeError, TypeError) as e:
            bad.append(f"material {name}: {e}")
    if a.get("base") == "drawn" and not new["drawing"]:   # ("drawing": which carved piece, 0 none; the app sets it)
        bad.append('base "drawn" is for a piece with a drawing laid over its views')
    elif a.get("base") in ("keep", "smooth", "drawn"):
        new["base"] = a["base"]
    elif a.get("base") is not None:
        bad.append('base is "keep", "smooth" or "drawn"')
    if a.get("base_material") is not None:
        if a["base_material"] in new["materials"]:
            new["base_material"] = a["base_material"]
        else:
            bad.append(f"base_material: no material {a['base_material']!r}")
    if new["base"] == "smooth" and not new["base_material"]:
        plain = {k: sum(int(m["color"][i:i + 2], 16) for i in (1, 3, 5)) for k, m in new["materials"].items() if not m.get("glow")}
        if plain:   # (a smooth base with the old melted texture on it is worse than a guess)
            new["base_material"] = min(plain, key=plain.get)
            bad.append(f"base \"smooth\" had no material of its own: {new['base_material']}, the darkest one, was taken")
        else:
            bad.append('base "smooth" needs a base_material; the base is kept as it was')
            new["base"] = "keep"
    if isinstance(a.get("shape"), list):   # (the whole list each time: its order matters)
        new["shape"] = []
        for p in a["shape"][:MAX_SHAPE]:
            try:
                new["shape"].append(shape_op(p))
            except (ValueError, AttributeError, TypeError) as e:
                bad.append(f"shape {p.get('type') if isinstance(p, dict) else p}: {e}")
    gone = {str(x) for x in a.get("remove") or []} if isinstance(a.get("remove") or [], list) else set()
    new["parts"] = [p for p in new["parts"] if p["id"] not in gone]
    for p in a.get("set") or [] if isinstance(a.get("set") or [], list) else []:
        name = str(p.get("id") or "")[:40] if isinstance(p, dict) else ""
        if not name:
            bad.append("a part without an id")
            continue
        at = next((i for i, q in enumerate(new["parts"]) if q["id"] == name), None)
        try:
            if at is None and len(new["parts"]) >= MAX_PARTS:
                raise ValueError(f"no more than {MAX_PARTS} parts")
            q = part({**p, "id": name}, new["materials"])
            if at is None:
                new["parts"].append(q)
            else:
                new["parts"][at] = q
        except (ValueError, AttributeError, TypeError) as e:
            bad.append(f"{name}: {e}")
    # a detail comes after the part it lies on
    ids = {p["id"] for p in new["parts"]}
    for p in new["parts"]:
        if p.get("on") and (p["on"] not in ids or p["on"] == p["id"]):
            bad.append(f"{p['id']}: \"on\" names no part ({p['on']})")
            del p["on"]
    done, rest = [], list(new["parts"])
    while rest:
        have = {p["id"] for p in done}
        now = [p for p in rest if not p.get("on") or p["on"] in have]
        if not now:   # (two parts on each other)
            now = [dict(p, on=None) for p in rest]
            now = [{k: v for k, v in p.items() if v is not None} for p in now]
            rest = []
        done += now
        rest = [p for p in rest if p not in now]
    new["parts"] = done
    return new, bad
