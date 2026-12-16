"""Identify the wide, thick section of a fused waist band in GLB rest coordinates."""
import json
import logging
from pathlib import Path


# //#GPT: angular overrides survive retessellation. Zero width explicitly disables the rigid arc.
def validate(value):
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("on belt")
    angle, width = value.get("angle"), value.get("width")
    if type(angle) is not int or type(width) is not int or not (-180 <= angle <= 180 and 0 <= width <= 90):
        raise ValueError("belt angle / width")
    return {"angle": angle, "width": width}


# //#GPT: ignore UV duplicates and require both thickness and height to reject ordinary bends.
def detect(vertices):
    import numpy as np
    v = np.unique(np.round(vertices, 6), axis=0)
    if len(v) < 72 or not np.isfinite(v).all():
        return {}
    x, y, z = v.T
    cx, cz = (float((a.min()+a.max())/2) for a in (x, z))
    x, z = x-cx, z-cz
    r = np.hypot(x, z)
    bins = np.floor(np.degrees(np.arctan2(x, z))/10).astype(int) % 36
    h, depth, outer = np.zeros((3, 36))
    for k in range(36):
        take = bins == k
        if take.sum() >= 3:
            h[k], depth[k], outer[k] = np.ptp(y[take]), np.ptp(r[take]), r[take].max()
    if np.count_nonzero(h) < 28 or not outer.max():
        return {}
    wide = h > 1.22*np.median(h[h > 0])
    thick = depth > 1.12*np.median(depth)
    runs = []
    for i in range(36):
        if not wide[i] or wide[i-1]:
            continue
        n = 1
        while n < 36 and wide[(i+n) % 36]:
            n += 1
        idx = np.arange(i, i+n) % 36
        if 2 <= n <= 8 and thick[idx].mean() >= .5:
            runs.append((float(h[idx].mean()), n, i))
    angle = width = 0
    if runs:
        _, n, start = max(runs)
        angle = (start*10 + n*5 + 180) % 360 - 180
        width = n*10 - 6
    return dict(cx=cx, cz=cz, angle=angle, width=width,
                outline=np.round(outer/outer.max(), 3).tolist())


# //#GPT: preserve only valid explicit settings when a procedural belt is regenerated.
def settings(fit):
    if not fit.exists():
        return {}
    value = validate(json.loads(fit.read_bytes()).get("buckle"))
    return {"buckle": value} if value is not None else {}


# //#GPT: Separate generated straps and hardware before measuring the arc. A side pouch
# extends well past the waist and biases both the centre and the thickest sector.
def generated_profile(doc, parts):
    import numpy as np
    from wear_belt_fit import components
    slots = {}
    for part in parts:
        index = part["p"].get("material")
        if index is None:
            continue
        slot = doc["materials"][index].get("name", "").lower().split(".")[0].split("_")[-1]
        if slot in ("strap", "detail"):
            slots.setdefault(slot, []).append(part)
    if not slots.get("strap") or not slots.get("detail"):
        return {}
    for part in slots["strap"]:
        for group in components(part):
            band = part["V"][group]
            if len(band) < 72:
                continue
            width, height, depth = np.ptp(band, axis=0)
            if min(width, depth) < 2*height or height <= 0:
                continue
            auto = detect(band)
            if not auto:
                continue
            detail = np.vstack([p["V"] for p in slots["detail"]])
            middle = (band[:, 1].min()+band[:, 1].max())*.5
            near = detail[np.abs(detail[:, 1]-middle) < height*.8]
            if len(near) < 12:
                continue
            angle = np.arctan2(near[:, 0]-auto["cx"], near[:, 2]-auto["cz"])
            mean = np.angle(np.exp(1j*angle).mean())
            offsets = np.degrees(np.angle(np.exp(1j*(angle-mean))))
            span = int(np.ceil(np.ptp(offsets)))+2
            if 5 <= span <= 70 and np.ptp(near[:, 1]) >= height*.6:
                centre = np.degrees(mean)+(offsets.min()+offsets.max())*.5
                return dict(auto, angle=(round(float(centre))+180)%360-180, width=span)
    return {}


# //#GPT: the editor and wardrobe use the same result, including manual corrections.
def profile(path: Path):
    try:
        import glb_edit
        doc, _, parts = glb_edit.load(path)
        auto = generated_profile(doc, parts) or detect(glb_edit.joined(parts)[0])
        manual = settings(path.with_suffix(".fit.json")).get("buckle")
        return {"auto": auto, "manual": manual}
    except (OSError, KeyError, ValueError, TypeError, IndexError, ImportError) as exc:
        logging.warning("Belt profile %s: %s", path, exc)
        return {"auto": {}, "manual": None}


# //#GPT: send resolved parameters only, without UI or detection logic, to Godot.
def resolved(path):
    data = profile(path)
    auto = data["auto"]
    params = data["manual"] or auto
    if not params.get("width") or not auto:
        return {}
    return {"angle": params["angle"], "width": params["width"], "cx": auto["cx"], "cz": auto["cz"]}
