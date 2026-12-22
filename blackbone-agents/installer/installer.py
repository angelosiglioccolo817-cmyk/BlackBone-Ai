"""
Installer - BlackBone Agents

Questo file viene trasformato in un .exe da build_installer.py, con la cartella 'payload' dentro:
    payload/app/            il programma (PyInstaller), da copiare nella cartella scelta
    payload/icon.ico        icona
    payload/manifest.json   elenco dei file con impronta SHA-256 (controllo finale)
    payload/version.txt     versione

Fa: sceglie la cartella (default: %LOCALAPPDATA%\\Programs\\BlackBone Agents), copia i file, controlla che siano
integri, crea i collegamenti (Menu Start / Desktop), registra il programma in "App installate" e scrive
uninstall.cmd. Impostazioni, chiavi API e chat stanno in ~/.blackbone-agents e NON vengono toccate.

Senza finestra:   BlackBoneAgents-Setup.exe --silent [--dir "C:\\percorso"] [--no-desktop] [--no-startmenu]
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

APP_NAME = "BlackBone Agents"
EXE_NAME = "BlackBoneAgents.exe"
REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\BlackBoneAgents"
NT = os.name == "nt"

TXT = {
    "it": {
        "title": "Installazione di " + APP_NAME, "intro": "Questo programma installa {n} versione {v} sul tuo computer.",
        "dir": "Cartella di installazione:", "browse": "Sfoglia...", "desktop": "Crea un'icona sul Desktop",
        "start": "Aggiungi al menu Start", "install": "Installa", "close": "Chiudi", "launch": "Avvia {n} alla fine",
        "data": "Impostazioni, chiavi API e chat restano nella tua cartella utente e non vengono cancellate.",
        "busy": "Installazione in corso...", "done": "Installazione completata.", "err": "Errore: ",
        "close_app": "Chiudo {n} se e' aperto...", "copy": "Copio i file...", "check": "Controllo i file...",
        "links": "Creo i collegamenti...", "reg": "Registro il programma...", "pick": "Scegli la cartella di installazione",
    },
    "en": {
        "title": "Install " + APP_NAME, "intro": "This installs {n} version {v} on your computer.",
        "dir": "Install folder:", "browse": "Browse...", "desktop": "Create a Desktop shortcut",
        "start": "Add to the Start menu", "install": "Install", "close": "Close", "launch": "Launch {n} when done",
        "data": "Settings, API keys and chats stay in your user folder and are not deleted.",
        "busy": "Installing...", "done": "Installation finished.", "err": "Error: ",
        "close_app": "Closing {n} if it is open...", "copy": "Copying files...", "check": "Checking files...",
        "links": "Creating shortcuts...", "reg": "Registering the program...", "pick": "Choose the install folder",
    },
}


def lang():
    try:
        if NT:
            import ctypes
            return "it" if (ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF) == 0x10 else "en"
    except Exception:  # noqa: BLE001
        pass
    return "it" if (os.environ.get("LANG", "") or "").lower().startswith("it") else "en"


def payload_dir() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "payload"


def default_dir() -> Path:
    if NT:
        return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Programs" / APP_NAME
    return Path.home() / "blackbone-agents-app"


def read_version() -> str:
    try:
        return (payload_dir() / "version.txt").read_text("utf-8").strip()
    except OSError:
        return ""


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ps(script: str) -> int:
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                          capture_output=True, creationflags=0x08000000).returncode


def make_shortcut(link: Path, target: Path, workdir: Path, icon: Path) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    q = lambda p: str(p).replace("'", "''")
    ps("$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');$s.TargetPath='%s';$s.WorkingDirectory='%s';"
       "$s.IconLocation='%s';$s.Description='%s';$s.Save()" % (q(link), q(target), q(workdir), q(icon), APP_NAME))


def shortcut_paths():
    appdata = Path(os.environ.get("APPDATA", str(Path.home())))
    desktop = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"
    return (appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / (APP_NAME + ".lnk"),
            desktop / (APP_NAME + ".lnk"))


def write_uninstaller(dest: Path) -> Path:
    start_lnk, desk_lnk = shortcut_paths()
    lines = [
        "@echo off",
        "setlocal",
        f'set "DIR={dest}"',
        f'taskkill /IM {EXE_NAME} /F >nul 2>nul',
        f'del /q "{start_lnk}" >nul 2>nul',
        f'del /q "{desk_lnk}" >nul 2>nul',
        f'reg delete "HKCU\\{REG_KEY}" /f >nul 2>nul',
        'echo Settings, API keys and chats are in %USERPROFILE%\\.blackbone-agents',
        'choice /c YN /d N /t 15 /m "Delete them too? (Y = yes, N = keep, default N after 15 s)"',
        'if errorlevel 2 goto keep',
        'rmdir /s /q "%USERPROFILE%\\.blackbone-agents" >nul 2>nul',
        ':keep',
        'start "" /b cmd /c "ping 127.0.0.1 -n 3 >nul & rmdir /s /q "%DIR%""',
        "exit /b 0",
    ]
    p = dest / "uninstall.cmd"
    p.write_text("\r\n".join(lines) + "\r\n", "ascii", errors="replace")
    return p


def register(dest: Path, version: str, size_kb: int, unin: Path) -> None:
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_KEY) as k:
        for name, val in (("DisplayName", APP_NAME), ("DisplayVersion", version), ("Publisher", "BlackBone"),
                          ("InstallLocation", str(dest)), ("DisplayIcon", str(dest / EXE_NAME)),
                          ("UninstallString", f'cmd /c ""{unin}""')):
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, val)
        winreg.SetValueEx(k, "EstimatedSize", 0, winreg.REG_DWORD, int(size_kb))
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)


def install(dest: Path, desktop: bool, startmenu: bool, log=print, progress=lambda f: None, t=None) -> Path:
    t = t or TXT[lang()]
    src = payload_dir() / "app"
    if not src.is_dir():
        raise RuntimeError("payload/app not found: the installer is damaged.")
    log(t["close_app"].format(n=APP_NAME))
    if NT:
        subprocess.run(["taskkill", "/IM", EXE_NAME, "/F"], capture_output=True, creationflags=0x08000000)
    files = [p for p in src.rglob("*") if p.is_file()]
    log(t["copy"])
    dest.mkdir(parents=True, exist_ok=True)
    # update: remove the old program files first (user data is elsewhere and stays)
    for old in dest.iterdir():
        if old.name != "uninstall.cmd":
            shutil.rmtree(old, ignore_errors=True) if old.is_dir() else old.unlink(missing_ok=True)
    total = max(1, len(files))
    size = 0
    for i, f in enumerate(files, 1):
        target = dest / f.relative_to(src)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, target)
        size += f.stat().st_size
        if i % 20 == 0 or i == total:
            progress(0.85 * i / total)
    log(t["check"])
    mf = payload_dir() / "manifest.json"
    if mf.exists():
        bad = []
        for rel, digest in json.loads(mf.read_text("utf-8")).get("files", {}).items():
            q = dest / rel
            if not q.is_file() or sha256(q) != digest:
                bad.append(rel)
        if bad:
            raise RuntimeError("Files damaged after copy: " + ", ".join(bad[:5]))
    progress(0.92)
    exe = dest / EXE_NAME
    if NT:
        icon = payload_dir() / "icon.ico"
        if icon.exists():
            shutil.copy2(icon, dest / "icon.ico")
        log(t["links"])
        start_lnk, desk_lnk = shortcut_paths()
        for want, link in ((startmenu, start_lnk), (desktop, desk_lnk)):
            if want:
                make_shortcut(link, exe, dest, dest / "icon.ico" if (dest / "icon.ico").exists() else exe)
        log(t["reg"])
        unin = write_uninstaller(dest)
        register(dest, read_version(), size // 1024, unin)
    progress(1.0)
    log(t["done"])
    return exe


# ------------------------------------------------------------------------------ finestra
def gui():
    import tkinter as tk
    from tkinter import filedialog, ttk
    lg = lang()
    t = TXT[lg]
    BG, FG, MU = "#0b0b0f", "#e8e8ee", "#8a8a96"
    win = tk.Tk()
    win.title(t["title"])
    win.geometry("600x460")
    win.configure(bg=BG)
    win.resizable(False, False)
    try:
        ic = payload_dir() / "icon.ico"
        if NT and ic.exists():
            win.iconbitmap(str(ic))
    except Exception:  # noqa: BLE001
        pass
    st = ttk.Style(win)
    st.theme_use("clam")
    st.configure("TFrame", background=BG)
    st.configure("TLabel", background=BG, foreground=FG)
    st.configure("TCheckbutton", background=BG, foreground=FG)
    st.configure("TButton", padding=8)
    st.configure("Horizontal.TProgressbar", troughcolor="#1a1a22", background="#c9d2f2")
    fr = ttk.Frame(win, padding=22)
    fr.pack(fill="both", expand=True)
    ttk.Label(fr, text=APP_NAME, font=("Segoe UI", 20, "bold")).pack(anchor="w")
    ttk.Label(fr, text=t["intro"].format(n=APP_NAME, v=read_version() or "?"), foreground=MU).pack(anchor="w", pady=(2, 14))
    ttk.Label(fr, text=t["dir"]).pack(anchor="w")
    row = ttk.Frame(fr)
    row.pack(fill="x", pady=(2, 10))
    dvar = tk.StringVar(value=str(default_dir()))
    ttk.Entry(row, textvariable=dvar).pack(side="left", fill="x", expand=True)

    def browse():
        d = filedialog.askdirectory(title=t["pick"], initialdir=str(Path(dvar.get()).parent))
        if d:
            dvar.set(str(Path(d) / APP_NAME) if Path(d).name != APP_NAME else d)
    ttk.Button(row, text=t["browse"], command=browse).pack(side="left", padx=(8, 0))
    dsk, stm, run_after = tk.BooleanVar(value=True), tk.BooleanVar(value=True), tk.BooleanVar(value=True)
    ttk.Checkbutton(fr, text=t["desktop"], variable=dsk).pack(anchor="w")
    ttk.Checkbutton(fr, text=t["start"], variable=stm).pack(anchor="w")
    ttk.Label(fr, text=t["data"], foreground=MU, wraplength=540).pack(anchor="w", pady=(10, 8))
    bar = ttk.Progressbar(fr, maximum=1.0)
    bar.pack(fill="x", pady=(4, 6))
    box = tk.Text(fr, height=6, bg="#101014", fg=FG, bd=0, font=("Consolas", 9), state="disabled")
    box.pack(fill="both", expand=True)
    bt = ttk.Frame(fr)
    bt.pack(fill="x", pady=(12, 0))
    state = {"done": False, "exe": None}
    ttk.Checkbutton(bt, text=t["launch"].format(n=APP_NAME), variable=run_after).pack(side="left")
    close = ttk.Button(bt, text=t["close"], command=win.destroy)
    close.pack(side="right")
    go = ttk.Button(bt, text=t["install"])
    go.pack(side="right", padx=8)

    def add(msg):
        win.after(0, lambda: (box.configure(state="normal"), box.insert("end", msg + "\n"), box.see("end"),
                              box.configure(state="disabled")))

    def prog(v):
        win.after(0, lambda: bar.configure(value=v))

    def work(dest):
        try:
            state["exe"] = install(dest, dsk.get(), stm.get(), add, prog, t)
            state["done"] = True
        except Exception as e:  # noqa: BLE001
            add(t["err"] + str(e))
        win.after(0, finished)

    def finished():
        close.configure(state="normal")
        if state["done"]:
            go.configure(text=t["close"], state="normal", command=lambda: finish())
        else:
            go.configure(state="normal")

    def finish():
        if run_after.get() and state["exe"]:
            try:
                subprocess.Popen([str(state["exe"])], cwd=str(Path(state["exe"]).parent))
            except OSError:
                pass
        win.destroy()

    def start():
        go.configure(state="disabled")
        add(t["busy"])
        threading.Thread(target=work, args=(Path(dvar.get()),), daemon=True).start()
    go.configure(command=start)
    win.mainloop()


def main(argv):
    if "--silent" in argv or "/S" in argv:
        dest = default_dir()
        if "--dir" in argv:
            dest = Path(argv[argv.index("--dir") + 1])
        install(dest, "--no-desktop" not in argv, "--no-startmenu" not in argv)
        return 0
    gui()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
