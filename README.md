# Blackbone Vocals

App desktop di sintesi vocale in stile VOCALOID, con **separazione voce/base tramite Demucs**.

## Funzionalità principali

- Editor piano-roll (note, pitch line, parametri, testo)
- Voicebank sintetiche + campioni personali
- Import canzone + rilevamento melodia (YIN)
- **Separazione voce / strumentale con Demucs (htdemucs)**
- Esporta WAV, salva/apri progetto `.bbm`
- Menu nativo, scorciatoie, app installabile

## Requisiti

### App
- Node.js 18+
- npm

### Separazione voce (Demucs)
- Python 3.9+
- Pacchetti: `demucs`, `torch`, `soundfile`

```bash
# CPU (consigliato se non hai GPU NVIDIA)
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install demucs soundfile numpy

# oppure
pip install -r python/requirements.txt
```

La prima esecuzione scarica i pesi del modello (~300 MB – 1 GB a seconda del modello).

## Installazione e avvio

### Windows (consigliato)
Fai doppio clic su **`start.bat`**.
Al primo avvio installa da solo:
- dipendenze npm (Electron)
- Python packages (torch CPU + demucs) se Python è nel PATH

Se mancano Node.js o Python, apre le pagine di download.

### macOS / Linux
```bash
chmod +x start.sh
./start.sh
```

### Manuale
```bash
cd BlackboneMusic
npm install
npm start
```

Build installabile:

```bash
npm run build:win    # Windows
npm run build:mac    # macOS
npm run build:linux  # Linux
```

### Setup Windows con Build Maker

Per creare un setup `.exe` che installa i sorgenti dell'app e crea i collegamenti:

```bash
python build_installer_blackbone.py
```

Il builder apre una finestra con controlli del progetto, nome del file installer, versione e log.
Il nome inserito determina il nome dell'EXE (l'estensione `.exe` viene aggiunta automaticamente);
il setup viene creato in `dist/installers/`. L'installer include l'icona BV e una schermata di
benvenuto grafica coordinata con il marchio Blackbone Vocals. Al primo avvio, `start.bat` richiede
Node.js e Python e scarica le dipendenze e i modelli necessari; venv, modelli già presenti, file audio
e cache locali non vengono inclusi nel setup. Per compilare direttamente l'app Electron resta
disponibile `npm run build:win`.

## Come separare voce e base

1. Avvia l’app (`npm start`)
2. Clicca **Separa voce** nella toolbar (oppure menu *Strumenti → Separa voce / base*)
3. Scegli il file della canzone
4. Attendi la separazione (progress bar)
5. Scegli cosa fare:
   - **Vocals** → rileva melodia e crea le note
   - **Instrumental** → usa come traccia guida
   - **Entrambi** → base come guida + vocals per la melodia

Gli stem vengono salvati in una cartella temporanea e puoi riusarli.

## Struttura

```
BlackboneMusic/
├── package.json
├── src/
│   ├── main.js       # Electron + IPC Demucs
│   ├── preload.js
│   └── index.html    # UI + sintesi
├── python/
│   ├── separate.py   # Script Demucs
│   └── requirements.txt
├── assets/
└── README.md
```

## Note su Demucs

| Modello | Qualità | Velocità | Note |
|---------|---------|----------|------|
| `htdemucs` | Alta | Media | Default, consigliato |
| `htdemucs_ft` | Molto alta | Più lenta | Fine-tuned |
| `mdx_extra` | Alta | Media | Alternativa MDX |

- Su **CPU** una canzone di 3–4 minuti può richiedere diversi minuti.
- Con **GPU CUDA** è molto più veloce.
- Variabile d’ambiente opzionale: `BB_PYTHON=/percorso/python` se Python non è nel PATH.

## Roadmap

- [x] Separazione voce/base (Demucs)
- [ ] Forced alignment testo (WhisperX)
- [ ] Motore sintesi neurale (DiffSinger / simile)
- [ ] Multitraccia completa
- [ ] Mixer avanzato

---

Blackbone Vocals — 2026

## Novità: funzioni stile VOCALOID
- Corsie parametri: Dinamica, Attack, Vibrato, Brillantezza, **Pitch Bend**, **Genere**, **Apertura**, **Respiro**
- Pannello **Nota**: testo, vibrato (profondità/velocità/ritardo/forma), portamento, scoop iniziale per nota
- Sensibilità Pitch Bend (PBS), Trasponi ±1 st / ±8va, Humanize, Auto-vibrato, Duplica, Dividi
- **Export/Import VSQX**, frecce per spostare la nota selezionata (Shift = ottava)


## GPU NVIDIA (RTX serie 50 inclusa)
`start.bat` esegue `python/ensure_torch.py`: rileva la GPU con `nvidia-smi` e, se PyTorch non e' adatto
(es. `cu124` su una RTX 5050), lo disinstalla e installa la build **CUDA 12.8 (cu128)**.
Serve il driver NVIDIA >= 570. Per forzare manualmente:

    .venv\Scripts\python python\ensure_torch.py --force

Per scegliere un'altra build: imposta `BB_CUDA_TAG` (es. `cu126`).
