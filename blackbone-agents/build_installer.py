"""
Builder - BlackBone Agents  (crea BlackBoneAgents-Setup-<versione>.exe)

Doppio clic su build-installer.bat (o: python build_installer.py).
Finestra: cartella del progetto, versione, novita', poi [Controlla] e [Crea installer].

Passi:  1 controlli (sintassi, file, chiavi API dimenticate)  2 copia pulita del progetto
        3 PyInstaller -> programma  4 manifest SHA-256 + payload  5 PyInstaller -> installer .exe

Senza finestra:  python build_installer.py --nogui [--dir CARTELLA] [--version 1.2.0] [--notes "testo"] [--check-only]
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP_NAME = "BlackBone Agents"
SETTINGS = HERE / ".build_installer.json"
SKIP_DIRS = {".git", ".venv", "venv", "build", "dist", "__pycache__", ".blackbone-backup", "installer-build", "exports"}
SKIP_FILES = {".build_installer.json"}
TEXT_EXT = {".py", ".html", ".js", ".json", ".md", ".txt", ".bat", ".iss", ".cfg", ".yml", ".yaml", ".toml", ".env"}
REQUIRED = ["app.py", "ui/index.html", "agents", "assets/icon.ico", "installer/installer.py", "requirements.txt"]
SECRETS = [  # (nome, regex) - chiavi vere finite per sbaglio nei file
    ("OpenAI/OpenRouter key", re.compile(r"sk-(?:or-)?[A-Za-z0-9_\-]{32,}")),
    ("NVIDIA key", re.compile(r"nvapi-[A-Za-z0-9_\-]{30,}")),
    ("Google key", re.compile(r"AIza[0-9A-Za-z_\-]{35}")),
    ("GitHub token", re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}")),
    ("Groq key", re.compile(r"gsk_[A-Za-z0-9]{40,}")),
    ("Anthropic key", re.compile(r"sk-ant-[A-Za-z0-9_\-]{30,}")),
]
VER_RE = re.compile(r"^\d+\.\d+\.\d+$")


def load_settings():
    try:
        return json.loads(SETTINGS.read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def save_settings(d):
    try:
        SETTINGS.write_text(json.dumps(d, indent=2, ensure_ascii=False), "utf-8")
    except OSError:
        pass


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def iter_files(root: Path):
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in SKIP_DIRS]
        for f in fn:
            if f in SKIP_FILES or f.endswith((".pyc", ".zip")):
                continue
            yield Path(dp) / f


# ---------------------------------------------------------------- 1. controlli
def run_checks(src: Path, version: str, log) -> bool:
    ok = True
    if not VER_RE.match(version):
        log(f"[X] Versione non valida: '{version}' (usa 1.2.3)")
        ok = False
    for r in REQUIRED:
        if (src / r).exists():
            log(f"[ok] {r}")
        else:
            log(f"[X] Manca: {r}")
            ok = False
    if not ok:
        return False
    for py in [src / "app.py", src / "installer" / "installer.py", src / "build_installer.py"]:
        if py.exists():
            try:
                compile(py.read_text("utf-8"), str(py), "exec")
                log(f"[ok] sintassi {py.name}")
            except SyntaxError as e:
                log(f"[X] Errore di sintassi in {py.name}, riga {e.lineno}: {e.msg}")
                ok = False
    found = 0
    for f in iter_files(src):
        if f.suffix.lower() not in TEXT_EXT or f.stat().st_size > 3_000_000:
            continue
        try:
            txt = f.read_text("utf-8", errors="ignore")
        except OSError:
            continue
        for name, rx in SECRETS:
            if rx.search(txt):
                log(f"[X] Sembra una chiave segreta ({name}) in {f.relative_to(src)}")
                found += 1
    if found:
        ok = False
    else:
        log("[ok] nessuna chiave API nei file")
    n_agents = sum(1 for _ in (src / "agents").rglob("*.md"))
    log(f"[ok] {n_agents} agenti trovati" if n_agents else "[!] nessun agente .md in agents/")
    return ok


# ---------------------------------------------------------------- 2. copia pulita
def clean_copy(src: Path, stage: Path, version: str, log):
    if stage.exists():
        shutil.rmtree(stage, ignore_errors=True)
    n = 0
    for f in iter_files(src):
        rel = f.relative_to(src)
        if rel.parts[0] == "installer" and f.suffix.lower() == ".exe":
            continue
        t = stage / rel
        t.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, t)
        n += 1
    app = stage / "app.py"
    txt = app.read_text("utf-8")
    new, k = re.subn(r'^VERSION\s*=\s*"[^"]*"', f'VERSION = "{version}"', txt, count=1, flags=re.M)
    if k:
        app.write_text(new, "utf-8")
    log(f"[ok] copia pulita: {n} file, versione {version} scritta in app.py" if k else f"[ok] copia pulita: {n} file")


# ---------------------------------------------------------------- 3 e 5. PyInstaller
def sep():
    return ";" if os.name == "nt" else ":"


def run(cmd, cwd, log):
    log("> " + " ".join(str(c) for c in cmd))
    p = subprocess.Popen([str(c) for c in cmd], cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, errors="replace", creationflags=0x08000000 if os.name == "nt" else 0)
    tail = []
    for line in p.stdout:
        line = line.rstrip()
        tail = (tail + [line])[-12:]
        if any(k in line for k in ("ERROR", "Error", "error:", "Building", "completed successfully")):
            log("  " + line[:200])
    if p.wait() != 0:
        raise RuntimeError("Comando fallito (" + str(cmd[2] if len(cmd) > 2 else cmd[0]) + "):\n" + "\n".join(tail))


def ensure_pyinstaller(work: Path, log):
    try:
        import PyInstaller  # noqa: F401
        return
    except ImportError:
        log("Installo PyInstaller e le dipendenze...")
    req = work / "requirements.txt"
    run([sys.executable, "-m", "pip", "install", "-q", "-r", req, "pyinstaller"], work, log)


def build_app(stage: Path, work: Path, log):
    ensure_pyinstaller(stage, log)
    s = sep()
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--name", "BlackBoneAgents",
           "--icon", "assets/icon.ico", "--distpath", work / "dist", "--workpath", work / "pyi-app",
           "--specpath", work, "--add-data", f"{stage / 'ui'}{s}ui", "--add-data", f"{stage / 'agents'}{s}agents",
           "--add-data", f"{stage / 'assets'}{s}assets", stage / "app.py"]
    cmd[cmd.index("assets/icon.ico")] = str(stage / "assets" / "icon.ico")
    run(cmd, stage, log)
    out = work / "dist" / "BlackBoneAgents"
    exe = out / ("BlackBoneAgents.exe" if os.name == "nt" else "BlackBoneAgents")
    if not exe.exists():
        raise RuntimeError("PyInstaller non ha creato il programma.")
    log(f"[ok] programma creato: {out}")
    return out


# ---------------------------------------------------------------- 4. payload
def make_payload(stage: Path, appdir: Path, work: Path, version: str, notes: str, log) -> Path:
    pay = work / "payload"
    if pay.exists():
        shutil.rmtree(pay)
    shutil.copytree(appdir, pay / "app")
    shutil.copy2(stage / "assets" / "icon.ico", pay / "icon.ico")
    (pay / "version.txt").write_text(version, "utf-8")
    (pay / "notes.txt").write_text(notes, "utf-8")
    files = {p.relative_to(pay / "app").as_posix(): sha256(p) for p in (pay / "app").rglob("*") if p.is_file()}
    (pay / "manifest.json").write_text(json.dumps({"version": version, "files": files}, indent=1), "utf-8")
    log(f"[ok] payload: {len(files)} file con impronta SHA-256")
    return pay


def build_setup(stage: Path, work: Path, payload: Path, version: str, outdir: Path, log) -> Path:
    s = sep()
    name = f"BlackBoneAgents-Setup-{version}"
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed", "--name", name,
           "--icon", str(stage / "assets" / "icon.ico"), "--distpath", work / "setup", "--workpath", work / "pyi-setup",
           "--specpath", work, "--add-data", f"{payload}{s}payload", stage / "installer" / "installer.py"]
    run(cmd, stage, log)
    exe = work / "setup" / (name + (".exe" if os.name == "nt" else ""))
    if not exe.exists():
        raise RuntimeError("PyInstaller non ha creato l'installer.")
    outdir.mkdir(parents=True, exist_ok=True)
    final = outdir / exe.name
    shutil.copy2(exe, final)
    log(f"[ok] installer: {final}  ({final.stat().st_size // 1048576} MB, SHA-256 {sha256(final)[:16]}...)")
    return final


def build_all(src: Path, version: str, notes: str, log, check_only=False) -> Path | None:
    t0 = time.time()
    log("== 1/5 Controlli ==")
    if not run_checks(src, version, log):
        log("Controlli NON superati: correggi e riprova.")
        return None
    if check_only:
        log("Controlli superati.")
        return None
    work = src / "installer-build"
    stage = work / "stage"
    log("== 2/5 Copia pulita ==")
    work.mkdir(exist_ok=True)
    clean_copy(src, stage, version, log)
    log("== 3/5 Programma (PyInstaller) ==")
    appdir = build_app(stage, work, log)
    log("== 4/5 Payload ==")
    payload = make_payload(stage, appdir, work, version, notes, log)
    log("== 5/5 Installer (PyInstaller) ==")
    final = build_setup(stage, work, payload, version, src / "installer", log)
    if notes.strip():
        (src / "installer" / f"RELEASE-NOTES-{version}.txt").write_text(f"{APP_NAME} {version}\n\n{notes}\n", "utf-8")
    log(f"Fatto in {int(time.time() - t0)} s.")
    return final


# ---------------------------------------------------------------- finestra
def gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, scrolledtext, ttk
    cfg = load_settings()
    win = tk.Tk()
    win.title("BlackBone Agents - Builder installer")
    win.geometry("780x640")
    BG, PN, FG, MU = "#0b0b0f", "#14141a", "#e8e8ee", "#8a8a96"
    win.configure(bg=BG, padx=18, pady=14)
    try:
        ico = HERE / "assets" / "icon.ico"
        if ico.exists() and os.name == "nt":
            win.iconbitmap(str(ico))
    except tk.TclError:
        pass
    st = ttk.Style(win)
    st.theme_use("clam")
    st.configure("TLabel", background=BG, foreground=FG)
    st.configure("TButton", background="#e6e6ee", foreground="#101018", padding=8, borderwidth=0)
    st.map("TButton", background=[("active", "#ffffff"), ("disabled", "#44444c")])
    st.configure("TEntry", fieldbackground=PN, foreground=FG, insertcolor=FG, bordercolor="#2a2a34")

    def row(label):
        ttk.Label(win, text=label, foreground=MU).pack(anchor="w", pady=(10, 2))

    ttk.Label(win, text="BlackBone Agents - crea l'installer", font=("Segoe UI", 15, "bold")).pack(anchor="w")
    row("Cartella del progetto")
    f1 = tk.Frame(win, bg=BG)
    f1.pack(fill="x")
    dvar = tk.StringVar(value=cfg.get("dir", str(HERE)))
    ttk.Entry(f1, textvariable=dvar).pack(side="left", fill="x", expand=True, ipady=4)
    ttk.Button(f1, text="Sfoglia...", command=lambda: dvar.set(filedialog.askdirectory(initialdir=dvar.get()) or dvar.get())).pack(side="left", padx=(8, 0))
    row("Versione (es. 1.2.0)")
    vvar = tk.StringVar(value=cfg.get("version", "1.0.0"))
    ttk.Entry(win, textvariable=vvar, width=14).pack(anchor="w", ipady=4)
    row("Novita' di questa versione (una per riga)")
    notes = tk.Text(win, height=5, bg=PN, fg=FG, insertbackground=FG, relief="flat", font=("Segoe UI", 10), padx=8, pady=6)
    notes.insert("1.0", cfg.get("notes", ""))
    notes.pack(fill="x")
    fb = tk.Frame(win, bg=BG)
    fb.pack(fill="x", pady=12)
    b_check = ttk.Button(fb, text="Controlla")
    b_build = ttk.Button(fb, text="Crea installer")
    b_open = ttk.Button(fb, text="Apri cartella", state="disabled")
    for b in (b_check, b_build, b_open):
        b.pack(side="left", padx=(0, 8))
    bar = ttk.Progressbar(win, mode="indeterminate")
    bar.pack(fill="x")
    out = scrolledtext.ScrolledText(win, bg="#07070a", fg="#cfd0da", relief="flat", font=("Consolas", 9), padx=8, pady=6)
    out.pack(fill="both", expand=True, pady=(10, 0))
    out.tag_config("bad", foreground="#ff7a8a")
    out.tag_config("good", foreground="#6fe3b4")
    state = {"final": None}

    def log(msg):
        def put():
            tag = "bad" if msg.startswith(("[X]", "Controlli NON", "ERRORE")) else "good" if msg.startswith(("[ok]", "Fatto")) else ""
            out.insert("end", msg + "\n", tag)
            out.see("end")
        win.after(0, put)

    def busy(on):
        def ui():
            for b in (b_check, b_build):
                b.configure(state="disabled" if on else "normal")
            bar.start(12) if on else bar.stop()
        win.after(0, ui)

    def job(check_only):
        src = Path(dvar.get()).expanduser()
        ver = vvar.get().strip()
        nt = notes.get("1.0", "end").strip()
        save_settings({"dir": str(src), "version": ver, "notes": nt})
        out.delete("1.0", "end")
        busy(True)

        def work():
            try:
                res = build_all(src, ver, nt, log, check_only)
                if res:
                    state["final"] = res
                    win.after(0, lambda: b_open.configure(state="normal"))
                    win.after(0, lambda: messagebox.showinfo("Fatto", f"Installer creato:\n{res}"))
            except Exception as e:  # noqa: BLE001
                log("ERRORE: " + str(e))
            finally:
                busy(False)
        threading.Thread(target=work, daemon=True).start()

    def open_dir():
        d = Path(state["final"]).parent if state["final"] else Path(dvar.get())
        if os.name == "nt":
            os.startfile(str(d))  # noqa: S606
        else:
            subprocess.Popen(["xdg-open", str(d)])
    b_check.configure(command=lambda: job(True))
    b_build.configure(command=lambda: job(False))
    b_open.configure(command=open_dir)
    win.mainloop()


def main(argv):
    if "--nogui" in argv:
        def arg(k, d=""):
            return argv[argv.index(k) + 1] if k in argv else d
        m = re.search(r'^VERSION\s*=\s*"([^"]+)"', (HERE / "app.py").read_text("utf-8"), re.M)
        res = build_all(Path(arg("--dir", str(HERE))), arg("--version", m.group(1) if m else "1.0.0"), arg("--notes"), print, "--check-only" in argv)
        return 0 if (res or "--check-only" in argv) else 1
    gui()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
