"""Draws the shared emblems and the digits 0-9: pictures on transparency, the decals the «Paint» brush and «Armour texture»
put on a piece. The emblems are of the game's world, cut as an engraver would: its powers (the House's lion, a goblin, a
goblin mage, the spark of magic, Orvent's soul stone, the Abyss, a worg) and a seal for each of the eleven branches of magic.

    python make_decals.py [out_dir] [sheet.png]

Everything is drawn here in a 100 x 100 box (y down), 3x oversampled. The heads and the lion are engraved from the pictures
in heads/ (red: the light on it, green: its depth, blue: its shape), taken from the game's own models and the House's banner.
What is lit is solid, the half-tones are lines that follow the form, the shadows are cut through. Two pictures of each: NAME.png,
«As drawn», worn pigments on a blackened ground that holds the sign together on light steel and on dark; cut/NAME.png, the
engraving alone, whose alpha is laid on in paint, gilding or silver. A decal of one's own is any PNG put in export/decals."""
import math
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as nd

SIZE, OVER = 512, 3
BIG = SIZE * OVER
K = BIG / 100
HEADS = Path(__file__).resolve().parent / "heads"
YY, XX = np.mgrid[0:BIG, 0:BIG].astype(np.float32) / K   # each pixel's place in the box


# ---------------------------------------------------------------- lines and shapes
def _bez(p0, p1, p2, p3, n=24):
    return [tuple((1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * b + 3 * (1 - t) * t * t * c + t ** 3 * d for a, b, c, d in zip(p0, p1, p2, p3))
            for t in (i / n for i in range(1, n + 1))]


def polys(d):
    """An SVG-like path (M, L, C, Q, Z, absolute) -> its polygons."""
    out, cur, pts = [], None, []
    tok = re.findall(r"[MLCQZ]|-?\d+(?:\.\d+)?", d)
    i, cmd = 0, None
    while i < len(tok):
        if tok[i] in "MLCQZ":
            cmd = tok[i]; i += 1
            if cmd == "Z":
                if pts: out.append(pts)
                pts = []
                continue
        if cmd == "M":
            if pts: out.append(pts)
            cur = (float(tok[i]), float(tok[i + 1])); pts = [cur]; i += 2; cmd = "L"
        elif cmd == "L":
            cur = (float(tok[i]), float(tok[i + 1])); pts.append(cur); i += 2
        elif cmd == "C":
            c = [float(x) for x in tok[i:i + 6]]; i += 6
            pts += _bez(cur, c[0:2], c[2:4], c[4:6]); cur = tuple(c[4:6])
        elif cmd == "Q":
            c = [float(x) for x in tok[i:i + 4]]; i += 4
            q1 = (cur[0] + 2 / 3 * (c[0] - cur[0]), cur[1] + 2 / 3 * (c[1] - cur[1]))
            q2 = (c[2] + 2 / 3 * (c[0] - c[2]), c[3] + 2 / 3 * (c[1] - c[3]))
            pts += _bez(cur, q1, q2, c[2:4]); cur = tuple(c[2:4])
    if pts: out.append(pts)
    return out


def as_polys(s):
    return polys(s) if isinstance(s, str) else [s] if s and isinstance(s[0][0], (int, float)) else list(s)


def mirror(s):
    return [[(100 - x, y) for x, y in p] for p in as_polys(s)]


def both(s):   # a half drawn on the right, and its mirror
    return as_polys(s) + mirror(s)


def turn(s, deg, c=(50, 50), k=1.):
    a = math.radians(deg); co, si = math.cos(a) * k, math.sin(a) * k
    return [[(c[0] + (x - c[0]) * co - (y - c[1]) * si, c[1] + (x - c[0]) * si + (y - c[1]) * co) for x, y in p] for p in as_polys(s)]


def around(s, n, start=0., c=(50, 50)):
    return [p for i in range(n) for p in turn(s, start + 360 * i / n, c)]


def pen(s, *w):
    """Lines as shapes: the widths w spread along each line (one: even; 0 at an end: a point)."""
    out = []
    for p in as_polys(s):
        p = [q for i, q in enumerate(p) if i == 0 or math.dist(q, p[i - 1]) > 1e-6]
        if len(w) > 2:   # (points along a straight line too: the widths change there)
            p = p[:1] + [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for a, b in zip(p, p[1:]) for n in [max(1, int(math.dist(a, b) / 1.5))] for k in range(1, n + 1)]
        d = [0.]
        for a, b in zip(p, p[1:]): d.append(d[-1] + math.dist(a, b))
        L, R = [], []
        for i, (x, y) in enumerate(p):
            a, b = p[max(i - 1, 0)], p[min(i + 1, len(p) - 1)]; h = math.dist(a, b) or 1
            nx, ny = -(b[1] - a[1]) / h, (b[0] - a[0]) / h
            u = d[i] / (d[-1] or 1) * (len(w) - 1); j = min(int(u), len(w) - 2) if len(w) > 1 else 0
            r = (w[0] if len(w) == 1 else w[j] + (w[j + 1] - w[j]) * (u - j)) / 2
            L.append((x + nx * r, y + ny * r)); R.append((x - nx * r, y - ny * r))
        out.append(L + R[::-1])
    return out


def spiral(r0, r1, a0, turns, c=(50, 50), n=90, p=1.):   # from r0 at the angle a0 to r1, turning
    out = []
    for i in range(n + 1):
        t = i / n; r = r0 + (r1 - r0) * t ** p; a = math.radians(a0 + 360 * turns * t)
        out.append((c[0] + r * math.cos(a), c[1] + r * math.sin(a)))
    return out


def disc(r, c=(50, 50), n=180):
    return [(c[0] + r * math.cos(2 * math.pi * i / n), c[1] + r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def ring(r, w, c=(50, 50)):
    p = disc(r, c); return pen(p + p[:2], w)


def at(r, deg, c=(50, 50)):   # deg from the top, clockwise
    a = math.radians(deg - 90); return (c[0] + r * math.cos(a), c[1] + r * math.sin(a))


def mask(s):
    m = np.zeros((BIG, BIG), np.float32); w, k = area(s)
    if w: m[w] = k
    return m


def area(s, pad=2):
    """A shape's own window of the plate and the shape in it (a whole mask: its window cut out of it)."""
    if isinstance(s, np.ndarray):
        ys, xs = np.nonzero(s.max(1) > 0)[0], np.nonzero(s.max(0) > 0)[0]
        if not len(ys): return None, None
        w = (slice(max(ys[0] - pad, 0), ys[-1] + pad + 1), slice(max(xs[0] - pad, 0), xs[-1] + pad + 1)); return w, s[w]
    ps = [np.array(p, np.float32) * K for p in as_polys(s) if len(p) > 2]
    if not ps: return None, None
    lo, hi = np.min([p.min(0) for p in ps], 0), np.max([p.max(0) for p in ps], 0)
    x0, y0 = np.maximum(np.floor(lo).astype(int) - pad, 0); x1, y1 = np.minimum(np.ceil(hi).astype(int) + pad + 1, BIG)
    if x1 <= x0 or y1 <= y0: return None, None
    m = Image.new("L", (int(x1 - x0), int(y1 - y0)), 0); dr = ImageDraw.Draw(m)
    for p in ps: dr.polygon([tuple(q) for q in (p - (x0, y0)).tolist()], fill=255)
    return (slice(int(y0), int(y1)), slice(int(x0), int(x1))), np.asarray(m, np.float32) / 255


# ---------------------------------------------------------------- the plate: what is solid, engraved, cut
class Plate:
    def __init__(self, colour):
        self.a = np.zeros((BIG, BIG), np.float32); self.rgb = np.zeros((BIG, BIG, 3), np.float32) + np.array(colour, np.float32); self.c = colour
        self.ink, self.full = 3.4, True   # the blackened ground: it closes gaps up to twice this; full: no windows in it

    def solid(self, s, colour=None):
        w, m = area(s)
        if w: self.a[w] = np.maximum(self.a[w], m); self._tint(w, m, colour)
        return self

    def cut(self, s):
        w, m = area(s)
        if w: self.a[w] *= 1 - m
        return self

    def _tint(self, w, m, colour):
        k = m[..., None]; self.rgb[w] = self.rgb[w] * (1 - k) + np.array(colour or self.c, np.float32) * k

    def grave(self, m, tone, form=None, colour=None, ang=0., pitch=1.9, curve=0., lo=.14, hi=.74, edge=.55):
        """The shape m filled by its tone (0-1): solid where lit, lines in the half-tones, nothing in the shadow; the lines
        go at the angle and bend with the form. edge: a thin outline that holds the shadow side."""
        w, m = area(m, 4)
        if not w: return self
        if np.ndim(tone): tone = tone[w]
        a = math.radians(ang); ph = (YY[w] * math.cos(a) + XX[w] * math.sin(a)) / pitch
        if form is not None: ph = ph + form[w] * curve
        duty = np.clip((tone - lo) / (hi - lo), 0, 1); saw = np.abs(ph % 1 * 2 - 1)
        ink = np.clip((duty - saw) * pitch * K * .5 + .5, 0, 1) * np.clip(duty * 14, 0, 1); ink = np.maximum(ink, np.clip((duty - .9) * 10, 0, 1))
        if edge: ink = np.maximum(ink, np.clip(edge * K - nd.distance_transform_edt(m > .5) + .5, 0, 1))
        self.a[w] = self.a[w] * (1 - m) + ink * m; self._tint(w, m, colour); return self

    def image(self, seed=0, wear=.05, rim=1.05):
        """Worn: chips out of the paint, the pigment uneven; scaled down -> (on its blackened ground, the engraving alone).
        rim: how far the ground stands out round the sign."""
        a = self.a.reshape(SIZE, OVER, SIZE, OVER).mean((1, 3)); rgb = self.rgb[OVER // 2::OVER, OVER // 2::OVER]
        rng = np.random.default_rng(seed + 7); n = lambda s: (lambda x: x / x.std())(nd.gaussian_filter(rng.standard_normal((SIZE, SIZE)), s, mode="wrap"))
        coarse, fine = n(26), n(1.7)
        chip = np.clip((fine + .75 * coarse - 2.55 + wear * 8) * 2.2, 0, 1) if wear else 0
        grey = rgb @ np.array([.3, .59, .11], np.float32); rgb = (grey[..., None] + (rgb - grey[..., None]) * .66) * .94   # old pigment, not paint out of a tube
        rgb = rgb * (1 + .085 * coarse + .05 * n(5) + .03 * n(.8))[..., None]
        k, ink = SIZE / 100, self.ink; near = nd.distance_transform_edt(a < .35); a = np.clip(a * (1 - chip), 0, 1)
        far = np.pad(near, 40, mode="constant", constant_values=1e3); back = nd.distance_transform_edt(far < ink * k)[40:-40, 40:-40]   # (the ground: grown, then drawn back)
        g = np.clip(np.maximum(np.where(back > 0, back - (ink - rim) * k, -9), (rim * k - near) * .9) / 1.6 + .5, 0, 1); g = np.maximum(g, nd.binary_fill_holes(g > .5)) if self.full else g
        g = g * (.9 - .7 * np.clip((fine * .6 + coarse * .9 - 2.1) * 1.6, 0, 1))
        both_ = a + g * (1 - a); dark = np.array((25, 22, 21), np.float32) * (1 + .1 * coarse)[..., None]; on = (a / np.maximum(both_, 1e-4))[..., None]
        pic = lambda c, m: (lambda im: (im.putalpha(Image.fromarray((m * 255).astype(np.uint8))), im)[1])(Image.fromarray(np.clip(c, 0, 255).astype(np.uint8), "RGB").convert("RGBA"))
        return pic(rgb * on + dark * (1 - on), both_), pic(rgb, a)


def relief(m, r, light=(-.55, -.6, .58), folds=()):
    """A shape rounded r deep at its edges, with ridges along lines [(line, width, height)] -> (its tone, its form)."""
    w, m0 = area(m, 24); full = m; m = m0
    d = nd.distance_transform_edt(m > .5) / K; h = r * np.sqrt(np.clip(1 - (1 - np.clip(d / r, 0, 1)) ** 2, 0, 1))
    for line, wide, k in folds:
        q = nd.distance_transform_edt(mask(pen(line, .3))[w] < .5) / K; h = h + k * np.exp(-(q / wide) ** 2)
    h = nd.gaussian_filter(h, .45 * K); gy, gx = np.gradient(h * K); n = np.stack([-gx, -gy, np.ones_like(h)], -1); n /= np.linalg.norm(n, axis=-1, keepdims=True)
    L = np.array(light, np.float32); t, f = np.zeros_like(full), np.zeros_like(full); t[w], f[w] = np.clip(n @ (L / np.linalg.norm(L)), 0, 1), h; return t, f


def head(name, box=(0, 0, 100), bite=0.):
    """A picture of heads/ laid into the box (x, y, side) -> tone, form, shape. bite: the creases and lids cut deeper."""
    im = Image.open(HEADS / f"{name}.png").convert("RGB"); n = int(box[2] * K)
    big = Image.new("RGB", (BIG, BIG)); big.paste(im.resize((n, n), Image.LANCZOS), (int(box[0] * K), int(box[1] * K)))
    b = np.asarray(big, np.float32) / 255; m = (b[..., 2] > .5).astype(np.float32); t = nd.gaussian_filter(b[..., 0], 1.2)
    if bite: g = lambda x: nd.gaussian_filter(x, .022 * n); t = np.clip(t + bite * (t - g(t * m) / np.maximum(g(m), 1e-3)), 0, 1) * m
    return t, nd.gaussian_filter(b[..., 1], 5), m


GOLD, BRASS, BONE, ASH, EMBER = (186, 146, 72), (158, 126, 70), (198, 184, 152), (158, 158, 152), (206, 96, 34)


# ---------------------------------------------------------------- the world's powers
def house_lion():   # the lion of the House's banners
    P = Plate(GOLD); P.ink, P.full = 1.5, False; t, f, m = head("house_lion", (1, 1, 98))
    return P.grave(m, nd.gaussian_filter(t, 2.2), None, pitch=1.2, lo=.30, hi=.52, edge=.4)


def goblin():
    P = Plate((160, 160, 118)); t, f, m = head("goblin", (1, 1, 98), 2.2)
    return P.grave(m, t, f, ang=-24, curve=7, pitch=1.7, lo=.2, hi=.66)


def goblin_mage():   # a goblin's face in the shade of a hood, the spark on its brow
    P = Plate((134, 118, 150))
    hood = mask(both("M 50 3 C 60 8 71 21 74 38 C 76 52 78 62 86 70 C 92 76 96 85 97 97 L 86 93.6 L 79 98.6 L 70 94 L 61 99 L 50 95 Z")); face = mask(both("M 50 21 C 60 23 66.6 34 66.6 48 C 66.6 62 60 74 50 80 Z"))
    folds = [(l, w, k) for l, w, k in ((s, w, k) for q, w, k in (("M 50 12 C 64 18 70.6 34 70.4 50 C 70.4 64 76 74 82 90", 2.2, 2.6), ("M 58 72 C 64 78 68 86 70 95", 1.8, 2.2), ("M 71 62 C 78 72 86 80 90 94", 1.8, 1.8), ("M 53 80 C 57 86 59 92 60 98", 1.6, 1.8)) for s in both(q))]
    t, f = relief(hood, 5, light=(-.5, -.5, .5), folds=folds)
    P.grave(hood * (1 - face), t ** 1.5, f, ang=78, curve=.55, lo=.16, hi=.86)
    t, f, m = head("hero", (22, 20, 56), 1.6); shade = np.clip((YY - 31) / 26, 0, 1) * np.clip(1.25 - np.abs(XX - 50) / 17, 0, 1)
    P.cut(face).grave(face * m, t * (.16 + .84 * shade), f, colour=(160, 160, 118), curve=6, pitch=1.6, lo=.16, hi=.7, edge=0)
    P.solid(both("M 53.4 46.6 C 55.4 44.6 58.6 44.2 61 45 C 59.6 47.4 56 48.2 53.4 46.6 Z"), EMBER)
    P.solid(pen("M 66.6 48 C 66.6 34 60 23 50 21 C 40 23 33.4 34 33.4 48 C 33.4 62 40 74 50 80 C 60 74 66.6 62 66.6 48", .7))
    P.cut(rose(9.4, 1.9, (50, 14))).solid(rose(7.6, 1.1, (50, 14)), (176, 196, 206))
    return P


def rose(R, w, c=(50, 50), n=4, start=0.):   # thin points out of a centre
    return [p for i in range(n) for p in [[at(R, start + 360 * i / n, c), at(w, start + 360 * (i + .5) / n, c), c, at(w, start + 360 * (i - .5) / n, c)]]]


def facets(P, R, w, n, start=0., colour=None, c=(50, 50)):   # a rose's points, one side lit, the other hatched
    for i in range(n):
        a = start + 360 * i / n; tip = at(R, a, c); l, r = at(w, a - 180 / n, c), at(w, a + 180 / n, c)
        P.cut(pen([l, tip, r], 1.5)); P.solid([tip, l, c], colour); m = mask([tip, r, c]); P.grave(m, .42, ang=a + 62, pitch=1.5, colour=colour, edge=.45)


def spark():   # the spark of magic: a star of a core, cut as a compass rose, in thin rings
    P = Plate((172, 190, 202)); P.ink = 1.1; rng = np.random.default_rng(21); n = 64
    P.solid([p for i in range(n) for r in [abs(math.sin(2 * math.pi * i / n * 2)) ** 1.6] for p in pen([at(13.4, i * 360 / n), at(22 + 13 * r * rng.uniform(.75, 1.15) + (4 if i % 2 else 0), i * 360 / n)], 1.05 if i % 2 else .7, 0)], BRASS)
    P.solid([p for a in range(45, 360, 90) for p in pen([at(37 + 3 * j, a) for j in (0, 1)], 0, 1.5, 0)], BRASS)
    for a, R, w in ((90, 35, 6.6), (270, 35, 6.6), (0, 49.4, 7), (180, 49.4, 7)):
        tip, c = at(R, a), (50, 50); l, r = at(w, a - 45), at(w, a + 45); P.cut(pen([l, tip, r], 2)); P.solid([tip, l, c]); P.grave([tip, r, c], .42, ang=a + 62, pitch=1.5, edge=.45)
    for i in range(4): P.cut(pen([at(7, 45 + 90 * i), (50, 50)], .5))
    P.cut([disc(4.6)]).solid([[at(3.4, 90 * i) for i in range(4)]])
    return P


def orvent():   # Orvent's soul stone in the crown of its rays, the souls streaming up to it
    P = Plate((112, 152, 142)); P.ink = 1.8
    P.solid([p for i in range(-7, 8) for p in pen([at(27 if i % 2 else 29, i * 10.5, (50, 43)), at(35 if i % 2 else 42.6, i * 10.5, (50, 43))], 1.5 if i % 2 == 0 else 1., 0)], GOLD)
    a, b, c, d, e, g = (50, 18), (63.6, 31), (63.6, 56), (50, 77), (55.6, 34), (55.6, 58)
    for q, tone, ang in (([a, mirror([b])[0][0], mirror([e])[0][0]], 1, 0), ([a, mirror([e])[0][0], e], .5, 0), ([a, e, b], .24, 60),
                         ([mirror([b])[0][0], mirror([c])[0][0], mirror([g])[0][0], mirror([e])[0][0]], .62, 90), ([mirror([e])[0][0], mirror([g])[0][0], g, e], 1, 0), ([e, g, c, b], .34, 90),
                         ([mirror([c])[0][0], d, mirror([g])[0][0]], .46, -50), ([mirror([g])[0][0], d, g], .6, 0), ([g, d, c], .2, 50)):
        P.grave(mask(q), tone, ang=ang, pitch=1.6, edge=.5); P.cut(pen(q + q[:1], .7))
    P.solid(pen([a, b, c, d, *[mirror([v])[0][0] for v in (c, b, a)]], 1.1))
    for i, (x0, y0, x1, y1, x2, y2, tx, ty, w) in enumerate(((60, 92, 78, 84, 72, 66, 74, 44, 2.4), (62, 96, 88, 86, 80, 66, 81, 42, 2.8), (66, 98.6, 99, 86, 87, 66, 88.4, 47, 2.2), (57, 87, 70, 81, 68, 70, 68.4, 58, 1.4))):
        P.solid(both(pen(f"M 50 {90 + 2.2 * i} C {x0} {y0} {x1} {y1} {x2} {y2} C {x2 - 6} {y2 - 10} {tx + 6} {ty + 12} {tx} {ty}", 0, w * .7, w, w * .7, 0)))
    return P


def abyss():   # the Abyss: a skull in the funnel that draws the dead world up
    P = Plate((112, 134, 92)); rng = np.random.default_rng(3)
    for i in range(26):
        a, w = i * 360 / 26 + rng.uniform(-3, 3), rng.uniform(.7, 2.3); P.solid(pen(spiral(rng.uniform(40, 49.4), 20, a, rng.uniform(.34, .5), p=.75), 0, w, w * 1.1, .5))
    t, f, m = head("skull", (21.5, 18, 57), 1.2); hole = "M 50 51.6 C 52 53.6 54 57.4 53.8 59.8 C 52.6 61 51 60.4 50 59.2 Z"
    P.cut(np.clip(1.9 * K - nd.distance_transform_edt(m < .5), 0, 1)); t = t * (1 - mask(both(hole)))
    jaw = both(pen("M 50 65.4 C 54 65.4 57.4 64.6 60 63", .9, .9, 0)) + [p for i in range(-4, 5) for p in pen([(50 + 2.15 * i, 62.2 - .1 * abs(i)), (50 + 2.05 * i, 68.8 - .32 * abs(i))], 0, .75, 0)]
    P.grave(m, t * (1 - mask(jaw)), f, colour=BONE, curve=7, pitch=1.7, lo=.2, hi=.7)
    return P


def worg():
    P = Plate((152, 150, 146)); t, f, m = head("worg", (1, 1, 98), 1.6)
    return P.grave(m, t, f, ang=24, curve=8, pitch=1.8, lo=.17, hi=.72)


# ---------------------------------------------------------------- the branches of magic: a sign in a written circle
GLYPHS = ["0,0 1,4 2,0", "0,4 1,1 2,4;1,2.8 1,4", "0,.6 2,.6;0,3.4 2,3.4;1,.6 1,3.4", "0,0 0,4 2,4;.9,1 2,2.4", "2,0 2,4 0,4;0,.4 1.1,2", "0,0 2,0 1,2 2,4", "1,0 2,2 1,4 0,2 1,0;1,1.7 1,2.3",
          "0,1.4 1,0 2,1.4;0,3.6 1,2.2 2,3.6", "0,4 0,.6 2,.6 2,4;1,2.2 1,3.4", "0,0 2,0 2,2;0,1.6 0,4 2,4", "0,4 2,2 0,0;2,0 2,.8", "1,0 0,2 1,4;2,1 2,3"]   # invented: no letters or runes of our world


def seal(P, k):
    """The circle: two rings, between them a line of the mages' letters, its own for each branch."""
    P.solid(ring(48.6, 1.1) + ring(46.6, .5) + ring(37.4, .5) + ring(36, 1.), BRASS); rng = np.random.default_rng(100 + k); n = 28
    seq = [int(v) for v in rng.integers(0, len(GLYPHS), n)]
    for i in range(n):
        if i % 7 == 0:
            P.solid(turn([[(50, 4.8), (51.7, 8), (50, 11.2), (48.3, 8)]], 360 * i / n), BRASS); continue
        for line in GLYPHS[seq[i]].split(";"):
            pts = [tuple(float(v) for v in q.split(",")) for q in line.split()]
            P.solid(turn(pen([(50 + (x - 1) * 1.55, 5.2 + y * 1.4) for x, y in pts], .85), 360 * i / n), BRASS)
    return P


def magic_fire():
    P = Plate((196, 82, 40))
    tongues = [(-27, 48, 9, -8), (27, 50, 9, 8), (-19, 34, 11, 9), (18, 31, 11, -9), (-9, 24, 12, -7), (9, 22, 11, 8), (0, 15.4, 13, 5)]
    for x, top, w, s in tongues:
        b, tip = (50 + x * .42, 82), (50 + x, top); line = [b] + _bez(b, (b[0] + x * .8 + s, 66), (50 + x * 1.15 - s, (top + 72) / 2 - 4), tip, 40)
        P.cut(pen(line, w * .5, w + 2.2, w * .8, 0)); m = mask(pen(line, w * .3, w, w * .62, 0)); t, f = relief(m, w * .42, light=(-.7, -.25, .5)); P.grave(m, t ** 1.3, f, ang=80, pitch=1.6, curve=.3, lo=.2, hi=.72)
    return seal(P, 0)


def magic_ice():
    P = Plate((156, 184, 198))
    for i in range(6): P.solid(turn(pen("M 50 47 L 50 22", 1.6, 1.3) + both(pen("M 50 38 L 57 31.4", 1.3, 0) + pen("M 50 33 L 55.4 27.8", 1.2, 0) + pen("M 50 43 L 55 38.6", 1.2, 0)), 60 * i))
    for i in range(6):
        for s, lit in ((-1, 1.), (1, .4)):
            q = turn([[(50, 15), (50 + 3.4 * s, 21.6), (50, 29)]], 60 * i); P.grave(mask(q), lit, ang=60 * i + 60, pitch=1.4, edge=.45)
        P.cut(turn(pen("M 50 15 L 50 29", .6), 60 * i))
    hexa = [at(9.4, 60 * i + 30) for i in range(6)]; P.cut([[at(11, 60 * i + 30) for i in range(6)]])
    for i in range(6): P.grave(mask([hexa[i], hexa[(i + 1) % 6], (50, 50)]), (1, .7, .3, .22, .45, .8)[i], ang=60 * i, pitch=1.4, edge=.4)
    return seal(P, 1)


def magic_lightning():   # a forked bolt
    P = Plate((196, 176, 112)); rng = np.random.default_rng(11)

    def bolt(a, b, rough, deep):
        p = [a, b]
        for _ in range(deep):
            q = [p[0]]
            for u, v in zip(p, p[1:]):
                d = math.dist(u, v); o = rng.uniform(-1, 1) * rough * d; q += [((u[0] + v[0]) / 2 - (v[1] - u[1]) / d * o, (u[1] + v[1]) / 2 + (v[0] - u[0]) / d * o), v]
            p = q
        return p
    way = [(56, 15), (45.6, 31), (54.6, 36.6), (42.4, 55), (53, 59.6), (47, 85.4)]; main_ = [q for a, b in zip(way, way[1:]) for q in bolt(a, b, .16, 3)[:-1]] + way[-1:]; P.solid(pen(main_, .8, 4.6, 5, 4, 3, 0))
    for i, (k, dx, dy, w) in enumerate(((8, -21, 13, 2.2), (16, 23, 9, 2.4), (24, -19, 15, 2.2), (32, 18, 13, 1.9), (18, 15, 19, 1.4))):
        o = main_[k]; b = bolt(o, (o[0] + dx, o[1] + dy), .3, 4); P.solid(pen(b, w, w * .7, 0)); j = b[7]; P.solid(pen(bolt(j, (j[0] + dx * .25, j[1] + 13), .3, 3), w * .6, 0))
    return seal(P, 2)


def magic_earth():   # stone spikes breaking out of the ground
    P = Plate((176, 142, 98))
    for x, top, w, lean in ((30, 42, 6, -5), (70, 38, 6.4, 5), (39.6, 28, 7, -2.6), (61, 24, 7.4, 3), (50, 14.6, 8.4, .6)):
        tip, l, r, mid, bl, br, bm = (x + lean, top), (x - w * .8 + lean * .4, top + 17), (x + w * .8 + lean * .4, top + 14), (x + .12 * w + lean * .4, top + 20), (x - w, 75), (x + w, 75), (x + .1 * w, 75)
        P.cut([[(tip[0], tip[1] - 2), (l[0] - 1.2, l[1]), (bl[0] - 1.2, bl[1]), (br[0] + 1.2, br[1]), (r[0] + 1.2, r[1])]])
        for q, t, a in (([tip, l, mid], .95, 0), ([tip, mid, r], .3, 58), ([l, bl, bm, mid], .56, 84), ([mid, bm, br, r], .24, 70)):
            P.grave(mask(q), t, ang=a, pitch=1.5, edge=.45); P.cut(pen(q + q[:1], .5))
    P.cut([[(16, 72), (84, 72), (84, 90), (16, 90)]])
    P.solid(pen("M 18 73.6 L 30 72.6 L 41 74 L 52 72.8 L 64 74 L 82 73", 0, 1.7, 1.7, 1.7, 0))
    P.solid([p for x, y, l in ((24, 77, 9), (36, 77.6, 13), (52, 77, 15), (68, 77.4, 8), (31, 80.6, 14), (48, 80.8, 10), (60, 80.4, 9), (41, 84, 16)) for p in pen([(x, y), (x + l, y + .4)], 0, 1.1, 0)])
    return seal(P, 3)


def magic_air():   # three gusts
    P = Plate((172, 184, 176))
    for i in range(3):
        for r, w, t in ((31.6, 2.6, .60), (28, 1.5, .56), (24.6, 1., .5)):
            c = at(15.4, 120 * i + 36); line = [at(r, 120 * i - 150 + 160 * u / 40) for u in range(41)]
            e = line[-1]; k = math.dist(e, c); a0 = math.degrees(math.atan2(e[1] - c[1], e[0] - c[0])); line += spiral(k, k * .16, a0, t + .5, c, 70, .8)[1:]
            P.solid(pen(line, 0, w, w * 1.2, w, w * .8, 0))
    return seal(P, 4)


def magic_ward():   # a shield in two crossed squares
    P = Plate((118, 146, 180))
    P.solid(ring(27.4, 1.1)); P.solid([p for i in range(24) for p in ([[at(28.6, 15 * i - 2.6), at(33.4, 15 * i), at(28.6, 15 * i + 2.6)]] if i % 2 == 0 else pen([at(29.4, 15 * i), at(31.6, 15 * i)], .8))])   # a palisade
    s = both("M 50 29 C 55 32.6 61 33.8 67 33.4 C 68 50 63 64 50 73 Z"); P.cut(pen(s[0][:-1] + s[1][:-1][::-1] + s[0][:2], 4)).cut(s); m = mask(s); t, f = relief(m, 7, light=(-.75, -.4, .42)); P.grave(m, t, f, ang=64, pitch=1.6, curve=.25, lo=.2, hi=.78, edge=.9)
    P.cut(pen("M 50 27 L 50 74", .8) + pen("M 30 46 L 70 46", .8)); P.cut([disc(6.6, (50, 46))]).solid(ring(5, 1., (50, 46)) + rose(4, 1., (50, 46)))
    return seal(P, 5)


def magic_life():   # a tree and its roots
    P = Plate((138, 154, 96)); rng = np.random.default_rng(5); leaves, wood = [], []

    def grow(p, a, l, w, deep, down):
        e = (p[0] + l * math.sin(a), p[1] + (l if down else -l) * math.cos(a)); b = rng.uniform(-.16, .16) * l; mid = ((p[0] + e[0]) / 2 + b, (p[1] + e[1]) / 2); wood.extend(pen([p] + _bez(p, mid, mid, e, 10), w, w * .72) + [disc(w * .36, e, 16)])
        if deep == 0 or math.dist(e, (50, 50)) > 32: leaves.append((e, a, down)); return
        for s in ((-1, 1) if deep % 2 or down else (-1, 0, 1)): grow(e, a + s * rng.uniform(.32, .56) + rng.uniform(-.1, .1), l * rng.uniform(.7, .84), w * (.66 if s else .6), deep - 1, down)
    P.solid(both("M 50 40 L 51.6 42 C 51.8 54 52.4 60 57 65 L 50 65 Z")); grow((50, 43), -.5, 10, 2.9, 4, False); grow((50, 43), .5, 10, 2.9, 4, False); grow((50, 42), 0, 11, 2.8, 4, False)
    n = len(leaves); grow((46.6, 63), -.95, 8.4, 2.5, 3, True); grow((53.4, 63), .95, 8.4, 2.5, 3, True); grow((50, 63), .06, 8, 2.4, 3, True)
    for (x, y), a, _ in leaves[:n]:
        for d in (-.75, 0, .75):
            q = a + d; t = (x + 3.5 * math.sin(q), y - 3.5 * math.cos(q)); wood.extend(pen([(x, y), t], 0, 1.7, 0))
    P.solid(wood); return seal(P, 6)


def magic_shadow():   # an eclipse and a dagger
    P = Plate((138, 122, 160)); rng = np.random.default_rng(9)
    P.solid([p for i in range(90) for p in pen([at(26.4, i * 4), at(26.4 + (7.6 if i % 5 == 0 else rng.uniform(2, 5)), i * 4)], .9, 0)])
    m = mask([disc(25)]); P.grave(m, np.clip(.98 - np.hypot(XX - 38, YY - 38) / 30, 0, 1), ang=45, pitch=1.6, lo=.12, hi=.62, edge=1.1)
    blade = [(50, 85), (46.4, 78), (46, 41), (54, 41), (53.6, 78)]; P.cut(pen("M 50 88 L 50 12", 11) + pen("M 37 38.6 L 63 38.6", 7) + [disc(5.6, (50, 17.6))])
    P.solid([[(50, 85), (46.4, 78), (46, 41), (49.6, 41), (49.6, 85)]], BONE); P.grave(mask([(50.2, 85), (53.6, 78), (54, 41), (50.2, 41)]), .4, ang=40, pitch=1.4, colour=BONE)
    P.solid(pen("M 38.4 40.4 C 43 37.4 57 37.4 61.6 40.4", 0, 3.4, 3.4, 0) + [disc(3.4, (50, 17.6))], BRASS); P.grave(mask(pen("M 50 21 L 50 37.6", 3.6, 4.2, 3.6)), .55, ang=24, pitch=1.9, colour=BRASS, edge=.5); P.cut([disc(1.2, (50, 17.6))])
    return seal(P, 7)


def magic_temper():   # a hot blade on the anvil under the hammer
    P = Plate((190, 112, 62)); hit = (45, 52)
    anvil = "M 21 59 L 72 59 L 72 64 C 66 65.4 61.6 67 60.6 70.6 C 60.4 73.4 62.6 75 66 76 L 66 80.4 L 36 80.4 L 36 76 C 39.6 75 41.6 73.4 41.4 70.6 C 40.6 66.4 31 66 21 59 Z"
    m = mask(anvil); t, f = relief(m, 3.4, light=(-.35, -.8, .4)); P.grave(m, t, f, ang=4, pitch=1.6, curve=.2, lo=.3, hi=.86, colour=ASH, edge=.8); P.cut(pen("M 26 61.6 L 72 61.6", .6))
    P.solid([[(22, 54), (74, 54), (80, 55.8), (22, 55.8)]]); P.grave([[(22, 56.2), (80, 56.2), (74, 58), (22, 58)]], .5, ang=60, pitch=1.4, edge=.4)
    S = lambda q: turn(q, -17, (45, 40))
    P.grave(S([[(51, 33.2), (75, 34), (75, 38), (51, 38.2)]]), .5, ang=62, pitch=1.7, colour=BRASS, edge=.55); P.cut(S([[(36.6, 21.6), (53.4, 21.6), (53.4, 51), (36.6, 51)]]))
    m = mask(S([[(39.4, 23), (50.6, 23), (52, 25), (52, 47.4), (50.6, 49.4), (39.4, 49.4), (38, 47.4), (38, 25)]])); t, f = relief(m, 4, light=(-.75, -.4, .45)); P.grave(m, t, f, ang=74, pitch=1.6, lo=.24, hi=.8, colour=ASH, edge=.7); P.cut(S(pen("M 37 28.4 L 53 28.4", .7) + pen("M 37 44 L 53 44", .7)))
    P.solid([p for i, (r, a) in enumerate(((9, -72), (15, -58), (21, -74), (14, -84), (23, -50), (10, 70), (16, 56), (22, 72), (28, 60), (15, 84), (29, 80))) for p in pen([at(r + 3, a, hit), at(r + 7.6, a, hit)], 0, 1.4, 0)])   # sparks
    return seal(P, 8)


def magic_mind():   # an eye wide open
    P = Plate((172, 116, 142)); eye = mask(both("M 50 34.6 C 63 34.6 74 42.6 80 51 C 73 60 62 66.4 50 66.4 Z")); c = (50, 49.6)
    P.solid([p for i in range(-10, 11) for p in pen([at(25.6 - (abs(i) % 2), i * 7.4, (50, 53)), at(35 + (3.6 if i % 2 == 0 else 0) - abs(i) * .25, i * 7.4, (50, 53))], 1.2 if i % 2 == 0 else .7, 0)])
    P.solid([p for i in range(-6, 7) for p in pen([at(19 - abs(i) * .1, 180 + i * 9, (50, 51)), at(24 + (6 if i % 2 == 0 else 2), 180 + i * 9, (50, 51))], 1., 0)])
    P.solid(pen("M 20 51 C 27 41 38 34.6 50 34.6 C 62 34.6 73 41 80 51", 0, 2.6, 3.4, 2.6, 0) + pen("M 20 51 C 28 60.4 38 66.4 50 66.4 C 62 66.4 72 60.4 80 51", 0, 1.4, 1.8, 1.4, 0) + pen("M 25 41 C 32 33.6 41 30.2 50 30.2 C 59 30.2 68 33.6 75 41", 0, 1.2, 1.4, 1.2, 0))
    P.solid([[(x, y) for x, y in p] for p in ring(13.6, 1.2, c)] + [p for i in range(40) for p in pen([at(13.4, i * 9, c), at(7.8 if i % 2 else 9.8, i * 9, c)], .95, 0)] + [disc(5.6, c)]); P.cut([disc(1.7, (47.4, 47))])
    lid = mask([[(0, 0), (100, 0), (100, 34)] + [(80, 51)] + _bez((80, 51), (73, 41), (62, 34.6), (50, 34.6)) + _bez((50, 34.6), (38, 34.6), (27, 41), (20, 51)) + [(0, 34)]]); P.a = np.where((mask([disc(14.4, c)]) > .5) & (eye < .5) & (lid < .5), 0, P.a)
    P.solid([p for x0, y0, x1, y1 in ((27, 50, 33, 48), (28, 52.4, 34, 51.8), (73, 50, 67, 48), (72, 52.4, 66, 51.8)) for p in pen([(x0, y0), (x1, y1)], 0, .8, 0)])
    return seal(P, 9)


def magic_blood():   # a drop in a wreath of thorns
    P = Plate((172, 42, 36)); vine = lambda ph: [at(26.4 + 1.7 * math.sin(math.radians(i * 3 * 9) + ph), i * 3) for i in range(121)]
    for ph in (0, math.pi): P.cut(pen(vine(ph), 2.6)); P.solid(pen(vine(ph), 1.3), (120, 104, 84))
    P.solid([p for i in range(18) for p in pen([at(26.4, i * 20 + 6), at(33.6 if i % 2 else 20.6, i * 20 + (14 if i % 2 else 13))], 1.8, 0)], (120, 104, 84))
    d = both("M 50 21 C 53 35 65.4 45 65.4 58.4 C 65.4 68 58.6 74.6 50 74.6 Z"); P.cut(pen(d[0][:-1] + d[1][:-1][::-1] + d[0][:2], 3.4)).cut(d); m = mask(d); t, f = relief(m, 15, light=(-.6, -.35, .5)); P.grave(m, t ** 1.4, f, ang=-14, pitch=1.7, curve=.32, lo=.16, hi=.8, edge=.8)
    P.cut(pen("M 41 57 C 41 63 43.6 67 47 69", 0, 1.7, 0))
    return seal(P, 10)


EMBLEMS = [house_lion, goblin, goblin_mage, spark, orvent, abyss, worg,
           magic_fire, magic_ice, magic_lightning, magic_earth, magic_air, magic_ward, magic_life, magic_shadow, magic_temper, magic_mind, magic_blood]
NAMES = [f.__name__ for f in EMBLEMS]   # in the order they are offered


# ---------------------------------------------------------------- the digits: thick strokes with round ends
DIGITS = {
    "0": ["M 50 14 C 30 14 26 34 26 50 C 26 66 30 86 50 86 C 70 86 74 66 74 50 C 74 34 70 14 50 14 Z"],
    "1": ["M 36 26 L 54 14 L 54 86", "M 38 86 L 70 86"],
    "2": ["M 28 30 C 30 18 40 14 50 14 C 62 14 72 22 72 34 C 72 50 52 62 28 86 L 74 86"],
    "3": ["M 28 22 C 34 16 42 14 50 14 C 62 14 70 22 70 32 C 70 42 62 48 48 48 C 64 48 74 56 74 68 C 74 80 64 86 50 86 C 40 86 32 83 26 76"],
    "4": ["M 62 86 L 62 14 L 24 66 L 78 66"],
    "5": ["M 70 14 L 34 14 L 30 46 C 36 42 44 40 50 40 C 64 40 74 50 74 63 C 74 78 63 86 50 86 C 40 86 32 83 26 77"],
    "6": ["M 68 18 C 62 15 56 14 50 14 C 34 14 26 32 26 54 C 26 74 34 86 50 86 C 64 86 74 76 74 63 C 74 50 64 42 51 42 C 40 42 31 48 27 58"],
    "7": ["M 26 14 L 74 14 L 42 86"],
    "8": ["M 50 48 C 38 48 30 40 30 31 C 30 21 38 14 50 14 C 62 14 70 21 70 31 C 70 40 62 48 50 48 C 36 48 26 56 26 67 C 26 79 36 86 50 86 C 64 86 74 79 74 67 C 74 56 64 48 50 48 Z"],
    "9": ["M 32 82 C 38 85 44 86 50 86 C 66 86 74 68 74 46 C 74 26 66 14 50 14 C 36 14 26 24 26 37 C 26 50 36 58 49 58 C 60 58 69 52 73 42"],
}


def digit(lines, width=12):
    im = Image.new("L", (BIG, BIG), 0)
    dr = ImageDraw.Draw(im)
    for d in lines:
        for p in polys(d):
            q = [(x * K, y * K) for x, y in p]
            dr.line(q, fill=255, width=int(width * K), joint="curve")
            r = width * K / 2
            for x, y in q:   # a round pen at every point: no notches where the line turns
                dr.ellipse((x - r, y - r, x + r, y + r), fill=255)
    out = Image.new("RGBA", (SIZE, SIZE), (255, 255, 255, 0))
    out.putalpha(im.resize((SIZE, SIZE), Image.LANCZOS))
    return out


def main(out, only=None):
    (out / "cut").mkdir(parents=True, exist_ok=True)

    def emblem(i, f):
        for im, to in zip(f().image(i), (out / "cut" / "_", out / "_")[::-1]): im.save(to.with_name(f"{f.__name__}.png"))
    jobs = [(f.__name__, lambda f=f, i=i: emblem(i, f)) for i, f in enumerate(EMBLEMS)] + [(f"digit_{d}", lambda d=d, l=l: digit(l).save(out / f"digit_{d}.png")) for d, l in DIGITS.items()]
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda j: j[1](), [j for j in jobs if not only or j[0] in only]))


def sheet(folder, to, side=300, cols=6):
    """All the emblems as drawn, on light steel and on dark; under them the engravings in gold paint."""
    rows = math.ceil(len(NAMES) / cols); W = Image.new("RGB", (cols * side, 2 * rows * side), (74, 78, 84))
    for i in range(len(NAMES)): W.paste((168, 170, 172) if (i + i // cols) % 2 else (52, 54, 58), (i % cols * side, i // cols * side, (i % cols + 1) * side, (i // cols + 1) * side))
    for i, n in enumerate(NAMES):
        im = Image.open(folder / f"{n}.png").resize((side - 24, side - 24), Image.LANCZOS); p = (i % cols * side + 12, i // cols * side + 12)
        W.paste(im, p, im); W.paste((201, 162, 39), (p[0], p[1] + rows * side, p[0] + side - 24, p[1] + rows * side + side - 24), Image.open(folder / "cut" / f"{n}.png").resize((side - 24, side - 24), Image.LANCZOS).getchannel("A"))
    W.save(to)


if __name__ == "__main__":
    to = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent
    main(to, sys.argv[3:])
    if len(sys.argv) > 2: sheet(to, sys.argv[2])
