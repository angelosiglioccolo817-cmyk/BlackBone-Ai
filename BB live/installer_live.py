"""
BlackBone Live - Installer Standalone (GUI)
Viene impacchettato da build_installer_live_v3_4.py in BlackBoneLive-Installer.exe.
"""
import os
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

APP_NAME = "BlackBone Live"
APP_VERSION = "3.40"

COPY_FILES = [
    "server.py",
    "index.html",
    "blackbone_config.py",
    "setup.bat",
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
    "update.bat",
    "run.bat",
    "BlackBoneLive.vbs",
    "crea_collegamento.bat",
    "crea_collegamento.ps1",
    "detect_gpu.ps1",
    "README.txt",
    "icon.ico",
    "icon.png",
]

COPY_DIRS = [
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


def resource_root() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).parent.resolve()


def create_shortcuts(target_vbs: Path, work_dir: Path, icon_path: Path | None) -> None:
    desktop = Path(os.environ.get("USERPROFILE", "")) / "Desktop" / f"{APP_NAME}.lnk"
    start_menu = (
        Path(os.environ.get("APPDATA", ""))
        / "Microsoft"
        / "Windows"
        / "Start Menu"
        / "Programs"
        / f"{APP_NAME}.lnk"
    )
    icon_line = f'$s.IconLocation = "{icon_path}"; ' if icon_path and icon_path.is_file() else ""
    for lnk in (desktop, start_menu):
        lnk.parent.mkdir(parents=True, exist_ok=True)
        ps = (
            f'$ws = New-Object -ComObject WScript.Shell; '
            f'$s = $ws.CreateShortcut("{lnk}"); '
            f'$s.TargetPath = "{target_vbs}"; '
            f'$s.WorkingDirectory = "{work_dir}"; '
            f'$s.Description = "{APP_NAME} - Voice Changer RVC, Traduttore AI & Singing"; '
            f'{icon_line}'
            f'$s.Save()'
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )


def run_installer_gui():
    BG_DARK = "#07060a"
    BG_CARD = "#0e0c13"
    BG_INPUT = "#15121d"
    BORDER = "#262033"
    TEXT_MAIN = "#f3eff8"
    TEXT_MUTED = "#8c829e"
    ACCENT_OR = "#ff6b35"
    ACCENT_RD = "#df2966"

    win = tk.Tk()
    win.title(f"Installazione — {APP_NAME} v{APP_VERSION}")
    win.geometry("680x510")
    win.resizable(False, False)
    win.configure(bg=BG_DARK)

    src_root = resource_root()
    if (src_root / "icon.ico").is_file():
        try:
            win.iconbitmap(str(src_root / "icon.ico"))
        except Exception:
            pass

    style = ttk.Style(win)
    try:
        style.theme_use("clam")
    except Exception:
        pass
    style.configure("TProgressbar", troughcolor=BG_INPUT, background=ACCENT_OR, bordercolor=BORDER)

    default_dir = Path(os.environ.get("LOCALAPPDATA", "C:\\")) / "BlackBoneLive"
    dir_var = tk.StringVar(value=str(default_dir))
    setup_var = tk.BooleanVar(value=True)
    shortcut_var = tk.BooleanVar(value=True)

    header = tk.Frame(win, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
    header.pack(fill="x", padx=18, pady=(16, 10))

    tk.Label(
        header,
        text="BB",
        bg=ACCENT_RD,
        fg="#ffffff",
        font=("Segoe UI", 13, "bold"),
        width=3,
        pady=6,
    ).pack(side="left", padx=(14, 12), pady=12)

    tbox = tk.Frame(header, bg=BG_CARD)
    tbox.pack(side="left", pady=10)
    tk.Label(
        tbox,
        text=f"{APP_NAME.upper()}  •  v{APP_VERSION}",
        bg=BG_CARD,
        fg=TEXT_MAIN,
        font=("Segoe UI", 12, "bold"),
    ).pack(anchor="w")
    tk.Label(
        tbox,
        text="Installazione guidata: RVC Voice Changer, Traduttore AI & Singing",
        bg=BG_CARD,
        fg=TEXT_MUTED,
        font=("Segoe UI", 9),
    ).pack(anchor="w")

    card = tk.Frame(win, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, padx=16, pady=14)
    card.pack(fill="x", padx=18, pady=6)
    card.columnconfigure(1, weight=1)

    tk.Label(card, text="Cartella destinazione:", bg=BG_CARD, fg=TEXT_MAIN, font=("Segoe UI", 9, "bold")).grid(
        row=0, column=0, sticky="w", pady=(0, 10)
    )
    tk.Entry(
        card,
        textvariable=dir_var,
        bg=BG_INPUT,
        fg=TEXT_MAIN,
        insertbackground=TEXT_MAIN,
        relief="flat",
        font=("Consolas", 9),
        highlightbackground=BORDER,
        highlightthickness=1,
    ).grid(row=0, column=1, sticky="ew", padx=10, pady=(0, 10), ipady=5)

    def browse():
        d = filedialog.askdirectory(initialdir=dir_var.get())
        if d:
            dir_var.set(d)

    tk.Button(
        card,
        text="Sfoglia...",
        command=browse,
        bg="#1f1a2b",
        fg=TEXT_MAIN,
        activebackground="#2c253d",
        activeforeground="#ffffff",
        relief="flat",
        font=("Segoe UI", 9, "bold"),
        padx=12,
        pady=4,
        cursor="hand2",
    ).grid(row=0, column=2, pady=(0, 10))

    tk.Checkbutton(
        card,
        text="Crea collegamenti sul Desktop e nel Menu Start",
        variable=shortcut_var,
        bg=BG_CARD,
        fg=TEXT_MAIN,
        selectcolor=BG_INPUT,
        activebackground=BG_CARD,
        activeforeground=TEXT_MAIN,
        font=("Segoe UI", 9),
    ).grid(row=1, column=0, columnspan=3, sticky="w", pady=2)

    tk.Checkbutton(
        card,
        text="Avvia subito configurazione completa (Python 3.10, PyTorch, RVC e Traduttore)",
        variable=setup_var,
        bg=BG_CARD,
        fg=TEXT_MAIN,
        selectcolor=BG_INPUT,
        activebackground=BG_CARD,
        activeforeground=TEXT_MAIN,
        font=("Segoe UI", 9),
    ).grid(row=2, column=0, columnspan=3, sticky="w", pady=2)

    log_card = tk.Frame(win, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, padx=12, pady=10)
    log_card.pack(fill="both", expand=True, padx=18, pady=6)

    log_box = tk.Text(
        log_card,
        height=9,
        state="disabled",
        bg="#08070c",
        fg="#dcd6e8",
        relief="flat",
        font=("Consolas", 9),
        padx=8,
        pady=6,
    )
    log_box.pack(fill="both", expand=True)

    footer = tk.Frame(win, bg=BG_DARK)
    footer.pack(fill="x", padx=18, pady=(6, 16))

    pbar = ttk.Progressbar(footer, mode="determinate", maximum=100)
    pbar.pack(fill="x", pady=(0, 10))

    btn_install = tk.Button(
        footer,
        text="INSTALLA BLACKBONE LIVE",
        bg=ACCENT_OR,
        fg="#ffffff",
        activebackground=ACCENT_RD,
        activeforeground="#ffffff",
        relief="flat",
        font=("Segoe UI", 10, "bold"),
        pady=9,
        cursor="hand2",
    )
    btn_install.pack(fill="x")

    def ui_log(msg: str):
        win.after(0, lambda: _append(msg))

    def ui_prog(val: float):
        win.after(0, lambda: pbar.configure(value=val))

    def _append(msg: str):
        log_box.configure(state="normal")
        log_box.insert("end", msg + "\n")
        log_box.see("end")
        log_box.configure(state="disabled")

    def install_worker():
        try:
            src = resource_root()
            dst = Path(dir_var.get().strip()).resolve()
            dst.mkdir(parents=True, exist_ok=True)
            (dst / "models").mkdir(exist_ok=True)
            (dst / "recordings").mkdir(exist_ok=True)
            (dst / "songs").mkdir(exist_ok=True)

            ui_log(f"Installazione in corso in:\n  {dst}\n")
            total_steps = len(COPY_FILES) + len(COPY_DIRS) + 2
            step = 0

            for f in COPY_FILES:
                step += 1
                ui_prog((step / total_steps) * 100)
                s = src / f
                if s.is_file():
                    shutil.copy2(s, dst / f)
                    ui_log(f"  + {f}")

            for d in COPY_DIRS:
                step += 1
                ui_prog((step / total_steps) * 100)
                s = src / d
                if s.is_dir():
                    target_d = dst / d
                    if target_d.exists():
                        shutil.rmtree(target_d, ignore_errors=True)
                    shutil.copytree(s, target_d)
                    ui_log(f"  + {d}/")

            step += 1
            ui_prog((step / total_steps) * 100)
            icon_dst = dst / "icon.ico"
            if shortcut_var.get():
                ui_log("Creazione collegamenti sul Desktop e nel Menu Start...")
                create_shortcuts(dst / "BlackBoneLive.vbs", dst, icon_dst if icon_dst.is_file() else None)

            step += 1
            ui_prog(100)
            if setup_var.get():
                entry_bat = "install_all.bat" if (dst / "install_all.bat").is_file() else "setup.bat"
                if (dst / entry_bat).is_file():
                    ui_log(f"Avvio di {entry_bat} (non chiudere la finestra console finché non termina)...")
                    subprocess.Popen(["cmd.exe", "/k", entry_bat], cwd=str(dst))

            ui_log("\n✓ Copia file completata! Attendi la fine della console di setup.")
            win.after(0, lambda: messagebox.showinfo("Installazione avviata", f"File copiati in:\n{dst}\n\nAttendi il completamento della finestra console nera prima di avviare l'app."))
        except Exception as exc:
            ui_log(f"\n[ERRORE] {exc}")
            win.after(0, lambda: messagebox.showerror("Errore", str(exc)))
        finally:
            win.after(0, lambda: btn_install.configure(state="normal", text="INSTALLA BLACKBONE LIVE", bg=ACCENT_OR))

    def start():
        log_box.configure(state="normal")
        log_box.delete("1.0", "end")
        log_box.configure(state="disabled")
        btn_install.configure(state="disabled", text="INSTALLAZIONE IN CORSO...", bg="#332b42")
        threading.Thread(target=install_worker, daemon=True).start()

    btn_install.configure(command=start)
    win.mainloop()


if __name__ == "__main__":
    run_installer_gui()
