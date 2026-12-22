from pathlib import Path
import json, os, subprocess, sys
p = Path(__file__).resolve().parent / "checkpoints" / "checkpoint_info.json"
if not p.is_file():
    print("[i] Nessun checkpoint_info.json")
    sys.exit(0)
try:
    path = json.loads(p.read_text(encoding="utf-8")).get("path") or ""
except Exception as e:
    print("[i]", e)
    sys.exit(0)
if path and Path(path).is_file():
    print("[OK] checkpoint:", path)
    # set for current process tree via printing for parent - parent reads env file
    out = Path(__file__).resolve().parent.parent / ".bb_ckpt"
    out.write_text(path, encoding="utf-8")
    if os.name == "nt":
        subprocess.run(["setx", "BB_DIFFSINGER_CKPT", path], check=False, capture_output=True)
else:
    print("[i] path checkpoint non valido")
