# BlackBone Video AI — UI + adapter WanGP

Applicazione desktop locale con interfaccia HTML/CSS/JavaScript ospitata da Flask e visualizzata in una finestra PyWebView. Include una coda lavori, upload dell'immagine sorgente e un adapter per la **Python API documentata di WanGP** quando è presente nell'installazione.

La schermata iniziale è **Genera video**. La **Coda** mostra le generazioni attive e i video trovati nelle cartelle di output predefinita e configurata, anche dopo un riavvio, evitando di mostrare più copie dello stesso video. Seleziona una scheda per mostrare il video completato, il prompt e il modello nell'anteprima grande; durante la generazione, il progresso percentuale è visualizzato al centro dell'anteprima. Per eliminare definitivamente un video completato, usa la X sulla sua scheda e conferma nel popup centrale; il file non sarà recuperabile. Lo stato e i comandi dei lavori ancora attivi restano visibili nell'anteprima grande. Il suono e le notifiche di completamento vengono riprodotti per le generazioni dell'app, non per i file già salvati rilevati nella cartella. Puoi filtrare o cercare i lavori e rimuovere dalla coda i video completati senza eliminarli con **Svuota completati**. La navigazione laterale dà accesso a Genera video, Coda, Modelli e Impostazioni. Aspetto e preferenze per le generazioni video (colore, seed predefinito, suono e notifiche al completamento) sono disponibili subito; il colore del tema viene salvato automaticamente quando lo scegli. In configurazione avanzata puoi scegliere WanGP o Standalone; entrambi eseguono generazioni reali quando sono configurati. Un solo lavoro alla volta usa la GPU.

## Avvio

Su Windows puoi installare l'applicazione desktop con il singolo file `release/BlackBoneVideoAI-Installer.exe`: non serve installare Python per avviare l'interfaccia. La schermata iniziale permette di scegliere la cartella e il collegamento sul desktop; durante l'installazione è mostrato il log dei passaggi. Al termine puoi scegliere **Avvia** o **Esci**. L'installer crea anche il collegamento nel menu Start. È necessario il runtime Microsoft Edge WebView2.

Quando confermi un aggiornamento dall'app, viene scaricato l'installer, l'app si chiude e si apre la procedura guidata di installazione. Premi **Avvia** per aprire BlackBone Video AI al termine oppure **Esci** per chiudere l'installer senza avviarla.

Per lo sviluppo, avvia `start_windows.bat` (serve Python 3.11) oppure esegui `python desktop_app.py`; per il server web usa `python app.py`. Il launcher di sviluppo installa le dipendenze dell'interfaccia se mancanti. Il profilo WanGP per RTX 20xx–50xx richiede Python 3.11.

### Discord Rich Presence

In **Impostazioni → Configurazione avanzata**, incolla il **Application ID** di un'applicazione creata nel [Discord Developer Portal](https://discord.com/developers/applications). Per mostrare il logo, apri l'applicazione nel portale, vai in **Rich Presence → Art Assets**, carica un'immagine quadrata e usa la chiave asset `blackbone_logo` (deve corrispondere esattamente). Tieni aperto Discord Desktop: l'attività mostra l'operazione (generazione, video da immagine, modifica o continuazione), l'avanzamento percentuale e il logo, compresi pausa e completamento. Prompt, nomi dei file e contenuti dei video non vengono inviati. Lascia vuoto l'ID per disattivare la Rich Presence; se Discord non è disponibile, l'app riprova automaticamente.

L'installer include i componenti dell'applicazione, non WanGP, i suoi pesi o le librerie GPU: WanGP e il relativo ambiente vanno installati a parte. Il motore Standalone è opzionale e, quando richiesto, scarica nel suo runtime le dipendenze ML (diversi GB) e i modelli selezionati; per configurarlo servono Python 3.10–3.13 e una connessione Internet. Questi componenti voluminosi e dipendenti dall'hardware non sono incorporati nell'installer.

Per avviare la sola interfaccia web a scopo di sviluppo, puoi ancora eseguire `python app.py`; il server sarà disponibile su `http://127.0.0.1:5050`.

### Modificare la UI e provarla live

La UI è divisa in tre file:

- `templates/index.html`: struttura delle pagine e testi.
- `static/style.css`: colori, dimensioni, spaziature e layout.
- `static/app.js`: interazioni, navigazione e richieste al server.

La barra laterale contiene le sezioni dell'app; la barra fissa in basso mostra il motore selezionato e il numero dei lavori attivi, e apre la coda video. In **Impostazioni → Aspetto** puoi cambiare palette, tema, contrasto, dimensione del testo, animazioni, sfondo, miniature dei modelli e vetro smerigliato; **Aspetto avanzato** permette di controllare gradienti e superfici in vetro. Le preferenze visive vengono salvate nel browser. In **Suoni** regoli il volume, abiliti i segnali per i diversi eventi e provi ciascun suono. Le opzioni legate a musica e copertine audio nell'immagine di riferimento sono adattate rispettivamente agli eventi della generazione video e alle miniature dei modelli.

Apri la cartella del progetto in VS Code e modifica questi file. Per mantenere il codice formattato, installa Node.js una sola volta, poi apri un terminale nella cartella del progetto ed esegui:

```powershell
npm.cmd install
npm.cmd run format
```

`npm.cmd run format:check` controlla la formattazione senza modificare i file. Prettier serve solo per lo sviluppo: non cambia l'avvio dell'app e non sostituisce Python.

Per vedere le modifiche nel browser con il backend attivo:

1. Apri il terminale integrato di VS Code nella cartella del progetto.
2. Avvia il server con `python app.py` (se Python di sistema non è ancora installato, installa prima Python da python.org ed esegui `start_windows.bat` una volta).
3. Apri `http://127.0.0.1:5050` nel browser.
4. Modifica HTML, CSS o JavaScript e aggiorna la pagina con `Ctrl+F5` per ricaricare anche i file statici. Il server Flask di sviluppo ricarica automaticamente le modifiche Python.

Per usare la finestra desktop normale, avvia invece `start_windows.bat`; per la UI in browser lascia attivo `app.py`. Evita l'estensione Live Server di VS Code: non esegue Flask, quindi i template e le API dell'app non funzionerebbero.

## Collegamento a WanGP

1. All'avvio BlackBone verifica soltanto il percorso WanGP già salvato: non esegue più scansioni automatiche delle unità. Se il percorso salvato non è valido, apri **Impostazioni** e usa **Rileva WanGP** (che esegue una scansione limitata delle cartelle utente, delle posizioni comuni e delle directory Pinokio note, con un budget di tempo di 25 secondi).
2. In **Impostazioni**, indica solo la cartella WanGP e premi **Verifica installazione** oppure **Rileva WanGP automaticamente**. WanGP viene eseguito usando l'ambiente Python cercato dentro la cartella WanGP (es. `.venv/Scripts/python.exe`); se non trovato, si usa il Python di sistema come fallback. Non viene usato Python globale o l'alias `WindowsApps`. Il percorso Python è mostrato solo come stato, non è modificabile.
3. L'ambiente Python di WanGP deve contenere PyTorch/CUDA e le dipendenze WanGP. Usa `WanGP\scripts\install.bat` per creare l'ambiente dedicato di WanGP (crea un `.venv` dentro la cartella WanGP). Non usare un venv WanGP separato per BlackBone. BlackBone non scarica né installa automaticamente i componenti ML.
4. In **Modelli**, premi **Verifica e rileva modelli**: prima viene verificata l'installazione WanGP/Python, poi viene letto il catalogo. Se la verifica fallisce, il catalogo non viene interrogato.
5. Seleziona in **Crea video** soltanto un modello rilevato come installato e scrivi il prompt. Per Image-to-Video carica PNG/JPG/WEBP/BMP.

### Compatibilità importante per WanGP v13.10

L'adapter usa `shared/api.py`, la Python API documentata nelle versioni di WanGP che la includono. Se il controllo segnala che `shared/api.py` manca, significa che la tua build v13.10 non espone questa API: **non avvierà una generazione finta**. In quel caso serve un adapter specifico per gli endpoint/componenti Gradio della tua build v13.10, che vanno verificati localmente prima di collegarli; non basta conoscere soltanto l'URL `127.0.0.1:7860`.

Il mapping del campo immagine può variare fra versioni e modelli. Se il modello restituisce un errore sui parametri immagine, l'adapter lo segnala anziché dichiarare completato un lavoro senza video.

## Motore Standalone

1. In **Impostazioni → Configurazione avanzata**, seleziona **Standalone (Diffusers)** e premi **Configura runtime Standalone**. Serve Python 3.10–3.13 installato sul PC e una connessione Internet. L'app crea un ambiente dedicato nella cartella dati dell'app (`Standalone\runtime`) e vi installa PyTorch, Diffusers e le dipendenze; l'installazione può scaricare diversi GB di componenti software. Non scarica i pesi dei modelli.
2. Apri **Modelli** e premi **Cerca modelli online**. BlackBone scorre tutte le pagine del catalogo pubblico Hugging Face e filtra i repository pubblici che dichiarano pipeline video Diffusers supportate e pesi safetensors; se trova più repository con lo stesso nome, tiene quello più popolare per evitare copie e duplicati. Salva l'inventario nella cartella dati dell'app (`%LOCALAPPDATA%\BlackBone Video AI\Standalone` su Windows). Per evitare centinaia di richieste durante la ricerca, le dimensioni esatte vengono arricchite in modo limitato; gli altri modelli mostrano una stima finché non vengono cercati o aggiornati.
3. Premi **Scarica modello** solo sulle schede desiderate. I pesi vengono salvati in `models` nella stessa cartella dati; il download è riprendibile e non parte automaticamente durante la ricerca.
4. Seleziona un modello installato, scegli **Text-to-Video** o **Image-to-Video** e avvia la generazione. L'elaborazione avviene localmente con PyTorch; la GPU CUDA viene usata quando disponibile. Le dimensioni dei modelli possono superare ampiamente la VRAM disponibile.

Standalone supporta le pipeline Diffusers Wan, LTX e CogVideoX riconosciute dal catalogo e, al momento, le modalità **Text-to-Video** e **Image-to-Video**. Video-to-Video e Continua video restano disponibili con WanGP, non con Standalone. Per sicurezza, la ricerca esclude repository gated/privati e codice remoto; il downloader scarica configurazioni e pesi safetensors necessari alla pipeline.

## Limiti attuali

- WanGP carica modello e pesi in VRAM: BlackBone esegue **un solo lavoro alla volta** quando il motore è `wan2gp` (il limite di 1 viene applicato dal server, anche se in Impostazioni ne fosse impostato un altro).
- L'adapter implementa **Text-to-Video**, **Image-to-Video**, **Video-to-Video**, **Continua video** e **Sostituisci personaggio** tramite la Python API documentata: l'immagine usa `image_start` con `image_prompt_type=S`, il video sorgente usa `video_source` con `image_prompt_type=V`, la sostituzione personaggio usa `video_guide` + `image_refs`.
- **Video → Video**: carichi una clip e il prompt la trasforma. Il video sorgente viene riutilizzato (i suoi frame finiscono nel risultato) e lo slider **Durata finale** indica la durata totale del risultato: il server calcola quanti frame generare sottraendo quelli che arrivano dal sorgente. Il cursore **Forza sul video sorgente** (`input_video_strength`, 0–1) decide quanto il modello deve seguire il video: 0 = solo il prompt, 1 = replica il sorgente.
- **Continua video**: prolunga la clip caricata. Gli ultimi **frame di raccordo** del sorgente (1–97) fanno da base e i secondi scelti vengono generati in aggiunta; la durata finale è `raccordo + secondi generati`. In questa modalità si può scegliere come sorgente **un video già generato presente in coda** (non serve ricaricarlo da disco: il server risolve il file dai propri registri).
- **Sostituisci personaggio** (solo WanGP): carichi il video in cui è presente la persona da sostituire e una foto chiara della persona da inserire al suo posto. Il modello segue movimento e scena del video di controllo (`video_guide`) con la foto come riferimento (`image_refs`); per i modelli con un processo dedicato esplicito (es. Wan Animate: “Replace Person in Control Video by Person in Ref Image”, SCAIL-2: “Replace One Person”) l’adapter seleziona quel `video_prompt_type`, altrimenti mantiene il default del modello. Il prompt è facoltativo e la durata è quella del video risultante. Serve un modello installato che dichiara **immagini di riferimento + video di controllo** (es. Wan2.2 Animate, Viggle-Animate, SCAIL-2, MoCha): con gli altri modelli o con Standalone la modalità è nascosta/bloccata con errore esplicito. Nota Viggle-Animate: il suo workflow ideale richiede un *frame già modificato* della stessa clip come riferimento; una foto diversa della persona può funzionare ma con qualità inferiore. Usa solo video e foto di cui hai i diritti o il consenso delle persone ritratte.
- **Mantieni il personaggio (aspetto e voce)**: la traccia audio del video sorgente viene estratta e usata come *audio guide* di WanGP (modalità `A`: il video è generato sullo soundtrack + prompt), quindi la voce del risultato è quella del sorgente; in parallelo la forza sul video sorgente viene portata al massimo e i frame di raccordo aumentati, così l'aspetto resta fedele. **Limite onesto**: WanGP v13.10 non espone per LTX-2 un meccanismo di identità basato su immagini di riferimento (`image_ref_choices` è vuoto), quindi l'aspetto è preservato dai frame realmente riutilizzati e dalla forza sul sorgente, ma non è garantito al 100% come con un LoRA/ID‑LoRA addestrato sul personaggio.
- Le risoluzioni accettate sono quelle di WanGP: 832×480, 1280×720, 1920×1088, 720×1280 e 1024×1024; i FPS sono 16, 24 o 30 e la durata massima dipende dal modello (dal catalogo, non dai valori generici del form).
- **Audio e controlli avanzati**: audio prompt, parlato, audio guidance, STG, modality guidance, guidance rescale e sampler sono mostrati/applicati solo dove il modello WanGP dichiara la capacità o l’API espone il relativo parametro. Se un campo richiesto non è esposto dal modello, la generazione segnala l’incompatibilità invece di fingere di applicarlo. Text-to-Video e Image-to-Video sono disponibili quando supportati; l’Image-to-Video mostra l’anteprima del file scelto.
- Il **seed** `-1` (predefinito) chiede un seed casuale a WanGP; un valore positivo rende la generazione riproducibile.
- I preset di qualità impostano gli **step di inferenza** (15 / 30 / 50) e restano modificabili da 1 in su; anche la guidance scale può partire da 0. Il post-processing è facoltativo e usa FFmpeg per ridimensionamento Lanczos 2×, interpolazione dei frame 2×, codec H.264/H.265/VP9, CRF e bitrate. Il ridimensionamento è interpolazione classica, non super-resolution AI.
- Il formato del video scaricato è quello **realmente prodotto** da WanGP (mp4, webm, mov o mkv): la UI lo mostra accanto al pulsante di download.
- La risoluzione finale è scelta da WanGP: arrotonda a multipli di 32 (832×480 diventa 832×448) e, in image-to-video, segue il formato dell'immagine sorgente. Quando `ffprobe` è disponibile, la scheda del lavoro mostra dimensioni e durata reali del file (`richiesto → reale`).
- Per GPU con 10 GB VRAM, prova inizialmente 832×480/480p, batch singolo e 5 secondi; aumenta durata e risoluzione gradualmente. Il carico reale dipende dal modello, dai preset di memoria e dalla versione.
- La coda della UI è locale; WanGP può gestire anche la propria coda interna.
- Non esporre il server Flask su Internet senza autenticazione e revisione di sicurezza.

## Riferimento API

La documentazione di WanGP descrive `shared.api.init(...)`, `session.get_default_settings(...)` e `session.submit_task(...)`: https://github.com/deepbeepmeep/WanGP/blob/main/docs/API.md

Qualsiasi prodotto che integra WanGP deve dichiarare chiaramente di usare WanGP e rispettarne i termini.

## Model Hub e rilevamento

La pagina **Modelli** mostra il catalogo del motore selezionato. Con WanGP interroga `shared.api` dopo la verifica dell'installazione e conserva il catalogo in `model_inventory.json`. Con Standalone cerca online i repository pubblici Hugging Face che dichiarano una pipeline Diffusers supportata e conserva il risultato nella cartella dati dell'app, separata dai file del progetto. Entrambi i cataloghi vengono ripristinati all'avvio e aggiornati solo su richiesta. Lo stato installato di Standalone viene verificato sul contenuto della cartella locale; quello WanGP segue le informazioni esposte dalla sua API.

Su GPU NVIDIA, la pagina Modelli rileva modello della scheda, VRAM e RAM di sistema. Per ogni modello mostra requisiti minimi stimati e risorse consigliate; ordina prima i modelli che rientrano nei valori consigliati, poi quelli stimati utilizzabili con offload e infine quelli al limite o con requisiti probabilmente insufficienti. Le stime sono orientative e basate sulla famiglia e sui parametri dichiarati nel nome: non sono benchmark né garanzie di avvio. Il CPU offload può ridurre la VRAM necessaria a costo di maggiore RAM e tempi più lunghi; quantizzazione, risoluzione e runtime possono cambiare i requisiti reali. Se la GPU o la dimensione del modello non sono riconosciute, il catalogo resta disponibile senza raccomandazioni hardware complete.

Il catalogo può essere filtrato per tutti i modelli, installati e non installati. L'avviso introduttivo della pagina può essere chiuso e la scelta viene ricordata nel browser.

Per un modello con pesi mancanti, **Scarica modello** usa il downloader ufficiale WanGP nella cartella `checkpoints`, oppure Hugging Face Hub per salvare il repository Diffusers nella cartella dati locale. Il download è esplicito, mostra lo stato, può essere annullato e aggiorna il catalogo locale al termine. I pesi possono essere molto grandi. I modelli gated e privati sono esclusi dal catalogo Standalone. BlackBone non scarica automaticamente i pesi di alcun modello senza un clic esplicito.

### Percorsi Windows dell'utente

Il rilevamento automatico cerca la cartella WanGP, controlla che contenga `wgp.py` o `gradio_server.py` e verifica che l'ambiente Python di WanGP possa importare PyTorch. Se PyTorch non è installato lì, la verifica mostra la diagnostica invece di passare silenziosamente a un Python globale o a un altro ambiente.

La coda mostra una striscia di fotogrammi, durata e FPS, non una decorazione a spettro audio.

I file sorgente caricati (immagine o video) e i file di richiesta temporanei vengono eliminati al termine del lavoro; i caricamenti orfani più vecchi di 24 ore vengono ripuliti all'avvio del server.


## Progressione e telemetria GPU

La coda mostra una striscia di fotogrammi e una percentuale di avanzamento. Quando WanGP non espone un progresso reale, la percentuale è una stima temporale esplicitamente etichettata, e non una misura dei passi interni del modello. Temperatura, utilizzo GPU e VRAM vengono letti da `nvidia-smi` ogni 5 secondi solo mentre è in corso una generazione; non viene avviato un processo di monitoraggio permanente e non viene importato PyTorch per leggere la telemetria.
