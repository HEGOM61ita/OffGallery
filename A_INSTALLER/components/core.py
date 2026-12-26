"""
Download ed estrazione del codice sorgente di OffGallery da GitHub.
Gestisce installazione iniziale e aggiornamenti.
"""

from utils.lang import T
import io
import os
import shutil
import zipfile
from typing import Optional, Callable

from utils.download import download_file, download_text, ProgressCallback


# ---------------------------------------------------------------------------
# Costanti
# ---------------------------------------------------------------------------

GITHUB_USER    = "HEGOM61ita"
GITHUB_REPO    = "OffGallery"
GITHUB_BRANCH  = "main"

# URL ZIP del branch principale
ZIP_URL = (
    f"https://github.com/{GITHUB_USER}/{GITHUB_REPO}"
    f"/archive/refs/heads/{GITHUB_BRANCH}.zip"
)

# URL raw del file versione nel repo
VERSION_URL = (
    f"https://raw.githubusercontent.com/{GITHUB_USER}/{GITHUB_REPO}"
    f"/{GITHUB_BRANCH}/VERSION"
)

# Ultima release pubblicata: è l'unica fonte di un numero leggibile ("v1.0.27").
# Il file VERSION nel repo contiene il segnaposto "dev", uguale a ogni commit:
# confrontarlo con se stesso faceva concludere "nessun aggiornamento" per
# sempre, e dopo l'estrazione riscriveva "dev" sopra la versione installata.
RELEASE_API = (
    f"https://api.github.com/repos/{GITHUB_USER}/{GITHUB_REPO}"
    f"/releases/latest"
)

# Valori che nel file VERSION non identificano una build reale
_VERSION_SEGNAPOSTO = {"dev", "", "sconosciuta"}

# File locale dove viene salvata la versione installata
VERSION_FILE = "VERSION"

# Prefisso che GitHub aggiunge dentro lo ZIP (es. "OffGallery-main/")
_ZIP_PREFIX = f"{GITHUB_REPO}-{GITHUB_BRANCH}/"

# Cartelle e file da NON sovrascrivere durante un aggiornamento
# (contengono dati utente o configurazione locale)
_PRESERVE_ON_UPDATE = {
    "database/",
    "Models/",
    "INPUT/",
    "plugins/",
    "config.yaml",
    "config_new.yaml",
    "installer_state.json",
}


# ---------------------------------------------------------------------------
# Versioning
# ---------------------------------------------------------------------------

def installed_version(install_path: str) -> Optional[str]:
    """Legge la versione installata da VERSION nella cartella di installazione."""
    path = os.path.join(install_path, VERSION_FILE)
    if not os.path.isfile(path):
        return None
    try:
        return open(path, encoding="utf-8").read().strip()
    except OSError:
        return None


def _sha_del_tag(tag: str) -> Optional[str]:
    """SHA abbreviato del commit a cui punta un tag di release. None se offline."""
    try:
        import json
        url = (f"https://api.github.com/repos/{GITHUB_USER}/{GITHUB_REPO}"
               f"/commits/{tag}")
        return (json.loads(download_text(url)).get("sha") or "")[:7] or None
    except Exception:
        return None


def _stessa_versione(local: str, remote: str) -> bool:
    """
    True se le due stringhe indicano la stessa build.

    Le versioni installate prima della v1.0.28 contengono lo SHA del commit
    ("64e9555") mentre la versione remota è il tag ("v1.0.28"): un confronto
    testuale le vede sempre diverse e propone un aggiornamento già applicato.
    Si risolve il tag nel suo SHA e si confronta con quello.
    """
    if local == remote:
        return True
    if remote.startswith("v") and not local.startswith("v"):
        sha = _sha_del_tag(remote)
        if sha and (sha.startswith(local) or local.startswith(sha)):
            return True
    return False


def remote_version() -> Optional[str]:
    """
    Versione disponibile su GitHub: il tag dell'ultima release (es. "v1.0.27").
    Se le release non sono raggiungibili ripiega sul file VERSION del repo.
    None se offline o errore.
    """
    try:
        import json
        data = json.loads(download_text(RELEASE_API))
        tag = (data.get("tag_name") or "").strip()
        if tag:
            return tag
    except Exception:
        pass

    try:
        val = download_text(VERSION_URL).strip()
        # "dev" non è una versione: meglio ammettere di non sapere che
        # affermare il falso confrontando due segnaposto identici.
        return None if val in _VERSION_SEGNAPOSTO else val
    except Exception:
        return None


def update_available(install_path: str) -> Optional[str]:
    """
    Confronta versione installata con quella remota.
    Restituisce la versione remota se è diversa, None se uguale o non verificabile.

    Se la copia locale non è identificabile (VERSION = "dev", tipico di chi ha
    aggiornato a mano) l'aggiornamento va comunque proposto: non sappiamo cosa
    ci sia installato, e in dubbio è meglio riallinearlo che lasciarlo indietro.
    """
    remote = remote_version()
    if not remote:
        return None

    local = installed_version(install_path)
    if local is None or local in _VERSION_SEGNAPOSTO:
        return remote

    return None if _stessa_versione(local, remote) else remote


# ---------------------------------------------------------------------------
# Installazione e aggiornamento
# ---------------------------------------------------------------------------

def install_core(
    install_path: str,
    progress_cb:  Optional[ProgressCallback] = None,
    log_cb:       Optional[Callable]          = None,
) -> str:
    """
    Scarica ed estrae OffGallery in `install_path`.
    Se la cartella esiste già, fa un aggiornamento preservando i dati utente.

    Restituisce la versione installata.
    """
    is_update = _has_existing_install(install_path)
    action    = T("Aggiornamento") if is_update else T("Installazione")
    _log(log_cb, T('{0} OffGallery Core in: {1}').format(action, install_path))

    os.makedirs(install_path, exist_ok=True)

    # Download ZIP in memoria (evita file temporanei su disco)
    _log(log_cb, T('Download sorgente da GitHub ({0}/{1})...').format(GITHUB_USER, GITHUB_REPO))

    # Letta PRIMA dell'estrazione: subito dopo il download è la versione che
    # stiamo effettivamente installando.
    scaricata = remote_version()

    zip_path = os.path.join(install_path, ".core_download.zip")
    try:
        download_file(
            url=ZIP_URL,
            dest_path=zip_path,
            progress_cb=progress_cb,
        )
        _extract_zip(zip_path, install_path, is_update=is_update, log_cb=log_cb)
    finally:
        if os.path.isfile(zip_path):
            os.remove(zip_path)

    # Va fatto DOPO l'estrazione: lo zip contiene un VERSION con "dev" che
    # altrimenti cancella il numero reale. Senza questo il Manager mostrava
    # sempre "dev" e non rilevava mai un aggiornamento disponibile.
    _scrivi_versione(install_path, scaricata, log_cb)

    _ensure_plugins_dir(install_path, log_cb)

    version = installed_version(install_path) or "sconosciuta"
    _log(log_cb, T('OffGallery Core installato. Versione: {0}').format(version))
    return version


def _extract_zip(
    zip_path:     str,
    install_path: str,
    is_update:    bool,
    log_cb:       Optional[Callable],
):
    """
    Estrae il ZIP di GitHub in install_path, stripping il prefisso
    'OffGallery-main/' che GitHub aggiunge automaticamente.

    Durante un aggiornamento salta i file in _PRESERVE_ON_UPDATE.
    """
    with zipfile.ZipFile(zip_path, "r") as zf:
        members = zf.infolist()
        total   = len(members)

        for i, member in enumerate(members, 1):
            # Salta la cartella radice dello ZIP (OffGallery-main/)
            if member.filename == _ZIP_PREFIX:
                continue

            # Rimuovi il prefisso per ottenere il percorso relativo reale
            if not member.filename.startswith(_ZIP_PREFIX):
                continue
            rel_path = member.filename[len(_ZIP_PREFIX):]

            if not rel_path:
                continue

            # Durante aggiornamento: preserva dati utente
            if is_update and _should_preserve(rel_path):
                _log(log_cb, T('  preservato: {0}').format(rel_path))
                continue

            dest = os.path.join(install_path, rel_path)

            if member.is_dir():
                os.makedirs(dest, exist_ok=True)
            else:
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with zf.open(member) as src, open(dest, "wb") as out:
                    shutil.copyfileobj(src, out)

            if i % 50 == 0 or i == total:
                _log(log_cb, T('  estratti {0}/{1} file...').format(i, total))


# ---------------------------------------------------------------------------
# Verifica integrità
# ---------------------------------------------------------------------------

def verify_install(install_path: str) -> tuple[bool, list[str]]:
    """
    Verifica che i file essenziali di OffGallery siano presenti.
    Restituisce (ok, lista_file_mancanti).
    """
    required = [
        "gui_launcher.py",
        "gui",
        "utils",
        "installer",
        "VERSION",
    ]
    missing = [
        f for f in required
        if not os.path.exists(os.path.join(install_path, f))
    ]
    return len(missing) == 0, missing


# ---------------------------------------------------------------------------
# Punto di ingresso principale
# ---------------------------------------------------------------------------

def ensure_core(
    install_path: str,
    force_update: bool = False,
    progress_cb:  Optional[ProgressCallback] = None,
    log_cb:       Optional[Callable]          = None,
) -> dict:
    """
    Garantisce che il codice OffGallery sia installato e aggiornato.

    - Prima installazione: scarica e installa.
    - Se già presente e `force_update=False`: verifica integrità, non aggiorna.
    - Se già presente e `force_update=True`: aggiorna preservando dati utente.

    Restituisce un dict con:
        version:        str | None
        updated:        bool
        missing_files:  list[str]
        ok:             bool
    """
    result = {
        "version":       None,
        "updated":       False,
        "missing_files": [],
        "ok":            False,
    }

    has_install = _has_existing_install(install_path)

    if has_install and not force_update:
        ok, missing = verify_install(install_path)
        result["version"]       = installed_version(install_path)
        result["missing_files"] = missing
        result["ok"]            = ok
        if ok:
            _log(log_cb, T('OffGallery Core già presente (v{0}).').format(result['version']))
        else:
            _log(log_cb,
                 T('Installazione incompleta. File mancanti: {0}. Reinstallazione in corso...').format(missing))
            result["version"] = install_core(install_path, progress_cb, log_cb)
            result["updated"]  = True
            result["ok"]       = True
        return result

    result["version"] = install_core(install_path, progress_cb, log_cb)
    result["updated"] = True
    ok, missing       = verify_install(install_path)
    result["ok"]            = ok
    result["missing_files"] = missing
    return result


# ---------------------------------------------------------------------------
# Helper privati
# ---------------------------------------------------------------------------

def _scrivi_versione(install_path: str, versione: Optional[str],
                     log_cb: Optional[Callable]):
    """
    Registra in VERSION la release appena installata.

    Se la versione non è determinabile (offline) il file viene lasciato com'è
    dallo zip: meglio "dev" che un numero inventato.
    """
    if not versione or versione in _VERSION_SEGNAPOSTO:
        _log(log_cb, T('Versione remota non determinabile: VERSION non aggiornato.'))
        return
    try:
        with open(os.path.join(install_path, VERSION_FILE), "w",
                  encoding="utf-8") as f:
            f.write(versione + "\n")
    except OSError as e:
        _log(log_cb, T('Impossibile scrivere VERSION: {0}').format(e))


def _has_existing_install(install_path: str) -> bool:
    """True se gui_launcher.py esiste nella cartella — segno di installazione precedente."""
    return os.path.isfile(os.path.join(install_path, "gui_launcher.py"))


def _should_preserve(rel_path: str) -> bool:
    """True se il file/cartella non va sovrascritto durante un aggiornamento."""
    for pattern in _PRESERVE_ON_UPDATE:
        if rel_path == pattern or rel_path.startswith(pattern):
            return True
    return False


def _ensure_plugins_dir(install_path: str, log_cb: Optional[Callable]):
    """Crea plugins/ con un README se non esiste già (o è vuota)."""
    plugins_dir = os.path.join(install_path, "plugins")
    readme_path = os.path.join(plugins_dir, "README_plugins.txt")
    os.makedirs(plugins_dir, exist_ok=True)
    # Si scrive se manca o se e' la vecchia versione (plugin "via email",
    # indirizzo di esempio inesistente): istruzioni vere, in italiano e inglese.
    vecchio = False
    if os.path.isfile(readme_path):
        try:
            with open(readme_path, encoding="utf-8") as f:
                vecchio = "offgallery@example.com" in f.read()
        except OSError:
            vecchio = False
    if not os.path.isfile(readme_path) or vecchio:
        readme = (
            "PLUGIN OFFGALLERY\n"
            "=================\n\n"
            "Questa cartella contiene i plugin di OffGallery. Sono gratuiti e\n"
            "vengono rilevati da soli all'avvio dell'app.\n\n"
            "Installare o aggiornare un plugin:\n"
            "  - Windows e Linux: OffGallery Manager, sezione PLUGIN,\n"
            "    pulsante Installa o Reinstalla.\n"
            "  - macOS: i plugin sono gia' inclusi. Per aggiornarne uno scarica lo zip\n"
            "    da https://offgallery.app/features.html#plugin ed estrai la cartella\n"
            "    qui dentro, al posto di quella vecchia.\n"
            "  Poi riavvia OffGallery.\n\n"
            "Ogni plugin sta in una sottocartella con il proprio nome\n"
            "(es. plugins/llm_ollama/). I dati che scarica (mappe, elenchi di specie)\n"
            "restano nella sua cartella data/.\n\n"
            "Contatti: OffGallery.AI.info@gmail.com\n\n"
            "-----------------------------------------------------------------\n\n"
            "This folder holds the OffGallery plugins. They are free and are\n"
            "detected automatically when the app starts.\n\n"
            "Installing or updating a plugin:\n"
            "  - Windows and Linux: OffGallery Manager, PLUGINS section,\n"
            "    Install or Reinstall button.\n"
            "  - macOS: the plugins are already included. To update one, download\n"
            "    its zip from https://offgallery.app/en/features.html#plugin and\n"
            "    extract the folder here, replacing the old one.\n"
            "  Then restart OffGallery.\n\n"
            "Each plugin lives in a subfolder with its own name\n"
            "(e.g. plugins/llm_ollama/). The data it downloads (maps, species lists)\n"
            "stays in its data/ folder.\n\n"
            "Contact: OffGallery.AI.info@gmail.com\n"
        )
        with open(readme_path, "w", encoding="utf-8") as f:
            f.write(readme)
        _log(log_cb, T('Cartella plugins/ creata.'))


def _log(cb: Optional[Callable], msg: str):
    if cb:
        cb(msg)
