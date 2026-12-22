#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
echo "============================================"
echo " BLACKBONE VOCALS - venv + setup"
echo "============================================"

# Se ELECTRON_RUN_AS_NODE e' impostato, Electron parte in modalita' Node e app/ipcMain risultano undefined
unset ELECTRON_RUN_AS_NODE

if ! command -v node >/dev/null; then
  echo "Node.js mancante"; exit 1
fi
if [ ! -f node_modules/electron/package.json ]; then
  npm install
fi

VENV="$(pwd)/.venv"
if [ -x "$VENV/bin/python" ]; then
  VPY="$VENV/bin/python"
else
  BASE=python3
  command -v python3.11 >/dev/null && BASE=python3.11
  command -v python3.10 >/dev/null && BASE=python3.10
  echo "[*] Creo venv con $BASE"
  "$BASE" -m venv "$VENV"
  VPY="$VENV/bin/python"
fi

echo "[OK] $("$VPY" --version)"
"$VPY" -m pip install -U pip wheel setuptools
"$VPY" -c "import torch" 2>/dev/null || "$VPY" -m pip install torch --index-url https://download.pytorch.org/whl/cpu
"$VPY" -m pip install -U demucs soundfile numpy openai-whisper
"$VPY" -c "import whisper; whisper.load_model('base')" || true

DSROOT="$(pwd)/python/diffsinger_engine/DiffSinger"
if [ ! -f "$DSROOT/README.md" ] && command -v git >/dev/null; then
  mkdir -p "$(dirname "$DSROOT")"
  git clone --depth 1 https://github.com/openvpi/DiffSinger.git "$DSROOT" || true
fi
export BB_DIFFSINGER_ROOT="$DSROOT"
export BB_PYTHON="$VPY"

echo "Avvio..."
exec npm start
