# OffGallery Installation Guide

> **What you get at the end of this guide:**
>
> ![OffGallery in action — gallery with AI metadata, BioCLIP taxonomy, geolocation and LLM-generated description](../assets/Gallery.png)
>
> Offline AI cataloguing of naturalistic photos: semantic search, taxonomic classification, EXIF metadata, geolocation and aesthetic/technical score — all without an internet connection after the first launch.

---

## System Requirements

| Component | Minimum | Recommended |
|-----------|---------|-------------|
| **Operating System** | Windows 10 64-bit / Linux 64-bit / macOS 12+ | Windows 11 / Ubuntu 22.04+ / macOS 13+ |
| **RAM** | 8 GB | 16 GB |
| **Disk Space** | 20 GB free | 25 GB free (with automatic tags) |
| **GPU (optional)** | — | NVIDIA with 4+ GB VRAM (Windows/Linux) · Apple Silicon M1+ (macOS) |
| **Internet Connection** | Required only on first launch | — |

> **GPU note Windows/Linux**: OffGallery works without an NVIDIA GPU, but processing will be slower. You can choose CPU/GPU in the settings.
>
> **GPU note macOS**: On Apple Silicon (M1/M2/M3/M4) PyTorch automatically uses Metal/MPS for GPU acceleration. On Intel Mac it runs in CPU mode.
>
> **Linux note**: Tested on Ubuntu, Fedora and Arch Linux. Other distributions with conda support should work.
>
> **macOS note**: Supported on Apple Silicon (arm64) and Intel (x86_64). Requires macOS 12 Monterey or later.

---

## Step 0: Download and Extract OffGallery

> **Only needed for the terminal methods** (`.sh` scripts on Linux or macOS, or the manual install).
> On **Windows** and **Linux** with the graphical installer, and on **macOS** with the one-line command below, you can skip it.

The GitHub ZIP (https://github.com/HEGOM61ita/OffGallery/archive/refs/heads/main.zip) contains an `OffGallery-main` folder: that folder **is** the application root.

**Common mistake:** extracting the ZIP inside a folder already called `OffGallery` creates a double folder (`OffGallery/OffGallery-main/`) and the scripts can't find the files they expect.

**How to extract correctly:**

1. Choose the **parent folder** where OffGallery should live, for example your home folder (`~`)
2. Extract the ZIP there: `~/OffGallery-main/` is created
3. (Optional) Rename the folder as you like

The folder that contains `installer/`, `gui/` and `gui_launcher.py` is the correct root. Go into it before continuing.

---

## Installation — Method 1: Wizard (Recommended)

The wizard handles everything automatically: Miniconda, Python environment, libraries, ExifTool and (optional) Ollama.

> **If the wizard fails or you prefer manual control**, go directly to [Installation — Method 2: Manual (Plan B)](#installation--method-2-manual-plan-b).

### Windows

**[Download OffGallerySetup.exe](https://github.com/HEGOM61ita/OffGallery/releases/latest/download/OffGallerySetup.exe)**, double-click it and follow the 5-screen wizard.
No terminal, no manual configuration. It installs Miniconda, the Python environment, libraries and AI models (~10 GB) and, if you pick the second option, Ollama with the model for automatic tags. On the first screen choose English: the wizard, OffGallery Manager and OffGallery itself will be in English.

> **SmartScreen note**: on first run Windows may show a security warning. Click **"More info" → "Run anyway"**. The warning is due to the missing EV code signature, not to a security problem.
>
> **If it stops**: the "Retry" button resumes from the last completed step. If the wizard really won't work, use the [manual Method 2](#installation--method-2-manual-plan-b).

### Linux

**[Download OffGallerySetup](https://github.com/HEGOM61ita/OffGallery/releases/latest/download/OffGallerySetup)**, make it executable and run it:
```bash
chmod +x OffGallerySetup && ./OffGallerySetup
```
The wizard installs everything graphically — no terminal needed after launch.

> **Alternative method — terminal script**: open a terminal in the OffGallery folder and run `bash installer/install_offgallery_linux_en.sh`, then follow the on-screen instructions (answer y/n to questions).

### macOS

Open **Terminal** (Cmd+Space, type "Terminal", Return), paste this command and press Return:

```bash
cd ~ && { [ -f OffGallery-main/installer/install_offgallery_mac_en.sh ] || { curl -fL https://github.com/HEGOM61ita/OffGallery/archive/refs/heads/main.tar.gz -o offgallery.tgz && tar xzf offgallery.tgz; }; } && bash OffGallery-main/installer/install_offgallery_mac_en.sh
```

The command downloads the official code from GitHub into your home folder (`~/OffGallery-main`) and starts the wizard. Answer **y** to start; to "Install Ollama?" answer **y** only if you want automatic tags and have an 8 GB graphics card, or 16 GB of RAM. The installer downloads the same model the app uses by default (`qwen3-vl:8b-instruct-q4_K_M`).

> **Don't move or delete `~/OffGallery-main`**: the app lives there.
>
> **Already extracted the ZIP?** Open Terminal in that folder and run `bash installer/install_offgallery_mac_en.sh`.
>
> **Apple Silicon**: the wizard detects the architecture (arm64 or x86_64) and downloads the right Miniconda.
>
> **Gatekeeper (macOS)**: on first launch of `OffGallery.app` or `OffGallery.command`, macOS may show a security warning. Use **right-click → Open** to confirm. The installer already removes the quarantine attribute, so the warning normally does not appear.
>
> **Re-runnable**: if the wizard is interrupted, run the same command again. Completed steps are detected and skipped.

### What the wizard installs

| | Windows | Linux | macOS |
|---|---------|-------|-------|
| Miniconda | Downloads and installs (default `C:\miniconda3`) | Downloads and installs (`~/miniconda3`) | Downloads and installs (`~/miniconda3`), detects arm64/x86_64 |
| Python environment | Creates `OffGallery` with Python 3.12 | Creates `OffGallery` with Python 3.12 | Creates `OffGallery` with Python 3.12 |
| Python libraries | Installs everything from requirements | Installs everything from requirements | Installs everything from requirements |
| ExifTool | Bundled in `exiftool_files/` | Via apt/dnf/pacman/zypper or local tar.gz | Via Homebrew or local tar.gz |
| Ollama | Optional | Optional | Optional (via Homebrew or official script) |
| Shortcut | `OffGallery.lnk` on the Desktop | Entry in the applications menu | `OffGallery.app` in `~/Applications` + `OffGallery.command` on the Desktop |

**Estimated time**: varies depending on connection speed — most of the time is download. On first launch, OffGallery will automatically download ~10 GB of AI models. Subsequent launches will be completely offline.

---

## Installation — Method 2: Manual (Plan B)

> **Use this method only if the wizard had problems**, or if you prefer to control each step individually. The end result is identical.

### Windows — Manual commands (Anaconda Prompt)

1. Download and install **Miniconda** from https://docs.conda.io/en/latest/miniconda.html ("Just Me", default path).
2. Download the code ZIP from GitHub and extract it (see [Step 0](#step-0-download-and-extract-offgallery)).
3. Open **Anaconda Prompt** from the Start menu and run:

```bat
cd C:\path\to\OffGallery-main
conda create -n OffGallery python=3.12 -y
conda run -n OffGallery pip install -r installer\requirements_offgallery.txt
conda run -n OffGallery python gui_launcher.py
```

ExifTool for Windows is already included in the `exiftool_files\` folder. On first launch the app downloads the AI models.

**Ollama (optional, for automatic tags):** install it from https://ollama.com/download, then in a Command Prompt run `ollama pull qwen3-vl:8b-instruct-q4_K_M`.

### Linux — Manual commands

```bash
# 1. Install Miniconda (if not present)
curl -fSL https://repo.anaconda.com/miniconda/Miniconda3-latest-Linux-x86_64.sh -o /tmp/miniconda.sh
bash /tmp/miniconda.sh -b -p $HOME/miniconda3
$HOME/miniconda3/bin/conda init bash
# Reopen the terminal after this command

# 2. Create Python environment
conda create -n OffGallery python=3.12 --override-channels -c conda-forge -y

# 3. Install Python libraries
conda run -n OffGallery pip install -r installer/requirements_offgallery.txt

# 4. Install ExifTool
# Ubuntu/Debian:
sudo apt install libimage-exiftool-perl
# Fedora/RHEL:
sudo dnf install perl-Image-ExifTool
# Arch Linux:
sudo pacman -S perl-image-exiftool

# 5. Ollama (optional)
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen3-vl:8b-instruct-q4_K_M
```

### macOS — Manual commands

```bash
# 1. Install Miniconda (if not present)
# Apple Silicon:
curl -fSL https://repo.anaconda.com/miniconda/Miniconda3-latest-MacOSX-arm64.sh -o /tmp/miniconda.sh
# Intel (uncomment the line below and comment the one above):
# curl -fSL https://repo.anaconda.com/miniconda/Miniconda3-latest-MacOSX-x86_64.sh -o /tmp/miniconda.sh

bash /tmp/miniconda.sh -b -p $HOME/miniconda3
$HOME/miniconda3/bin/conda init zsh    # zsh is the default shell on macOS
$HOME/miniconda3/bin/conda init bash
# Reopen the terminal after this command

# 2. Create Python environment
conda create -n OffGallery python=3.12 --override-channels -c conda-forge -y

# 3. Install Python libraries
conda run -n OffGallery pip install -r installer/requirements_offgallery.txt

# 4. Install ExifTool
brew install exiftool
# If you don't have Homebrew: https://brew.sh
# Alternatively download the package from https://sourceforge.net/projects/exiftool/files/
# (exiftool.org currently does not serve downloads — see the notice on its home page)

# 5. Ollama (optional)
brew install ollama
# or: curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen3-vl:8b-instruct-q4_K_M

# 6. Launch
conda run -n OffGallery python gui_launcher.py
```

---

## Critical Library Versions (Pinned)

OffGallery requires specific versions of some libraries to guarantee compatibility with the SigLIP so400m model. If you encounter problems with semantic search (scores always close to zero) or shape mismatch errors, run:

```bash
conda run -n OffGallery pip install transformers==4.57.3 huggingface-hub==0.36.0 open-clip-torch==3.2.0
```

Then re-import the affected photos (reprocess the same folder with "Reprocess all").

> The wizard already installs the correct pinned versions. This step is only needed if you have manually updated these packages.

---

## Launching OffGallery

### Windows

**Method 1 — Desktop shortcut (Recommended):**

The wizard automatically creates the **OffGallery** shortcut on the Desktop:
- **OffGallerySetup.exe** (preferred method): creates **OffGallery.lnk** (main launcher) and **OffGallery Manager.lnk** (for updates and maintenance)

**Double-click** the **OffGallery** shortcut to launch the app.

**Method 2 — From Terminal:**

1. Open the **Anaconda Prompt**
2. Type:
   ```
   conda activate OffGallery
   cd C:\path\to\OffGallery
   python gui_launcher.py
   ```

### Linux

**Method 1 — Applications menu (Recommended):**

If you used the wizard, OffGallery appears in the applications menu. Search for it by name.

**Method 2 — From terminal:**

```bash
bash installer/offgallery_launcher_linux.sh
```

**Method 3 — Manual:**

```bash
conda activate OffGallery
cd ~/path/to/OffGallery
python gui_launcher.py
```

### macOS

**Method 1 — Spotlight / Launchpad (Recommended):**

If you used the wizard, `OffGallery.app` is installed in `~/Applications` and is immediately searchable:
- **Spotlight**: `Cmd+Space` → type *OffGallery* → Enter
- **Launchpad**: search *OffGallery* among the apps
- **Dock**: drag `OffGallery.app` from the `~/Applications` folder

**Method 2 — Double-click on the Desktop:**

The wizard also creates `OffGallery.command` on the Desktop as a quick shortcut.

> On first launch macOS may ask for confirmation. Use **right-click → Open**.

**Method 3 — From terminal:**

```bash
bash installer/offgallery_launcher_mac.sh
```

**Method 4 — Manual:**

```bash
conda activate OffGallery
cd ~/path/to/OffGallery
python gui_launcher.py
```

---

## First Launch

On the **first launch**, OffGallery automatically downloads the required AI models:

| Model | Use | Size |
|-------|-----|------|
| **SigLIP** | Multilingual semantic search | ~1.8 GB |
| **DINOv2** | Visual similarity | ~330 MB |
| **Aesthetic** | Aesthetic scoring | ~1.6 GB |
| **BioCLIP v2 + TreeOfLife** | Flora/fauna classification | ~4.2 GB |
| **Argos Translate** | IT→EN translation | ~92 MB |

**Estimated time**: varies depending on connection (~10 GB to download)

Models are downloaded from the frozen repository `HEGOM/OffGallery-models` and saved in the **`OffGallery/Models/`** folder (not in the system cache). Subsequent launches will be **completely offline**.

> If the download is interrupted, restart the app: models already downloaded are not re-downloaded.

---

## Plugins

Plugins extend OffGallery with LLM backends and context data. **They are all free** (public code, free proprietary license) and are detected automatically at startup from the `plugins/` folder.

### LLM Plugins — tag, description and title generation

| Plugin | Backend | Default endpoint |
|--------|---------|------------------|
| **Ollama** | Local Ollama | `http://localhost:11434` |
| **LM Studio** | LM Studio server | `http://localhost:1234` |

**LLM generation is optional.** Without an LLM plugin, OffGallery works normally for semantic search, DINOv2, BioCLIP, aesthetic/technical scores and geolocation.

### Data Plugins — contextual enrichment

| Plugin | Function |
|--------|----------|
| **GeoNames** | Full geographic hierarchy from GPS (continent → city) |
| **GeoSpecies** | BioCLIP restricted to species expected at the GPS location |
| **NaturArea** | Protected area (WDPA) and habitat (ESA WorldCover) |
| **Weather** | Historical weather at the time of the shot |
| **BioNomen** | Common species names in 6 languages (GBIF) |
| **Prompt Context** | Steers the LLM towards the archive's genre |

### How to install them

- **Windows and Linux**: from the graphical installer or **OffGallery Manager**, «Plugins» section.
- **macOS and installs from ZIP or terminal**: the plugins are **already included** in the `plugins/` folder of the downloaded code. You'll find them in the app's Plugins tab.
- **Updating a plugin by hand**: download the zip from the [plugins page](https://github.com/HEGOM61ita/OffGallery/releases/tag/plugins-latest) and extract the folder into `plugins/`, replacing the old one; then restart OffGallery.

The zips contain only code: each plugin downloads its data (maps, species databases) from its own settings on first use.

---

## Troubleshooting

### "conda is not recognized as a command"
- **Windows**: Restart the terminal after installing Miniconda. Verify that "Add to PATH" was selected during installation
- **Linux**: Run `~/miniconda3/bin/conda init bash` and reopen the terminal
- **macOS**: Run `~/miniconda3/bin/conda init zsh` (or `init bash`) and reopen the terminal

### "CUDA not available" / Slow processing
- Normal if you do not have an NVIDIA GPU
- Go to **Settings > Device** and select "CPU"

### Model download fails on first launch
- Check your internet connection
- Restart the app (models already downloaded are not re-downloaded)
- Alternatively, use `python gui_launcher.py --download-models` to force the download

### Problems with Ollama installation during the wizard
If the installer fails on the Ollama step (network errors, timeouts, etc.):
1. **Ignore the error and finish the installation**: OffGallery works without Ollama
2. When you want automatic tags: on Windows and Linux open **OffGallery Manager** and use "Installa" on Ollama, then "Scarica" on the model; on macOS run the install command again and answer **y** to the Ollama question. Alternatively install Ollama from https://ollama.com and download the model with `ollama pull qwen3-vl:8b-instruct-q4_K_M`

### Ollama not responding
- **Windows**: Make sure Ollama is running (icon in the system tray). Restart Ollama
- **Linux**: Check with `systemctl status ollama` or start with `ollama serve`
- **macOS**: Launch Ollama from the app or run `ollama serve` from the terminal
- **No Ollama?** No problem — semantic search and all other AI models work normally. Tag/description/title generation will simply be disabled.

### Linux: ExifTool not found
- Install via the system package manager:
  - Ubuntu/Debian: `sudo apt install libimage-exiftool-perl`
  - Fedora: `sudo dnf install perl-Image-ExifTool`
  - Arch: `sudo pacman -S perl-image-exiftool`

### Linux: app does not start from the applications menu
- Try from terminal: `bash installer/offgallery_launcher_linux.sh`
- Check that conda is initialised: `conda --version`

### macOS: ExifTool not found
- Install via Homebrew: `brew install exiftool`
- Alternatively download the package from [SourceForge](https://sourceforge.net/projects/exiftool/files/)
- Note: **exiftool.org no longer serves downloads** (its provider disabled the
  service); old `.pkg` links return 404. The project home page points to
  SourceForge until the situation is resolved.

### macOS: "cannot be opened" warning (Gatekeeper)
- Use **right-click → Open** on `OffGallery.app` or `OffGallery.command`
- Or from terminal:
  ```bash
  xattr -cr ~/Applications/OffGallery.app
  xattr -c ~/Desktop/OffGallery.command
  ```

### macOS: PyQt6 does not start / black window
- Check that Xcode Command Line Tools are installed: `xcode-select --install`
- If on macOS 11+, make sure `QT_MAC_WANTS_LAYER=1` is set (the launcher does this automatically)

### Semantic search scores always close to zero
- Embeddings were probably generated with an incompatible version of the library
- Run: `conda run -n OffGallery pip install transformers==4.57.3 huggingface-hub==0.36.0 open-clip-torch==3.2.0`
- Then reprocess the affected photos with "Reprocess all" in the Processing tab

### Incorrect geotag (wrong city for GPS coordinates)
- This was a bug in versions prior to 10 Mar 2026 affecting photos taken West or South of the Greenwich meridian
- Reprocess the affected photos after updating to the latest version

---

## Disk Space Used

> **GPU note**: the Python environment size varies greatly depending on the GPU.
> PyTorch CPU weighs ~700 MB; PyTorch CUDA 11.8 weighs ~2.2 GB + ~1 GB of CUDA runtime libraries.
> The estimates below show both cases.

### Windows

| Component | Location | CPU only | NVIDIA GPU (CUDA) |
|-----------|----------|----------|-------------------|
| Miniconda base | `C:\miniconda3` | ~400 MB | ~400 MB |
| OffGallery environment | `C:\miniconda3\envs\OffGallery` | ~3.5 GB | ~7 GB |
| **AI Models** | **`OffGallery\Models\`** | **~10 GB** | **~10 GB** |
| Argos Translate | `%USERPROFILE%\.local\share\argos-translate` | ~92 MB | ~92 MB |
| Ollama + model | `%LOCALAPPDATA%\Ollama` | ~6 GB | ~6 GB |
| **Total** | | **~20 GB** | **~24 GB** |

### Linux

| Component | Location | CPU only | NVIDIA GPU (CUDA) |
|-----------|----------|----------|-------------------|
| Miniconda base | `~/miniconda3` | ~400 MB | ~400 MB |
| OffGallery environment | `~/miniconda3/envs/OffGallery` | ~3.5 GB | ~7 GB |
| **AI Models** | **`OffGallery/Models/`** | **~10 GB** | **~10 GB** |
| Argos Translate | `~/.local/share/argos-translate` | ~92 MB | ~92 MB |
| Ollama + model | `~/.ollama` | ~6 GB | ~6 GB |
| **Total** | | **~20 GB** | **~24 GB** |

### macOS

> CUDA is not available on macOS. Apple Silicon uses Metal/MPS (included in standard PyTorch, no additional overhead).

| Component | Location | Size |
|-----------|----------|------|
| Miniconda base | `~/miniconda3` | ~400 MB |
| OffGallery environment | `~/miniconda3/envs/OffGallery` | ~3.5 GB |
| **AI Models** | **`OffGallery/Models/`** | **~10 GB** |
| Argos Translate | `~/Library/Application Support/argos-translate` | ~92 MB |
| Ollama + model | `~/.ollama` | ~6 GB |
| **Total** | | **~20 GB** |

---

## Moving the AI Models to Another Drive

If the main drive does not have enough space, you can move the `Models/` folder to another drive after installation.

1. **Move the folder** `OffGallery/Models/` to the desired destination (e.g. `E:\MyModels\OffGallery`)
2. **Launch OffGallery** and go to the **Configuration** tab
3. In the **Paths & Database** section, **AI Models** field, enter the absolute path of the new location (e.g. `E:\MyModels\OffGallery`)
4. Click **Save**
5. Restart the app

> **Warning**: change the path only after physically moving the folder. If the path does not exist, OffGallery will consider the models missing and attempt to re-download them.

---

## Support

For problems or questions, consult the [documentation](../README.md) or open an issue on GitHub.
