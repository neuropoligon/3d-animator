import numpy as np, cv2
from surface import blur


# //#GPT: detect compact pits and convex caps, then verify the surrounding material in 3D.
def candidates(s):
    z = s.z
    # Close the scan's single-column seam before measuring local contrast.
    z = np.maximum(z, np.minimum(np.roll(z, 1, 1), np.roll(z, -1, 1)))
    bg = cv2.morphologyEx(z, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (33, 33)))
    high = blur(z - bg, 1.3)
    g = blur(s.gray, 1)
    low = (g < 46) & (g < blur(g, 12) * 0.63)
    chroma = np.ptp(s.rgb, axis=2).astype("f")
    marks = blur(chroma, 1) - blur(chroma, 16)
    for mode, mask in [
        ("pit", low),
        ("cap", marks > 20),
        ("cap", g - blur(g, 9) > 18),
        ("cap", (high > 1.8) & (high < 18)),
    ]:
        contours, _ = cv2.findContours(mask.astype("uint8"), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        for contour in contours:
            area = cv2.contourArea(contour)
            if not 44 < area < 890:
                continue
            (x, y), (a, b), _ = cv2.fitEllipse(contour)
            if not (a > 5 and b / a < 2.35 and 0.71 < area / (np.pi * a * b / 4) < 1.17):
                continue
            if 4 * np.pi * area / cv2.arcLength(contour, True) ** 2 < 0.46:
                continue
            r = np.sqrt(area / np.pi)
            if min(x, y, s.width - x, s.height - y) < r * 2:
                continue
            if s.record["mirrored"] and x < 719:
                continue
            if s.record["mirrored"] and abs(x - 720) < r * 0.5:
                x = 720
            dirs = np.linspace(0, 2 * np.pi, 40, endpoint=False)
            xx = np.cos(dirs)
            yy = np.sin(dirs)

            def circle(f):
                return (np.rint(y + yy * r * f).astype(int), np.rint(x + xx * r * f).astype(int))

            factor = 1.95 if mode == "pit" else 1.48
            idx = circle(factor)
            if not s.ok[idx].all():
                continue
            ring = s.xyz(idx[1], idx[0], z[idx]).T
            center = ring.mean(0)
            _, sing, R = np.linalg.svd(ring - center, full_matrices=False)
            if sing[2] / sing[1] > (0.36 if mode == "pit" else 0.28) or sing[1] / sing[0] < 0.42:
                continue
            n = R[2]
            if n @ (center - s.center) < 0:
                n = -n
            idx0 = circle(0.27)
            top = s.xyz(idx0[1], idx0[0], z[idx0]).T
            height = np.median((top - center) @ n)
            rad = np.median(np.linalg.norm(ring - center, axis=1)) / factor
            lum = np.median(g[idx0]) - np.median(g[idx])
            if mode == "cap" and not (
                0.075 < height / rad < 1.4
                and (lum > 17 or np.mean(abs(s.rgb[idx0].mean(0) - s.rgb[idx].mean(0))) > 22)
            ):
                continue
            if mode == "pit" and (lum > -24 or height > rad * 0.15):
                continue
            yield dict(
                mode=mode,
                x=x,
                y=y,
                r=r,
                rad=rad,
                h=height,
                lum=lum,
                n=n.copy(),
                center=center,
                base=s.rgb[idx].mean(0),
                color=s.rgb[idx0].mean(0),
            )


def find(s):
    raw = []
    for a in candidates(s):
        if not any(np.hypot(a["x"] - b["x"], a["y"] - b["y"]) < max(a["r"], b["r"]) * 1.45 for b in raw):
            raw.append(a)
    found = []
    for a in raw:
        group = [
            b
            for b in raw
            if b["mode"] == a["mode"]
            and 0.59 < b["rad"] / a["rad"] < 1.7
            and np.linalg.norm(a["center"] - b["center"]) < a["rad"] * 20
            and np.linalg.norm(a["color"] - b["color"]) < 90
        ]
        if len(group) >= 3 and (a["mode"] == "pit" or a["lum"] > 20 and a["r"] > 6.5):
            a["radius"] = 0.4 * a["rad"] + 0.6 * np.median([b["rad"] for b in group])
            found.append(a)
    return found
