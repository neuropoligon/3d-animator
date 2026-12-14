# Visual outfit QA: ID renders of the fitting room and the three counts (body visible, background holes, pieces).
#   python tool/cloth_fix_qa_visual.py --project <wardrobe project> --out <dir> \
#          --clips Idle,Walk,Run,BowAim,BowShoot --frames 0,11 --angles 0,80,180,280 [--outer cuirass_leather]
import argparse, json, math, shutil, subprocess
from tempfile import TemporaryDirectory
from pathlib import Path
import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = Path(__file__).resolve().parent
PROBE = ROOT / "godot" / "sf3d_qa_probe.gd"


def cfg() -> dict:
    return json.loads((ROOT / "config.json").read_text(encoding="utf-8-sig"))


# //#GPT: count only isolated patches surrounded by the selected outer layer.
def regions(mask):
    labels, count = ndimage.label(mask)
    sizes = np.bincount(labels.ravel())
    boxes = ndimage.find_objects(labels, count)
    return [{"xywh": [x.start, y.start, x.stop - x.start, y.stop - y.start], "pixels": int(sizes[i])}
            for i, (y, x) in enumerate(boxes, 1) if sizes[i] >= 4]


# //#GPT: distinguish intentionally exposed skin from islands inside a closed outline.
def measure(path: Path) -> dict:
    a = np.array(Image.open(path).convert("RGB"))
    cyan = (a[:, :, 0] < 40) & (a[:, :, 1] > 200) & (a[:, :, 2] > 200)
    mag = (a[:, :, 0] > 200) & (a[:, :, 1] < 40) & (a[:, :, 2] > 200)
    r, g, b = a.transpose(2, 0, 1)
    green = (r < 40) & (g > 200) & (b < 40)
    yellow = (r > 200) & (g > 200) & (b < 40)
    blue = (r < 40) & (g < 40) & (b > 200)
    pieces = ((r > 200) & (g < 40) & (b < 40)) | green | yellow | blue
    lab, n = ndimage.label(mag)
    edge = set(lab[0, :]) | set(lab[-1, :]) | set(lab[:, 0]) | set(lab[:, -1])
    outer = np.isin(lab, [x for x in edge if x])
    holes = mag & ~outer
    inside = ndimage.binary_fill_holes(green, structure=np.ones((3, 3))) & ~green
    masks = {"skin_inside": cyan & inside, "inner_inside": yellow & inside, "background_inside": mag & inside}
    return {"body": int(cyan.sum()), "pieces": int(pieces.sum()), "holes": int(holes.sum()),
            "outer_px": int(green.sum()), "inner_px": int(yellow.sum()), "lining_px": int(blue.sum()),
            **{k: int(v.sum()) for k, v in masks.items()},
            "regions": {k: regions(v) for k, v in dict(masks, holes=holes).items()}}


# //#GPT: capture to fresh paths so old images can never make a failed render pass.
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--clips", default="Idle,Walk,Run,BowAim,BowShoot")
    ap.add_argument("--frames", default="0")
    ap.add_argument("--angles", default="0,80,180,280")
    ap.add_argument("--ratio", type=float, default=0.6)
    ap.add_argument("--outer", default="")
    ap.add_argument("--inner", default="")
    ap.add_argument("--joint", default="Spine1")
    ap.add_argument("--lining", action="store_true")
    ap.add_argument("--novolume", action="store_true")
    a = ap.parse_args()
    if a.inner and (not a.outer or a.inner == a.outer):
        ap.error("--inner requires a different --outer")
    if not math.isfinite(a.ratio) or a.ratio <= 0:
        ap.error("invalid distance ratio")
    flags = [f"--{k}" for k in ("lining", "novolume") if getattr(a, k)]
    c = cfg()
    project = Path(a.project)
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    script = project / "sf3d_qa_probe.gd"
    if not script.exists() or script.read_bytes() != PROBE.read_bytes():
        shutil.copy2(PROBE, script)
    rows, errors = [], []
    for clip in [x for x in a.clips.split(",") if x]:
        for frame in [int(x) for x in a.frames.split(",") if x]:
            for yaw in [float(x) for x in a.angles.split(",") if x]:
                if not math.isfinite(yaw) or Path(clip).name != clip or ":" in clip:
                    ap.error("invalid clip or angle")
                stem = f"{clip}_{frame:03d}_{str(yaw).removesuffix('.0')}"
                png, normal = out / (stem + ".png"), out / (stem + "_view.png")
                row = {"clip": clip, "frame": frame, "seconds": frame / 30, "yaw": yaw, "joint": a.joint,
                       "ratio": a.ratio, "outer": a.outer, "inner": a.inner}
                args = [c["godot_exe"], "--path", str(project), "--resolution", "1000x800", "--position", "-2400,-1000",
                        "--audio-driver", "Dummy", "--script", "res://sf3d_qa_probe.gd", "--"]
                with TemporaryDirectory(dir=out) as tmp:
                    ids, view = Path(tmp) / "id.png", Path(tmp) / "view.png"
                    args.extend([str(ids), clip, str(frame), str(yaw), str(a.ratio), a.outer, a.inner,
                                 a.joint, str(view), *flags])
                    try:
                        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                           timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                        if r.returncode or not ids.is_file() or not view.is_file() or "ERROR:" in r.stderr:
                            raise RuntimeError((r.stdout + r.stderr)[-600:] or f"Missing capture, exit {r.returncode}")
                        m = measure(ids)
                        ids.replace(png)
                        view.replace(normal)
                    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
                        errors.append(dict(row, error=str(exc)))
                        print("FAILED", errors[-1], flush=True)
                        continue
                review = [k for k in ("skin_inside", "inner_inside", "background_inside") if m[k] >= 16]
                if m["holes"] > 500:
                    review.append("enclosed_background")
                if a.outer and not m["outer_px"]:
                    review.append("outer_not_visible")
                row.update(png=str(png), view=str(normal), review=review, **m)
                rows.append(row)
                print(row, flush=True)
    report = {"project": str(project), "outer": a.outer, "rows": rows,
              "flags": flags, "errors": errors, "inner": a.inner,
              "bad": bool(errors) or not rows or any(r["review"] for r in rows)}
    (out / "qa_visual.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("QA_VISUAL", out / "qa_visual.json", "rows", len(rows), flush=True)
    if errors or not rows:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
