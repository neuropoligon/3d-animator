"""Runs INSIDE Blender (from blender_helmet_gen.py): five more helmets in the frame and with the materials of the
vendored HelmetVariants generator (metres, the front -Y, the eye slits at about z .041, the brow at brow_z, the shell
ending at neck_z), so blender_helmet_gen fits them to the head as it does those:

    nasal_helm   a Norman helm: a conical skull a little forward, a brow band and a nasal down over the nose
    spangenhelm  a framed helm: a rounded cone of four plates under four bands from the apex, a brow band, a nasal and
                 cheek plates on the sides
    great_helm   a great helm (a «pot»): flat-topped, round down to the neck, two eye slits over a cross of bands
                 and breaths on the right
    morion       a morion: a dome under a high comb from front to back, its brim swept up before and behind
    close_helm   a close helmet: the armet's skull, cheeks and visor under a comb
    knight_helm  the close helmet of a knight's harness (the user's picture): built to the measured chin and neck

Each is made of shells of rows (ring by ring from the apex down), openings cut as the generator's are (cells left out),
solidified with a rolled border (helmet_geometry.surface). Our own constructions, on the generator's shared pieces.
"""
import math

import bpy
from mathutils import Matrix, Vector

from helmet_geometry import surface, sector, skull
from helmet_fittings import rivet, lining_rivets, chinstrap
from kettle_hat_details import make_materials, tube
from generate_kettle_hat import prepare_meshes

STYLES = {
    "nasal_helm": {"height": 0.150, "peak_sweep": 0.022, "neck_z": 0.050, "crest": 0.0},   # (ending over the eyes)
    "spangenhelm": {"height": 0.135, "peak_sweep": 0.010, "neck_z": 0.050, "crest": 0.0},
    "great_helm": {"height": 0.090, "peak_sweep": 0.0, "neck_z": -0.115, "crest": 0.0},
    "morion": {"height": 0.110, "peak_sweep": 0.0, "neck_z": 0.030, "crest": 0.0},
    "close_helm": {"height": 0.109, "peak_sweep": 0.002, "neck_z": -0.075, "visor_projection": 0.039, "crest": 0.002},
    "knight_helm": {"height": 0.112, "peak_sweep": 0.0, "neck_z": -0.095, "crest": 0.0},
}
# built to the head's own chin and neck (blender_helmet_gen.neck_table): not drawn up to the chin afterwards
FITTED = ("knight_helm",)
# a pointed helm rises so much over the head (its apex): its sides, going in to the point, would cut into the skull's
# dome (a coif's under it more so) at the head's own height
RISE = {"nasal_helm": 1.3, "spangenhelm": 1.15}


def shell(p, name, mat, coll, rows, exclude=lambda a, z: False, extra=None, thickness=None, trim=.0008):
    """A shell from its apex down: rows [(k, z)] - k the ring's size against the head's ellipse (rx, ry), z its height;
    extra(a, z) -> (dx, dy) moves a ring's point (a peak forward, a brim swept); the cells exclude(a, z) left open."""
    n = p["segments"]
    top = rows[0]
    verts = [(0, p["peak_sweep"], top[1])]
    for k, z in rows[1:]:
        for j in range(n):
            a = math.tau * j / n
            x, y = p["rx"] * k * math.sin(a), -p["ry"] * k * math.cos(a)
            if extra:
                dx, dy = extra(a, z)
                x, y = x + dx, y + dy
            verts.append((x, y, z))
    faces = [(0, 1 + j, 1 + (j + 1) % n) for j in range(n)] if not exclude(0, top[1]) else []
    for r in range(len(rows) - 2):
        a0, b0 = 1 + r * n, 1 + (r + 1) * n
        for j in range(n):
            ids = (a0 + j, b0 + j, b0 + (j + 1) % n, a0 + (j + 1) % n)
            z = sum(verts[i][2] for i in ids) / 4
            if not exclude(math.tau * (j + .5) / n, z):
                faces.append(ids)
    return surface(name, verts, faces, mat, coll, thickness or p["thickness"], trim)


def band(p, name, mat, coll, a0, a1, z0, z1, out=1.02, thickness=.0025):
    """A strip round the shell between the angles a0..a1 (from the front), the heights z0 (top) .. z1."""
    return sector(name, p, a0, a1, z0, z1, mat, coll, radius_scale=out, thickness=thickness, flare=0)


def rivets_round(p, mats, coll, z, n, out=1.03, skip=None):
    for i in range(n):
        a = math.tau * (i + .5) / n
        if skip and skip(a):
            continue
        nrm = Vector((math.sin(a), -math.cos(a), 0)).normalized()
        rivet(f"Band_Rivet_{i:02}", Vector((p["rx"] * out * math.sin(a), -p["ry"] * out * math.cos(a), z)), nrm, .0022, mats["steel"], coll)


def cone_rows(p, z_bot, sharp=1.0, steps=26, ogive=0.0):
    """A cone's rows from its apex (brow_z + height) down to z_bot: straight sides (sharp 1) to a dome (sharp 0); an
    ogive (ogive: its power, under 1) pointed at the top with sides swelling out (round a dome under them)."""
    zt, zb = p["brow_z"] + p["height"], p["brow_z"]
    rows = []
    for i in range(steps + 1):
        v = i / steps   # 0 the apex .. 1 the brow: a cone's straight line, a dome's quarter circle
        k = v * sharp + math.sin(v * math.pi / 2) * (1 - sharp)
        z = zb + (zt - zb) * ((1 - v) * sharp + math.cos(v * math.pi / 2) * (1 - sharp))
        if ogive:
            k, z = math.sin(v * math.pi / 2) ** ogive, zt + (zb - zt) * v
        rows.append((max(k, 1e-4) if i else 0, z))
    for z in (p["brow_z"] - .012, p["brow_z"] - .025, 0.045, 0.035, 0.028, 0.022, 0.012, 0.0, -0.02, -0.04, -0.06, -0.08, -0.1, -0.115):
        if z < rows[-1][1] - 1e-6 and z >= z_bot - 1e-6:
            rows.append((1.0, z))
    return rows


def peak_forward(p):
    return lambda a, z: (0, p["peak_sweep"] * max(0, (z - p["brow_z"]) / max(p["height"], 1e-6)) ** 2)


def nasal(p, mats, coll, top, bottom, width=.010):
    pts = []
    for i in range(9):
        t = i / 8
        z = top + (bottom - top) * t
        pts.append((z, -p["ry"] * 1.03 - .004 * t))
    verts = []
    for z, y in pts:
        w = width * (1 - .25 * (z < 0.03))
        verts += [(-w, y, z), (w, y, z)]
    faces = [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(len(pts) - 1)]
    return surface("Nasal", verts, faces, mats["steel"], coll, .003, .0008)


# ---------------------------------------------------------------- the constructions
def nasal_helm(p, mats, coll):
    rows = cone_rows(p, p["neck_z"], ogive=.8)
    shell(p, "Nasal_Helm_Shell", mats["steel"], coll, rows, extra=peak_forward(p))
    shell(p, "Suspended_Liner", mats["liner"], coll, [(k * .95, z - .004) for k, z in rows], extra=peak_forward(p), thickness=.001, trim=0)
    band(p, "Brow_Band", mats["steel"], coll, -math.pi, math.pi, p["neck_z"] + .016, p["neck_z"], out=1.025)
    rivets_round(p, mats, coll, p["neck_z"] + .008, 16, out=1.05)
    nasal(p, mats, coll, p["neck_z"] + .016, -0.012)
    chinstrap(p, mats, coll, rise=0.04)


def spangenhelm(p, mats, coll):
    rows = cone_rows(p, p["neck_z"], ogive=.65)
    shell(p, "Spangen_Shell", mats["steel"], coll, rows, extra=peak_forward(p))
    shell(p, "Suspended_Liner", mats["liner"], coll, [(k * .95, z - .004) for k, z in rows], extra=peak_forward(p), thickness=.001, trim=0)
    zt = p["brow_z"] + p["height"]
    for i, a in enumerate((math.pi / 4, 3 * math.pi / 4, -3 * math.pi / 4, -math.pi / 4)):   # the frame's bands from the apex
        pts = []
        for r, (k, z) in enumerate(rows):
            if z < p["neck_z"] + .012:
                break
            pts.append(Vector((p["rx"] * k * 1.03 * math.sin(a), -p["ry"] * k * 1.03 * math.cos(a) + p["peak_sweep"] * max(0, (z - p["brow_z"]) / p["height"]) ** 2, z + .001)))
        tube(f"Spangen_Band_{i}", pts, .004, mats["steel"], coll, False)
        for q in pts[3::4]:
            rivet(f"Spangen_Rivet_{i}_{len(pts)}_{q.z:.3f}", q, Vector((math.sin(a), -math.cos(a), .4)), .0024, mats["steel"], coll)
    rivet("Apex_Boss", Vector((0, p["peak_sweep"], zt + .002)), Vector((0, 0, 1)), .009, mats["steel"], coll, .004)
    band(p, "Brow_Band", mats["steel"], coll, -math.pi, math.pi, p["neck_z"] + .018, p["neck_z"], out=1.03)
    rivets_round(p, mats, coll, p["neck_z"] + .009, 20, out=1.055)
    nasal(p, mats, coll, p["neck_z"] + .016, -0.008, width=.008)
    for side in (-1, 1):   # cheek plates, hung at the band
        a0, a1 = (0.75, 1.95) if side == 1 else (-1.95, -0.75)
        sector(f"Cheek_Plate_{side}", p, a0, a1, p["neck_z"] + .004, -0.07, mats["steel"], coll, radius_scale=1.0, thickness=.002, flare=-0.12)
    chinstrap(p, mats, coll, rise=0.03)


def great_helm(p, mats, coll):
    zt = p["brow_z"] + p["height"]
    # a low dome on top, the sides a little in towards it (a «sugarloaf»'s start), round and straight down to the neck
    rows = [(0, zt + .012)] + [(.9 * k, zt + .012 * (1 - k * k)) for k in (.2, .4, .6, .8, .92, .98)] + [(.91, zt - .006)]
    zs = [zt - .02] + [z for z in (0.12, 0.10, 0.085, 0.07, 0.060, 0.052, 0.046, 0.040, 0.034, 0.025, 0.012, 0.0, -0.02, -0.04, -0.06, -0.08, -0.1) if z < zt - .02] + [p["neck_z"]]
    taper = lambda z: .92 + .08 * max(0, min(1, (zt - z) / max(zt - p["brow_z"], 1e-6)))
    rows += [(taper(z) + .04 * max(0, (0.0 - z) / .1), z) for z in zs]   # (and a little wider going down)
    def opening(a, z):   # two eye slits either side of the front bar, breaths on the right below
        x = p["rx"] * math.sin(a)
        if math.cos(a) > .45 and 0.034 < z < 0.046 and .008 < abs(x) < .072:
            return True
        return math.cos(a) > .2 and x > .012 and -0.04 < z < 0.0 and (int((z + 0.04) / 0.01) % 2 == 0) and (int(x / 0.01) % 2 == 0)
    shell(p, "Great_Helm_Shell", mats["steel"], coll, rows, opening)
    shell(p, "Suspended_Liner", mats["liner"], coll, [(k * .95, z - .004) for k, z in rows], opening, thickness=.001, trim=0)
    # the cross: a band over the front from the top down past the mouth, one across under the slits
    band(p, "Cross_Upright", mats["steel"], coll, -.09, .09, zt - .01, -0.06, out=1.03, thickness=.003)
    band(p, "Cross_Bar", mats["steel"], coll, -1.1, 1.1, 0.034, 0.024, out=1.035, thickness=.003)
    band(p, "Brow_Band", mats["steel"], coll, -math.pi, math.pi, 0.058, 0.048, out=1.02, thickness=.002)
    rivets_round(p, mats, coll, 0.053, 22, out=1.04, skip=lambda a: math.cos(a) > .5)


def morion(p, mats, coll):
    rows = cone_rows(p, p["brow_z"] - .008, sharp=.0)
    shell(p, "Morion_Skull", mats["steel"], coll, rows)
    shell(p, "Suspended_Liner", mats["liner"], coll, [(k * .95, z - .004) for k, z in rows], thickness=.001, trim=0)
    zb = p["brow_z"] - .008
    brim = []   # its brim: out and swept up before and behind (a boat)
    for i in range(7):
        t = i / 6
        brim.append((1.0 + .45 * t, zb - .006 * t))
    n = p["segments"]
    verts, faces = [], []
    for r, (k, _) in enumerate(brim):
        t = r / (len(brim) - 1)
        for j in range(n):
            a = math.tau * j / n
            up = .055 * t ** 1.5 * abs(math.cos(a)) ** 3   # up before and behind
            verts.append((p["rx"] * k * math.sin(a), -p["ry"] * (k + .25 * t * abs(math.cos(a)) ** 2) * math.cos(a), zb - .006 * t + up))
    for r in range(len(brim) - 1):
        for j in range(n):
            faces.append((r * n + j, r * n + (j + 1) % n, (r + 1) * n + (j + 1) % n, (r + 1) * n + j))
    surface("Morion_Brim", verts, faces, mats["steel"], coll, p["thickness"], .0012)
    # the comb: a thin plate along the middle from the front to the back over the skull
    zt = p["brow_z"] + p["height"]
    cv, cf = [], []
    m = 24
    for i in range(m + 1):
        t = i / m
        y = -p["ry"] * .98 * math.cos(math.pi * t)
        k = math.sqrt(max(0.0, 1 - (y / p["ry"]) ** 2))
        z0 = p["brow_z"] + (zt - p["brow_z"]) * k   # (on the dome's line along the middle)
        cv += [(0, y, z0 - .004), (0, y, z0 + .055 * math.sin(math.pi * t) ** .8)]
    for i in range(m):
        cf.append((2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1))
    surface("Morion_Comb", cv, cf, mats["steel"], coll, .003, .001)
    rivets_round(p, mats, coll, zb + .008, 14, out=1.02)
    chinstrap(p, mats, coll, rise=0.05)


def close_helm(p, mats, coll):
    import armet
    armet.build(p, mats, coll)
    # a comb over the skull from the brow to the nape
    zt = p["brow_z"] + p["height"]
    cv, cf, m = [], [], 24
    for i in range(m + 1):
        t = i / m
        y = -p["ry"] * .95 * math.cos(math.pi * t)
        k = math.sqrt(max(0.0, 1 - (y / p["ry"]) ** 2))
        z0 = p["brow_z"] + (zt - p["brow_z"]) * k   # (the skull's dome along its middle)
        cv += [(0, y, z0 - .004), (0, y, z0 + .022 * math.sin(math.pi * t) ** .7)]
    for i in range(m):
        cf.append((2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1))
    surface("Close_Comb", cv, cf, mats["steel"], coll, .003, .001)


def _step(a, b, x):
    t = max(0.0, min(1.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


def knight_helm(p, mats, coll):
    """The close helmet of a knight's harness, after the user's picture: a round skull with a low roll along its middle,
    a visor from the temples whose brow comes to a point over the forehead, one long eye slit between two raised lips,
    upright breaths under a row of holes; a smooth bevor under it that closes in below the chin round the neck and goes
    down inside a gorget's collar. Built to the head as it is measured (p["chin"], p["neck"]:
    blender_helmet_gen.neck_table), nothing of it drawn up afterwards."""
    rx, ry, zb, h = p["rx"], p["ry"], p["brow_z"], p["height"]
    steel, EYE = mats["steel"], .041
    top, low = zb + h - EYE, max(.05, EYE - p["chin"] + .010)   # from the eyes up to the apex, down to under the chin
    neck = p["neck"]
    AV = 1.62                                                   # the visor's side edges, radians from the front

    def ell(a, z):   # the head's ellipse at a height, a dome over the brow, a little in at the jaw
        k = math.sqrt(max(0.0, 1 - ((z - zb) / h) ** 2)) if z > zb else 1 - .07 * _step(0, 1, (EYE - z) / low)
        return Vector((rx * k * math.sin(a), -ry * k * math.cos(a), z))

    def outward(a, z):
        return Vector((math.sin(a) / rx, -math.cos(a) / ry, max(0.0, (z - zb) / h) / h)).normalized()

    n_ = len(neck["end"])

    def rim(row, a):   # a ring of the neck's table at an angle
        u = (a % math.tau) / math.tau * n_
        k = int(u) % n_
        return Vector(row[k]).lerp(Vector(row[(k + 1) % n_]), u - int(u))

    def jaw(a):   # where the wall ends and the jaw's round begins
        return max(EYE - .55 * low, rim(neck["end"], a).z + .16 * low)

    def bowl(a, t, out=0.0):   # under the jaw line: a quarter round in from the wall to the neck; straight down where the wall comes on the skin
        u = (a % math.tau) / math.tau * n_
        met = neck["met"][int(u) % n_] * (1 - (u - int(u))) + neck["met"][(int(u) + 1) % n_] * (u - int(u))
        zj, end = jaw(a), rim(neck["end"], a)
        e, w = ell(a, zj), 1 - math.cos(t * math.pi / 2)
        lo = ell(a, end.z)
        n = Vector((end.x, end.y, 0)).lerp(Vector((lo.x, lo.y, 0)) * 1.015, met)
        q = Vector((e.x, e.y, 0)).lerp(n, w)
        q.z = zj + (end.z - zj) * math.sin(t * math.pi / 2)
        down = math.sin(t * math.pi / 2) * (1 - met)
        return q + (Vector((math.sin(a), -math.cos(a), 0)) * math.sqrt(1 - down * down) + Vector((0, 0, -down))) * out

    # --- the skull, all round down to the neck; open where the visor and the bevor are
    fine = [0, .012, .03, .05, .075, .11]
    ring = sorted({round(x, 5) for f in fine for x in (f, -f % math.tau, math.pi - f, math.pi + f)} |
                  {round(math.tau * i / 56, 5) for i in range(56) if min(abs(math.tau * i / 56 - m) for m in (0, math.pi, math.tau)) > .14})
    n = len(ring)
    levels = [("cap", i / 18) for i in range(1, 19)] + [("wall", i / 6) for i in range(1, 7)] + [("bowl", i / 7) for i in range(1, 8)]
    roll = lambda x, z: .0085 * math.exp(-(x / .0058) ** 2) * _step(-.03, .06, z)   # noqa: E731  (the roll along its middle)
    apex = Vector((0, 0, zb + h + roll(0, zb + h)))
    verts, zs = [tuple(apex)], []
    for kind, v in levels:
        for a in ring:
            if kind == "cap":
                z = zb + h * math.cos(v * math.pi / 2)
                q = ell(a, z) if v < 1 else ell(a, zb)
                q = q + outward(a, z) * roll(q.x, z)
            elif kind == "wall":
                z = zb + (jaw(a) - zb) * v
                q = ell(a, z)
                q = q + outward(a, z) * roll(q.x, z) * (1 if math.cos(a) < 0 else 0)
            else:
                q = bowl(a, v)
            verts.append(tuple(q))
    faces = [(0, 1 + j, 1 + (j + 1) % n) for j in range(n)]
    for r in range(len(levels) - 1):
        for j in range(n):
            a = (ring[j] + (ring[(j + 1) % n] or math.tau)) / 2
            a = a - math.tau if a > math.pi else a
            if abs(a) < 1.25 and levels[r + 1][0] != "cap":
                continue
            i0, i1 = 1 + r * n, 1 + (r + 1) * n
            faces.append((i0 + j, i1 + j, i1 + (j + 1) % n, i0 + (j + 1) % n))
    surface("Knight_Skull", verts, faces, steel, coll, p["thickness"], 0)

    # --- the visor: rows on lines of its own (its pointed brow, the slit's lips, the holes, the breaths, its lower edge)
    slits, sw, AS = [.17 + .125 * i for i in range(6)], .0145, .80
    half = sorted({0, .06, .115, *(x for s_ in slits for x in (s_ - sw, s_ + sw)), *(s_ + .0625 for s_ in slits), AS + .06, .95, 1.08, 1.2, 1.32, 1.44, 1.54, AV})
    cols = [-x for x in reversed(half) if x] + list(half)
    f_top = lambda u: EYE + top * (.20 + .44 * (1 - u) ** 1.7)                       # noqa: E731
    line = lambda c, side: (lambda u: EYE - low * (c + (side - c) * u ** 1.3))         # noqa: E731
    f_h0, f_h1, f_b0, f_b1, f_bot = line(.185, .15), line(.222, .185), line(.29, .25), line(.53, .43), line(.72, .50)
    g = .0052
    rows = []   # (a height by the way round, the cell row under it: '' whole, 'slit', 'hole', 'breath')
    for i in range(9):
        rows.append((lambda u, i=i: f_top(u) + (EYE + g + .008 - f_top(u)) * (i / 8), ""))
    rows += [(lambda u: EYE + g + .0045, ""), (lambda u: EYE + g + .0022, ""), (lambda u: EYE + g, "slit"), (lambda u: EYE - g, ""),
             (lambda u: EYE - g - .0024, ""), (lambda u: EYE - g - .0050, ""), (lambda u: EYE - g - .0072, ""), (f_h0, "hole"), (f_h1, ""), (f_b0, "breath"),
             (lambda u: f_b0(u) + (f_b1(u) - f_b0(u)) / 3, "breath"), (lambda u: f_b0(u) + (f_b1(u) - f_b0(u)) * 2 / 3, "breath"), (f_b1, "")]
    for i in range(1, 4):
        rows.append((lambda u, i=i: f_b1(u) + (f_bot(u) - f_b1(u)) * i / 3, ""))

    def prow(z):   # how far it stands forward of the skull's round, a blunt keel along its middle
        d = (EYE - z) / low
        return .004 + .008 * _step(-.6, 0, d) + .006 * _step(.02, .16, d) + .004 * _step(.15, .4, d) - .007 * _step(.5, .8, d)

    def vis(a, z, out=0.0):
        d = (EYE - z) / low
        zc = max(z, EYE - .55 * low)
        q = ell(a, zc)
        q.z = z
        n_ = outward(a, z)
        keel = max(0.0, 1 - math.sqrt(a * a + .0016) / 1.35) ** 1.5
        lip = math.exp(-((abs(z - EYE) - g - .0024) / .0021) ** 2) * (1 - _step(AS, AS + .10, abs(a)))
        q += n_ * (.0050 + out + .0030 * lip + .0012 * _step(.0, .03, d))
        q.y -= prow(z) * keel * 1.25
        if z < EYE - .55 * low:   # (its lower edge in with the jaw)
            q += Vector((-math.sin(a), math.cos(a), 0)) * .10 * (EYE - .55 * low - z)
        return q

    verts = [tuple(vis(a, f(abs(a) / AV))) for f, _ in rows for a in cols]
    m, faces = len(cols), []
    for r in range(len(rows) - 1):
        for j in range(m - 1):
            a = abs(cols[j] + cols[j + 1]) / 2
            kind = rows[r][1]
            thin = any(abs(a - s_) < sw * .5 for s_ in slits)
            if (kind == "slit" and a < AS) or (kind in ("hole", "breath") and thin):
                continue
            k0, k1 = r * m, (r + 1) * m
            faces.append((k0 + j, k1 + j, k1 + j + 1, k0 + j + 1))
    moving = [surface("Knight_Visor", verts, faces, steel, coll, p["thickness"], 0)]
    edge = [vis(a, rows[0][0](abs(a) / AV), .0006) for a in cols] + [vis(AV, f(1), .0006) for f, _ in rows[1:]] + \
           [vis(a, rows[-1][0](abs(a) / AV), .0006) for a in reversed(cols[:-1])] + [vis(-AV, f(1), .0006) for f, _ in reversed(rows[1:-1])]
    moving.append(tube("Knight_Visor_Edge", edge, .0013, steel, coll, True))
    # dark behind the holes and the breaths
    lc = [-1 + 2 * i / 16 for i in range(17)]
    verts = [tuple(vis(.98 * u, f_h0(.6 * abs(u)) + .004 + (f_b1(.6 * abs(u)) - .004 - f_h0(.6 * abs(u)) - .004) * v / 6, -.0062)) for v in range(7) for u in lc]
    faces = [(v * 17 + j, (v + 1) * 17 + j, (v + 1) * 17 + j + 1, v * 17 + j + 1) for v in range(6) for j in range(16)]
    moving.append(surface("Visor_Liner", verts, faces, mats["liner"], coll, .0008, 0))

    # --- the bevor: from behind the visor's lower part down and in under the chin
    AB, bc = 1.74, [-1 + 2 * i / 36 for i in range(37)]
    z0 = lambda a: max(EYE - .30 * low, jaw(a) + .01)   # noqa: E731
    br = [("wall", i / 3) for i in range(4)] + [("bowl", i / 9) for i in range(1, 10)]
    def bev(u, kind, v, out=.0026):
        a = AB * u
        if kind == "wall":
            z = z0(a) + (jaw(a) - z0(a)) * v
            q = ell(a, z) + outward(a, z) * out
            v = 0
        else:
            q = bowl(a, v, out)
        q.y -= .006 * max(0.0, 1 - abs(a) / 1.35) ** 1.6 * math.cos(v * math.pi / 2)   # (its chin a little forward)
        return q
    verts = [tuple(bev(u, k_, v)) for k_, v in br for u in bc]
    faces = [(r * 37 + j, (r + 1) * 37 + j, (r + 1) * 37 + j + 1, r * 37 + j + 1) for r in range(len(br) - 1) for j in range(36)]
    surface("Knight_Bevor", verts, faces, steel, coll, p["thickness"], 0)
    for side in (-1, 1):
        tube(f"Knight_Bevor_Edge_{side}", [bev(side, k_, v, .0030) for k_, v in br], .0011, steel, coll, False)

    # --- the collar: from the rim on down the neck, inside a gorget's
    k_ = 64
    rows_ = [[bowl(math.tau * j / k_, .97) for j in range(k_)]] + [[rim(d, math.tau * j / k_) for j in range(k_)] for d in neck["down"]]
    for j in range(k_):   # (straight down where the wall came on the skin)
        a = math.tau * j / k_
        m_ = rim([(x, 0, 0) for x in neck["met"]], a).x
        for d in rows_[1:]:
            e = ell(a, d[j].z)
            d[j] = d[j].lerp(Vector((e.x * 1.01, e.y * 1.01, d[j].z)), m_)
    verts = [tuple(q) for row in rows_ for q in row]
    faces = [(r * k_ + j, (r + 1) * k_ + j, (r + 1) * k_ + (j + 1) % k_, r * k_ + (j + 1) % k_) for r in range(len(rows_) - 1) for j in range(k_)]
    surface("Knight_Collar", verts, faces, steel, coll, .0015, 0)
    tube("Knight_Rim", [bowl(math.tau * j / k_, 1, .0012) for j in range(k_)], .0014, steel, coll, True)

    # --- its pivots at the temples, the catches at the jaw
    for side in (-1, 1):
        a = side * (AV - .15)
        for r_, d_, o_ in ((.0105, .0030, .0008), (.0052, .0052, .0020)):
            moving.append(rivet(f"Visor_Pivot_{side}_{r_}", vis(a, EYE + .15 * top, o_), outward(a, EYE), r_, steel, coll, d_))
        for i, c in enumerate((.30, .44)):
            q = side * (AV - .10)
            moving.append(rivet(f"Visor_Catch_{side}_{i}", vis(q, EYE - low * c, .0012), outward(q, EYE), .0040, steel, coll, .0042))
    for o in coll.objects:
        if o.type == "MESH":
            o.data.set_sharp_from_angle(angle=math.radians(46))
    ang = math.radians(p.get("visor_angle", 0))
    if ang:   # raised about its pivots
        c = vis(AV - .15, EYE + .15 * top)
        T = Matrix.Translation((0, c.y, c.z)) @ Matrix.Rotation(-ang, 4, "X") @ Matrix.Scale(1 + .05 * min(1, ang), 4) @ Matrix.Translation((0, -c.y, -c.z))
        bpy.context.view_layer.update()
        for o in moving:
            o.matrix_world = T @ o.matrix_world


BUILDERS = {"nasal_helm": nasal_helm, "spangenhelm": spangenhelm, "great_helm": great_helm, "morion": morion, "close_helm": close_helm,
            "knight_helm": knight_helm}


def build(kind, p, texture_dir):
    """As generate_helmet.build: (root, its meshes)."""
    coll = bpy.data.collections.new(f"{kind}_Model")
    bpy.context.scene.collection.children.link(coll)
    root = bpy.data.objects.new(kind, None)
    coll.objects.link(root)
    mats = make_materials(texture_dir)
    BUILDERS[kind](p, mats, coll)
    geometry = [o for o in coll.objects if o.type in {"MESH", "CURVE"}]
    prepare_meshes([o for o in geometry if o.name != "Aventail_Rings"])
    for obj in coll.objects:
        if obj != root and obj.parent is None:
            obj.parent = root
    bpy.context.view_layer.update()
    return root, [o for o in coll.objects if o.type == "MESH"]
