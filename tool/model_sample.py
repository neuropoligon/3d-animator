"""«Improve» → «Draw a reference»: a clean drawing of the whole character ordered by one button (the user, 2026-12-26).

The app takes the model from every side itself (front, left, back, top; the right too when the sides differ), an AI
(Codex or the OpenRouter key's picture model) redraws that one sheet, then the head by itself, large: on the whole
figure a face is 90 pixels. The user looks and says yes; only then is the drawing laid on the model - its colour, never
its shape (carving, as for armour, wiped a body's muscles away and melted its face).

  draw()    photographs -> the drawing -> each view laid over its photograph (state["sample"]["items"])
  accept()  the model as it looks now becomes the base, the drawing its only pictures, then model_improve.run; the
            colour goes into the ready skeletons and clips too when they are of the same shape (recolour)
  drop()    everything back as it was before the first «yes»: the files and the pictures, pins, strokes put aside

Files: work_dir/improve/<category>/<name>/sample/ (kept/: the files from before)."""
import json
import os
import re
import shutil
import time
from pathlib import Path

import numpy as np
from PIL import Image

import model_improve as MI

SIZE = 1400      # (a view's picture, pixels a side)
CELL = 760       # (a view on the sheet)
PAPERS = ((21, 25, 33), (206, 210, 214))   # (the sheet's background: the one farther from the model's own edges)
SIDES = ("front", "left", "back", "top")
HEADS = ("head_front", "head_left", "head_back", "head_right")
FITS = 0.8       # (a drawn view covering its photograph less than this is not that view)
KEEP_ITEMS = 6
# the hand work that belongs to the pictures it was made on: put aside with them
ASIDE = ("pictures", "pins", "marks", "brush", "brush3d", "skin_ai", "codex", "cams", "face", "options")
# the skeletons and clips built on the model, with the copies a later change of theirs starts from (.noedit, .noeyes...)
RIGS = r"_(landmarks_rigged|rigged|anim|fbx|clips|unirig|auto)(\.\w+)?\.glb"

LOOK = {"front": "from the front", "left": "from its own left side", "back": "from the back", "right": "from its own right side",
        "top": "from straight above, its face towards the bottom edge",
        "head_front": "from the front", "head_left": "from its own left side", "head_back": "from the back", "head_right": "from its own right side"}
# (web.imp_smp_brief: the same in the user's language, shown in the field)
BRIEF = ("The same character, finished cleanly: a crisp face with clear eyes, brows and lips, skin with natural pores and creases, clothes that "
         "read as real cloth, leather or metal with their seams and folds, separate fingers and toes with neat nails. Keep its age, character "
         "and colours. The model came out of a generator: blotches, smears, blurred borders between skin and clothes, doubled or torn details "
         "are defects, not the design - put them right.")
LIGHT = ("Paint it as a texture reference: matt surfaces in even flat light from the camera, the colours of the materials themselves - no cast "
         "shadows, no dark shading at the edges, no glossy highlights, no rim light.")


def folder(cfg, cat, stem) -> Path:
    d = MI.improve_dir(cfg, cat, stem) / "sample"
    d.mkdir(parents=True, exist_ok=True)
    return d


def plain_mesh(glb) -> Path:
    """a model that came with a skeleton of its own, without it (as «Improve» takes it)"""
    import landmarks as LM
    return Path(LM.clean_glb(Path(glb))) if LM.has_skin(glb) else Path(glb)


# ------------------------------------------------------------------ the photographs
def frame(M, F=None):
    """one square that holds the model from every side -> its middle and side"""
    V = M["V"] if F is None else M["V"][np.unique(F)]
    lo, hi = V.min(0), V.max(0)
    return (lo + hi) / 2, float((hi - lo).max()) * 1.1


def bust(M):
    """the head without the shoulders that would halve it on the sheet -> its faces, the square that holds it, and what is
    cut off straight: (half the width kept, the height it starts from)"""
    F = M["F"][MI.head_keep(M)]
    if not 0.01 * len(M["F"]) < len(F) < 0.7 * len(M["F"]):
        return None
    V = M["V"][np.unique(F)]
    lo, hi = V.min(0), V.max(0)
    low = lo[1] + 0.05 * (hi[1] - lo[1])
    up = V[V[:, 1] > lo[1] + 0.4 * (hi[1] - lo[1])]   # (the skull with its ears and hair)
    c = (up.min(0) + up.max(0)) / 2
    half = 0.53 * float(max(np.ptp(up[:, 0]), np.ptp(up[:, 2])))
    c[1] = (low + hi[1]) / 2
    if beast(M["V"], V, c, half, low):
        return None
    return F, c, 1.08 * max(2 * half, float(hi[1] - low)), (half, float(low))


def beast(all_, head, c, half, low):
    """no head to draw apart: the straight cut under it goes through the muzzle (a neck stands behind the face: 0.52-0.88 of
    the head's depth on people and knights, 0.94-1 on boars and werebeasts), or the figure lies along the ground"""
    tall = np.ptp(all_, axis=0)
    mid = head[(np.abs(head[:, 0] - c[0]) < 0.35 * half) & (head[:, 1] > low)]
    cut = mid[mid[:, 1] < low + 0.08 * (head[:, 1].max() - low)]
    if tall[2] > 0.8 * tall[1] or not len(cut):
        return True
    back = mid[:, 2].min()
    return bool(cut[:, 2].max() - back > 0.91 * (mid[:, 2].max() - back))


def photograph(M, view, cam, F=None, clip=None, size=SIZE, plain=False):
    """the model from one side in its own colours under a soft even light, no gloss (a painter copies highlights and
    shadows into the colour); clip: bust()'s cut; plain: the shape alone, grey -> RGBA on nothing"""
    M = {**M, "N": M["N"] if M.get("N") is not None else MI.smooth_normals(M["V"], M["F"])}
    if F is not None:
        M["F"] = F
    P2, z = MI.project_pts(M["V"], view, cam)
    fid, bary, _ = MI.raster(P2, M["F"], size, size, z=z)
    ok = fid >= 0
    n = (M["N"][M["F"][fid[ok]]] * bary[ok][..., None]).sum(1)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
    d, _, u = MI.view_axes(view)
    light = d + 0.45 * u
    shade = np.clip(n @ (light / np.linalg.norm(light)), 0, 1)
    if plain:
        col = np.repeat((60 + 165 * shade)[:, None], 3, 1)
    else:
        uv = (M["UV"][M["F"][fid[ok]]] * bary[ok][..., None].astype(np.float64)).sum(1)
        H, W = M["tex"].shape[:2]
        col = MI.sample(M["tex"].astype(np.float32), np.stack([uv[:, 0] * W, uv[:, 1] * H], 1)) * (0.74 + 0.3 * shade)[:, None]
    out = np.zeros((size, size, 4), np.uint8)
    out[ok, :3] = col.clip(0, 255)
    out[ok, 3] = 255
    if clip:
        s, tx, ty = cam
        x = round(clip[0] * s)
        out[max(0, round(ty - s * clip[1])):] = 0
        mid = round(size / 2)   # (the square's middle is the head's own)
        out[:, :max(0, mid - x)] = 0
        out[:, mid + x:] = 0
    return Image.fromarray(out, "RGBA")


def paper(shots) -> tuple:
    """the sheet's background: far from the colours along the model's outline, so the drawing can be cut off it"""
    from scipy.ndimage import binary_erosion
    edge = []
    for im in shots.values():
        a = np.asarray(im.resize((350, 350), Image.BILINEAR))
        m = a[..., 3] > 200
        edge.append(a[m & ~binary_erosion(m, iterations=4)][:, :3].astype(float))
    e = np.concatenate(edge)
    return max(PAPERS, key=lambda p: np.percentile(np.abs(e - p).max(1), 5) if len(e) else 0)


def columns(views) -> int:
    return 2 if len(views) < 5 else 3


def sheet(shots, out, bg):
    n = columns(shots)
    o = Image.new("RGB", (n * CELL, 2 * CELL), bg)
    for i, im in enumerate(shots.values()):
        small = im.resize((CELL, CELL), Image.LANCZOS)
        o.paste(small, (i % n * CELL, i // n * CELL), small)
    o.save(out)
    return out


def differ(a, b) -> float:
    """how alike a side and the mirrored other side look, 0..1"""
    x, y = (np.asarray(im.resize((90, 90), Image.BILINEAR)).astype(float) for im in (a, b.transpose(Image.FLIP_LEFT_RIGHT)))
    both = (x[..., 3] > 127) & (y[..., 3] > 127)
    either = (x[..., 3] > 127) | (y[..., 3] > 127)
    if both.sum() < 50:
        return 1.0
    off = np.abs(MI.lab(x[..., :3][both]) - MI.lab(y[..., :3][both])).max(1) > 14
    return float((off.sum() + (either & ~both).sum()) / either.sum())


# ------------------------------------------------------------------ the drawing cut into views and laid over the photographs
def lay(drawn, views, shots, bg_hint=None) -> dict:
    """{view: (RGBA laid over its photograph, how much of the outline agrees)}"""
    im = Image.open(drawn).convert("RGB")
    n = columns(views)
    a = np.asarray(im).astype(int)
    rim = np.concatenate([a[:4].reshape(-1, 3), a[-4:].reshape(-1, 3), a[:, :4].reshape(-1, 3), a[:, -4:].reshape(-1, 3)])
    bg = np.median(rim, 0)
    if (np.abs(rim - bg).max(1) < 26).mean() < 0.7:   # (not a drawing on a flat background)
        return {}
    out = {}
    for i, v in enumerate(views):
        x0, y0 = i % n * im.width / n, i // n * im.height / 2
        cell = im.crop(tuple(round(q) for q in (x0, y0, x0 + im.width / n, y0 + im.height / 2)))
        got = lay_one(cell, shots[v], bg)
        if got is not None:
            out[v] = got
    return out


def lay_one(cell, shot, bg):
    from scipy.ndimage import binary_closing, binary_erosion, binary_fill_holes, binary_opening, distance_transform_edt, label
    k = 1000 / max(cell.size)   # (a small answer enlarged first: the cut's edge is a pixel, not two)
    c = cell.resize((round(cell.width * k), round(cell.height * k)), Image.LANCZOS)
    rgb = np.asarray(c).astype(np.float32)
    far = np.abs(rgb - bg).max(2)
    m = binary_opening(binary_closing(far > 20, iterations=2), iterations=2)
    lab_, cnt = label(m)
    if not cnt:
        return None
    sizes = np.bincount(lab_.ravel())
    sizes[0] = 0
    m = (sizes >= 0.02 * sizes.max())[lab_]
    if m.mean() < 0.01:
        return None
    want = np.asarray(shot)[..., 3] > 127
    box = lambda q: (np.flatnonzero(q.any(0))[[0, -1]] + [0, 1], np.flatnonzero(q.any(1))[[0, -1]] + [0, 1])   # noqa: E731
    (ax, ay), (bx, by) = box(m), box(want)
    sx, sy = (bx[1] - bx[0]) / (ax[1] - ax[0]), (by[1] - by[0]) / (ay[1] - ay[0])
    if not 0.8 < sx / sy < 1.25:
        return None
    import cv2
    S = want.shape[0]
    A = np.float32([[sx, 0, bx[0] - sx * ax[0]], [0, sy, by[0] - sy * ay[0]]])
    put = lambda x, border=0: cv2.warpAffine(x, A, (S, S), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=border)   # noqa: E731
    col = put(rgb, tuple(float(x) for x in bg)).clip(0, 255)
    alpha = put((m * np.clip((far - 10) / 16, 0, 1)).astype(np.float32)).clip(0, 1)
    hole = binary_fill_holes(alpha > 0.5) & want   # (a place of the background's own colour inside the figure)
    alpha[hole] = 1
    if iou(alpha > 0.5, want) < FITS:
        return None
    fit = round(iou(alpha > 0.5, want), 3)
    # the edge is mixed with the background: the colour beside it goes on outwards instead
    _, (i, j) = distance_transform_edt(~binary_erosion(alpha > 0.9, iterations=4), return_indices=True)
    col, alpha = settle(col[i, j].astype(np.float32), alpha, np.asarray(shot))
    return Image.fromarray(np.dstack([col, alpha * 255]).clip(0, 255).astype(np.uint8), "RGBA"), fit


def iou(a, b) -> float:
    return float((a & b).sum() / max((a | b).sum(), 1))


def pattern(rgb, a):
    """a picture's features without its tone: the brightness against its surroundings, in even units -> with how much of
    them there is, 0..1"""
    import cv2
    y = rgb @ np.float32([0.299, 0.587, 0.114])
    w = cv2.GaussianBlur(a, (0, 0), 14) + 1e-3
    low = cv2.GaussianBlur(y * a, (0, 0), 14) / w
    hi = cv2.GaussianBlur((y - low) * a, (0, 0), 1.2)
    dev = np.sqrt(cv2.GaussianBlur(hi * hi, (0, 0), 14) / w)
    return hi / (dev + 2.0), MI.smoothstep(0.7, 3.0, np.sqrt(cv2.GaussianBlur(hi * hi, (0, 0), 5))).astype(np.float32)


def settle(col, alpha, shot, size=700, reach=0.03):
    """the drawing's features moved onto the model's: a painter keeps the outline and still sets a nose or a finger a few
    pixels off. A dense flow between the two pictures, smoothed so nothing is bent, no farther than reach, nothing where
    neither has a feature to hold on to. The outline lies right already and stays"""
    import cv2
    small = lambda x: cv2.resize(x, (size, size), interpolation=cv2.INTER_AREA)   # noqa: E731
    want = shot[..., 3].astype(np.float32) / 255
    a0, b0 = small(want), small(alpha.astype(np.float32))
    (ref, r1), (got, r2) = pattern(small(shot[..., :3].astype(np.float32)), a0), pattern(small(col.astype(np.float32)), b0)
    u8 = lambda x: (x * 40 + 128).clip(0, 255).astype(np.uint8)   # noqa: E731
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    dis.setFinestScale(1)
    flow = dis.calc(u8(ref), u8(got), None)
    there = lambda x: cv2.remap(x, *grid(flow), cv2.INTER_LINEAR)   # noqa: E731
    w = a0 * r1 * there(r2) * (there(b0) > 0.5)
    ww = cv2.GaussianBlur(w, (0, 0), 11) + 0.03
    flow = np.dstack([cv2.GaussianBlur(flow[..., i] * w, (0, 0), 11) / ww for i in (0, 1)]).astype(np.float32)
    far = np.linalg.norm(flow, axis=2, keepdims=True)
    flow *= np.minimum(1, reach * size / np.maximum(far, 1e-6))
    alike = lambda p: float((ref * p * a0).sum() / np.sqrt(((ref ** 2) * a0).sum() * ((p ** 2) * a0).sum() + 1e-6))   # noqa: E731
    if alike(cv2.remap(got, *grid(flow), cv2.INTER_LINEAR)) <= alike(got):
        return col, alpha
    S = col.shape[0]
    big = cv2.resize(flow, (S, S), interpolation=cv2.INTER_CUBIC) * (S / size)
    return cv2.remap(col, *grid(big), cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE).clip(0, 255), alpha


def grid(flow):
    h, w = flow.shape[:2]
    y, x = np.mgrid[:h, :w].astype(np.float32)
    return x + flow[..., 0], y + flow[..., 1]


# ------------------------------------------------------------------ the order
def places(views):
    return ("top left", "top right", "bottom left", "bottom right") if len(views) < 5 else (
        "top left", "top middle", "top right", "bottom left", "bottom middle")


def words(views, head=False, brief="", remark="", again=False, theirs=False) -> str:
    """what the painter is told. The pictures come in this order: the sheet, (the head) its shape in grey and the whole
    figure as drawn, the user's own picture, the drawing from before"""
    count = {4: "four", 5: "five"}[len(views)]
    what = "the head of one 3D game character" if head else "one 3D game character"
    out = [f"The first attached picture shows {what} {count} times: " + ", ".join(f"{LOOK[v]} ({p})" for v, p in zip(views, places(views)))
           + f". Redraw the same sheet: the same {count} views in the same places, turned the same way and of the same size, on the same flat "
           "background. Keep every outline, the pose, the proportions and the place of every feature exactly as they are, in every view the same "
           "character with the same details. No text, no frames, no shadows on the background, nothing but the character."]
    n = 2
    if head:
        out.append("The second attached picture is that sheet's shape alone, plain grey: an eye, a brow, a nostril, a lip or an ear is painted only "
                   "where the shape has it. The third one is the whole character, already drawn: this is the same face - take the colours of the skin, "
                   "the eyes and the hair and the clothes at the neck from there. The neck ends where the picture ends it.")
        n = 4
    out.append("What the drawing should be like: " + (brief.strip() or BRIEF))
    out.append(LIGHT)
    if theirs:
        out.append(f"The attached picture number {n} is the character's concept art: the design, the colours and the materials are taken from it, the "
                   "pose and the shape from the first picture.")
        n += 1
    if again:
        out.append(f"The attached picture number {n} is your drawing of this sheet from before. Keep it as it is, in every view, and change only what "
                   "is asked now.")
    if remark.strip():
        out.append("What the user asks to change now: " + remark.strip()[-1500:])
    return "\n\n".join(out)


def paint(cfg, provider, prompt, pictures, out, wide=False):
    import refgen as RF
    pictures = [str(p) for p in pictures]
    if provider == "openrouter":
        RF.openrouter_image(cfg.get("openrouter_key", ""), cfg.get("openrouter_image_model", "google/gemini-2.5-flash-image"), prompt, pictures,
                            out, aspect="3:2" if wide else "1:1")
    else:
        RF.codex_image(prompt, pictures, out, timeout=900)
    im = Image.open(out)
    if im.format != "PNG" or im.mode != "RGB":   # (a JPEG named .png)
        im.convert("RGB").save(out)
    return out


def draw(cat, stem, cfg, draft_dir, provider="codex", brief="", remark="", part="all", log=None, step=None) -> dict:
    """a new proposal: the figure and the head, or one of them (part: all | body | head), the other kept from the last one"""
    say, at = log or (lambda *_: None), step or (lambda *_: None)
    glb = Path(draft_dir) / f"{stem}.glb"
    info_p = Path(draft_dir) / f"{stem}.json"
    info = json.loads(info_p.read_text(encoding="utf-8")) if info_p.exists() else {}
    kind = info.get("category") or cat
    st = MI.load_state(MI.improve_dir(cfg, cat, stem))
    d = folder(cfg, cat, stem)
    old = ((st.get("sample") or {}).get("items") or [{}])[-1]
    key = f"{glb.stat().st_mtime_ns}"
    if not old.get("body"):
        part = "all" if kind == "character" else "body"
    n = 1 + max([x["n"] for x in (st.get("sample") or {}).get("items") or []], default=0)
    item = {"n": n, "when": time.strftime("%Y-%m-%d %H:%M"), "by": provider, "remark": remark.strip(), "part": part, "model": key,
            "body": old.get("body"), "head": old.get("head")}
    say("smp shots")
    at(0.02)
    M = MI.load(plain_mesh(glb))
    if M["tex"] is None:
        raise RuntimeError("no colour texture")
    M["N"] = MI.smooth_normals(M["V"], M["F"])
    # the user's own picture: the design (a released character has none; an accepted drawing is not one)
    front = (MI.pictures(st, info).get("front") or {})
    concept = [front["path"]] if front.get("path") and front.get("kind") != "sample" and Path(front["path"]).exists() else []

    def one(name, views, c, size, F, clip, extra, lo, hi):
        shots = {v: photograph(M, v, MI.head_cam(v, c, size, SIZE), F, clip) for v in views}
        if name == "body" and differ(shots["left"], photograph(M, "right", MI.head_cam("right", c, size, SIZE), F)) > 0.22:
            views = ("front", "left", "back", "right", "top")   # (a bag at one side, a bare shoulder: both sides are drawn)
            shots = {v: shots[v] if v in shots else photograph(M, v, MI.head_cam(v, c, size, SIZE), F) for v in views}
        bg = paper(shots)
        src, out = d / f"{n}_{name}_shots.png", d / f"{n}_{name}.png"
        sheet(shots, src, bg)
        more = []
        if name == "head":
            grey = d / f"{n}_head_shape.png"
            sheet({v: photograph(M, v, MI.head_cam(v, c, size, SIZE), F, clip, plain=True) for v in views}, grey, bg)
            more.append(grey)
        before = [d / old[name]["file"]] if remark.strip() and old.get(name) and (d / old[name]["file"]).exists() else []
        prompt = words(views, name == "head", brief, remark, bool(before), bool(concept))
        (d / f"{n}_{name}.txt").write_text(prompt, encoding="utf-8")
        at(lo)
        say(f"smp {name}")
        paint(cfg, provider, prompt, [src, *more, *extra, *concept, *before], out, len(views) > 4)
        at(hi)
        got = lay(out, views, shots)
        res = {"file": out.name, "shots": src.name, "views": {}, "missing": [v for v in views if v not in got]}
        for v, (im, fit) in got.items():
            p = d / f"{n}_{v}.png"
            im.save(p)
            res["views"][v] = {"file": p.name, "fit": fit, "cam": [float(x) for x in MI.head_cam(v, c, size, SIZE)]}
        return res

    if part != "head":
        c, size = frame(M)
        item["body"] = one("body", SIDES, c, size, None, None, [], 0.08, 0.5)
    if kind == "character" and part != "body":
        try:
            head = bust(M)
        except Exception as e:   # noqa: BLE001  (not a standing figure: the body alone)
            say(f"head: {e}")
            head = None
        if head:
            F, c, size, clip = head
            item["head_frame"] = {"c": [float(x) for x in c], "size": float(size)}
            item["head"] = one("head", HEADS, c, size, F, clip, [d / item["body"]["file"]], 0.52, 0.95)
        elif part == "head":
            raise RuntimeError("no head found")
    st = MI.load_state(d.parent)   # (afresh: what was changed on the page meanwhile stays)
    s = st.setdefault("sample", {})
    s["items"] = (s.get("items") or []) + [item]
    used = {x["n"] for x in s["items"][-KEEP_ITEMS:]} | {s.get("accepted")}
    s["items"] = [x for x in s["items"] if x["n"] in used]
    tidy(d, s["items"])
    MI.save_state(d.parent, st)
    return item


def tidy(d: Path, items):
    """the pictures no proposal on the list uses any more (a kept half may carry an older proposal's number)"""
    named = {str(x["n"]) for x in items}
    for x in items:
        for part in ("body", "head"):
            if x.get(part):
                named.add(x[part]["file"].split("_")[0])
    for p in d.glob("*_*.*"):
        if p.is_file() and p.name.split("_")[0].isdigit() and p.name.split("_")[0] not in named:
            p.unlink(missing_ok=True)


# ------------------------------------------------------------------ «yes»
def rigs_of(draft_dir, stem):
    return sorted(p for p in Path(draft_dir).glob("*.glb") if re.fullmatch(re.escape(stem) + RIGS, p.name))


def main_name(name):
    """the file a kept starting copy belongs to: x_rigged.noedit.glb -> x_rigged.glb"""
    return name.split(".")[0] + ".glb"


def accept(cat, stem, cfg, draft_dir, n, log=None, rig_old=False) -> dict:
    """the drawing laid on the model. What it looks like now is the base, so the hand work stays under the drawing; the
    pictures and pins it was made with are put aside (drop() brings them back)"""
    say = log or (lambda *_: None)
    glb, info_p = Path(draft_dir) / f"{stem}.glb", Path(draft_dir) / f"{stem}.json"
    info = json.loads(info_p.read_text(encoding="utf-8")) if info_p.exists() else {}
    base_d = MI.improve_dir(cfg, cat, stem)
    d, base = folder(cfg, cat, stem), base_d / "before.glb"
    st = MI.load_state(base_d)
    s = st.get("sample") or {}
    item = next((x for x in s.get("items") or [] if x["n"] == n), None)
    if not item or not (item.get("body") or {}).get("views"):
        raise RuntimeError("no such drawing")
    kept = d / "kept"
    first = not s.get("before")
    if first:
        shutil.rmtree(kept, ignore_errors=True)
        kept.mkdir()
        shutil.copy2(glb, kept / "model.glb")
        for p, name in ((info_p, "model.json"), (base, "before.glb"), (Path(draft_dir) / f"{stem}_icon.png", "icon.png")):
            if p.exists():
                shutil.copy2(p, kept / name)
        s["before"] = {"state": {k: st[k] for k in ASIDE if k in st}, "uncut": (base_d / "before_uncut.glb").exists(),
                       "fingers": st.get("fingers"), "rigs": {}}
    shutil.copy2(plain_mesh(kept / "model.glb"), base)   # (a second drawing is laid on the same model, not over the first one)
    for k in ASIDE:
        st.pop(k, None)
    st["pictures"] = {v: {"kind": "off"} for v in MI.source_pictures(info)}
    st["cams"], st["codex"] = {}, {}
    for v, x in item["body"]["views"].items():
        pic = str(d / x["file"])
        st["pictures"][v] = {"path": pic, "kind": "sample"}
        st["cams"][v] = {"key": MI._pic_key(base, pic), "cam": x["cam"], "iou": x["fit"]}
        if v == "left" and "right" not in item["body"]["views"]:   # (the other side: the same picture turned over)
            t = x["cam"]
            st["cams"]["right"] = {"key": MI._pic_key(base, pic) + "|flip", "cam": [t[0], SIZE - t[1], t[2]], "iou": x["fit"]}
    st["pins"] = {}
    head = (item.get("head") or {}).get("views") or {}
    if head:
        st["head_frame"] = item["head_frame"]
        shutil.copy2(base, base_d / "codex_head_base.glb")   # (what «the model's own colour» of a close-up means)
    for v, x in head.items():
        st["codex"][v] = {"path": str(d / x["file"]), "render": str(d / item["head"]["shots"]), "accepted": True, "color": "concept",
                          "provider": item["by"], "cam": x["cam"]}
        st["pictures"][v] = {"path": str(MI.head_picture(base_d, base, v, str(d / x["file"]), x["cam"])), "kind": "sample"}
    s["accepted"] = n
    st["sample"] = s
    MI.save_state(base_d, st)
    opts = {**MI.defaults(info, MI.pictures(st, info), False), "project": True, "mirror": "right" not in item["body"]["views"], "sym": "off",
            "uv": False, "relief": False, "unshade": 0.0, "matte": 0.0, "delight": 0.0, "face": False}
    opts.pop("codex_missing", None)
    r = MI.run(cat, stem, cfg, draft_dir, opts, log=say)
    return {**r, **into_rigs(cat, stem, cfg, draft_dir, say, rig_old)}


def into_rigs(cat, stem, cfg, draft_dir, log=None, rig_old=False) -> dict:
    """the model's new colour in its ready skeletons and clips (after «yes», and after every «Improve» on top of it).
    rig_old: they were built on another shape and wait for a rebuild anyway"""
    say = log or (lambda *_: None)
    base_d = MI.improve_dir(cfg, cat, stem)
    st = MI.load_state(base_d)
    rec = (st.get("sample") or {}).get("before")
    if not rec or not st["sample"].get("accepted"):
        return {}
    kept, glb = folder(cfg, cat, stem) / "kept", Path(draft_dir) / f"{stem}.glb"
    done, left = [], []
    files = rigs_of(draft_dir, stem)
    C = change_of(base_d / "before.glb", glb) if files and not rig_old else None
    for p in files:
        if C is None:   # (built on another shape: waits for a rebuild)
            left.append(p.name)
            continue
        say(f"smp rig {p.name}")
        mine = rec["rigs"].get(p.name)
        fresh = not mine or mine.get("stamp") != stamp(p)   # (built again since: its present self is what it was before)
        src = kept / (p.name + ".new") if fresh else kept / p.name
        if fresh:
            shutil.copy2(p, src)
        if in_place(p, lambda: recolour(src, C, p)):
            if fresh:
                src.replace(kept / p.name)
            rec["rigs"][p.name] = {"stamp": stamp(p)}
            done.append(p.name)
        else:
            left.append(p.name)
            if fresh:
                src.unlink(missing_ok=True)
    left = sorted({main_name(x) for x in left})
    done = [x for x in done if x == main_name(x) and x not in left]
    st["sample"]["rigs"], st["sample"]["rigs_left"] = done, left
    MI.save_state(base_d, st)
    return {"rigs": done, "rigs_left": left}


def in_place(p: Path, write):
    """write() puts another picture into a character's file. The face's edits know the file they were laid on by its size
    and time (face_edits._sig): told of the new one, or they would be laid on the edited face a second time"""
    import face_edits as FE
    e = FE.load(p) if FE.paths(p)[0].exists() else None
    ours = e is not None and p.exists() and FE._applied(e, p) == FE._sig(p)
    r = write()
    if ours and r is not False:
        FE._mark(e, p)
        FE.paths(p)[0].write_text(json.dumps(e, ensure_ascii=False), encoding="utf-8")
    return r


def stamp(p: Path):
    s = p.stat()
    return [s.st_mtime_ns, s.st_size]


def rigs_back(cat, stem, cfg, draft_dir, now=False) -> dict:
    """the skeletons' and clips' own colour back; one made again since then is left alone. now: dated by today (the model
    has just been written again: older, they would be taken for another model's)"""
    base_d = MI.improve_dir(cfg, cat, stem)
    st = MI.load_state(base_d)
    rec = ((st.get("sample") or {}).get("before") or {}).get("rigs") or {}
    back, left = [], []
    for name, x in list(rec.items()):
        p, k = Path(draft_dir) / name, folder(cfg, cat, stem) / "kept" / name
        if p.exists() and k.exists() and x.get("stamp") == stamp(p):
            in_place(p, lambda: shutil.copy2(k, p) and (now and os.utime(p) or True))
            back.append(name)
        elif p.exists():
            left.append(name)
        rec.pop(name)
    if back or left:
        MI.save_state(base_d, st)
    return {"rigs": back, "rigs_left": left}


def undone(cat, stem, cfg, draft_dir):
    """«Improve» taken back (the model already written): the skeletons get their colour back too, the drawing can be laid on again"""
    base_d = MI.improve_dir(cfg, cat, stem)
    if (MI.load_state(base_d).get("sample") or {}).get("accepted"):
        rigs_back(cat, stem, cfg, draft_dir, now=True)
        st = MI.load_state(base_d)
        for k in ("accepted", "rigs", "rigs_left"):
            st["sample"].pop(k, None)
        MI.save_state(base_d, st)


def drop(cat, stem, cfg, draft_dir) -> dict:
    """the model, its pictures and all the hand work as they were before the first «yes»"""
    base_d = MI.improve_dir(cfg, cat, stem)
    kept = folder(cfg, cat, stem) / "kept"
    if not (MI.load_state(base_d).get("sample") or {}).get("before") or not (kept / "model.glb").exists():
        return {"ok": False}
    rigs = rigs_back(cat, stem, cfg, draft_dir)
    st = MI.load_state(base_d)
    rec = st["sample"].pop("before")
    for k in ("accepted", "rigs", "rigs_left"):
        st["sample"].pop(k, None)
    for k in ASIDE:
        st.pop(k, None)
    st = {"pictures": {}, "pins": {}, "cams": {}, "codex": {}, "options": {}, **st, **rec["state"]}
    glb, info_p = Path(draft_dir) / f"{stem}.glb", Path(draft_dir) / f"{stem}.json"
    shutil.copy2(kept / "model.glb", glb)
    if (kept / "model.json").exists():
        shutil.copy2(kept / "model.json", info_p)
    if (kept / "icon.png").exists():
        shutil.copy2(kept / "icon.png", Path(draft_dir) / f"{stem}_icon.png")
    if (kept / "before.glb").exists():
        shutil.copy2(kept / "before.glb", base_d / "before.glb")
    else:
        (base_d / "before.glb").unlink(missing_ok=True)
    if not rec.get("uncut"):   # (the fingers were cut after the drawing: that cut went with the model)
        (base_d / "before_uncut.glb").unlink(missing_ok=True)
        if rec.get("fingers") is not None:
            st["fingers"] = rec["fingers"]
        else:
            (st.get("fingers") or {}).pop("applied", None)
    shutil.rmtree(kept, ignore_errors=True)
    MI.save_state(base_d, st)
    return {"ok": True, **rigs}


def view(cfg, cat, stem, st=None) -> dict:
    """what the page shows: the proposals with their pictures' paths, the accepted one"""
    d = MI.improve_root(cfg) / cat / stem
    s = (st if st is not None else MI.load_state(d) if d.exists() else {}).get("sample") or {}
    f = d / "sample"
    items = []
    for x in s.get("items") or []:
        y = {k: x.get(k) for k in ("n", "when", "by", "remark", "part")}
        for part in ("body", "head"):
            p = x.get(part)
            if p and (f / p["file"]).exists():
                y[part] = {"path": (f / p["file"]).as_posix(), "shots": (f / p["shots"]).as_posix(), "views": list(p["views"]), "missing": p["missing"]}
        if y.get("body"):
            items.append(y)
    return {"items": items, "accepted": s.get("accepted"), "can_drop": bool(s.get("before")), "rigs": s.get("rigs") or [], "rigs_left": s.get("rigs_left") or []}


# ------------------------------------------------------------------ the new colour in a ready skeleton
def images_of(path):
    """a GLB's pictures by material -> [{material, name, slot: (image index, RGB array)}]"""
    import io
    j, b = MI.read_glb(path)

    def pic(ref):
        if not ref:
            return None
        t = j["textures"][ref["index"]]
        i = t.get("source", (t.get("extensions") or {}).get("EXT_texture_webp", {}).get("source"))
        bv = j["bufferViews"][j["images"][i]["bufferView"]]
        o = bv.get("byteOffset", 0)
        return i, np.asarray(Image.open(io.BytesIO(b[o: o + bv["byteLength"]])).convert("RGB"))
    return [{"material": k, "name": m.get("name") or "", **{s: pic((m.get("pbrMetallicRoughness") or {}).get(s))
                                                            for s in ("baseColorTexture", "metallicRoughnessTexture")}}
            for k, m in enumerate(j.get("materials", []))]


def resized(a, size):
    return a if a.shape[1::-1] == size else np.asarray(Image.fromarray(a).resize(size, Image.LANCZOS))


def tolab(a):
    import cv2
    return cv2.cvtColor(np.asarray(a, np.float32) / 255, cv2.COLOR_RGB2LAB)


def torgb(a):
    import cv2
    return cv2.cvtColor(np.asarray(a, np.float32), cv2.COLOR_LAB2RGB).clip(0, 1) * 255


def change_of(old, new):
    """what became of the model's colour, texel by texel, or None: another shape or another unwrap"""
    import cv2
    A, B = MI.load(old), MI.load(new)
    if A["UV"].shape != B["UV"].shape or not np.allclose(A["UV"], B["UV"], atol=1e-4) or not np.allclose(A["V"], B["V"], atol=1e-3 * np.ptp(A["V"])):
        return None
    H, W = B["tex"].shape[:2]
    Tx = MI.texels(A, W, H)
    used = np.zeros(H * W, np.float32)
    used[Tx["idx"]] = 1
    used = used.reshape(H, W)
    was, now = resized(A["tex"], (W, H)).astype(np.float32), B["tex"].astype(np.float32)
    change = tolab(now) - tolab(was)
    # the change of the tone alone, without the drawing's fine detail (at a quarter of the size)
    small = lambda x: cv2.resize(x, (W // 4, H // 4), interpolation=cv2.INTER_AREA)   # noqa: E731
    blur = lambda x: cv2.GaussianBlur(x, (0, 0), 6 * W / 2048)   # noqa: E731
    tone = blur(small(change * used[..., None])) / (blur(small(used)) + 1e-4)[..., None]
    tone = cv2.resize(tone, (W, H), interpolation=cv2.INTER_LINEAR)
    return {"A": A, "B": B, "W": W, "H": H, "Tx": Tx, "used": used > 0, "was": was, "now": now, "change": change, "tone": tone}


def recolour(rig, C, out) -> bool:
    """the model's new colour (change_of) in a file with its skeleton. Its body was unwrapped with the model, so where a
    texel shows the same place of the skin it takes the new colour; what the skeleton's builder or the user painted over
    (round the eyes and the mouth) and what is of another making (fingers cut anew since) keeps its own picture in the new
    tone, and so do the eyelids, which have a picture of their own. False: not this model's body, nothing written"""
    import cv2
    from scipy.spatial import cKDTree
    A, B, W, H, Tx, used, was, now, change, tone = (C[x] for x in ("A", "B", "W", "H", "Tx", "used", "was", "now", "change", "tone"))
    mats = images_of(rig)
    place = np.full((H * W, 3), 1e9, np.float32)
    place[Tx["idx"]] = Tx["pos"]
    tall = float(np.ptp(A["V"], axis=0).max())
    best = None
    for m in mats:
        t = m["baseColorTexture"]
        mesh = body_mesh(rig, m["material"]) if t and t[1].shape[:2] == A["tex"].shape[:2] else None
        if mesh is None:
            continue
        T = MI.texels({**mesh, "tex": now}, W, H)
        near = np.linalg.norm(place[T["idx"]] - T["pos"], axis=1) < 0.012 * tall
        off = np.abs(resized(t[1], (W, H)).astype(np.float32) - was).max(2)
        own = near & (off.ravel()[T["idx"]] <= 12)
        if best is None or own.sum() > best[0]:
            best = (own.sum(), near.mean(), own.sum() / max(near.sum(), 1), m, off, T, near)
    if best is None or best[1] < 0.5 or best[2] < 0.7:
        return False
    _, _, _, body, off, T, near = best
    other = np.zeros(H * W, np.float32)   # (texels of a place the model has elsewhere, with the bleed round them)
    other[T["idx"][~near]] = 1
    mine_too = np.zeros(H * W, bool)
    mine_too[T["idx"][near]] = True
    other = np.where(mine_too.reshape(H, W), 0, cv2.dilate(other.reshape(H, W), np.ones((9, 9), np.uint8)))
    if (~near).any():   # (their tone: from the nearest place of the model)
        step = max(1, len(Tx["idx"]) // 400000)
        at = T["idx"][~near]
        _, i = cKDTree(Tx["pos"][::step]).query(T["pos"][~near])
        tone = tone.copy()
        flat = tone.reshape(-1, 3)
        flat[at] = flat[Tx["idx"][::step][i]]
        spread = np.zeros((H, W), np.float32)
        spread.ravel()[at] = 1
        g = cv2.GaussianBlur(spread, (0, 0), 3) + 1e-4
        bleed = cv2.GaussianBlur(tone * spread[..., None], (0, 0), 3) / g[..., None]
        tone = np.where((other > 0)[..., None] & (spread == 0)[..., None], bleed, tone)
    mine = resized(body["baseColorTexture"][1], (W, H)).astype(np.float32)
    moved = torgb(tolab(mine) + tone)
    t = cv2.GaussianBlur(MI.smoothstep(8, 26, off).astype(np.float32), (0, 0), 1.2 * W / 2048) * used
    t = np.maximum(t, other)[..., None]
    pics = {body["baseColorTexture"][0]: Image.fromarray((now * (1 - t) + moved * t).clip(0, 255).astype(np.uint8))}
    mr = body["metallicRoughnessTexture"]
    if mr and B["mr"] is not None and mr[1].shape == B["mr"].shape and np.abs(B["mr"].astype(int) - A["mr"]).max() > 2:
        pics[mr[0]] = Image.fromarray(np.where((cv2.resize(other, mr[1].shape[1::-1], interpolation=cv2.INTER_NEAREST) > 0)[..., None], mr[1], B["mr"]))
    # the eyelids: their own small picture and their rim's plain colour, by the change of the skin round the eyes
    lids = [m for m in mats if re.match(r"eyelid_skin", m["name"]) and m["baseColorTexture"]]
    shift = around(rig, lids[0]["material"], Tx, change) if lids else None
    if shift is not None:
        for m in lids:
            i, a = m["baseColorTexture"]
            pics[i] = Image.fromarray(MI.rgb(MI.lab(a.reshape(-1, 3).astype(np.float32)) + shift).reshape(a.shape).clip(0, 255).astype(np.uint8))

    def patch(js):
        for m in js.get("materials", []) if shift is not None else ():
            f = (m.get("pbrMetallicRoughness") or {}).get("baseColorFactor")
            if re.match(r"eyelid_rim", m.get("name") or "") and f and not m["pbrMetallicRoughness"].get("baseColorTexture"):
                lin = np.asarray(f[:3])
                s = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.maximum(lin, 1e-9) ** (1 / 2.4) - 0.055) * 255
                s = np.asarray(MI.rgb(MI.lab(s[None].astype(np.float32)) + shift * [0.5, 1, 1]), float)[0].clip(0, 255) / 255
                f[:3] = [float(x) for x in np.where(s <= 0.04045, s / 12.92, ((s + 0.055) / 1.055) ** 2.4)]
    tmp = Path(out).with_suffix(".tmp")
    MI.save_images(rig, tmp, pics, patch)
    tmp.replace(out)
    return True


def body_mesh(rig, material):
    """the triangles of one material of a GLB as model_improve's mesh (V, F, UV), or None"""
    import tex_pad
    j, b = MI.read_glb(rig)
    V, F, UV, n = [], [], [], 0
    for m in j["meshes"]:
        for p in m["primitives"]:
            a = p["attributes"]
            if p.get("material") == material and "TEXCOORD_0" in a:
                V.append(tex_pad._accessor(j, b, a["POSITION"]).astype(float))
                UV.append(tex_pad._accessor(j, b, a["TEXCOORD_0"]).astype(float))
                F.append(tex_pad._accessor(j, b, p["indices"]).reshape(-1, 3).astype(np.int64) + n)
                n += len(V[-1])
    return {"V": np.concatenate(V), "F": np.concatenate(F), "UV": np.concatenate(UV)} if V else None


def around(rig, material, Tx, change):
    """the change of colour (Lab) of the skin round the eyelids, or None when the two files do not lie on each other"""
    from scipy.spatial import cKDTree
    P = body_mesh(rig, material)
    if P is None:
        return None
    P = P["V"]
    tall = float(np.ptp(Tx["pos"], axis=0).max())
    got = []
    mid = np.median(P[:, 0])
    for eye in (P[P[:, 0] < mid], P[P[:, 0] >= mid]):
        if len(eye) < 8:
            continue
        c = (eye.min(0) + eye.max(0)) / 2
        r = float(np.ptp(eye, axis=0).max()) / 2
        far = np.linalg.norm(Tx["pos"] - c, axis=1)
        ring = (far > 1.1 * r) & (far < 1.9 * r)
        if ring.sum() > 50 and cKDTree(Tx["pos"][ring]).query(eye)[0].min() < 0.02 * tall:
            got.append(change.reshape(-1, 3)[Tx["idx"][ring]])
    return np.median(np.concatenate(got), 0) if got else None
