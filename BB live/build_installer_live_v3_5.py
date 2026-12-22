"""
BlackBone Live - Installer Builder (v3.5)
Compila BlackBoneLive-Installer.exe in modo affidabile partendo dalla cartella del progetto,
evitando blocchi su PyInstaller, filtrando file/cartelle inutili o pesanti (venv, pesi .pt/.pth)
e generando anche una build script/CLI pulita.
"""
import argparse
import os
import py_compile
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from queue import Empty, Queue

APP_TITLE = "BlackBone Live"
EXE_BASE_NAME = "BlackBoneLive-Installer"

REQUIRED_FILES = [
    "installer_live.py",
    "server.py",
    "index.html",
    "setup.bat",
    "update.bat",
    "BlackBoneLive.vbs",
]

OPTIONAL_FILES = [
    "install_all.bat",
    "setup_translator.bat",
    "install_translator.py",
    "translator.py",
    "tr_worker.py",
    "tr_prefetch.py",
    "tr_text.py",
    "check_translate.bat",
    "singing.py",
    "song_translate.py",
    "create_shortcut.bat",
    "create_shortcut.ps1",
    "discord_logo.png",
    "blackbone_config.py",
    "run.bat",
    "crea_collegamento.bat",
    "crea_collegamento.ps1",
    "detect_gpu.ps1",
    "README.txt",
    "icon.ico",
    "icon.png",
]

OPTIONAL_DIRS = [
    "rvc",
    "i18n",
    "infer",
    "docs",
    "RVCRealtimeVST",
    "assets",
    "tools",
    "train",
    "configs",
]

SKIP_DIRS = {
    "__pycache__",
    ".git",
    ".idea",
    ".vscode",
    "venv",
    "venv_tr",
    ".venv",
    "models",
    "voices",
    "tr_cache",
    "recordings",
    "songs",
    "BACKUP",
    "dist",
    "build",
    "_installer_build",
    "_pyi_work",
    "third_party",
}

SKIP_SUFFIX = {
    ".log",
    ".spec",
    ".tmp",
    ".pyc",
    ".pyo",
    ".pt",
    ".pth",
    ".onnx",
    ".index",
    ".bin",
    ".ckpt",
    ".safetensors",
}

# Dipendenze leggere/necessarie per l'installer GUI stesso
HIDDEN_IMPORTS = [
    "tkinter",
    "tkinter.filedialog",
    "tkinter.messagebox",
    "tkinter.ttk",
]


class BuildError(Exception):
    pass


def inspect_project(root: Path) -> dict:
    missing_req = [f for f in REQUIRED_FILES if not (root / f).is_file()]
    present_opt_files = [f for f in OPTIONAL_FILES if (root / f).is_file()]
    missing_opt_files = [f for f in OPTIONAL_FILES if not (root / f).is_file()]
    present_opt_dirs = [d for d in OPTIONAL_DIRS if (root / d).is_dir()]
    has_rvc = (root / "rvc" / "infer" / "lib").is_dir()
    return {
        "valid": len(missing_req) == 0,
        "missing_req": missing_req,
        "present_opt_files": present_opt_files,
        "missing_opt_files": missing_opt_files,
        "present_opt_dirs": present_opt_dirs,
        "has_rvc": has_rvc,
    }


def ensure_icons(root: Path, stage: Path, log) -> None:
    ico_dst = stage / "icon.ico"
    png_dst = stage / "icon.png"

    if not png_dst.exists():
        for candidate in ("icon.png", "discord_logo.png", "logo.png"):
            p = root / candidate
            if p.is_file():
                shutil.copy2(p, png_dst)
                log(f"  + icon.png (da {candidate})")
                break

    if not ico_dst.exists():
        for ico in root.rglob("*.ico"):
            if not any(part in SKIP_DIRS for part in ico.parts):
                shutil.copy2(ico, ico_dst)
                log(f"  + icon.ico (trovata in {ico.relative_to(root)})")
                break

    if not ico_dst.exists() and png_dst.exists():
        try:
            from PIL import Image
            img = Image.open(png_dst).convert("RGBA")
            img.save(
                ico_dst,
                format="ICO",
                sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
            )
            log("  + icon.ico generata automaticamente da icon.png")
        except Exception as e:
            log(f"  ! Avviso: impossibile generare icon.ico ({e})")


def verify_syntax(stage: Path, log) -> None:
    py_files = [
        "installer_live.py",
        "server.py",
        "translator.py",
        "tr_worker.py",
        "tr_prefetch.py",
        "install_translator.py",
        "singing.py",
        "song_translate.py",
    ]
    for name in py_files:
        p = stage / name
        if p.is_file():
            try:
                py_compile.compile(str(p), doraise=True)
            except py_compile.PyCompileError as exc:
                raise BuildError(f"Errore di sintassi in {name}: {exc}") from exc
    log("  [OK] Sintassi Python verificata sui moduli principali")


def stage_copy(root: Path, stage: Path, log) -> None:
    if stage.exists():
        shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)

    for f in REQUIRED_FILES:
        shutil.copy2(root / f, stage / f)
        log(f"  [OK] {f}")

    for f in OPTIONAL_FILES:
        src = root / f
        if src.is_file():
            shutil.copy2(src, stage / f)
            log(f"  [OK] {f}")

    def ignore_filter(dirpath, names):
        ignored = []
        for n in names:
            p = Path(dirpath) / n
            if p.is_dir() and n in SKIP_DIRS:
                ignored.append(n)
            elif p.is_file() and (p.suffix.lower() in SKIP_SUFFIX or n == "hubert_base"):
                ignored.append(n)
        return ignored

    for d in OPTIONAL_DIRS:
        src_d = root / d
        if src_d.is_dir():
            shutil.copytree(src_d, stage / d, ignore=ignore_filter)
            log(f"  [DIR] {d}/")

    if not (stage / "rvc" / "infer" / "lib").is_dir():
        log("  ! Avviso: rvc/infer/lib non trovato — l'installer userà il fallback al setup.")
    else:
        log("  [OK] Motore RVC verificato (rvc/infer/lib incluso)")

    ensure_icons(root, stage, log)
    verify_syntax(stage, log)

    total_files = sum(1 for p in stage.rglob("*") if p.is_file())
    total_mb = sum(p.stat().st_size for p in stage.rglob("*") if p.is_file()) / 1e6
    log(f"Staging completato: {total_files} file ({total_mb:.2f} MB puliti).")


def apply_version_metadata(stage: Path, version: str, log) -> None:
    ver = version.strip()
    if not ver:
        return
    html = stage / "index.html"
    if html.is_file():
        txt = html.read_text(encoding="utf-8")
        txt = re.sub(
            r"<title>BlackBone Live[^<]*</title>",
            f"<title>BlackBone Live {ver}</title>",
            txt,
            count=1,
        )
        html.write_text(txt, encoding="utf-8")

    inst = stage / "installer_live.py"
    if inst.is_file():
        txt = inst.read_text(encoding="utf-8")
        txt = re.sub(
            r'APP_VERSION\s*=\s*"[^"]*"',
            f'APP_VERSION = "{ver}"',
            txt,
            count=1,
        )
        inst.write_text(txt, encoding="utf-8")

    log(f"Versione applicata ai file dell'installer: v{ver}")


def run_cmd(cmd: list, cwd: Path, log) -> int:
    log("> " + " ".join(str(c) for c in cmd))
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(
        [str(c) for c in cmd],
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=flags,
    )
    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.rstrip()
        if line:
            log("  " + line)
    return proc.wait()


def ensure_pyinstaller(log) -> None:
    try:
        import PyInstaller  # noqa: F401
        return
    except ImportError:
        pass
    log("PyInstaller non trovato: installazione in corso...")
    if run_cmd([sys.executable, "-m", "pip", "install", "--no-cache-dir", "pyinstaller"], Path.cwd(), log) != 0:
        raise BuildError("Impossibile installare PyInstaller. Esegui: pip install pyinstaller")


def build_exe(stage: Path, out_dir: Path, exe_name: str, log) -> Path:
    ensure_pyinstaller(log)
    sep = os.pathsep
    work = stage.parent / "_pyi_work"
    shutil.rmtree(work, ignore_errors=True)

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        exe_name,
        "--distpath",
        str(out_dir),
        "--workpath",
        str(work / "build"),
        "--specpath",
        str(work),
    ]

    for hi in HIDDEN_IMPORTS:
        cmd += ["--hidden-import", hi]

    ico = stage / "icon.ico"
    if ico.is_file():
        cmd += ["--icon", str(ico)]

    for f in REQUIRED_FILES + OPTIONAL_FILES:
        if f != "installer_live.py" and (stage / f).is_file():
            cmd += ["--add-data", f"{stage / f}{sep}."]

    for d in OPTIONAL_DIRS:
        if (stage / d).is_dir():
            cmd += ["--add-data", f"{stage / d}{sep}{d}"]

    cmd.append(str(stage / "installer_live.py"))

    log("Compilazione eseguibile con PyInstaller...")
    if run_cmd(cmd, stage, log) != 0:
        raise BuildError("PyInstaller ha restituito un errore durante la creazione dell'.exe.")

    exe_path = out_dir / f"{exe_name}.exe"
    if not exe_path.is_file():
        raise BuildError("Compilazione completata ma il file .exe non è stato trovato.")
    return exe_path


def build_project(root: Path, log, version: str = "", keep_stage: bool = False) -> Path:
    root = Path(root).resolve()
    log(f"Cartella progetto: {root}")
    info = inspect_project(root)
    if not info["valid"]:
        raise BuildError("File obbligatori mancanti:\n  • " + "\n  • ".join(info["missing_req"]))

    work_root = root / "_installer_build"
    stage = work_root / "stage"

    log("1/3 Preparazione copia pulita dei file...")
    stage_copy(root, stage, log)
    apply_version_metadata(stage, version, log)

    out_dir = root / "dist"
    out_dir.mkdir(exist_ok=True)
    safe_ver = re.sub(r"[^A-Za-z0-9._-]", "-", version.strip())
    exe_name = f"{EXE_BASE_NAME}-v{safe_ver}" if safe_ver else EXE_BASE_NAME

    log("2/3 Creazione eseguibile standalone...")
    exe = build_exe(stage, out_dir, exe_name, log)

    if not keep_stage:
        log("3/3 Rimozione file temporanei...")
        shutil.rmtree(work_root, ignore_errors=True)
    else:
        log(f"3/3 File temporanei lasciati in: {work_root}")

    size_mb = exe.stat().st_size / 1e6
    log(f"\nBUILD COMPLETATA: {exe} ({size_mb:.1f} MB)")
    return exe


def launch_gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    BG_DARK = "#07060a"
    BG_CARD = "#0e0c13"
    BG_INPUT = "#15121d"
    BORDER = "#262033"
    TEXT_MAIN = "#f3eff8"
    TEXT_MUTED = "#8c829e"
    ACCENT_OR = "#ff6b35"
    ACCENT_RD = "#df2966"
    ACCENT_OK = "#3ddc97"
    ACCENT_WARN = "#ffb703"
    ACCENT_ERR = "#ff4d6d"

    win = tk.Tk()
    win.title("BlackBone Live • Installer Builder v3.5")
    win.geometry("860x660")
    win.minsize(780, 580)
    win.configure(bg=BG_DARK)

    default_root = Path(__file__).parent.resolve()
    if (default_root / "icon.ico").is_file():
        try:
            win.iconbitmap(str(default_root / "icon.ico"))
        except Exception:
            pass

    style = ttk.Style(win)
    try:
        style.theme_use("clam")
    except Exception:
        pass
    style.configure("TProgressbar", troughcolor=BG_INPUT, background=ACCENT_OR, bordercolor=BORDER)

    q: Queue = Queue()
    path_var = tk.StringVar(value=str(default_root))
    ver_var = tk.StringVar(value="3.50")
    keep_var = tk.BooleanVar(value=False)

    header = tk.Frame(win, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
    header.pack(fill="x", padx=18, pady=(16, 10))
    tk.Label(header, text="BB", bg=ACCENT_RD, fg="#ffffff", font=("Segoe UI", 13, "bold"), width=3, pady=6).pack(
        side="left", padx=(14, 12), pady=12
    )
    title_box = tk.Frame(header, bg=BG_CARD)
    title_box.pack(side="left", fill="y", pady=10)
    tk.Label(title_box, text="BLACKBONE LIVE — INSTALLER BUILDER v3.5", bg=BG_CARD, fg=TEXT_MAIN, font=("Segoe UI", 12, "bold")).pack(anchor="w")
    tk.Label(title_box, text="Compila BlackBoneLive-Installer.exe (RVC, Traduttore AI e Singing)", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 9)).pack(anchor="w")

    cfg_card = tk.Frame(win, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, padx=16, pady=14)
    cfg_card.pack(fill="x", padx=18, pady=6)
    cfg_card.columnconfigure(1, weight=1)

    tk.Label(cfg_card, text="Cartella progetto:", bg=BG_CARD, fg=TEXT_MAIN, font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w", pady=(0, 8))
    tk.Entry(cfg_card, textvariable=path_var, bg=BG_INPUT, fg=TEXT_MAIN, insertbackground=TEXT_MAIN, relief="flat", font=("Consolas", 9), highlightbackground=BORDER, highlightthickness=1).grid(row=0, column=1, sticky="ew", padx=10, pady=(0, 8), ipady=5)

    def browse_dir():
        chosen = filedialog.askdirectory(initialdir=path_var.get())
        if chosen:
            path_var.set(chosen)
            refresh_status()

    tk.Button(cfg_card, text="Sfoglia...", command=browse_dir, bg="#1f1a2b", fg=TEXT_MAIN, activebackground="#2c253d", activeforeground="#ffffff", relief="flat", font=("Segoe UI", 9, "bold"), padx=14, pady=4, cursor="hand2").grid(row=0, column=2, pady=(0, 8))

    tk.Label(cfg_card, text="Versione:", bg=BG_CARD, fg=TEXT_MAIN, font=("Segoe UI", 9, "bold")).grid(row=1, column=0, sticky="w")
    row_opts = tk.Frame(cfg_card, bg=BG_CARD)
    row_opts.grid(row=1, column=1, columnspan=2, sticky="ew", padx=(10, 0))
    tk.Entry(row_opts, textvariable=ver_var, width=14, bg=BG_INPUT, fg=TEXT_MAIN, insertbackground=TEXT_MAIN, relief="flat", font=("Consolas", 9), highlightbackground=BORDER, highlightthickness=1).pack(side="left", ipady=4)
    tk.Checkbutton(row_opts, text="Mantieni cartella temporanea (_installer_build)", variable=keep_var, bg=BG_CARD, fg=TEXT_MUTED, selectcolor=BG_INPUT, activebackground=BG_CARD, activeforeground=TEXT_MAIN, font=("Segoe UI", 9)).pack(side="left", padx=(20, 0))

    status_card = tk.Frame(win, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, padx=16, pady=10)
    status_card.pack(fill="x", padx=18, pady=6)
    lbl_status_title = tk.Label(status_card, text="Verifica file del progetto...", bg=BG_CARD, fg=ACCENT_OK, font=("Segoe UI", 9, "bold"))
    lbl_status_title.pack(anchor="w")
    lbl_status_detail = tk.Label(status_card, text="", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 8), justify="left", wraplength=800)
    lbl_status_detail.pack(anchor="w", pady=(3, 0))

    def refresh_status(*_):
        p = Path(path_var.get().strip())
        if not p.is_dir():
            lbl_status_title.configure(text="✗ Cartella non valida", fg=ACCENT_ERR)
            lbl_status_detail.configure(text="Seleziona una cartella valida contenente i file di BlackBone Live.")
            return
        info = inspect_project(p)
        if info["valid"]:
            opt_f = ", ".join(info["present_opt_files"]) or "nessuno"
            opt_d = ", ".join(info["present_opt_dirs"]) or "nessuna"
            rvc_tag = "RVC incluso" if info["has_rvc"] else "RVC assente"
            lbl_status_title.configure(
                text=f"✓ Pronto ({len(REQUIRED_FILES)} core + {len(info['present_opt_files'])} opzionali + {len(info['present_opt_dirs'])} cartelle • {rvc_tag})",
                fg=ACCENT_OK if info["has_rvc"] else ACCENT_WARN,
            )
            lbl_status_detail.configure(text=f"File extra: {opt_f}\nCartelle incluse: {opt_d}")
        else:
            lbl_status_title.configure(text=f"✗ Mancano {len(info['missing_req'])} file obbligatori", fg=ACCENT_ERR)
            lbl_status_detail.configure(text="File mancanti: " + ", ".join(info["missing_req"]))

    path_var.trace_add("write", refresh_status)
    refresh_status()

    log_card = tk.Frame(win, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, padx=12, pady=10)
    log_card.pack(fill="both", expand=True, padx=18, pady=6)
    tk.Label(log_card, text="LOG COMPILAZIONE", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(0, 6))
    log_box = tk.Text(log_card, height=12, wrap="word", state="disabled", bg="#08070c", fg="#dcd6e8", relief="flat", font=("Consolas", 9), padx=8, pady=6)
    log_box.pack(fill="both", expand=True)

    footer = tk.Frame(win, bg=BG_DARK)
    footer.pack(fill="x", padx=18, pady=(6, 16))
    pbar = ttk.Progressbar(footer, mode="indeterminate")
    pbar.pack(fill="x", pady=(0, 10))
    btn_build = tk.Button(footer, text="CREA INSTALLER (.EXE)", bg=ACCENT_OR, fg="#ffffff", activebackground=ACCENT_RD, activeforeground="#ffffff", relief="flat", font=("Segoe UI", 10, "bold"), pady=9, cursor="hand2")
    btn_build.pack(fill="x")

    def enqueue_log(msg: str):
        q.put(("log", msg))

    def pump_queue():
        try:
            while True:
                kind, payload = q.get_nowait()
                if kind == "log":
                    log_box.configure(state="normal")
                    log_box.insert("end", payload + "\n")
                    log_box.see("end")
                    log_box.configure(state="disabled")
                elif kind == "done":
                    pbar.stop()
                    btn_build.configure(state="normal", text="CREA INSTALLER (.EXE)", bg=ACCENT_OR)
                    if payload.startswith("OK:"):
                        exe_p = Path(payload[3:])
                        messagebox.showinfo("Build completata", f"Installer creato:\n\n{exe_p}")
                        if os.name == "nt":
                            os.startfile(str(exe_p.parent))
                    else:
                        messagebox.showerror("Errore build", payload)
        except Empty:
            pass
        win.after(100, pump_queue)

    def worker(root_p: Path, ver_s: str, keep_s: bool):
        try:
            exe = build_project(root_p, enqueue_log, version=ver_s, keep_stage=keep_s)
            q.put(("done", f"OK:{exe}"))
        except Exception as exc:
            enqueue_log(f"\n[ERRORE] {exc}")
            q.put(("done", str(exc)))

    def on_start():
        log_box.configure(state="normal")
        log_box.delete("1.0", "end")
        log_box.configure(state="disabled")
        btn_build.configure(state="disabled", text="COMPILAZIONE IN CORSO...", bg="#332b42")
        pbar.start(12)
        threading.Thread(target=worker, args=(Path(path_var.get().strip()), ver_var.get(), keep_var.get()), daemon=True).start()

    btn_build.configure(command=on_start)
    pump_queue()
    win.mainloop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="BlackBone Live Installer Builder")
    parser.add_argument("project_dir", nargs="?", help="Percorso cartella progetto")
    parser.add_argument("--version", default="", help="Versione da applicare all'installer")
    parser.add_argument("--keep-stage", action="store_true", help="Non eliminare _installer_build al termine")
    args = parser.parse_args()
    if args.project_dir:
        build_project(Path(args.project_dir), print, version=args.version, keep_stage=args.keep_stage)
    else:
        launch_gui()
