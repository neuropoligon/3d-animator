"""Checks of the clean body's seam code (clean_body_bare.py) that need no model: run  python tool/tests/check_clean_body.py
Each one is a failure met on the way (docs/Solve problems/2026-12-19_clean-body-from-tripo)."""
import io
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import body_morph as bm
import clean_body_bare as b

fails = []


def check(name, ok, note=""):
    print(("ok   " if ok else "FAIL ") + name + (f"  ({note})" if note else ""))
    if not ok:
        fails.append(name)


# 1. a face with the model's cut vertices put into its edge is cut by ears: a fan from one corner turns triangles
#    over wherever the cut bends inward
poly = np.array([[0, 0, 0], [1, 0, 0], [2, .6, 0], [3, 0, 0], [4, 0, 0], [4, 2, 0], [0, 2, 0]], float)     # a notch at [2, .6]
tris = b._ears(poly)
z = [np.cross(poly[j] - poly[i], poly[k] - poly[i])[2] for i, j, k in tris]
area = sum(z) / 2
shoelace = sum(poly[i, 0] * poly[(i + 1) % 7, 1] - poly[(i + 1) % 7, 0] * poly[i, 1] for i in range(7)) / 2
check("ears: a notched face, every triangle faces the same way", len(tris) == 5 and min(z) > 0, f"{len(tris)} triangles")
check("ears: the triangles cover the face exactly", abs(area - shoelace) < 1e-9, f"{area:.4f} of {shoelace:.4f}")
fan = [np.cross(poly[j] - poly[0], poly[j + 1] - poly[0])[2] for j in range(1, 6)]
check("(a fan from the first corner does turn one over here)", min(fan) < 0)

# 2. seam vertices are paired in order and with the least move; one stray «nearest» must not drag a run of them along
ang = np.linspace(0, 2 * np.pi, 41)[:-1]
B = np.c_[np.cos(ang), np.sin(ang), 0 * ang]
A = B[::4] * 1.03
A[3] = B[20] * 1.4                                   # a stray point: its nearest lies far along the loop
m = np.array(b._mates(A, B))
cost = lambda idx: float(((A - B[np.array(idx) % len(B)]) ** 2).sum())
greedy, near = [], [int(np.argmin(((B - a) ** 2).sum(1))) for a in A]
for j in near:                                       # "the nearest, then the order mended": what was there first
    greedy.append(max(j, greedy[-1] + 1 if greedy else j))
far = [0, 1, 2, 6, 7, 8, 9]                          # (away from the stray point)
check("mates: in order", (np.diff(m) > 0).all() and m[-1] - m[0] < len(B), str((m % len(B)).tolist()))
check("mates: away from the stray point each keeps its own vertex", ((m % len(B))[far] == np.arange(0, 40, 4)[far]).all())
check("mates: moves less than 'the nearest, then mended'", cost(m) < cost(greedy) - 1e-9, f"{cost(m):.3f} < {cost(greedy):.3f}")

# 3. a cut along triangle edges is evened: a tooth is given up, a notch taken
g = 6
P = [(x, y) for y in range(g + 1) for x in range(g + 1)]
F = []
for y in range(g):
    for x in range(g):
        a, c = y * (g + 1) + x, (y + 1) * (g + 1) + x
        F += [(a, a + 1, c + 1), (a, c + 1, c)]
F = np.array(F)
cy = np.array([np.mean([P[i][1] for i in f]) for f in F])
sel = cy < 3
tooth = int(np.where(~sel & (cy < 3.5))[0][4])      # one triangle of the next row sticks out of the cut
sel[tooth] = True
ok = np.ones(len(F), bool)
out = b._even_cut(F, sel, ok)
check("even cut: the tooth is given up", not out[tooth] and out.sum() == sel.sum() - 1, f"{int(sel.sum())} -> {int(out.sum())}")

# 4. the model's own part keeps its material's factors (one model's base colour factor is 0.8: its ears stood out lighter)
from PIL import Image
buf = io.BytesIO(); Image.new("RGB", (4, 4), (200, 150, 90)).save(buf, "PNG")
pic = {"color": buf.getvalue()}
tri = (np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], float), np.tile([0, 0, 1.0], (3, 1)), np.array([[0, 0], [1, 0], [0, 1]], float), np.array([[0, 1, 2]]))
with tempfile.TemporaryDirectory() as d:
    f = Path(d) / "two.glb"
    b.plain_glb(f, [("clean_body", *tri, pic), ("feet", *tri, pic, {"pbr": {"baseColorFactor": [.8, .8, .8, 1]}})])
    gl = bm.GLB(f)
    mats = gl.j["materials"]
    check("two parts: two primitives, two materials", len(gl.j["meshes"][0]["primitives"]) == 2 and len(mats) == 2)
    check("the part's material carries the factor", mats[1]["pbrMetallicRoughness"].get("baseColorFactor") == [.8, .8, .8, 1]
          and "baseColorFactor" not in mats[0]["pbrMetallicRoughness"])

print("\n" + ("ALL OK" if not fails else f"{len(fails)} FAILED: " + "; ".join(fails)))
sys.exit(1 if fails else 0)
