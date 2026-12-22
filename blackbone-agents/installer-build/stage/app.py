"""BlackBone Agents - desktop manager for Agency Agents (Kilo Code / Cline / Roo Code / Claude Code ...)."""
import itertools, base64, importlib.util, io, json, os, random, re, shutil, subprocess, sys, threading, time, uuid, wave, webbrowser, zipfile, urllib.request, urllib.error
from pathlib import Path

VERSION = "1.0.0"
HOME = Path.home() / ".blackbone-agents"
CFG_FILE = HOME / "config.json"
CHATS_FILE = HOME / "chats.json"
BUNDLED = Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "agents"
KOKORO = HOME / "kokoro"
_KB = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
KFILES = {"kokoro-v1.0.onnx": _KB + "kokoro-v1.0.onnx", "voices-v1.0.bin": _KB + "voices-v1.0.bin"}
LANGS = {"a": "en-us", "b": "en-gb", "e": "es", "f": "fr-fr", "h": "hi", "i": "it", "j": "ja", "p": "pt-br", "z": "cmn"}
VOICES = {"if_sara": "Sara - Italian (F)", "im_nicola": "Nicola - Italian (M)", "af_heart": "Heart - English US (F)",
          "af_bella": "Bella - English US (F)", "af_nicole": "Nicole - English US (F)", "am_michael": "Michael - English US (M)",
          "am_adam": "Adam - English US (M)", "bf_emma": "Emma - English UK (F)", "bm_george": "George - English UK (M)",
          "ef_dora": "Dora - Spanish (F)", "ff_siwis": "Siwis - French (F)", "pf_dora": "Dora - Portuguese (F)"}
UI = Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "ui" / "index.html"

TARGETS = {
    "kilo":      {"label": "Kilo Code",   "dir": ".kilo/agents"},
    "kilocode":  {"label": "Kilo Code (legacy folder)", "dir": ".kilocode/agents"},
    "kilomodes": {"label": "Kilo Code custom modes", "dir": ".kilocodemodes", "file": True},
    "cline":     {"label": "Cline",       "dir": ".clinerules"},
    "roo":       {"label": "Roo Code",    "dir": ".roo/rules"},
    "continue":  {"label": "Continue",    "dir": ".continue/rules"},
    "claude":    {"label": "Claude Code", "dir": ".claude/agents"},
    "opencode":  {"label": "OpenCode",    "dir": ".opencode/agent"},
}

PROVIDERS = {
    "openai":     {"label": "OpenAI",            "base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini"},
    "anthropic":  {"label": "Anthropic",         "base_url": "https://api.anthropic.com", "model": "claude-sonnet-5-5"},
    "gemini":     {"label": "Google Gemini",     "base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "model": "gemini-2.0-flash"},
    "nvidia":     {"label": "NVIDIA (build.nvidia.com)", "base_url": "https://integrate.api.nvidia.com/v1", "model": ""},
    "kilo":       {"label": "Kilo Gateway",      "base_url": "https://api.kilo.ai/api/gateway", "model": "auto-free"},
    "openrouter": {"label": "OpenRouter",        "base_url": "https://openrouter.ai/api/v1", "model": "openai/gpt-4o-mini"},
    "groq":       {"label": "Groq",              "base_url": "https://api.groq.com/openai/v1", "model": "llama-3.3-70b-versatile"},
    "ollama":     {"label": "Ollama (local)",    "base_url": "http://localhost:11434/v1", "model": "qwen2.5-coder:7b"},
    "custom":     {"label": "Custom (OpenAI-compatible)", "base_url": "", "model": ""},
}

DEFAULT = {
    "provider": "openai", "base_url": PROVIDERS["openai"]["base_url"], "api_key": "", "model": "gpt-4o-mini",
    "library": str(HOME / "library"),
    "repo_zip": "https://codeload.github.com/msitarzewski/agency-agents/zip/refs/heads/main",
    "default_target": "kilo", "voice": "if_sara", "speak": True, "projects": [], "packs": {}, "recent": [],
    "chat_folders": [], "keys": {}, "parallel": 2, "max_steps": 100, "perm": "ask", "cmd_timeout": 120,
}

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".idea", ".next",
             ".mypy_cache", ".pytest_cache", ".blackbone-backup"}
MAX_OUT = 60000          # max characters a single tool result may return
MAX_STEPS = 100          # default max tool-call rounds per answer (Settings: "Max steps")
def _P(**props):
    return {"type": "object",
            "properties": {k: {a: b for a, b in v.items() if a != "opt"} for k, v in props.items()},
            "required": [k for k, v in props.items() if not v.get("opt")]}


def _S(d, opt=False):
    return {"type": "string", "description": d, "opt": opt}


def _I(d):
    return {"type": "integer", "description": d, "opt": True}


TOOLS = [
    {"name": "list_dir", "write": False, "description": "List the files and sub-folders of a folder. Use '.' for the top level.",
     "parameters": _P(path=_S("Folder path, e.g. 'myproject/src'"))},
    {"name": "read_file", "write": False, "description": "Read a text file (optionally only a range of lines).",
     "parameters": _P(path=_S("File path"), start_line=_I("First line (1-based)"), end_line=_I("Last line"))},
    {"name": "search_files", "write": False, "description": "Case-insensitive text search across the files of a folder. Returns file:line: text.",
     "parameters": _P(query=_S("Text to look for"), path=_S("Folder to search in (default: all folders)", True))},
    {"name": "write_file", "write": True, "description": "Create a file or fully overwrite it with the given content (parent folders are created). The old version is backed up.",
     "parameters": _P(path=_S("File path"), content=_S("Complete new content of the file"))},
    {"name": "replace_in_file", "write": True, "description": "Replace one exact piece of text in an existing file. 'old' must appear exactly once. Best for small edits.",
     "parameters": _P(path=_S("File path"), old=_S("Exact existing text"), new=_S("Replacement text"))},
    {"name": "run_command", "write": True, "description": "Run one shell command (PowerShell on Windows, bash elsewhere) in an attached folder, e.g. build, test, git, npm. Returns the output and exit code. The user may refuse it.",
     "parameters": _P(command=_S("The command line"), cwd=_S("Folder to run in, e.g. 'myproject' or 'myproject/app' (default: the first editable folder)", True))},
]
TOOL_CAT = {"list_dir": "read", "read_file": "read", "search_files": "read", "write_file": "edit", "replace_in_file": "edit", "run_command": "cmd"}
_DANGER = re.compile(r"rm\s+-[a-z]*r[a-z]*f?[a-z]*\s+(/|~|\*|\$HOME)(\s|$)|format\s+[a-z]:|mkfs|:\(\)\s*\{|shutdown|Remove-Item[^|;]*-Recurse[^|;]*\s[A-Za-z]:\\?\s*($|;|\|)|\bdel\s+/[sq][^&|;]*\s[A-Za-z]:\\?\s*($|&|;)", re.I)

# live run state: events shown in the chat (reasoning, tool cards) and answers to approval prompts
RUNS = {}
_VER = itertools.count(1)


def _emit(run, **ev):
    if not run:
        return None
    r = RUNS.setdefault(run, {"ev": [], "ans": {}, "t": time.time()})
    ev["i"], ev["v"] = len(r["ev"]), next(_VER)
    r["ev"].append(ev)
    if len(RUNS) > 40:
        for k in sorted(RUNS, key=lambda k: RUNS[k]["t"])[:-30]:
            RUNS.pop(k, None)
    return ev


def _touch(ev):
    if ev is not None:
        ev["v"] = next(_VER)


def _split_think(content, reasoning=""):
    """(answer, reasoning): reasoning comes from a separate field or from <think>...</think> inside the text."""
    content = content or ""
    rs = reasoning if isinstance(reasoning, str) else ""
    found = re.findall(r"<think>(.*?)</think>", content, re.S)
    if found:
        rs = (rs + "\n" + "\n".join(found)).strip()
        content = re.sub(r"<think>.*?</think>", "", content, flags=re.S).strip()
    return content, rs.strip()


def _note(text, kind="reasoning"):
    """Show reasoning / intermediate text of the current run in the chat."""
    if text and text.strip():
        _emit(getattr(_TL, "run", None), type=kind, text=text.strip()[:6000])


KILO_AUTO = "kilo-auto/free"   # Kilo Gateway's own Auto Free model id
AUTO = "auto-free"        # special model name: rotate through the free models of the provider
AUTO_ROUNDS = 40          # how many times Auto Free waits for a limit to end and tries again
_TL = threading.local()   # model that answered the last request of this thread
_BAD_ID = re.compile(r"embed|rerank|whisper|tts|guard|moderation|image|diffusion|speech|audio", re.I)


class _NoTools(Exception):
    pass


FM = re.compile(r"^---\s*\r?\n(.*?)\r?\n---\s*\r?\n?(.*)$", re.S)
SYSTEM = ("You write agent definition files for AI coding assistants (Kilo Code, Cline, Roo Code, Claude Code). "
          "A file is Markdown with a YAML frontmatter block (name, description, optional model/tools/color) followed by "
          "the agent's instructions. Return ONLY the complete file content, with no code fences and no commentary.")


def safe(fn):
    def w(self, *a, **k):
        try:
            r = fn(self, *a, **k)
            return r if isinstance(r, dict) and "ok" in r else {"ok": True, "data": r}
        except Exception as e:
            return {"ok": False, "error": str(e)}
    w.__name__ = fn.__name__
    return w


def parse_meta(text):
    m = FM.match(text)
    meta = {}
    if m:
        for line in m.group(1).splitlines():
            if ":" in line and not line[0].isspace():
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip().strip("\"'")
    return meta


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "agent"


_GEN = {"n": 0}          # bumped by "Stop": every running request started before it gives up
class Cancelled(RuntimeError):
    pass


def _sleep(secs, gen):
    """Sleep in short slices so that Stop is felt within half a second."""
    end = time.time() + secs
    while time.time() < end:
        if _GEN["n"] != gen:
            raise Cancelled("Stopped")
        time.sleep(min(0.4, max(0.0, end - time.time())))


_WAIT = {"until": 0.0}   # when the provider rate limit is expected to end (read by the UI)
RETRY_CODES = (429, 503, 529)
MAX_RETRIES = 30         # rate limits: wait and retry for a long time (~30+ min) before giving up
MAX_RETRIES_OTHER = 6    # 503/529: shorter


def _retry_after(e, attempt):
    """Seconds to wait: the provider's Retry-After if given, else exponential backoff."""
    v = (e.headers.get("Retry-After") or "").strip() if e.headers else ""
    try:
        w = float(v)
    except ValueError:
        try:
            from email.utils import parsedate_to_datetime
            w = parsedate_to_datetime(v).timestamp() - time.time()
        except Exception:
            w = 3 * 2 ** min(attempt, 5)
    return min(max(w, 1.0), 90.0) + random.uniform(0, 1.5)


class KeyPool:
    """Remembers which API keys are cooling down after a rate limit / quota error."""
    def __init__(self):
        self.cool, self.lock = {}, threading.Lock()

    def pick(self, keys):
        """First key that is ready. If all are cooling: the one that is ready soonest, plus the seconds to wait."""
        now = time.time()
        with self.lock:
            for k in keys:
                if self.cool.get(k, 0) <= now:
                    return k, 0.0
            k = min(keys, key=lambda x: self.cool.get(x, 0))
            return k, self.cool[k] - now

    def bench(self, key, secs):
        with self.lock:
            self.cool[key] = max(self.cool.get(key, 0), time.time() + secs)

    def left(self, key):
        return max(0, int(self.cool.get(key, 0) - time.time() + 0.99))

    def others_ready(self, keys, key):
        now = time.time()
        return any(k != key and self.cool.get(k, 0) <= now for k in keys)


POOL = KeyPool()
AUTH_CODES = (401, 402, 403)   # bad key / no credit left: skip to another key if there is one


def http_post(url, headers, payload, keys=None, gen=None, fast=False):
    """POST JSON. `headers` is a function key -> dict. On a rate limit the next key is used at once;
    when every key is cooling down it waits (Retry-After) and tries again."""
    keys = [k for k in (keys or []) if k] or [""]
    data = json.dumps(payload).encode()
    gen = _GEN["n"] if gen is None else gen
    for attempt in range(MAX_RETRIES + 1):
        if _GEN["n"] != gen:
            raise Cancelled("Stopped")
        key, wait = POOL.pick(keys)
        if wait > 0 and fast:
            raise RuntimeError(f"HTTP 429: every key is cooling down ({int(wait)}s left)")
        if wait > 0:
            wait = min(wait, 90.0) + random.uniform(0, 1.5)
            _WAIT["until"] = max(_WAIT["until"], time.time() + wait)
            _sleep(wait, gen)
        h = {"Content-Type": "application/json", "User-Agent": "BlackBoneAgents/1.0", **headers(key)}
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=180) as r:
                out = json.load(r)
            if _GEN["n"] != gen:
                raise Cancelled("Stopped")
            return out
        except urllib.error.HTTPError as e:
            if e.code in RETRY_CODES and attempt < (MAX_RETRIES if e.code == 429 else MAX_RETRIES_OTHER):
                _TL.ra = _retry_after(e, attempt)
                if fast and not POOL.others_ready(keys, key):
                    _http_fail(e)
                POOL.bench(key, _TL.ra)
                continue
            if e.code in AUTH_CODES and POOL.others_ready(keys, key):
                POOL.bench(key, 3600)
                continue
            _http_fail(e)
        except urllib.error.URLError as e:
            raise RuntimeError(f"Connection failed: {e.reason}")


def _http_fail(e):
    hint = " — This model may no longer exist: open Settings, press “Load models” and pick a current one." if e.code in (404, 410) else ""
    if e.code == 429:
        hint = " — Rate limit still active after many retries. Lower “Agents at once” in Settings or try again later: your work so far is kept, write “continue”."
    raise RuntimeError(f"HTTP {e.code}: {e.read().decode(errors='replace')[:300]}{hint}")


def http_get(url, headers, keys=None):
    key = POOL.pick([k for k in (keys or []) if k] or [""])[0]
    req = urllib.request.Request(url, headers={"User-Agent": "BlackBoneAgents/1.0", **headers(key)})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read().decode(errors='replace')[:400]}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"Connection failed: {e.reason}")


class Api:
    def __init__(self):
        HOME.mkdir(parents=True, exist_ok=True)
        self._cfg = dict(DEFAULT)
        if CFG_FILE.exists():
            self._cfg.update(json.loads(CFG_FILE.read_text("utf-8")))
        K = self._cfg.get("keys") if isinstance(self._cfg.get("keys"), dict) else {}
        K = {p: ([v] if isinstance(v, str) else list(v)) for p, v in K.items()}
        if self._cfg.get("api_key") and self._cfg["api_key"] not in K.get(self._cfg["provider"], []):
            K.setdefault(self._cfg["provider"], []).insert(0, self._cfg["api_key"])
        self._cfg["keys"] = {p: [k for k in v if k] for p, v in K.items()}
        self._lib.mkdir(parents=True, exist_ok=True)
        self._wlock = threading.Lock()
        self._window = None
        self._k = None
        self._tts_lock = threading.Lock()
        self._dl = {"on": False, "pct": 0, "error": ""}
        self._seed()

    # ---------- helpers ----------
    @property
    def _lib(self):
        return Path(self._cfg["library"])

    def _seed(self, force=False):
        """Copy the bundled Agency Agents presets into the library (when empty, or on demand)."""
        if not BUNDLED.is_dir() or (not force and any(self._lib.rglob("*.md"))):
            return 0
        n = 0
        for p in BUNDLED.rglob("*.md"):
            d = self._lib / p.relative_to(BUNDLED)
            if force and d.exists():
                continue
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, d)
            n += 1
        return n

    @safe
    def restore_presets(self):
        return self._seed(force=True)

    def _save(self):
        CFG_FILE.write_text(json.dumps(self._cfg, indent=2), "utf-8")

    def _agent_path(self, rel):
        p = (self._lib / rel).resolve()
        if self._lib.resolve() not in p.parents:
            raise ValueError("Path outside the library")
        return p

    def _ask(self, system, user):
        return self._chat(system, [{"role": "user", "content": user}])

    def _keys(self):
        return list(self._cfg.get("keys", {}).get(self._cfg["provider"], []))

    def _sync_primary(self):
        k = self._keys()
        self._cfg["api_key"] = k[0] if k else ""

    def _ready(self):
        c = self._cfg
        if c["model"] == AUTO and c["provider"] != "anthropic":
            self._auto_target()
            return
        if c["provider"] != "ollama" and not self._keys():
            raise RuntimeError("Add an API key in Settings first.")
        if not c["model"]:
            raise RuntimeError("No model selected: open Settings and press \u201cLoad models\u201d.")

    def _auto_target(self):
        """Provider used by Auto Free: Kilo Gateway or OpenRouter. Any other provider switches to Kilo Gateway."""
        c = self._cfg
        prov = c["provider"] if c["provider"] in ("kilo", "openrouter") else "kilo"
        base = c["base_url"] if prov == c["provider"] else PROVIDERS[prov]["base_url"]
        keys = list(c.get("keys", {}).get(prov, []))
        if not keys:
            if prov != "kilo":
                raise RuntimeError("Auto Free needs an OpenRouter key: open the API Keys tab, add one (free account) and press Save & use.")
            keys = [""]   # Kilo Gateway: try without a key first (free models may not need one)
        return prov, base.rstrip("/"), keys

    def _free_models(self, prov, base, keys):
        """Free chat models (Kilo Gateway / OpenRouter mark them with pricing 0 or ':free')."""
        cache = getattr(self, "_fm", None)
        if cache and cache[0] == (prov, base) and time.time() - cache[1] < 600:
            return cache[2]
        d = http_get(base + "/models", lambda k: {"Authorization": "Bearer " + k} if k else {}, keys)
        out = []
        for m in d.get("data", []):
            mid, p = m.get("id", ""), m.get("pricing") or {}
            zero = bool(p) and all(str(p.get(k, "1")).strip() in ("0", "0.0", "0.00", "0.000000") for k in ("prompt", "completion"))
            if mid and (mid.endswith(":free") or zero) and not _BAD_ID.search(mid) and mid != AUTO:
                out.append((-(m.get("context_length") or 0), mid))
        out = [m for _, m in sorted(out)]
        if not out:
            raise RuntimeError("No free models found on " + base)
        self._fm = ((prov, base), time.time(), out)
        return out

    def _auto_free(self, payload, gen):
        """Try the free models one after the other: the last one that worked first, a failing one rests for a while.
        If every model is at its limit, wait for the soonest one and go again."""
        prov, base, keys = self._auto_target()
        cool = self.__dict__.setdefault("_mcool", {})
        good = getattr(self, "_good", None)
        last = None
        for rnd in range(AUTO_ROUNDS):
            try:
                cands = self._free_models(prov, base, keys)
            except RuntimeError:
                if prov != "kilo":
                    raise
                cands = []
            if prov == "kilo":   # Kilo's own Auto Free router first, then the free models one by one
                cands = [KILO_AUTO] + [m for m in cands if m != KILO_AUTO]
            if good in cands:
                cands = [good] + [m for m in cands if m != good]
            transient = False
            _TL.ra = 30
            for m in cands:
                if _GEN["n"] != gen:
                    raise Cancelled("Stopped")
                if cool.get(m, 0) > time.time():
                    continue
                try:
                    d = self._raw_post(dict(payload, model=m), gen, fast=True, target=(base, keys))
                    self._good, _TL.model = m, m
                    return d
                except Cancelled:
                    raise
                except RuntimeError as e:
                    last, es = e, str(e)
                    rl = "HTTP 429" in es or "HTTP 5" in es or "Connection failed" in es
                    transient = transient or rl
                    cool[m] = time.time() + (3600 if "HTTP 404" in es or "HTTP 410" in es else min(max(getattr(_TL, "ra", 30), 5), 120) if rl else 120)
            if not transient and last is not None and rnd == 0 and all(cool.get(m, 0) > time.time() for m in cands):
                break
            soon = min([cool.get(m, 0) for m in cands] + [time.time() + POOL.pick(keys)[1] + 1]) - time.time()
            w = min(max(soon, 2.0), 60.0)
            _WAIT["until"] = time.time() + w
            _sleep(w + random.uniform(0, 1.5), gen)
        if last is not None and ("HTTP 401" in str(last) or "HTTP 403" in str(last)) and not any(self._cfg.get("keys", {}).get(prov, [])):
            raise RuntimeError("Kilo Gateway wants an API key even for free models: open the API Keys tab, add your Kilo key (app.kilo.ai) and press Save & use.")
        raise last or RuntimeError("No free model answered.")

    def _api_post(self, payload, gen=None):
        if payload.get("model") == AUTO:
            return self._auto_free(payload, _GEN["n"] if gen is None else gen)
        return self._raw_post(payload, gen)

    def _raw_post(self, payload, gen=None, fast=False, target=None):
        c = self._cfg
        if target:
            base, keys = target
            return http_post(base + "/chat/completions", lambda k: {"Authorization": "Bearer " + k} if k else {}, payload, keys, gen, fast)
        base = c["base_url"].rstrip("/")
        if c["provider"] == "anthropic":
            return http_post(base + "/v1/messages", lambda k: {"x-api-key": k, "anthropic-version": "2023-06-01"}, payload, self._keys(), gen, fast)
        return http_post(base + "/chat/completions", lambda k: {"Authorization": "Bearer " + k}, payload, self._keys(), gen, fast)

    def _chat(self, system, messages):
        c = self._cfg
        self._ready()
        if c["provider"] == "anthropic" and c["model"] != AUTO:
            d = self._api_post({"model": c["model"], "max_tokens": 4096, "system": system, "messages": messages})
            txt, rs = _split_think("".join(b.get("text", "") for b in d.get("content", [])),
                                   "".join(b.get("thinking", "") for b in d.get("content", []) if b.get("type") == "thinking"))
            _note(rs)
            return txt
        d = self._api_post({"model": c["model"], "messages": [{"role": "system", "content": system}] + messages})
        m = d["choices"][0]["message"]
        txt, rs = _split_think(m.get("content") or "", m.get("reasoning_content") or m.get("reasoning") or "")
        _note(rs)
        return txt

    # ---------- state / settings ----------
    @safe
    def get_state(self):
        return {"cfg": self._cfg, "targets": TARGETS, "providers": PROVIDERS, "voices": VOICES, "version": VERSION}

    @safe
    def save_settings(self, values):
        old_lib = self._cfg["library"]
        self._cfg.update(values)
        if "api_key" in values:
            lst, new = self._keys(), str(values["api_key"]).strip()
            if new:
                if new in lst:
                    lst.remove(new)
                    lst.insert(0, new)
                elif lst:
                    lst[0] = new
                else:
                    lst = [new]
            else:
                lst = lst[1:]
            self._cfg.setdefault("keys", {})[self._cfg["provider"]] = lst
        self._sync_primary()
        Path(self._cfg["library"]).mkdir(parents=True, exist_ok=True)
        self._save()
        return {"ok": True, "lib_changed": old_lib != self._cfg["library"], "keys": self._cfg["keys"]}

    @safe
    def add_key(self, provider, key):
        key = str(key).strip()
        if not key:
            raise ValueError("Paste the key first")
        lst = self._cfg["keys"].setdefault(provider, [])
        if key not in lst:
            lst.append(key)
        self._sync_primary()
        self._save()
        return self._cfg["keys"]

    @safe
    def remove_key(self, provider, index):
        lst = self._cfg["keys"].get(provider, [])
        if 0 <= index < len(lst):
            lst.pop(index)
        self._sync_primary()
        self._save()
        return self._cfg["keys"]

    @safe
    def move_key_up(self, provider, index):
        lst = self._cfg["keys"].get(provider, [])
        if 0 < index < len(lst):
            lst[index - 1], lst[index] = lst[index], lst[index - 1]
        self._sync_primary()
        self._save()
        return self._cfg["keys"]

    @safe
    def key_status(self):
        """Seconds each saved key still has to cool down (0 = ready)."""
        return {p: [POOL.left(k) for k in v] for p, v in self._cfg["keys"].items()}

    # ---------- code editor (Code tab) ----------
    @safe
    def code_tree(self, path=""):
        """Entries of a folder for the file tree. '' lists the attached folders."""
        fl = self._folders()
        if not str(path).strip("/ "):
            return [{"name": f["alias"], "path": f["alias"], "dir": True, "write": f["write"], "root": True} for f in fl]
        fo, p = self._resolve(fl, path)
        if not p.is_dir():
            raise ValueError("Not a folder")
        out = []
        for c in sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
            if c.name in SKIP_DIRS:
                continue
            out.append({"name": c.name, "path": self._show(fo, c), "dir": c.is_dir(), "write": fo["write"]})
            if len(out) >= 500:
                break
        return out

    @safe
    def code_read(self, path):
        fo, p = self._resolve(self._folders(), path)
        if not p.is_file():
            raise ValueError("Not a file")
        if p.stat().st_size > 2_000_000:
            raise ValueError("File too large for the editor (over 2 MB)")
        if not self._is_text(p):
            raise ValueError("Binary file: cannot be shown as text")
        return {"text": p.read_text("utf-8", errors="replace"), "write": fo["write"], "mtime": p.stat().st_mtime}

    @safe
    def code_write(self, path, text, mtime=None, force=False):
        fl = self._folders()
        fo, p = self._resolve(fl, path, need_write=True)
        if len(text) > 2_000_000:
            raise ValueError("Content too large")
        if p.is_dir():
            raise ValueError("That path is a folder")
        if p.exists() and mtime is not None and not force and abs(p.stat().st_mtime - float(mtime)) > 0.001:
            return {"ok": False, "error": "CHANGED"}
        with self._wlock:
            self._backup(fo, p)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, "utf-8", newline="")
        return {"ok": True, "data": {"mtime": p.stat().st_mtime}}

    @safe
    def code_new(self, path, is_dir=False):
        fo, p = self._resolve(self._folders(), path, need_write=True)
        if p.exists():
            raise ValueError("Already exists")
        if is_dir:
            p.mkdir(parents=True)
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("", "utf-8")
        return self._show(fo, p)

    @safe
    def code_delete(self, path):
        """Delete a file or folder (a copy of a file goes to .blackbone-backup first)."""
        fo, p = self._resolve(self._folders(), path, need_write=True)
        if p == fo["root"]:
            raise ValueError("Cannot delete the folder itself")
        with self._wlock:
            if p.is_file():
                self._backup(fo, p)
                p.unlink()
            elif p.is_dir():
                dest = fo["root"] / ".blackbone-backup" / ("deleted-" + time.strftime("%Y%m%d-%H%M%S")) / p.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(p), str(dest))
        return True

    @safe
    def stop_chat(self):
        """Stop button: every running answer gives up (also while waiting for a rate limit)."""
        _GEN["n"] += 1
        _WAIT["until"] = 0.0
        return True

    # ---------- saved chats ----------
    def _chats(self):
        try:
            return json.loads(CHATS_FILE.read_text("utf-8"))
        except (OSError, ValueError):
            return []

    @safe
    def save_chat(self, chat):
        """chat = {id, title, agent, msgs}. Creates or updates a saved chat."""
        msgs = [{k: m.get(k) for k in ("role", "content", "agent", "log", "err", "model", "events") if m.get(k) not in (None, "", [], False)}
                for m in chat.get("msgs", []) if not m.get("pending")]
        if not msgs:
            return chat.get("id", "")
        cid = str(chat.get("id") or uuid.uuid4().hex[:12])
        first = next((m["content"] for m in msgs if m.get("role") == "user"), "Chat")
        item = {"id": cid, "title": (chat.get("title") or first).strip().replace("\n", " ")[:70], "agent": chat.get("agent", ""),
                "updated": int(time.time()), "msgs": msgs}
        lst = [c for c in self._chats() if c.get("id") != cid]
        lst.insert(0, item)
        CHATS_FILE.write_text(json.dumps(lst[:200], ensure_ascii=False), "utf-8")
        return cid

    @safe
    def list_chats(self):
        return [{k: c.get(k) for k in ("id", "title", "agent", "updated")} | {"count": len(c.get("msgs", []))} for c in self._chats()]

    @safe
    def load_chat(self, cid):
        return next(c for c in self._chats() if c.get("id") == cid)

    @safe
    def delete_chat(self, cid):
        CHATS_FILE.write_text(json.dumps([c for c in self._chats() if c.get("id") != cid], ensure_ascii=False), "utf-8")
        return True

    @safe
    def export_chat(self, cid, dest=None):
        """Write a chat as Markdown into `dest` (a folder; default: a Chats folder in your user folder)."""
        c = next(c for c in self._chats() if c.get("id") == cid)
        out = Path(dest) if dest else HOME / "exports"
        out.mkdir(parents=True, exist_ok=True)
        name = slug(c["title"])[:50] + ".md"
        lines = [f"# {c['title']}", ""]
        for m in c["msgs"]:
            who = "You" if m["role"] == "user" else (m.get("agent") or "Assistant")
            lines += [f"## {who}", "", m.get("content", ""), ""]
            if m.get("log"):
                lines += ["<details><summary>Activity</summary>", "", *[f"- {l}" for l in m["log"]], "", "</details>", ""]
        (out / name).write_text("\n".join(lines), "utf-8")
        return str(out / name)

    # ---------- Kilo Code custom modes ----------
    def _write_kilo_modes(self, rels, project):
        """Write the agents as Kilo Code custom modes into <project>/.kilocodemodes (YAML).
        Existing modes of yours are kept when PyYAML is installed; otherwise the old file is saved as .bak."""
        f = Path(project) / ".kilocodemodes"
        modes = []
        for rel in rels:
            text = self._agent_path(rel).read_text("utf-8", errors="replace")
            meta = parse_meta(text)
            fm = FM.match(text)
            body = (fm.group(2) if fm else text).strip()
            modes.append({"slug": "bb-" + slug(meta.get("name", rel))[:40], "name": meta.get("name", rel),
                          "roleDefinition": body, "whenToUse": meta.get("description", ""),
                          "groups": ["read", "edit", "command", "browser", "mcp"]})
        keep = []
        if f.exists():
            try:
                import yaml
                old = (yaml.safe_load(f.read_text("utf-8")) or {}).get("customModes", [])
                mine = {m["slug"] for m in modes}
                keep = [m for m in old if isinstance(m, dict) and m.get("slug") not in mine]
            except Exception:
                shutil.copy2(f, str(f) + ".bak")
        j = lambda v: json.dumps(v, ensure_ascii=False)   # JSON strings/lists are valid YAML
        out = ["customModes:"]
        for m in keep + modes:
            out.append(f"  - slug: {j(m['slug'])}")
            for k in ("name", "roleDefinition", "whenToUse", "customInstructions"):
                if m.get(k):
                    out.append(f"    {k}: {j(m[k])}")
            out.append(f"    groups: {j(m.get('groups', []))}")
        f.write_text("\n".join(out) + "\n", "utf-8")
        return len(modes)

    @safe
    def rate_status(self):
        """Seconds left of a provider rate-limit wait (0 when none)."""
        return max(0, int(_WAIT["until"] - time.time() + 0.99))

    @safe
    def test_model(self):
        return self._ask("Reply with the single word OK.", "ping").strip()[:60]

    @safe
    def list_models(self):
        c = self._cfg
        base = c["base_url"].rstrip("/")
        if c["provider"] == "anthropic":
            d = http_get(base + "/v1/models", lambda k: {"x-api-key": k, "anthropic-version": "2023-06-01"}, self._keys())
        else:
            d = http_get(base + "/models", lambda k: {"Authorization": "Bearer " + k}, self._keys())
        return ([] if c["provider"] == "anthropic" else [AUTO]) + sorted(m["id"] for m in d.get("data", []) if "id" in m)

    @safe
    def pick_folder(self):
        import webview
        D = getattr(webview, "FileDialog", None)
        kind = D.FOLDER if D else webview.FOLDER_DIALOG
        r = self._window.create_file_dialog(kind)
        return r[0] if r else None

    @safe
    def open_path(self, path):
        if os.name == "nt":
            os.startfile(path)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path])

    @safe
    def open_vscode(self, path):
        subprocess.Popen(f'code "{path}"', shell=True)

    @safe
    def open_url(self, url):
        if not str(url).startswith("https://"):
            raise ValueError("Only https links can be opened")
        webbrowser.open(url)

    # ---------- folders the agents can examine / work in ----------
    @safe
    def add_chat_folder(self, path, write=False):
        p = Path(path)
        if not p.is_dir():
            raise ValueError("Folder not found")
        if p.resolve().parent == p.resolve():
            raise ValueError("Pick a project folder, not a whole drive")
        F = self._cfg["chat_folders"]
        if not any(f["path"] == str(path) for f in F):
            F.append({"path": str(path), "write": bool(write)})
            self._save()
        return F

    @safe
    def set_folder_mode(self, path, write):
        for f in self._cfg["chat_folders"]:
            if f["path"] == path:
                f["write"] = bool(write)
        self._save()
        return self._cfg["chat_folders"]

    @safe
    def remove_chat_folder(self, path):
        self._cfg["chat_folders"] = [f for f in self._cfg["chat_folders"] if f["path"] != path]
        self._save()
        return self._cfg["chat_folders"]

    def _folders(self):
        out, used = [], set()
        for f in self._cfg.get("chat_folders", []):
            p = Path(f["path"])
            if not p.is_dir():
                continue
            base = alias = p.name or "root"
            n = 2
            while alias in used:
                alias, n = f"{base}-{n}", n + 1
            used.add(alias)
            out.append({"alias": alias, "root": p.resolve(), "write": bool(f.get("write"))})
        return out

    @staticmethod
    def _resolve(folders, path, need_write=False):
        parts = [x for x in str(path or ".").replace("\\", "/").split("/") if x not in ("", ".")]
        fo = None
        if parts:
            for f in folders:
                if f["alias"] == parts[0]:
                    fo, parts = f, parts[1:]
                    break
        if fo is None:
            if len(folders) != 1:
                raise ValueError("Start the path with a folder name: " + ", ".join(f["alias"] for f in folders))
            fo = folders[0]
        p = fo["root"].joinpath(*parts).resolve()
        if p != fo["root"] and fo["root"] not in p.parents:
            raise ValueError("Path is outside the allowed folder")
        if need_write:
            if not fo["write"]:
                raise ValueError(f"Folder '{fo['alias']}' is read-only")
            if any(x in SKIP_DIRS for x in p.relative_to(fo["root"]).parts):
                raise ValueError("Writing in this folder is not allowed")
        return fo, p

    @staticmethod
    def _is_text(p):
        with open(p, "rb") as f:
            return b"\0" not in f.read(4096)

    @staticmethod
    def _show(fo, p):
        rel = p.relative_to(fo["root"]).as_posix()
        return fo["alias"] + ("" if rel == "." else "/" + rel)

    def _walk(self, fo, start):
        for dp, dn, fn in os.walk(start):
            dn[:] = sorted(d for d in dn if d not in SKIP_DIRS)
            for f in sorted(fn):
                yield Path(dp) / f

    def _t_list_dir(self, folders, path="."):
        if len(folders) > 1 and str(path).strip() in ("", ".", "/"):
            return "\n".join(f["alias"] + "/" for f in folders)
        fo, p = self._resolve(folders, path)
        if not p.is_dir():
            raise ValueError("Not a folder")
        items = []
        for c in sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
            if c.name in SKIP_DIRS:
                continue
            try:
                items.append(c.name + "/" if c.is_dir() else f"{c.name}  ({c.stat().st_size} bytes)")
            except OSError:
                continue
            if len(items) >= 300:
                items.append("... (more entries not shown)")
                break
        return "\n".join(items) or "(empty folder)"

    def _t_read_file(self, folders, path, start_line=None, end_line=None):
        fo, p = self._resolve(folders, path)
        if not p.is_file():
            raise ValueError("Not a file")
        if p.stat().st_size > 2_000_000:
            raise ValueError("File is larger than 2 MB")
        if not self._is_text(p):
            raise ValueError("Binary file, cannot be read as text")
        lines = p.read_text("utf-8", errors="replace").splitlines()
        total = len(lines)
        a = max(1, int(start_line or 1))
        b = min(total, int(end_line or total))
        out, size, last = [], 0, a - 1
        for i in range(a, b + 1):
            size += len(lines[i - 1]) + 1
            if size > MAX_OUT:
                break
            out.append(lines[i - 1])
            last = i
        head = f"[{self._show(fo, p)} - lines {a}-{last} of {total}]"
        if last < b:
            head += f" (truncated: call again with start_line={last + 1})"
        return head + "\n" + "\n".join(out)

    def _t_search_files(self, folders, query, path=None):
        q = str(query).lower()
        if not q:
            raise ValueError("Empty query")
        targets = [self._resolve(folders, path)] if path and str(path).strip() not in (".", "/") else [(f, f["root"]) for f in folders]
        hits = []
        for fo, start in targets:
            files = [start] if start.is_file() else self._walk(fo, start)
            for f in files:
                try:
                    if f.stat().st_size > 1_000_000 or not self._is_text(f):
                        continue
                    for n, line in enumerate(f.read_text("utf-8", errors="replace").splitlines(), 1):
                        if q in line.lower():
                            hits.append(f"{self._show(fo, f)}:{n}: {line.strip()[:200]}")
                            if len(hits) >= 80:
                                return "\n".join(hits) + "\n... (first 80 matches only)"
                except OSError:
                    continue
        return "\n".join(hits) or "No matches."

    def _backup(self, fo, p):
        if p.is_file():
            d = fo["root"] / ".blackbone-backup" / time.strftime("%Y%m%d-%H%M%S") / p.relative_to(fo["root"])
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, d)
            return True
        return False

    def _t_write_file(self, folders, path, content):
        fo, p = self._resolve(folders, path, need_write=True)
        if len(content) > 1_000_000:
            raise ValueError("Content too large")
        if p.is_dir():
            raise ValueError("That path is a folder")
        with self._wlock:
            had = self._backup(fo, p)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, "utf-8", newline="")
        return ("Overwrote " if had else "Created ") + self._show(fo, p) + (" (previous version backed up)" if had else "")

    def _t_replace_in_file(self, folders, path, old, new):
        fo, p = self._resolve(folders, path, need_write=True)
        if not p.is_file():
            raise ValueError("File not found")
        with self._wlock:
            txt = p.read_text("utf-8", errors="replace")
            n = txt.count(old)
            if n != 1:
                raise ValueError("'old' text was not found" if n == 0 else f"'old' text appears {n} times: add more context so it is unique")
            self._backup(fo, p)
            p.write_text(txt.replace(old, new, 1), "utf-8", newline="")
        return "Edited " + self._show(fo, p)

    @staticmethod
    def _needs_ok(mode, cat):
        """Permission modes: manual = ask for everything, ask = ask before edits and commands,
        edits = ask only for commands, auto = never ask."""
        return {"manual": True, "ask": cat in ("edit", "cmd"), "edits": cat == "cmd"}.get(mode, False if mode == "auto" else cat in ("edit", "cmd"))

    @staticmethod
    def _preview(name, a):
        if name == "run_command":
            return str(a.get("command", ""))[:3000]
        if name == "write_file":
            return str(a.get("content", ""))[:3000]
        if name == "replace_in_file":
            return ("- " + str(a.get("old", ""))[:1500].replace("\n", "\n- ") + "\n+ " + str(a.get("new", ""))[:1500].replace("\n", "\n+ "))
        return ""

    def _ask_user(self, run, ev, gen):
        box = threading.Event()
        RUNS[run]["ans"][ev["i"]] = box
        ev["status"] = "waiting"
        _touch(ev)
        while not box.wait(0.4):
            if _GEN["n"] != gen:
                ev["status"], ev["appr"] = "denied", "denied"
                _touch(ev)
                raise Cancelled("Stopped")
        return bool(ev.get("ok"))

    def _run_tool(self, folders, name, args, log):
        run, gen = getattr(_TL, "run", None), getattr(_TL, "gen", _GEN["n"])
        icon = {"list_dir": "\U0001F4C2 list", "read_file": "\U0001F4D6 read", "search_files": "\U0001F50E search",
                "write_file": "\u270F\uFE0F write", "replace_in_file": "\u270F\uFE0F edit", "run_command": "\u2328 run"}.get(name, name)
        what = str(args.get("path") or args.get("query") or args.get("command") or "")
        cat = TOOL_CAT.get(name, "cmd")
        ev = _emit(run, type="tool", tool=name, cat=cat, title=what[:300], inp=self._preview(name, args), status="running", appr="auto")
        known = name in {t["name"] for t in TOOLS}
        if ev is not None and known and self._needs_ok(self._cfg.get("perm", "ask"), cat):
            if not self._ask_user(run, ev, gen):    # raises Cancelled when you press Stop
                log.append(f"\u26D4 denied: {icon} {what}")
                ev["out"] = ""
                _touch(ev)
                return "The user denied this action. Do not try it again; ask what they want instead."
        try:
            if not known:
                raise ValueError("Unknown tool")
            r = getattr(self, "_t_" + name)(folders, **args)
            log.append(f"{icon} {what}")
            status = "ok"
        except Cancelled:
            raise
        except Exception as e:
            r = "Error: " + str(e)
            log.append(f"\u26A0 {icon} {what}: {e}")
            status = "error"
        r = r[:MAX_OUT] if isinstance(r, str) else str(r)
        if ev is not None:
            ev["status"], ev["out"] = status, (r[:4000] if name != "read_file" else r[:1500])
            _touch(ev)
        return r

    def _t_run_command(self, folders, command, cwd=None):
        command = str(command or "").strip()
        if not command:
            raise ValueError("Empty command")
        if _DANGER.search(command):
            raise ValueError("Refused: this command looks destructive for the whole system.")
        if cwd:
            _, base = self._resolve(folders, cwd, need_write=True)
        else:
            fo = next((f for f in folders if f["write"]), None)
            if fo is None:
                raise ValueError("Commands need a folder that is set to 'Can edit files'")
            base = fo["root"]
        if not base.is_dir():
            raise ValueError("Not a folder")
        win = os.name == "nt"
        argv = ["powershell", "-NoProfile", "-NonInteractive", "-Command", command] if win else ["bash", "-lc", command]
        gen = getattr(_TL, "gen", _GEN["n"])
        limit = max(5, min(1800, int(self._cfg.get("cmd_timeout") or 120)))
        p = subprocess.Popen(argv, cwd=str(base), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             creationflags=0x08000000 if win else 0)
        t0 = time.time()
        while True:
            try:
                out, _ = p.communicate(timeout=0.5)
                break
            except subprocess.TimeoutExpired:
                if _GEN["n"] != gen or time.time() - t0 > limit:
                    if win:
                        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
                    else:
                        p.kill()
                    out, _ = p.communicate()
                    if _GEN["n"] != gen:
                        raise Cancelled("Stopped")
                    return out.decode("utf-8", errors="replace")[-8000:] + f"\n[stopped: more than {limit}s]"
        text = out.decode("utf-8", errors="replace")
        text = text if len(text) < 12000 else text[:6000] + "\n...[cut]...\n" + text[-6000:]
        return f"{text}\n[exit code {p.returncode}]"

    @safe
    def approve(self, run, i, ok):
        r = RUNS[run]
        ev = r["ev"][int(i)]
        ev["ok"], ev["appr"], ev["status"] = bool(ok), ("you" if ok else "denied"), ("running" if ok else "denied")
        _touch(ev)
        r["ans"][ev["i"]].set()
        return True

    @safe
    def chat_events(self, run, since=0):
        evs = [e for e in RUNS.get(run, {}).get("ev", []) if e["v"] > since]
        return {"ev": evs, "v": max([e["v"] for e in evs] or [since])}

    def _folder_prompt(self, folders, team):
        t = "\n\nYou can work with the user's folders through tools (list_dir, read_file, search_files" + \
            (", write_file, replace_in_file, run_command" if any(f["write"] for f in folders) else "") + "). Folders:\n"
        t += "\n".join(f"- {f['alias']} ({'you may edit files' if f['write'] else 'read-only'}): {f['root']}" for f in folders)
        t += ("\nUse paths that start with the folder name, e.g. \"" + folders[0]["alias"] + "/src/main.py\". "
              "Look at the files with the tools before answering questions about them and never pretend to have read a file you did not open. "
              "Only change files when the user asks you to; prefer replace_in_file for small edits, and finish with a short summary of what you changed."
              + (" You CAN run shell commands (build, test, git, npm...) with run_command, one command per call, in an editable folder: do it instead of telling the user to run them. "
                 "The user may deny a command; then do not insist. Never run destructive commands." if any(f["write"] for f in folders) else ""))
        if team and any(f["write"] for f in folders):
            t += " Other specialists work in the same folders at the same time: only touch the files your part needs."
        return t

    def _snapshot(self, folders, budget=60000):
        out = []
        for fo in folders:
            files = list(self._walk(fo, fo["root"]))[:400]
            out.append(f"Folder '{fo['alias']}' file list:\n" + "\n".join(self._show(fo, f) for f in files))
            for f in sorted(files, key=lambda x: x.stat().st_size):
                try:
                    if f.stat().st_size > 40000 or not self._is_text(f):
                        continue
                    body = f.read_text("utf-8", errors="replace")
                except OSError:
                    continue
                if len(body) > budget:
                    break
                budget -= len(body)
                out.append(f"--- {self._show(fo, f)} ---\n{body}")
        return "\n\n".join(out)

    def _agent_chat(self, system, messages, folders):
        """Chat with tool calling over the attached folders. Returns (text, activity_log)."""
        c = self._cfg
        self._ready()
        specs = [t for t in TOOLS if not t["write"] or any(f["write"] for f in folders)]
        anth = c["provider"] == "anthropic" and c["model"] != AUTO
        try:
            limit = max(1, min(1000, int(c.get("max_steps") or MAX_STEPS)))
        except (TypeError, ValueError):
            limit = MAX_STEPS
        gen = _GEN["n"]
        _TL.gen = gen
        msgs, log, text = list(messages), [], ""
        for step in range(limit):
            if _GEN["n"] != gen:
                return self._partial(text, log, "Stopped by you"), log + ["\u26A0 Stopped by you"]
            try:
                if anth:
                    d = self._api_post({"model": c["model"], "max_tokens": 8192, "system": system, "messages": msgs,
                                        "tools": [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]} for t in specs]}, gen)
                    blocks = d.get("content", [])
                    calls = [b for b in blocks if b.get("type") == "tool_use"]
                    text, rs = _split_think("".join(b.get("text", "") for b in blocks if b.get("type") == "text"),
                                            "".join(b.get("thinking", "") for b in blocks if b.get("type") == "thinking"))
                    _note(rs)
                    if calls:
                        _note(text, "text")
                    if not calls:
                        return text or "(done)", log
                    msgs.append({"role": "assistant", "content": [
                        {"type": "tool_use", "id": b["id"], "name": b["name"], "input": b.get("input") or {}} if b.get("type") == "tool_use"
                        else {"type": "text", "text": b["text"]} for b in blocks if b.get("type") == "tool_use" or b.get("text")]})
                    msgs.append({"role": "user", "content": [
                        {"type": "tool_result", "tool_use_id": b["id"], "content": self._run_tool(folders, b["name"], b.get("input") or {}, log)} for b in calls]})
                else:
                    d = self._api_post({"model": c["model"], "messages": [{"role": "system", "content": system}] + msgs,
                                        "tools": [{"type": "function", "function": {k: t[k] for k in ("name", "description", "parameters")}} for t in specs]}, gen)
                    m = d["choices"][0]["message"]
                    calls = m.get("tool_calls") or []
                    text, rs = _split_think(m.get("content") or "", m.get("reasoning_content") or m.get("reasoning") or "")
                    _note(rs)
                    if calls:
                        _note(text, "text")
                    if not calls:
                        return text or "(done)", log
                    norm = [{"id": tc.get("id") or f"call_{step}_{i}", "type": "function",
                             "function": {"name": tc["function"]["name"], "arguments": tc["function"].get("arguments") or "{}"}} for i, tc in enumerate(calls)]
                    msgs.append({"role": "assistant", "content": text, "tool_calls": norm})
                    for tc in norm:
                        try:
                            a = json.loads(tc["function"]["arguments"] or "{}")
                        except ValueError:
                            a = {}
                        msgs.append({"role": "tool", "tool_call_id": tc["id"],
                                     "content": self._run_tool(folders, tc["function"]["name"], a if isinstance(a, dict) else {}, log)})
            except RuntimeError as e:
                es = str(e).lower()
                if isinstance(e, Cancelled):
                    return self._partial(text, log, "Stopped by you"), log + ["\u26A0 Stopped by you"]
                if step == 0 and ("http 400" in es or "http 422" in es) and ("tool" in es or "function" in es):
                    raise _NoTools()
                if step == 0:
                    raise
                # keep the work already done: return it so the user can write "continue"
                return self._partial(text, log, f"Interrupted after {step} steps: {str(e)[:200]}"), log + ["\u26A0 Interrupted: " + str(e)[:120]]
        return self._partial(text, log, f"Stopped after {limit} steps"), log + [f"\u26A0 Stopped after {limit} steps"]

    @staticmethod
    def _partial(text, log, why):
        """Final text for an unfinished run. It lists what was already done, so that after
        the user writes "continue" the model still knows it (tool history is not kept in the chat)."""
        done = [l for l in log if not l.startswith("\u26A0")]
        recap = ("\n\nWork done so far:\n" + "\n".join("- " + l for l in done[-60:])) if done else ""
        return (text or "(not finished)") + f"\n\n({why}. Nothing is lost: write \u201ccontinue\u201d to carry on.)" + recap

    # ---------- library ----------
    @safe
    def list_agents(self):
        out = []
        for p in sorted(self._lib.rglob("*.md")):
            try:
                meta = parse_meta(p.read_text("utf-8", errors="replace"))
            except OSError:
                continue
            if "name" not in meta:
                continue
            rel = p.relative_to(self._lib).as_posix()
            out.append({"rel": rel, "file": p.name, "name": meta["name"],
                        "description": meta.get("description", ""),
                        "category": rel.split("/")[0] if "/" in rel else "root"})
        return out

    @safe
    def read_agent(self, rel):
        return self._agent_path(rel).read_text("utf-8", errors="replace")

    @safe
    def save_agent(self, rel, content):
        name = parse_meta(content).get("name", "")
        if not rel:
            rel = f"custom/{slug(name)}.md"
        p = self._agent_path(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, "utf-8")
        self._cfg["recent"] = ([{"rel": rel, "name": name or p.stem}] +
                              [r for r in self._cfg["recent"] if r["rel"] != rel])[:6]
        self._save()
        return {"ok": True, "rel": rel}

    @safe
    def delete_agent(self, rel):
        self._agent_path(rel).unlink()
        self._cfg["recent"] = [r for r in self._cfg["recent"] if r["rel"] != rel]
        self._save()

    @safe
    def update_library(self):
        with urllib.request.urlopen(urllib.request.Request(
                self._cfg["repo_zip"], headers={"User-Agent": "BlackBoneAgents/1.0"}), timeout=120) as r:
            data = r.read()
        n = 0
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for info in z.infolist():
                parts = info.filename.split("/")[1:]
                if info.is_dir() or not parts or not parts[-1].lower().endswith(".md"):
                    continue
                txt = z.read(info).decode("utf-8", errors="replace")
                if "name" not in parse_meta(txt):
                    continue
                dest = self._lib.joinpath(*parts)
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(txt, "utf-8")
                n += 1
        return n

    # ---------- chat + voice ----------
    @safe
    def chat(self, rel, messages, voice=False, team=False, folders=True, run=None):
        system = ""
        if rel:
            system = "Act as the following agent and follow its instructions.\n\n" + self._agent_path(rel).read_text("utf-8", errors="replace") + "\n\n"
        system += "Reply in the same language the user writes in. Be concise."
        if team:
            system += " You are one specialist on a team that answers together: reply from your own specialty in at most 6 sentences."
        if voice:
            system += " Your answer will be read aloud: use short plain sentences, no markdown, no lists, no code blocks, no emojis."
        msgs = [{"role": m["role"], "content": m["content"]} for m in messages if m.get("role") in ("user", "assistant")]
        fl = self._folders() if folders else []
        _TL.model, _TL.run = "", run
        if run:
            RUNS.setdefault(run, {"ev": [], "ans": {}, "t": time.time()})
        evs = lambda: [{k: v for k, v in e.items() if k != "ok"} for e in RUNS.get(run, {}).get("ev", [])]
        if not fl:
            txt = self._chat(system, msgs)
            return {"ok": True, "data": txt, "model": _TL.model, "events": evs()}
        system += self._folder_prompt(fl, team)
        try:
            text, log = self._agent_chat(system, msgs, fl)
        except _NoTools:
            note = "This model does not support file tools, so the folders were attached as a read-only snapshot."
            system += "\n\nThis model has no file tools. Below is a snapshot of the folders. You cannot change files.\n\n" + self._snapshot(fl)
            text, log = self._chat(system, msgs), ["\u2139 " + note]
        return {"ok": True, "data": text, "log": log, "model": getattr(_TL, "model", ""), "events": evs()}

    @safe
    def tts_status(self):
        pkg = importlib.util.find_spec("kokoro_onnx") is not None
        files = all((KOKORO / f).exists() for f in KFILES)
        return {"pkg": pkg, "files": files, "ready": pkg and files, **self._dl}

    @safe
    def tts_download(self):
        if self._dl["on"]:
            return
        self._dl.update(on=True, pct=0, error="")
        threading.Thread(target=self._download, daemon=True).start()

    def _download(self):
        try:
            KOKORO.mkdir(parents=True, exist_ok=True)
            total = len(KFILES)
            for i, (name, url) in enumerate(KFILES.items()):
                dest = KOKORO / name
                if dest.exists():
                    continue
                req = urllib.request.Request(url, headers={"User-Agent": "BlackBoneAgents/1.0"})
                with urllib.request.urlopen(req, timeout=60) as r, open(str(dest) + ".part", "wb") as f:
                    size, got = int(r.headers.get("Content-Length") or 0), 0
                    while True:
                        chunk = r.read(1 << 20)
                        if not chunk:
                            break
                        f.write(chunk)
                        got += len(chunk)
                        if size:
                            self._dl["pct"] = int((i + got / size) / total * 100)
                os.replace(str(dest) + ".part", dest)
            self._dl["pct"] = 100
        except Exception as e:
            self._dl["error"] = str(e)
        finally:
            self._dl["on"] = False

    @safe
    def speak(self, text, voice="if_sara", speed=1.0):
        import numpy as np
        if self._k is None:
            from kokoro_onnx import Kokoro
            self._k = Kokoro(str(KOKORO / "kokoro-v1.0.onnx"), str(KOKORO / "voices-v1.0.bin"))
        with self._tts_lock:
            samples, sr = self._k.create(text, voice=voice, speed=speed, lang=LANGS.get(voice[:1], "en-us"))
        pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2")
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(pcm.tobytes())
        return base64.b64encode(buf.getvalue()).decode()

    # ---------- AI ----------
    @safe
    def ai_edit(self, instruction, content=""):
        if content.strip():
            user = f"Current file:\n\n{content}\n\nChange request: {instruction}"
        else:
            user = f"Create a new agent file. Request: {instruction}"
        text = self._ask(SYSTEM, user).strip()
        text = re.sub(r"^```[a-z]*\s*\n|\n```\s*$", "", text)
        return text

    # ---------- projects ----------
    @safe
    def add_project(self, path):
        if not Path(path).is_dir():
            raise ValueError("Folder not found")
        if path not in self._cfg["projects"]:
            self._cfg["projects"].append(path)
            self._save()

    @safe
    def remove_project(self, path):
        self._cfg["projects"] = [p for p in self._cfg["projects"] if p != path]
        self._save()

    @safe
    def project_status(self, path):
        lib_files = {p.name for p in self._lib.rglob("*.md")}
        res = {}
        for key, t in TARGETS.items():
            if t.get("file"):
                continue
            d = Path(path) / t["dir"]
            if d.is_dir():
                files = sorted(f.name for f in d.glob("*.md"))
                if files:
                    res[key] = [{"file": f, "known": f in lib_files} for f in files]
        return res

    @safe
    def sync(self, rels, project, target):
        if TARGETS[target].get("file"):
            return self._write_kilo_modes(rels, project)
        d = Path(project) / TARGETS[target]["dir"]
        d.mkdir(parents=True, exist_ok=True)
        for rel in rels:
            src = self._agent_path(rel)
            shutil.copy2(src, d / src.name)
        return len(rels)

    @safe
    def unsync(self, project, target, filename):
        (Path(project) / TARGETS[target]["dir"] / Path(filename).name).unlink()

    # ---------- packs ----------
    @safe
    def save_pack(self, name, rels):
        self._cfg["packs"][name] = rels
        self._save()

    @safe
    def delete_pack(self, name):
        self._cfg["packs"].pop(name, None)
        self._save()

    @safe
    def apply_pack(self, name, project, target):
        rels = [r for r in self._cfg["packs"][name] if (self._lib / r).exists()]
        return self.sync(rels, project, target)


def main():
    import webview
    api = Api()
    api._window = webview.create_window("BlackBone Agents", url=str(UI), js_api=api, width=1320, height=840,
                                       min_size=(1020, 660), background_color="#09090c")
    webview.start()


if __name__ == "__main__":
    main()
