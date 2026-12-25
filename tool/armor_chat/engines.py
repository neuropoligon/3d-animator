"""Who answers in the improvement step's chat: Claude Code or Codex (the programs of this computer, the user's
subscriptions) or a model of OpenRouter (paid by the request). One question = text and pictures -> text.

They only look and answer: Claude runs without tools, Codex in a read-only sandbox in an empty folder. The app builds."""
import base64
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1]
if str(TOOL) not in sys.path:
    sys.path.insert(0, str(TOOL))

import refgen as R  # noqa: E402

LIMIT = 1500   # seconds for one answer
OPENROUTER_MODEL = "anthropic/claude-opus-5.6"
HIDE = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class Refused(RuntimeError):
    """key: a text of finish_lang; detail: what the program said"""

    def __init__(self, key, detail=""):
        super().__init__(f"{key}: {detail}")
        self.key, self.detail = key, str(detail)[-600:]


def claude_exe():
    for p in (shutil.which("claude"), Path.home() / ".local" / "bin" / "claude.exe"):
        if p and Path(p).is_file():
            return str(p)
    return None


def available(cfg):
    return {"claude": bool(claude_exe()), "codex": bool(R.codex_exe()), "openrouter": bool(cfg.get("openrouter_key"))}


def signed_out():
    """the programs that are here but not signed in (asked of themselves; one that does not say is taken as signed in)"""
    out = []
    for name, exe, args in (("claude", claude_exe(), ["auth", "status"]), ("codex", R.codex_exe(), ["login", "status"])):
        if not exe:
            continue
        try:
            r = subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", env=_clean_env(), timeout=15, creationflags=HIDE)
        except (OSError, subprocess.TimeoutExpired):
            continue
        said = (r.stdout + r.stderr).lower().replace(" ", "")
        if '"loggedin":false' in said or "notloggedin" in said:
            out.append(name)
    return out


def _mime(p):
    return "image/" + {"jpg": "jpeg"}.get(Path(p).suffix.lower().lstrip("."), Path(p).suffix.lower().lstrip(".") or "png")


def _clean_env():
    """without the marks of a Claude session this server may have been started from: the new one is its own"""
    if "CLAUDECODE" not in os.environ:
        return dict(os.environ)
    keep = ("OAUTH", "GIT_BASH", "USE_", "API_KEY", "AUTH", "CONFIG_DIR")
    return {k: v for k, v in os.environ.items()
            if not (k == "CLAUDECODE" or k in ("CLAUDE_PID", "ANTHROPIC_BASE_URL") or k.startswith(("CLAUDE_CODE_", "CLAUDE_AGENT_")) and not any(w in k for w in keep))}


def ask_claude(system, text, pictures, work, model=None):
    exe = claude_exe()
    if not exe:
        raise Refused("noClaude")
    content = []
    for title, p in pictures:
        content += [{"type": "text", "text": title + ":"},
                    {"type": "image", "source": {"type": "base64", "media_type": _mime(p), "data": base64.b64encode(Path(p).read_bytes()).decode()}}]
    content.append({"type": "text", "text": text})
    rules = Path(work) / "rules.txt"
    rules.write_text(system, encoding="utf-8")
    cmd = [exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--tools", "", "--strict-mcp-config",
           "--setting-sources", "", "--disable-slash-commands", "--no-session-persistence", "--system-prompt-file", str(rules),
           "--model", model or "opus"]
    r = subprocess.run(cmd, input=json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n", capture_output=True,
                       text=True, encoding="utf-8", errors="replace", cwd=str(work), env=_clean_env(), timeout=LIMIT, creationflags=HIDE)
    last = None
    for line in (r.stdout or "").splitlines():
        try:
            m = json.loads(line)
        except ValueError:
            continue
        if isinstance(m, dict) and m.get("type") == "result":
            last = m
    if last and not last.get("is_error") and last.get("result"):
        return last["result"], {}
    said = (last or {}).get("result") or r.stderr or r.stdout or ""
    low = str(said).lower()
    raise Refused("claudeLogin" if any(w in low for w in ("log in", "login", "authenticat", "api key", "oauth")) else
                  "limitOver" if any(w in low for w in ("limit reached", "usage limit", "rate limit", "hit your limit")) else "aiFailed", said)


def ask_codex(system, text, pictures, work, model=None):
    exe = R.codex_exe()
    if not exe:
        raise Refused("noCodex")
    room = Path(work) / "codex"
    room.mkdir(exist_ok=True)
    out = room / f"_{int(time.time() * 1000)}.txt"
    cmd = [exe, "exec", "--skip-git-repo-check", "--ephemeral", "--sandbox", "read-only", "-C", str(room), "-o", str(out),
           "-c", 'model_reasoning_effort="high"']   # (reading coordinates off a drawing takes looking)
    for _, p in pictures:
        cmd += ["--image", str(p)]
    names = "\n".join(f"Picture {i + 1}: {title}." for i, (title, _) in enumerate(pictures))
    ask = system + "\n\nDo not run any commands and do not read or write files: look at the attached pictures and answer.\n\n" + names + "\n\n" + text
    said = ""
    for m in [model] if model else R._codex_models():
        r = subprocess.run(cmd + (["-m", m] if m else []) + ["-"], input=ask, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=LIMIT, creationflags=HIDE)
        got = out.read_text(encoding="utf-8", errors="replace").strip() if out.exists() else ""
        out.unlink(missing_ok=True)
        if got:
            return got, {}
        said = (r.stderr or "") + (r.stdout or "")
        if not ("model_not_found" in said or "model is not supported" in said):
            break
        R._codex_refused.add(m)
    low = said.lower()
    raise Refused("codexLogin" if "login" in low or "not signed in" in low else "limitOver" if "usage limit" in low or "rate limit" in low else "aiFailed", said)


def ask_openrouter(system, text, pictures, work, model=None):
    import sf3d_tool as T
    key = T.load_config().get("openrouter_key")
    if not key:
        raise Refused("noRouter")
    model = model or OPENROUTER_MODEL
    names = "\n".join(f"Picture {i + 1}: {title}." for i, (title, _) in enumerate(pictures))
    try:
        m = R._or_call(key, model, system + "\n\n" + names + "\n\n" + text, [p for _, p in pictures], False, timeout=LIMIT)
    except RuntimeError as e:
        raise Refused("aiFailed", e) from None
    got = m.get("content")
    if isinstance(got, list):
        got = "".join(x.get("text", "") for x in got if isinstance(x, dict))
    if not got:
        raise Refused("aiFailed", "empty answer")
    return got, {"cost": R.spent(model).get("last")}


ASK = {"claude": ask_claude, "codex": ask_codex, "openrouter": ask_openrouter}


def ask(engine, system, text, pictures, work, model=None):
    """-> (the answer's text, {cost: dollars} when it is paid by the request)"""
    try:
        return ASK[engine](system, text, pictures, work, model)
    except subprocess.TimeoutExpired:
        raise Refused("aiSlow") from None
    except OSError as e:
        raise Refused("aiFailed", e) from None
