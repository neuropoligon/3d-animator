"""The clean body as a BARE model for the app's own build (skeleton by landmarks, the mouth cut, the eyes put in): one
shell like a generated model's - the template without its mouth bag and eye sockets; the eye openings closed with caps
laid on the generated model's painted eyes; the lips' contact zone (hm08's lips curl inwards and meet in an uneven
loop) replaced by a plain strip with a row of vertices EXACTLY on the line the app's mouth cutter will cut (that line is
the template's own lips' - the mouth zone keeps the template's shape, the generated model's slit is not copied; the
mouth's marks moved onto it are written to <out dir>/landmarks.json for the build):
blender_mouth_cut.py takes vertices on its line as the cut and splits along the edges between them, so the mouth
opens along that row and nothing is sliced.
Needs only the bare model and its markup (the joints and the face marks): no rigged twin.
Tried and dropped (2026-12-20): a cap of rings over the mouth (the cutter sliced it: a jagged lip edge); zipping the
template's own lip edges (19 vertices above, 7 below, a pocket at each corner: no pairs); the build's «face
retopology» (a smooth lip line, but its mask's rim tore off the head: holes on the nose bridge, flaps at the jaw).
    python clean_body_bare.py run <bare model.glb> <landmarks.json> <out dir> [name=<stem>] [feet=template] [ears=template]
        every step below in a row -> <out dir>/<name>.glb + <name>_landmarks.json (give both to the app's build as a
        new character; from a session run it through the heavy lane: it bakes in Blender, ~8 min)
    python clean_body_bare.py shell <bare model.glb> <landmarks.json> <out dir> [feet=template] [ears=template]
        the wrap by the markup -> wrap.npz, shell.npz, bake.obj, landmarks.json (the mouth's marks on the template's lips)
        (the feet and the ears are the MODEL's own by default: its skin below 0.8 of each shin, and the ear with a
        border of skin round it, cut out with their own texture and sewn to the template; feet=template /
        ears=template keep the template's)
    (bake: blender_clean_body.py bake <bare model.glb> <out dir>/bake.obj <out dir>/bake)
    python clean_body_bare.py soften <out dir>                            the mouth zone's texels left to the fill
    (maps: clean_body.py maps <out dir>/bake <out dir>/maps)
    python clean_body_bare.py glb <out dir> <out.glb>
The lips' colour: clean_body_lips.py. Bench and history: work/clean_body, docs/Solve problems/2026-12-19_clean-body-from-tripo.
Not for a dressed model (a skirt, a hairdo, heels): the template is a bare body, and nothing checks for that yet.
"""
import json
import os
import subprocess
import sys
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree
import body_morph as bm, clean_body as cb

RINGS = (.66, .33)


SPINE = 26          # vertices of the lip line between the mouth's ends
BAND = .0018        # half height of the lips' contact zone taken out, metres on the template (1.67 m tall)


def shell(t):
    """the template as one shell: quads with an inner vertex dropped; each eye closed by rings and a middle point; the
    lips' contact zone dropped and filled by two fans of triangles onto a row of new vertices (the lip line).
    -> dict(nv, polys [(vertex ids, uv ids)], UV, caps [(loop, rings ids, centre id)], lips {ends, up, lo, spine, uv})"""
    V = t.V
    xc, y0 = abs(V[t.L["mouth_corner_L"], 0]), float(V[t.L["mouth_corner_L"], 1]) + .0014
    slot = (np.abs(V[:, 0]) < xc + .001) & (np.abs(V[:, 1] - y0) < BAND) & (V[:, 2] > t.J["Head"][2] + .09)
    keep = ~(slot[t.Q].any(1) | (~t.outer[t.Q]).all(1))
    Q, QUV = t.Q[keep], t.QUV[keep]
    e = np.r_[Q[:, [0, 1]], Q[:, [1, 2]], Q[:, [2, 3]], Q[:, [3, 0]]]
    u, c = np.unique(np.sort(e, axis=1), axis=0, return_counts=True)
    directed = {(int(a), int(b)) for a, b in e}
    loops = sorted(cb.loops(u[c == 1]), key=lambda l: V[l].mean(0)[0])
    if len(loops) != 3:
        raise ValueError(f"{len(loops)} openings, three expected")
    mouth = loops.pop(1)
    polys = [(list(map(int, q)), list(map(int, uq))) for q, uq in zip(Q, QUV)]
    n = len(mouth)
    i0, i1 = int(np.argmin(V[mouth, 0])), int(np.argmax(V[mouth, 0]))
    walk = lambda a, b: [mouth[(a + k) % n] for k in range(0, (b - a) % n + 1)]
    ch1, ch2 = walk(i0, i1), walk(i1, i0)[::-1]
    up, lo = (ch1, ch2) if V[ch1, 1].mean() > V[ch2, 1].mean() else (ch2, ch1)      # both from the right end to the left, ends included
    lips = {"ends": (mouth[i0], mouth[i1]), "up": up, "lo": lo, "y0": y0}
    # free squares of the atlas for the caps
    from PIL import Image, ImageDraw
    N = 512
    im = Image.new("L", (N, N), 0)
    dr = ImageDraw.Draw(im)
    for uq in QUV:
        dr.polygon([tuple(x) for x in (t.UV[uq] * N)], fill=255, outline=255)
    used = np.asarray(im) > 0
    side = 40
    free = []
    for y in range(0, N - side, 8):
        for x in range(0, N - side, 8):
            if not used[y:y + side, x:x + side].any() and all(abs(x - fx) >= side or abs(y - fy) >= side for fx, fy in free):
                free.append((x, y))
    UV = [tuple(x) for x in t.UV]
    nv = len(t.V)
    caps = []
    for k, loop in enumerate(loops):
        n = len(loop)
        if (loop[0], loop[1]) in directed:          # (the cap's faces must wind against the shell's edge to face out)
            loop = loop[::-1]
        fx, fy = free[k]
        cx, cy, R = (fx + side / 2) / N, (fy + side / 2) / N, (side / 2 - 2) / N
        ang = np.arange(n) * 2 * np.pi / n
        if np.cross(t.V[loop[1]] - t.V[loop[0]], t.V[loop[2]] - t.V[loop[1]])[2] < 0:
            ang = -ang
        rows_v, rows_uv = [list(loop)], []
        for r in (1.0, *RINGS):
            rows_uv.append(list(range(len(UV), len(UV) + n)))
            UV += [(cx + R * r * np.cos(a), cy + R * r * np.sin(a)) for a in ang]
            if r < 1:
                rows_v.append(list(range(nv, nv + n))); nv += n
        centre, cuv = nv, len(UV)
        nv += 1; UV.append((cx, cy))
        for a in range(len(rows_v) - 1):
            for i in range(n):
                j = (i + 1) % n
                polys.append(([rows_v[a][i], rows_v[a][j], rows_v[a + 1][j], rows_v[a + 1][i]], [rows_uv[a][i], rows_uv[a][j], rows_uv[a + 1][j], rows_uv[a + 1][i]]))
        for i in range(n):
            j = (i + 1) % n
            polys.append(([rows_v[-1][i], rows_v[-1][j], centre], [rows_uv[-1][i], rows_uv[-1][j], cuv]))
        caps.append((list(loop), rows_v[1:], centre))
    # the lip strip: a row on the line, each lip's edge fanned onto it. Its UVs lie INSIDE each lip's own island, just
    # behind the edge (it shows the lip's own colour and relief there; baked on its own it took the dark of the
    # generated model's slit - a comb of dark strokes over the lip), so it is left out of the bake.
    spine = list(range(nv, nv + SPINE)); nv += SPINE
    xa, xb = V[lips["ends"][0], 0], V[lips["ends"][1], 0]
    own = {}                                           # an edge vertex -> (its UV id, the UV a little way into its island)
    for vs, us in polys:
        for k, v in enumerate(vs):
            if v not in own and (v in up or v in lo):
                own[v] = (us[k], np.array(UV[us[k]]) + .3 * (np.array(UV[us[(k + 2) % len(us)]]) - np.array(UV[us[k]])))
    row = [lips["ends"][0]] + spine + [lips["ends"][1]]
    row_x = np.linspace(xa, xb, SPINE + 2)
    strip = []
    for chain in (up, lo):
        cx_ = V[chain, 0]
        row_uv = []
        for x in row_x:
            row_uv.append(len(UV)); UV.append(tuple(own[chain[int(np.argmin(np.abs(cx_ - x)))]][1]))
        cuv = [own[v][0] for v in chain]
        tc = np.maximum.accumulate((cx_ - xa) / (xb - xa))
        tr = (row_x - xa) / (xb - xa)
        i = j = 0
        while i < len(chain) - 1 or j < len(row) - 1:          # march both: the triangle to whichever next point is nearer along the mouth
            step_chain = j == len(row) - 1 or (i < len(chain) - 1 and tc[i + 1] <= tr[j + 1])
            vs, us = ([chain[i], chain[i + 1], row[j]], [cuv[i], cuv[i + 1], row_uv[j]]) if step_chain else ([chain[i], row[j + 1], row[j]], [cuv[i], row_uv[j + 1], row_uv[j]])
            if step_chain:
                i += 1
            else:
                j += 1
            if len(set(vs)) == 3:
                strip.append(len(polys)); polys.append((vs, us))
    lips["strip"] = strip
    lips["spine"] = spine
    return {"nv": nv, "polys": polys, "UV": np.array(UV), "caps": caps, "lips": lips}


def lip_line(face):
    """the mouth cutter's own line, front view: height over x through the corners, the middle and the two mid-lip marks
    (blender_mouth_cut.lip_curve: a parabola for three points, Catmull-Rom sampled 24 a span for more)"""
    pts = sorted([np.array(face[k], float) for k in ("mouth_corner_R", "mouth_c", "mouth_corner_L", "mouth_mid_L", "mouth_mid_R") if face.get(k) is not None],
                 key=lambda q: q[0])
    if len(pts) <= 3:
        c = np.polyfit([q[0] for q in pts], [q[1] for q in pts], 2)
        return lambda x: np.polyval(c, x)
    ext = [pts[0] * 2 - pts[1]] + pts + [pts[-1] * 2 - pts[-2]]
    sx, sy = [], []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        for k in range(24):
            q_ = k / 24
            q = 0.5 * ((2 * p1) + (-p0 + p2) * q_ + (2 * p0 - 5 * p1 + 4 * p2 - p3) * q_ * q_ + (-p0 + 3 * p1 - 3 * p2 + p3) * q_ ** 3)
            sx.append(q[0]); sy.append(q[1])
    sx.append(pts[-1][0]); sy.append(pts[-1][1])
    o = np.argsort(sx)
    sx, sy = np.array(sx)[o], np.array(sy)[o]
    return lambda x: np.interp(x, sx, sy)


def own_mouth(t):
    """how much of the generated model's shape each template vertex takes: 1 everywhere, 0.1 in the mouth zone (the
    lips, the philtrum up to the nose's base, the hollow under the lower lip) - there the template keeps its own lips"""
    V = t.V
    xc, y0 = abs(V[t.L["mouth_corner_L"], 0]), float(V[t.L["mouth_corner_L"], 1]) + .0014
    r = np.sqrt((V[:, 0] / (xc * 1.3)) ** 2 + ((V[:, 1] - (y0 - .001)) / .016) ** 2)
    k = np.clip((r - .7) / .3, 0, 1)
    k = k * k * (3 - 2 * k)
    k[V[:, 2] < t.J["Head"][2] + .08] = 1
    return .1 + .9 * k


def own_shape(t):
    """own_mouth, and the toes too: the template keeps its own (a generated model's toes are grown together or
    shapeless at the tips; pulled onto them the template's came out as blocks)"""
    # (the toes were given their own shape too, 2026-12-20: no gain - hm08's toes are coarse blocks with flat nails
    #  whatever they lie on; they are registered again and rounded afterwards, see round_toes)
    return own_mouth(t)


def mouth_fit(t, tg, Vp):
    """the posed template's mouth widened (or narrowed) to the marked corners and moved onto them, before the
    registration: the mouth zone keeps the template's shape, so left alone it also kept the template's width - 13-20 %
    narrower than the two goblins' mouths. The move fades out over the cheeks and the chin, far past the zone itself
    (fading within the zone it folded the skin between the nose and the lips), and is not given to the nose above."""
    face = tg.marks.get("face") or {}
    if not all(k in face for k in ("mouth_corner_L", "mouth_corner_R")):
        return Vp
    V = t.V
    xc, y0 = abs(V[t.L["mouth_corner_L"], 0]), float(V[t.L["mouth_corner_L"], 1]) + .0014
    dy = V[:, 1] - y0
    r = np.sqrt((V[:, 0] / (2.0 * xc)) ** 2 + (dy / np.where(dy > 0, .022, .04)) ** 2)
    k = 1 - np.clip((r - .4) / .6, 0, 1)
    k = (k * k * (3 - 2 * k))
    k[V[:, 2] < t.J["Head"][2] + .05] = 0
    mR, mL = sorted((np.array(face["mouth_corner_R"], float), np.array(face["mouth_corner_L"], float)), key=lambda q: q[0])
    cR, cL = sorted((Vp[t.L["mouth_corner_R"]], Vp[t.L["mouth_corner_L"]]), key=lambda q: q[0])
    # (no more than a fifth: half as wide again - the first goblin - creased the cheeks and the jaw whatever the fade)
    wide = float(np.clip((mL[0] - mR[0]) / (cL[0] - cR[0]), .85, 1.2))
    new = Vp + (.5 * (mR + mL) - .5 * (cR + cL)) * [0, 1, 1]
    new[:, 0] = .5 * (mR[0] + mL[0]) + (Vp[:, 0] - .5 * (cR[0] + cL[0])) * wide
    print("mouth widened x", round(wide, 3), flush=True)
    return Vp + (new - Vp) * k[:, None]


def round_toes(t, V, tg, iters=6):
    """hm08's toes are a few coarse rings with a flat nail: registered, their tips stay blocks. The toes' skin is
    relaxed (each vertex towards its neighbours' middle) and laid back on the model, a few times: round tips that
    follow the model's toes."""
    toes = t.W[:, [t.wnames.index("LeftToeBase"), t.wnames.index("RightToeBase")]].sum(1) > .5
    sel = toes & t.outer
    E = t.E
    n = len(V)
    import scipy.sparse as sp
    A = sp.csr_matrix((np.ones(len(E) * 2), (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), shape=(n, n))
    deg = np.maximum(np.asarray(A.sum(1)).ravel(), 1)
    surf = bm.Surface(tg.V, tg.F)
    V = V.copy()
    for _ in range(iters):
        V[sel] = .5 * V[sel] + .5 * ((A @ V) / deg[:, None])[sel]
        q, d, tn = surf.closest(V[sel], k=8)
        nv = bm.vnormals(V, t.F)[0][sel]
        ok = (d < .006) & ((nv * tn).sum(1) > .3)
        P = V[sel]
        P[ok] = q[ok]
        V[sel] = P
    return V


def lips_place(sh, out, V, t, tg):
    """the lip line: through the template's OWN lips as they came out of the wrap (the mouth's corners and where the two
    lips' edges meet), its row of vertices put on it; the lips' edges kept off it. -> (places, the face marks the
    app's mouth cutter needs, moved onto that line)"""
    lips = sh["lips"]
    cR, cL = sorted((V[t.L["mouth_corner_R"]], V[t.L["mouth_corner_L"]]), key=lambda q: q[0])
    up, lo = (np.array(sorted(out[c], key=lambda q: q[0])) for c in (lips["up"], lips["lo"]))
    mid_y = lambda x: .5 * (np.interp(x, up[:, 0], up[:, 1]) + np.interp(x, lo[:, 0], lo[:, 1]))
    mid_z = lambda x: .5 * (np.interp(x, up[:, 0], up[:, 2]) + np.interp(x, lo[:, 0], lo[:, 2])) - .0004
    xm = .5 * (cR[0] + cL[0])
    ctrl = {"mouth_corner_R": cR, "mouth_corner_L": cL}
    for k, x in (("mouth_mid_R", .5 * (cR[0] + xm)), ("mouth_c", xm), ("mouth_mid_L", .5 * (cL[0] + xm))):
        ctrl[k] = np.array([x, mid_y(x), mid_z(x)])
    line = lip_line(ctrl)
    x0, x1, Wd = cR[0], cL[0], cL[0] - cR[0]
    a, b = out[lips["ends"][0]], out[lips["ends"][1]]
    x = np.linspace(a[0], b[0], SPINE + 2)[1:-1]
    y = line(np.clip(x, x0, x1))
    for end, lim in ((a, x0), (b, x1)):                # (past a corner: on to the opening's end)
        m = (x < lim) if end is a else (x > lim)
        if m.any():
            k = np.abs(x[m] - lim) / max(abs(end[0] - lim), 1e-9)
            y[m] = (1 - k) * line(lim) + k * end[1]
    out[lips["spine"]] = np.c_[x, y, mid_z(x)]
    gap = .02 * Wd                                      # (the cutter takes |height off the line| < 0.004 of the width as ON it)
    for chain, sgn in ((lips["up"], 1), (lips["lo"], -1)):
        for v in chain[1:-1]:
            if x0 < out[v, 0] < x1 and sgn * (out[v, 1] - line(out[v, 0])) < gap:
                out[v, 1] = line(out[v, 0]) + sgn * gap
    for k in ("mouth_corner_R", "mouth_corner_L"):      # (the corners' marks: on the strip's surface)
        ctrl[k] = np.array([ctrl[k][0], ctrl[k][1], mid_z(ctrl[k][0])])
    old = tg.marks["face"]
    marks = {k: [round(float(c), 5) for c in q] for k, q in ctrl.items()}
    shift = ctrl["mouth_c"] - np.array(old["mouth_c"], float)
    for k in ("lip_top", "lip_bot", "mouth_limit_top", "mouth_open_top", "mouth_open_bot", "teeth_front"):
        if isinstance(old.get(k), list):                # (what else the cutter reads round the mouth: carried with its middle)
            marks[k] = [round(float(c), 5) for c in np.array(old[k], float) + shift]
    return out, marks

def cap_places(t, sh, V, surf):
    """every vertex of the shell: the wrapped template's, the caps' own between their loop and its middle, laid on the model"""
    out = np.zeros((sh["nv"], 3))
    out[:len(V)] = V
    for loop, rings, centre in sh["caps"]:
        c = V[loop].mean(0)
        ids = [centre]
        out[centre] = c
        for r, row in zip(RINGS, rings):
            out[row] = c + r * (V[loop] - c)
            ids += row
        q, d, _ = surf.closest(out[ids], k=8)
        near = d < .012
        out[np.array(ids)[near]] = q[near]
    return out


EAR_BORDER = 3      # rows of the template's skin round the ear that are the model's too
ROWS = 4            # how many rows of the template next to a seam are laid out again
CUT = .8            # where a leg is cut for the model's own foot: this far down the shin, from the knee


def _even_cut(Fw, sel, ok, rounds=4):
    """a cut along triangle edges is a saw: a tooth (a chosen triangle with two edges on the cut) is given up, a notch
    (one not chosen with two edges on it) is taken - the template's edge laid on a saw turned its faces over"""
    idx = np.where(ok)[0]
    T = Fw[idx]
    e = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), axis=1)
    _, inv = np.unique(e[:, 0].astype(np.int64) * (int(Fw.max()) + 1) + e[:, 1], return_inverse=True)
    inv = inv.reshape(3, len(idx)).T                     # each triangle's three edges
    total = np.bincount(inv.ravel())
    sel = sel.copy()
    for _ in range(rounds):
        m = sel[idx]
        chosen = np.bincount(inv[m].ravel(), minlength=len(total))
        cut = (chosen == 1) & (total == 2)
        on = cut[inv].sum(1)
        sel[idx[m & (on >= 2)]] = False
        sel[idx[~m & (on >= 2)]] = True
    return sel


def _mates(A, B):
    """each point of the closed loop A -> its own point of the longer closed loop B (same way round), in order, the
    whole moving least (sum of squared moves; exact, by a table for every start). "The nearest, then the order
    mended" carried a whole run of vertices 15 mm along the loop past one stray nearest, and turned faces over.
    -> rising indices into B (they may run past its end: take them modulo its length)"""
    na, nb = len(A), len(B)
    D = ((A[:, None, :] - B[None, :, :]) ** 2).sum(2)
    best = None
    for s0 in range(nb):
        C = D[:, (s0 + np.arange(nb)) % nb]
        dp = np.full(nb, np.inf)
        dp[0] = C[0, 0]
        arg = np.zeros((na, nb), int)
        for i in range(1, na):
            pm = np.minimum.accumulate(dp)
            pa = np.where(dp == pm, np.arange(nb), 0)
            pa = np.maximum.accumulate(np.where(np.r_[True, pm[1:] < pm[:-1]], np.arange(nb), 0))        # where each running minimum sits
            nd = np.full(nb, np.inf)
            nd[1:] = pm[:-1] + C[i, 1:]
            arg[i, 1:] = pa[:-1]
            dp = nd
        j = int(np.argmin(dp))
        if best is None or dp[j] < best[0]:
            m = [j]
            for i in range(na - 1, 0, -1):
                m.append(int(arg[i, m[-1]]))
            best = (float(dp[j]), [s0 + k for k in m[::-1]])
    return best[1]


def _ears(pts):
    """a many-cornered face cut into triangles: ears clipped in its own plane, the best-shaped first"""
    k = len(pts)
    n = np.zeros(3)
    for i in range(k):                                   # (Newell's normal)
        n += np.cross(pts[i], pts[(i + 1) % k])
    n /= max(np.linalg.norm(n), 1e-12)
    u = np.cross(n, [1.0, 0, 0]) if abs(n[0]) < .9 else np.cross(n, [0, 1.0, 0])
    u /= np.linalg.norm(u)
    q = np.c_[pts @ u, pts @ np.cross(n, u)]
    ar = lambda a, b, c: float((q[b, 0] - q[a, 0]) * (q[c, 1] - q[a, 1]) - (q[b, 1] - q[a, 1]) * (q[c, 0] - q[a, 0]))
    idx, tris = list(range(k)), []
    while len(idx) > 3:
        best = None
        for ii in range(len(idx)):
            a, b, c = idx[ii - 1], idx[ii], idx[(ii + 1) % len(idx)]
            A = ar(a, b, c)
            if A <= 1e-14 or any(d not in (a, b, c) and ar(a, b, d) >= 0 and ar(b, c, d) >= 0 and ar(c, a, d) >= 0 for d in idx):
                continue
            score = A / max(((q[a] - q[b]) ** 2).sum(), ((q[b] - q[c]) ** 2).sum(), ((q[c] - q[a]) ** 2).sum(), 1e-18)
            if best is None or score > best[0]:
                best = (score, ii)
        if best is None:                                 # (it crosses itself: what is left as a fan)
            tris += [(idx[0], idx[j], idx[j + 1]) for j in range(1, len(idx) - 1)]
            return tris
        ii = best[1]
        tris.append((idx[ii - 1], idx[ii], idx[(ii + 1) % len(idx)]))
        idx.pop(ii)
    tris.append(tuple(idx))
    return tris


def _split(st, a, b, P, N):
    """points P (from a to b) put into the template's edge a-b: its one face there becomes a fan through them"""
    polys = st["polys"]
    k = next(k for k in st["vp"][a] if not st["drop"][k] and b in polys[k][0]
             and abs(polys[k][0].index(a) - polys[k][0].index(b)) in (1, len(polys[k][0]) - 1))
    vs, us = list(polys[k][0]), list(polys[k][1])
    n = len(vs)
    i0 = vs.index(a) if vs[(vs.index(a) + 1) % n] == b else vs.index(b)
    if vs[i0] == b:
        P, N = P[::-1], N[::-1]
    vs, us = vs[i0:] + vs[:i0], us[i0:] + us[:i0]          # [p0, p1, the rest]
    W = st["Vs"]
    along = np.r_[0, np.cumsum(np.linalg.norm(np.diff(np.r_[W[vs[0]][None], P, W[vs[1]][None]], axis=0), axis=1))]
    f = along[1:-1] / max(along[-1], 1e-12)
    v0 = len(W)
    st["Vs"] = np.r_[W, P]
    u0 = len(st["sUV"])
    # their place in the unwrap: where each lies on the face's own plane, carried over (also past the edge, onto the
    # unwrap of the dropped face next to it). Put on the straight edge in the unwrap, the triangles between them had
    # no area there: no texture, no relief - flat patches in front of the ear.
    def place(x, r):
        e1, e2 = W[vs[1]] - W[vs[0]], W[vs[r]] - W[vs[0]]
        ab = np.linalg.lstsq(np.c_[e1, e2], x - W[vs[0]], rcond=None)[0]
        return st["sUV"][us[0]] + ab[0] * (st["sUV"][us[1]] - st["sUV"][us[0]]) + ab[1] * (st["sUV"][us[r]] - st["sUV"][us[0]])
    for x, fr in zip(P, f):
        uv = place(x, n - 1) if n == 3 else place(x, 3) * (1 - fr) + place(x, 2) * fr
        on_edge = st["sUV"][us[0]] * (1 - fr) + st["sUV"][us[1]] * fr
        step = np.linalg.norm(st["sUV"][us[1]] - st["sUV"][us[0]])
        d = uv - on_edge                                 # (never farther off the edge than the edge is long)
        st["sUV"].append(on_edge + d * min(1.0, step / max(np.linalg.norm(d), 1e-12)))
    for j in range(len(P)):
        st["seam"][v0 + j] = N[j]
    st["relaxed"] |= set(range(v0, v0 + len(P)))
    av = [vs[0]] + list(range(v0, v0 + len(P))) + vs[1:]       # the face as a many-cornered one, cut into triangles by ears
    au = [us[0]] + list(range(u0, u0 + len(P))) + us[1:]       # (a fan from one corner turned over wherever the cut bends inward)
    new = [([av[i] for i in tri], [au[i] for i in tri]) for tri in _ears(st["Vs"][av])]
    st["drop"][k] = True
    for q in new:
        polys.append(q)
        for j, v in enumerate(q[0]):
            st["vp"].setdefault(v, []).append(len(polys) - 1)
            w = q[0][(j + 1) % 3]
            st["nbr"].setdefault(v, set()).add(w); st["nbr"].setdefault(w, set()).add(v)
    st["drop"] = np.r_[st["drop"], np.zeros(len(new), bool)]


def _graft(st, name, tmask, sel, c, ax):
    """one part of the model put in place of the template's: template faces with a vertex in tmask dropped, the
    model's triangles `sel` taken as they are (own vertices, UVs, paint) and sewn in. `sel` may be a function of the
    template's cut loop (its places) -> the model's triangles, so the model is cut where the template's edge already
    lies. Each vertex of the template's edge is put exactly ON a vertex of the model's cut (its own one, in the loops'
    order: the seam's vertices are then shared and shade as one skin); what little the edge moves is shared out over
    the template's next three rows, kept on the model's skin; the slivers between the template's straight edges and
    the model's finer cut are filled with the model's own vertices."""
    sh, Vs, tg, polys = st["sh"], st["Vs"], st["tg"], st["polys"]   # (Vs: taken again from st after the edge is split)
    P, UV, I, inv, Fw, Nw = st["P"], st["UV"], st["I"], st["inv"], st["Fw"], st["Nw"]
    # the hole's edge on a grid of quads is a staircase: a face left with three of its corners on the edge folds flat
    # (or over) once the edge lies on the model's even cut - its lone corner goes into the hole, and the face with it
    tmask = tmask.copy()
    vp = st["vp"]
    for _ in range(4):
        mine = np.array([any(tmask[v] for v in vs) for vs, _ in polys]) & ~st["drop"]
        edge_v = {v for (vs, _), m in zip(polys, mine) if m for v in vs if not tmask[v]}
        lone = [v for v in edge_v if sum(1 for k in vp[v] if not mine[k] and not st["drop"][k]) <= 1]
        if not lone:
            break
        tmask[lone] = True
    mine = np.array([any(tmask[v] for v in vs) for vs, _ in polys]) & ~st["drop"]
    rest = ~mine & ~st["drop"]
    edges_of = lambda m_: {tuple(sorted((vs[k], vs[(k + 1) % len(vs)]))) for (vs, _), m in zip(polys, m_) if m for k in range(len(vs))}
    cut_t = np.array(sorted(e for e in edges_of(mine) & edges_of(rest) if not tmask[e[0]] and not tmask[e[1]]))
    st["drop"] |= mine
    Lt = np.array(max(cb.loops(cut_t), key=len))
    if callable(sel):
        sel = sel(Vs[Lt])
    ok = (Fw[:, 0] != Fw[:, 1]) & (Fw[:, 1] != Fw[:, 2]) & (Fw[:, 0] != Fw[:, 2])
    sel = _even_cut(Fw, sel & ok, ok)
    e_sel = np.sort(np.r_[Fw[sel][:, [0, 1]], Fw[sel][:, [1, 2]], Fw[sel][:, [2, 0]]], axis=1)
    e_out = np.sort(np.r_[Fw[~sel & ok][:, [0, 1]], Fw[~sel & ok][:, [1, 2]], Fw[~sel & ok][:, [2, 0]]], axis=1)
    u, cnt = np.unique(e_sel, axis=0, return_counts=True)
    cuts = cb.loops(np.array(sorted({tuple(x) for x in u[cnt == 1]} & {tuple(x) for x in np.unique(e_out, axis=0)})))   # (the cut, not the model's own holes)
    Lm = np.array(max(cuts, key=len))
    base = sum(len(x) for x in st["fP"])
    raw = np.unique(I[sel])
    local = np.full(len(P), -1)
    local[raw] = np.arange(len(raw)) + base
    st["fP"].append(P[raw]); st["fN"].append(Nw[inv[raw]]); st["fUV"].append(UV[raw]); st["ftris"].append(local[I[sel]])
    rep = {}                                             # a welded vertex of the cut -> one of its raw copies in the part
    for r in raw:
        rep.setdefault(int(inv[r]), int(local[r]))
    # the two loops side by side: the same way round, from the same place, each by its share of its own length
    near = cb.cKDTree(tg.V[Lm]).query(Vs[Lt])[1]
    if np.median(np.diff(np.unwrap(near * 2 * np.pi / len(Lm)))) < 0:
        Lm = Lm[::-1]
        near = len(Lm) - 1 - near
    Lm = np.roll(Lm, -int(near[0]))
    share = lambda Q: np.r_[0, np.cumsum(np.linalg.norm(np.diff(np.r_[Q, Q[:1]], axis=0), axis=1))]
    st_, sm_ = share(Vs[Lt]), share(tg.V[Lm])
    st_, sm_ = st_ / st_[-1], sm_ / sm_[-1]
    nt, nm = len(Lt), len(Lm)
    if os.environ.get("GRAFT_DEBUG"):
        d0 = cb.cKDTree(tg.V[Lm]).query(Vs[Lt])[0] * 1000
        d1 = cb.cKDTree(Vs[Lt]).query(tg.V[Lm])[0] * 1000
        print(name, "| template edge -> model cut mm:", np.round(np.sort(d0)[[0, nt // 2, -3, -1]], 1), "| model cut -> template edge:", np.round(np.sort(d1)[[0, nm // 2, -3, -1]], 1),
              "| loop lengths mm", round(float(st_[-1] if False else np.linalg.norm(np.diff(np.r_[Vs[Lt], Vs[Lt][:1]], axis=0), axis=1).sum() * 1000)),
              round(float(np.linalg.norm(np.diff(np.r_[tg.V[Lm], tg.V[Lm][:1]], axis=0), axis=1).sum() * 1000)), flush=True)
    raw_of = {}                                          # a welded edge of the part -> its two raw vertices in ONE triangle (one UV island)
    for f in np.where(sel)[0]:
        w, r = Fw[f], local[I[f]]
        for k in range(3):
            a_, b_ = int(w[k]), int(w[(k + 1) % 3])
            raw_of[(a_, b_)] = (int(r[k]), int(r[(k + 1) % 3]))
            raw_of[(b_, a_)] = (int(r[(k + 1) % 3]), int(r[k]))
    old = Vs[Lt].copy()
    part_uv = st["fUV"][-1]
    xP, xN, xUV, strip, side_n = [], [], [], [], []

    def dup(pos, nrm, uv):                               # a vertex of the part made for a sliver
        xP.append(pos); xN.append(nrm); xUV.append(uv)
        return base + len(raw) + len(xP) - 1
    seam = st["seam"]                                    # the template's edge vertices -> the model's normal there (one skin in the light)
    if nm >= nt:                                         # each template edge vertex onto its own model vertex; slivers of model vertices
        mate = _mates(Vs[Lt], tg.V[Lm])
        r_ = mate[0]                                     # (the model's loop turned to start at the first template vertex's own)
        Lm = np.roll(Lm, -r_)
        mate = [j - r_ for j in mate]
        Vs[Lt] = tg.V[Lm[mate]]
        for i in range(nt):
            seam[int(Lt[i])] = Nw[Lm[mate[i]]]
        # the model's cut vertices between two of the template's go INTO the template's edge: its face there becomes
        # a fan through them. (Slivers of the part's own between the template's straight edge and the model's cut lay
        # over the skin wherever the cut bends inward: a flat faceted patch in front of the ear.)
        for i in range(nt):
            a_, b_ = mate[i], mate[(i + 1) % nt] + (nm if i == nt - 1 else 0)
            mids = [int(Lm[k % nm]) for k in range(a_ + 1, b_)]
            if mids:
                _split(st, int(Lt[i]), int(Lt[(i + 1) % nt]), tg.V[mids], Nw[mids])
        Vs = st["Vs"]
    else:                                                # the model's cut is the coarser: each model vertex takes a template one,
        back_ = _mates(tg.V[Lm], Vs[Lt])                 # the template's others go onto the model's edge between them
        r_ = int(back_[0])                               # (the template's loop turned to start at the first model vertex's own)
        Lt, old = np.roll(Lt, -r_), np.roll(old, -r_, axis=0)
        mate = [int(x) - r_ for x in back_]
        for j in range(nm):
            a_, b_ = mate[j], mate[(j + 1) % nm] + (nt if j == nm - 1 else 0)
            m0, m1 = int(Lm[j]), int(Lm[(j + 1) % nm])
            r0, r1 = raw_of[(m0, m1)]
            Vs[Lt[a_ % nt]] = tg.V[m0]
            seam[int(Lt[a_ % nt])] = Nw[m0]
            chain = [r0]
            for k in range(a_ + 1, b_):
                f = (k - a_) / (b_ - a_)
                q = tg.V[m0] + (tg.V[m1] - tg.V[m0]) * f
                back = old[k % nt] - q
                q = q + back / max(np.linalg.norm(back), 1e-9) * min(np.linalg.norm(back), .0003)      # (a hair off the edge: a sliver, not a T-joint)
                nn = Nw[m0] * (1 - f) + Nw[m1] * f
                nn /= max(np.linalg.norm(nn), 1e-9)
                Vs[Lt[k % nt]] = q
                seam[int(Lt[k % nt])] = nn
                chain.append(dup(q, nn, part_uv[r0 - base] * (1 - f) + part_uv[r1 - base] * f))
            chain.append(r1)
            for k in range(1, len(chain) - 1):
                strip.append([chain[0], chain[k], chain[k + 1]])
                side_n.append(Nw[m0])
    if xP:
        st["fP"].append(np.array(xP)); st["fN"].append(np.array(xN)); st["fUV"].append(np.array(xUV))
    # the template's next rows laid out again between its moved edge and the skin beyond: each vertex to the middle of
    # its neighbours, kept on the model's skin (sharing the edge's move out over the rows left faces turned over where
    # a vertex was carried past its neighbour: dark slits in front of the ear)
    Vs, nbr = st["Vs"], st["nbr"]
    gone = set(np.where(tmask)[0].tolist())
    fixed = set(int(v) for v in Lt) | set(st["seam"])     # (the edge, and the model's vertices put into it, stay on the cut)
    rows, seen, front = [], fixed | gone, sorted(fixed)
    for k in range(ROWS):
        front = sorted({w for v in front for w in nbr.get(v, ()) if w not in seen})
        seen |= set(front)
        rows += front
    if rows:
        ids = np.array(rows)
        around = [np.array([w for w in nbr[v] if w not in gone]) for v in rows]
        for it in range(40):
            Vs[ids] = np.array([Vs[a].mean(0) for a in around]) * .7 + Vs[ids] * .3
            if it % 4 == 3:
                q, d_, _ = st["surf"].closest(Vs[ids], k=8)
                Vs[ids] = np.where((d_ < .012)[:, None], q, Vs[ids])
        st["relaxed"] |= set(rows) | set(int(v) for v in Lt)
    if strip:
        strip = np.array(strip)
        allP = np.concatenate(st["fP"])
        nrm = np.cross(allP[strip[:, 1]] - allP[strip[:, 0]], allP[strip[:, 2]] - allP[strip[:, 0]])
        flip = (nrm * np.array(side_n)).sum(1) < 0
        strip[flip] = strip[flip][:, ::-1]
        st["ftris"].append(strip)
    st["said"][name] = {"template_faces_dropped": int(mine.sum()), "template_edge": int(nt), "model_tris": int(sel.sum()), "model_edge": int(nm),
                        "other_cut_loops": len(cuts) - 1, "edge_moved_mm": round(float(np.linalg.norm(Vs[Lt] - old, axis=1).max() * 1000), 1)}
    return [int(v) for v in Lt], rows


def _turned(st, verts):
    """the template's faces at these vertices that faced out before the graft and face in now"""
    W_, W0, polys = st["Vs"], st["Vs0"], st["polys"]
    ks = sorted({k for v in verts for k in st["vp"].get(v, ()) if not st["drop"][k]})
    if not ks:
        return []
    fn = lambda W, vs: np.cross(W[vs[1]] - W[vs[0]], W[vs[2]] - W[vs[0]]) + (np.cross(W[vs[2]] - W[vs[0]], W[vs[3]] - W[vs[0]]) if len(vs) > 3 else 0)
    cen = np.array([W_[list(polys[k][0])].mean(0) for k in ks])
    _, _, tn = st["surf"].closest(cen, k=8)
    return [k for k, t_ in zip(ks, tn) if fn(W_, polys[k][0]) @ t_ < 0 and (max(polys[k][0]) >= len(W0) or fn(W0, polys[k][0]) @ t_ > 0)]


def _graft_safe(st, name, tmask, sel, c, ax):
    """_graft; where a face of the template by the seam ends up turned over (the hole's edge runs through a tight
    place: the front of an ear), the hole is widened by that face's edge vertices and the graft made again; the try
    with the fewest turned faces stays"""
    def back(snap):
        st["Vs"], st["drop"] = snap[0], snap[1]
        del st["polys"][len(snap[1]):]
        del st["sUV"][snap[6]:]
        st["vp"], st["nbr"] = snap[7], snap[8]
        for key in ("fP", "fN", "fUV"):
            del st[key][snap[2]:]
        del st["ftris"][snap[3]:]
        st["seam"], st["relaxed"] = snap[4], snap[5]

    tries, cur = [], tmask
    for attempt in range(4):
        snap = (st["Vs"].copy(), st["drop"].copy(), len(st["fP"]), len(st["ftris"]), dict(st["seam"]), set(st["relaxed"]),
                len(st["sUV"]), {k: list(v) for k, v in st["vp"].items()}, {k: set(v) for k, v in st["nbr"].items()})
        Lt, rows = _graft(st, name, cur, sel, c, ax)
        bad = _turned(st, Lt + rows + sorted(st["seam"]))
        tries.append((len(bad), attempt, cur))
        st["said"][name]["turned"] = len(bad)
        st["said"][name]["tries"] = attempt + 1
        on_edge = sorted({v for k in bad for v in st["polys"][k][0] if v in set(Lt)})
        if not on_edge:
            return
        best = min(tries)
        if attempt == 3:
            if best[1] != attempt:
                back(snap)
                _graft(st, name, best[2], sel, c, ax)
                st["said"][name]["turned"] = best[0]
                st["said"][name]["kept_try"] = best[1] + 1
            return
        back(snap)
        cur = cur.copy()
        cur[on_edge] = True


def parts_from_model(sh, Vs, t, tg, V, feet=True, ears=True):
    """the model's OWN feet and ears in place of the template's. A foot does nothing but stand in a boot, and hm08's
    toes are coarse blocks; a long pointed ear is not a human ear drawn out. Neither need be the shared mesh.
    Feet: each shin cut across at CUT. Ears: the template's ear (already registered onto the model's) says which of the
    model's skin is ear - a model vertex whose nearest template face is an ear face - and the piece holding the ear's
    tip is taken. -> (shell with the template's faces dropped, places, the parts: P, N, UV, tris)"""
    g = tg.g
    d = g.prim(tg.mi, 0)
    Wn, _ = g.node_world()
    node = next(i for i, n in enumerate(g.j["nodes"]) if n.get("mesh") == tg.mi)
    P = d["POSITION"].astype(float) @ Wn[node][:3, :3].T + Wn[node][:3, 3]
    I = d["indices"]
    first, inv = bm.weld(P)                              # (as the target welds: tg.V is P[first])
    nT = len(t.V)
    st = {"sh": sh, "Vs": Vs.copy(), "tg": tg, "polys": list(sh["polys"]), "drop": np.zeros(len(sh["polys"]), bool), "P": P,
          "UV": d["TEXCOORD_0"].astype(float), "I": I, "inv": inv, "Fw": inv[I], "Nw": bm.vnormals(tg.V, tg.F)[0],
          "Vs0": Vs.copy(), "sUV": [np.array(u, float) for u in sh["UV"]], "fP": [], "fN": [], "fUV": [], "ftris": [], "said": {}, "seam": {}, "relaxed": set(), "surf": bm.Surface(tg.V, tg.F)}
    nbr = {}
    for vs, _ in sh["polys"]:
        for k in range(len(vs)):
            nbr.setdefault(vs[k], set()).add(vs[(k + 1) % len(vs)]); nbr.setdefault(vs[(k + 1) % len(vs)], set()).add(vs[k])
    st["nbr"] = nbr
    vp = {}
    for k, (vs, _) in enumerate(sh["polys"]):
        for v in vs:
            vp.setdefault(v, []).append(k)
    st["vp"] = vp
    Fw = st["Fw"]
    if feet:
        for side in ("Left", "Right"):
            knee, ankle = tg.J[side + "Leg"], tg.J[side + "Foot"]
            ax = (ankle - knee) / np.linalg.norm(ankle - knee)
            c = knee + (ankle - knee) * CUT
            legw = t.W[:, [t.wnames.index(side + k) for k in ("Leg", "Foot", "ToeBase")]].sum(1) > .5
            tmask = np.zeros(len(st["Vs"]), bool)
            tmask[:nT] = legw & ((st["Vs"][:nT] - c) @ ax > 0)
            leg = tg.group(side + "Leg", side + "Foot", side + "ToeBase", side + "Heel") > .5
            # (the model is cut through the middle of the template's own edge, not at CUT: hm08 has few rows on the
            #  shin, and its edge pulled down to the cut stretched a row of faces into a flat band above the ankle)
            _graft_safe(st, side + " foot", tmask, lambda L, leg=leg, ax=ax: (leg & ((tg.V - L.mean(0)) @ ax > 0))[Fw].all(1), c, ax)
    if ears:
        from scipy.sparse import csr_matrix
        from scipy.sparse.csgraph import connected_components
        nb = {}
        for a_, b_ in t.E:
            nb.setdefault(int(a_), []).append(int(b_)); nb.setdefault(int(b_), []).append(int(a_))
        inner = t.ear & np.array([all(t.ear[w] for w in nb.get(v, [])) for v in range(nT)])      # the ear without the ring next to the head
        ear_face = inner[t.F].any(1)
        surf = bm.Surface(V, t.F, n=600_000)
        head = np.where(tg.group("Head", "Jaw", "lip", "Eye") > .6)[0]
        cx = tg.J["Head"][0]
        st["face_out"] = True
        for name, sgn in (("Left", 1), ("Right", -1)):
            side_in = inner & (sgn * t.V[:, 0] > 0)
            if not side_in.any():
                continue
            # the ear is taken with a BORDER of the skin round it (EAR_BORDER rows of the template): the seam then runs
            # over smooth skin. Cut at the ear's own root it ran through the folds in front of the ear, where the
            # template's faces (10-20 mm) are far too coarse: a flat plate with a ledge.
            wide = side_in.copy()
            for _ in range(EAR_BORDER):
                grow = np.zeros(nT, bool)
                grow[[w for v in np.where(wide)[0] for w in nb[int(v)]]] = True
                wide |= grow & t.outer.astype(bool)
            side_in = wide & ~(wide & np.array([any(not wide[w] for w in nb.get(v, [])) for v in range(nT)]))   # (without its last row)
            wide_face = wide[t.F].all(1)
            box_lo, box_hi = V[wide].min(0) - .02, V[wide].max(0) + .02
            cand = head[((tg.V[head] > box_lo) & (tg.V[head] < box_hi)).all(1)]
            surf.closest(tg.V[cand], k=8)
            is_ear = np.zeros(len(tg.V), bool)
            is_ear[cand] = wide_face[surf.last_f]
            sel = is_ear[Fw].all(1)
            fi = np.where(sel)[0]
            # the piece that holds the ear's tip (specks of "ear" elsewhere on the head are left to the template)
            e = np.sort(np.r_[Fw[fi][:, [0, 1]], Fw[fi][:, [1, 2]], Fw[fi][:, [2, 0]]], axis=1)
            key = e[:, 0] * (len(tg.V) + 1) + e[:, 1]
            order = np.argsort(key, kind="stable")
            fid = np.tile(np.arange(len(fi)), 3)[order]
            same = key[order][1:] == key[order][:-1]
            G = csr_matrix((np.ones(same.sum()), (fid[:-1][same], fid[1:][same])), shape=(len(fi), len(fi)))
            _, lab = connected_components(G, directed=False)
            tipv = cand[np.argmax(sgn * tg.V[cand, 0])]
            holds = lab[(Fw[fi] == tipv).any(1)]
            keep = lab == (holds[0] if len(holds) else np.bincount(lab).argmax())
            sel[:] = False
            sel[fi[keep]] = True
            # islands of "not ear" shut inside the piece go with it: the cut must be ONE loop round the ear
            fo = np.where(~sel & (Fw[:, 0] != Fw[:, 1]) & (Fw[:, 1] != Fw[:, 2]) & (Fw[:, 0] != Fw[:, 2]))[0]
            e = np.sort(np.r_[Fw[fo][:, [0, 1]], Fw[fo][:, [1, 2]], Fw[fo][:, [2, 0]]], axis=1)
            key = e[:, 0] * (len(tg.V) + 1) + e[:, 1]
            order = np.argsort(key, kind="stable")
            fid = np.tile(np.arange(len(fo)), 3)[order]
            same = key[order][1:] == key[order][:-1]
            G = csr_matrix((np.ones(same.sum()), (fid[:-1][same], fid[1:][same])), shape=(len(fo), len(fo)))
            _, lab = connected_components(G, directed=False)
            near = ((tg.V[Fw[fo]].mean(1) > box_lo) & (tg.V[Fw[fo]].mean(1) < box_hi)).all(1)
            es = np.sort(np.r_[Fw[sel][:, [0, 1]], Fw[sel][:, [1, 2]], Fw[sel][:, [2, 0]]], axis=1)
            touch = np.isin(key, np.unique(es[:, 0] * (len(tg.V) + 1) + es[:, 1])).reshape(3, len(fo)).any(0)       # shares an edge with the piece
            joined = np.bincount(lab[touch], minlength=lab.max() + 1) > 0          # (not a loose shell that only lies near: an eyeball)
            sel[fo[(lab != np.bincount(lab).argmax()) & near & joined[lab]]] = True
            # the template's hole is cut to the MODEL's piece: the template's own ear, and whatever of its skin lies on
            # the piece (the piece is wider than the template's ear in places: the template's edge drawn out to the
            # model's cut over 2 cm of skin stood as a step in front of the ear)
            piece_v = np.zeros(len(tg.V), bool)
            piece_v[Fw[sel]] = True
            box = np.where(((V > box_lo) & (V < box_hi)).all(1) & t.outer.astype(bool))[0]
            st["surf"].closest(V[box], k=8)
            on_piece = np.zeros(nT, bool)
            on_piece[box] = piece_v[tg.F[st["surf"].last_f]].all(1)
            tm = side_in | on_piece
            ids = np.where(tm)[0]
            pos = {int(v): k for k, v in enumerate(ids)}
            ee = [(pos[int(a_)], pos[int(b_)]) for a_, b_ in t.E if tm[a_] and tm[b_]]
            if ee:                                       # (one piece: the one with the most of the ear)
                G = csr_matrix((np.ones(len(ee)), (np.array(ee)[:, 0], np.array(ee)[:, 1])), shape=(len(ids), len(ids)))
                _, lab = connected_components(G, directed=False)
                best = np.bincount(lab[side_in[ids]]).argmax()
                tm[ids[lab != best]] = False
            rest_ids = np.where(~tm & t.outer.astype(bool))[0]          # islands of skin shut inside it go with it
            pos = {int(v): k for k, v in enumerate(rest_ids)}
            ee = np.array([(pos[int(a_)], pos[int(b_)]) for a_, b_ in t.E if int(a_) in pos and int(b_) in pos])
            G = csr_matrix((np.ones(len(ee)), (ee[:, 0], ee[:, 1])), shape=(len(rest_ids), len(rest_ids)))
            _, lab = connected_components(G, directed=False)
            tm[rest_ids[lab != np.bincount(lab).argmax()]] = True
            tmask = np.zeros(len(st["Vs"]), bool)
            tmask[:nT] = tm
            ring = np.array(sorted({w for v in np.where(tm)[0] for w in nb[int(v)] if not tm[w]}))
            c = st["Vs"][ring].mean(0)
            ax = tg.V[tipv] - c
            _graft_safe(st, name + " ear", tmask, sel, c, ax / np.linalg.norm(ax))
    drop = st["drop"]
    # do the template's faces by the seams face out, as the skin under them?
    rel, W_ = st["relaxed"], st["Vs"]
    near = [vs for (vs, _), m in zip(st["polys"], drop) if not m and any(v in rel for v in vs)]
    cen = np.array([W_[list(vs)].mean(0) for vs in near])
    nrm = np.array([np.cross(W_[vs[1]] - W_[vs[0]], W_[vs[2]] - W_[vs[0]]) + (np.cross(W_[vs[2]] - W_[vs[0]], W_[vs[3]] - W_[vs[0]]) if len(vs) > 3 else 0) for vs in near])
    _, _, tn = st["surf"].closest(cen, k=8)
    bad = (nrm * tn).sum(1) < 0
    if os.environ.get("GRAFT_DEBUG"):
        W0 = st["Vs0"]
        for vs, b, n1, t_ in zip(near, bad, nrm, tn):
            if b and max(vs) < len(W0):
                n0 = np.cross(W0[vs[1]] - W0[vs[0]], W0[vs[2]] - W0[vs[0]])
                print("turned face", list(vs), "edge:", [int(v) in st["seam"] for v in vs], "moved mm:", np.round(np.linalg.norm(W_[list(vs)] - W0[list(vs)], axis=1) * 1000, 1).tolist(),
                      "was facing out:", bool(n0 @ t_ > 0), "area mm2", round(float(np.linalg.norm(n1) / 2 * 1e6), 1), flush=True)
    st["said"]["template faces by the seams"] = {"faces": len(near), "turned": int(bad.sum()), "turned_mm2": round(float(np.linalg.norm(nrm[bad], axis=1).sum() / 2 * 1e6), 1),
                                                 "on_the_edge": int(sum(any(int(v) in st["seam"] for v in vs) for vs, b in zip(near, bad) if b)),
                                                 "at": np.round(cen[bad][:8], 3).tolist()}
    sh2 = dict(sh, polys=[q for q, m in zip(st["polys"], drop) if not m], nv=len(st["Vs"]), UV=np.array(st["sUV"]))
    remap = {old: new for new, old in enumerate(np.where(~drop)[0])}
    sh2["lips"] = dict(sh["lips"], strip=[remap[k] for k in sh["lips"]["strip"]])
    print("from the model:", json.dumps(st["said"]), flush=True)
    return sh2, st["Vs"], {"P": np.concatenate(st["fP"]), "N": np.concatenate(st["fN"]), "UV": np.concatenate(st["fUV"]), "tris": np.concatenate(st["ftris"]),
                           "seam_v": np.array(sorted(st["seam"]), int), "seam_n": np.array([st["seam"][k] for k in sorted(st["seam"])])}


def corners(sh):
    key = {}
    vi, uv, tris = [], [], []
    for vs, us in sh["polys"]:
        idx = []
        for v, u in zip(vs, us):
            if (v, u) not in key:
                key[(v, u)] = len(vi); vi.append(v); uv.append(sh["UV"][u] * [1, -1] + [0, 1])
            idx.append(key[(v, u)])
        tris.append([idx[0], idx[1], idx[2]])
        if len(idx) == 4:
            tris.append([idx[0], idx[2], idx[3]])
    return np.array(vi), np.array(uv), np.array(tris)


def plain_glb(dst, parts):
    """a static textured model, as a generated one comes: one mesh, a primitive and a material for each part
    (name, P, N, uv, tris, {"color" | "normal" | "orm": picture bytes})"""
    import struct
    binb = bytearray(); views = []; acc = []

    def view(data, target=None):
        while len(binb) % 4:
            binb.append(0)
        views.append({"buffer": 0, "byteOffset": len(binb), "byteLength": len(data), **({"target": target} if target else {})})
        binb.extend(data)
        return len(views) - 1

    def add(arr, ctype, typ, target=None, minmax=False):
        arr = np.ascontiguousarray(arr)
        a = {"bufferView": view(arr.tobytes(), target), "componentType": ctype, "count": int(arr.shape[0]), "type": typ}
        if minmax:
            a["min"] = [float(x) for x in arr.min(0)]; a["max"] = [float(x) for x in arr.max(0)]
        acc.append(a)
        return len(acc) - 1
    prims, mats, images, textures = [], [], [], []
    used = set()
    for part in parts:
        name, P, N, uv, tris, pics = part[:6]
        extra = part[6] if len(part) > 6 else {}
        tex = {}
        for key, data in pics.items():
            mime = "image/jpeg" if data[:2] == b"\xff\xd8" else "image/png"
            images.append({"name": f"{name}_{key}", "mimeType": mime, "bufferView": view(data)})
            textures.append({"sampler": 0, "source": len(images) - 1})
            tex[key] = len(textures) - 1
        m = {"name": name, "doubleSided": True, "pbrMetallicRoughness": {"baseColorTexture": {"index": tex["color"]}}}
        if "normal" in tex:
            m["normalTexture"] = {"index": tex["normal"]}
        if "orm" in tex:
            m["pbrMetallicRoughness"]["metallicRoughnessTexture"] = {"index": tex["orm"]}
        m["pbrMetallicRoughness"].update(extra.get("pbr", {}))      # (the source material's own factors: its colour is texture x factor)
        if "normal_scale" in extra and "normalTexture" in m:
            m["normalTexture"]["scale"] = extra["normal_scale"]
        if extra.get("extensions"):
            m["extensions"] = extra["extensions"]
            used |= set(extra["extensions"])
        mats.append(m)
        prims.append({"attributes": {"POSITION": add(P.astype(np.float32), 5126, "VEC3", 34962, True), "NORMAL": add(N.astype(np.float32), 5126, "VEC3", 34962),
                                     "TEXCOORD_0": add(uv.astype(np.float32), 5126, "VEC2", 34962)},
                      "indices": add(tris.astype(np.uint32).reshape(-1), 5125, "SCALAR", 34963), "material": len(mats) - 1, "mode": 4})
    j = {"asset": {"version": "2.0", "generator": "sf3d clean_body"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"name": parts[0][0], "mesh": 0}],
         "meshes": [{"name": parts[0][0], "primitives": prims}], "materials": mats,
         "samplers": [{"magFilter": 9729, "minFilter": 9987}], "textures": textures, "images": images,
         "accessors": acc, "bufferViews": views, "buffers": [{"byteLength": len(binb)}]}
    if used:
        j["extensionsUsed"] = sorted(used)
    js = json.dumps(j, separators=(",", ":")).encode(); js += b" " * ((4 - len(js) % 4) % 4)
    while len(binb) % 4:
        binb.append(0)
    j["buffers"][0]["byteLength"] = len(binb)
    js = json.dumps(j, separators=(",", ":")).encode(); js += b" " * ((4 - len(js) % 4) % 4)
    with open(dst, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 28 + len(js) + len(binb)))
        f.write(struct.pack("<II", len(js), 0x4E4F534A)); f.write(js)
        f.write(struct.pack("<II", len(binb), 0x004E4942)); f.write(bytes(binb))


def model_pictures(g, mi):
    """the bare model's own three pictures (bytes) by their place in its material"""
    mat = g.j["materials"][g.j["meshes"][mi]["primitives"][0]["material"]]
    pbr = mat.get("pbrMetallicRoughness", {})
    out = {}
    for key, ref in (("color", pbr.get("baseColorTexture")), ("normal", mat.get("normalTexture")), ("orm", pbr.get("metallicRoughnessTexture"))):
        if ref:
            bv = g.j["bufferViews"][g.j["images"][g.j["textures"][ref["index"]]["source"]]["bufferView"]]
            out[key] = bytes(g.bin[bv.get("byteOffset", 0):bv.get("byteOffset", 0) + bv["byteLength"]])
    return out


def model_factors(g, mi):
    """the source material's numbers that its pictures are multiplied by (a part of the model shown with its own
    pictures must keep them: one model's base colour factor is 0.8, and its ears stood out lighter than the skin
    baked beside them)"""
    mat = g.j["materials"][g.j["meshes"][mi]["primitives"][0]["material"]]
    pbr = mat.get("pbrMetallicRoughness", {})
    out = {"pbr": {k: pbr[k] for k in ("baseColorFactor", "metallicFactor", "roughnessFactor") if k in pbr}}
    if "scale" in mat.get("normalTexture", {}):
        out["normal_scale"] = mat["normalTexture"]["scale"]
    ext = {k: v for k, v in mat.get("extensions", {}).items() if k in ("KHR_materials_specular", "KHR_materials_ior") and "Texture" not in json.dumps(v)}
    if ext:
        out["extensions"] = ext
    return out


def feet_part(out, z):
    """the feet as a part with their OWN small pictures: cut out of the model's atlas island by island, nothing
    resampled (tool/glb_own_atlas.py) - else the two feet would carry the model's three whole 2048 maps"""
    import glb_own_atlas
    g = bm.GLB((out / "bare.txt").read_text(encoding="utf-8"))
    tmp, tmp2 = out / "_feet.glb", out / "_feet_own.glb"
    plain_glb(tmp, [("feet", z["feet_P"], z["feet_N"], z["feet_UV"], z["feet_tris"], model_pictures(g, bm.body_of(g)))])
    rep = glb_own_atlas.own_atlas(tmp, tmp2)
    f = bm.GLB(tmp2 if tmp2.exists() else tmp)
    d = f.prim(0, 0)
    pics = model_pictures(f, 0)
    tmp.unlink(missing_ok=True); tmp2.unlink(missing_ok=True)
    return ("feet", d["POSITION"], d["NORMAL"], d["TEXCOORD_0"], d["indices"], pics, model_factors(g, bm.body_of(g))), rep


def make_shell(bare, marks, out, feet=True, ears=True, log=print):
    """the wrap by the markup, the one shell with the lip line and the eye caps, the model's own feet and ears sewn in
    -> wrap.npz, shell.npz, bake.obj, landmarks.json, bare.txt in `out`; the numbers of the shell"""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    tpl = cb.template_file()
    t = cb.Template(tpl)
    tg = cb.Target.from_markup(bare, marks)
    if not (out / "wrap.npz").exists():
        # (adjust=mouth_fit - widening the mouth zone beforehand - is NOT used: the corners' marks hold the width by
        #  themselves, and the widening left a roll round the mouth; the function stays for a model whose mouth is far wider)
        cb.wrap(tpl, None, None, out, target=tg, data_scale=own_shape(t))
    V = round_toes(t, np.load(out / "wrap.npz")["V"], tg)
    sh = shell(t)
    Vs, face = lips_place(sh, cap_places(t, sh, V, bm.Surface(tg.V, tg.F)), V, t, tg)
    parts = None
    if feet or ears:
        sh, Vs, parts = parts_from_model(sh, Vs, t, tg, V, feet, ears)
    m = dict(tg.marks, face={**tg.marks["face"], **face})          # the markup with the mouth's marks on the template's lips
    (out / "landmarks.json").write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
    turned = 0
    for k in sh["lips"]["strip"]:                      # (the strip's faces look out of the face: +z)
        vs, us = sh["polys"][k]
        if np.cross(Vs[vs[1]] - Vs[vs[0]], Vs[vs[2]] - Vs[vs[0]])[2] < 0:
            sh["polys"][k] = (vs[::-1], us[::-1]); turned += 1
    vi, uv, tris = corners(sh)
    np.savez_compressed(out / "shell.npz", V=Vs, vi=vi, uv=uv, tris=tris,
                        **({f"feet_{k}": v for k, v in parts.items()} if parts else {}))
    (out / "bare.txt").write_text(str(Path(bare).resolve()), encoding="utf-8")
    nobake = set(sh["lips"]["strip"])
    full = sh["polys"]
    sh["polys"] = [q for k, q in enumerate(full) if k not in nobake]
    bvi, buv, btris = corners(sh)
    sh["polys"] = full
    cb.write_obj(out / "bake.obj", Vs[bvi], btris, buv * [1, -1] + [0, 1], btris)
    whole = vi[tris]
    if parts:                                           # the whole model welded by place: is it one closed skin?
        allp = np.r_[Vs[vi], parts["P"]]
        f_, inv_ = bm.weld(allp, tol=1e-5)
        whole = inv_[np.r_[tris, parts["tris"] + len(vi)]]
        whole = whole[(whole[:, 0] != whole[:, 1]) & (whole[:, 1] != whole[:, 2]) & (whole[:, 0] != whole[:, 2])]
    res = {"verts": int(sh["nv"]), "gltf_verts": int(len(vi)), "tris": int(len(tris)) + (int(len(parts["tris"])) if parts else 0),
           "open_edges": int(len(cb.open_edges(whole))), "caps": [len(c[0]) for c in sh["caps"]],
           "lips": [len(sh["lips"]["up"]), len(sh["lips"]["lo"]), SPINE], "lip_strip_turned": turned}
    log("SHELL_OK " + json.dumps(res))
    return res


def soften(out):
    """the mouth zone's texels marked as not baked (the lips are the template's there, not the model's: rays took other
    places' colour) - clean_body.maps then fills them from the skin round the zone, relief flat"""
    from PIL import Image, ImageDraw
    out = Path(out)
    t = cb.Template(cb.template_file())
    z = np.load(out / "shell.npz")
    vi, uv, tris = z["vi"], z["uv"], z["tris"]
    sv = z["feet_seam_v"] if "feet_seam_v" in z else np.zeros(0, int)
    nv0 = int(sv[sv >= len(t.V)].min()) if (sv >= len(t.V)).any() else int(vi.max()) + 1    # (the seams' own vertices come after the shell's)
    scale = np.ones(int(vi.max()) + 1)
    scale[:len(t.V)] = own_mouth(t)[:len(scale)]
    scale[nv0 - SPINE:nv0] = 0                         # (the lip line's own row)
    hit = np.load(out / "bake" / "hit.npy")
    n = hit.shape[0]
    im = Image.new("L", (n, n), 0)
    dr = ImageDraw.Draw(im)
    for tri in tris[(scale[vi[tris]] < .6).all(1)]:
        dr.polygon([tuple(x) for x in uv[tri] * n], fill=255, outline=255)
    zone = np.asarray(im) > 0
    for name in ("hit.npy", "hit2.npy"):
        h = np.load(out / "bake" / name)
        np.save(out / "bake" / name, h & ~zone)
    return int(zone.sum())


def write_glb(out, dst):
    """<out>/shell.npz + <out>/maps -> the bare clean model (the baked skin, and the model's own parts as a second primitive)"""
    out = Path(out)
    z = np.load(out / "shell.npz", allow_pickle=True)
    vi, uv, tris, V = z["vi"], z["uv"], z["tris"], z["V"]
    N = bm.vnormals(V, vi[tris])[0]
    parts = [("clean_body", V[vi], N[vi], uv, tris, {k: (out / "maps" / f"{k}.png").read_bytes() for k in ("color", "normal", "orm")})]
    rep = None
    if "feet_P" in z:
        fp, rep = feet_part(out, z)
        parts.append(fp)
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    plain_glb(dst, parts)
    return {"gltf_verts": int(len(vi)), "tris": int(len(tris)), "own_parts_tris": int(len(parts[1][4])) if len(parts) > 1 else 0,
            "bytes": Path(dst).stat().st_size, "own_parts_pictures": rep}


def bake(bare, out, log=print):
    """Blender bakes the model's maps into the shell's UVs (blender_clean_body.py; a few minutes, all cores: from a
    session the whole run goes through the heavy lane)"""
    import sf3d_paths as _P
    out = Path(out)
    r = subprocess.run([_P.blender(), "-b", "-P", str(Path(__file__).resolve().parent / "blender_clean_body.py"), "--", "bake",
                        str(Path(bare).resolve()), str(out / "bake.obj"), str(out / "bake")],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=3600)
    if "BAKE_OK" not in r.stdout:
        raise RuntimeError("the bake failed: " + (r.stdout + r.stderr)[-600:])
    log("BAKE_OK")


def run(bare, marks, out, name=None, feet=True, ears=True, log=print):
    """the whole route for one bare generated model -> (<out>/<name>.glb, <out>/<name>_landmarks.json)"""
    out = Path(out)
    name = name or Path(bare).stem + "_clean"
    make_shell(bare, marks, out, feet, ears, log)
    bake(bare, out, log)
    log(f"SOFTEN_OK {soften(out)} texels")
    cb.maps(out / "bake", out / "maps")
    dst = out / f"{name}.glb"
    log("BARE_GLB_OK " + json.dumps(write_glb(out, dst))[:400])
    lm = out / f"{name}_landmarks.json"
    lm.write_bytes((out / "landmarks.json").read_bytes())
    return dst, lm


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    opt = dict(a.split("=", 1) for a in sys.argv[2:] if "=" in a)
    pos = [a for a in sys.argv[2:] if "=" not in a]
    keep = dict(feet=opt.get("feet") != "template", ears=opt.get("ears") != "template")
    if cmd == "run" and len(pos) == 3:
        print("CLEAN_BARE_OK", *run(*pos, name=opt.get("name"), **keep))
    elif cmd == "shell" and len(pos) == 3:
        make_shell(*pos, **keep)
    elif cmd == "soften" and len(pos) == 1:
        print("SOFTEN_OK", soften(pos[0]), "texels")
    elif cmd == "glb" and len(pos) == 2:
        print("BARE_GLB_OK", json.dumps(write_glb(*pos))[:400])
    else:
        sys.exit(__doc__)
