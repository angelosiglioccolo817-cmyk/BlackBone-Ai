import os
import sys
import time
import threading
import webbrowser
import shutil
import queue
import json
import urllib.error
import mimetypes
import re
import wave
import zipfile
import uuid
import html as _html
import urllib.parse
import logging
import urllib.request
from pathlib import Path

if sys.stdout is None: sys.stdout = open(os.devnull, "w")   # start without console (pythonw)
if sys.stderr is None: sys.stderr = open(os.devnull, "w")

# ===================== Loading screen =====================
# Shown at once while the heavy AI libraries load (this can take a while), in its own tiny process so it never freezes.
# If the app fails to start, it says so and shows the reason instead of leaving you guessing.
import subprocess
_ROOT0 = Path(__file__).parent.resolve()
_SPLASH = _ROOT0 / "splash.status"
_SPLASH_ON = False

def splash_say(msg, state="run"):
    try: _SPLASH.write_text(f"{state}|{msg}", encoding="utf-8")
    except Exception: pass

def _run_splash_basic(pid):
    import tkinter as tk, ctypes
    k32 = ctypes.windll.kernel32 if os.name == "nt" else None
    if k32:
        k32.OpenProcess.restype = ctypes.c_void_p
        k32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]; k32.CloseHandle.argtypes = [ctypes.c_void_p]
    def alive():
        if not k32: return True
        h = k32.OpenProcess(0x1000, 0, pid)
        if not h: return False
        code = ctypes.c_ulong(0); k32.GetExitCodeProcess(h, ctypes.byref(code)); k32.CloseHandle(h)
        return code.value == 259
    BG = "#07060a"; W, H = 500, 330
    root = tk.Tk(); root.overrideredirect(True); root.attributes("-topmost", True); root.configure(bg="#4a2f3d")
    root.geometry(f"{W}x{H}+{(root.winfo_screenwidth() - W) // 2}+{(root.winfo_screenheight() - H) // 2}")
    f = tk.Frame(root, bg=BG); f.pack(fill="both", expand=True, padx=1, pady=1)
    try:
        img = tk.PhotoImage(file=str(_ROOT0 / "icon.png")); img = img.subsample(max(1, img.width() // 112))
        logo = tk.Label(f, image=img, bg=BG); logo.image = img
    except Exception: logo = tk.Label(f, text="BB", font=("Segoe UI", 30, "bold"), fg="#fff", bg="#e8553a", width=3)
    logo.pack(pady=(34, 10))
    tk.Label(f, text="BlackBone Live", font=("Segoe UI", 21, "bold"), fg="#f3eff8", bg=BG).pack()
    st = tk.Label(f, text="Starting…", font=("Segoe UI", 10), fg="#cfc6df", bg=BG, wraplength=430, justify="center"); st.pack(pady=(8, 16))
    cv = tk.Canvas(f, width=330, height=6, bg="#241f2c", highlightthickness=0); cv.pack()
    seg = cv.create_rectangle(-110, 0, 0, 6, fill="#ff6a3d", width=0)
    hint = tk.Label(f, text="The first start can take about a minute.", font=("Segoe UI", 9), fg="#7d7490", bg=BG, wraplength=430); hint.pack(pady=(16, 0))
    bar = tk.Frame(f, bg=BG)
    def open_log():
        try: os.startfile(str(_ROOT0 / "server.log"))
        except Exception: pass
    for txt, cmd in (("Open the log", open_log), ("Close", root.destroy)):
        tk.Button(bar, text=txt, command=cmd, bg="#1b1424", fg="#f3eff8", relief="flat", padx=14, pady=5, activebackground="#2a2036", activeforeground="#fff").pack(side="left", padx=6)
    t0 = time.time(); S = {"x": -110, "last": 0.0, "failed": False}
    def fail(msg):
        S["failed"] = True; cv.pack_forget()
        st.configure(text="BlackBone Live could not start", fg="#ff8397"); hint.configure(text=(msg or "The program stopped unexpectedly. Open the log to see why.")[:400], fg="#cfc6df")
        bar.pack(pady=(14, 0))
    def tick():
        if S["failed"]: return
        S["x"] = (S["x"] + 7) % (330 + 110); cv.coords(seg, S["x"] - 110, 0, S["x"], 6)
        now = time.time()
        if now - S["last"] > 0.25:
            S["last"] = now
            try: state, _, msg = _SPLASH.read_text(encoding="utf-8").partition("|")
            except Exception: state, msg = "run", ""
            if state == "done": root.destroy(); return
            if state == "error": fail(msg); return
            if not alive(): fail(""); return
            if msg: st.configure(text=msg)
            el = int(now - t0)
            hint.configure(text=("Taking longer than usual. If nothing changes, open the log." if el > 150 else "Still loading. This is normal on the first start." if el > 60 else "The first start can take about a minute.") + f"  ({el} s)")
            if el > 150 and not bar.winfo_ismapped(): bar.pack(pady=(14, 0))
        root.after(30, tick)
    tick(); root.mainloop()

_SPL = {}
def _run_splash_pro(pid):
    import tkinter as tk, ctypes, math
    k32 = ctypes.windll.kernel32 if os.name == "nt" else None
    if k32:
        k32.OpenProcess.restype = ctypes.c_void_p
        k32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]; k32.CloseHandle.argtypes = [ctypes.c_void_p]
    def alive():
        if not k32: return True
        h = k32.OpenProcess(0x1000, 0, pid)
        if not h: return False
        code = ctypes.c_ulong(0); k32.GetExitCodeProcess(h, ctypes.byref(code)); k32.CloseHandle(h)
        return code.value == 259
    W, H = 560, 380
    def mix(a, b, t): return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
    def hx(c): return "#%02x%02x%02x" % tuple(max(0, min(255, v)) for v in c)
    BG0, BG1 = (10, 7, 16), (30, 12, 28); OR, PK, VI = (255, 138, 43), (214, 51, 108), (124, 92, 255)
    root = tk.Tk(); _SPL["root"] = root; root.overrideredirect(True); root.attributes("-topmost", True); root.configure(bg=hx((74, 47, 61)))
    root.geometry(f"{W}x{H}+{(root.winfo_screenwidth() - W) // 2}+{(root.winfo_screenheight() - H) // 2}")
    cv = tk.Canvas(root, width=W - 2, height=H - 2, highlightthickness=0, bd=0, bg=hx(BG0)); cv.place(x=1, y=1)
    for y in range(0, H - 2, 2):                                   # vertical gradient background
        cv.create_rectangle(0, y, W, y + 2, fill=hx(mix(BG0, BG1, (y / (H - 2)) ** 1.4)), width=0, tags="bgr")
    glow = [cv.create_oval(0, 0, 10, 10, outline="", fill=hx(BG1)) for _ in range(6)]   # soft light, redrawn each frame
    try:
        img = tk.PhotoImage(file=str(_ROOT0 / "icon.png")); img = img.subsample(max(1, img.width() // 96))
        cv.create_image(W // 2, 86, image=img); cv.image = img
    except Exception:
        cv.create_oval(W // 2 - 42, 44, W // 2 + 42, 128, fill=hx(OR), outline="")
        cv.create_text(W // 2, 86, text="BB", font=("Segoe UI", 28, "bold"), fill="#fff")
    cv.create_text(W // 2, 158, text="BlackBone Live", font=("Segoe UI", 24, "bold"), fill="#f6f1fb")
    cv.create_text(W // 2, 184, text="REAL-TIME VOICE", font=("Segoe UI", 8, "bold"), fill=hx((150, 136, 170)))
    ring = cv.create_oval(0, 0, 1, 1, outline=hx(OR), width=2)
    EQ = [cv.create_rectangle(0, 0, 0, 0, fill=hx(mix(OR, VI, i / 23)), width=0) for i in range(24)]
    TIPS = ["Tip: press Ctrl + K anywhere for the command palette.", "Tip: Songs turns any track into your voice, with the waveform.",
            "Tip: Presets has one-click looks, covers and clean-up.", "Tip: Settings > Hardware lets you choose NVIDIA, AMD or CPU.",
            "Tip: Voice only removes music and noise from your input."]
    st = cv.create_text(W // 2, 232, text="Starting…", font=("Segoe UI", 11), fill="#e5dcf2", width=480, justify="center")
    BX, BY, BW, BH = 70, 268, W - 142, 8
    cv.create_rectangle(BX, BY, BX + BW, BY + BH, fill=hx((36, 28, 44)), width=0)
    N = 56; strips = [cv.create_rectangle(BX, BY, BX, BY + BH, fill=hx(mix(OR, PK, i / N)), width=0) for i in range(N)]
    shine = cv.create_rectangle(0, BY, 0, BY + BH, fill=hx((255, 220, 200)), width=0, state="hidden")
    STEPS = ["Files", "Models", "AI", "Engine", "Server", "Window"]
    dots = []
    for i, nm in enumerate(STEPS):
        x = BX + BW * i / (len(STEPS) - 1)
        d = cv.create_oval(x - 4, 298, x + 4, 306, fill=hx((52, 44, 64)), outline="")
        t = cv.create_text(x, 320, text=nm, font=("Segoe UI", 8), fill=hx((110, 100, 130))); dots.append((d, t))
    hint = cv.create_text(W // 2, 352, text="The first start can take about a minute.", font=("Segoe UI", 9), fill=hx((125, 116, 144)), width=480, justify="center")
    bar = tk.Frame(root, bg=hx(BG1))
    def open_log():
        try: os.startfile(str(_ROOT0 / "server.log"))
        except Exception: pass
    for txt, cmd in (("Open the log", open_log), ("Close", root.destroy)):
        tk.Button(bar, text=txt, command=cmd, bg="#1b1424", fg="#f3eff8", relief="flat", padx=14, pady=5, activebackground="#2a2036", activeforeground="#fff").pack(side="left", padx=6)
    S = {"step": 0, "prog": 0.02, "last": 0.0, "failed": False, "t0": time.time(), "fade": 0.0}
    def step_of(m):
        m = (m or "").lower()
        for key, i in (("window", 5), ("local server", 4), ("starting the engine", 3), ("preparing", 3), ("ai libraries", 2), ("downloading", 1)):
            if key in m: return i
        return 0
    def fail(msg):
        S["failed"] = True
        for s in strips: cv.itemconfigure(s, state="hidden")
        cv.itemconfigure(shine, state="hidden")
        cv.itemconfigure(st, text="BlackBone Live could not start", fill="#ff8397", font=("Segoe UI", 13, "bold"))
        cv.itemconfigure(hint, text=(msg or "The program stopped unexpectedly. Open the log to see why.")[:400], fill="#cfc6df")
        cv.create_window(W // 2, 300, window=bar)
    def tick():
        if S["failed"]: return
        now = time.time(); el = now - S["t0"]
        if now - S["last"] > 0.25:
            S["last"] = now
            try: state, _, msg = _SPLASH.read_text(encoding="utf-8").partition("|")
            except Exception: state, msg = "run", ""
            if state == "done": S["step"] = 6
            elif state == "error": fail(msg); return
            elif not alive(): fail(""); return
            else:
                S["step"] = max(S["step"], step_of(msg))
                if msg: cv.itemconfigure(st, text=msg)
                n = int(el)
                cv.itemconfigure(hint, text=("Taking longer than usual. If nothing changes, open the log." if el > 150 else "Still loading. This is normal on the first start." if el > 60 else TIPS[(n // 4) % len(TIPS)]) + f"  ({n} s)")
                if el > 150 and not S.get("btn"): S["btn"] = 1; cv.create_window(W // 2, 372, window=bar)
        if S["step"] >= 6:
            S["fade"] += 0.12
            try: root.attributes("-alpha", max(0.0, 1 - S["fade"]))
            except Exception: pass
            if S["fade"] >= 1: root.destroy(); return
        target = min(0.97, (S["step"] + 0.55) / len(STEPS)) if S["step"] < 6 else 1.0
        S["prog"] += (target - S["prog"]) * 0.05 + (0.0006 if S["prog"] < target - 0.01 else 0)     # eases toward the real stage, creeps while waiting
        pw = BW * S["prog"]
        for i, s in enumerate(strips):
            a, b = BX + BW * i / N, BX + BW * (i + 1) / N
            cv.coords(s, a, BY, min(b, BX + pw), BY + BH) if a < BX + pw else cv.coords(s, BX, BY, BX, BY + BH)
        sx = BX + ((el * 0.55) % 1.3 - 0.15) * BW; sa, sb = max(BX, sx), min(BX + pw, sx + 46)
        if sb > sa: cv.coords(shine, sa, BY, sb, BY + BH); cv.itemconfigure(shine, state="normal", stipple="gray50")
        else: cv.itemconfigure(shine, state="hidden")
        for i, (d, t) in enumerate(dots):
            on = i < S["step"] or (i == S["step"] and int(el * 2) % 2 == 0)
            cv.itemconfigure(d, fill=hx(mix(OR, PK, i / 5)) if on else hx((52, 44, 64)))
            cv.itemconfigure(t, fill="#d8cfe8" if i <= S["step"] else hx((110, 100, 130)))
        pr = 0.5 + 0.5 * math.sin(el * 2.2); rr = 50 + 10 * pr                      # pulsing ring around the logo
        cv.coords(ring, W // 2 - rr, 86 - rr, W // 2 + rr, 86 + rr); cv.itemconfigure(ring, outline=hx(mix(BG1, OR, 0.25 + 0.4 * (1 - pr))))
        for i, e in enumerate(EQ):                                                    # little equalizer
            hh = 3 + 14 * abs(math.sin(el * (2.0 + i * 0.23) + i)) * (0.5 + 0.5 * math.sin(el * 0.9 + i * 0.4) ** 2)
            x0 = W // 2 - 84 + i * 7; cv.coords(e, x0, 209 - hh / 2, x0 + 4, 209 + hh / 2)
        for i, g in enumerate(glow):                                   # drifting light blobs in brand colours
            a = el * (0.35 + i * 0.11) + i * 1.9; r = 70 + 22 * i
            cx = W / 2 + math.cos(a) * (150 + 30 * i); cy = H / 2 + math.sin(a * 0.8) * 90
            cv.coords(g, cx - r, cy - r, cx + r, cy + r)
            cv.itemconfigure(g, fill=hx(mix(BG1, (OR, PK, VI)[i % 3], 0.09 + 0.02 * (i % 2))))
        for g in glow: cv.tag_raise(g, "bgr")
        root.after(33, tick)
    tick(); root.mainloop()

def _run_splash(pid):
    try: _run_splash_pro(pid)
    except Exception as e:
        try: _SPL["root"].destroy()          # never leave a half-built window behind (that looked like two windows)
        except Exception: pass
        try:
            with open(_ROOT0 / "server.log", "a", encoding="utf-8") as fh: fh.write(f"\nSplash(pro) failed: {type(e).__name__}: {e}\n")
        except Exception: pass
        try: _run_splash_basic(pid)
        except Exception: pass

if "--splash" in sys.argv:
    _run_splash(int(sys.argv[sys.argv.index("--splash") + 1])); sys.exit(0)

if __name__ == "__main__":
    if os.name == "nt" and "--no-splash" not in sys.argv:      # only one copy of the program at a time
        try:
            import ctypes
            _mx = ctypes.windll.kernel32.CreateMutexW(None, False, "BlackBoneLive.SingleInstance")
            if ctypes.windll.kernel32.GetLastError() == 183:
                ctypes.windll.user32.MessageBoxW(0, "BlackBone Live is already open.\nLook for it in the taskbar.", "BlackBone Live", 0x40)
                sys.exit(0)
        except SystemExit: raise
        except Exception: pass
    def _crash(et, ev, tb):
        import traceback
        try:
            with open(_ROOT0 / "server.log", "a", encoding="utf-8") as fh: fh.write("\nCRASH:\n" + "".join(traceback.format_exception(et, ev, tb)))
        except Exception: pass
        splash_say(f"{et.__name__}: {ev}", "error")
    sys.excepthook = _crash
    if os.name == "nt" and "--no-splash" not in sys.argv:
        splash_say("Starting…")
        try:
            _pw = Path(sys.executable).with_name("pythonw.exe")
            subprocess.Popen([str(_pw if _pw.exists() else sys.executable), str(Path(__file__).resolve()), "--splash", str(os.getpid())], creationflags=0x08000000)
            _SPLASH_ON = True
        except Exception: pass

# --- LOGGING ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[
        logging.FileHandler("server.log", encoding="utf-8"),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("BlackBoneLive")

logger.info("Starting BlackBone Live...")
os.environ["TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD"] = "1"   # fairseq/RVC con torch>=2.6
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"            # avoids the faiss + torch crash (duplicate OpenMP)
os.environ["OMP_NUM_THREADS"] = "4"

ROOT = Path(__file__).parent.resolve()
RVC = ROOT / "rvc"
MODELS = ROOT / "models"
MODELS.mkdir(exist_ok=True)
RECS = ROOT / "recordings"
RECS.mkdir(exist_ok=True)
SONGS = ROOT / "songs"
SONGS.mkdir(exist_ok=True)
AUDIO_EXT = (".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wma")

# --- THE RVC ENGINE MUST BE PRESENT (setup.bat may have skipped or half-finished the download) ---
RVC_REPO = "RVC-Project/Retrieval-based-Voice-Conversion-WebUI"
RVC_BEFORE = "2025-01-01"      # the repository was reorganised after this date (rtrvc.py left infer/lib/): the app needs the older layout

def ensure_rvc():
    """Makes sure rvc/infer/lib/rtrvc.py exists. Downloads the last version of RVC from before the reorganisation."""
    ok = lambda: (RVC / "infer" / "lib" / "rtrvc.py").is_file()
    if ok(): return
    splash_say("Downloading the voice engine (first start only)…"); logger.info("The RVC engine is missing (rvc/infer/lib/rtrvc.py): downloading it...")
    if (RVC / "infer" / "rtrvc.py").is_file():      # a copy in the NEW layout is there: it does not fit this app, replace it
        logger.info("Found the newer RVC layout (infer/rtrvc.py): replacing it with the compatible version.")
        shutil.rmtree(RVC / "infer", ignore_errors=True); shutil.rmtree(RVC / "configs", ignore_errors=True)
    errs = []; flags = 0x08000000 if os.name == "nt" else 0
    def git(*a, cwd=None): return subprocess.run(["git", *a], capture_output=True, text=True, timeout=1200, creationflags=flags, cwd=cwd)
    # 1) git: it has its own certificates, so it works even where Python's HTTPS is blocked by an antivirus / proxy
    if shutil.which("git"):
        tmp = ROOT / "_rvc_git"
        try:
            shutil.rmtree(tmp, ignore_errors=True)
            r = git("clone", "--filter=blob:none", "--no-checkout", f"https://github.com/{RVC_REPO}", str(tmp))
            if r.returncode: errs.append("git clone: " + (r.stderr or r.stdout)[-200:])
            else:
                sha = git("rev-list", "-n", "1", f"--before={RVC_BEFORE}", "HEAD", cwd=str(tmp)).stdout.strip()
                logger.info(f"RVC version used: {sha}")
                r = git("checkout", "-q", sha, cwd=str(tmp)) if sha else None
                if r is None or r.returncode: errs.append("git checkout failed")
                elif (tmp / "infer" / "lib" / "rtrvc.py").is_file(): shutil.copytree(tmp, RVC, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git"))
                else: errs.append("that version has no infer/lib/rtrvc.py")
        except Exception as e: errs.append(f"git: {type(e).__name__}: {e}")
        finally: shutil.rmtree(tmp, ignore_errors=True)
    # 2) plain download of the zip of the same version
    if not ok():
        zp = ROOT / "_rvc_engine.zip"
        try:
            import json as _j
            with urllib.request.urlopen(f"https://api.github.com/repos/{RVC_REPO}/commits?until={RVC_BEFORE}T00:00:00Z&per_page=1", timeout=60) as r: sha = _j.loads(r.read().decode())[0]["sha"]
            logger.info(f"RVC version used: {sha}")
            urllib.request.urlretrieve(f"https://github.com/{RVC_REPO}/archive/{sha}.zip", str(zp))
            base = RVC.resolve(); n = 0
            with zipfile.ZipFile(zp) as z:
                for mem in z.infolist():
                    parts = mem.filename.split("/", 1)
                    if len(parts) < 2 or not parts[1] or mem.is_dir(): continue
                    dst = (RVC / parts[1]).resolve()
                    if base != dst and base not in dst.parents: continue
                    if dst.exists() and parts[1].startswith("assets/"): continue
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(mem) as src, open(dst, "wb") as out: shutil.copyfileobj(src, out)
                    n += 1
            logger.info(f"zip: {n} files written")
            if not ok(): errs.append("the downloaded version has no infer/lib/rtrvc.py")
        except Exception as e: errs.append(f"zip: {type(e).__name__}: {e}")
        finally:
            try: zp.unlink()
            except Exception: pass
    if not ok():
        have = sorted(p.name for p in RVC.iterdir())[:25] if RVC.exists() else []
        logger.error(f"Voice engine not available. {errs}. rvc/ contains: {have}")
        raise RuntimeError("Could not get the voice engine. " + " | ".join(errs)[:300] + " Send server.log, or copy the 'rvc' folder from a working install.")
    logger.info("RVC engine installed.")

ensure_rvc()

# --- PULIZIA E CORRETTA GESTIONE DEL FILE HUBERT ---
assets_dir = RVC / "assets"
assets_dir.mkdir(parents=True, exist_ok=True)

hubert_folder_or_bad = assets_dir / "hubert_base"
if hubert_folder_or_bad.exists() and not hubert_folder_or_bad.is_file():
    try:
        shutil.rmtree(hubert_folder_or_bad, ignore_errors=True)
    except Exception:
        pass

hubert_pt_file = assets_dir / "hubert_base.pt"

if not hubert_pt_file.exists() or hubert_pt_file.stat().st_size == 0:
    splash_say("Downloading the base voice model (first start only)…"); logger.info("Downloading hubert_base.pt...")
    try:
        urllib.request.urlretrieve(
            "https://huggingface.co/lj1995/VoiceConversionWebUI/resolve/main/hubert_base.pt",
            str(hubert_pt_file)
        )
        logger.info("hubert_base.pt downloaded.")
    except Exception as e:
        logger.error(f"HuBERT download error: {e}")

alt_h_dir = assets_dir / "hubert"
alt_h_dir.mkdir(parents=True, exist_ok=True)
if hubert_pt_file.exists() and not (alt_h_dir / "hubert_base.pt").exists():
    shutil.copy(hubert_pt_file, alt_h_dir / "hubert_base.pt")

rmvpe_dir = assets_dir / "rmvpe"
rmvpe_dir.mkdir(parents=True, exist_ok=True)
rmvpe_path = rmvpe_dir / "rmvpe.pt"
if not rmvpe_path.exists() or rmvpe_path.stat().st_size == 0:
    splash_say("Downloading the pitch model (first start only)…"); logger.info("Downloading rmvpe.pt...")
    try:
        urllib.request.urlretrieve(
            "https://huggingface.co/lj1995/VoiceConversionWebUI/resolve/main/rmvpe.pt",
            str(rmvpe_path)
        )
        logger.info("rmvpe.pt downloaded.")
    except Exception as e:
        logger.error(f"RMVPE download error: {e}")
# -------------------------------------------------------------

os.chdir(RVC)
sys.path.insert(0, str(RVC))
sys.argv = sys.argv[:1]
os.environ.update(
    weight_root="assets/weights",
    index_root="logs",
    outside_index_root="logs",
    rmvpe_root="assets/rmvpe"
)

splash_say("Loading the AI libraries (this is the slow part)…")
import numpy as np
import torch
import torch.nn.functional as F
import sounddevice as sd
import torchaudio.transforms as tat
from fastapi import FastAPI, Body, File, Form, UploadFile
from fastapi.responses import HTMLResponse
import uvicorn
from configs.config import Config
import infer.lib.rtrvc as rtrvc

# --- MONKEYPATCH DI SICUREZZA PER HUBERT E FAIRSEQ ---
splash_say("Preparing the voice engine…")
try: import infer.hubert as hubert_module
except ImportError:
    import types as _t; hubert_module = _t.SimpleNamespace()      # not present in every RVC version: the patch on rtrvc below is what matters
from fairseq import checkpoint_utils

def patched_load_hubert_model(device, is_half):
    model_path = str(hubert_pt_file)
    if not os.path.exists(model_path):
        model_path = str(alt_h_dir / "hubert_base.pt")
    
    logger.info(f"Loading HuBERT from: {model_path}")
    models, _, _ = checkpoint_utils.load_model_ensemble_and_task([model_path], suffix="")
    model = models[0].to(device)
    model = model.half() if is_half else model.float()
    model.eval()
    return model

def patched_extract_hubert_features(model, feats, version="v2", padding_mask=None):
    if isinstance(feats, dict):
        if "input_values" in feats:
            feats = feats["input_values"]
        elif "source" in feats:
            feats = feats["source"]
            
    inputs = {
        "source": feats,
        "padding_mask": padding_mask,
        "output_layer": 9 if version == "v1" else 12,
    }
    logits = model.extract_features(**inputs)
    feats = model.final_proj(logits[0]) if version == "v1" else logits[0]
    return feats

hubert_module.load_hubert_model = patched_load_hubert_model
hubert_module.extract_hubert_features = patched_extract_hubert_features
rtrvc.load_hubert_model = patched_load_hubert_model
rtrvc.extract_hubert_features = patched_extract_hubert_features
# --------------------------------------------------------------------

SR = 48000
app = FastAPI()

def _proctap_api():
    """proc-tap renamed its classes between versions (ProcTap -> ProcessAudioCapture). Accept both."""
    try: import proctap
    except Exception: return None, None
    cap = next((getattr(proctap, n) for n in ("ProcessAudioCapture", "ProcTap", "ProcessTap", "AudioCapture") if hasattr(proctap, n)), None)
    cfg = getattr(proctap, "StreamConfig", None)
    if cap is None:
        for sub in ("proctap.core", "proctap.capture"):
            try:
                import importlib; m = importlib.import_module(sub)
                cap = next((getattr(m, n) for n in ("ProcessAudioCapture", "ProcTap") if hasattr(m, n)), None); cfg = cfg or getattr(m, "StreamConfig", None)
                if cap: break
            except Exception: pass
    if cap is None: logger.error(f"proc-tap is installed but exposes no capture class. Found: {[n for n in dir(proctap) if not n.startswith('_')]}")
    return cap, cfg

class AppTap:
    """Hears ONE app's sound straight from Windows (no cable, no volume mixer) and feeds the converter's input.
    Works with the Spotify/YouTube window of this app, the Spotify desktop app, a browser, VLC... whatever is playing."""
    SKIP = {"audiodg.exe", "system", "", "idle"}
    NICE = {"chrome": "Google Chrome", "msedge": "Microsoft Edge", "firefox": "Firefox", "brave": "Brave", "opera": "Opera", "spotify": "Spotify",
            "vlc": "VLC", "msedgewebview2": "BlackBone Live window", "applemusic": "Apple Music", "itunes": "iTunes", "music.ui": "Windows Media Player"}

    def __init__(self, bf, qi, stop_evt, mute=False, pid=None, hint=""):
        self.bf = bf; self.qi = qi; self.stop = stop_evt; self.want_mute = bool(mute); self.pid_req = pid; self.hint = (hint or "").lower()
        self.tap = None; self.root = None; self.name = ""; self.sr = None; self.ch = 2; self.got = 0
        self.level = 0.0; self.mute_failed = False; self.muting = False; self.fmt = None; self.gain = 1.0; self.vol_saved = {}
        self.buf = np.zeros((0, 2), "float32"); self.lock = threading.Lock()
        self.pos = 1.0; self.last = np.zeros((1, 2), "float32")

    # ---- finding the app to listen to ----
    @staticmethod
    def pids():
        """The browser process of this app's own windows (Spotify / YouTube Music opened inside BlackBone Live)."""
        import psutil
        out = []
        for c in psutil.Process(os.getpid()).children(recursive=True):
            try:
                if c.name().lower() == "msedgewebview2.exe" and "--type=" not in " ".join(c.cmdline()): out.append(c.pid)
            except Exception: pass
        return out

    @staticmethod
    def _root(proc):
        try:
            n = proc.name().lower()
            while True:
                par = proc.parent()
                if par is None or par.name().lower() != n: return proc
                proc = par
        except Exception: return proc

    @staticmethod
    def players():
        """Apps that are making sound right now. Each one is {pid, name, exe, inapp}."""
        import psutil
        me = os.getpid(); mine = set(c.pid for c in psutil.Process(me).children(recursive=True)); found = {}
        try:
            import comtypes
            from pycaw.pycaw import AudioUtilities
            comtypes.CoInitialize()
            try:
                for s in AudioUtilities.GetAllSessions():
                    pid = s.ProcessId
                    if not pid or pid == me or s.State != 1: continue
                    try: p = psutil.Process(pid); nm = p.name()
                    except Exception: continue
                    if nm.lower() in AppTap.SKIP: continue
                    inapp = pid in mine
                    if inapp:
                        w = AppTap.pids(); root = psutil.Process(w[0]) if w else p
                    else: root = AppTap._root(p)
                    key = AppTap.NICE.get(root.name().lower().replace(".exe", ""), root.name().replace(".exe", "").title())
                    found[root.pid] = dict(pid=root.pid, name=("BlackBone Live window (Spotify / YouTube)" if inapp else key), exe=root.name(), inapp=inapp)
            finally: comtypes.CoUninitialize()
        except ImportError: pass
        if not found:       # no sound yet: still offer the app's own window if it is open
            w = AppTap.pids()
            if w: found[w[0]] = dict(pid=w[0], name="BlackBone Live window (Spotify / YouTube)", exe="msedgewebview2.exe", inapp=True, silent=True)
        return sorted(found.values(), key=lambda x: (not x["inapp"], x["name"]))

    def resolve(self):
        pl = self.players()
        if self.pid_req:
            for p in pl:
                if p["pid"] == int(self.pid_req): return p
            return dict(pid=int(self.pid_req), name="the selected app", exe="", inapp=False)
        if self.hint:
            for p in pl:
                if self.hint in p["exe"].lower() or self.hint in p["name"].lower(): return p
        live = [p for p in pl if not p.get("silent")]
        if live: return live[0]
        if pl: return pl[0]
        raise RuntimeError("No app is playing sound yet. Start a song in Spotify (or any player), then press Convert.")

    # ---- capture ----
    def start(self):
        Cap, SCfg = _proctap_api()
        if Cap is None: raise RuntimeError("Listening to an app needs 'proc-tap'. Run update.bat.")
        try: import psutil  # noqa: F401
        except Exception: raise RuntimeError("Listening to an app needs 'psutil'. Run update.bat.")
        p = self.resolve(); self.root = p["pid"]; self.name = p["name"]
        self.tap = None; last = None
        tries = []
        if SCfg is not None: tries += [lambda: Cap(self.root, SCfg(), on_data=self.on_data), lambda: Cap(self.root, config=SCfg(), on_data=self.on_data), lambda: Cap(pid=self.root, config=SCfg(), on_data=self.on_data)]
        tries += [lambda: Cap(self.root, on_data=self.on_data), lambda: Cap(pid=self.root, on_data=self.on_data)]
        for mk in tries:
            try: self.tap = mk(); break
            except TypeError as e: last = e
        if self.tap is None: raise RuntimeError(f"proc-tap has a different API than expected ({last}). Run update.bat; if it persists send the Log.")
        try:
            fm = self.tap.get_format() or {}
            if not isinstance(fm, dict): fm = {k: getattr(fm, k) for k in dir(fm) if not k.startswith("_") and not callable(getattr(fm, k, None))}
        except Exception: fm = {}
        for k in ("sample_rate", "samplerate", "rate", "sampleRate"):
            if fm.get(k): self.sr = int(fm[k]); break
        if fm.get("channels"): self.ch = max(1, int(fm["channels"]))
        self.tap.start()
        logger.info(f"Listening to '{self.name}' (process {self.root}), audio format {fm or 'unknown, guessing from the data'}")
        threading.Thread(target=self.pacer, daemon=True).start()
        if self.want_mute: threading.Thread(target=self.muter, daemon=True).start()

    def resample(self, x, sr):
        """Click-free linear resampler that keeps its phase between chunks."""
        r = sr / SR; x = np.concatenate([self.last, x]); L = len(x)
        n = int((L - 1 - self.pos) / r) + 1
        if n <= 0: self.last = x[-1:]; self.pos -= (L - 1); return np.zeros((0, 2), "float32")
        idx = self.pos + np.arange(n) * r; i0 = np.minimum(idx.astype(int), L - 2); fr = (idx - i0)[:, None]
        y = x[i0] * (1 - fr) + x[i0 + 1] * fr
        self.pos = self.pos + n * r - (L - 1); self.last = x[-1:]
        return y.astype("float32")

    def on_data(self, pcm, *a):
        try:
            ch = self.ch; pcm = bytes(pcm)
            if not pcm: return
            if self.fmt is None:      # decide float32 / int16 from the first non-silent chunks, then keep it
                f4 = np.frombuffer(pcm[: len(pcm) // 4 * 4], "<f4")
                if f4.size and np.any(f4):
                    ok = bool(np.all(np.isfinite(f4)) and float(np.abs(f4).max()) <= 4.0)
                    self.fmt = "f4" if ok else "i2"; logger.info(f"App audio samples are {'32-bit float' if ok else '16-bit integer'} ({self.ch} ch, {self.sr or 'rate unknown'} Hz)")
                else: return
            if self.fmt == "f4": x = np.frombuffer(pcm[: len(pcm) // 4 * 4], "<f4")
            else: x = np.frombuffer(pcm[: len(pcm) // 2 * 2], "<i2").astype("float32") / 32768.0
            bps = 4 if self.fmt == "f4" else 2
            x = x[: len(x) // ch * ch].reshape(-1, ch)
            x = np.repeat(x, 2, 1) if ch == 1 else x[:, :2]
            if self.gain != 1.0: x = np.clip(x * self.gain, -1.0, 1.0)
            if len(x): self.level = max(float(np.sqrt(np.mean(np.square(x)))), self.level * 0.6)
            sr = self.sr or (48000 if bps == 4 else 44100)
            if sr != SR: x = self.resample(x, sr)
            with self.lock:
                self.buf = np.concatenate([self.buf, x.astype("float32")]); self.got += len(x)
                if len(self.buf) > 3 * self.bf: self.buf = self.buf[-2 * self.bf:]     # never build up delay
        except Exception as e: logger.warning(f"App audio chunk error: {e}")

    def pacer(self):
        n = self.bf; t0 = time.perf_counter(); k = 0
        while not self.stop.is_set():
            with self.lock:
                if len(self.buf) >= n: blk = self.buf[:n].copy(); self.buf = self.buf[n:]
                else: blk = np.zeros((n, 2), "float32")          # the app is silent (paused): keep the pipeline flowing
            self.level *= 0.85
            try: self.qi.put_nowait(blk)
            except queue.Full:
                try: self.qi.get_nowait(); self.qi.put_nowait(blk)
                except Exception: pass
            k += 1; dt = t0 + k * n / SR - time.perf_counter()
            if dt > 0: self.stop.wait(dt)

    # ---- optional: silence the original in Windows, with a safety net ----
    def set_mute(self, on):
        try:
            import comtypes, psutil
            from pycaw.pycaw import AudioUtilities
            comtypes.CoInitialize()
            try:
                ids = {self.root} | {c.pid for c in psutil.Process(self.root).children(recursive=True)}
                for s in AudioUtilities.GetAllSessions():
                    if s.ProcessId in ids: s.SimpleAudioVolume.SetMute(1 if on else 0, None)
            finally: comtypes.CoUninitialize()
        except Exception as e: logger.warning(f"Could not (un)mute the app: {type(e).__name__}: {e}")

    def set_vol(self, v):
        """Lower (or restore, v=None) the original app's volume in the Windows mixer."""
        try:
            import comtypes, psutil
            from pycaw.pycaw import AudioUtilities
            comtypes.CoInitialize()
            try:
                ids = {self.root} | {c.pid for c in psutil.Process(self.root).children(recursive=True)}
                for i, s in enumerate(AudioUtilities.GetAllSessions()):
                    if s.ProcessId not in ids: continue
                    sv = s.SimpleAudioVolume; k = (s.ProcessId, i)
                    if v is None:
                        for kk, old in list(self.vol_saved.items()):
                            if kk[0] == s.ProcessId: sv.SetMasterVolume(old, None)
                    else:
                        cur = sv.GetMasterVolume(); self.vol_saved.setdefault(k, cur if cur > 0.05 else 1.0); sv.SetMasterVolume(v, None)
            finally: comtypes.CoUninitialize()
        except Exception as e: logger.warning(f"Could not change the app volume: {type(e).__name__}: {e}")

    def muter(self):
        """Mutes the original once sound is flowing. If that makes the captured sound vanish (some PCs capture after the mute),
        it un-mutes by itself and keeps converting, so you never end up with silence."""
        t_sound = t_mute = None; pre = peak = 0.0; verified = False; atten = False
        while not self.stop.is_set() and self.want_mute:
            now = time.time(); lv = self.level
            if t_mute is None:
                if lv > 0.01:
                    t_sound = t_sound or now
                    if now - t_sound >= 0.8: pre = lv; peak = 0.0; self.set_mute(True); self.muting = True; t_mute = now
                else: t_sound = None
            else:
                peak = max(peak, lv)
                if not verified and now - t_mute > 1.8:
                    if peak < 1e-4 and pre > 0.01:
                        # this PC captures AFTER the app's volume: mute would silence the capture too.
                        # So: un-mute, drop the app to 2 % and multiply the capture by 50 (float audio: nothing is lost).
                        self.set_mute(False); self.vol_saved = {}
                        self.set_vol(0.02); self.gain = 50.0; self.muting = True; atten = True
                        logger.warning("This PC captures after the app's volume: the original is lowered to 2% and the capture is boosted to compensate.")
                        t_mute = now; verified = True
                        continue
                    verified = True
                if atten: self.set_vol(0.02)
                else: self.set_mute(True)          # also catches sessions that start later (next track)
            self.stop.wait(0.3)

    def close(self):
        if self.vol_saved:
            try: self.set_vol(None)
            except Exception: pass
        t, self.tap = self.tap, None
        if t:
            for f in ("stop", "close"):
                try: getattr(t, f)()
                except Exception: pass
        self.want_mute = False
        if self.muting and self.root: self.set_mute(False)



# ===================== Effects rack + soundboard (pure numpy/scipy, block based, keeps its state between blocks) =====================
from scipy.signal import lfilter as _lfilter

def _bq(kind, f0, gain_db=0.0, q=0.707, fs=48000):
    """RBJ audio-EQ-cookbook biquads. Returns normalised (b, a)."""
    A = 10 ** (gain_db / 40.0); w = 2 * np.pi * min(f0, fs * 0.45) / fs; cw, sw = np.cos(w), np.sin(w); al = sw / (2 * q)
    if kind == "peak": b = [1 + al * A, -2 * cw, 1 - al * A]; a = [1 + al / A, -2 * cw, 1 - al / A]
    elif kind == "low":
        s = 2 * np.sqrt(A) * al
        b = [A * ((A + 1) - (A - 1) * cw + s), 2 * A * ((A - 1) - (A + 1) * cw), A * ((A + 1) - (A - 1) * cw - s)]; a = [(A + 1) + (A - 1) * cw + s, -2 * ((A - 1) + (A + 1) * cw), (A + 1) + (A - 1) * cw - s]
    elif kind == "high":
        s = 2 * np.sqrt(A) * al
        b = [A * ((A + 1) + (A - 1) * cw + s), -2 * A * ((A - 1) + (A + 1) * cw), A * ((A + 1) + (A - 1) * cw - s)]; a = [(A + 1) - (A - 1) * cw + s, 2 * ((A - 1) - (A + 1) * cw), (A + 1) - (A - 1) * cw - s]
    elif kind == "lp": b = [(1 - cw) / 2, 1 - cw, (1 - cw) / 2]; a = [1 + al, -2 * cw, 1 - al]
    elif kind == "hp": b = [(1 + cw) / 2, -(1 + cw), (1 + cw) / 2]; a = [1 + al, -2 * cw, 1 - al]
    else: b, a = [1, 0, 0], [1, 0, 0]
    b = np.array(b, "float64"); a = np.array(a, "float64"); return b / a[0], a / a[0]

class _Bi:
    """One biquad with its own state per channel."""
    def __init__(self): self.sig = None; self.ba = None; self.zi = {}
    def run(self, x, ch, sig, make):
        if sig != self.sig: self.sig = sig; self.ba = make()
        zi = self.zi.get(ch)
        if zi is None: zi = np.zeros(2)
        y, zi = _lfilter(self.ba[0], self.ba[1], x.astype("float64"), zi=zi); self.zi[ch] = zi
        return y.astype("float32")

class _Delay:
    """Feedback delay line that works on blocks of any size: s[n] = x[n] + g * s[n-D]."""
    def __init__(self): self.D = 0; self.buf = None
    def run(self, x, D, g):
        D = max(1, int(D))
        if D != self.D: self.D = D; self.buf = np.zeros(D, "float32")
        n = len(x); wet = np.empty(n, "float32"); i = 0
        while i < n:
            m = min(D, n - i); w = self.buf[:m]; wet[i:i + m] = w
            self.buf = np.concatenate([self.buf[m:], x[i:i + m] + g * w]); i += m
        return wet

class _Comb:
    def __init__(self, D): self.D = D; self.buf = np.zeros(D, "float32")
    def run(self, x, g):
        n = len(x); y = np.empty(n, "float32"); i = 0; D = self.D
        while i < n:
            m = min(D, n - i); c = x[i:i + m] + g * self.buf[:m]; y[i:i + m] = c; self.buf = np.concatenate([self.buf[m:], c]); i += m
        return y

class _AllPass:
    def __init__(self, D): self.D = D; self.xb = np.zeros(D, "float32"); self.yb = np.zeros(D, "float32")
    def run(self, x, g=0.5):
        n = len(x); y = np.empty(n, "float32"); i = 0; D = self.D
        while i < n:
            m = min(D, n - i); xc = x[i:i + m]; yc = -g * xc + self.xb[:m] + g * self.yb[:m]; y[i:i + m] = yc
            self.xb = np.concatenate([self.xb[m:], xc]); self.yb = np.concatenate([self.yb[m:], yc]); i += m
        return y

class _FXChan:
    """Everything one audio channel needs to keep between blocks."""
    def __init__(self, ch):
        self.ch = ch; self.eq = [_Bi(), _Bi(), _Bi()]; self.flt = [_Bi(), _Bi(), _Bi()]; self.tone = _Bi()
        self.echo = _Delay(); self.combs = [_Comb(d) for d in (1214, 1293, 1390, 1476)]; self.aps = [_AllPass(605), _AllPass(480)]
        self.hist = np.zeros(2400, "float32"); self.cg = 1.0

class FXRack:
    """Order: filter → EQ → distortion → robot → chorus → compressor → echo → reverb → limiter. Each module has an on switch."""
    KINDS = {"telephone": [("hp", 320, 0, .8), ("lp", 3300, 0, .8), ("peak", 1500, 3, 1.0)], "radio": [("hp", 180, 0, .7), ("lp", 5200, 0, .7), ("peak", 2200, 4, 1.0)],
             "megaphone": [("hp", 500, 0, 1.0), ("lp", 3000, 0, 1.0), ("peak", 1400, 6, 1.4)], "muffled": [("lp", 650, 0, .8), ("lp", 900, 0, .7)]}

    def __init__(self): self.ch = {}; self.phase = 0.0; self.lfo = 0.0; self.n = 0

    def reset(self): self.ch = {}; self.phase = 0.0; self.lfo = 0.0

    def process(self, x, P):
        """x: (n, channels) float32 at 48 kHz → same shape."""
        n, C = x.shape; y = np.empty_like(x, dtype="float32")
        if C != len(self.ch):
            self.ch = {c: _FXChan(c) for c in range(C)}
        t = np.arange(n) / SR; ph0, lf0 = self.phase, self.lfo
        for c in range(C):
            s = self.ch[c]; v = x[:, c].astype("float32")
            f = P.get("filt") or {}
            if f.get("on") and f.get("kind", "none") in self.KINDS:
                for i, (k, f0, g, q) in enumerate(self.KINDS[f["kind"]]): v = s.flt[i].run(v, c, (f["kind"], i), lambda k=k, f0=f0, g=g, q=q: _bq(k, f0, g, q))
            e = P.get("eq") or {}
            if e.get("on"):
                lo, mid, hi = float(e.get("lo", 0)), float(e.get("mid", 0)), float(e.get("hi", 0))
                if abs(lo) > .05: v = s.eq[0].run(v, c, ("l", lo), lambda: _bq("low", 120, lo, .8))
                if abs(mid) > .05: v = s.eq[1].run(v, c, ("m", mid), lambda: _bq("peak", 1300, mid, .9))
                if abs(hi) > .05: v = s.eq[2].run(v, c, ("h", hi), lambda: _bq("high", 6500, hi, .8))
            d = P.get("dist") or {}
            if d.get("on") and float(d.get("drive", 0)) > .01:
                k = 1 + float(d["drive"]) * 25; v = (np.tanh(v * k) / np.tanh(k)).astype("float32")
            r = P.get("robot") or {}
            if r.get("on"):
                hz = float(r.get("hz", 60)); m = float(r.get("mix", .6)); ring = np.sin(2 * np.pi * hz * t + ph0).astype("float32"); v = v * (1 - m) + v * ring * m
            ch_ = P.get("chorus") or {}
            if ch_.get("on"):
                depth = float(ch_.get("depth", .5)); mix = float(ch_.get("mix", .5)); lfo = np.sin(2 * np.pi * .9 * t + lf0)
                dl = (18 + 8 * depth * lfo) * SR / 1000.0; comb = np.concatenate([s.hist, v]); pos = len(s.hist) + np.arange(n) - dl
                i0 = np.floor(pos).astype(int); fr = (pos - i0).astype("float32"); wet = comb[i0] * (1 - fr) + comb[np.minimum(i0 + 1, len(comb) - 1)] * fr
                s.hist = comb[-2400:]; v = v * (1 - mix * .5) + wet * mix * .7
            co = P.get("comp") or {}
            if co.get("on"):
                thr, ratio, mk = float(co.get("thr", -18)), max(1.0, float(co.get("ratio", 3))), float(co.get("gain", 0)); w = 240; nb = max(1, n // w)
                seg = v[: nb * w].reshape(nb, w); lvl = 20 * np.log10(np.sqrt((seg ** 2).mean(1)) + 1e-9); gr = np.maximum(0, lvl - thr) * (1 - 1 / ratio)
                g = s.cg; ga = np.empty(nb)
                for i in range(nb):
                    a = 0.55 if gr[i] > g else 0.04; g = g + (gr[i] - g) * a; ga[i] = g
                s.cg = g; gain = 10 ** ((-ga + mk) / 20); gs = np.repeat(gain, w).astype("float32")
                if len(gs) < n: gs = np.concatenate([gs, np.full(n - len(gs), gs[-1] if len(gs) else 10 ** (mk / 20), "float32")])
                v = v * gs
            ec = P.get("echo") or {}
            if ec.get("on"):
                wet = s.echo.run(v, float(ec.get("ms", 280)) * SR / 1000.0, min(.85, float(ec.get("fb", .35)))); v = v + wet * float(ec.get("mix", .3))
            rv = P.get("rev") or {}
            if rv.get("on"):
                size = float(rv.get("size", .5)); g = .72 + .26 * size; mono = v * .25
                wet = sum(cb.run(mono, g) for cb in s.combs)
                for ap in s.aps: wet = ap.run(wet)
                tone = float(rv.get("tone", .6)); fc = 1500 + 7500 * tone; wet = s.tone.run(wet, c, ("t", round(fc)), lambda: _bq("lp", fc, 0, .707))
                v = v + wet * float(rv.get("mix", .25)) * 1.6
            y[:, c] = v
        self.phase = (ph0 + 2 * np.pi * float((P.get("robot") or {}).get("hz", 60)) * n / SR) % (2 * np.pi); self.lfo = (lf0 + 2 * np.pi * .9 * n / SR) % (2 * np.pi)
        a = np.abs(y); soft = a > .9                                       # gentle limiter so effects never clip
        if soft.any(): y = np.where(soft, np.sign(y) * (.9 + .095 * np.tanh((a - .9) / .1)), y).astype("float32")
        return np.nan_to_num(y, nan=0.0, posinf=0.0, neginf=0.0)

class Soundboard:
    """Short sound clips mixed into the output (and the recording, and the virtual microphone)."""
    def __init__(self, folder): self.dir = folder; self.cache = {}; self.voices = []; self.lock = threading.Lock(); self.vol = 0.8
    def load(self, name):
        if name in self.cache: return self.cache[name]
        p = self.dir / Path(name).name
        if not p.is_file(): raise FileNotFoundError(name)
        x = load_audio(p)
        if len(x) > SR * 120: x = x[: SR * 120]
        if len(self.cache) > 24: self.cache.pop(next(iter(self.cache)))
        self.cache[name] = x; return x
    def play(self, name):
        x = self.load(name)
        with self.lock: self.voices.append([x, 0, name])
        return len(x) / SR
    def stop_all(self):
        with self.lock: self.voices.clear()
    def mix_into(self, mix, n):
        if not self.voices: return mix
        add = np.zeros((n, 2), "float32")
        with self.lock:
            for v in self.voices:
                seg = v[0][v[1]:v[1] + n]; add[: len(seg)] += seg; v[1] += n
            self.voices = [v for v in self.voices if v[1] < len(v[0])]
        add *= self.vol
        return mix + (add.mean(1, keepdims=True) if mix.shape[1] == 1 else add)

SBDIR = ROOT / "soundboard"
SB = Soundboard(SBDIR)

# ---------- compute device: NVIDIA (CUDA) / AMD + Intel (DirectML) / CPU ----------
COMPUTE_FILE = ROOT / "compute.json"
def compute_pref():
    try:
        v = json.loads(COMPUTE_FILE.read_text(encoding="utf-8")).get("mode", "auto")
        return v if v in ("auto", "cuda", "dml", "cpu") else "auto"
    except Exception: return "auto"

def dml_ok():
    try:
        import torch_directml
        return torch_directml.device_count() > 0
    except Exception: return False

def dml_name():
    try:
        import torch_directml; return torch_directml.device_name(0)
    except Exception: return "DirectML GPU"

def apply_compute(cfg, force_cpu=False):
    """Pick the device. Falls back to CPU (never crashes) if the chosen one is missing."""
    mode = "cpu" if force_cpu else compute_pref()
    kind, name = "cpu", "CPU"
    if mode in ("auto", "cuda") and torch.cuda.is_available():
        kind, name = "cuda", torch.cuda.get_device_name(0)
    elif mode in ("auto", "dml") and dml_ok():
        import torch_directml
        cfg.device = torch_directml.device(); cfg.is_half = False; kind, name = "dml", dml_name()
    if kind == "cpu":
        cfg.device = "cpu"; cfg.is_half = False
    cfg.kind, cfg.devname = kind, name
    logger.info(f"Compute device: {kind} ({name}), requested mode: {mode}")
    return kind

class Engine:
    def __init__(self):
        self.cfg = Config()
        apply_compute(self.cfg)
        self.rvc = None
        self.in_stream = None
        self.out_stream = None
        self.running = False
        self.p = {
            "key": 0,
            "formant": 0.0,
            "index_rate": 0.3,
            "f0": "rmvpe",
            "block": 0.25,
            "extra": 2.5,
            "xfade": 0.05,
            "gain": 1.0,
            "bypass": False,
            "nr": False,
            "nr_db": 40,
            "sm": 40,
            "nr_mode": "fast",
            "la": 0.5,
            "mus": False,
            "mus_g": 0.6,
            "duck": 30,
            "mus_d": 0
        }
        self.lvl = [0.0, 0.0]
        self.muted = False; self.fx = FXRack(); self.rec_auto = False; self.rec_key = None
        self.ms = 0.0
        self.err = ""
        self.mon = None
        self.warn = ""
        self.df = None
        self.df_loading = False
        self.nrbuf = np.zeros(48000 + 12000, dtype="float32")
        self.stop_evt = threading.Event(); self.under = 0; self.drops = 0; self.primed = False; self.qh = None
        self.holds = {}; self.sm_g = 1.0; self.lp_fc = None; self.lp_sos = None; self.lp_zi = None
        self.dm = None; self.dm_loading = False; self.dm_name = ""; self.dmbuf = None
        self.model_name = ""; self.t_start = 0.0
        self.file_name = ""; self.file_pos = 0.0; self.file_len = 0.0; self.last_voice = None; self.app_tap = None
        self.rec = None; self.rec_lock = threading.Lock(); self.rec_n = 0; self.rec_name = ""
        self.mus_tmp = None; self.duck_g = 1.0; self.mdl = None; self.in_ch = 1

    def ensure_df(self):
        if self.df is not None or self.df_loading: return
        self.df_loading = True
        try:
            import types
            if "torchaudio.backend.common" not in sys.modules:
                b = types.ModuleType("torchaudio.backend"); c = types.ModuleType("torchaudio.backend.common")
                class AudioMetaData: pass
                c.AudioMetaData = AudioMetaData; b.common = c
                sys.modules["torchaudio.backend"] = b; sys.modules["torchaudio.backend.common"] = c
            from df.enhance import init_df, enhance
            logger.info("Loading DeepFilterNet3 (music/noise removal)...")
            m, st, _ = init_df(post_filter=False, log_level="WARNING")
            self.df_enh = enhance; self.df = (m, st)
            logger.info("DeepFilterNet3 ready.")
        except Exception as e:
            self.warn = f"Music removal unavailable ({type(e).__name__}: {e}). Run update.bat"
            logger.error(self.warn); self.p["nr"] = False
        finally:
            self.df_loading = False

    def rec_start(self, label="", fname=None):
        with self.rec_lock:
            if self.rec: return self.rec_name
            safe = re.sub(r"[^\w\-]+", "_", label)[:40].strip("_") or "take"
            if fname:
                self.rec_name = fname + ".wav"
                if (RECS / self.rec_name).exists(): self.rec_name = f"{fname} {time.strftime('%H-%M-%S')}.wav"
            else: self.rec_name = time.strftime("%Y-%m-%d_%H-%M-%S") + "_" + safe + ".wav"
            w = wave.open(str(RECS / self.rec_name), "wb")
            w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
            self.rec = w; self.rec_n = 0
            logger.info(f"Recording started: {self.rec_name}")
            return self.rec_name

    def rec_stop(self):
        with self.rec_lock:
            if not self.rec: return ""
            try: self.rec.close()
            except Exception: pass
            self.rec = None
            logger.info(f"Recording saved: {self.rec_name}")
            return self.rec_name

    def rec_write(self, b):
        with self.rec_lock:
            if not self.rec: return
            st = np.repeat(b, 2, axis=1) if b.shape[1] == 1 else b[:, :2]
            self.rec.writeframes((np.clip(st, -1, 1) * 32767).astype("<i2").tobytes()); self.rec_n += st.shape[0]

    def stop(self):
        self.rec_stop()
        self.running = False
        self.stop_evt.set()
        t, self.app_tap = self.app_tap, None
        if t:
            try: t.close()
            except Exception: pass
        for s in ['in_stream', 'out_stream', 'hp_stream', 'mon']:
            st = getattr(self, s, None)
            if st:
                try:
                    st.abort()
                    st.close()
                except Exception:
                    pass
                setattr(self, s, None)
        logger.info("Audio streams stopped.")

    def monitor(self, on, dev=None):
        if self.mon:
            try:
                self.mon.abort()
                self.mon.close()
            except Exception:
                pass
            self.mon = None
        if on and not self.running:
            try:
                def cb_mon(ind, fr, t, st):
                    self.lvl[0] = float(np.abs(ind).max())
                sr = int(sd.query_devices(dev)['default_samplerate'])
                self.mon = sd.InputStream(device=dev, channels=1, samplerate=sr, callback=cb_mon)
                self.mon.start()
                logger.info(f"Microphone test started on device {dev}")
            except Exception as e:
                self.err = f'{type(e).__name__}: {e}'
                logger.error(f"Microphone test error: {self.err}")
                self.mon = None

    def start(self, d):
        self.monitor(False)
        self.stop()
        self.err = ""
        try:
            self.p.update(d.get("params", {}))
            p = self.p
            dev = self.cfg.device
            idx = d.get("index") or ""
            rate = p["index_rate"] if idx else 0
            
            model_path = str(MODELS / d["model"]); self.model_name = Path(d["model"]).stem
            index_path = str(MODELS / idx) if idx else ""
            
            logger.info(f"Starting RVC engine with model: {d['model']}, index: {idx}")
            
            self.warn = ""
            def build(ip, r):
                return rtrvc.RVC(p["key"], p["formant"], model_path, ip, r, self.cfg, None)
            try:
                self.rvc = build(index_path, rate)
            except Exception as idx_err:
                logger.warning(f"Index could not be loaded ({idx_err}). Starting without index...")
                self.warn = "Index not compatible: using the model without index."
                idx = ""; self.rvc = build("", 0)
            if p.get("nr"): self.ensure_nr()
            tgt_sr = getattr(self.rvc, "tgt_sr", getattr(self.rvc, "sampling_rate", getattr(self.rvc, "sr", 48000)))

            zc = SR // 100
            self.zc = zc
            self.bf = int(round(p["block"] * SR / zc)) * zc
            self.bf16 = 160 * self.bf // zc
            self.xf = int(round(p["xfade"] * SR / zc)) * zc
            self.sbf = min(self.xf, 4 * zc)
            self.ssf = zc
            self.ef = int(round(p["extra"] * SR / zc)) * zc
            f32 = torch.float32
            self.inp = torch.zeros(self.ef + self.xf + self.ssf + self.bf, device=dev, dtype=f32)
            self.inp16 = torch.zeros(160 * self.inp.shape[0] // zc, device=dev, dtype=f32)
            self.sola = torch.zeros(self.sbf, device=dev, dtype=f32)
            self.skip = self.ef // zc
            self.retlen = (self.bf + self.sbf + self.ssf) // zc
            self.fin = torch.sin(0.5 * np.pi * torch.linspace(0.0, 1.0, steps=self.sbf, device=dev, dtype=f32)) ** 2
            self.fout = 1 - self.fin
            self.rs1 = tat.Resample(orig_freq=SR, new_freq=16000, dtype=f32).to(dev)
            self.rs2 = tat.Resample(orig_freq=tgt_sr, new_freq=SR, dtype=f32).to(dev) if tgt_sr != SR else None
            self.dev = dev
            try:   # dry run: warms up the GPU and reveals index problems early
                self.rvc.infer(self.inp16, self.bf16, self.skip, self.retlen, p["f0"])
            except Exception as e1:
                if not idx: raise
                logger.warning(f"Inference with index failed ({e1}). Retrying without index...")
                self.warn = "Index not compatible: using the model without index."
                self.rvc = build("", 0)
                self.rvc.infer(self.inp16, self.bf16, self.skip, self.retlen, p["f0"])

            if d.get("offline"): return          # models + buffers ready, no audio devices (used by song rendering)

            in_dev = d.get("in_dev"); out_dev = d["out_dev"]; hp_dev = d.get("hp_dev")
            if hp_dev in ("", None, -1): hp_dev = None
            self.nrbuf[:] = 0; self.holds = {}; self.duck_g = 1.0; self.mdl = None; self.mus_tmp = None; self.sm_g = 1.0; self.lp_fc = None; self.stop_evt = threading.Event(); self.under = 0; self.drops = 0; self.primed = False
            self.qi = queue.Queue(maxsize=6); self.qo = queue.Queue(maxsize=6)
            self.qh = queue.Queue(maxsize=6) if hp_dev is not None else None

            def mk_out(q, dev):
                ch = 2 if sd.query_devices(dev)["max_output_channels"] >= 2 else 1
                def ocb(outdata, frames, ti, status):
                    if not self.primed:
                        outdata.fill(0); return
                    try: b = q.get_nowait()
                    except queue.Empty:
                        outdata.fill(0); self.under += 1; return
                    if b.shape[1] > outdata.shape[1]: b = b.mean(1, keepdims=True)
                    outdata[:] = b
                return sd.OutputStream(device=dev, samplerate=SR, blocksize=self.bf, channels=ch, dtype="float32",
                                       callback=ocb, extra_settings=self.extra(dev))

            def icb(indata, frames, ti, status):
                try: self.qi.put_nowait(indata.copy())
                except queue.Full:
                    self.drops += 1
                    try: self.qi.get_nowait()
                    except queue.Empty: pass

            self.out_stream = mk_out(self.qo, out_dev)
            self.hp_stream = mk_out(self.qh, hp_dev) if hp_dev is not None else None
            fpath = d.get("file"); use_app = bool(d.get("app")) and not fpath
            if use_app:                    # the audio of this app's own Spotify / YouTube window is the input
                self.file_name = ""; self.in_ch = 2
                self.app_tap = AppTap(self.bf, self.qi, self.stop_evt, mute=bool(d.get("mute")), pid=d.get("app_pid"), hint=str(d.get("app_hint") or "")); self.app_tap.start()
            elif fpath:                      # a song file is the input: converted live, in real time
                audio = load_audio(SONGS / Path(fpath).name); self.in_ch = 2
                self.file_name = Path(fpath).name; self.file_len = audio.shape[0] / SR; self.file_pos = 0.0
            else:
                self.file_name = ""
                self.in_ch = 2 if (p.get("mus") and p.get("nr") and sd.query_devices(in_dev)["max_input_channels"] >= 2) else 1
                self.in_stream = sd.InputStream(device=in_dev, samplerate=SR, blocksize=self.bf, channels=self.in_ch, dtype="float32",
                                                callback=icb, extra_settings=self.extra(in_dev))
            self.worker = threading.Thread(target=self.work, daemon=True); self.worker.start()
            self.out_stream.start()
            if self.hp_stream: self.hp_stream.start()
            if fpath: threading.Thread(target=self.feeder, args=(audio, self.stop_evt), daemon=True).start()
            elif self.in_stream: self.in_stream.start()
            self.running = True; self.t_start = time.time()
            logger.info(f"Streams started. Input {fpath or in_dev} -> Output {out_dev}" + (f" + monitor {hp_dev}" if hp_dev is not None else ""))
        except Exception as e:
            self.err = f"{type(e).__name__}: {e}"
            logger.error(f"Error while starting: {self.err}")
            self.stop()
            if getattr(self.cfg, "kind", "") == "dml" and not d.get("_cpu_retry"):     # AMD path failed: retry on the CPU instead of giving up
                logger.warning("DirectML failed, retrying on the CPU.")
                apply_compute(self.cfg, force_cpu=True); self.warn = "The AMD GPU could not run this model, so the CPU is used."
                self.start({**d, "_cpu_retry": True})

    def want_dm(self):
        return "htdemucs_ft" if self.p.get("nr_mode") == "max" else "htdemucs"

    def need_nr(self):
        m = self.p.get("nr_mode", "fast")
        return (m in ("fast", "max") and self.df is None) or (m in ("demucs", "max") and (self.dm is None or self.dm_name != self.want_dm()))

    def ensure_nr(self):
        m = self.p.get("nr_mode", "fast")
        if m in ("demucs", "max"): self.ensure_dm()
        if self.p.get("nr_mode") in ("fast", "max"): self.ensure_df()

    def ensure_dm(self):
        want = self.want_dm()
        if (self.dm is not None and self.dm_name == want) or self.dm_loading: return
        self.dm_loading = True
        try:
            from demucs.pretrained import get_model
            logger.info(f"Loading Demucs {want} (first run downloads the weights, this can take a few minutes)...")
            m = get_model(want)
            if hasattr(m, "models"):
                if len(m.models) > 1:      # htdemucs_ft: keep only the vocals specialist model
                    vi0 = m.models[0].sources.index("vocals")
                    k = max(range(len(m.models)), key=lambda i: m.weights[i][vi0])
                    m = m.models[k]
                else:
                    m = m.models[0]
            m.use_train_segment = False
            dev = self.cfg.device
            m = m.to(dev).eval()
            test = torch.zeros(1, 2, 110250, device=dev)
            try:
                with torch.inference_mode(): m(test)
            except Exception as e1:
                logger.warning(f"Demucs short-window mode not supported ({e1}): using the standard window (heavier).")
                m.use_train_segment = True
                with torch.inference_mode(): m(test)
            self.dm_vi = m.sources.index("vocals")
            self.dm_in = tat.Resample(SR, 44100).to(dev); self.dm_out = tat.Resample(44100, SR).to(dev)
            if self.dmbuf is None: self.dmbuf = torch.zeros(2, 110250, device=dev)
            self.dm = m; self.dm_name = want
            logger.info(f"Demucs {want} ready.")
        except Exception as e:
            self.warn = f"Quality method unavailable ({type(e).__name__}: {e}). Run update.bat. Using the Fast method."
            logger.error(self.warn); self.p["nr_mode"] = "fast"; self.dm_loading = False
            self.ensure_df()
        finally:
            self.dm_loading = False

    def sep_demucs(self, x2, n):
        """Isolate the voice with Demucs (and the music bed if needed). Looks 'la' seconds ahead: more context = better quality."""
        la = int(max(0.1, float(self.p.get("la", 0.5))) * 44100); ov = 441
        xt = torch.from_numpy(np.ascontiguousarray(x2.T)).to(self.dev)
        if xt.shape[0] == 1: xt = xt.repeat(2, 1)
        x44 = self.dm_in(xt[:2]); k = x44.shape[1]
        self.dmbuf = torch.cat([self.dmbuf[:, k:], x44], 1)
        mix = self.dmbuf[None]
        mu = mix.mean(); sdv = mix.std() + 1e-6
        with torch.inference_mode():
            st = self.dm((mix - mu) / sdv)[0]
        vs = st[self.dm_vi]
        voc = vs.mean(0) * sdv + mu
        v = self.glue(self.dm_out(voc[-(la + k + ov):-la]).cpu().numpy().astype("float32"), n, "dm")
        if self.p.get("mus"):
            if self.dm_name == "htdemucs_ft": inst = (mix[0] - mu) - vs * sdv      # original minus voice: nothing is lost
            else: inst = (st.sum(0) - vs) * sdv                                    # sum of the other stems, stereo
            self.mus_tmp = self.glue(self.dm_out(inst[:, -(la + k + ov):-la]).cpu().numpy().astype("float32"), n, "dmi")
        return v

    def df_block(self, x, n, music=False):
        self.nrbuf[:-n] = self.nrbuf[n:].copy(); self.nrbuf[-n:] = x
        y = self.df_enh(self.df[0], self.df[1], torch.from_numpy(self.nrbuf.copy())[None], pad=True, atten_lim_db=float(self.p["nr_db"]))
        v = self.glue(y[0].cpu().numpy().astype("float32"), n, "df")
        if music and self.p.get("mus"):
            self.mus_tmp = (self.glue(self.nrbuf.copy(), n, "dry") - v)[None, :]   # residue = original - voice
        return v

    def glue(self, y, n, key="df", ov=480):
        """Join blocks with a 10 ms crossfade (also for stereo): no clicks at block edges."""
        seg = y[..., -(n + ov):]
        out = seg[..., :n].copy()
        hold = self.holds.get(key)
        if hold is not None and hold.shape == seg[..., n:].shape:
            fi = np.sin(0.5 * np.pi * np.linspace(0, 1, ov, dtype="float32")) ** 2
            out[..., :ov] = hold * (1 - fi) + out[..., :ov] * fi
        self.holds[key] = seg[..., n:].copy()
        return out

    def mdelay(self, m, d):
        """Delay the song by d samples to line it up with the converted voice."""
        if d <= 0: return m
        d = min(d, 14400)
        if self.mdl is None or self.mdl.shape[0] != m.shape[0]: self.mdl = np.zeros((m.shape[0], 14400), dtype="float32")
        buf = np.concatenate([self.mdl, m], 1); self.mdl = buf[:, -14400:]
        return buf[:, -(m.shape[1] + d):-d]

    def smooth(self, x, sm):
        """Soft gate (5 ms attack, 80-380 ms release) + gentle high cut: removes music residue between phrases."""
        from scipy.signal import butter, sosfilt
        n = x.shape[0]; fr = 480; k = n // fr
        if k > 0:
            rms = np.sqrt((x[:k * fr].reshape(k, fr) ** 2).mean(1) + 1e-12)
            thr = 10 ** (-50 / 20)
            tgt = np.clip((rms - thr) / (thr * 3), 0, 1)
            att = 1 - np.exp(-fr / SR / 0.005); rel = 1 - np.exp(-fr / SR / (0.08 + sm / 100 * 0.3))
            g = np.empty(k, dtype="float32"); cur = self.sm_g
            for i in range(k):
                cur += (tgt[i] - cur) * (att if tgt[i] > cur else rel); g[i] = cur
            self.sm_g = float(cur)
            x = x * np.interp(np.arange(n), (np.arange(k) + .5) * fr, g).astype("float32")
        fc = 16000 - sm * 70
        if fc != self.lp_fc:
            self.lp_sos = butter(2, fc / (SR / 2), output="sos"); self.lp_zi = np.zeros((1, 2)); self.lp_fc = fc
        y, self.lp_zi = sosfilt(self.lp_sos, x, zi=self.lp_zi)
        return y.astype("float32")

    def pipeline_delay(self):
        """Samples by which the converted output lags the input (lookahead + block joins)."""
        p = self.p
        if not p.get("nr"): return 0
        m = p.get("nr_mode", "fast"); d = 0
        if m in ("demucs", "max") and self.dm is not None: d += int(round(float(p.get("la", 0.5)) * SR)) + 480
        if m in ("fast", "max") and self.df is not None: d += 480
        return d

    def feeder(self, audio, stop):
        """Feeds a song file into the live pipeline at real-time speed."""
        n = self.bf; N = audio.shape[0]; tail = self.pipeline_delay() + SR; t0 = time.perf_counter(); k = 0; i = 0
        while not stop.is_set() and i < N + tail:
            blk = audio[i:i + n] if i < N else np.zeros((0, 2), "float32")
            if blk.shape[0] < n: blk = np.pad(blk, ((0, n - blk.shape[0]), (0, 0)))
            while not stop.is_set():
                try: self.qi.put(blk, timeout=0.5); break
                except queue.Full: pass
            i += n; k += 1; self.file_pos = min(i, N) / SR
            dt = t0 + k * n / SR - time.perf_counter()
            if dt > 0: stop.wait(dt)
        if not stop.is_set():
            stop.wait(1.0)
            threading.Thread(target=self.stop, daemon=True).start()

    def extra(self, dev):
        try:
            if "WASAPI" in sd.query_hostapis(sd.query_devices(dev)["hostapi"])["name"]:
                return sd.WasapiSettings(auto_convert=True)
        except Exception: pass
        return None

    def work(self):
        n = 0
        while not self.stop_evt.is_set():
            try: x = self.qi.get(timeout=0.2)
            except queue.Empty: continue
            try: out = self.process(x)
            except Exception as e:
                self.err = f"{type(e).__name__}: {e}"; logger.error(f"Processing error: {self.err}"); out = np.zeros((x.shape[0], 1), dtype="float32")
            if self.rec: self.rec_write(out)
            for q in (self.qo, self.qh):
                if q is None: continue
                if q.full():
                    try: q.get_nowait()
                    except queue.Empty: pass
                q.put(out)
            n += 1
            if n == 2: self.primed = True

    def process(self, x2):
        t0 = time.perf_counter(); p = self.p; n = x2.shape[0]
        x = x2.mean(1).astype("float32") if x2.shape[1] > 1 else x2[:, 0].copy()
        self.lvl[0] = float(np.abs(x2).max()); self.mus_tmp = None
        if p.get("nr"):
            mode = p.get("nr_mode", "fast")
            if mode in ("demucs", "max") and self.dm is not None: x = self.sep_demucs(x2, n)
            if mode in ("fast", "max") and self.df is not None: x = self.df_block(x, n, mode == "fast")
            if p.get("sm", 0) > 0: x = self.smooth(x, float(p["sm"]))
        if p["bypass"]:
            out = np.clip(x * p["gain"], -1, 1)
        else:
            self.inp[:-self.bf] = self.inp[self.bf:].clone()
            self.inp[-n:] = torch.from_numpy(x).to(self.dev)
            self.inp16[:-self.bf16] = self.inp16[self.bf16:].clone()
            self.inp16[-160 * (n // self.zc + 1):] = self.rs1(self.inp[-n - 2 * self.zc:])[160:]
            w = self.rvc.infer(self.inp16, self.bf16, self.skip, self.retlen, p["f0"])
            if self.rs2 is not None: w = self.rs2(w)
            conv = w[None, None, :self.sbf + self.ssf]
            num = F.conv1d(conv, self.sola[None, None, :])
            den = torch.sqrt(F.conv1d(conv ** 2, torch.ones(1, 1, self.sbf, device=self.dev)) + 1e-8)
            w = w[torch.argmax(num[0, 0] / den[0, 0]).item():]
            w[:self.sbf] *= self.fin; w[:self.sbf] += self.sola * self.fout
            self.sola[:] = w[self.bf:self.bf + self.sbf]
            out = (w[:self.bf] * p["gain"]).clamp(-1, 1).cpu().numpy()
            self.ms = (time.perf_counter() - t0) * 1000
        self.last_voice = out
        mix = out[:, None]
        fxp = p.get("fx")
        if fxp and fxp.get("on"):                                        # effects only touch the voice, never the song under it
            try: mix = self.fx.process(mix, fxp)
            except Exception as e: logger.warning(f"Effects error: {e}"); self.fx.reset()
        m = self.mus_tmp
        if p.get("mus") and m is not None and m.shape[1] == n:
            m = self.mdelay(m, int(float(p.get("mus_d", 0)) * 48))
            env = float(np.sqrt((out ** 2).mean()))                      # dip the song while the voice is speaking
            tgt = 1.0 - float(p.get("duck", 30)) / 100.0 * min(1.0, env / 0.05)
            g0 = self.duck_g; self.duck_g = g0 + (tgt - g0) * (0.7 if tgt < g0 else 0.25)
            ramp = np.linspace(g0, self.duck_g, n, dtype="float32")
            mix = mix + (m * ramp[None, :] * float(p.get("mus_g", 0.6))).T
        mix = SB.mix_into(mix, n)
        if self.muted: mix = mix * 0.0
        mix = np.clip(mix, -1, 1).astype("float32")
        self.lvl[1] = float(np.abs(mix).max())
        return mix

    def live(self, params):
        self.p.update(params)
        if self.p.get("nr") and self.need_nr():
            threading.Thread(target=self.ensure_nr, daemon=True).start()
        if not self.rvc:
            return
        self.rvc.change_key(self.p["key"])
        self.rvc.change_formant(self.p["formant"])
        self.rvc.change_index_rate(self.p["index_rate"])

splash_say("Starting the engine…")
E = Engine()

@app.get("/", response_class=HTMLResponse)
def index():
    return (ROOT / "index.html").read_text(encoding="utf-8")

def scan():
    out = []
    for pth in sorted(MODELS.rglob("*.pth")):
        if pth.name[:2] in ("G_", "D_"):
            continue
        idx = sorted(x.relative_to(MODELS).as_posix() for x in pth.parent.glob("*.index") if not x.name.lower().startswith("trained"))
        best = next((x for x in idx if pth.stem.lower() in x.lower()), idx[0] if idx else "")
        rel = pth.relative_to(MODELS)
        out.append(dict(
            id=rel.as_posix(), name=pth.stem,
            folder=rel.parent.as_posix() if rel.parent != Path(".") else "",
            mb=round(pth.stat().st_size / 1048576, 1), indexes=idx, best=best
        ))
    return out

def default_dev(k):
    try:
        v = sd.default.device[k]
        return v if v >= 0 else sd.query_hostapis(0)["default_input_device" if k == 0 else "default_output_device"]
    except Exception:
        return -1

@app.get("/api/info")
def info(refresh: int = 0):
    if refresh and not E.running:
        try:
            E.monitor(False)
            sd._terminate()
            sd._initialize()
        except Exception:
            pass
    api = sd.query_hostapis()
    devs = []
    for i, d in enumerate(sd.query_devices()):
        devs.append(dict(id=i, name=d["name"], api=api[d["hostapi"]]["name"], i=d["max_input_channels"], o=d["max_output_channels"]))
    return dict(devices=devs, models=scan(), default=[default_dev(0), default_dev(1)],
                gpu=getattr(E.cfg, "devname", "CPU"), compute=dict(mode=compute_pref(), kind=getattr(E.cfg, "kind", "cpu"), cuda=torch.cuda.is_available(), dml=dml_ok(), cpus=os.cpu_count()))

@app.post("/api/upload")
async def upload(file: UploadFile = File(...), path: str = Form(...)):
    parts = [p for p in Path(path.replace("\\", "/")).parts if p not in ("..", "/", "") and ":" not in p]
    if not parts or Path(parts[-1]).suffix.lower() not in (".pth", ".index"):
        return {"skipped": True}
    dst = MODELS.joinpath(*parts)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with open(dst, "wb") as f:
        shutil.copyfileobj(file.file, f, 1 << 20)
    logger.info(f"File uploaded: {path}")
    return {"ok": True}

@app.post("/api/delete")
def delete(d: dict = Body(...)):
    p = (MODELS / d["id"]).resolve()
    if MODELS.resolve() not in p.parents:
        return {"ok": False}
    if p.parent == MODELS.resolve():
        p.unlink(missing_ok=True)
        for x in MODELS.glob(p.stem + "*.index"):
            x.unlink()
    else:
        shutil.rmtree(p.parent, ignore_errors=True)
    logger.info(f"Model deleted: {d['id']}")
    return {"ok": True}

@app.post("/api/monitor")
def monitor(d: dict = Body(...)):
    E.monitor(bool(d.get("on")), d.get("in_dev"))
    return state()

@app.get("/api/state")
def state():
    lat = (E.p["block"] * 1000 + E.p["xfade"] * 1000 + E.ms) if E.running else 0
    if E.running and E.p.get("nr") and E.p.get("nr_mode") in ("demucs", "max"): lat += E.p.get("la", 0.5) * 1000
    return dict(pv=dict(bypass=bool(E.p.get("bypass")), nr=bool(E.p.get("nr")), mus=bool(E.p.get("mus")), key=int(E.p.get("key", 0))), muted=E.muted, hk_ev=HK.ev, hk_msg=HK.msg, running=E.running, monitor=E.mon is not None, lvl=E.lvl, ms=round(E.ms), latency=round(lat), err=E.err, warn=E.warn, under=E.under, drops=E.drops, rec=E.rec is not None, rec_s=round(E.rec_n / SR), app=E.app_tap is not None, app_name=(E.app_tap.name if E.app_tap else ""), app_lvl=round(E.app_tap.level, 4) if E.app_tap else 0, app_mute_failed=bool(E.app_tap and E.app_tap.mute_failed), app_muting=bool(E.app_tap and E.app_tap.muting), file=E.file_name, file_pos=round(E.file_pos, 1), file_len=round(E.file_len, 1), nr_ready=(E.df is not None or E.p.get("nr_mode") == "demucs") and (E.dm is not None or E.p.get("nr_mode", "fast") == "fast"), nr_loading=E.df_loading or E.dm_loading)

@app.post("/api/compute")
def set_compute(d: dict = Body(...)):
    m = d.get("mode", "auto")
    if m not in ("auto", "cuda", "dml", "cpu"): return {"ok": False, "err": "Unknown mode"}
    try: COMPUTE_FILE.write_text(json.dumps({"mode": m}), encoding="utf-8")
    except Exception as e: return {"ok": False, "err": str(e)}
    return {"ok": True}

AMD = {"state": "idle", "msg": ""}
@app.post("/api/amd/install")
def amd_install():
    """Installs DirectML (AMD / Intel GPUs). Only meant for PCs without an NVIDIA card: it brings its own matching PyTorch."""
    if AMD["state"] == "run": return AMD
    if torch.cuda.is_available(): return {"state": "err", "msg": "An NVIDIA GPU is already working. Installing DirectML would replace its PyTorch, so it was not installed."}
    def job():
        import subprocess
        AMD.update(state="run", msg="Installing… this can take several minutes.")
        try:
            py = Path(sys.executable).with_name("python.exe"); py = py if py.exists() else Path(sys.executable)
            r = subprocess.run([str(py), "-m", "pip", "install", "torch-directml"], capture_output=True, text=True, creationflags=0x08000000 if os.name == "nt" else 0)
            logger.info("torch-directml install:\n" + (r.stdout or "")[-1500:] + (r.stderr or "")[-1500:])
            AMD.update(state="done" if r.returncode == 0 else "err", msg="Installed. Close and reopen the program." if r.returncode == 0 else "Install failed. See the Log tab.")
        except Exception as e: AMD.update(state="err", msg=f"{type(e).__name__}: {e}")
    threading.Thread(target=job, daemon=True).start()
    return AMD

@app.get("/api/amd/status")
def amd_status(): return AMD

@app.post("/api/start")
def start(d: dict = Body(...)):
    E.start(d)
    return state()

@app.get("/api/log")
def log():
    try: return {"lines": (ROOT / "server.log").read_text(encoding="utf-8", errors="ignore").splitlines()[-40:]}
    except Exception: return {"lines": []}

@app.post("/api/test_out")
def test_out(d: dict = Body(...)):
    try:
        dev = int(d["dev"]); t = np.arange(int(SR * 0.8)) / SR
        tone = (0.25 * np.sin(2 * np.pi * 440 * t) * np.minimum(1, np.minimum(t, 0.8 - t) * 20)).astype("float32")
        ch = 2 if sd.query_devices(dev)["max_output_channels"] >= 2 else 1
        sd.play(np.column_stack([tone] * ch), SR, device=dev, extra_settings=E.extra(dev))
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "err": f"{type(e).__name__}: {e}"}

@app.post("/api/stop")
def stop():
    E.stop()
    return state()

@app.post("/api/set")
def setp(d: dict = Body(...)):
    E.live(d)
    return {"ok": True}


# ===================== Voice model downloads (voice-models.com) =====================
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36 BlackBoneLive/1.0"}
VM = "https://voice-models.com"
EXT_BAD = re.compile(r"voice-models\.com|easyaivoice\.com|discord\.(gg|com)|twitter\.com|facebook\.com|youtube\.com|t\.me", re.I)
_vm_cache = {}
JOBS = {}

def http_get(url, timeout=25):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout)

def vm_parse(page):
    items, ends = [], []
    for m in re.finditer(r'<a\b[^>]*?href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', page, re.S | re.I):
        href = _html.unescape(m.group(1)).strip()
        txt = _html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
        mm = re.search(r"(?:voice-models\.com)?/model/([A-Za-z0-9_-]+)/?(?:[?#].*)?$", href)
        if mm and txt and not txt.lower().startswith(("run", "http")):
            items.append(dict(id=mm.group(1), title=txt, creator="", size="", dl="", url=f"{VM}/model/{mm.group(1)}")); ends.append(m.end()); continue
        if not items: continue
        cur = items[-1]
        if "/creator/" in href and not cur["creator"]: cur["creator"] = txt
        elif href.startswith("http") and not EXT_BAD.search(href) and not cur["dl"]: cur["dl"] = href
    for it, e in zip(items, ends):
        sz = re.search(r"([\d.,]+\s?(?:KB|MB|GB))", page[e:e + 700])
        if sz: it["size"] = sz.group(1)
    return items

@app.get("/api/vm/list")
def vm_list(path: str = "", page: int = 1):
    if path not in ("", "top", "female", "male"): path = ""
    url = f"{VM}/{path}"
    if page > 1: url += ("&" if "?" in url else "?") + f"page={page}"
    hit = _vm_cache.get(url)
    if hit and time.time() - hit[0] < 600: return {"items": hit[1]}
    try:
        items = vm_parse(http_get(url).read().decode("utf-8", "ignore"))
        _vm_cache[url] = (time.time(), items)
        return {"items": items}
    except Exception as e:
        return {"items": [], "err": f"Could not load voice-models.com ({type(e).__name__}: {e}). Use 'Open website' or paste a link."}

def resolve_link(url, depth=0):
    u = urllib.parse.urlparse(url); host = u.netloc.lower()
    if u.scheme not in ("http", "https") or host.split(":")[0] in ("localhost", "127.0.0.1", "0.0.0.0"):
        raise RuntimeError("Unsupported link")
    if host.endswith("voice-models.com") and "/model/" in u.path and depth < 2:
        page = http_get(url).read().decode("utf-8", "ignore")
        for m in re.finditer(r'<a\b[^>]*?href=["\']([^"\']+)["\']', page, re.I):
            h = _html.unescape(m.group(1)).strip()
            if h.startswith("http") and not EXT_BAD.search(h): return resolve_link(h, depth + 1)
        raise RuntimeError("No download link found on that model page")
    if host.endswith("huggingface.co"): return url.replace("/blob/", "/resolve/")
    if host.endswith(("drive.google.com", "docs.google.com")):
        m = re.search(r"/d/([\w-]{10,})", url) or re.search(r"[?&]id=([\w-]{10,})", url)
        if not m: raise RuntimeError("Could not read the Google Drive file id")
        return f"https://drive.usercontent.google.com/download?id={m.group(1)}&export=download&confirm=t"
    if host.endswith("mediafire.com"):
        page = http_get(url).read().decode("utf-8", "ignore")
        m = re.search(r'https://download[^"\']+mediafire[^"\']+', page)
        if not m: raise RuntimeError("MediaFire did not give a direct link. Open it in your browser.")
        return _html.unescape(m.group(0))
    if host.endswith("pixeldrain.com"):
        m = re.search(r"/u/(\w+)", u.path)
        if m: return f"https://pixeldrain.com/api/file/{m.group(1)}?download"
    if host.endswith("dropbox.com"): return re.sub(r"dl=0", "dl=1", url) if "dl=" in url else url + ("&" if "?" in url else "?") + "dl=1"
    if host.endswith(("mega.nz", "mega.co.nz")): raise RuntimeError("Mega links cannot be downloaded here. Open it in your browser and drop the files into Models.")
    return url

def dl_job(jid, url, title):
    j = JOBS[jid]; part = None
    try:
        j["state"] = "resolving"; direct = resolve_link(url)
        tmp = ROOT / "downloads_tmp"; tmp.mkdir(exist_ok=True); part = tmp / f"{jid}.part"
        j["state"] = "downloading"
        with http_get(direct, 60) as r, open(part, "wb") as f:
            j["total"] = int(r.headers.get("Content-Length") or 0)
            cd = r.headers.get("Content-Disposition", "")
            mm = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)", cd)
            fname = urllib.parse.unquote(mm.group(1)) if mm else urllib.parse.unquote(urllib.parse.urlparse(direct).path.split("/")[-1])
            while True:
                if j.get("cancel"): raise RuntimeError("Cancelled")
                b = r.read(1 << 20)
                if not b: break
                f.write(b); j["done"] += len(b)
        head = open(part, "rb").read(2048).lower()
        if b"<html" in head or b"<!doctype" in head: raise RuntimeError("The host returned a web page instead of a file (private, protected or removed link).")
        j["state"] = "installing"
        base = re.sub(r"\[[^\]]*\]", "", title or Path(fname).stem)
        name = re.sub(r"[^\w\-. ()]+", "_", base).strip(" ._")[:60] or "voice"
        dest = MODELS / name; n = 2
        while dest.exists(): dest = MODELS / f"{name} ({n})"; n += 1
        dest.mkdir(parents=True)
        low = fname.lower()
        if low.endswith((".rar", ".7z")): raise RuntimeError("RAR/7z archives are not supported. Extract it and drop the folder into Models.")
        if zipfile.is_zipfile(part) and not low.endswith((".pth", ".index")):
            with zipfile.ZipFile(part) as z:
                names = [n_ for n_ in z.namelist() if n_.lower().endswith((".pth", ".index")) and not n_.endswith("/") and Path(n_).name[:2] not in ("G_", "D_") and ".." not in n_]
                if names:
                    for n_ in names:
                        if z.getinfo(n_).file_size > 2_000_000_000: continue
                        with z.open(n_) as src, open(dest / Path(n_).name, "wb") as out: shutil.copyfileobj(src, out, 1 << 20)
                elif any(x.endswith("data.pkl") for x in z.namelist()):
                    shutil.copy(part, dest / (name + ".pth"))
                else: raise RuntimeError("No .pth / .index files found in that archive.")
        else:
            shutil.copy(part, dest / (Path(fname).name if low.endswith((".pth", ".index")) else name + ".pth"))
        if not list(dest.glob("*.pth")): raise RuntimeError("The download did not contain a .pth model.")
        j["folder"] = dest.name; j["state"] = "done"; logger.info(f"Installed voice: {dest.name}")
    except Exception as e:
        j["state"] = "error"; j["err"] = "Cancelled" if j.get("cancel") else f"{type(e).__name__}: {e}"
        logger.error(f"Download failed: {j['err']}")
        try:
            if "dest" in locals() and dest.exists() and not any(dest.iterdir()): dest.rmdir()
        except Exception: pass
    finally:
        try:
            if part and part.exists(): part.unlink()
        except Exception: pass

@app.post("/api/dl/start")
def dl_start(d: dict = Body(...)):
    url = (d.get("url") or "").strip()
    if not url.lower().startswith(("http://", "https://")): return {"ok": False, "err": "Paste a full link starting with https://"}
    jid = uuid.uuid4().hex[:8]
    JOBS[jid] = dict(id=jid, title=d.get("title") or url.split("/")[-1][:60], state="queued", done=0, total=0, err="", folder="", t=time.time())
    threading.Thread(target=dl_job, args=(jid, url, d.get("title") or ""), daemon=True).start()
    return {"ok": True, "id": jid}

@app.get("/api/dl/jobs")
def dl_jobs(): return {"jobs": sorted(JOBS.values(), key=lambda x: -x["t"])}

@app.post("/api/dl/cancel")
def dl_cancel(d: dict = Body(...)):
    if d.get("id") in JOBS: JOBS[d["id"]]["cancel"] = True
    return {"ok": True}

@app.post("/api/dl/clear")
def dl_clear():
    for k in [k for k, v in JOBS.items() if v["state"] in ("done", "error")]: JOBS.pop(k, None)
    return {"ok": True}

# ===================== Helpers: open links / Windows settings =====================
OPEN_OK = ("developer.spotify.com", "console.cloud.google.com", "discord.com", "open.spotify.com", "spotify.com", "youtube.com", "music.youtube.com", "soundcloud.com", "vb-audio.com", "voice-models.com", "huggingface.co")

@app.post("/api/open_url")
def open_url(d: dict = Body(...)):
    u = urllib.parse.urlparse(d.get("url", ""))
    if u.scheme == "https" and u.netloc.lower().removeprefix("www.").endswith(OPEN_OK) or u.scheme == "https" and d.get("any"):
        webbrowser.open(d["url"]); return {"ok": True}
    return {"ok": False}

@app.post("/api/open_sys")
def open_sys(d: dict = Body(...)):
    what = d.get("what")
    try:
        if what == "mixer": os.startfile("ms-settings:apps-volume")
        elif what == "sound": os.startfile("ms-settings:sound")
        elif what == "models": os.startfile(str(MODELS))
        elif what == "recs": os.startfile(str(RECS))
        elif what == "root": os.startfile(str(ROOT))
        return {"ok": True}
    except Exception as e: return {"ok": False, "err": str(e)}

# ===================== Covers: the song's art under a gradient (or a gradient alone) =====================
def _hsl(h, s_, l_):
    import colorsys
    r, g, b = colorsys.hls_to_rgb((h % 360) / 360.0, l_, s_); return np.array([r, g, b], "float32") * 255

def _png(rgb):
    import zlib, struct
    h, w, _ = rgb.shape; raw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(h))
    def ch(t, d): c = struct.pack(">I", len(d)) + t + d; return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + ch(b"IDAT", zlib.compress(raw, 6)) + ch(b"IEND", b"")

def gradient_array(seed, size=640):
    import hashlib
    h = int(hashlib.md5((seed or "x").encode("utf-8", "ignore")).hexdigest()[:6], 16) % 360
    c1, c2 = _hsl(h, 0.80, 0.55), _hsl(h + 55, 0.70, 0.30)
    yy, xx = np.mgrid[0:size, 0:size].astype("float32") / (size - 1); t = ((xx + yy) / 2)[..., None]
    img = c1 * (1 - t) + c2 * t
    glow = np.exp(-(((xx - 0.25) ** 2 + (yy - 0.2) ** 2) / 0.12))[..., None]; img = img + glow * 40
    return np.clip(img, 0, 255)

def make_cover(seed, thumb=None, size=640):
    """Returns (bytes, ext). With the song's art: art + coloured gradient + dark fade at the bottom. Without: a gradient."""
    g = gradient_array(seed, size)
    if thumb:
        try:
            from PIL import Image; import io
            im = Image.open(io.BytesIO(thumb)).convert("RGB"); w, h = im.size; m = min(w, h)
            im = im.crop(((w - m) // 2, (h - m) // 2, (w - m) // 2 + m, (h - m) // 2 + m)).resize((size, size))
            a = np.asarray(im, "float32"); yy = np.linspace(0, 1, size, dtype="float32")[:, None, None]
            out = a * 0.62 + g * 0.38; out = out * (1 - 0.45 * np.clip((yy - 0.55) / 0.45, 0, 1))
            buf = io.BytesIO(); Image.fromarray(np.clip(out, 0, 255).astype("uint8")).save(buf, "JPEG", quality=90); return buf.getvalue(), ".jpg"
        except Exception as e: logger.warning(f"Cover blend skipped ({type(e).__name__}); using the gradient only.")
    return _png(g.astype("uint8")), ".png"

def embedded_art(path):
    try:
        import av
        with av.open(str(path)) as c:
            for st in c.streams:
                if st.type == "video" and st.disposition & 4:      # attached_pic
                    for pk in c.demux(st):
                        if pk.size: return bytes(pk)
    except Exception: pass
    return None

def save_cover(stem, seed, thumb=None):
    try:
        data, ext = make_cover(seed, thumb)
        for e in (".jpg", ".png"): (RECS / (stem + e)).unlink(missing_ok=True)
        (RECS / (stem + ext)).write_bytes(data)
    except Exception as e: logger.warning(f"Could not make the cover: {e}")

# ===================== Recordings library =====================
def rec_path(name):
    p = (RECS / Path(name).name)
    if p.suffix.lower() not in (".wav", ".mp3") or not p.exists(): raise FileNotFoundError(name)
    return p

def rec_begin(model_hint="", auto=False):
    if E.rec: return E.rec_name
    model = E.model_name or Path(model_hint).stem; m = dict(MEDIA)
    live = m.get("title") and m.get("status") in ("playing", "paused") and (E.app_tap is not None or not E.file_name)
    title = m["title"] if live else (Path(E.file_name).stem if E.file_name else ""); artist = m.get("artist", "") if live else ""
    base = (f"{title} - {artist}" if title and artist else title) or "Live take"
    fname = re.sub(r'[\\/:*?"<>|]+', "", f"{base} ({model})" if model else base).strip(" .")[:90] or None
    name = E.rec_start(model, fname=fname); stem = Path(name).stem; E.rec_auto = auto; E.rec_key = m.get("key") if live else None
    try:
        (RECS / (stem + ".json")).write_text(json.dumps(dict(title=title or "Live take", artist=artist, album=m.get("album", "") if live else "", model=model,
                                                           key=int(E.p.get("key", 0)), ts=int(time.time()), src=m.get("app", "") if live else ("file" if E.file_name else "mic"))), encoding="utf-8")
        save_cover(stem, f"{title} {artist}", THUMBS.get(m.get("key")) if live else None)
    except Exception as e: logger.warning(f"Could not save the song info for this recording: {e}")
    return name

@app.post("/api/rec/start")
def rec_start(d: dict = Body(default={})):
    if not E.running: return {"ok": False, "err": "Start the engine first"}
    E.rec_auto = False; return {"ok": True, "name": rec_begin(d.get("model", ""))}

@app.post("/api/rec/stop")
def rec_stop(): return {"ok": True, "name": E.rec_stop()}

@app.get("/api/rec/list")
def rec_list():
    out = []
    for p in sorted([*RECS.glob("*.wav"), *RECS.glob("*.mp3")], key=lambda x: -x.stat().st_mtime):
        secs = audio_secs(p)
        try: meta = json.loads((RECS / (p.stem + ".json")).read_text(encoding="utf-8"))
        except Exception: meta = {}
        cover = any((RECS / (p.stem + e)).exists() for e in (".jpg", ".png"))
        mm = re.match(r"^(.*?)(?: - (.*?))?(?: \((.*?)\))?$", p.stem) if not meta else None
        out.append(dict(name=p.name, ext=p.suffix[1:].lower(), has_mp3=(RECS / (p.stem + ".mp3")).exists(), mb=round(p.stat().st_size / 1048576, 1), secs=secs, ts=int(meta.get("ts") or p.stat().st_mtime),
                        title=meta.get("title") or (mm.group(1) if mm else p.stem), artist=meta.get("artist") if meta else ((mm.group(2) or "") if mm else ""),
                        model=meta.get("model") if meta else ((mm.group(3) or "") if mm else ""), key=meta.get("key", 0), src=meta.get("src", ""),
                        cover=f"/api/rec/cover/{urllib.parse.quote(p.name)}" if cover else ""))
    return {"items": out, "active": E.rec_name if E.rec else ""}

from fastapi.responses import FileResponse

@app.get("/api/rec/file/{name}")
def rec_file(name: str):
    p = rec_path(name); return FileResponse(p, media_type="audio/mpeg" if p.suffix.lower() == ".mp3" else "audio/wav")

@app.get("/api/rec/cover/{name}")
def rec_cover(name: str):
    from fastapi.responses import Response
    p = rec_path(name)
    for e, mt in ((".jpg", "image/jpeg"), (".png", "image/png")):
        if (RECS / (p.stem + e)).exists(): return FileResponse(RECS / (p.stem + e), media_type=mt)
    return Response(status_code=404)

@app.post("/api/rec/delete")
def rec_delete(d: dict = Body(...)):
    try:
        p = rec_path(d["name"]); p.unlink()
        for e in (".json", ".jpg", ".png"): (RECS / (p.stem + e)).unlink(missing_ok=True)
        return {"ok": True}
    except Exception as e: return {"ok": False, "err": str(e)}

@app.post("/api/rec/rename")
def rec_rename(d: dict = Body(...)):
    try:
        p = rec_path(d["name"]); new = re.sub(r"[^\w\-. ()]+", "_", d["new"]).strip(" .")[:80] or p.stem
        q = RECS / (new if new.lower().endswith(p.suffix.lower()) else new + p.suffix)
        if q.exists(): return {"ok": False, "err": "A file with that name already exists"}
        p.rename(q)
        for e in (".json", ".jpg", ".png"):
            if (RECS / (p.stem + e)).exists(): (RECS / (p.stem + e)).rename(RECS / (q.stem + e))
        return {"ok": True, "name": q.name}
    except Exception as e: return {"ok": False, "err": str(e)}

@app.post("/api/rec/reveal")
def rec_reveal(d: dict = Body(...)):
    try:
        import subprocess; subprocess.Popen(["explorer", "/select,", str(rec_path(d["name"]))]); return {"ok": True}
    except Exception as e: return {"ok": False, "err": str(e)}

@app.post("/api/rec/save_as")
def rec_save_as(d: dict = Body(...)):
    try:
        import webview
        p = rec_path(d["name"]); w = webview.windows[0]
        kind = getattr(getattr(webview, "FileDialog", None), "SAVE", None) or webview.SAVE_DIALOG
        r = w.create_file_dialog(kind, save_filename=p.name)
        if not r: return {"ok": False, "err": "cancelled"}
        dst = r if isinstance(r, str) else r[0]
        shutil.copy(p, dst); return {"ok": True, "path": str(dst)}
    except Exception as e: return {"ok": False, "err": f"{type(e).__name__}: {e}"}


# ===================== Audio helpers =====================
def load_audio(path):
    """Decode any audio file to float32 stereo at 48 kHz."""
    import av
    c = av.open(str(path)); st = c.streams.audio[0]
    rs = av.AudioResampler(format="flt", layout="stereo", rate=SR); chunks = []
    def take(fr):
        if fr is None: return
        for f in (fr if isinstance(fr, list) else [fr]): chunks.append(f.to_ndarray().reshape(-1, 2).astype("float32"))
    for frame in c.decode(st): take(rs.resample(frame))
    take(rs.resample(None)); c.close()
    if not chunks: raise RuntimeError("Could not read any audio from that file")
    return np.concatenate(chunks)

def audio_secs(p):
    try:
        if Path(p).suffix.lower() == ".wav":
            with wave.open(str(p)) as w: return round(w.getnframes() / w.getframerate())
        import av
        with av.open(str(p)) as c: return round((c.duration or 0) / 1_000_000)
    except Exception: return 0

# ---- waveform (peaks) of a song or a recording, cached on disk ----
WAVE_DIR = ROOT / "wavecache"; WAVE_DIR.mkdir(exist_ok=True); WAVE_BINS = 220; _wave_lock = threading.Lock()

def wave_peaks(path, bins=WAVE_BINS):
    """Loudness profile of an audio file: `bins` values 0..1 (peak per slice), used to draw the waveform."""
    p = Path(path); st = p.stat(); key = re.sub(r"[^\w.-]+", "_", p.name)[:80] + f"_{st.st_size}_{int(st.st_mtime)}_{bins}.json"
    cf = WAVE_DIR / key
    try: return json.loads(cf.read_text(encoding="utf-8"))
    except Exception: pass
    x = None
    if p.suffix.lower() == ".wav":                      # fast path: plain 16-bit PCM, no decoder needed
        try:
            with wave.open(str(p)) as w:
                if w.getsampwidth() == 2:
                    ch = w.getnchannels(); raw = np.frombuffer(w.readframes(w.getnframes()), "<i2")
                    x = np.abs(raw[: len(raw) // ch * ch].reshape(-1, ch).astype("float32").max(1)) / 32768.0
        except Exception: x = None
    if x is None:
        import av
        c = av.open(str(p)); chunks = []
        try:
            rs = av.AudioResampler(format="flt", layout="mono", rate=8000)
            for fr in c.decode(c.streams.audio[0]):
                for f in (lambda r: r if isinstance(r, list) else [r])(rs.resample(fr)):
                    if f is not None: chunks.append(f.to_ndarray().reshape(-1).astype("float32"))
        finally: c.close()
        if not chunks: return [0.0] * bins
        x = np.abs(np.concatenate(chunks))
    n = len(x)
    if n == 0: return [0.0] * bins
    edges = np.linspace(0, n, bins + 1).astype(int)
    pk = np.array([x[a:b].max() if b > a else 0.0 for a, b in zip(edges[:-1], edges[1:])], dtype="float32")
    top = float(np.percentile(pk, 98)) or 1.0
    out = [round(float(v), 3) for v in np.clip(pk / top, 0, 1)]
    try: cf.write_text(json.dumps(out), encoding="utf-8")
    except Exception: pass
    return out

@app.get("/api/wave")
def api_wave(kind: str, name: str):
    try:
        base = SONGS if kind == "song" else RECS
        p = base / Path(name).name
        if not p.exists(): return {"ok": False, "peaks": []}
        with _wave_lock: return {"ok": True, "peaks": wave_peaks(p)}
    except Exception as e:
        logger.warning(f"Waveform failed for {name}: {type(e).__name__}: {e}"); return {"ok": False, "peaks": []}

def write_wav(path, st):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(st.shape[1]); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(st, -1, 1) * 32767).astype("<i2").tobytes())

def write_mp3(path, st):
    import lameenc
    enc = lameenc.Encoder(); enc.set_bit_rate(256); enc.set_in_sample_rate(SR); enc.set_channels(st.shape[1]); enc.set_quality(2)
    Path(path).write_bytes(bytes(enc.encode((np.clip(st, -1, 1) * 32767).astype("<i2").tobytes())) + bytes(enc.flush()))

# ===================== Songs: your own audio files (convert live, or render and save) =====================
SJOBS = {}
BLOCKED = re.compile(r"(spotify|youtube|youtu\.be|soundcloud|deezer|tidal|apple\.com|music\.amazon|napster|pandora|qobuz)", re.I)

def safe_name(n):
    n = re.sub(r"[^\w\-. ()\[\]]+", "_", Path(n).name).strip(" ._")[:100]
    return n or "song"

@app.post("/api/song/upload")
async def song_upload(file: UploadFile = File(...), name: str = Form(...)):
    n = safe_name(name)
    if Path(n).suffix.lower() not in AUDIO_EXT: return {"ok": False, "err": "Unsupported file type"}
    with open(SONGS / n, "wb") as f: shutil.copyfileobj(file.file, f, 1 << 20)
    return {"ok": True, "name": n}

@app.get("/api/song/list")
def song_list():
    return {"items": [dict(name=p.name, mb=round(p.stat().st_size / 1048576, 1), secs=audio_secs(p))
                      for p in sorted(SONGS.iterdir(), key=lambda x: -x.stat().st_mtime) if p.suffix.lower() in AUDIO_EXT]}

@app.get("/api/song/file/{name}")
def song_file(name: str):
    p = SONGS / Path(name).name
    if not p.exists(): raise FileNotFoundError(name)
    return FileResponse(p, media_type=mimetypes.guess_type(p.name)[0] or "audio/mpeg")

@app.post("/api/song/delete")
def song_delete(d: dict = Body(...)):
    (SONGS / Path(d["name"]).name).unlink(missing_ok=True); return {"ok": True}

def import_job(jid, url):
    j = SJOBS[jid]
    try:
        if BLOCKED.search(url): raise RuntimeError("Streaming services can't be downloaded here. Play the song and convert it live from the Streaming tab instead.")
        j["state"] = "downloading"
        with http_get(url, 60) as r:
            ct = (r.headers.get("Content-Type") or "").lower(); cd = r.headers.get("Content-Disposition", "")
            mm = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)", cd)
            fname = safe_name(urllib.parse.unquote(mm.group(1)) if mm else urllib.parse.unquote(urllib.parse.urlparse(url).path.split("/")[-1]))
            if Path(fname).suffix.lower() not in AUDIO_EXT:
                ext = {"audio/mpeg": ".mp3", "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/flac": ".flac", "audio/ogg": ".ogg", "audio/mp4": ".m4a"}.get(ct.split(";")[0])
                if not ext: raise RuntimeError("That link is not a direct audio file (mp3, wav, flac, m4a, ogg).")
                fname += ext
            j["total"] = int(r.headers.get("Content-Length") or 0)
            if j["total"] > 600_000_000: raise RuntimeError("File too large (max 600 MB)")
            with open(SONGS / fname, "wb") as f:
                while True:
                    b = r.read(1 << 20)
                    if not b: break
                    f.write(b); j["done"] += len(b)
        j["state"] = "done"; j["result"] = fname
    except Exception as e:
        j["state"] = "error"; j["err"] = f"{e}"

@app.post("/api/song/import")
def song_import(d: dict = Body(...)):
    url = (d.get("url") or "").strip()
    if not url.lower().startswith(("http://", "https://")): return {"ok": False, "err": "Paste a full link starting with https://"}
    if BLOCKED.search(url): return {"ok": False, "err": "Streaming services can't be downloaded here. Play the song and convert it live from the Streaming tab instead."}
    jid = uuid.uuid4().hex[:8]; SJOBS[jid] = dict(id=jid, kind="import", title=url.split("/")[-1][:60] or url, state="queued", done=0, total=0, err="", result="", t=time.time())
    threading.Thread(target=import_job, args=(jid, url), daemon=True).start(); return {"ok": True, "id": jid}

def best_separate(src, j):
    """Top-quality offline split with a Roformer/MDX model (audio-separator). Returns (vocals, instrumental) at SR, or None if unavailable."""
    try: from audio_separator.separator import Separator
    except Exception: j["warn"] = "Best model not installed (run update.bat): used Maximum instead."; return None
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="bbsep_"))
    for mdl in ("model_bs_roformer_ep_317_sdr_12.9755.ckpt", "melband_roformer_big_beta4.ckpt", "UVR-MDX-NET-Voc_FT.onnx"):
        try:
            j["state"] = "loading"; logger.info(f"Separating with {mdl} (first use downloads it)...")
            sp = Separator(output_dir=str(tmp), output_format="WAV"); sp.load_model(mdl)
            j["state"] = "separating"; files = sp.separate(str(src)); v = i = None
            for f in files:
                fp = Path(f) if Path(f).is_absolute() else (tmp / Path(f).name)
                if not fp.exists(): fp = Path(f)
                n = fp.name.lower()
                if "(vocals)" in n: v = load_audio(fp)
                elif "(instrumental)" in n: i = load_audio(fp)
            if v is None: continue
            if i is None: i = np.zeros_like(v)
            L = min(len(v), len(i)); shutil.rmtree(tmp, ignore_errors=True); return v[:L], i[:L]
        except Exception as e: logger.warning(f"Separation model {mdl} failed: {type(e).__name__}: {e}")
    j["warn"] = "Best model failed (see Log): used Maximum instead."; shutil.rmtree(tmp, ignore_errors=True); return None

def render_job(jid, d):
    j = SJOBS[jid]
    try:
        if E.running: raise RuntimeError("Stop the live engine first (Start/Stop on Live).")
        j["state"] = "loading"
        eng = Engine(); params = dict(eng.p); params.update(d.get("params", {})); params["block"] = 0.5; params["bypass"] = False
        params["nr"] = True; params["nr_mode"] = "max" if d.get("mode") == "best" else d.get("mode", "max"); params["mus"] = bool(d.get("keep_music", True))
        sep = None
        if d.get("mode") == "best":
            sep = best_separate(SONGS / Path(d["song"]).name, j)
            if sep is not None: params["nr"] = False; params["mus"] = False      # the voice is already isolated: RVC only
        eng.start({"model": d["model"], "index": d.get("index", ""), "params": params, "offline": True})
        if eng.err: raise RuntimeError(eng.err)
        j["warn"] = eng.warn
        src = SONGS / Path(d["song"]).name
        j["state"] = "reading"; audio = sep[0] if sep is not None else load_audio(src); N = audio.shape[0]
        n = eng.bf; D = eng.pipeline_delay(); blocks = -(-(N + D) // n)
        src_pad = np.concatenate([audio, np.zeros((blocks * n - N, 2), "float32")])
        mix, voice = [], []; j["state"] = "converting"
        for b in range(blocks):
            if j.get("cancel"): raise RuntimeError("Cancelled")
            mix.append(eng.process(src_pad[b * n:(b + 1) * n])); voice.append(eng.last_voice.copy()); j["progress"] = round((b + 1) / blocks * 100)
        mx = np.concatenate(mix)[D:D + N]; vc = np.concatenate(voice)[D:D + N]
        if mx.shape[1] == 1: mx = np.repeat(mx, 2, axis=1)
        if sep is not None and d.get("keep_music", True):
            mg = float(params.get("mus_g", 0.7)); inst = sep[1][:N]
            if len(inst) < N: inst = np.pad(inst, ((0, N - len(inst)), (0, 0)))
            mx = mx + inst * mg
        peak = float(np.abs(mx).max())
        if peak > 0.98: mx = mx * (0.98 / peak)
        j["state"] = "saving"
        base = f"{Path(d['song']).stem}__{safe_name(Path(d['model']).stem)}"
        outs = []
        fmt = ".mp3" if d.get("fmt") == "mp3" else ".wav"
        path = RECS / f"{base}{fmt}"; k = 2
        while path.exists(): path = RECS / f"{base} ({k}){fmt}"; k += 1
        (write_mp3 if fmt == ".mp3" else write_wav)(path, mx); outs.append(path.name)
        if d.get("acapella"):
            ap = path.with_name(path.stem + "_acapella" + fmt); (write_mp3 if fmt == ".mp3" else write_wav)(ap, np.repeat(vc[:, None], 2, axis=1)); outs.append(ap.name)
        try:
            stem = Path(outs[0]).stem
            (RECS / (stem + ".json")).write_text(json.dumps(dict(title=Path(d["song"]).stem, artist="", model=safe_name(Path(d["model"]).stem), key=int(params.get("key", 0)), ts=int(time.time()), src="file")), encoding="utf-8")
            save_cover(stem, Path(d["song"]).stem, embedded_art(src))
        except Exception as e: logger.warning(f"Could not write the library info: {e}")
        j["state"] = "done"; j["result"] = outs[0]; j["outputs"] = outs; logger.info(f"Rendered: {outs}")
        del eng
        try: torch.cuda.empty_cache()
        except Exception: pass
    except Exception as e:
        j["state"] = "error"; j["err"] = "Cancelled" if j.get("cancel") else f"{type(e).__name__}: {e}"; logger.error(f"Render failed: {j['err']}")

@app.post("/api/song/render")
def song_render(d: dict = Body(...)):
    if not d.get("model"): return {"ok": False, "err": "Choose a model first"}
    if E.running: return {"ok": False, "err": "Stop the live engine first (Start/Stop on Live)."}
    if any(x["state"] in ("loading", "separating", "reading", "converting", "saving") for x in SJOBS.values() if x["kind"] == "render"): return {"ok": False, "err": "Another conversion is still running."}
    jid = uuid.uuid4().hex[:8]
    SJOBS[jid] = dict(id=jid, kind="render", title=Path(d["song"]).stem, state="queued", progress=0, err="", result="", outputs=[], warn="", t=time.time())
    threading.Thread(target=render_job, args=(jid, d), daemon=True).start(); return {"ok": True, "id": jid}

@app.get("/api/song/jobs")
def song_jobs(): return {"jobs": sorted(SJOBS.values(), key=lambda x: -x["t"])}

@app.post("/api/song/cancel")
def song_cancel(d: dict = Body(...)):
    if d.get("id") in SJOBS: SJOBS[d["id"]]["cancel"] = True
    return {"ok": True}

@app.post("/api/song/clear")
def song_clear():
    for k in [k for k, v in SJOBS.items() if v["state"] in ("done", "error")]: SJOBS.pop(k, None)
    return {"ok": True}

# ===================== Now playing (any app: Spotify, YouTube in a browser, ...) via Windows media controls =====================
MEDIA = dict(ok=False, err="", title="", artist="", album="", app="", status="none", key="", pos=0, dur=0)
THUMBS = {}; MEDIA_CMDS = queue.Queue()

def media_thread():
    import asyncio
    try:
        from winsdk.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as MGR
        from winsdk.windows.storage.streams import Buffer, DataReader, InputStreamOptions
    except Exception:
        MEDIA.update(ok=False, err="Now playing needs the 'winsdk' package. Run update.bat."); return
    async def thumb(ref):
        st = await ref.open_read_async(); buf = Buffer(5_000_000)
        await st.read_async(buf, buf.capacity, InputStreamOptions.READ_AHEAD)
        rd = DataReader.from_buffer(buf); data = bytearray(rd.unconsumed_buffer_length); rd.read_bytes(data); return bytes(data)
    async def run():
        mgr = await MGR.request_async(); tick = 0
        st = dict(t=time.time(), key=None, est=0.0)
        while True:
            try:
                s = mgr.get_current_session()
                while not MEDIA_CMDS.empty():
                    c = MEDIA_CMDS.get_nowait()
                    if s: await {"toggle": s.try_toggle_play_pause_async, "next": s.try_skip_next_async, "prev": s.try_skip_previous_async}[c]()
                if s is None: MEDIA.update(ok=True, err="", title="", artist="", album="", app="", status="none", key="")
                elif tick % 3 == 0 or MEDIA["key"] == "":
                    pr = await s.try_get_media_properties_async(); inf = s.get_playback_info()
                    key = f"{pr.title}|{pr.artist}|{pr.album_title}"
                    if pr.thumbnail and key not in THUMBS:
                        try:
                            THUMBS[key] = await thumb(pr.thumbnail)
                            if len(THUMBS) > 30: THUMBS.pop(next(iter(THUMBS)))
                        except Exception: pass
                    try: tl = s.get_timeline_properties(); pos = tl.position.total_seconds(); dur = tl.end_time.total_seconds()
                    except Exception: pos = dur = 0
                    MEDIA.update(ok=True, err="", title=pr.title or "", artist=pr.artist or "", album=pr.album_title or "", key=key, pos=pos, dur=dur,
                                 app=(s.source_app_user_model_id or "").split("!")[0].replace(".exe", ""),
                                 status={3: "stopped", 4: "playing", 5: "paused"}.get(int(inf.playback_status), "idle"))
                if s is not None and MEDIA["key"]:
                    # Windows only gives a snapshot of the position: move it forward ourselves, and if the player never reports one (Spotify web) count the time from the track change.
                    now = time.time(); dt = now - st["t"]; st["t"] = now
                    if MEDIA["key"] != st["key"]: st["key"] = MEDIA["key"]; st["est"] = 0.0
                    inf2 = s.get_playback_info(); playing = int(inf2.playback_status) == 4
                    try:
                        tl = s.get_timeline_properties(); raw = tl.position.total_seconds(); dur = tl.end_time.total_seconds() or MEDIA.get("dur", 0)
                        rate = inf2.playback_rate or 1.0; ext = raw
                        try:
                            import datetime as _dt
                            lu = tl.last_updated_time
                            if playing and raw > 0.01 and lu: ext = raw + max(0.0, (_dt.datetime.now(_dt.timezone.utc) - lu).total_seconds()) * rate
                        except Exception: pass
                    except Exception: raw = 0.0; dur = MEDIA.get("dur", 0); ext = 0.0
                    if playing: st["est"] += dt
                    if raw > 0.01: st["est"] = ext; pos = ext
                    else: pos = st["est"]
                    MEDIA["pos"] = min(pos, dur) if dur else pos; MEDIA["dur"] = dur
            except Exception as e:
                MEDIA["err"] = f"{type(e).__name__}: {e}"
            tick += 1; await asyncio.sleep(0.5)
    asyncio.run(run())

@app.get("/api/media/now")
def media_now():
    m = dict(MEDIA); m["thumb"] = f"/api/media/thumb?k={hashlib_md5(m['key'])}" if m["key"] in THUMBS else ""; return m

def hashlib_md5(k):
    import hashlib; return hashlib.md5(k.encode()).hexdigest()

@app.get("/api/media/thumb")
def media_thumb(k: str):
    from fastapi.responses import Response
    for key, data in THUMBS.items():
        if hashlib_md5(key) == k: return Response(data, media_type="image/png" if data[:4] == b"\x89PNG" else "image/jpeg")
    return Response(status_code=404)

@app.post("/api/media/cmd")
def media_cmd(d: dict = Body(...)):
    if d.get("cmd") in ("toggle", "next", "prev"): MEDIA_CMDS.put(d["cmd"])
    return {"ok": True}

# ===================== Discord Rich Presence (Application ID lives in blackbone_config.py, nothing to set up in the UI) =====================
SET_PATH = ROOT / "settings.json"; _set_lock = threading.Lock()

def _load_set():
    try: return json.loads(SET_PATH.read_text(encoding="utf-8"))
    except Exception: return {}

SET = _load_set()

def save_set():
    with _set_lock: SET_PATH.write_text(json.dumps(SET, indent=1), encoding="utf-8")

def _load_cfg():
    import importlib.util
    try:
        spec = importlib.util.spec_from_file_location("blackbone_config", ROOT / "blackbone_config.py")
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
    except Exception: return None

CFG = _load_cfg()
DISCORD_APP_ID = "1570912477430939790"      # fixed: the BlackBone Live application. Not editable from the UI or from settings.

def dc_id(): return DISCORD_APP_ID
DISCORD_IMG = str(getattr(CFG, "DISCORD_LARGE_IMAGE", "logo") or "logo")
DC_DEF = dict(enabled=True, show_model=True, show_fx=True, show_song=True)

def _trim(t, n=128):
    t = (t or "").strip(); t = (t[:n - 1] + "…") if len(t) > n else t
    return t if len(t) >= 2 else (t + " " if t else t)

class Discord:
    def __init__(self):
        self.rpc = None; self.thread = None; self.stop = threading.Event(); self.status = "off"; self.err = ""; self.last = None; self.t_push = 0.0

    def cfg(self): return {**DC_DEF, **SET.get("discord", {})}

    def song(self):
        if E.file_name: return Path(E.file_name).stem
        if MEDIA.get("status") == "playing" and MEDIA.get("title"): return f"{MEDIA['title']} — {MEDIA['artist']}" if MEDIA.get("artist") else MEDIA["title"]
        return None

    def build(self):
        c = self.cfg(); p = E.p; fx = []
        rendering = any(x["state"] in ("loading", "separating", "reading", "converting", "saving") for x in SJOBS.values() if x["kind"] == "render")
        if E.running:
            if p.get("nr"): fx.append("Music removal")
            if p.get("mus") and p.get("nr"): fx.append("Song under")
            if int(p.get("key", 0)): fx.append(f"Pitch {int(p['key']):+d}")
            if E.rec: fx.append("Recording")
            details = f"Converting live · {E.model_name}" if c["show_model"] and E.model_name else "Converting live"
            state = " · ".join(fx) if (c["show_fx"] and fx) else "Real-time RVC voice changer"
        elif rendering:
            details, state = "Rendering a cover", "AI voice conversion"
        else:
            details, state = "Ready to convert", "Real-time AI voice changer"
        sg = self.song()
        if c["show_song"] and sg and (E.running or not rendering): state = f"♪ {sg}"
        out = dict(details=_trim(details), state=_trim(state), large_image=DISCORD_IMG, large_text="BlackBone Live")
        if E.running: out["start"] = int(E.t_start)
        return out

    def preview(self):
        b = self.build(); b["running"] = E.running; return b

    def close(self):
        r, self.rpc = self.rpc, None
        if r:
            try: r.clear(); r.close()
            except Exception: pass

    def shutdown(self): self.stop.set(); self.close(); self.status = "off"; self.last = None

    def apply(self):
        self.shutdown()
        if dc_id().isdigit() and self.cfg()["enabled"]:
            self.stop = threading.Event(); self.status = "waiting"
            self.thread = threading.Thread(target=self.loop, args=(self.stop,), daemon=True); self.thread.start()

    def loop(self, stop):
        import asyncio
        try: from pypresence import Presence
        except Exception:
            self.status = "missing"; self.err = "pypresence is not installed. Run update.bat."; return
        while not stop.is_set():
            try:
                if self.rpc is None:
                    r = Presence(dc_id(), loop=asyncio.new_event_loop()); r.connect(); self.rpc = r; self.status = "connected"; self.err = ""; self.last = None
                b = self.build()
                if b != self.last and time.time() - self.t_push >= 15:
                    self.rpc.update(**b); self.last = dict(b); self.t_push = time.time()
            except Exception as e:
                self.status = "waiting"; self.err = f"{type(e).__name__}: {e}"; self.close(); stop.wait(10)
            stop.wait(2)

DC = Discord()

@app.get("/api/discord")
def discord_state():
    return dict(available=True, has_id=True, **DC.cfg(), status=DC.status, err=DC.err, preview=DC.preview())

@app.post("/api/discord/set")
def discord_set(d: dict = Body(...)):
    cur = SET.setdefault("discord", {})
    for k in DC_DEF:
        if k in d: cur[k] = bool(d[k])
    save_set(); DC.apply(); return {"ok": True}

@app.get("/icon.png")
def icon_png(): return FileResponse(ROOT / "icon.png", media_type="image/png")

@app.get("/api/app/players")
def app_players():
    out = dict(ok=False, err="", players=[])
    if _proctap_api()[0] is None: out["err"] = "Listening to an app needs 'proc-tap'. Run update.bat."; return out
    try: out["players"] = AppTap.players()
    except Exception as e: out["err"] = f"Could not look for playing apps ({type(e).__name__}). Run update.bat."; return out
    out["ok"] = True; return out

@app.get("/api/app/probe")
def app_probe():
    r = app_players(); r["ok"] = bool(r["players"]); r["err"] = r["err"] or ("" if r["ok"] else "Start a song in Spotify (or any player) first."); return r

# ===================== Real service windows (log in once; the login is kept between runs) =====================
SERVICES = {"spotify": ("Spotify", "https://open.spotify.com/"), "ytmusic": ("YouTube Music", "https://music.youtube.com/"),
            "youtube": ("YouTube", "https://www.youtube.com/"), "soundcloud": ("SoundCloud", "https://soundcloud.com/")}
SVC_WIN = {}

@app.post("/api/service/open")
def service_open(d: dict = Body(...)):
    k = d.get("service"); sv = SERVICES.get(k)
    if not sv: return {"ok": False, "err": "Unknown service"}
    try:
        import webview
        w = SVC_WIN.get(k)
        if w is not None:
            try: w.show(); return {"ok": True}
            except Exception: SVC_WIN.pop(k, None)
        w = webview.create_window(f"{sv[0]} - BlackBone Live", sv[1], width=1180, height=780)
        SVC_WIN[k] = w
        w.events.closed += lambda: SVC_WIN.pop(k, None)
        return {"ok": True}
    except Exception as e:
        logger.warning(f"service window failed: {e}"); webbrowser.open(sv[1])
        return {"ok": True, "browser": True}

from fastapi import Request
from fastapi.responses import JSONResponse

@app.middleware("http")
async def origin_guard(request: Request, call_next):
    # Only this app's own page may call the API (blocks other websites from poking the local server).
    if request.method in ("POST", "PUT", "DELETE"):
        o = request.headers.get("origin")
        if o and o not in (f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"):
            return JSONResponse({"ok": False, "err": "Blocked: unknown origin"}, status_code=403)
    return await call_next(request)

# ===================== Studio: hotkeys, soundboard, automatic recording per song, MP3 export, diagnostics =====================
SBDIR.mkdir(exist_ok=True)

@app.get("/api/sb/list")
def sb_list():
    hk = SET.get("hotkeys", {})
    items = [dict(name=p.name, secs=audio_secs(p), key=hk.get("sb:" + p.name, "")) for p in sorted(SBDIR.iterdir(), key=lambda x: x.name.lower()) if p.suffix.lower() in AUDIO_EXT]
    return {"items": items, "vol": SB.vol, "playing": len(SB.voices)}

@app.post("/api/sb/upload")
async def sb_upload(file: UploadFile = File(...), name: str = Form(...)):
    n = safe_name(name)
    if Path(n).suffix.lower() not in AUDIO_EXT: return {"ok": False, "err": "Unsupported file type"}
    p = SBDIR / n
    with open(p, "wb") as f: shutil.copyfileobj(file.file, f, 1 << 20)
    try: secs = len(SB.load(n)) / SR
    except Exception as e: p.unlink(missing_ok=True); return {"ok": False, "err": f"Could not read that audio file ({type(e).__name__})"}
    return {"ok": True, "name": n, "secs": round(secs, 1)}

@app.post("/api/sb/play")
def sb_play(d: dict = Body(...)):
    if not E.running: return {"ok": False, "err": "Press Start on Live first. Sounds are played through your output."}
    try: return {"ok": True, "secs": round(SB.play(str(d.get("name", ""))), 1)}
    except Exception as e: return {"ok": False, "err": f"{type(e).__name__}: {e}"}

@app.post("/api/sb/stop")
def sb_stop(): SB.stop_all(); return {"ok": True}

@app.post("/api/sb/vol")
def sb_vol(d: dict = Body(...)): SB.vol = max(0.0, min(1.5, float(d.get("vol", .8)))); return {"ok": True}

@app.post("/api/sb/delete")
def sb_delete(d: dict = Body(...)):
    n = Path(str(d.get("name", ""))).name
    try: (SBDIR / n).unlink(missing_ok=True); SB.cache.pop(n, None)
    except Exception as e: return {"ok": False, "err": str(e)}
    if SET.get("hotkeys", {}).pop("sb:" + n, None) is not None: save_set(); HK.apply(hk_effective())
    return {"ok": True}

# ---- global hotkeys (Windows RegisterHotKey: they work while a game or Discord has the focus) ----
HK_DEF = {"bypass": "Ctrl+Alt+F1", "rec": "Ctrl+Alt+F2", "nr": "Ctrl+Alt+F3", "mus": "Ctrl+Alt+F4", "mute": "Ctrl+Alt+F5", "pitch_up": "Ctrl+Alt+F6", "pitch_down": "Ctrl+Alt+F7", "sb_stop": "Ctrl+Alt+F8"}
HK_LABEL = {"bypass": "Hear my own voice (bypass)", "rec": "Start / stop recording", "nr": "Voice only on / off", "mus": "Song under voice on / off", "mute": "Mute the output (panic button)",
            "pitch_up": "Pitch up one semitone", "pitch_down": "Pitch down one semitone", "sb_stop": "Stop all sounds"}
_VK = {**{chr(65 + i): 0x41 + i for i in range(26)}, **{str(i): 0x30 + i for i in range(10)}, **{f"F{i}": 0x6F + i for i in range(1, 13)}, **{f"Num{i}": 0x60 + i for i in range(10)},
       "Space": 0x20, "Up": 0x26, "Down": 0x28, "Left": 0x25, "Right": 0x27, "Insert": 0x2D, "Delete": 0x2E, "Home": 0x24, "End": 0x23, "PageUp": 0x21, "PageDown": 0x22}
_VKL = {k.lower(): v for k, v in _VK.items()}

def hk_parse(s):
    mods = 0; vk = None
    for part in [p.strip() for p in str(s).split("+") if p.strip()]:
        lo = part.lower()
        if lo in ("ctrl", "control"): mods |= 2
        elif lo == "alt": mods |= 1
        elif lo == "shift": mods |= 4
        elif lo in ("win", "meta"): mods |= 8
        else: vk = _VKL.get(lo)
    return (mods, vk) if vk and mods else None            # always needs a modifier, so typing is never hijacked

def hk_effective():
    m = {**HK_DEF, **SET.get("hotkeys", {})}
    return {k: v for k, v in m.items() if v}

def hk_do(a):
    say = ""
    try:
        if a == "bypass": E.p["bypass"] = not E.p["bypass"]; say = "Hear my own voice: " + ("on" if E.p["bypass"] else "off")
        elif a == "nr": E.live({"nr": not E.p.get("nr")}); say = "Voice only: " + ("on" if E.p.get("nr") else "off")
        elif a == "mus": E.p["mus"] = not E.p.get("mus"); say = "Song under voice: " + ("on" if E.p["mus"] else "off")
        elif a == "mute": E.muted = not E.muted; say = "Output " + ("muted" if E.muted else "unmuted")
        elif a in ("pitch_up", "pitch_down"):
            k = max(-24, min(24, int(E.p.get("key", 0)) + (1 if a == "pitch_up" else -1))); E.live({"key": k}); say = f"Pitch {k:+d}"
        elif a == "rec":
            if not E.running: say = "Start the engine first"
            elif E.rec: E.rec_stop(); say = "Recording saved"
            else: rec_begin(); say = "Recording"
        elif a == "sb_stop": SB.stop_all(); say = "Sounds stopped"
        elif a.startswith("sb:"):
            if E.running: SB.play(a[3:]); say = "Sound: " + Path(a[3:]).stem
            else: say = "Start the engine first"
    except Exception as e: say = f"Hotkey error: {e}"; logger.warning(say)
    HK.ev += 1; HK.msg = say

class Hotkeys:
    def __init__(self): self.tid = None; self.thread = None; self.failed = []; self.ev = 0; self.msg = ""
    def stop(self):
        t = self.thread
        if t and self.tid:
            try: import ctypes; ctypes.windll.user32.PostThreadMessageW(self.tid, 0x0012, 0, 0); t.join(1.5)
            except Exception: pass
        self.thread = None; self.tid = None
    def apply(self, mapping):
        self.stop(); self.failed = []
        if os.name != "nt" or not mapping: return
        self.thread = threading.Thread(target=self.loop, args=(dict(mapping),), daemon=True); self.thread.start()
    def loop(self, mapping):
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32; msg = wintypes.MSG(); u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        self.tid = ctypes.windll.kernel32.GetCurrentThreadId(); ids = {}
        for i, (name, combo) in enumerate(mapping.items(), start=1):
            pr = hk_parse(combo)
            if not pr or not u.RegisterHotKey(None, i, pr[0] | 0x4000, pr[1]): self.failed.append(name); continue
            ids[i] = name
        if self.failed: logger.warning(f"Hotkeys already used by another program: {self.failed}")
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0312 and msg.wParam in ids: threading.Thread(target=hk_do, args=(ids[msg.wParam],), daemon=True).start()
        for i in ids: u.UnregisterHotKey(None, i)

HK = Hotkeys()

@app.get("/api/hotkeys")
def hk_get():
    return dict(available=os.name == "nt", map={**{k: "" for k in HK_DEF}, **hk_effective()}, defaults=HK_DEF, labels=HK_LABEL, failed=HK.failed)

@app.post("/api/hotkeys/set")
def hk_set(d: dict = Body(...)):
    a = str(d.get("action", "")); combo = str(d.get("combo", "")).strip()
    if not (a in HK_DEF or a.startswith("sb:")): return {"ok": False, "err": "Unknown action"}
    if combo and not hk_parse(combo): return {"ok": False, "err": "Use at least one of Ctrl, Alt, Shift or Win together with a key, for example Ctrl+Alt+F1."}
    other = [k for k, v in hk_effective().items() if v.lower() == combo.lower() and k != a]
    if combo and other: return {"ok": False, "err": "That combination is already used for another action."}
    SET.setdefault("hotkeys", {})[a] = combo; save_set(); HK.apply(hk_effective()); return {"ok": True, "failed": HK.failed}

@app.post("/api/hotkeys/reset")
def hk_reset(): SET["hotkeys"] = {k: v for k, v in SET.get("hotkeys", {}).items() if k.startswith("sb:")}; save_set(); HK.apply(hk_effective()); return {"ok": True}

# ---- record every song automatically (one file per track, with its cover) ----
def rec_finish_auto():
    secs = E.rec_n / SR; name = E.rec_stop(); E.rec_auto = False
    if name and secs < 8:                     # a skipped song or a few seconds of silence is not worth keeping
        stem = Path(name).stem
        for e in (".wav", ".json", ".jpg", ".png"): (RECS / (stem + e)).unlink(missing_ok=True)

def autorec_loop():
    last_play = time.time()
    while True:
        time.sleep(1.0)
        try:
            if not SET.get("autorec") or not E.running: continue
            m = MEDIA; playing = m.get("status") == "playing" and bool(m.get("title")); now = time.time()
            if playing: last_play = now
            if E.rec and E.rec_auto and ((playing and m.get("key") != E.rec_key) or (not playing and now - last_play > 4)): rec_finish_auto()
            if not E.rec and playing and (E.app_tap is not None or E.file_name): rec_begin(auto=True)
        except Exception as e: logger.warning(f"Auto-record: {e}")

threading.Thread(target=autorec_loop, daemon=True).start()

@app.post("/api/mute")
def mute_set(d: dict = Body(...)): E.muted = bool(d.get("on")); return {"ok": True}

@app.get("/api/autorec")
def autorec_get(): return {"on": bool(SET.get("autorec"))}

@app.post("/api/autorec")
def autorec_set(d: dict = Body(...)):
    SET["autorec"] = bool(d.get("on")); save_set()
    if not SET["autorec"] and E.rec and E.rec_auto: rec_finish_auto()
    return {"ok": True}

# ---- MP3 export ----
@app.post("/api/rec/mp3")
def rec_mp3(d: dict = Body(...)):
    try:
        p = rec_path(d["name"]); out = RECS / (p.stem + ".mp3")
        if p.suffix.lower() == ".mp3" or out.exists(): return {"ok": True, "name": out.name if out.exists() else p.name}
        write_mp3(out, load_audio(p)); return {"ok": True, "name": out.name, "mb": round(out.stat().st_size / 1048576, 1)}
    except ImportError: return {"ok": False, "err": "MP3 needs the 'lameenc' package. Run update.bat."}
    except Exception as e: return {"ok": False, "err": f"{type(e).__name__}: {e}"}

# ---- diagnostics you can paste when something does not work ----
@app.get("/api/diag")
def diag():
    import platform, importlib.metadata as md
    L = [f"BlackBone Live diagnostics  {time.strftime('%Y-%m-%d %H:%M:%S')}", f"System: {platform.platform()}", f"Python: {sys.version.split()[0]}"]
    try: L.append(f"Torch: {torch.__version__}  Compute: {getattr(E.cfg, 'kind', '?')}  DirectML: {dml_ok()}  CUDA: {torch.cuda.is_available()}  GPU: {torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'none'}")
    except Exception as e: L.append(f"Torch: {e}")
    pk = []
    for n in ("pywebview", "pypresence", "winsdk", "proc-tap", "psutil", "pycaw", "audio-separator", "demucs", "fairseq", "numpy", "lameenc", "sounddevice"):
        try: pk.append(f"{n} {md.version(n)}")
        except Exception: pk.append(f"{n} MISSING")
    L.append("Packages: " + ", ".join(pk))
    try: L.append(f"Engine: running={E.running} model={E.model_name} app={E.app_tap.name if E.app_tap else '-'} block={E.p.get('block')} f0={E.p.get('f0')} nr={E.p.get('nr')}/{E.p.get('nr_mode')}")
    except Exception: pass
    L.append(f"Discord: {DC.status} {DC.err}"); L.append(f"Hotkeys not registered: {HK.failed}"); L.append("--- last log lines ---")
    try: L += (ROOT / "server.log").read_text(encoding="utf-8", errors="ignore").splitlines()[-50:]
    except Exception: pass
    return {"text": "\n".join(L)}


# --- translator (real-time translation) ---
try:
    import translator as _tr
    _tr.register(app, dict(Engine=Engine, SR=SR, ROOT=ROOT, MODELS=MODELS, logger=logger, load_audio=load_audio, SONGS=SONGS, AppTap=AppTap))
except Exception as _e:
    logger.error(f"Translator module not loaded: {type(_e).__name__}: {_e}")
# --- /translator ---

PORT = 8765

def wait_server(timeout=30):
    import socket
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with socket.create_connection(("127.0.0.1", PORT), timeout=0.3): return True
        except OSError: time.sleep(0.15)
    return False

def set_icon():
    """Replace the Python logo (top-left and taskbar) with the BlackBone Live icon."""
    import ctypes
    from ctypes import c_void_p, c_uint
    ico = str(ROOT / "icon.ico")
    if not os.path.exists(ico): return
    u = ctypes.windll.user32
    u.FindWindowW.restype = c_void_p; u.LoadImageW.restype = c_void_p
    u.SendMessageW.argtypes = [c_void_p, c_uint, c_void_p, c_void_p]
    for _ in range(120):
        hwnd = u.FindWindowW(None, "BlackBone Live")
        if hwnd:
            big = u.LoadImageW(None, ico, 1, 256, 256, 0x10); small = u.LoadImageW(None, ico, 1, 16, 16, 0x10)
            u.SendMessageW(hwnd, 0x80, 1, big); u.SendMessageW(hwnd, 0x80, 0, small)
            return
        time.sleep(0.25)

def fatal(msg):
    logger.error(msg)
    splash_say(msg, "error")
    if _SPLASH_ON: time.sleep(0.5); os._exit(1)
    try:
        import ctypes; ctypes.windll.user32.MessageBoxW(0, msg, "BlackBone Live", 0x10)
    except Exception: pass
    os._exit(1)

def ensure_webview():
    try:
        import webview; return webview
    except Exception:
        import subprocess, importlib
        logger.info("Installing pywebview (one time only)...")
        py = Path(sys.executable).with_name("python.exe")
        subprocess.run([str(py if py.exists() else sys.executable), "-m", "pip", "install", "pywebview"], creationflags=0x08000000)
        importlib.invalidate_caches()
        import webview; return webview

if __name__ == "__main__":
    try:
        import ctypes; ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("BlackBone.Live.1")   # own taskbar icon
    except Exception: pass
    splash_say("Starting the local server…")
    DC.apply(); HK.apply(hk_effective())
    if os.name == "nt": threading.Thread(target=media_thread, daemon=True).start()
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_config=None))
    threading.Thread(target=srv.run, daemon=True).start()
    wait_server()
    try:
        webview = ensure_webview()
        splash_say("Opening the window…")
        win = webview.create_window("BlackBone Live", f"http://127.0.0.1:{PORT}", width=1360, height=860,
                                    min_size=(1000, 700), background_color="#07060a")
        def on_closed():
            logger.info("Window closed: stopping engine.")
            try: E.stop()
            except Exception: pass
            srv.should_exit = True
            os._exit(0)
        win.events.closed += on_closed
        try: win.events.loaded += lambda: splash_say("", "done")
        except Exception: pass
        threading.Thread(target=lambda: (time.sleep(25), splash_say("", "done")), daemon=True).start()   # safety: never leave the loading screen up
        logger.info("Opening the BlackBone Live window...")
        threading.Thread(target=set_icon, daemon=True).start()
        try: webview.start(gui="edgechromium", storage_path=str(ROOT / "webview_data"), private_mode=False)   # keeps your Spotify/YouTube logins
        except TypeError: webview.start(gui="edgechromium")
    except Exception as e:
        fatal(f"Could not open the window ({type(e).__name__}: {e}).\n\n"
              "Make sure 'Microsoft Edge WebView2 Runtime' is installed (it ships with up-to-date Windows 10/11) "
              "and run update.bat, then restart.")
