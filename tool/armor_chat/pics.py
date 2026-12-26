"""Pictures for the assistant: the piece's views with a coordinate grid, and the user's reference drawings cut into views
and laid over ours (so a line read off the drawing is a line on the piece)."""
import colorsys
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

UNIT = 1000   # (a view's side in the kit's pixels)
BG = (74, 78, 84)


def font(size):
    for f in ("segoeui.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


def flat(im, size, bg=BG):
    im = im.convert("RGBA").resize((size, size), Image.LANCZOS)
    o = Image.new("RGBA", im.size, (*bg, 255))
    o.alpha_composite(im)
    return o.convert("RGB")


def grid(im, title=""):
    """lines every 100 units, numbered along the top and the left"""
    im = im.copy()
    over = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    k = im.width / UNIT
    f = font(max(11, round(im.width / 62)))
    for i in range(0, UNIT + 1, 50):
        big = i % 100 == 0
        c = (255, 214, 10, 150 if big else 46)
        d.line([(i * k, 0), (i * k, im.height)], fill=c)
        d.line([(0, i * k), (im.width, i * k)], fill=c)
        if big and 0 < i < UNIT:
            d.text((i * k + 2, 1), str(i), font=f, fill=(255, 235, 90, 255))
            d.text((2, i * k + 1), str(i), font=f, fill=(255, 235, 90, 255))
    out = Image.alpha_composite(im.convert("RGBA"), over).convert("RGB")
    if title:
        ImageDraw.Draw(out).text((8, im.height - im.width / 34), title, font=font(round(im.width / 46)), fill=(255, 255, 255))
    return out


def row(tiles, gap=8):
    o = Image.new("RGB", (sum(t.width for t in tiles) + gap * (len(tiles) - 1), max(t.height for t in tiles)), (20, 20, 22))
    x = 0
    for t in tiles:
        o.paste(t, (x, 0))
        x += t.width + gap
    return o


def grouped(boxes, sheet, views=0):
    """which patches of a sheet are one drawing: a belt that hangs apart from its cuirass behind a black opening is no view of
    its own. Boxes that overlap go together, and what lies in one cell when that gives just the views that were asked for"""
    n, group = len(boxes), list(range(len(boxes)))
    for _ in range(n):
        for i in range(n):
            for j in range(i):
                a, b = ([f(boxes[k][c] for k in range(n) if group[k] == group[q]) for c, f in enumerate((min, min, max, max))] for q in (i, j))
                if group[i] != group[j] and a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]:
                    group = [group[j] if g == group[i] else g for g in group]
    if views:
        k = 2 if views < 5 else 3
        cell = [min(int((b[1] + b[3]) / sheet[1]), 1) * k + min(int((b[0] + b[2]) / 2 / sheet[0] * k), k - 1) for b in boxes]
        if len(set(cell)) == views:
            return cell
    return group


def objects(im, views=0):
    """the boxes of the separate drawings on a sheet with a flat background; [] when it is not one. views: how many were asked for"""
    from scipy.ndimage import binary_closing, binary_fill_holes, find_objects, label
    k = min(1.0, 900 / max(im.size))
    a = np.asarray(im.convert("RGB").resize((round(im.width * k), round(im.height * k)), Image.BILINEAR)).astype(int)
    rim = np.concatenate([a[:4].reshape(-1, 3), a[-4:].reshape(-1, 3), a[:, :4].reshape(-1, 3), a[:, -4:].reshape(-1, 3)])
    bg = np.median(rim, 0)
    if (np.abs(rim - bg).max(1) < 22).mean() < 0.85:
        return []
    m = np.abs(a - bg).max(2) > 16
    m = binary_fill_holes(binary_closing(m, iterations=4))
    lab, n = label(m)
    out, size = [], np.bincount(lab.ravel(), minlength=n + 1)
    parts = [(i, (s[1].start, s[0].start, s[1].stop, s[0].stop)) for i, s in enumerate(find_objects(lab), 1) if size[i] > 0.002 * m.size]
    group = grouped([b for _, b in parts], m.shape[::-1], views)
    for g in sorted(set(group)):
        own = [p for p, q in zip(parts, group) if q == g]
        box = [f(b[c] for _, b in own) for c, f in enumerate((min, min, max, max))]
        if sum(size[i] for i, _ in own) > 0.025 * m.size and min(box[2] - box[0], box[3] - box[1]) > 60:
            one = np.isin(lab, [i for i, _ in own])
            out.append((tuple(round(x / k) for x in box), Image.fromarray((one * 255).astype(np.uint8)).resize(im.size, Image.BILINEAR)))
    return sorted(out, key=lambda x: x[0])


def cut(im, box, mask, work, session=None):
    """one drawing of a sheet without its background -> RGBA, session. The app's own cutter, and whatever differs from the
    flat background: the cutter alone took a dark neck for the backdrop"""
    import sys
    tool = str(Path(__file__).resolve().parents[1])
    if tool not in sys.path:
        sys.path.insert(0, tool)
    import pixal3d_engine as P
    m = round(0.03 * max(box[2] - box[0], box[3] - box[1]))
    where = (max(0, box[0] - m), max(0, box[1] - m), min(im.width, box[2] + m), min(im.height, box[3] + m))
    c = im.convert("RGB").crop(where)
    k = max(1.0, 1100 / max(c.size))
    c = c.resize((round(c.width * k), round(c.height * k)), Image.LANCZOS)
    p = Path(work) / "_cut.png"
    c.save(p)
    out, session, _ = P._cut(p, session, neural=True)
    full = np.asarray(mask.crop(where).resize(out.size, Image.BILINEAR)).astype(int)
    rgba = np.asarray(out.convert("RGBA")).copy()
    rgba[..., :3] = np.asarray(c.resize(out.size))
    rgba[..., 3] = np.maximum(rgba[..., 3], np.where(full > 150, 255, 0))
    out = Image.fromarray(rgba)
    p.unlink(missing_ok=True)
    b = out.getbbox()
    return (out.crop(b) if b else out), session


def likeness(ref, view, n=72):
    """how much a cut drawing looks like one of our views: the outline's overlap and the picture's own pattern"""
    b = view.getbbox()
    if not b:
        return 0.0, 0.0
    a = np.asarray(ref.resize((n, n), Image.BILINEAR)).astype(float)
    c = np.asarray(view.crop(b).resize((n, n), Image.BILINEAR)).astype(float)
    ma, mc = a[..., 3] > 127, c[..., 3] > 127
    iou = (ma & mc).sum() / max((ma | mc).sum(), 1)
    both = ma & mc
    cor = 0.0
    if both.sum() > 50:
        for k in range(3):
            x, y = a[..., k][both], c[..., k][both]
            cor += np.corrcoef(x, y)[0, 1] / 3 if x.std() > 1 and y.std() > 1 else 0
    wa, wb = ref.width / ref.height, (b[2] - b[0]) / (b[3] - b[1])
    return float(iou * min(wa / wb, wb / wa) ** 0.5), float(np.nan_to_num(cor))


ONE_SIDED = 0.75   # (how alike a piece's two sides look at most when both have to be drawn)
# (a symmetric piece may be drawn from its other side, a view from above with its front any way round)
TURNS = {"left": ("", "mirror"), "right": ("", "mirror"), "top": ("", 180, 90, 270)}


def turned(c, turn):
    return c if not turn else ImageOps.mirror(c) if turn == "mirror" else c.rotate(turn, expand=True)


def align(path, folder, tag, symmetric=True, ours="view_", views=()):
    """a reference picture -> [{view, file, iou}] laid over our views (folder/view_<name>.png); [] = just a picture.
    views: how they lie when it was drawn from our own sheet (model_sheet)"""
    folder = Path(folder)
    im = Image.open(path).convert("RGB")
    boxes = objects(im, len(views))
    if not 1 <= len(boxes) <= 5:
        return []
    ours = {v: Image.open(p).convert("RGBA") for v in ("front", "left", "back", "right", "top") if (p := folder / f"{ours}{v}.png").exists()}
    cuts, session = [], None
    for b, m in boxes:
        c, session = cut(im, b, m, folder, session)
        cuts.append(c)
    pairs = []
    n = 2 if len(views) < 5 else 3
    for i, c in enumerate(cuts):
        x0, y0, x1, y1 = boxes[i][0]
        cell = min(int((y0 + y1) / im.height), 1) * n + min(int((x0 + x1) / 2 / im.width * n), n - 1)
        hint = views[cell] if cell < len(views) else None
        for v, o in ours.items():
            for turn in TURNS.get(v if symmetric or v == "top" else "", ("",)):
                iou, cor = likeness(turned(c, turn), o)
                if iou > 0.7:
                    pairs.append((iou + 0.6 * cor - 0.02 * bool(turn) + 0.4 * (v == hint), i, v, turn, iou))
    out, used, seen = [], set(), set()
    for s, i, v, turn, iou in sorted(pairs, reverse=True):
        if i in used or v in seen:
            continue
        used.add(i)
        seen.add(v)
        c = turned(cuts[i], turn)
        k = 1.5   # (1500 px for the kit's 1000: fine enough to paint with)
        q = ours[v].getbbox()
        s_ = UNIT * k / ours[v].width
        x0, y0, x1, y1 = (round(t * s_) for t in q)
        canvas = Image.new("RGBA", (round(UNIT * k),) * 2, (0, 0, 0, 0))
        canvas.paste(c.resize((max(1, x1 - x0), max(1, y1 - y0)), Image.LANCZOS), (x0, y0))
        f = folder / f"ref_{tag}_{v}.png"
        canvas.save(f)
        out.append({"view": v, "file": f.name, "iou": round(iou, 3), "stretch": round((c.width / c.height) / ((x1 - x0) / max(1, y1 - y0)), 3)})
    return out if len(out) >= max(1, len(cuts) - 1) else []


def luma(path, size=UNIT):
    """a picture in view units: brightness (nan outside the piece)"""
    im = Image.open(path).convert("RGBA").resize((size, size), Image.LANCZOS)
    a = np.asarray(im).astype(float)
    y = a[..., :3] @ [0.299, 0.587, 0.114]
    y[a[..., 3] < 128] = np.nan
    return y


def seam(y, y0, y1):
    """does the drawing show a dark line down its middle between two heights?"""
    rows = y[max(0, round(y0) + 4):round(y1) - 4, 460:541]
    if rows.shape[0] < 4 or np.isnan(rows).mean() > 0.5:
        return None
    c = np.nanmean(rows, 0)
    return bool(c[34:47].min() < 0.7 * np.nanmedian(np.r_[c[8:28], c[53:73]]))


def close_middle(folder, refs, program):
    """a plate given as two halves with a slot between them, where the drawing shows none, is one plate across the middle
    -> words about it (the program is changed in place)"""
    said, seen = [], {}
    for p in program.get("parts", []):
        v = p.get("view")
        if p["type"] != "plate" or p.get("cells") or p["side"] != "both" or v not in ("front", "back", "top") or v not in refs or p.get("around") or any(len(q) == 3 for q in p["outline"]):
            continue
        ln = p["outline"]
        near = [abs(x - 500) <= 24 for x, _ in ln]
        n = len(ln)
        at = [i for i in range(n) if near[i] and near[(i + 1) % n]]
        if not at or sum(near) == n:
            continue
        start = next((i for i in range(n) if near[i] and not near[i - 1]), None)
        run = []
        while near[(start + len(run)) % n]:
            run.append((start + len(run)) % n)
        ys = [ln[i][1] for i in run]
        if len(run) != sum(near) or max(ys) - min(ys) < 24:
            continue
        y = seen.setdefault(v, None) if v in seen else None
        if y is None:
            y = seen[v] = luma(folder / refs[v])
        if seam(y, min(ys), max(ys)) is not False:
            continue
        rest = [ln[(run[-1] + 1 + i) % n] for i in range(n - len(run))]
        p["outline"] = [[500, ln[run[-1]][1]], *rest, [500, ln[run[0]][1]]]
        p["side"] = "middle"
        said.append(f"{p['id']}: the drawing shows no line down the middle there, so its halves were joined into one plate (side \"middle\")")
    return said


def follow(folder, refs, symmetric=True, inward=60.0, inset=14.0, name="follow.npz"):
    """follow.npz: how far the smooth base moves in every view so that the plates on it end at the drawing's silhouette.
    The generator's shape is a little off the drawing (a wider jaw, a longer chin), and plates laid on it are off with it.
    inward: a piece already worn by a character may not be drawn into its head. inset: the plates' height, 0 for a base that
    carries the drawing itself"""
    from scipy.ndimage import distance_transform_edt as edt, gaussian_filter, map_coordinates
    folder = Path(folder)
    out, off = {}, {}
    side = lambda m: edt(m) - edt(~m)   # (inside is positive)
    k = 4
    for v, f in refs.items():
        y, own = luma(folder / f), luma(folder / f"first_view_{v}.png")
        goal, now = ~np.isnan(y), ~np.isnan(own)
        # (a plate stands over the base by its height; a dark neck has none)
        lit = gaussian_filter(np.where(goal, np.nan_to_num(y), 0.0), 14) / np.maximum(gaussian_filter(goal.astype(float), 14), 0.05)
        room = gaussian_filter(np.where(lit > 1.15 * np.nanmedian(y) * 0.6, inset, min(3.0, inset)), 10)
        g = gaussian_filter(side(goal), 2)
        s = gaussian_filter(side(now), 2)
        gy, gx = np.gradient(g)
        sy, sx = np.gradient(s)
        p = np.argwhere(now & (np.abs(s) < 1.0))[::5][:, ::-1].astype(float)
        at = lambda a, q: map_coordinates(a, [q[:, 1], q[:, 0]], order=1, mode="nearest")
        n0 = np.stack([at(sx, p), at(sy, p)], 1)
        n0 /= np.linalg.norm(n0, axis=1, keepdims=True) + 1e-9
        q, field = p.copy(), np.zeros((UNIT // k, UNIT // k, 2))
        for _ in range(4):
            d = at(g, q) - at(room, q)
            n = np.stack([at(gx, q), at(gy, q)], 1)
            n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-9
            step = -d[:, None] * n
            total = q + step - p
            # (what the drawing does not show, a neck behind a chin, stays where it is)
            ok = ((n * n0).sum(1) > 0.6) & (np.linalg.norm(total, axis=1) < 60)
            w, m = np.zeros(field.shape[:2]), np.zeros_like(field)
            c = np.clip((p / k).astype(int), 0, UNIT // k - 1)
            np.add.at(w, (c[ok, 1], c[ok, 0]), 1.0)
            np.add.at(m, (c[ok, 1], c[ok, 0]), step[ok])
            blur = lambda a, r: gaussian_filter(a, r / k, truncate=5)
            near, far = blur(w, 22), blur(w, 75)
            add = np.stack([(blur(m[..., i], 22) * 3 + blur(m[..., i], 75)) / (near * 3 + far + 1e-5) for i in (0, 1)], -1)
            if symmetric and v in ("front", "back", "top"):
                add = (add + add[:, ::-1] * [-1, 1]) / 2
            field += add
            q = p + np.stack([at(field[..., i], p / k) for i in (0, 1)], 1)
        # (no farther into the piece than allowed)
        n = np.stack([a[::k, ::k] for a in (sx, sy)], -1)
        n /= np.linalg.norm(n, axis=-1, keepdims=True) + 1e-9
        deep = (field * n).sum(-1)
        field -= np.maximum(deep - inward, 0)[..., None] * n
        out[v] = field.astype(np.float32)
        off[v] = [round(float(np.median(np.abs(at(g, z)[ok] - at(room, z)[ok]))), 1) for z in (p, q)]
    np.savez(folder / name, **out)
    return off


def inside(folder, view, box):
    """the drawing's cells in a box, in words"""
    import cells
    z = cells.load(folder, view)
    if not z:
        return ""
    k = cells.K
    got = np.bincount(z["w"][round(box[1] * k):round(box[3] * k), round(box[0] * k):round(box[2] * k)].ravel())
    all_ = np.bincount(z["w"].ravel())
    ids = [i for i in np.argsort(-got) if i and got[i] > 500 and got[i] > 0.3 * all_[i]][:4]
    return f" (cells {', '.join(map(str, ids))})" if ids else ""


def judge(folder, refs, base):
    """the build against the drawing, by measure: plates still missing, parts past the silhouette
    -> (words, {view: [boxes of bare places]})"""
    from scipy import ndimage
    said, boxes, smooth = [], {}, base == "smooth"   # (a carved base has the drawing's plates on it: nothing is bare)
    if not refs or not (folder / "cover.npz").exists():
        return said, boxes
    cover = np.load(folder / "cover.npz")
    rims = json.loads((folder / "outlines.json").read_text(encoding="utf-8")) if (folder / "outlines.json").exists() else {}
    bare, past = [], {}
    for v, f in refs.items():
        if v not in cover.files:
            continue
        y = luma(folder / f)
        c = cover[v]
        k = UNIT // len(c)
        if smooth:
            cell = y[:len(c) * k, :len(c) * k].reshape(len(c), k, len(c), k)
            some = ~np.isnan(cell)
            cell = np.where(some, cell, 0).sum((1, 3)) / np.maximum(some.sum((1, 3)), 1)
            cell[some.mean((1, 3)) < 0.5] = np.nan
            dark = np.nanmedian(cell)   # (the drawing is mostly dark metal; a gleam on a neck is no plate)
            want = (c == 1) & (np.nan_to_num(cell) > max(dark * 2, 60))
            lab, n = ndimage.label(ndimage.binary_opening(want, np.ones((3, 3))))
            for i, s in enumerate(ndimage.find_objects(lab), 1):
                m = int((lab[s] == i).sum())
                if m * k * k > 1800:
                    box = [s[1].start * k, s[0].start * k, s[1].stop * k, s[0].stop * k]
                    bare.append((m * k * k, v, box))
        # (the drawing's proportions are a little off the piece's: past the silhouette is past both)
        bent = base in ("smooth", "drawn") and (folder / "follow.npz").exists()   # (the base was taken to the drawing's silhouette: nothing else counts)
        off = ndimage.distance_transform_edt(np.isnan(y) if bent else np.isnan(y) & np.isnan(luma(folder / f"first_view_{v}.png")))
        for name, line in rims.get(v, []):
            d = [off[min(max(q[1], 0), UNIT - 1), min(max(q[0], 0), UNIT - 1)] for q in line]
            if max(d) > (16 if bent else 26) and v != "top" and max(d) > past.get(name, (0,))[0]:
                past[name] = (max(d), v)
    for m, v, box in sorted(bare, reverse=True)[:8]:
        said.append(f"NOTHING IS BUILT in the {v} view between x {box[0]}-{box[2]} and y {box[1]}-{box[3]}{inside(folder, v, box)}, the bare dark base shows there like a hole, but the drawing is lit: if it has a plate there, add it (red boxes in the picture); a soft neck or a recess stays bare")
        boxes.setdefault(v, []).append(box)
    for name, (d, v) in sorted(past.items(), key=lambda q: -q[1][0])[:6]:
        said.append(f"{name} stands {round(d)} units out past the drawing's silhouette in the {v} view: make it lower or smaller")
    return said, boxes


def traced(im, rows, size, boxes=()):
    """a goal picture with the built parts' rims over it, each with its id"""
    im = im.copy()
    d, k, f = ImageDraw.Draw(im), size / UNIT, font(max(11, round(size / 64)))
    for b in boxes:
        d.rectangle([q * k for q in b], outline=(255, 40, 40), width=3)
    names = {}
    for name, line in rows:
        h = sum(ord(c) * (i + 7) for i, c in enumerate(name)) % 360
        c = tuple(round(255 * x) for x in colorsys.hsv_to_rgb(h / 360, 0.75, 1.0))
        for (x0, y0, s0), (x1, y1, s1) in zip(line, line[1:] + line[:1]):
            if s0 and s1:
                d.line([(x0 * k, y0 * k), (x1 * k, y1 * k)], fill=c, width=2)
        seen = [(x, y) for x, y, s in line if s]
        if name not in names:   # (a twin has the same name: once is enough)
            names[name] = (sum(x for x, _ in seen) / len(seen) * k, sum(y for _, y in seen) / len(seen) * k, c)
    for name, (x, y, c) in names.items():
        w = d.textlength(name, font=f)
        d.rectangle([x - w / 2 - 2, y - 8, x + w / 2 + 2, y + 9], fill=(18, 18, 20))
        d.text((x - w / 2, y - 8), name, font=f, fill=c)
    return im


def sheet(folder, refs, built, boxes=None, big=1000, small=680):
    """the pictures one pass shows the assistant: [(title, file)]. For every view the goal at full size (the user's drawing,
    or the piece as it came), with the outlines of what is built over it, then the piece now"""
    folder = Path(folder)
    out = []
    views = [v for v in ("front", "left", "back", "right", "top") if (folder / f"view_{v}.png").exists()]
    rims = json.loads((folder / "outlines.json").read_text(encoding="utf-8")) if built and (folder / "outlines.json").exists() else {}
    for v in views:
        ref = refs.get(v)
        goal = grid(flat(Image.open(folder / (ref or f"first_view_{v}.png")), big), f"{v}: " + ("the reference drawing" if ref else "the piece as it came"))
        if rims.get(v):
            goal = traced(goal, rims[v], big, (boxes or {}).get(v, ()))
        goal.save(folder / f"ask_{v}.png")
        what = "the reference drawing, the goal" if ref else "the piece as it came from the generator"
        out.append((f"{v} view: {what}" + (", with the outlines of your parts drawn over it: an outline must lie on the line it stands for" if rims.get(v) else ""), folder / f"ask_{v}.png"))
        if built and v != "top":
            grid(flat(Image.open(folder / f"view_{v}.png"), small), f"{v}: the piece now").save(folder / f"ask_{v}_now.png")
            out.append((f"{v} view: the piece now", folder / f"ask_{v}_now.png"))
    clay = [flat(Image.open(folder / f"clay_{v}.png"), 640) for v in views][:4]
    rows = [row(clay[i:i + 2]) for i in range(0, len(clay), 2)]
    o = Image.new("RGB", (max(r.width for r in rows), sum(r.height + 8 for r in rows) - 8), (20, 20, 22))
    y = 0
    for r in rows:
        o.paste(r, (0, y))
        y += r.height + 8
    o.save(folder / "ask_clay.png")
    out.append((f"the piece now as plain clay ({', '.join(views[:4])}): only the shape, dents, overlaps and torn edges show here", folder / "ask_clay.png"))
    return out


def tidy(path, most=2400):
    """a generated picture as an ordinary PNG of a sensible size (a model may send a JPEG of 4096) -> the path"""
    im = Image.open(path)
    im.load()
    if im.format != "PNG" or im.mode != "RGB" or max(im.size) > most:
        im = im.convert("RGB")
        im.thumbnail((most, most), Image.LANCZOS)
        im.save(path)
    return path


def glance(folder, out, size=420):
    """a small strip for the chat: what a pass has built"""
    folder = Path(folder)
    views = [v for v in ("front", "left", "back") if (folder / f"view_{v}.png").exists()]
    row([flat(Image.open(folder / f"view_{v}.png"), size) for v in views], 4).save(out, quality=88)


def sheet_views(folder):
    """the sides a clean reference is drawn from: front, side, back and top; both sides of a piece worn on one side (a
    pauldron's outside is not its inside)"""
    folder = Path(folder)
    out = ["front", "left", "back", "top"]
    if (folder / "view_right.png").exists():   # (only an uneven piece has it)
        other = ImageOps.mirror(Image.open(folder / "view_right.png").convert("RGBA"))
        box = other.getbbox()
        if box and likeness(other.crop(box), Image.open(folder / "view_left.png").convert("RGBA"))[1] < ONE_SIDED:
            out.insert(3, "right")
    return out


def model_sheet(folder, out, views, size=760):
    """the piece's views on one flat dark picture in two rows: what a clean reference is drawn from"""
    folder, n = Path(folder), 2 if len(views) < 5 else 3
    o = Image.new("RGB", (n * size, 2 * size), (21, 25, 33))
    for i, v in enumerate(views):
        o.paste(flat(Image.open(folder / f"view_{v}.png"), size, (21, 25, 33)), (i % n * size, i // n * size))
    o.save(out)