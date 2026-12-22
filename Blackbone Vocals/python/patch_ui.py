#!/usr/bin/env python3
"""Inserisce src/voices_addon.js DENTRO lo script principale di src/index.html.

Lo script dell'app e' racchiuso in una funzione, quindi un <script src> esterno non vedrebbe
le sue variabili (banks, S, ...). Il blocco e' delimitato da marcatori: rilanciare il patch
lo aggiorna senza duplicarlo. Funziona su qualsiasi versione di index.html con la stessa struttura.
"""
from pathlib import Path
import sys

START = "/*BB_ADDON_START*/"
END = "/*BB_ADDON_END*/"

root = Path(__file__).resolve().parent.parent
idx = root / "src" / "index.html"
add = root / "src" / "voices_addon.js"
if not idx.is_file() or not add.is_file():
    print("[AVVISO] index.html o voices_addon.js mancante: salto il patch voci")
    sys.exit(0)

html = idx.read_text(encoding="utf-8")
code = add.read_text(encoding="utf-8")
if "</script" in code.lower():
    print("[ERRORE] voices_addon.js contiene </script>"); sys.exit(1)
block = START + "\n" + code + "\n" + END + "\n"

if START in html and END in html:
    a = html.index(START)
    b = html.index(END) + len(END)
    if html[b:b + 1] == "\n":
        b += 1
    html = html[:a] + block + html[b:]
    idx.write_text(html, encoding="utf-8")
    print("[OK] voci aggiornate in index.html")
    sys.exit(0)

end_script = html.rfind("</script>")
if end_script < 0:
    print("[AVVISO] nessun <script> in index.html"); sys.exit(0)
head = html[:end_script]
close = head.rstrip()
if not close.endswith("})();"):
    print("[AVVISO] struttura di index.html diversa dal previsto: voci non aggiunte")
    sys.exit(0)
cut = len(close) - len("})();")
html = head[:cut] + block + head[cut:] + html[end_script:]
idx.write_text(html, encoding="utf-8")
print("[OK] voci aggiunte a index.html")
