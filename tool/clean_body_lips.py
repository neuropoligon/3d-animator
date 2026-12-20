"""The lips' colour for a clean body (clean_body_bare.py): where the template keeps its OWN lips (the mouth zone) the
generated model's texture does not fit, so the bake leaves a plain skin colour there. A front picture of the face is
repainted round the mouth and laid back into the texture.

    python clean_body_lips.py render <out dir> <model.glb> <face.png>         the flat front picture (Blender, Workbench)
    python clean_body_lips.py codex <face.png> <reference.png> <out.png> [who="an old, grim game goblin"] [model=<a Codex model>]
        the mouth repainted by ChatGPT through Codex (the user's own plan: the two pictures LEAVE the machine - ask first)
    python clean_body_lips.py paint <out dir> <face.png> <repainted.png> <painted dir>
        -> <painted dir>/maps/{color,normal,orm}.png, shell.npz, landmarks.json, bare.txt, paint_check.jpg;
        then  clean_body_bare.py glb <painted dir> <out.glb>

<out dir> is clean_body_bare's (shell.npz, maps/, landmarks.json). The frame is taken from the markup: its middle 0.045
of the height above the mouth's mark, 0.232 of the height across. Any picture of that frame may be laid in (painted
by hand as well). The picture is first brought onto the render (an affine fit by ECC on everything BUT the mouth:
image models shift and rescale a little) and its tone matched on the skin round the mouth; then every texel of the
mouth zone that the front view sees takes the picture's colour, fading out to the zone's rim. Normal and roughness
stay as they were (flat there).
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

import clean_body as cb
import clean_body_bare as bc

PROMPT = (
    "The FIRST attached picture is a flat, unlit texture render (orthographic front view) of the head of {who}. "
    " Around the mouth the texture is missing: there is a blank flat band where the lips should be. "
    "Repaint ONLY the mouth area, from just under the nose down to just above the chin: natural closed lips for this "
    "character - thin, a little darker and more brownish than the skin, a clean dark lip line with downturned corners, a "
    "subtle philtrum, soft creases at the mouth corners, in the same painted style and skin colour as the rest of the face. "
    "The SECOND picture is the original sculpt, only as a reference for the mouth's character and expression (do not copy "
    "its position or proportions). Keep everything else of the FIRST picture EXACTLY as it is: the same framing and size "
    "(1024x1024), every feature at the same place, the same dark background, the same flat unlit colours - no added "
    "lighting, highlights or shadows, no changes to the eyes, nose, ears, forehead, neck or clothes.")


def face_view(src):
    """(at, size) of the face's frame from the out dir's markup"""
    m = json.loads((Path(src) / "landmarks.json").read_text(encoding="utf-8"))
    h, c = float(m["height"]), m["face"]["mouth_c"]
    return [0.0, c[1] + .045 * h, .05 * h / .947], .232 * h


def render(src, glb, png):
    import sf3d_paths as _P
    at, size = face_view(src)
    r = subprocess.run([_P.blender(), "-b", "-P", str(Path(__file__).resolve().parent / "blender_clean_body.py"), "--", "face",
                        str(Path(glb).resolve()), str(Path(png).resolve()), "at=" + ",".join(f"{v:.5f}" for v in at), f"size={size:.5f}"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    if "FACE_OK" not in r.stdout:
        raise RuntimeError("the face render failed: " + (r.stdout + r.stderr)[-500:])
    return Path(png)


def codex(face, reference, out, who="a game character", model=""):
    """the mouth repainted by ChatGPT through Codex (refgen.codex_image). `model`: a Codex model for this call only
    (refgen's own call has no such flag; a machine whose Codex config names a model its plan does not hold needs it)"""
    import refgen
    out = Path(out)
    prompt = PROMPT.format(who=who)
    if not model:
        return refgen.codex_image(prompt, [face, reference], out, timeout=900)
    full = (f"Generate ONE image with your image generation tool and save it as the PNG file \"{out}\". "
            "Do not write or run any other code and do not change any other files. "
            "When done, reply with the full path of the saved file only.\n\n" + prompt)
    last = out.parent / "_codex_last.txt"
    cmd = [refgen.codex_exe(), "exec", "--skip-git-repo-check", "--ephemeral", "--sandbox", "workspace-write", "-C", str(out.parent),
           "-m", model, "-o", str(last), "--image", str(face), "--image", str(reference), "-"]
    r = subprocess.run(cmd, input=full, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    if not out.exists():
        raise RuntimeError("Codex saved no picture: " + (r.stderr or "")[-400:])
    return out


def paint(src, render_p, paint_p, out):
    import cv2
    from PIL import Image
    src, out = Path(src), Path(out)
    AT, SIZE = face_view(src)
    (out / "maps").mkdir(parents=True, exist_ok=True)
    if (src / "bare.txt").exists():                   # (the model whose own ears and feet the clean one wears)
        shutil.copy(src / "bare.txt", out / "bare.txt")
    t = cb.Template(cb.template_file())
    z = np.load(src / "shell.npz")
    V, vi, uv, tris = z["V"], z["vi"], z["uv"], z["tris"]
    scale = np.full(len(V), .1)                       # (the caps' and the lip line's own vertices: inside the zone)
    scale[:len(t.V)] = bc.own_mouth(t)
    sv = z["feet_seam_v"] if "feet_seam_v" in z else np.zeros(0, int)
    nv0 = int(sv[sv >= len(t.V)].min()) if (sv >= len(t.V)).any() else len(V)      # (vertices put into the seams of the model's own ears and feet come after the shell's)
    caps = np.arange(len(t.V), nv0 - bc.SPINE)
    scale[caps] = 1.0                                 # (the eyes' caps are not the mouth)
    scale[nv0:] = 1.0                                 # (nor are the seams' vertices)
    blend = np.clip((.9 - scale) / .6, 0, 1)

    ren = np.asarray(Image.open(render_p).convert("RGB"), np.float32) / 255
    H, W = ren.shape[:2]
    pic = np.asarray(Image.open(paint_p).convert("RGB").resize((W, H), Image.LANCZOS), np.float32) / 255


    def to_px(P):
        return np.c_[(P[:, 0] - AT[0]) / SIZE * W + W / 2, H / 2 - (P[:, 1] - AT[1]) / SIZE * H]


    # the mouth in the picture: the zone's vertices seen from the front
    zone_px = to_px(V[blend > 0])
    x0, y0, x1, y1 = (int(v) for v in (*np.floor(zone_px.min(0)), *np.ceil(zone_px.max(0))))
    keep = np.ones((H, W), np.uint8)
    keep[max(y0 - 6, 0):y1 + 6, max(x0 - 6, 0):x1 + 6] = 0
    g0, g1 = (cv2.cvtColor((a * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY) for a in (ren, pic))
    warp = np.eye(2, 3, dtype=np.float32)
    cc, warp = cv2.findTransformECC(g0, g1, warp, cv2.MOTION_AFFINE, (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 300, 1e-7), keep, 5)
    pic = cv2.warpAffine(pic, warp, (W, H), flags=cv2.INTER_LINEAR + cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
    # tone: the skin round the mouth must come out as it is in the render
    ring = np.zeros((H, W), bool)
    ring[max(y0 - 40, 0):y1 + 40, max(x0 - 40, 0):x1 + 40] = True
    ring[max(y0 - 4, 0):y1 + 4, max(x0 - 4, 0):x1 + 4] = False
    ring &= ren.sum(2) > .6                           # (not the background)
    gain = ren[ring].mean(0) / np.maximum(pic[ring].mean(0), 1e-6)
    pic = np.clip(pic * gain, 0, 1)
    off = np.abs(pic - ren)[ring].mean()

    col_im = Image.open(src / "maps" / "color.png").convert("RGB")
    N = col_im.size[0]
    col = np.asarray(col_im, np.float32) / 255
    P3, T2 = V[vi], uv * N
    painted = np.zeros((N, N), bool)
    pts, wts, pix = [], [], []
    for tri in tris[(blend[vi[tris]] > 0).any(1)]:
        a, b, c = T2[tri]
        n3 = np.cross(P3[tri[1]] - P3[tri[0]], P3[tri[2]] - P3[tri[0]])
        if n3[2] <= .25 * np.linalg.norm(n3):
            continue                                  # (turned away from the front view)
        lo = np.floor(np.minimum(np.minimum(a, b), c)).astype(int); hi = np.ceil(np.maximum(np.maximum(a, b), c)).astype(int)
        xs, ys = np.meshgrid(np.arange(lo[0], hi[0] + 1), np.arange(lo[1], hi[1] + 1))
        q = np.c_[xs.ravel() + .5, ys.ravel() + .5]
        den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(den) < 1e-9:
            continue
        l0 = ((b[1] - c[1]) * (q[:, 0] - c[0]) + (c[0] - b[0]) * (q[:, 1] - c[1])) / den
        l1 = ((c[1] - a[1]) * (q[:, 0] - c[0]) + (a[0] - c[0]) * (q[:, 1] - c[1])) / den
        l2 = 1 - l0 - l1
        m = (l0 >= -.02) & (l1 >= -.02) & (l2 >= -.02)
        if not m.any():
            continue
        L = np.c_[l0, l1, l2][m]
        pts.append(L @ P3[tri]); wts.append(L @ blend[vi[tri]]); pix.append(np.c_[xs.ravel()[m], ys.ravel()[m]])
    pts, wts, pix = np.concatenate(pts), np.concatenate(wts), np.concatenate(pix)
    ok = (pix[:, 0] >= 0) & (pix[:, 0] < N) & (pix[:, 1] >= 0) & (pix[:, 1] < N) & (wts > 0)
    pts, wts, pix = pts[ok], wts[ok], pix[ok]
    # seen from the front: nothing of the model in front of the texel (the nose hangs over the upper lip)
    T, _, _ = cb.rays(np.c_[pts[:, :2], np.full(len(pts), 1.0)], np.tile([0, 0, -1.0], (len(pts), 1)), V, vi[tris])
    seen = np.isfinite(T) & (np.abs((1.0 - T) - pts[:, 2]) < .0012)
    pts, wts, pix = pts[seen], wts[seen], pix[seen]
    xy = to_px(pts).astype(np.float32)
    samp = cv2.remap(pic, xy[:, 0].reshape(-1, 1), xy[:, 1].reshape(-1, 1), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).reshape(-1, 3)
    k = (wts * wts * (3 - 2 * wts))[:, None]
    col[pix[:, 1], pix[:, 0]] = col[pix[:, 1], pix[:, 0]] * (1 - k) + samp * k
    Image.fromarray((np.clip(col, 0, 1) * 255 + .5).astype(np.uint8)).save(out / "maps" / "color.png", optimize=True)
    for n in ("normal.png", "orm.png"):
        shutil.copy2(src / "maps" / n, out / "maps" / n)
    shutil.copy2(src / "shell.npz", out / "shell.npz")
    if (src / "landmarks.json").exists():
        shutil.copy2(src / "landmarks.json", out / "landmarks.json")
    chk = np.concatenate([ren, pic, np.abs(pic - ren) * 4], axis=1)[max(y0 - 120, 0):y1 + 120]
    Image.fromarray((np.clip(chk, 0, 1) * 255).astype(np.uint8)).save(out / "paint_check.jpg", quality=88)
    return {"ecc": round(float(cc), 4), "shift_px": [round(float(warp[0, 2]), 2), round(float(warp[1, 2]), 2)], "scale": round(float(np.sqrt(abs(np.linalg.det(warp[:, :2])))), 4),
                       "tone_gain": [round(float(g), 3) for g in gain], "skin_off_after": round(float(off), 4), "texels": int(len(pix)), "hidden_by_the_nose": int((~seen).sum())}


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    opt = dict(a.split("=", 1) for a in sys.argv[2:] if "=" in a and not Path(a).exists())
    pos = [a for a in sys.argv[2:] if a.split("=", 1)[0] not in opt]
    if cmd == "render" and len(pos) == 3:
        print("FACE_OK", render(*pos))
    elif cmd == "codex" and len(pos) == 3:
        print("CODEX_OK", codex(*pos, who=opt.get("who", "a game character"), model=opt.get("model", "")))
    elif cmd == "paint" and len(pos) == 4:
        print("PAINT_OK", paint(*pos))
    else:
        sys.exit(__doc__)
