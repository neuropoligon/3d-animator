"""A movement by its description («Character → Animations → By description»): a phrase -> several takes on the character
-> the chosen one is his clip.

    phrase, any language --(ask)--> one English sentence for the model
    --(kmd-encode, once a phrase)--> its numbers --(kmd-sample-embedding, once a take)--> joints' turns, 30 a second
    --(cut_loop, for a clip that goes round)--> --(blender_text_motion.py)--> FBX with Mixamo's bone names
    --(blender_retarget_fbx.py, as any Mixamo clip)--> the character

The model is NVIDIA's Kimodo (SOMA-RP, weights under the NVIDIA Open Model License: commercial use allowed), run by
kimodo.cpp on the graphics card over Vulkan (kimodo-install.ps1). It knows people only, no fingers and no objects in the
hands, up to 10 s a clip.

A kept clip: Animations/ByText/<name>.fbx + <name>.json (the phrases, loop, in place). The fitting room and the clip
editor show the folder as the block «By description» for every character; the clips put onto one character are his
<stem>_text.glb, beside <stem>_fbx.glb.
"""
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np

import sf3d_paths as _P

ROOT = Path(__file__).resolve().parent
CLIPS = Path(os.environ.get("SF3D_TEXT_CLIPS") or ROOT.parent / "Animations" / "ByText")   # (the variable: a test's own place)
MODEL = "models/kimodo-soma-rp-v1.1-f32.gguf"
ENCODER = "Llama-3-Kimodo-Q8_0.gguf"
FILES = ["build/kmd-encode.exe", "build/kmd-sample-embedding.exe", MODEL, "tokenizer.gguf", ENCODER, "scripts/export_bvh.py"]
FPS, JOINTS = 30, 30
WIDTH = 9 + 12 * JOINTS          # numbers a frame the sampler starts from
STEPS = 100
LONGEST, LOOP_SECONDS = 10.0, 6.0
HIDE = getattr(subprocess, "CREATE_NO_WINDOW", 0)
QUIET = HIDE | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)

# phrases tried and looked at: (id, Russian, English label, the prompt, seconds, loop, in place)
BOOK = json.loads((ROOT / "text_motion_book.json").read_text(encoding="utf-8"))


class Refused(RuntimeError):
    """key: a text of web.tm_*; detail: what the program said"""

    def __init__(self, key, detail=""):
        super().__init__(f"{key}: {detail}" if detail else key)
        self.key, self.detail = key, str(detail)[-500:]


def home() -> Path:
    return Path(_P.get("kimodo_dir"))


def missing() -> list:
    return [f for f in FILES if not (home() / f).is_file()]


# ---------------------------------------------------------------- the phrase
RULES = """You turn a short description of a movement, written in any language, into the prompt of a text-to-motion model \
trained on captured human motion. Answer with the prompt only, in English: one sentence in the present tense, at most 30 \
words, that begins with "A person" (an adjective is fine: "A drunk person").
Say what the body does: legs, arms, torso, direction, speed. Keep to the one or two actions described and keep every \
detail given (which hand, which side). A goblin, a guard, a mage or a monster is "a person". No scenery, no clothes, no \
camera, no other people."""
SHOTS = [("Раненый хромает, держится за живот",
          "An injured person limps forward slowly, dragging one leg and holding their stomach with one hand."),
         ("гоблин мощно бьёт мечом сверху",
          "A person raises both arms overhead and performs a powerful two-handed downward sword chop, stepping forward.")]
WHO = ("goblin|orc|troll|monster|creature|demon|skeleton|zombie|mage|wizard|sorcerer|witch|guard|guardsman|knight|warrior|"
       "soldier|fighter|archer|hero|heroine|character|figure|villager|peasant|human|merchant|thief|rogue|bandit|king|queen")


def is_english(text: str) -> bool:
    return not re.search(r"[^\x00-\x7f‘’“”–—…]", text or "")


def tidy(text: str) -> str:
    """One sentence as the model was taught: about «a person»."""
    s = re.sub(r"<think>.*?</think>", " ", text or "", flags=re.S)
    s = next((x.strip() for x in s.strip().splitlines() if x.strip()), "")
    s = re.sub(r"^(prompt|answer)\s*:\s*", "", s, flags=re.I).strip().strip("\"'`*“”").strip()
    s = re.sub(rf"^(an?|the)\s+((?:[\w-]+\s+){{0,3}}?)(?:{WHO})\b", lambda m: _article(m.group(2)) + "person", s, flags=re.I)
    if s and not re.match(r"(an?|the|two|someone|somebody)\s", s, flags=re.I):
        s = "A person " + s[0].lower() + s[1:]
    s = s[:1].upper() + s[1:]
    return s if not s or s[-1] in ".!?" else s + "."


def _article(adj: str) -> str:
    adj = adj.strip().lower()
    return ("An " if adj[:1] in "aeiou" else "A ") + adj + " " if adj else "A "


def translators(cfg: dict) -> list:
    """Who can put the phrase into English here, the first is the usual one."""
    from armor_chat import engines as EN
    out = ["local"] if _P.get("llama_server_exe", cfg) and _P.get("llm_model", cfg) else []
    have = EN.available(cfg)
    return out + [k for k in ("claude", "codex", "openrouter") if have.get(k)]


def _ask_local(text: str, cfg: dict) -> str:
    """A small language model on the processor (llama.cpp's server, started for one question): the card stays free."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = subprocess.Popen([_P.get("llama_server_exe", cfg), "-m", _P.get("llm_model", cfg), "--host", "127.0.0.1", "--port", str(port),
                          "-ngl", "0", "-t", str(max(2, (os.cpu_count() or 4) // 2)), "-c", "2048", "--no-webui", "--jinja",
                          "--reasoning-budget", "0"], env=dict(os.environ, CUDA_VISIBLE_DEVICES="-1"),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=QUIET)
    url, t = f"http://127.0.0.1:{port}", time.time()
    try:
        while True:
            try:
                with urllib.request.urlopen(url + "/health", timeout=2) as r:
                    if r.status == 200:
                        break
            except OSError:
                pass
            if p.poll() is not None or time.time() - t > 180:
                raise Refused("tm_llm_failed", f"llama-server: {p.poll()}")
            time.sleep(.3)
        talk = [{"role": "system", "content": RULES}]
        for a, b in SHOTS:
            talk += [{"role": "user", "content": a}, {"role": "assistant", "content": b}]
        ask = {"messages": talk + [{"role": "user", "content": text}], "temperature": .2, "max_tokens": 90,
               "chat_template_kwargs": {"enable_thinking": False}}
        req = urllib.request.Request(url + "/v1/chat/completions", json.dumps(ask).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=180) as r:
            return json.load(r)["choices"][0]["message"]["content"] or ""
    except (OSError, KeyError, ValueError) as e:
        raise Refused("tm_llm_failed", e) from None
    finally:
        p.kill()
        p.wait()


def translate(text: str, cfg: dict, work: Path, engine: str = "") -> str:
    """The phrase as the model's prompt. A phrase of the book is taken as it was tried; English goes in as it is."""
    text = " ".join((text or "").split())
    if not text:
        raise Refused("tm_no_phrase")
    for b in BOOK:
        if text.casefold().rstrip(".") in (b["ru"].casefold(), b["en"].casefold()):
            return b["prompt"]
    if is_english(text):
        return tidy(text)
    can = translators(cfg)
    engine = engine if engine in can else (can[0] if can else "")
    if not engine:
        raise Refused("tm_no_translator")
    if engine == "local":
        said = _ask_local(text, cfg)
    else:
        from armor_chat import engines as EN
        work.mkdir(parents=True, exist_ok=True)
        shots = "\n".join(f"{a} -> {b}" for a, b in SHOTS)
        try:
            said = EN.ask(engine, RULES + "\n\nExamples:\n" + shots, text, [], work)[0]
        except EN.Refused as e:
            raise Refused("tm_llm_failed", e) from None
    out = tidy(said)
    if len(out) < 12 or not is_english(out):
        raise Refused("tm_llm_failed", said)
    return out


# ---------------------------------------------------------------- the model
def _kimodo(exe: str, *args):
    root = home()
    env = dict(os.environ, KIMODO_BACKEND="vulkan", KIMODO_TEXT_LAYER_CHUNK="8",
               PATH=str(root / "build" / "bin") + os.pathsep + os.environ.get("PATH", ""))
    r = subprocess.run([str(root / "build" / exe), *map(str, args)], cwd=str(root), env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=1800, creationflags=QUIET)
    if r.returncode:
        raise Refused("tm_failed", (r.stderr or r.stdout).strip() or f"{exe}: {r.returncode}")


def encode(prompt: str, folder: Path) -> Path:
    """The prompt's numbers, kept by its text: reading the 8 GB encoder is most of the time."""
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / (hashlib.sha1(prompt.encode()).hexdigest()[:16] + ".f32")
    if not out.exists():
        txt, tmp = out.with_suffix(".txt"), out.with_suffix(".tmp")
        txt.write_text(prompt, encoding="utf-8")
        _kimodo("kmd-encode.exe", ENCODER, txt, tmp)
        tmp.replace(out)
    return out


def sample(emb: Path, seed: int, frames: int, folder: Path):
    """One take: (the hips' place F x 3, the joints' own turns F x 30 x 4 as x y z w); Y up, facing +Z, metres."""
    folder.mkdir(parents=True, exist_ok=True)
    noise = folder / "noise.f32"
    np.random.default_rng(seed).standard_normal(frames * WIDTH).astype("<f4").tofile(noise)
    _kimodo("kmd-sample-embedding.exe", MODEL, emb, noise, frames, STEPS, folder)
    noise.unlink(missing_ok=True)
    pos = np.fromfile(folder / "root_positions.f32", "<f4").reshape(-1, 3).astype(float)
    rot = np.fromfile(folder / "local_rotations_xyzw.f32", "<f4").reshape(-1, JOINTS, 4).astype(float)
    if len(pos) != frames or len(rot) != frames or not (np.isfinite(pos).all() and np.isfinite(rot).all()):
        raise Refused("tm_failed", f"{len(pos)} frames of {frames}")
    return pos, rot


# ---------------------------------------------------------------- a clip that goes round
def _mul(a, b):
    ax, ay, az, aw = np.moveaxis(a, -1, 0)
    bx, by, bz, bw = np.moveaxis(b, -1, 0)
    return np.stack([aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz], -1)


def _yaw(a):
    a = np.asarray(a, float)
    return np.stack([np.zeros_like(a), np.sin(a / 2), np.zeros_like(a), np.cos(a / 2)], -1)


def _heading(q):   # the turn about the vertical in a root's turn (its twist)
    return np.unwrap(2 * np.arctan2(q[:, 1], q[:, 3]))


def _spin(p, a):   # points turned about the vertical
    c, s = np.cos(a), np.sin(a)
    return np.stack([c * p[:, 0] + s * p[:, 2], p[:, 1], -s * p[:, 0] + c * p[:, 2]], -1)


def _mix(a, b, w):   # between two turns, the short way
    b = np.where((a * b).sum(-1, keepdims=True) < 0, -b, b)
    q = a * (1 - w) + b * w
    return q / np.linalg.norm(q, axis=-1, keepdims=True)


def cut_loop(pos, rot, least=.9, blend=8):
    """The stretch of a take that goes round best: it ends as it begins (poses and their speeds), its last frames led into
    the ones before its beginning. Its travel is taken out evenly, the sway stays; the last frame is the first again.
    Returns (pos, rot, how far apart its ends were, 0 = the same)."""
    rot = rot / np.linalg.norm(rot, axis=-1, keepdims=True)
    F, h = len(pos), _heading(rot[:, 0])
    local = rot.copy()
    local[:, 0] = _mul(_yaw(-h), rot[:, 0])                    # facing one way all along
    go = _spin(np.gradient(pos, axis=0), -h)                   # the hips' speed as the body sees it
    for j in range(JOINTS):                                    # one sign along a joint's turns
        s = np.sign((local[1:, j] * local[:-1, j]).sum(-1))
        local[1:, j] *= np.cumprod(np.where(s == 0, 1, s))[:, None]
    pose = np.concatenate([local.reshape(F, -1), pos[:, 1:2] * 2], 1)
    look = np.concatenate([pose, np.gradient(pose, axis=0) * 6, go * 10], 1)
    k, short = blend, int(least * FPS)
    busy = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(pose, axis=0), axis=1))])
    mean = max(busy[-1] / (F - 1), 1e-9)
    best = None
    for a in range(k, F - short):
        ends = np.arange(a + short, F)
        far = np.linalg.norm(look[ends] - look[a], axis=1) - .06 * (ends - a) / F   # (alike: the longer one)
        far += np.maximum(0, .8 - (busy[ends] - busy[a]) / (ends - a) / mean)         # (not a pause where the body hardly moves)
        i = int(far.argmin())
        if best is None or far[i] < best[0]:
            best = (float(far[i]), a, int(ends[i]))
    if best is None:
        raise Refused("tm_too_short")
    _, a, b = best
    apart = float(np.linalg.norm(pose[b] - pose[a]))
    t = np.arange(a - k, b + 1)
    # the way and the turn over the stretch taken out evenly: at b it is where it was at a
    h2 = h[t] - h[a] - (h[b] - h[a]) * (t - a) / (b - a)
    r = local[t].copy()
    r[:, 0] = _mul(_yaw(h2), local[t, 0])
    # (the way as the body walks it, step by step in its own facing: a curved path becomes a straight one, then none)
    step = np.zeros((len(t), 3))
    step[1:] = np.cumsum(_spin(np.diff(pos[t], axis=0), -h[t][:-1]), axis=0)
    step -= step[k]
    step -= np.outer((t - a) / (b - a), step[-1])
    step[:, 1] = pos[t, 1]
    p = step
    w = ((np.arange(k) + 1) / (k + 1))
    w = (w * w * (3 - 2 * w))
    r[-1 - k:-1] = _mix(r[-1 - k:-1], r[:k], w[:, None, None])
    p[-1 - k:-1] = p[-1 - k:-1] * (1 - w[:, None]) + p[:k] * w[:, None]
    r, p = r[k:], p[k:]
    r[-1], p[-1] = r[0], p[0]
    return p, r, apart


# ---------------------------------------------------------------- Blender
def _blender(cfg: dict, script: str, *args, good: str):
    r = subprocess.run([cfg.get("blender_exe") or _P.blender(cfg), "-b", "--factory-startup", "-P", str(ROOT / script), "--", *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800, creationflags=HIDE)
    said = (r.stdout or "") + (r.stderr or "")
    if good not in said:
        bad = [x for x in said.splitlines() if "Error" in x or "Traceback" in x]
        raise Refused("tm_failed", bad[-1] if bad else said)


def to_fbx(cfg: dict, takes: list, job: Path):
    """[(positions, turns, fbx path)] -> the FBX files, one Blender for all"""
    rows = []
    for i, (pos, rot, fbx) in enumerate(takes):
        npz = job.with_name(f"{job.stem}_{i}.npz")
        np.savez(npz, pos=pos, rot=rot)
        Path(fbx).unlink(missing_ok=True)
        rows.append({"npz": str(npz), "fbx": str(fbx)})
    job.write_text(json.dumps({"skeleton": str(home() / "scripts"), "clips": rows}), encoding="utf-8")
    _blender(cfg, "blender_text_motion.py", job, good="TEXT_MOTION_DONE")
    for r in rows:
        Path(r["npz"]).unlink(missing_ok=True)
    job.unlink(missing_ok=True)


def onto(cfg: dict, rigged: Path, clips: dict, out: Path):
    """clips: {name: {fbx, loop, inplace}} put onto the character's skeleton -> out (GLB with its mesh, + .json)"""
    out.parent.mkdir(parents=True, exist_ok=True)
    mapf, tmp = out.with_name(out.stem + ".map.json"), out.with_name(out.stem + ".new.glb")
    mapf.write_text(json.dumps({n: {"name": n, **c} for n, c in clips.items()}, ensure_ascii=False), encoding="utf-8")
    try:
        _blender(cfg, "blender_retarget_fbx.py", rigged, tmp, mapf, good="RETARGET_GLB")
        Path(str(tmp) + ".json").replace(str(out) + ".json")
        tmp.replace(out)
    finally:
        mapf.unlink(missing_ok=True)
        tmp.unlink(missing_ok=True)
        Path(str(tmp) + ".json").unlink(missing_ok=True)


# ---------------------------------------------------------------- a draft: the takes of one phrase on one character
def draft_dir(cfg: dict, who: str) -> Path:
    return Path(cfg["work_dir"]) / "text_motion" / (re.sub(r"[^\w-]+", "_", who).strip("_") or "character")


def draft(cfg: dict, who: str) -> dict | None:
    d = draft_dir(cfg, who)
    try:
        s = json.loads((d / "draft.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return s if (d / "takes.glb").exists() and s.get("takes") else None


def make(cfg: dict, rigged: Path, who: str, ask: dict, say) -> dict:
    """ask: {text, en, seconds, loop, place, takes, more, engine}. say(key, *args): a line of progress.
    more: other takes of the draft's phrase, beside the ones it has"""
    if missing():
        raise Refused("tm_not_installed")
    d = draft_dir(cfg, who)
    d.mkdir(parents=True, exist_ok=True)
    old = draft(cfg, who) if ask.get("more") else None
    if old:
        s = old
    else:
        text = " ".join(str(ask.get("text") or "").split())[:400]
        en = " ".join(str(ask.get("en") or "").split())[:400]
        if not en:
            say("tm_s_words")
            en = translate(text, cfg, d / "ask", str(ask.get("engine") or ""))
        elif not is_english(en):
            raise Refused("tm_not_english")
        loop = bool(ask.get("loop"))
        sec = LOOP_SECONDS if loop else min(LONGEST, max(1.0, float(ask.get("seconds") or 3)))
        s = {"text": text or en, "en": en, "seconds": sec, "loop": loop, "place": loop or bool(ask.get("place")), "takes": []}
    say("tm_s_phrase", s["en"])
    emb = encode(s["en"], Path(cfg["work_dir"]) / "text_motion" / "_phrases")
    n = min(6, max(1, int(ask.get("takes") or 3)))
    first = max((t["seed"] for t in s["takes"]), default=0) + 1
    made, rows = [], []
    for i, seed in enumerate(range(first, first + n)):
        say("tm_s_take", i + 1, n)
        pos, rot = sample(emb, seed, int(round(s["seconds"] * FPS)), d / "raw")
        apart = None
        if s["loop"]:
            pos, rot, apart = cut_loop(pos, rot)
        fbx = d / f"take_{int(time.time() * 1000)}_{seed}.fbx"
        rows.append((pos, rot, fbx))
        made.append({"seed": seed, "name": f"take_{seed}", "fbx": fbx.name, "frames": len(pos), "apart": apart})
    shutil.rmtree(d / "raw", ignore_errors=True)
    say("tm_s_body")
    to_fbx(cfg, rows, d / "job.json")
    s["takes"] += made
    onto(cfg, rigged, {t["name"]: {"fbx": str(d / t["fbx"]), "loop": s["loop"], "inplace": s["place"]} for t in s["takes"]}, d / "takes.glb")
    s["when"] = time.time()
    (d / "draft.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    keep = {t["fbx"] for t in s["takes"]}
    for f in d.glob("take_*.fbx"):   # (the last phrase's takes)
        if f.name not in keep:
            f.unlink(missing_ok=True)
    return s


# ---------------------------------------------------------------- the clips kept
_LAT = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюя", "a b v g d e e zh z i y k l m n o p r s t u f h ts ch sh sch - y - e yu ya".split()))


def slug(text: str, most=32) -> str:
    s = "".join(_LAT.get(c, c).replace("-", "") if c in _LAT else c for c in (text or "").lower())
    words, out = [w for w in re.split(r"[^a-z0-9]+", s) if w], ""
    for w in words:
        if out and len(out) + 1 + len(w) > most:
            break
        out = f"{out}_{w}" if out else w[:most]
    return out or "clip"


def library() -> list:
    """The kept clips: [{name, text, label, en, loop, inplace, path}]; label: the phrase, with the clip's name where
    several takes of one phrase are kept"""
    out = []
    for f in sorted(CLIPS.glob("*.fbx")) if CLIPS.is_dir() else []:
        try:
            s = json.loads(f.with_suffix(".json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            s = {}
        out.append({"name": f.stem, "text": s.get("text") or f.stem, "en": s.get("en") or "", "loop": bool(s.get("loop")),
                    "inplace": bool(s.get("inplace", True)), "path": str(f)})
    said = [c["text"] for c in out]
    for c in out:
        c["label"] = c["text"] if said.count(c["text"]) == 1 or c["text"] == c["name"] else f"{c['text']} ({c['name']})"
    return out


def on_character(glb: Path) -> list:
    """The names of the clips a character's <stem>_text.glb holds"""
    try:
        m = json.loads(Path(str(glb) + ".json").read_text(encoding="utf-8"))
        return [c["name"] for c in m] if glb.exists() else []
    except (OSError, ValueError, KeyError, TypeError):
        return []


def rebuild(cfg: dict, rigged: Path, glb: Path, names: list) -> list:
    """The character's file made of these clips of the library (none: the file goes)"""
    lib = {c["name"]: c for c in library()}
    use = {n: {"fbx": lib[n]["path"], "loop": lib[n]["loop"], "inplace": lib[n]["inplace"]} for n in dict.fromkeys(names) if n in lib}
    if use:
        onto(cfg, rigged, use, glb)
    else:
        glb.unlink(missing_ok=True)
        Path(str(glb) + ".json").unlink(missing_ok=True)
    return list(use)


def keep(cfg: dict, rigged: Path, who: str, glb: Path, take: str, name: str = "") -> dict:
    """A take of the draft into the library and onto the character"""
    s = draft(cfg, who)
    t = next((x for x in (s or {}).get("takes", []) if x["name"] == take), None)
    src = draft_dir(cfg, who) / t["fbx"] if t else None
    if not t or not src.exists():
        raise Refused("tm_no_take")
    base = slug(name or s["text"])
    n, i = base, 2
    while (CLIPS / f"{n}.fbx").exists():
        n, i = f"{base}_{i}", i + 1
    CLIPS.mkdir(parents=True, exist_ok=True)
    side = CLIPS / f"{n}.json"
    try:
        shutil.copyfile(src, CLIPS / f"{n}.fbx")
        side.write_text(json.dumps({"source": "text", "model": Path(MODEL).stem, "text": s["text"], "en": s["en"], "seed": t["seed"],
                                    "loop": s["loop"], "inplace": s["place"], "frames": t["frames"], "fps": FPS}, ensure_ascii=False, indent=1),
                        encoding="utf-8")
        have = rebuild(cfg, rigged, glb, on_character(glb) + [n])
    except Exception:   # (nothing half kept)
        (CLIPS / f"{n}.fbx").unlink(missing_ok=True)
        side.unlink(missing_ok=True)
        raise
    return {"name": n, "clips": have}


if __name__ == "__main__":   # python text_motion.py "<phrase>": what it would ask the model for
    import sf3d_tool as T
    c = T.load_config()
    print("missing:", missing() or "nothing", "| translators:", translators(c))
    if len(sys.argv) > 1:
        print(translate(sys.argv[1], c, Path(c["work_dir"]) / "text_motion" / "_ask", *sys.argv[2:3]))
