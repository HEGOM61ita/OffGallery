# Guida Installazione OffGallery

> **Cosa ottieni alla fine di questa guida:**
>
> ![OffGallery in funzione — galleria con metadati AI, tassonomia BioCLIP, geolocalizzazione e descrizione generata da LLM](../assets/Gallery.png)
>
> Catalogazione AI offline di foto naturalistiche: ricerca semantica, classificazione tassonomica, metadati EXIF, geolocalizzazione e score estetico/tecnico — tutto senza connessione internet dopo il primo avvio.

---

## Requisiti di Sistema

| Componente | Minimo | Consigliato |
|------------|--------|-------------|
| **Sistema Operativo** | Windows 10 64-bit / Linux 64-bit / macOS 12+ | Windows 11 / Ubuntu 22.04+ / macOS 13+ |
| **RAM** | 8 GB | 16 GB |
| **Spazio Disco** | 20 GB liberi | 25 GB liberi (con i tag automatici) |
| **GPU (opzionale)** | - | NVIDIA con 4+ GB VRAM (Windows/Linux) · Apple Silicon M1+ (macOS) |
| **Connessione Internet** | Richiesta solo al primo avvio | - |

> **Nota GPU Windows/Linux**: OffGallery funziona anche senza GPU NVIDIA, ma l'elaborazione sarà più lenta. Puoi scegliere CPU/GPU nelle impostazioni.
>
> **Nota GPU macOS**: Su Apple Silicon (M1/M2/M3/M4) PyTorch usa automaticamente Metal/MPS per l'accelerazione GPU. Su Intel Mac funziona in modalità CPU.
>
> **Nota Linux**: l'installer grafico funziona su Ubuntu 22.04 e successive, Debian 12, Mint 21, Fedora e Arch. Prima di installare controlla le librerie grafiche Qt e, se ne mancano, indica il comando per installarle.
>
> **Nota macOS**: Supportato su Apple Silicon (arm64) e Intel (x86_64). Richiede macOS 12 Monterey o successivo.

---

## Passo 0: Scaricare ed Estrarre OffGallery

> **Serve solo per i metodi da terminale** (script `.sh` su Linux o macOS, o installazione manuale).
> Su **Windows** e **Linux** con l'installer grafico, e su **macOS** con il comando unico qui sotto, puoi saltarlo.

Lo ZIP di GitHub (https://github.com/HEGOM61ita/OffGallery/archive/refs/heads/main.zip) contiene una cartella `OffGallery-main`: quella **è** la root dell'applicazione.

**Errore comune:** estrarre lo ZIP dentro una cartella già chiamata `OffGallery` crea una doppia cartella (`OffGallery/OffGallery-main/`) e gli script non trovano i file che si aspettano.

**Come estrarre correttamente:**

1. Scegli la **cartella padre** dove vuoi che viva OffGallery, per esempio la tua cartella Inizio (`~`)
2. Estrai lo ZIP lì: si crea `~/OffGallery-main/`
3. (Facoltativo) Rinomina la cartella come preferisci

La cartella che contiene `installer/`, `gui/` e `gui_launcher.py` è la root corretta. Entra lì prima di procedere.

---

## Installazione — Metodo 1: Wizard (Consigliato)

Il wizard gestisce tutto automaticamente: Miniconda, ambiente Python, librerie, ExifTool e (opzionale) Ollama.

> **Se il wizard fallisce o preferisci il controllo manuale**, vai direttamente a [Installazione — Metodo 2: Manuale (Piano B)](#installazione--metodo-2-manuale-piano-b).

### Windows

**[Scarica OffGallerySetup.exe](https://github.com/HEGOM61ita/OffGallery/releases/latest/download/OffGallerySetup.exe)**, fai doppio click e segui il wizard in 5 schermate.
Nella prima schermata scegli la lingua (italiano o inglese). Nessun terminale, nessuna configurazione manuale. Installa automaticamente Miniconda, ambiente Python, librerie e modelli AI (~10 GB) e, se scegli la seconda opzione, Ollama con il modello per i tag automatici.

> **Nota SmartScreen**: al primo avvio Windows potrebbe mostrare un avviso di sicurezza. Clicca **"Ulteriori informazioni" → "Esegui comunque"**. L'avviso è dovuto all'assenza di firma digitale EV, non a problemi di sicurezza.
>
> **Se si ferma**: il pulsante "Riprova" riparte dall'ultimo punto completato. Se il wizard proprio non va, usa il [Metodo 2 manuale](#installazione--metodo-2-manuale-piano-b).

### Linux

**[Scarica OffGallerySetup](https://github.com/HEGOM61ita/OffGallery/releases/latest/download/OffGallerySetup)**, rendilo eseguibile e avvialo:
```bash
chmod +x OffGallerySetup && ./OffGallerySetup
```
Il wizard installa tutto graficamente — nessun terminale necessario dopo l'avvio.

> **Metodo alternativo — script da terminale**: apri un terminale nella cartella OffGallery ed esegui `bash installer/install_offgallery_linux_it.sh`, poi segui le istruzioni a schermo (rispondi s/n alle domande).

### macOS

Apri il **Terminale** (Cmd+Spazio, scrivi "Terminale", Invio), incolla questo comando e premi Invio:

```bash
cd ~ && { [ -f OffGallery-main/installer/install_offgallery_mac_it.sh ] || { curl -fL https://github.com/HEGOM61ita/OffGallery/archive/refs/heads/main.tar.gz -o offgallery.tgz && tar xzf offgallery.tgz; }; } && bash OffGallery-main/installer/install_offgallery_mac_it.sh
```

Il comando scarica il codice ufficiale da GitHub nella tua cartella Inizio (`~/OffGallery-main`) e avvia il wizard. Rispondi **s** per partire; a "Vuoi installare Ollama?" rispondi **s** solo se vuoi i tag automatici e hai una scheda grafica da 8 GB, oppure 16 GB di RAM. L'installer scarica lo stesso modello che l'app usa di base (`qwen3-vl:8b-instruct-q4_K_M`).

> **Non spostare né cancellare `~/OffGallery-main`**: l'app vive lì.
>
> **Hai già lo ZIP estratto?** Apri il Terminale in quella cartella ed esegui `bash installer/install_offgallery_mac_it.sh`.
>
> **Apple Silicon**: il wizard rileva automaticamente l'architettura (arm64 o x86_64) e scarica la versione corretta di Miniconda.
>
> **Gatekeeper (macOS)**: al primo avvio di `OffGallery.app` o `OffGallery.command`, macOS potrebbe mostrare un avviso di sicurezza. Usa **tasto destro → Apri** per confermarlo. L'installer rimuove già l'attributo quarantine, quindi l'avviso normalmente non compare.
>
> **Rieseguibile**: se il wizard viene interrotto, rilancia lo stesso comando. Gli step già completati vengono rilevati e saltati.

### Cosa installa il wizard

| | Windows | Linux | macOS |
|---|---------|-------|-------|
| Miniconda | Scarica e installa (default `C:\miniconda3`) | Scarica e installa (`~/miniconda3`) | Scarica e installa (`~/miniconda3`), rileva arm64/x86_64 |
| Ambiente Python | Crea `OffGallery` con Python 3.12 | Crea `OffGallery` con Python 3.12 | Crea `OffGallery` con Python 3.12 |
| Librerie Python | Installa tutto da requirements | Installa tutto da requirements | Installa tutto da requirements |
| ExifTool | Bundled in `exiftool_files/` | Via apt/dnf/pacman/zypper o tar.gz locale | Via Homebrew o tar.gz locale |
| Ollama | Opzionale | Opzionale | Opzionale (via Homebrew o script ufficiale) |
| Collegamento | `OffGallery.lnk` sul Desktop | Voce nel menu applicazioni | `OffGallery.app` in `~/Applications` + `OffGallery.command` sul Desktop |

**Tempo stimato**: variabile in base alla velocità della connessione — la maggior parte del tempo è download. Al primo avvio, OffGallery scaricherà automaticamente ~10 GB di modelli AI. Gli avvii successivi saranno completamente offline.

---

## Installazione — Metodo 2: Manuale (Piano B)

> **Usa questo metodo solo se il wizard ha avuto problemi**, o se preferisci controllare ogni step singolarmente. Il risultato finale è identico.

### Windows — Comandi manuali (Prompt Anaconda)

1. Scarica e installa **Miniconda** da https://docs.conda.io/en/latest/miniconda.html (opzione "Just Me", percorso proposto).
2. Scarica lo ZIP del codice da GitHub ed estrailo (vedi [Passo 0](#passo-0-scaricare-ed-estrarre-offgallery)).
3. Apri il **Prompt Anaconda** dal menu Start ed esegui:

```bat
cd C:\percorso\di\OffGallery-main
conda create -n OffGallery python=3.12 -y
conda run -n OffGallery pip install -r installer\requirements_offgallery.txt
conda run -n OffGallery python gui_launcher.py
```

ExifTool per Windows è già incluso nella cartella `exiftool_files\`. Al primo avvio l'app scarica i modelli AI.

**Ollama (opzionale, per i tag automatici):** installalo da https://ollama.com/download e poi, nel Prompt dei comandi, esegui `ollama pull qwen3-vl:8b-instruct-q4_K_M`.

### Linux — Comandi manuali

```bash
# 1. Installa Miniconda (se non presente)
curl -fSL https://repo.anaconda.com/miniconda/Miniconda3-latest-Linux-x86_64.sh -o /tmp/miniconda.sh
bash /tmp/miniconda.sh -b -p $HOME/miniconda3
$HOME/miniconda3/bin/conda init bash
# Riapri il terminale dopo questo comando

# 2. Crea ambiente Python
conda create -n OffGallery python=3.12 --override-channels -c conda-forge -y

# 3. Installa librerie Python
conda run -n OffGallery pip install -r installer/requirements_offgallery.txt

# 4. Installa ExifTool
# Ubuntu/Debian:
sudo apt install libimage-exiftool-perl
# Fedora/RHEL:
sudo dnf install perl-Image-ExifTool
# Arch Linux:
sudo pacman -S perl-image-exiftool

# 5. Ollama (opzionale)
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen3-vl:8b-instruct-q4_K_M
```

### macOS — Comandi manuali

```bash
# 1. Installa Miniconda (se non presente)
# Apple Silicon:
curl -fSL https://repo.anaconda.com/miniconda/Miniconda3-latest-MacOSX-arm64.sh -o /tmp/miniconda.sh
# Intel (decommentare la riga sotto e commentare quella sopra):
# curl -fSL https://repo.anaconda.com/miniconda/Miniconda3-latest-MacOSX-x86_64.sh -o /tmp/miniconda.sh

bash /tmp/miniconda.sh -b -p $HOME/miniconda3
$HOME/miniconda3/bin/conda init zsh    # zsh è la shell default su macOS
$HOME/miniconda3/bin/conda init bash
# Riapri il terminale dopo questo comando

# 2. Crea ambiente Python
conda create -n OffGallery python=3.12 --override-channels -c conda-forge -y

# 3. Installa librerie Python
conda run -n OffGallery pip install -r installer/requirements_offgallery.txt

# 4. Installa ExifTool
brew install exiftool
# Se non hai Homebrew: https://brew.sh
# In alternativa scarica il pacchetto da https://sourceforge.net/projects/exiftool/files/
# (exiftool.org al momento non distribuisce i download — vedi avviso nella sua home)

# 5. Ollama (opzionale)
brew install ollama
# oppure: curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen3-vl:8b-instruct-q4_K_M

# 6. Avvia
conda run -n OffGallery python gui_launcher.py
```

---

## Versioni Librerie Critiche (Pinned)

OffGallery richiede versioni specifiche di alcune librerie per garantire la compatibilità con il modello SigLIP so400m. Se riscontri problemi con la ricerca semantica (score sempre vicini a zero) o errori di shape mismatch, esegui:

```bash
conda run -n OffGallery pip install transformers==4.57.3 huggingface-hub==0.36.0 open-clip-torch==3.2.0
```

Poi reimporta le foto interessate (rielabora la stessa cartella con "Riprocessa tutte").

> Il wizard installa già le versioni pinnate corrette. Questo step è necessario solo se hai aggiornato manualmente questi pacchetti.

---

## Avviare OffGallery

### Windows

**Metodo 1 - Collegamento sul Desktop (Consigliato):**

`OffGallerySetup.exe` crea sul Desktop **OffGallery** (avvio dell'app) e **OffGallery Manager** (aggiornamenti, plugin e manutenzione).

Fai **doppio click** sul collegamento **OffGallery** per avviare l'app.

**Metodo 2 - Da Terminale:**

1. Apri il **Prompt Anaconda**
2. Digita:
   ```
   conda activate OffGallery
   cd C:\percorso\di\OffGallery
   python gui_launcher.py
   ```

### Linux

**Metodo 1 - Menu applicazioni (Consigliato):**

Se hai usato il wizard, OffGallery appare nel menu applicazioni. Cercalo per nome.

**Metodo 2 - Da terminale:**

```bash
bash installer/offgallery_launcher_linux.sh
```

**Metodo 3 - Manuale:**

```bash
conda activate OffGallery
cd ~/percorso/di/OffGallery
python gui_launcher.py
```

### macOS

**Metodo 1 - Spotlight / Launchpad (Consigliato):**

Se hai usato il wizard, `OffGallery.app` viene installata in `~/Applications` ed è immediatamente cercabile:
- **Spotlight**: `Cmd+Space` → digita *OffGallery* → Invio
- **Launchpad**: cerca *OffGallery* tra le app
- **Dock**: trascina `OffGallery.app` dalla cartella `~/Applications`

**Metodo 2 - Doppio click sul Desktop:**

Il wizard crea anche `OffGallery.command` sul Desktop come scorciatoia rapida.

> Al primo avvio macOS potrebbe chiedere conferma. Usa **tasto destro → Apri**.

**Metodo 2 - Da terminale:**

```bash
bash installer/offgallery_launcher_mac.sh
```

**Metodo 3 - Manuale:**

```bash
conda activate OffGallery
cd ~/percorso/di/OffGallery
python gui_launcher.py
```

---

## Primo Avvio

Al **primo avvio**, OffGallery scarica automaticamente i modelli AI necessari:

| Modello | Uso | Dimensione |
|---------|-----|------------|
| **SigLIP** | Ricerca semantica multilingua | ~1.8 GB |
| **DINOv2** | Similarità visiva | ~330 MB |
| **Aesthetic** | Valutazione estetica | ~1.6 GB |
| **BioCLIP v2 + TreeOfLife** | Classificazione flora/fauna | ~4.2 GB |
| **Argos Translate** | Traduzione IT→EN | ~92 MB |

**Tempo stimato**: variabile in base alla connessione (~10 GB da scaricare)

I modelli vengono scaricati dal repository congelato `HEGOM/OffGallery-models` e salvati nella cartella **`OffGallery/Models/`** (non nella cache di sistema). Gli avvii successivi saranno **completamente offline**.

> Se il download viene interrotto, riavvia l'app: i modelli già scaricati non vengono riscaricati.

---

## Plugin

I plugin estendono OffGallery con backend LLM e dati di contesto. **Sono tutti gratuiti** (codice pubblico, licenza proprietaria gratuita) e vengono rilevati automaticamente all'avvio dalla cartella `plugins/`.

### Plugin LLM — generazione tag, descrizioni e titoli

| Plugin | Backend | Endpoint default |
|--------|---------|------------------|
| **Ollama** | Ollama locale | `http://localhost:11434` |
| **LM Studio** | LM Studio server | `http://localhost:1234` |

**La generazione LLM è opzionale.** Senza plugin LLM, OffGallery funziona normalmente per ricerca semantica, DINOv2, BioCLIP, score estetico/tecnico e geolocalizzazione.

### Plugin Dati — arricchimento contestuale

| Plugin | Funzione |
|--------|----------|
| **GeoNames** | Gerarchia geografica completa da GPS (continente → città) |
| **GeoSpecies** | BioCLIP ristretto alle specie attese nella posizione GPS |
| **NaturArea** | Area protetta (WDPA) e habitat (ESA WorldCover) |
| **Meteo** | Condizioni meteo storiche al momento dello scatto |
| **BioNomen** | Nomi comuni delle specie in 6 lingue (GBIF) |
| **Contesto Prompt** | Orienta il modello LLM sul genere dell'archivio |

### Come installarli

- **Windows e Linux**: dall'installer grafico o da **OffGallery Manager**, sezione «Plugin».
- **macOS e installazioni da ZIP o terminale**: i plugin sono **già inclusi** nella cartella `plugins/` del codice scaricato. Li trovi nella scheda Plugin dell'app.
- **Aggiornare un plugin a mano**: scarica lo zip dalla [pagina plugin](https://github.com/HEGOM61ita/OffGallery/releases/tag/plugins-latest) ed estrai la cartella dentro `plugins/`, sostituendo quella vecchia; poi riavvia OffGallery.

Gli zip contengono solo il codice: i dati (mappe, database specie) li scarica ogni plugin dalla propria configurazione, al primo utilizzo.

---

## Risoluzione Problemi

### "conda non è riconosciuto come comando"
- **Windows**: Riavvia il terminale dopo aver installato Miniconda. Verifica che "Add to PATH" sia stato selezionato durante l'installazione
- **Linux**: Esegui `~/miniconda3/bin/conda init bash` e riapri il terminale
- **macOS**: Esegui `~/miniconda3/bin/conda init zsh` (o `init bash`) e riapri il terminale

### "CUDA not available" / Elaborazione lenta
- Normale se non hai una GPU NVIDIA
- Vai in **Impostazioni > Device** e seleziona "CPU"

### Download modelli fallisce al primo avvio
- Verifica la connessione internet
- Riavvia l'app (i modelli già scaricati non vengono riscaricati)
- In alternativa, usa `python gui_launcher.py --download-models` per forzare il download

### Problemi con l'installazione di Ollama durante il wizard
Se l'installer fallisce sullo step Ollama (errori di rete, timeout, ecc.):
1. **Ignora l'errore e completa l'installazione**: OffGallery funziona senza Ollama
2. Quando vuoi i tag automatici: su Windows e Linux apri **OffGallery Manager** e usa "Installa" su Ollama, poi "Scarica" sul modello; su macOS rilancia il comando di installazione e rispondi **s** alla domanda su Ollama. In alternativa installa Ollama da https://ollama.com e scarica il modello con `ollama pull qwen3-vl:8b-instruct-q4_K_M`

### Ollama non risponde
- **Windows**: Assicurati che Ollama sia in esecuzione (icona nella system tray). Riavvia Ollama
- **Linux**: Verifica con `systemctl status ollama` oppure avvia con `ollama serve`
- **macOS**: Avvia Ollama dall'app o esegui `ollama serve` dal terminale
- **Non hai Ollama?** Nessun problema — la ricerca semantica e tutti gli altri modelli AI funzionano normalmente. La generazione di tag/descrizioni/titoli sarà semplicemente disabilitata.

### Linux: ExifTool non trovato
- Installa tramite il gestore pacchetti del sistema:
  - Ubuntu/Debian: `sudo apt install libimage-exiftool-perl`
  - Fedora: `sudo dnf install perl-Image-ExifTool`
  - Arch: `sudo pacman -S perl-image-exiftool`

### Linux: l'app non si avvia dal menu applicazioni
- Prova da terminale: `bash installer/offgallery_launcher_linux.sh`
- Verifica che conda sia inizializzato: `conda --version`

### macOS: ExifTool non trovato
- Installa tramite Homebrew: `brew install exiftool`
- In alternativa scarica il pacchetto da [SourceForge](https://sourceforge.net/projects/exiftool/files/)
- Nota: il sito **exiftool.org non distribuisce più i download** (il provider ha
  disattivato il servizio); i vecchi link al `.pkg` restituiscono 404. La home page
  del progetto rimanda a SourceForge finché la situazione non si risolve.

### macOS: avviso "non può essere aperto" (Gatekeeper)
- Usa **tasto destro → Apri** su `OffGallery.app` o `OffGallery.command`
- Oppure da terminale:
  ```bash
  xattr -cr ~/Applications/OffGallery.app
  xattr -c ~/Desktop/OffGallery.command
  ```

### macOS: PyQt6 non si avvia / finestra nera
- Verifica che Xcode Command Line Tools siano installati: `xcode-select --install`
- Se su macOS 11+, assicurati che `QT_MAC_WANTS_LAYER=1` sia impostato (il launcher lo fa automaticamente)

### Score ricerca semantica sempre vicini a zero
- Gli embedding sono stati probabilmente generati con una versione incompatibile della libreria
- Esegui: `conda run -n OffGallery pip install transformers==4.57.3 huggingface-hub==0.36.0 open-clip-torch==3.2.0`
- Poi rielabora le foto interessate con "Riprocessa tutte" nel tab Elaborazione

### Geotag errato (città sbagliata per coordinate GPS)
- Era un bug nelle versioni precedenti al 10 mar 2026 che colpiva foto scattate a Ovest o Sud del meridiano di Greenwich
- Rielabora le foto interessate dopo aver aggiornato all'ultima versione

---

## Spazio Disco Utilizzato

> **Nota GPU**: l'ambiente Python ha dimensioni molto diverse a seconda della GPU.
> PyTorch CPU pesa ~700 MB; PyTorch CUDA 11.8 pesa ~2.2 GB + ~1 GB di CUDA runtime libraries.
> Le stime sotto riportano entrambi i casi.

### Windows

| Componente | Posizione | CPU only | NVIDIA GPU (CUDA) |
|------------|-----------|----------|-------------------|
| Miniconda base | `C:\miniconda3` | ~400 MB | ~400 MB |
| Ambiente OffGallery | `C:\miniconda3\envs\OffGallery` | ~3.5 GB | ~7 GB |
| **Modelli AI** | **`OffGallery\Models\`** | **~10 GB** | **~10 GB** |
| Argos Translate | `%USERPROFILE%\.local\share\argos-translate` | ~92 MB | ~92 MB |
| Ollama + modello | `%LOCALAPPDATA%\Ollama` | ~6 GB | ~6 GB |
| **Totale** | | **~20 GB** | **~24 GB** |

### Linux

| Componente | Posizione | CPU only | NVIDIA GPU (CUDA) |
|------------|-----------|----------|-------------------|
| Miniconda base | `~/miniconda3` | ~400 MB | ~400 MB |
| Ambiente OffGallery | `~/miniconda3/envs/OffGallery` | ~3.5 GB | ~7 GB |
| **Modelli AI** | **`OffGallery/Models/`** | **~10 GB** | **~10 GB** |
| Argos Translate | `~/.local/share/argos-translate` | ~92 MB | ~92 MB |
| Ollama + modello | `~/.ollama` | ~6 GB | ~6 GB |
| **Totale** | | **~20 GB** | **~24 GB** |

### macOS

> Su macOS non è disponibile CUDA. Apple Silicon usa Metal/MPS (incluso in PyTorch standard, nessun overhead aggiuntivo).

| Componente | Posizione | Dimensione |
|------------|-----------|------------|
| Miniconda base | `~/miniconda3` | ~400 MB |
| Ambiente OffGallery | `~/miniconda3/envs/OffGallery` | ~3.5 GB |
| **Modelli AI** | **`OffGallery/Models/`** | **~10 GB** |
| Argos Translate | `~/Library/Application Support/argos-translate` | ~92 MB |
| Ollama + modello | `~/.ollama` | ~6 GB |
| **Totale** | | **~20 GB** |

---

## Spostare i Modelli AI su un Altro Disco

Se il disco principale non ha spazio sufficiente, puoi spostare la cartella `Models/` su un altro disco dopo l'installazione.

1. **Sposta la cartella** `OffGallery/Models/` nella destinazione desiderata (es. `E:\MyModels\OffGallery`)
2. **Avvia OffGallery** e vai nel tab **Configurazione**
3. Nella sezione **Percorsi & Database**, campo **Modelli AI**, inserisci il percorso assoluto della nuova posizione (es. `E:\MyModels\OffGallery`)
4. Clicca **Salva**
5. Riavvia l'app

> **Attenzione**: modifica il percorso solo dopo aver spostato fisicamente la cartella. Se il percorso non esiste, OffGallery considererà i modelli mancanti e tenterà di riscaricарli.

---

## Supporto

Per problemi o domande, consulta la [documentazione](../README.md) o apri una issue su GitHub.
