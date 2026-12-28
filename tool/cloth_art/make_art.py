"""The clothes' decoration (tool/cloth_art): woven and embroidered borders, figured cloths. Cut out of drawn sheets, made to
repeat without a seam, each with its relief, gloss and metal (gold thread shines, wool does not):

    python make_art.py <borders.png> <cloths.png>

borders.png: eight strips one under another; cloths.png: four squares. The pictures made lie beside this script (they are
kept in the repository; the drawn sheets are not needed any more). art.json: each one's sides' ratio."""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

HERE = Path(__file__).resolve().parent
BORDERS = ["zigzag", "lozenge", "knot", "vine", "foliage", "signs", "braid", "jewels"]
CLOTHS = ["pomegranate", "damask", "lozenges", "homespun"]


def repeat(a, axis, least=.62, win=10, fade=14):
    """cut along an axis where its two ends go on into each other best, the ends then faded into one"""
    a = np.moveaxis(a, axis, 0)
    n = len(a)
    s = np.asarray([np.asarray(Image.fromarray(np.uint8(a[i][None])).resize((48, 1), Image.BOX), float)[0] for i in range(n)])
    best = (1e9, 0, n)
    for x0 in range(0, n - int(least * n) - win - fade, 2):
        for x1 in range(x0 + int(least * n), n - win - fade, 1):
            e = np.abs(s[x0:x0 + win] - s[x1:x1 + win]).mean() * (1 + .12 * (1 - (x1 - x0) / n))
            if e < best[0]:
                best = (e, x0, x1)
    _, x0, x1 = best
    out = a[x0:x1].astype(float)
    k = np.linspace(0, 1, fade)[(slice(None),) + (None,) * (a.ndim - 1)]
    out[:fade] = a[x1:x1 + fade] * (1 - k) + out[:fade] * k   # (what follows its end fades into its start)
    return np.moveaxis(out, 0, axis), best[0]


def maps(rgb, name, size):
    im = Image.fromarray(np.uint8(np.clip(rgb, 0, 255))).resize(size, Image.LANCZOS)
    a = np.asarray(im, float) / 255
    hi, lo = a.max(2), a.min(2)
    sat = (hi - lo) / np.maximum(hi, .02)
    gold = np.clip((a[..., 0] - a[..., 2] - .12) / .2, 0, 1) * np.clip((a[..., 1] - a[..., 2] - .06) / .12, 0, 1) * np.clip((hi - .3) / .2, 0, 1)   # yellow, bright
    if name in ("homespun", "zigzag", "lozenge"):   # (wool and flax: no metal thread)
        gold = gold * 0
    soft = lambda x, r: np.asarray(Image.fromarray(np.uint8(np.clip(x, 0, 1) * 255)).filter(ImageFilter.GaussianBlur(r)), float) / 255
    gold = soft(gold, 1.2)
    lum = a @ np.array([.3, .59, .11])
    h = .6 * soft(lum, .8) + .4 * soft(lum, 3)
    k = 5.0
    dx, dy = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * k, (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * k
    n = np.dstack([-dx, dy, np.ones_like(h)])   # (y up, as glTF has it)
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    im.save(HERE / f"{name}.jpg", quality=90)
    Image.fromarray(np.uint8((n * .5 + .5) * 255)).save(HERE / f"{name}_normal.jpg", quality=90)
    Image.fromarray(np.uint8((.88 - .48 * gold) * 255)).save(HERE / f"{name}_rough.jpg", quality=85)
    if gold.max() > .3:
        Image.fromarray(np.uint8(.85 * gold * 255)).save(HERE / f"{name}_metal.jpg", quality=85)
    return round(float(sat.mean()), 2)


def ground(name):
    """The mean lightness (linear) of a cloth's ground, its gold left out: what its colour is laid by (cloth_decor.js)."""
    a = np.asarray(Image.open(HERE / f"{name}.jpg").convert("RGB"), float) / 255
    a = np.where(a <= .04045, a / 12.92, ((a + .055) / 1.055) ** 2.4) @ np.array([.2126, .7152, .0722])
    f = HERE / f"{name}_metal.jpg"
    w = 1 - np.clip(np.asarray(Image.open(f).convert("L"), float) / 217, 0, 1) if f.exists() else np.ones_like(a)
    return round(float((a * w).sum() / w.sum()), 4)


def main(borders, cloths):
    a, art = np.asarray(Image.open(borders).convert("RGB")), {"borders": {}, "cloths": {}}
    h = len(a) / 8
    for k, name in enumerate(BORDERS):
        s = a[round(k * h) + 3:round((k + 1) * h) - 3]
        r, e = repeat(s, 1)
        art["borders"][name] = {"ratio": round(r.shape[1] / r.shape[0], 3)}
        maps(r, name, (1024, 128))
        print(name, r.shape, "seam", round(e, 1))
    a = np.asarray(Image.open(cloths).convert("RGB"))
    q = len(a) // 2
    for k, name in enumerate(CLOTHS):
        s = a[(k // 2) * q + 3:(k // 2 + 1) * q - 3, (k % 2) * q + 3:(k % 2 + 1) * q - 3]
        r, e = repeat(s, 1)
        r, e2 = repeat(r, 0)
        art["cloths"][name] = {"ratio": round(r.shape[1] / r.shape[0], 3)}
        maps(r, name, (768, 768))
        art["cloths"][name]["mean"] = ground(name)
        print(name, r.shape, "seams", round(e, 1), round(e2, 1))
    (HERE / "art.json").write_text(json.dumps(art, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:3])