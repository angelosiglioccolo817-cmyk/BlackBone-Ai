# BlackBone Stream

Finestra protetta per le **integrazioni** che aggiungi tu, con una libreria personale in stile BlackBone: ogni integrazione è una tessera della tua collezione e, quando la apri, al posto della pagina iniziale del sito vedi prima la UI nativa BlackBone dell’integrazione.

## La Home

- **Barra laterale (rail)** come BlackBone AI / BlackBone Image: logo, sezioni *Panoramica · Libreria · Recenti* con indicatore scorrevole, pulsante **+ Nuova integrazione**, elenco rapido dei recenti e statistiche (integrazioni salvate, schede aperte, blocchi) con barre di avanzamento.
- **Panoramica**: stage principale con l’integrazione selezionata a tutta pagina (titolo grande, colore d’accento dinamico, tessera artistica inclinata) e il dock in basso: le tessere si scorrono con la rotella o con ←/→, Invio apre l’integrazione in evidenza.
- **Libreria**: tutte le integrazioni come cover stile BlackBone Emulation. Clic per aprire la pagina dell’integrazione, tasto destro per fissare nei preferiti, ricerca e filtro per categoria (Anime, Film & TV, Streaming, Musica, Sport, Altri).
- **Recenti**: le pagine che resti a guardare per qualche secondo — un clic le riapre nella finestra della loro integrazione.

## Integrazioni (la UI BlackBone al posto della landing del sito)

Ogni integrazione ha una pagina nativa BlackBone:

- hero con icona, nome, categoria e stato della finestra protetta;
- **ricerca interna**: scrivi nella UI BlackBone e il risultato si apre nella finestra protetta, sullo stesso indirizzo dell’integrazione (niente reindirizzamenti fuori dal dominio);
- **sezioni**: scorciatoie configurabili (es. `Anime | /anime`) che aprono le aree del sito restando nella finestra protetta;
- **recenti di questa integrazione**: le pagine già viste lì, pronte da riaprire.

Durante la navigazione la barra in alto resta BlackBone: oltre a indietro/avanti/ricarica/zoom mostra il badge dell’integrazione (clic → pagina nativa), la ricerca nell’integrazione e le chip delle sezioni. La UI BlackBone è la shell dell’app (rail laterale + barra superiore) intorno alla finestra protetta: **nessun pannello viene iniettato dentro la pagina** e non viene rubato spazio al contenuto. Dentro la pagina, invece, **tutta** la chrome del sito viene nascosta (header, navigazione, footer, sidebar, banner e widget fissi) e il contenuto viene rifatto in stile BlackBone: sfondo scuro, titoli di sezione (es. *Ultime Aggiunte*, *Ultimi Episodi*) con accento, griglie di locandine come card, pulsanti azione evidenziati e, nelle pagine dettaglio, poster arrotondato, titolo in evidenza e lista episodi come pulsanti BlackBone. La trasformazione si mostra/nasconde solo dal pulsante corrispondente nella barra dell’app, e si può disattivare del tutto in Impostazioni → *UI BlackBone nelle pagine*.

Per configurarla: **Modifica integrazione** → *Percorso di ricerca (con {query})* (es. `/search?q={query}`, quello vero del sito che hai aggiunto) e *Sezioni*, una per riga come `Etichetta | /percorso`. Se non li imposti, la pagina BlackBone mostra comunque hero, recenti e il pulsante per entrare nella finestra protetta.

> BlackBone Stream non contiene cataloghi precaricati né scraping di siti terzi: ogni integrazione la crei e la configuri tu con nome, indirizzo, percorso di ricerca e sezioni.

## Finestra protetta

La pagina non può rimbalzare su domini esterni, aprire popup o avviare download; popup, permessi (tranne lo schermo intero della finestra dell’app) e download vengono bloccati e mostrati nella barra. Ogni integrazione ha la sua sessione isolata (cookie e storage separati). Il pulsante fullscreen dei player e il pulsante *Schermo intero* (`F11`) mettono a tutto schermo la finestra BlackBone, con `Esc` per uscire. In fullscreen il video occupa tutto lo schermo: avvicina il mouse al bordo superiore per far ricomparire la barra BlackBone (ricerca, home, indietro); allontanandolo di nuovo la barra si nasconde.

## Uso

1. `npm install` poi `npm start` per avviare in sviluppo.
2. Accetta l’avviso iniziale e aggiungi le tue integrazioni con **+ Nuova integrazione** (o `Ctrl+T`): nome, indirizzo, categoria, percorso di ricerca/sezioni facoltativi e — se vuoi — un’immagine personalizzata al posto della favicon.
3. `npm run dist` crea il pacchetto con electron-builder.

Dati e impostazioni vengono salvati in `%APPDATA%\BlackBone Stream\blackbone-stream.json`.

## Scorciatoie

`←/→` cambia l’integrazione in evidenza · `Invio` la apre · `/` cerca nella libreria · `F11` schermo intero · `Ctrl+T` nuova integrazione · `Ctrl+W` chiudi scheda · `Ctrl+H` home · `Ctrl+R` ricarica · `Ctrl+,` impostazioni · `Ctrl++ / Ctrl+-` zoom.

## Avviso

BlackBone Stream è un raccoglitore di integrazioni che aggiungi tu: non ospita, non fornisce, non indicizza e non approva alcun contenuto, e non incoraggia la pirateria. Uso solo informativo: sei tu il responsabile delle integrazioni che aggiungi e del rispetto delle leggi sul diritto d’autore del tuo Paese. Usi l’app interamente a tuo rischio.
