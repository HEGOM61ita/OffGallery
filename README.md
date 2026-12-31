
<p align="center">
  <a href="#italiano">🇮🇹 Italiano</a> &nbsp;|&nbsp; <a href="#english">🇬🇧 English</a>
</p>

<p align="center">
  <img src="assets/logo3.jpg" alt="OffGallery Logo" width="200"/>
</p>

<h1 align="center">OffGallery</h1>

<p align="center">
  <strong>Sistema di catalogazione intelligente per fotografi, che rispetta la tua privacy</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12.9-blue?logo=python" alt="Python"/>
  <img src="https://img.shields.io/badge/PyTorch-2.7.1-red?logo=pytorch" alt="PyTorch"/>
  <img src="https://img.shields.io/badge/CUDA-11.8-green?logo=nvidia" alt="CUDA"/>
  <img src="https://img.shields.io/badge/License-AGPLV3-yellow" alt="License"/>
  <img src="https://img.shields.io/badge/100%25-Offline-brightgreen" alt="Offline"/>
  <img src="https://img.shields.io/badge/Windows-10%2F11-blue?logo=windows" alt="Windows"/>
  <img src="https://img.shields.io/badge/Linux-Ubuntu%20|%20Fedora%20|%20Arch-orange?logo=linux" alt="Linux"/>
  <img src="https://img.shields.io/badge/macOS-12%2B-lightgrey?logo=apple" alt="macOS"/>
</p>

<p align="center">
  <em>Analisi semantica ed estetica delle tue foto con AI locale. Zero cloud. Zero compromessi.</em>
</p>

<a id="italiano"></a>

---

> [!NOTE]
> **🌍 Supporto multilingua completo**
>
> OffGallery supporta ora 6 lingue (**IT, EN, FR, DE, ES, PT**) a tutti i livelli, in modo indipendente:
>
> - **Interfaccia grafica**: seleziona la lingua dal tab Configurazione → Lingua interfaccia
> - **Contenuti generati da LLM** (tag, descrizioni, titoli): scegli la lingua di output LLM indipendentemente dalla GUI. I tag vengono generati nella lingua configurata e salvati così nel database
> - **Ricerca semantica SigLIP**: multilingua nativo (Google SigLIP so400m) — la query viene passata direttamente senza traduzione, in qualsiasi lingua
> - **Ricerca per tag/keyword**: la query viene automaticamente tradotta nella lingua dei tag (la stessa `llm_output_language`) prima del matching, garantendo risultati corretti anche con tag in francese, tedesco, ecc.
>
> Le traduzioni avvengono tramite **Argostranslate** completamente offline. I pacchetti di traduzione vengono scaricati al primo avvio se necessari; un messaggio nel pannello Log informa l'utente sullo stato.

---

## Ultime Novità

| Data | Cosa | Note |
|------|------|------|
| 31 dic 2026 | **Statistiche e Auto-ottimizza corretti (v1.0.68)** | Statistiche: paesi e città non risultano più zero, l'ora di scatto non viene più spostata dal fuso orario, i tempi di posa finiscono nella fascia giusta, l'ambito conta solo le cartelle scelte e anni, mesi, ore e valutazioni sono in ordine naturale. Configurazione: la memoria del modello che scrive i tag era sottostimata (4,5-5,3 GB invece di circa 7 per `qwen3-vl:8b`), quindi "Auto-ottimizza" poteva riempire troppo una scheda da 8 GB. L'installer indica i requisiti aggiornati per i tag: scheda da 8 GB oppure 16 GB di RAM. |
| 30 dic 2026 | **Foto spostate, disco nuovo, foto cancellate (v1.0.67)** | Se rinomini una cartella, la sposti o cambi disco, "Riassegna…" (tasto destro in Gallery su una foto NO FILE, NO PATH o NO DISK) aggiorna il percorso di tutte le foto mancanti di quella cartella o di quel disco, senza rielaborare. In Ricerca "Verifica archivio…" trova le foto che non sono più sul disco, divise per causa, e le mostra in Gallery. L'elaborazione non cambia più da sola il percorso delle foto già in archivio trovate in un'altra cartella, in nessuna delle tre modalità: lo segnala e decidi tu. [Come si fa](https://offgallery.app/USER_MANUAL_IT.html#gall-riassegna). |
| 29 dic 2026 | **Punteggio estetico affidabile, foto doppie, Ricerca (v1.0.66)** | Il punteggio estetico usa ora i pesi addestrati di LAION: la stessa foto prende sempre lo stesso voto. Prima il voto cambiava a ogni avvio del programma, quindi quelli già in archivio vanno ricalcolati. L'ordine "Score composito" pesa davvero estetica (70%) e tecnica (30%). Rielaborare un JPEG cambiato dopo l'importazione non crea più una seconda voce in archivio. Con più modelli attivi alcune foto potevano restare senza embedding: corretto. Nella Ricerca "Reset" azzera anche luogo, coordinate e cartelle, e le ricerche salvate ricordano le cartelle scelte. |
| 28 dic 2026 | **Tag AI, specie e luogo leggibili da tutti i programmi (v1.0.65)** | Tag AI, specie e luogo vengono scritti come fanno Lightroom e darktable (linee guida MWG): ramo intero in `lr:hierarchicalSubject` e ogni livello anche in `dc:subject`. Prima "Leggi metadati da file" di Lightroom li scartava. Quando il file rientra in OffGallery non diventano tag dell'utente. Nei JPEG/TIFF che hanno già il blocco IPTC, parole chiave, titolo e descrizione IPTC vengono aggiornati insieme a XMP. Corretta la sincronizzazione della Gallery, che falliva con le descrizioni a più righe. Opzione per tenerli solo nell'albero nella scheda Export. |
| 27 dic 2026 | **Alberi di parole chiave e dati delle altre app (v1.0.64)** | Gli alberi di parole chiave di Lightroom, darktable e digiKam (es. `Luoghi\|Italia\|Verona`) vengono importati interi, mostrati come Luoghi › Italia › Verona, trovati cercando un livello qualsiasi e riscritti nel file come albero; un ramo cancellato in OffGallery non ricompare. Prima l'elaborazione li spezzava in parole sciolte e "Esporta DB → XMP" li toglieva dal file. Quando scrive un XMP, OffGallery modifica solo i suoi sei campi: la cronologia di darktable e i namespace sconosciuti non vengono più persi. |
| 26 dic 2026 | **Ritocchi a installer e app (v1.0.63)** | Nella scheda Processing le descrizioni dei plugin seguono la lingua dell'interfaccia. L'installer chiede almeno 20 GB liberi (25 con i tag automatici), come indicato nella documentazione. Su Linux le voci del menu applicazioni hanno la descrizione nella lingua scelta. Il file di istruzioni nella cartella `plugins/` è stato riscritto (italiano e inglese) con le indicazioni corrette. |
| 26 dic 2026 | **Installer e Manager in inglese (v1.0.62)** | La prima schermata di `OffGallerySetup` (Windows e Linux) chiede la lingua: italiano o inglese. Installer e OffGallery Manager seguono la scelta, che si può cambiare dal pulsante 🌐; scegliendo l'inglese anche OffGallery parte in inglese (interfaccia, testi AI e ricerche). Su Mac lo script inglese fa lo stesso. |
| 26 dic 2026 | **Plugin in inglese, tag automatici su Mac, documentazione (v1.0.61)** | Con l'interfaccia in inglese anche le finestre dei plugin (BioNomen, GeoNames, GeoSpecies, NaturArea, Meteo) e le loro descrizioni sono in inglese; nella Ricerca e nelle Statistiche le ultime etichette rimaste in inglese sono ora tradotte. Su Mac l'installer scarica lo stesso modello per i tag che l'app usa (`qwen3-vl:8b-instruct-q4_K_M`): prima i tag automatici non partivano finché non si cambiava modello a mano. La configurazione di NaturArea non chiede più file WDPA da scaricare (le aree protette arrivano dal servizio online). Su Mac i plugin sono già inclusi nel codice scaricato. Nuovo sito con guida video e blog in italiano e inglese. **Plugin**: su Windows e Linux reinstallali dalla sezione «Plugin» del Manager per avere le finestre tradotte. |
| 25 dic 2026 | **Installer Linux per Ubuntu 22.04, Debian 12 e Mint 21 (v1.0.60)** | L'installer Linux della v1.0.59 richiedeva una versione recente di glibc e su questi sistemi non partiva: ora è compilato su Ubuntu 22.04 e funziona anche sulle distribuzioni successive. Prima di installare controlla le librerie grafiche Qt del sistema e, se ne mancano, indica il comando per installarle. |
| 25 dic 2026 | **Foto con lo stesso nome, tag dai file XMP, interfaccia in inglese (v1.0.59)** | Due foto con lo stesso nome in cartelle diverse non si scambiano più tag, titolo e descrizione durante l'elaborazione AI (prima una riceveva i dati dell'altra e la seconda restava vuota). I tag scritti in file XMP separati accanto a JPG/TIFF/PNG (digiKam, ACDSee, Windows Foto) ora vengono importati e si trovano con la ricerca; le keyword IPTC e XMP vengono unite. "Rielabora tutto" non cancella più i tag aggiunti in OffGallery. Export XMP: nessuna keyword duplicata a ogni riesportazione, "Sovrascrivi tag AI" ora funziona davvero, e le foto omonime esportate in una cartella unica non si mescolano più (con "Mantieni struttura" finiscono in sottocartelle). Interfaccia in inglese: tradotte le Statistiche, molti dialoghi e le etichette dei plugin. |
| 13 nov 2026 | **Elaborazione di archivi molto grandi, stabile e più veloce da avviare** | Risolta una perdita di memoria che durante l'elaborazione di decine di migliaia di foto faceva crescere senza fine la memoria usata dal programma, fino a bloccare il computer: ora l'uso di memoria resta costante per tutto il processo (verificato su 22.000 foto, circa 6 ore, zero errori). La fase iniziale di controllo delle immagini già catalogate (modalità «Solo nuove immagini»), che su 22.000 foto richiedeva circa 10 minuti, è ora drasticamente più rapida grazie a un nuovo indice nel database, creato automaticamente al primo avvio. Il messaggio di BioCLIP indica ora «CPU, come da configurazione» invece di segnalare una falsa mancanza di VRAM. |
| 3 set 2026 | **Correzioni e stabilità (v1.0.43 → v1.0.50)** | Ricerca: risolto uno sfarfallio dell'interfaccia su archivi grandi e il caso in cui le foto ruotate tornavano dritte nei risultati. Gallery: selezione multipla con Shift+click, cancellazione più affidabile. Elaborazione: descrizioni corrette sui RAW scattati in bianco e nero. Installer/Manager: pulsanti non più tagliati a nessuna risoluzione, la cartella di installazione scelta manualmente viene ora ricordata tra un avvio e l'altro. |
| 11 lug 2026 | **Plugin gratuiti per tutti** | Tutti i plugin (BioNomen, GeoNames, GeoSpecies, NaturArea, Meteo, Ollama, LM Studio, Contesto Prompt) sono ora liberamente scaricabili, senza più richiesta via email. **Windows e Linux**: installali dall'installer grafico, sezione «Plugin». **macOS**: scarica lo zip dalla [pagina plugin](https://offgallery.app/features.html#plugin) ed estrai in `plugins/`. Gli zip contengono solo il codice; i dati (mappe, database specie) vengono scaricati a runtime. Incluso un fix a BioNomen: i nomi comuni escono sempre nella lingua di output selezionata. |
| 20 mag 2026 | **Ricerca semantica potenziata con SigLIP (Google)** | Sostituisce CLIP con `google/siglip-so400m-patch14-384`: multilingua nativo (cerca in italiano direttamente, senza traduzione), addestrato su 10B coppie immagine-testo, più accurato su query in linguaggio naturale. Embedding 1152 float. |
| 8 mag 2026 | **Installer guidato Windows — [`OffGallerySetup.exe`](https://github.com/HEGOM61ita/OffGallery/releases/latest/download/OffGallerySetup.exe)** | Wizard in 5 schermate: rileva la GPU (NVIDIA/AMD/CPU), installa Miniconda, Python, librerie, modelli AI (~8 GB) e opzionalmente Ollama. Nessun terminale, nessuna configurazione manuale. Crea collegamento sul Desktop. |
| 8 mag 2026 | **Installer guidato Linux — [`OffGallerySetup`](https://github.com/HEGOM61ita/OffGallery/releases/latest/download/OffGallerySetup)** | Wizard grafico nativo per Linux (Ubuntu, Fedora, Arch e compatibili). `chmod +x OffGallerySetup && ./OffGallerySetup` — installa tutto e crea la voce nel menu applicazioni. Nessun terminale necessario. |

Storico completo nelle [**Discussions**](https://github.com/HEGOM61ita/OffGallery/discussions).

---

## Perché OffGallery?

Sei un fotografo che vuole catalogare migliaia di immagini RAW senza affidarle a servizi cloud? Vuoi cercare le tue foto con linguaggio naturale ("tramonto con montagne") mantenendo tutto sul tuo PC? **OffGallery è la risposta.**

In cinque video brevi: [come funziona OffGallery](https://offgallery.app/video/).

### Caratteristiche Principali

| Funzionalità | Descrizione |
|--------------|-------------|
| **Installazione one-click (Windows e Linux)** | [`OffGallerySetup.exe`](https://github.com/HEGOM61ita/OffGallery/releases/latest/download/OffGallerySetup.exe) (Windows) e [`OffGallerySetup`](https://github.com/HEGOM61ita/OffGallery/releases/latest/download/OffGallerySetup) (Linux) installano tutto in automatico: Miniconda, Python, librerie, modelli AI (~10 GB) e, se scelto, Ollama. Nessun terminale. macOS: un comando da incollare nel Terminale avvia lo script guidato |
| **Foto sempre in locale** | Le foto non lasciano mai il computer: tutti i modelli AI girano in locale e, dopo l'installazione, la ricerca funziona senza internet. Solo alcuni plugin facoltativi (Meteo, NaturArea) inviano la posizione dello scatto |
| **Supporto multilingua** | Interfaccia in italiano e inglese; titoli, descrizioni e tag dell'LLM in 6 lingue (IT, EN, FR, DE, ES, PT), anche diverse dalla lingua dell'interfaccia; ricerca tag indipendente |
| **Potente ricerca Semantica /tags/Exif/+vari** | Cerca con linguaggio naturale e/o combo complesse; SigLIP multilingua nativo (nessuna traduzione); traduzione automatica query per tag (lingua contenuti); salva e richiama ricerche preferite in un click |
| **Supporto RAW Nativo** | 19 formati RAW supportati (Canon CR2/CR3, Nikon NEF, Sony ARW, Fuji RAF...) |
| **Ricerca similarità visiva** | Un semplice click per trovare immagini simili, doppioni, etc. |
| **Import da catalogo Lightroom** | Elabora direttamente i file indicizzati in un catalogo `.lrcat` come sorgente di input, senza dover specificare cartelle manualmente |
| **Integrazione con editor fotografici** | Sincronizzazione/export bidirezionale XMP con rating, tag e metadati. Compatibile con **Lightroom** (`.xmp`), **Darktable** (`.EXT.xmp`), **Capture One**, **digiKam**, **ACDSee**, **FastRawViewer** e qualsiasi software che rispetti lo standard XMP. Nessun dato proprietario viene modificato |
| **Plugin LLM** | Backend LLM alternativi: Ollama e LM Studio. Auto-discovery all'avvio, cambio backend senza riavvio |
| **Plugin Dati** | BioNomen (nomi comuni biologici da GBIF), GeoNames (gerarchia geografica), GeoSpecies (BioCLIP contestuale per GPS), NaturArea (aree protette WDPA + habitat ESA), Meteo (contesto meteo storico) |
| **Valutazione Estetica** | Score automatico della qualità artistica (0-10) |
| **Identificazione Specie** | BioCLIP2 riconosce ~450.000 specie con tassonomia completa a 7 livelli |
| **Geotag Offline** | Gerarchia geografica automatica da GPS: paese, regione, città — senza API esterne, dati GeoNames bundled |
| **Statistiche** | Tipologia, Date, Metadati, Attributi, Strumentazione usata, Tempi di posa, Ratings etc. |

<p align="center">
  <img src="assets/Int_gallery.png" alt="OffGallery Screenshot" width="800"/>
</p>

---

## Motori di Analisi

Tutti i componenti core girano localmente, completamente offline:

```
┌──────────────────────────────────────────────────────────────────────┐
│                           OFFGALLERY                                 │
├──────────────────────────────────────────────────────────────────────┤
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────────────────┐ │
│  │  SigLIP  │  │  DINOv2  │  │ BioCLIP2 │  │ LLM Vision (Plugin)  │ │
│  │ Ricerca  │  │Similarità│  │ ~450k    │  │  Ollama · LM Studio  │ │
│  │Semantica │  │  Visiva  │  │ specie   │  │  tag · desc · titolo │ │
│  └──────────┘  └──────────┘  └──────────┘  └──────────────────────┘ │
│  ┌──────────────────────┐  ┌──────────────────────────────────────┐  │
│  │  Aesthetic Predictor │  │  MUSIQ (Technical Quality)           │  │
│  │  Score artistico 0-10│  │  Nitidezza · rumore · qualità ottica │  │
│  └──────────────────────┘  └──────────────────────────────────────┘  │
│  ┌───────────────────────┐  ┌─────────────────────────────────────┐  │
│  │  Argos Translate      │  │  GeoNames (Plugin)                  │  │
│  │  Query SigLIP (ML)    │  │  GPS → Continente/Paese/Regione/    │  │
│  │  + lingua tag offline │  │  Città  (dati GeoNames bundled)     │  │
│  └───────────────────────┘  └─────────────────────────────────────┘  │
├──────────────────────────────────────────────────────────────────────┤
│  Plugin opzionali                                                    │
│  ┌─────────────────┐  ┌────────────────────┐  ┌──────────────────┐  │
│  │   GeoSpecies    │  │    NaturArea        │  │  Meteo           │  │
│  │ BioCLIP locale  │  │ Aree protette WDPA │  │ Condizioni meteo │  │
│  │ per GPS (GBIF)  │  │ + habitat ESA      │  │ storiche al GPS  │  │
│  └─────────────────┘  └────────────────────┘  └──────────────────┘  │
│  ┌─────────────────────────────────────────────────────────────────┐ │
│  │  BioNomen — nomi comuni biologici (GBIF, 6 lingue)              │ │
│  └─────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────┘
```

---

## Funzionalità

OffGallery offre ricerca semantica, analisi immagini con più modelli AI, workflow completo con Lightroom e export XMP. Consulta il **[Manuale Utente completo →](HTML/USER_MANUAL_IT.html)** per la descrizione dettagliata di ogni funzione, tab e opzione.

| Funzione | Descrizione rapida |
|----------|--------------------|
| **Ricerca Semantica** | Linguaggio naturale, traduzione automatica offline, cursore di soglia |
| **Ricerca per Tag** | Fuzzy matching case-insensitive, ricerche salvate |
| **Filtri Avanzati** | Camera, obiettivo, ISO, diaframma, tempo, data, rating, score, colore |
| **Foto spostate o mancanti** | Verifica dell'archivio, percorso riassegnato a tutta la cartella o a tutto il disco senza rielaborare |
| **Analisi AI** | CLIP · DINOv2 · BioCLIP2 · LLM Vision · Score Estetico · Score Tecnico · Geotag |
| **Device per-modello** | Ogni modello AI assegnabile a GPU o CPU individualmente; auto-ottimizzazione con budget VRAM e rilevamento LLM |
| **Workflow Lightroom** | Import `.lrcat` · Import XMP con alberi di parole chiave · Export XMP gerarchico · Copia con struttura |
| **Solo Gen. AI** | Rigenera solo tag/descrizione/titolo LLM su foto già nel DB, salta EXIF ed embedding |
| **Plugin LLM** | Seleziona backend LLM (Ollama o LM Studio) dal tab Configurazione; plugin rilevati automaticamente |
| **Plugin Dati** | BioNomen · GeoNames · GeoSpecies · NaturArea · Meteo — arricchimento contestuale su foto già nel DB, avviabile dalla Gallery o in batch |

---

## Requisiti di Sistema

| Componente | Minimo | Consigliato |
|------------|--------|-------------|
| **RAM** | 8 GB | 16 GB |
| **Disco** | 20 GB liberi (25 con i tag automatici) | 25 GB |
| **GPU** | - | NVIDIA con CUDA |
| **OS** | Windows 10/11, Linux 64-bit o macOS 12+ | Windows 11 / Ubuntu 22.04+ / macOS 13+ |

> **Note**:
> - GPU NVIDIA raccomandata per prestazioni ottimali. Funziona anche su CPU (più lento)
> - **Spazio disco**: l'ambiente Python occupa ~3.5 GB senza GPU, ~7 GB con NVIDIA (PyTorch CUDA + runtime libraries). I modelli AI pesano ~10 GB indipendentemente dalla GPU; Ollama con il modello per i tag automatici ~6 GB
> - Connessione internet richiesta solo al primo avvio per download modelli AI (~10 GB)
> - **Linux**: l'installer grafico funziona su Ubuntu 22.04 e successive, Debian 12, Mint 21, Fedora e Arch; prima di installare controlla le librerie grafiche Qt
> - **macOS**: supportato su Apple Silicon (M1/M2/M3/M4) e Intel (x86_64). Su Apple Silicon PyTorch usa Metal/MPS senza CUDA

### WSL2 (Windows Subsystem for Linux)

OffGallery funziona anche su WSL2 con interfaccia grafica tramite **WSLg** (incluso in Windows 11 e Windows 10 aggiornato).

**Requisiti:**
- WSLg attivo (Windows 11 o Windows 10 aggiornato)
- Installa nella home Linux (es. `~/OffGallery`)

Il wizard installa e configura tutto automaticamente.

---

## Installazione

### 1. Scarica OffGallery

> **Serve solo per i metodi da terminale.** Con `OffGallerySetup` (Windows e Linux) e con il comando unico per macOS passa direttamente al punto 2.

**Opzione A - Download ZIP (consigliato):**
1. Clicca il pulsante verde **"<> Code"** in alto a destra
2. Seleziona **"Download ZIP"**
3. Estrai lo ZIP scegliendo la **cartella padre** dove vuoi che risieda OffGallery

> **Attenzione all'estrazione:** lo ZIP contiene già una cartella `OffGallery-main` al suo interno — quella **è** la root dell'app.
> Se fai "Estrai tutto" in una cartella già chiamata `OffGallery`, ottieni `OffGallery\OffGallery-main\` (doppia cartella inutile).
> **Corretto:** estrai in `C:\Programs\` → si crea `C:\Programs\OffGallery-main\`, che puoi rinominare come vuoi (es. `OffGallery`).
> Con **git clone** il problema non esiste: la cartella creata è già la root.

**Opzione B - Git clone:**
```bash
git clone https://github.com/HEGOM61ita/OffGallery.git
```

### 2. Installa con il Wizard

#### Windows

**[Scarica OffGallerySetup.exe](https://github.com/HEGOM61ita/OffGallery/releases/latest)**, fai doppio click e segui il wizard.
Nessun terminale, nessuna configurazione manuale.

> **Nota SmartScreen**: al primo avvio Windows potrebbe mostrare un avviso di sicurezza. Clicca **"Ulteriori informazioni" → "Esegui comunque"**. L'avviso è dovuto all'assenza di firma digitale EV, non a problemi di sicurezza.

#### Linux

**[Scarica OffGallerySetup](https://github.com/HEGOM61ita/OffGallery/releases/latest/download/OffGallerySetup)**, rendilo eseguibile e avvialo:
```bash
chmod +x OffGallerySetup && ./OffGallerySetup
```
Nessun terminale necessario dopo l'avvio — il wizard installa tutto graficamente.

#### macOS

Apri il **Terminale**, incolla questo comando e premi Invio. Scarica il codice nella tua cartella Inizio (`~/OffGallery-main`) e avvia il wizard:
```bash
cd ~ && { [ -f OffGallery-main/installer/install_offgallery_mac_it.sh ] || { curl -fL https://github.com/HEGOM61ita/OffGallery/archive/refs/heads/main.tar.gz -o offgallery.tgz && tar xzf offgallery.tgz; }; } && bash OffGallery-main/installer/install_offgallery_mac_it.sh
```
Rispondi **s** per partire; a "Vuoi installare Ollama?" rispondi **s** solo se vuoi i tag automatici (serve una scheda grafica da 8 GB, oppure 16 GB di RAM). Non spostare `~/OffGallery-main`: l'app vive lì. Se hai già estratto lo ZIP, dalla sua cartella basta `bash installer/install_offgallery_mac_it.sh`.

> **Apple Silicon (M1/M2/M3/M4)**: PyTorch utilizza automaticamente Metal/MPS per l'accelerazione GPU — nessuna configurazione aggiuntiva necessaria.
>
> **Nota Gatekeeper**: al primo avvio di `OffGallery.app` o `OffGallery.command`, macOS potrebbe mostrare un avviso di sicurezza. Usa **tasto destro → Apri** per confermarlo. L'installer rimuove già l'attributo quarantine automaticamente, quindi l'avviso normalmente non compare.

Il wizard installa automaticamente tutto il necessario: Miniconda, ambiente Python, librerie, ExifTool e opzionalmente Ollama per le descrizioni AI. Al termine crea un collegamento per avviare l'app (su Windows il wizard crea un collegamento sul Desktop, voce nel menu applicazioni su Linux, `OffGallery.app` in `~/Applications` cercabile via Spotlight e Launchpad su macOS).

> **Tempo stimato**: circa 40 minuti, 70 con i tag automatici; dipende dalla connessione. I modelli AI (~10 GB) si scaricano una volta sola: gli avvii successivi sono completamente offline.

### Installazione manuale (alternativa)

**Linux** - usa [`OffGallerySetup`](https://github.com/HEGOM61ita/OffGallery/releases/latest/download/OffGallerySetup) (wizard one-click) oppure installa manualmente:
1. Installa [Miniconda](https://docs.anaconda.com/miniconda/install/) per Linux
2. `conda create -n OffGallery python=3.12 --override-channels -c conda-forge -y`
3. `conda run -n OffGallery pip install -r installer/requirements_offgallery.txt`
4. Installa ExifTool: `sudo apt install libimage-exiftool-perl` (Ubuntu/Debian) o equivalente
5. (Opzionale) Installa [Ollama](https://ollama.com/download) e `ollama pull qwen3-vl:8b-instruct-q4_K_M`

**macOS** - usa il wizard `install_offgallery_mac_it.sh` che copre tutti gli step, oppure installa manualmente:
1. Installa [Miniconda](https://docs.anaconda.com/miniconda/install/) per macOS (scegli la versione arm64 per Apple Silicon, x86_64 per Intel)
2. `conda create -n OffGallery python=3.12 --override-channels -c conda-forge -y`
3. `conda run -n OffGallery pip install -r installer/requirements_offgallery.txt`
4. Installa ExifTool: `brew install exiftool` (richiede [Homebrew](https://brew.sh)). In alternativa scarica il pacchetto da [SourceForge](https://sourceforge.net/projects/exiftool/files/) — il sito exiftool.org al momento non distribuisce i download (vedi la nota in home page)
5. (Opzionale) Installa [Ollama](https://ollama.com/download) e `ollama pull qwen3-vl:8b-instruct-q4_K_M`
6. Avvia: `conda run -n OffGallery python gui_launcher.py`

### Istruzioni Dettagliate

- **Windows**: il wizard `OffGallerySetup.exe` guida l'intera installazione — non è necessaria una guida separata.
- **Linux/macOS**: guida passo-passo completa in **[installer/INSTALL_GUIDE_IT.md](installer/INSTALL_GUIDE_IT.md)**.

---

## Utilizzo

L'interfaccia ha 7 tab: **Elaborazione · Ricerca · Galleria · Statistiche · Esportazione · Configurazione · Log**.

Workflow tipico: importa una cartella o un catalogo `.lrcat` → elabora con AI → cerca con linguaggio naturale → esporta XMP verso Lightroom.

### Avviare OffGallery

| Sistema | Metodo consigliato |
|---------|-------------------|
| **Windows** | Doppio click sul collegamento **OffGallery** creato sul Desktop dal wizard `OffGallerySetup.exe` |
| **macOS** | Apri **OffGallery.app** da `~/Applications` o cerca con Spotlight |
| **Linux** | Usa la voce nel menu applicazioni, oppure `bash installer/offgallery_launcher_linux.sh` dalla cartella dell'app |

> **Manuale Utente completo (IT):** **[HTML/USER_MANUAL_IT.html](HTML/USER_MANUAL_IT.html)**
> — Descrizione dettagliata di ogni tab, opzione, badge, concetti avanzati (BioCLIP, geotag, sync state) e troubleshooting.

---

## Configurazione

Per la documentazione completa delle opzioni di configurazione, consulta **[CONFIGURATION.md](CONFIGURATION.md)**.

---

## Sistema Plugin

OffGallery include un sistema di plugin auto-discovery: i plugin vengono rilevati automaticamente dalla cartella `plugins/` all'avvio, senza configurazione manuale. Tutti i plugin elencati sono inclusi nel pacchetto principale.

I plugin si dividono in due categorie:

### Plugin LLM — generazione testo

Abilitano la generazione automatica di tag, descrizioni e titoli tramite modelli LLM Vision locali. **La generazione LLM è opzionale**: senza un plugin LLM attivo, OffGallery funziona normalmente per tutte le altre funzioni (CLIP, DINOv2, BioCLIP, score, ricerca, geo, EXIF).

| Plugin | Backend | Endpoint default | Note |
|--------|---------|------------------|------|
| **Ollama** | Ollama locale | `http://localhost:11434` | Ottimizzato per qwen3-VL, llava, gemma3. Supporto `think=false`, diagnostica timing, warmup/unload VRAM |
| **LM Studio** | LM Studio server | `http://localhost:1234` | API OpenAI-compatible. Supporto AMD/DirectML, unload via CLI `lms`. Consigliato: qwen3-VL. Plugin sviluppato da Riccardo Merlotti |

Il backend attivo si seleziona dal tab **Configurazione → Connessione LLM**. Il cambio non richiede riavvio; i dati già generati nel database restano invariati.

> **Come installarli**: i plugin sono gratuiti. Su **Windows/Linux** usa l'installer grafico, sezione «Plugin». Su **macOS** sono già inclusi nella cartella scaricata con il comando di installazione; lo zip dalla [pagina plugin](https://offgallery.app/features.html#plugin) serve solo per aggiornarne uno a mano (estrai la cartella in `plugins/`).

### Plugin Dati — arricchimento contestuale

Arricchiscono le foto già nel database con informazioni aggiuntive derivate dai metadati (GPS, data, tassonomia BioCLIP). Si avviano dalla Gallery (menu contestuale sulla foto) o in batch dal tab Elaborazione.

| Plugin | Funzione | Richiede | Output |
|--------|----------|----------|--------|
| **GeoNames** | Gerarchia geografica completa da GPS | GPS nella foto | Continente → Paese → Regione → Città; filtro Luogo con autocompletamento |
| **GeoSpecies** | Restringe BioCLIP alle sole specie attese nella posizione GPS (da GBIF/eBird) | GPS + BioCLIP | Classificazione biologica più precisa in contesti geografici specifici |
| **NaturArea** | Area protetta (database WDPA) e tipo di habitat (ESA WorldCover) | GPS | Campo `area_protetta`, campo `habitat` (bosco, macchia, acqua, urbano, ecc.) |
| **Meteo** | Condizioni meteo storiche al momento dello scatto | GPS + data/ora + connessione internet | Temperatura, umidità, vento, precipitazioni, condizione (sereno/nuvoloso/pioggia…) |
| **BioNomen** | Nomi comuni biologici in 6 lingue (GBIF) | BioCLIP | Nomi comuni aggiunti accanto al nome scientifico nel tooltip e nei tag |

> **Come installarli**: i plugin sono gratuiti. Su **Windows/Linux** usa l'installer grafico, sezione «Plugin». Su **macOS** sono già inclusi nella cartella scaricata con il comando di installazione; lo zip dalla [pagina plugin](https://offgallery.app/features.html#plugin) serve solo per aggiornarne uno a mano (estrai la cartella in `plugins/`). Gli zip contengono solo il codice: i dati (mappe WDPA/ESA, database specie) vengono scaricati a runtime dal pannello di configurazione di ogni plugin.

## Architettura

```
offgallery/
├── gui/                      # Moduli interfaccia PyQt6
│   ├── processing_tab.py     # Orchestrazione elaborazione + sorgente catalogo
│   ├── search_tab.py         # Ricerca semantica + filtri
│   ├── gallery_tab.py        # Visualizzazione risultati
│   ├── export_tab.py         # Export XMP/CSV + copia con struttura
│   └── ...
├── embedding_generator.py    # Generazione embedding multi-modello
├── retrieval.py              # Motore di ricerca
├── db_manager_new.py         # Gestione database SQLite
├── raw_processor.py          # Estrazione RAW ottimizzata
├── xmp_manager_extended.py   # Lettura/scrittura XMP
├── geo_enricher.py           # Geolocalizzazione offline GPS → GeOFF
├── catalog_readers/          # Lettori cataloghi esterni
│   └── lightroom_reader.py   # Legge .lrcat (SQLite) → lista file
├── plugins/                  # Plugin (auto-discovery all'avvio)
│   ├── base.py               # Interfaccia pubblica LLMVisionPlugin
│   ├── loader.py             # Auto-detection backend
│   ├── llm_ollama/           # Plugin LLM: Ollama
│   ├── llm_lmstudio/         # Plugin LLM: LM Studio
│   ├── geonames/             # Gerarchia geografica offline
│   ├── geospecies/           # BioCLIP contestuale per GPS
│   ├── naturarea/            # Aree protette WDPA + habitat ESA
│   ├── weather_context/      # Meteo storico (richiede internet)
│   └── bionomen/             # Nomi comuni biologici GBIF
├── utils/                    # Utility cross-platform
│   ├── paths.py              # Path resolver (script/EXE/WSL)
│   └── copy_helpers.py       # Copia con struttura multi-disco
├── aesthetic/                # Modelli valutazione estetica
├── device_allocator.py       # Rilevamento hardware e allocazione device per-modello
├── exiftool_files/           # ExifTool per metadati EXIF
├── database/                 # Database SQLite
├── INPUT/                    # Cartella import immagini
└── config_new.yaml           # Configurazione
```

---

## Formati Supportati

### Immagini Standard
`JPG` `JPEG` `PNG` `TIFF` `TIF` `WEBP` `BMP` `HEIC`

### Formati RAW
| Produttore | Formati |
|------------|---------|
| **Canon** | CR2, CR3, CRW |
| **Nikon** | NEF, NRW |
| **Sony** | ARW, SRF, SR2 |
| **Fujifilm** | RAF |
| **Panasonic** | RW2 |
| **Olympus/OM** | ORF |
| **Pentax** | PEF, DNG |
| **Leica** | DNG, RWL |
| **Adobe** | DNG |
| **Altri** | 3FR, IIQ, X3F |

---

## Privacy e Sicurezza

OffGallery è progettato con la privacy come principio fondamentale:

- **Zero telemetria**: Nessun dato viene raccolto o inviato
- **Offline dopo primo avvio**: Al primo avvio i modelli AI vengono scaricati dal repository HuggingFace congelato. Dopo il download, l'app funziona completamente offline
- **Repository congelato**: I modelli sono hostati su un repository controllato (`HEGOM/OffGallery-models`) per garantire stabilità e compatibilità delle versioni
- **Storage locale**: Database SQLite + embedding in formato binario
- **Nessuna API key**: Non servono account o abbonamenti

---

## Roadmap

Questo progetto è in sviluppo attivo. Tutte le funzionalità e migliorie sono aggiunte gradualmente senza una roadmap pubblica.

**Da studiare per il futuro** (senza data): riconoscimento dei volti.

---

## Contributi e Feedback

Questo progetto segue un modello di sviluppo centralizzato.
Attualmente, non sono accettati contributi di codice esterno (pull requests).

Segnalazioni di bug, idee e suggerimenti per nuove funzionalità sono benvenuti nelle [**Discussions**](https://github.com/HEGOM61ita/OffGallery/discussions) del progetto. In particolare, sono apprezzati feedback sulle prestazioni con la descrizione dell'hardware utilizzato (GPU, RAM, modello Ollama) per migliorare l'ottimizzazione su diverse configurazioni.

---

## Support Policy

Questo progetto è fornito "as-is".
Non ho la possibilità di provvedere per un supporto individuale, risoluzione di problemi o assistenza nell'installazione.
Si prega di far riferimento alla documentazione.
Segnalazioni che descrivono chiaramente errori riproducibili saranno esaminate appena possibile.

---

## Licenza e Note Legali

Distribuito sotto licenza **AGPL-3.0**. Vedi `LICENSE` per maggiori informazioni.

### Plugin Interface Exception

I file `plugins/base.py` e `plugins/loader.py` sono distribuiti con un'eccezione esplicita
che permette di sviluppare plugin con licenze diverse dall'AGPLv3 (inclusi plugin proprietari),
purché comunichino con OffGallery esclusivamente tramite l'interfaccia `LLMVisionPlugin`.

Vedi **[plugins/PLUGIN_LICENSE_EXCEPTION.md](plugins/PLUGIN_LICENSE_EXCEPTION.md)** per i dettagli e le condizioni.

- **[TRADEMARK.md](TRADEMARK.md)** - Informazioni sui marchi registrati
- **[THIRD_PARTY.md](THIRD_PARTY.md)** - Licenze e attribuzioni software di terze parti

---

## Ringraziamenti e Crediti

> Pagina completa con licenze e descrizioni: **[offgallery.app/credits.html](https://offgallery.app/credits.html)**

**Modelli AI**
- [Google SigLIP (so400m-patch14-384)](https://huggingface.co/google/siglip-so400m-patch14-384) — Ricerca semantica multilingua · Apache 2.0
- [Meta DINOv2](https://github.com/facebookresearch/dinov2) — Embedding visivi · Apache 2.0
- [BioCLIP v2](https://github.com/Imageomics/bioclip) — Classificazione flora/fauna · MIT
- [Aesthetic Predictor V2.5](https://github.com/christophschuhmann/improved-aesthetic-predictor) — Punteggio estetico · Apache 2.0
- [MUSIQ (Google Research)](https://github.com/google-research/google-research/tree/master/musiq) — Qualità tecnica · Apache 2.0
- [Ollama](https://ollama.com) + [Qwen-VL](https://github.com/QwenLM/Qwen-VL) — LLM locali · MIT / Apache 2.0

**Librerie Python**
- [PyTorch](https://pytorch.org/) — Framework deep learning · BSD-3-Clause
- [Hugging Face Transformers](https://huggingface.co/docs/transformers) — Caricamento modelli · Apache 2.0
- [OpenCLIP](https://github.com/mlfoundations/open_clip) — Base BioCLIP · MIT
- [PyQt6](https://www.riverbankcomputing.com/software/pyqt/) — Interfaccia grafica · GPL v3
- [rawpy](https://github.com/letmaik/rawpy) + [LibRaw](https://www.libraw.org/) — Decodifica RAW · MIT / LGPL v2.1
- [Pillow](https://python-pillow.org/) — Elaborazione immagini · HPND

**Metadati e dati geografici**
- [ExifTool](https://exiftool.org/) (Phil Harvey) — EXIF/IPTC/XMP · Perl Artistic License
- [reverse_geocoder](https://github.com/thampiman/reverse-geocoder) + [GeoNames](https://www.geonames.org/) — Geocodifica offline · MIT / CC BY 4.0
- [Argos Translate](https://github.com/argosopentech/argos-translate) — Traduzione offline · MIT
- [SQLite](https://sqlite.org/) — Database locale · Public Domain

**Assistenti AI usati nello sviluppo**
- [Claude / Claude Code](https://claude.ai/) (Anthropic) · [ChatGPT](https://chatgpt.com/) (OpenAI) · [Gemini](https://gemini.google.com/) (Google) · [Perplexity AI](https://www.perplexity.ai/) · [LM Studio](https://lmstudio.ai/)

Il testo completo di ogni licenza è disponibile nel file [`THIRD_PARTY.md`](THIRD_PARTY.md) e nei rispettivi repository ufficiali.

---

<p align="center">
  <strong>Fatto con passione per i fotografi che tengono alla loro privacy</strong>
</p>

<p align="center">
  <a href="#offgallery">Torna su</a> &nbsp;|&nbsp; <a href="#english">🇬🇧 English version below</a>
</p>

---

<a id="english"></a>

<p align="center">
  <img src="assets/logo3.jpg" alt="OffGallery Logo" width="200"/>
</p>

<h1 align="center">OffGallery</h1>

<p align="center">
  <strong>Intelligent AI photo cataloging for photographers who care about their privacy</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12.9-blue?logo=python" alt="Python"/>
  <img src="https://img.shields.io/badge/PyTorch-2.7.1-red?logo=pytorch" alt="PyTorch"/>
  <img src="https://img.shields.io/badge/CUDA-11.8-green?logo=nvidia" alt="CUDA"/>
  <img src="https://img.shields.io/badge/License-AGPLV3-yellow" alt="License"/>
  <img src="https://img.shields.io/badge/100%25-Offline-brightgreen" alt="Offline"/>
  <img src="https://img.shields.io/badge/Windows-10%2F11-blue?logo=windows" alt="Windows"/>
  <img src="https://img.shields.io/badge/Linux-Ubuntu%20|%20Fedora%20|%20Arch-orange?logo=linux" alt="Linux"/>
  <img src="https://img.shields.io/badge/macOS-12%2B-lightgrey?logo=apple" alt="macOS"/>
</p>

<p align="center">
  <em>Semantic and aesthetic analysis of your photos with local AI. Zero cloud. Zero compromises.</em>
</p>

---

> [!NOTE]
> **🌍 Full Multilingual Support**
>
> OffGallery supports 6 languages (**IT, EN, FR, DE, ES, PT**) independently at every level:
>
> - **GUI language**: select your language in Configuration → Interface Language
> - **LLM output language** (tags, descriptions, titles): choose independently from the GUI language. Tags are generated and stored in the configured language
> - **SigLIP semantic search**: multilingual native (Google SigLIP so400m) — query is passed directly without translation, in any language
> - **Tag/keyword search**: query is automatically translated to the tag language (same as `llm_output_language`) before matching, ensuring correct results even with tags in French, German, etc.
>
> All translations use **Argostranslate** — completely offline. Translation packages are downloaded on first use; the Log panel notifies you of their status.

---

## What is OffGallery?

A photographer's tool to catalog thousands of RAW images without sending them to any cloud service. Search your photos with natural language ("sunset over mountains") while keeping everything on your own machine.

See it in [five short videos](https://offgallery.app/en/videos/).

### Key Features

| Feature | Description |
|---------|-------------|
| **One-click installer (Windows & Linux)** | [`OffGallerySetup.exe`](https://github.com/HEGOM61ita/OffGallery/releases/latest/download/OffGallerySetup.exe) (Windows) and [`OffGallerySetup`](https://github.com/HEGOM61ita/OffGallery/releases/latest/download/OffGallerySetup) (Linux) install everything automatically: Miniconda, Python, libraries, AI models (~10 GB) and, if chosen, Ollama. No terminal needed. macOS: one command pasted in Terminal starts the guided script |
| **Photos stay local** | Your photos never leave the computer: all AI models run locally and, after installation, search works without internet. Only some optional plugins (Weather, NaturArea) send the shot's position |
| **Multilingual** | Interface in English and Italian; LLM titles, descriptions and tags in 6 languages (IT, EN, FR, DE, ES, PT), even different from the interface language; independent tag search |
| **Powerful Search** | Natural language semantic search + tag/EXIF/score filters; SigLIP multilingual native (no translation needed); automatic query translation for tag matching (content language); save and recall favorite searches in one click |
| **Native RAW Support** | 19 RAW formats (Canon CR2/CR3, Nikon NEF, Sony ARW, Fuji RAF…) |
| **Visual Similarity** | One click to find similar images or near-duplicates |
| **Lightroom Catalog Import** | Process files directly from a `.lrcat` catalog — read-only, no catalog modification |
| **Integration with photo editors** | Bidirectional XMP sync: ratings, tags, metadata. Compatible with **Lightroom** (`.xmp`), **Darktable** (`.EXT.xmp`), **Capture One**, **digiKam**, **ACDSee**, **FastRawViewer** and any XMP-standard compliant software. No proprietary data is modified |
| **LLM Plugins** | Alternative LLM backends: Ollama and LM Studio. Auto-discovery at startup, switch backends without restart |
| **Data Plugins** | BioNomen (biological common names from GBIF), GeoNames (geographic hierarchy), GeoSpecies (GPS-contextual BioCLIP), NaturArea (WDPA protected areas + ESA habitat), Weather (historical weather context) |
| **Aesthetic Scoring** | Automatic artistic quality score (0–10) |
| **Species Identification** | BioCLIP2 recognizes ~450,000 species with full 7-level taxonomy |
| **Offline Geotagging** | Automatic geographic hierarchy from GPS: continent, country, region, city — no external API, bundled GeoNames data |
| **Statistics** | Camera, dates, metadata, gear, exposure, ratings and more |

---

## AI Engines

All core components run locally, completely offline:

```
┌──────────────────────────────────────────────────────────────────────┐
│                           OFFGALLERY                                 │
├──────────────────────────────────────────────────────────────────────┤
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────────────────┐ │
│  │  SigLIP  │  │  DINOv2  │  │ BioCLIP2 │  │ LLM Vision (Plugin)  │ │
│  │ Semantic │  │  Visual  │  │  ~450k   │  │  Ollama · LM Studio  │ │
│  │  Search  │  │Similarity│  │  species │  │  tags · desc · title │ │
│  └──────────┘  └──────────┘  └──────────┘  └──────────────────────┘ │
│  ┌──────────────────────┐  ┌──────────────────────────────────────┐  │
│  │  Aesthetic Predictor │  │  MUSIQ (Technical Quality)           │  │
│  │  Artistic score 0-10 │  │  Sharpness · noise · optical quality │  │
│  └──────────────────────┘  └──────────────────────────────────────┘  │
│  ┌───────────────────────┐  ┌─────────────────────────────────────┐  │
│  │  Argos Translate      │  │  GeoNames (Plugin)                  │  │
│  │  SigLIP query (ML)    │  │  GPS → Continent/Country/Region/    │  │
│  │  + tag lang. offline  │  │  City  (bundled GeoNames data)      │  │
│  └───────────────────────┘  └─────────────────────────────────────┘  │
├──────────────────────────────────────────────────────────────────────┤
│  Optional plugins                                                    │
│  ┌─────────────────┐  ┌────────────────────┐  ┌──────────────────┐  │
│  │   GeoSpecies    │  │    NaturArea        │  │  Weather         │  │
│  │ GPS-contextual  │  │ WDPA protected areas│  │ Historical meteo │  │
│  │  BioCLIP (GBIF) │  │ + ESA habitat       │  │ at shoot GPS/time│  │
│  └─────────────────┘  └────────────────────┘  └──────────────────┘  │
│  ┌─────────────────────────────────────────────────────────────────┐ │
│  │  BioNomen — common biological names (GBIF, 6 languages)         │ │
│  └─────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────┘
```

---

## Features

OffGallery provides semantic search, multi-model AI image analysis, full Lightroom workflow and XMP export. See the **[Full User Manual →](HTML/USER_MANUAL_EN.html)** for a detailed description of every feature, tab and option.

| Feature | Quick description |
|---------|-------------------|
| **Semantic Search** | Natural language, automatic offline translation, threshold slider |
| **Tag Search** | Case-insensitive fuzzy matching, saved searches |
| **Advanced Filters** | Camera, lens, ISO, aperture, shutter, date, rating, score, colour |
| **Moved or missing photos** | Archive check, path reassigned for a whole folder or drive with nothing to reprocess |
| **AI Analysis** | CLIP · DINOv2 · BioCLIP2 · LLM Vision · Aesthetic Score · Technical Score · Geotag |
| **Per-model device** | Each AI model individually assignable to GPU or CPU; auto-optimization with VRAM budget and LLM detection |
| **Lightroom Workflow** | `.lrcat` import · XMP import with keyword trees · Hierarchical XMP export · Structured copy |
| **AI Gen. Only** | Regenerate tags/description/title (LLM) on existing DB photos, skip EXIF and embeddings |
| **LLM Plugins** | Select LLM backend (Ollama or LM Studio) from the Configuration tab; plugins auto-detected |
| **Data Plugins** | BioNomen · GeoNames · GeoSpecies · NaturArea · Weather — contextual enrichment on existing DB photos, from Gallery or batch |

---

## System Requirements

| Component | Minimum | Recommended |
|-----------|---------|-------------|
| **RAM** | 8 GB | 16 GB |
| **Disk** | 20 GB free (25 with automatic tags) | 25 GB |
| **GPU** | — | NVIDIA with CUDA |
| **OS** | Windows 10/11, Linux 64-bit or macOS 12+ | Windows 11 / Ubuntu 22.04+ / macOS 13+ |

> **Notes**:
> - NVIDIA GPU recommended for best performance. CPU-only works but is slower
> - **Disk space**: Python environment ~3.5 GB without GPU, ~7 GB with NVIDIA (PyTorch CUDA + runtime). AI models ~10 GB regardless of GPU; Ollama with the automatic-tags model ~6 GB
> - Internet required only on first launch to download AI models (~10 GB); fully offline afterwards
> - **Linux**: the graphical installer works on Ubuntu 22.04 and later, Debian 12, Mint 21, Fedora and Arch; it checks the Qt graphics libraries before installing
> - **macOS**: Apple Silicon (M1/M2/M3/M4) and Intel supported. PyTorch uses Metal/MPS on Apple Silicon — no CUDA needed

---

## Installation

### 1. Download OffGallery

> **Only needed for the terminal methods.** With `OffGallerySetup` (Windows and Linux) and with the one-line macOS command, go straight to step 2.

**Option A — Download ZIP (recommended):**
1. Click the green **"<> Code"** button at the top right
2. Select **"Download ZIP"**
3. Extract to the **parent folder** where you want OffGallery to live

> **Extraction note:** the ZIP already contains an `OffGallery-main` folder — that folder **is** the app root.
> Extract to e.g. `C:\Programs\` → you get `C:\Programs\OffGallery-main\`, which you can rename freely.

**Option B — Git clone:**
```bash
git clone https://github.com/HEGOM61ita/OffGallery.git
```

### 2. Install with the Wizard

#### Windows

**[Download OffGallerySetup.exe](https://github.com/HEGOM61ita/OffGallery/releases/latest)**, double-click it and follow the wizard.
No terminal, no manual configuration needed.

> **SmartScreen note**: on first launch Windows may show a security warning. Click **"More info" → "Run anyway"**. The warning is due to the absence of an EV code signing certificate, not a security issue.

#### Linux

**[Download OffGallerySetup](https://github.com/HEGOM61ita/OffGallery/releases/latest/download/OffGallerySetup)**, make it executable and run it:
```bash
chmod +x OffGallerySetup && ./OffGallerySetup
```
No terminal needed after launch — the wizard installs everything graphically.

#### macOS

Open **Terminal**, paste this command and press Return. It downloads the code into your home folder (`~/OffGallery-main`) and starts the wizard:
```bash
cd ~ && { [ -f OffGallery-main/installer/install_offgallery_mac_en.sh ] || { curl -fL https://github.com/HEGOM61ita/OffGallery/archive/refs/heads/main.tar.gz -o offgallery.tgz && tar xzf offgallery.tgz; }; } && bash OffGallery-main/installer/install_offgallery_mac_en.sh
```
Answer **y** to start; to "Install Ollama?" answer **y** only if you want automatic tags (an 8 GB graphics card, or 16 GB of RAM needed). Don't move `~/OffGallery-main`: the app lives there. If you already extracted the ZIP, run `bash installer/install_offgallery_mac_en.sh` from its folder.

> **Apple Silicon (M1/M2/M3/M4)**: PyTorch automatically uses Metal/MPS for GPU acceleration — no extra configuration needed.

The wizard installs everything automatically: Miniconda, Python environment, libraries, ExifTool and optionally Ollama for AI descriptions. On completion it creates a launcher shortcut (Desktop shortcut on Windows, application menu entry on Linux, `OffGallery.app` in `~/Applications` on macOS).

> **Estimated time**: about 40 minutes, 70 with automatic tags, depending on your connection. The AI models (~10 GB) download once: all later launches are fully offline.

### Manual installation

**Linux** — use [`OffGallerySetup`](https://github.com/HEGOM61ita/OffGallery/releases/latest/download/OffGallerySetup) (one-click wizard) or install manually:
1. Install [Miniconda](https://docs.anaconda.com/miniconda/install/) for Linux
2. `conda create -n OffGallery python=3.12 --override-channels -c conda-forge -y`
3. `conda run -n OffGallery pip install -r installer/requirements_offgallery.txt`
4. Install ExifTool: `sudo apt install libimage-exiftool-perl` (Ubuntu/Debian) or equivalent
5. (Optional) Install [Ollama](https://ollama.com/download) and `ollama pull qwen3-vl:8b-instruct-q4_K_M`

**macOS:**
1. Install [Miniconda](https://docs.anaconda.com/miniconda/install/) for macOS (arm64 for Apple Silicon, x86_64 for Intel)
2. `conda create -n OffGallery python=3.12 --override-channels -c conda-forge -y`
3. `conda run -n OffGallery pip install -r installer/requirements_offgallery.txt`
4. Install ExifTool: `brew install exiftool` (or download the package from [SourceForge](https://sourceforge.net/projects/exiftool/files/) — exiftool.org currently does not serve downloads)
5. (Optional) Install [Ollama](https://ollama.com/download) and `ollama pull qwen3-vl:8b-instruct-q4_K_M`

- **Windows**: the `OffGallerySetup.exe` wizard handles the entire installation — no separate guide needed.
- **Linux/macOS**: full step-by-step guide in **[installer/INSTALL_GUIDE_EN.md](installer/INSTALL_GUIDE_EN.md)**.

---

## Latest News

| Date | What | Notes |
|------|------|-------|
| 31 Dec 2026 | **Statistics and Auto-optimize fixed (v1.0.68)** | Statistics: countries and cities no longer show zero, the shooting hour is no longer shifted by the time zone, shutter speeds fall in the right range, the scope counts only the folders you choose, and years, months, hours and ratings are in natural order. Settings: the memory used by the tagging model was underestimated (4.5-5.3 GB instead of about 7 for `qwen3-vl:8b`), so "Auto-optimize" could overfill an 8 GB card. The installer shows the updated requirements for tags: an 8 GB card or 16 GB of RAM. |
| 30 Dec 2026 | **Moved photos, new drive, deleted photos (v1.0.67)** | If you rename a folder, move it or change drive, "Reassign…" (right-click in Gallery on a NO FILE, NO PATH or NO DISK photo) updates the path of all the missing photos of that folder or drive, with nothing to reprocess. In Search, "Check archive…" finds the photos that are no longer on disk, grouped by cause, and shows them in Gallery. Processing no longer changes the path of photos already in the archive when it finds them in another folder, in any of the three modes: it tells you, and you decide. [How to do it](https://offgallery.app/USER_MANUAL_EN.html#gall-reassign). |
| 29 Dec 2026 | **Reliable aesthetic score, duplicate entries, Search (v1.0.66)** | The aesthetic score now uses LAION's trained weights: the same photo always gets the same score. Before, the score changed every time the program started, so the ones already in your archive need to be recalculated. The "Composite score" order now really weighs aesthetics (70%) and technique (30%). Reprocessing a JPEG that changed after import no longer creates a second entry in the archive. With several models active, some photos could end up without embeddings: fixed. In Search, "Reset" also clears place, coordinates and folders, and saved searches remember the chosen folders. |
| 28 Dec 2026 | **AI tags, species and place readable by any program (v1.0.65)** | AI tags, species and place are written the way Lightroom and darktable do (MWG guidelines): whole branch in `lr:hierarchicalSubject` and every level in `dc:subject` too. Before, Lightroom's "Read Metadata from File" dropped them. When the file comes back into OffGallery they do not become user tags. In JPEG/TIFF files that already have an IPTC block, IPTC keywords, title and description are updated together with XMP. Fixed Gallery sync, which failed on multi-line descriptions. An option in the Export tab keeps them in the tree only. |
| 27 Dec 2026 | **Keyword trees and other apps' data (v1.0.64)** | Keyword trees from Lightroom, darktable and digiKam (e.g. `Places\|Italy\|Verona`) are imported whole, shown as Places › Italy › Verona, found by searching any level and written back to the file as a tree; a branch deleted in OffGallery does not come back. Before, processing split them into loose words and "Export DB → XMP" removed them from the file. When it writes an XMP, OffGallery changes only its six fields: darktable history and unknown namespaces are no longer lost. |
| 26 Dec 2026 | **Installer and app touch-ups (v1.0.63)** | In the Processing tab the plugin descriptions follow the interface language. The installer asks for at least 20 GB free (25 with automatic tags), as the documentation says. On Linux the application menu entries have their description in the chosen language. The instructions file in the `plugins/` folder has been rewritten (Italian and English) with the correct steps. |
| 26 Dec 2026 | **Installer and Manager in English (v1.0.62)** | The first screen of `OffGallerySetup` (Windows and Linux) asks for the language: Italian or English. The installer and OffGallery Manager follow the choice, which you can change with the 🌐 button; choosing English also makes OffGallery start in English (interface, AI texts and searches). On Mac the English script does the same. |
| 26 Dec 2026 | **Plugins in English, automatic tags on Mac, documentation (v1.0.61)** | With the English interface the plugin windows (BioNomen, GeoNames, GeoSpecies, NaturArea, Weather) and their descriptions are in English too; the last labels left in English in the Italian Search and Statistics tabs are now translated. On Mac the installer downloads the same tag model the app uses (`qwen3-vl:8b-instruct-q4_K_M`): before, automatic tags did not start until you changed the model by hand. NaturArea settings no longer ask for WDPA files (protected areas come from the online service). On Mac the plugins are already included in the downloaded code. New website with a video guide and a blog in Italian and English. **Plugins**: on Windows and Linux reinstall them from the Manager's «Plugins» section to get the translated windows. |
| 25 Dec 2026 | **Linux installer for Ubuntu 22.04, Debian 12 and Mint 21 (v1.0.60)** | The v1.0.59 Linux installer required a recent glibc and did not start on these systems: it is now built on Ubuntu 22.04 and also works on later distributions. Before installing it checks the system Qt graphics libraries and, if some are missing, shows the command to install them. |
| 25 Dec 2026 | **Same-name photos, tags from XMP files, English interface (v1.0.59)** | Two photos with the same file name in different folders no longer swap tags, title and description during AI processing (one used to get the other's data while the second stayed empty). Tags stored in separate XMP sidecars next to JPG/TIFF/PNG files (digiKam, ACDSee, Windows Photos) are now imported and found by search; IPTC and XMP keywords are merged. "Reprocess all" no longer deletes tags added in OffGallery. XMP export: no more duplicated keywords on every re-export, "Overwrite AI tags" now really works, and same-name photos exported to a single folder no longer get mixed up (with "Keep folder structure" they go into subfolders). English interface: Statistics, many dialogs and plugin labels are now translated. |
| 3 Sep 2026 | **Fixes and stability (v1.0.43 → v1.0.50)** | Search: fixed an interface flicker on large libraries and a case where rotated photos showed upright again in results. Gallery: multi-select with Shift+click, more reliable deletion. Processing: fixed descriptions on RAW files shot in black & white. Installer/Manager: buttons no longer clipped at any resolution, custom install folder is now remembered between launches. |
| 11 Jul 2026 | **Plugins free for everyone** | All plugins (BioNomen, GeoNames, GeoSpecies, NaturArea, Weather, Ollama, LM Studio, Prompt Context) are now freely downloadable, no email request needed anymore. **Windows and Linux**: install them from the graphical installer, «Plugins» section. **macOS**: download the zip from the [plugins page](https://offgallery.app/features.html#plugin) and extract into `plugins/`. Zips contain only code; data (maps, species databases) is downloaded at runtime. Includes a BioNomen fix: common names now always match the configured output language. |
| 20 May 2026 | **Semantic search upgraded to SigLIP (Google)** | Replaces CLIP with `google/siglip-so400m-patch14-384`: natively multilingual (search in any language directly, no translation needed), trained on 10B image-text pairs, more accurate on natural language queries. 1152-float embeddings. |
| 20 May 2026 | **Blazing-fast, interruptible semantic search** | Fully non-blocking: UI stays responsive during search across 22,000+ images. Working Stop button. Optimised two-pass fetch: embeddings loaded separately from metadata, metadata fetched only for results above threshold. |
| 8 May 2026 | **Guided installer for Windows — [`OffGallerySetup.exe`](https://github.com/HEGOM61ita/OffGallery/releases/latest/download/OffGallerySetup.exe)** | 5-step wizard: detects your GPU (NVIDIA/AMD/CPU), installs Miniconda, Python, libraries, AI models (~8 GB) and optionally Ollama. No terminal, no manual configuration. Creates a Desktop shortcut. |
| 8 May 2026 | **Guided installer for Linux — [`OffGallerySetup`](https://github.com/HEGOM61ita/OffGallery/releases/latest/download/OffGallerySetup)** | Native graphical wizard for Linux (Ubuntu, Fedora, Arch and compatible distros). `chmod +x OffGallerySetup && ./OffGallerySetup` — installs everything and creates an application menu entry. No terminal needed. |

Full history in [**Discussions**](https://github.com/HEGOM61ita/OffGallery/discussions).

---

## Usage

The interface has 7 tabs: **Processing · Search · Gallery · Statistics · Export · Configuration · Log**.

Typical workflow: import a folder or `.lrcat` catalog → process with AI → search with natural language → export XMP to Lightroom.

### Launching OffGallery

| OS | Recommended method |
|----|-------------------|
| **Windows** | Double-click the **OffGallery** shortcut created on the Desktop by the `OffGallerySetup.exe` wizard |
| **macOS** | Open **OffGallery.app** from `~/Applications` or search via Spotlight |
| **Linux** | Use the application menu entry, or run `bash installer/offgallery_launcher_linux_en.sh` from the app folder |

> **Full User Manual (EN):** **[HTML/USER_MANUAL_EN.html](HTML/USER_MANUAL_EN.html)**
> — Detailed description of every tab, option, badge, advanced concepts (BioCLIP, geotagging, sync state) and troubleshooting.

---

## Plugin System

OffGallery includes an auto-discovery plugin system: plugins are detected automatically from the `plugins/` folder at startup, with no manual configuration. All plugins listed below are included in the main package.

Plugins fall into two categories:

### LLM Plugins — text generation

Enable automatic generation of tags, descriptions and titles via local LLM Vision models. **LLM generation is optional**: without an active LLM plugin, OffGallery works normally for all other features (CLIP, DINOv2, BioCLIP, scores, search, geo, EXIF).

| Plugin | Backend | Default endpoint | Notes |
|--------|---------|-----------------|-------|
| **Ollama** | Local Ollama | `http://localhost:11434` | Optimized for qwen3-VL, llava, gemma3. `think=false` support, timing diagnostics, VRAM warmup/unload |
| **LM Studio** | LM Studio server | `http://localhost:1234` | OpenAI-compatible API. AMD/DirectML support, `lms` CLI unload. Recommended: qwen3-VL. Plugin developed by Riccardo Merlotti |

The active backend is selected from **Configuration → LLM Connection**. Switching does not require a restart; existing database data is not affected.

> **How to install them**: the plugins are free. On **Windows/Linux** use the graphical installer, «Plugins» section. On **macOS** they are already included in the folder downloaded by the install command; the zip from the [plugins page](https://offgallery.app/features.html#plugin) is only needed to update one by hand (extract the folder into `plugins/`).

### Data Plugins — contextual enrichment

Enrich photos already in the database with additional information derived from metadata (GPS, date/time, BioCLIP taxonomy). Run from the Gallery (context menu on a photo) or in batch from the Processing tab.

| Plugin | Function | Requires | Output |
|--------|----------|----------|--------|
| **GeoNames** | Full geographic hierarchy from GPS | GPS in photo | Continent → Country → Region → City; Location filter with autocomplete |
| **GeoSpecies** | Restricts BioCLIP to species expected at the GPS location (GBIF/eBird data) | GPS + BioCLIP | More precise biological classification in geographically specific contexts |
| **NaturArea** | Protected area (WDPA database) and habitat type (ESA WorldCover) | GPS | `protected_area` field, `habitat` field (forest, shrubland, water, urban, etc.) |
| **Weather** | Historical weather conditions at time of capture | GPS + date/time + internet | Temperature, humidity, wind, precipitation, condition (clear/cloudy/rain…) |
| **BioNomen** | Common biological names in 6 languages (GBIF) | BioCLIP | Common names added alongside scientific name in tooltip and tags |

> **How to install them**: the plugins are free. On **Windows/Linux** use the graphical installer, «Plugins» section. On **macOS** they are already included in the folder downloaded by the install command; the zip from the [plugins page](https://offgallery.app/features.html#plugin) is only needed to update one by hand (extract the folder into `plugins/`). The zips contain only the code: data (WDPA/ESA maps, species databases) is downloaded at runtime from each plugin's configuration panel.

## Supported Formats

**Standard:** `JPG` `JPEG` `PNG` `TIFF` `TIF` `WEBP` `BMP` `HEIC`

**RAW:**

| Manufacturer | Formats |
|-------------|---------|
| **Canon** | CR2, CR3, CRW |
| **Nikon** | NEF, NRW |
| **Sony** | ARW, SRF, SR2 |
| **Fujifilm** | RAF |
| **Panasonic** | RW2 |
| **Olympus/OM** | ORF |
| **Pentax** | PEF, DNG |
| **Leica** | DNG, RWL |
| **Adobe** | DNG |
| **Others** | 3FR, IIQ, X3F |

---

## Privacy & Security

OffGallery is built with privacy as a core principle:

- **Zero telemetry**: No data is collected or transmitted
- **Offline after first launch**: AI models are downloaded from a frozen HuggingFace repository on first launch. After that the app runs completely offline
- **Frozen repository**: Models are hosted on a controlled repository (`HEGOM/OffGallery-models`) to guarantee version stability and compatibility
- **Local storage**: SQLite database + binary embeddings on your disk
- **No API keys**: No accounts or subscriptions required

---

## Roadmap

This project is in active development. Features are added gradually, without a public roadmap.

**To study for the future** (no date): face recognition.

---

## License

Distributed under the **AGPL-3.0** license. See `LICENSE` for details.

### Plugin Interface Exception

`plugins/base.py` and `plugins/loader.py` carry an explicit exception that allows
developing plugins under licenses other than AGPLv3 (including proprietary ones),
provided they communicate with OffGallery exclusively through the `LLMVisionPlugin` interface.

See **[plugins/PLUGIN_LICENSE_EXCEPTION.md](plugins/PLUGIN_LICENSE_EXCEPTION.md)** for full terms and conditions.

- **[TRADEMARK.md](TRADEMARK.md)** — Trademark information
- **[THIRD_PARTY.md](THIRD_PARTY.md)** — Third-party software licenses and attributions

---

## Acknowledgements & Credits

> Full page with licenses and descriptions: **[offgallery.app/credits.html](https://offgallery.app/credits.html)**

**AI Models**
- [Google SigLIP (so400m-patch14-384)](https://huggingface.co/google/siglip-so400m-patch14-384) — Multilingual semantic search · Apache 2.0
- [Meta DINOv2](https://github.com/facebookresearch/dinov2) — Visual embeddings · Apache 2.0
- [BioCLIP v2](https://github.com/Imageomics/bioclip) — Flora/fauna classification · MIT
- [Aesthetic Predictor V2.5](https://github.com/christophschuhmann/improved-aesthetic-predictor) — Aesthetic scoring · Apache 2.0
- [MUSIQ (Google Research)](https://github.com/google-research/google-research/tree/master/musiq) — Technical quality · Apache 2.0
- [Ollama](https://ollama.com) + [Qwen-VL](https://github.com/QwenLM/Qwen-VL) — Local LLMs · MIT / Apache 2.0

**Python Libraries**
- [PyTorch](https://pytorch.org/) — Deep learning framework · BSD-3-Clause
- [Hugging Face Transformers](https://huggingface.co/docs/transformers) — Model loading · Apache 2.0
- [OpenCLIP](https://github.com/mlfoundations/open_clip) — BioCLIP backbone · MIT
- [PyQt6](https://www.riverbankcomputing.com/software/pyqt/) — Graphical UI · GPL v3
- [rawpy](https://github.com/letmaik/rawpy) + [LibRaw](https://www.libraw.org/) — RAW decoding · MIT / LGPL v2.1
- [Pillow](https://python-pillow.org/) — Image processing · HPND

**Metadata & Geographic Data**
- [ExifTool](https://exiftool.org/) (Phil Harvey) — EXIF/IPTC/XMP · Perl Artistic License
- [reverse_geocoder](https://github.com/thampiman/reverse-geocoder) + [GeoNames](https://www.geonames.org/) — Offline geocoding · MIT / CC BY 4.0
- [Argos Translate](https://github.com/argosopentech/argos-translate) — Offline translation · MIT
- [SQLite](https://sqlite.org/) — Local database · Public Domain

**AI Assistants used in development**
- [Claude / Claude Code](https://claude.ai/) (Anthropic) · [ChatGPT](https://chatgpt.com/) (OpenAI) · [Gemini](https://gemini.google.com/) (Google) · [Perplexity AI](https://www.perplexity.ai/) · [LM Studio](https://lmstudio.ai/)

Full license text for each component is available in [`THIRD_PARTY.md`](THIRD_PARTY.md) and in the respective official repositories.

---

<p align="center">
  <strong>Built with passion for photographers who value their privacy</strong>
</p>

<p align="center">
  <a href="#offgallery">Back to top</a> &nbsp;|&nbsp; <a href="#italiano">🇮🇹 Versione italiana</a>
</p>
