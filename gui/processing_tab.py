"""
Processing Tab - VERSIONE DEFINITIVA E CORRETTA
Risolve tutti i problemi di mapping XMP e embedding generation
Configurazione database path corretta e processing garantito
OTTIMIZZATO: Cache thumbnail + LLM parallele per performance migliori
"""

import yaml
import sys
import subprocess
from pathlib import Path
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGroupBox, QGridLayout,
    QLabel, QPushButton, QProgressBar, QTextEdit,
    QMessageBox, QDialog, QScrollArea, QApplication,
    QCheckBox, QRadioButton, QButtonGroup, QSpinBox, QFileDialog, QLineEdit
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QTimer
from PyQt6.QtGui import QFont
from datetime import datetime
import time
import json
import threading
import queue

import logging

from utils.paths import get_app_dir, canonical_filepath
from utils.tag_utils import normalize_tags, merge_tags_json
from catalog_readers.lightroom_reader import LightroomCatalogReader
from i18n import t, current_language
from gui.ui_utils import fit_group_title

logger = logging.getLogger(__name__)


class PhotoBarrier:
    """Barriera per-foto: raccoglie i done() dei thread modello attivi.
    Quando tutti i modelli non-LLM hanno finito una foto:
      - libera il thumbnail RAM (LLM usa sempre disco)
      - accoda in llm_queue se LLM è attivo
      - rimuove la voce da prep_cache se LLM non è attivo (ultimo modello in assoluto)
    Il thread LLM, essendo sempre l'ultimo, rimuove la voce da prep_cache al termine.

    Ogni foto ha la sua istanza PhotoBarrier, creata da ExifTool e
    passata alle code insieme al path immagine.
    """

    __slots__ = ('_pending', '_lock', '_llm_queue', '_image_path', '_prep_cache')

    def __init__(self, modelli_attivi, llm_queue, image_path, prep_cache):
        self._pending    = set(modelli_attivi)   # modelli che devono ancora chiamare done()
        self._lock       = threading.Lock()
        self._llm_queue  = llm_queue             # None se LLM non attivo
        self._image_path = image_path
        self._prep_cache = prep_cache

    def done(self, modello):
        """Chiamato da un thread modello al termine dell'elaborazione della foto.
        L'ultimo modello non-LLM libera il thumbnail RAM e conclude la sessione per
        questa foto: accoda in llm_queue se attivo, altrimenti rimuove da prep_cache.
        """
        with self._lock:
            self._pending.discard(modello)
            if not self._pending:
                # Chiave = percorso completo: nomi file duplicati in sotto-cartelle
                # diverse non devono collidere in prep_cache
                pkey = str(self._image_path)
                prep = self._prep_cache.get(pkey)
                if prep is not None:
                    prep['thumbnail'] = None  # LLM usa disco: libera PIL Image dalla RAM
                if self._llm_queue is not None:
                    self._llm_queue.put(self._image_path)
                else:
                    # LLM non attivo: questo è l'ultimo modello in assoluto → pulizia completa
                    self._prep_cache.pop(pkey, None)


class DiskThumbRef:
    """Reference counter per thumbnail JPEG su disco usata da modelli lenti (LLM, MUSIQ su CPU).

    Creata durante la prep con count = numero di modelli lenti che useranno il file.
    Ogni modello chiama release() al termine — l'ultimo cancella automaticamente il file.
    """

    __slots__ = ('path', '_count', '_lock')

    def __init__(self, path, count: int):
        self.path   = path   # Path al JPEG su disco
        self._count = count
        self._lock  = threading.Lock()

    def release(self):
        """Decrementa il contatore; se arriva a 0 cancella il file disco."""
        with self._lock:
            self._count -= 1
            if self._count <= 0:
                try:
                    self.path.unlink(missing_ok=True)
                except Exception:
                    pass


def _plugin_accetta_opzione(entry_path, opzione: str) -> bool:
    """Dice se lo script di un plugin dichiara una certa opzione da riga di comando.

    OffGallery passa --offgallery-config solo a chi lo capisce: i plugin che
    non lo dichiarano uscivano con "unrecognized arguments" senza fare nulla
    (NaturArea e Meteo, log del 01/09/2026). Si legge il sorgente invece di
    tenere un elenco a mano, che si disallineerebbe al primo plugin nuovo.

    In caso di dubbio si risponde False: non passare un'opzione fa perdere una
    rifinitura, passarla a chi non la vuole impedisce al plugin di partire.
    """
    try:
        testo = Path(entry_path).read_text(encoding="utf-8", errors="ignore")
    except OSError:
        logger.debug("Sorgente del plugin non leggibile: %s", entry_path, exc_info=True)
        return False
    # Cercata dentro add_argument, non nel sorgente intero: la stringa puo'
    # comparire in un commento e darebbe un falso positivo.
    import re as _re
    schema = _re.compile(
        r"add_argument\s*\(\s*[^)]*?['\"]" + _re.escape(opzione) + r"['\"]", _re.S)
    return bool(schema.search(testo))


class ProcessingWorker(QThread):
    """Worker thread per processing immagini — ARCHITETTURA THREAD PER MODELLO

    Flusso:
      Fase 0 (ExifTool thread): lettura unica da USB in RAM → file temp su SSD locale →
        EXIF + geo + hash + thumbnail in parallelo → DB INSERT → distribuisce
        (image_path, PhotoBarrier) nella coda di ogni modello attivo.

      Fase 1 (thread per-modello): ogni modello attivo ha il proprio thread e Queue
        con backpressure (maxsize calcolato su budget RAM 1 GB).
        Thread attivi: CLIP, DINOv2, Aesthetic, MUSIQ, BioCLIP (solo se abilitati).
        Ogni thread chiama barrier.done() al termine → quando tutti i thread hanno
        finito una foto, la foto viene accodata automaticamente per LLM.

      Fase 2 (LLM thread): consuma dalla llm_queue, genera tags/descrizione/titolo.
        Attivato solo se almeno uno tra tags/descrizione/titolo è abilitato.
        LLM legge bioclip_taxonomy dal DB — nessuna dipendenza in memoria con BioCLIP.

    Sincronizzazione:
      - db_lock: Lock per serializzare scritture DB
      - model_queues: dict model_key → Queue(maxsize=M) con backpressure naturale
      - llm_queue: Queue alimentata da PhotoBarrier quando tutti i modelli sono done
      - bioclip_results + bioclip_lock: contesto BioCLIP per LLM (in memoria)
      - is_running / is_paused: controllati da tutti i thread
    """

    # Segnali (emessi solo dal QThread principale o con Qt.QueuedConnection implicita)
    progress = pyqtSignal(int, int)  # current, total (fase prep)
    model_progress = pyqtSignal(str, int, int)  # model_key, current, total
    log_message = pyqtSignal(str, str)  # message, level
    stats_update = pyqtSignal(dict)  # statistiche live
    finished = pyqtSignal(dict)  # statistiche finali
    plugin_progress = pyqtSignal(str, int, int)  # plugin_id, current, total
    critical_gpu_error = pyqtSignal(str, str)  # model_key, messaggio errore
    models_unavailable = pyqtSignal(list)  # modelli selezionati ma non caricati

    def __init__(self, config_path, input_directory, embedding_gen=None, options=None,
                 include_subdirs=False, image_list=None, pre_llm_plugins=None,
                 pre_bioclip_plugins=None):
        super().__init__()
        self.config_path = config_path
        self.input_directory = Path(input_directory) if input_directory else None
        self.embedding_gen = embedding_gen
        self.options = options or {}
        self.include_subdirs = include_subdirs
        self.image_list = image_list
        self.pre_llm_plugins = list(pre_llm_plugins or [])
        self.pre_bioclip_plugins = list(pre_bioclip_plugins or [])
        self._pre_llm_plugins_ran = False  # True se eseguiti dentro il worker
        self.is_running = True
        self.is_paused = False
        self._gpu_error_reported = False  # evita emit multipli da thread concorrenti
        # Sincronizzazione multi-thread
        self._db_lock = threading.Lock()
        self._stats_lock = threading.Lock()
        self._model_threads = []  # riferimenti ai thread modello attivi
        # Throttle segnali progresso: dizionario model_key → timestamp ultimo emit
        # Evita di inondare la coda eventi Qt con migliaia di segnali per-foto
        self._progress_last_emit = {}
        self._progress_throttle_lock = threading.Lock()
        self._PROGRESS_INTERVAL_EXIFTOOL = 0.5   # ExifTool: aggiorna counter visibile
        self._PROGRESS_INTERVAL_MODEL    = 1.0   # modelli AI: aggiorna solo barre (meno urgente)
        # Executor di inferenza persistenti, uno per modello (vedi _get_infer_pool)
        self._infer_pools = {}
        self._infer_pools_lock = threading.Lock()

    def _get_infer_pool(self, chiave):
        """Executor a un solo thread, creato una volta e riusato per tutte le foto.

        Prima ogni inferenza apriva un ThreadPoolExecutor nuovo, quindi un
        thread nuovo per ogni foto. Con i modelli su CPU (MUSIQ, Aesthetic,
        BioCLIP) torch alloca buffer per-thread (OpenMP/oneDNN) che non vengono
        rilasciati alla morte del thread: il commit del processo cresceva di
        circa 36 MB per foto (misurato: MUSIQ 17.6, Aesthetic 9.3, BioCLIP 9.5)
        fino a esaurire la memoria virtuale. Con un thread persistente la
        crescita misurata e' zero.
        """
        from concurrent.futures import ThreadPoolExecutor
        with self._infer_pools_lock:
            pool = self._infer_pools.get(chiave)
            if pool is None:
                pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"infer_{chiave}")
                self._infer_pools[chiave] = pool
            return pool

    def _reset_infer_pool(self, chiave):
        """Scarta l'executor dopo un timeout: il thread bloccato resta suo e il
        prossimo giro ne riceve uno nuovo (evita di accodare dietro un'inferenza ferma)."""
        with self._infer_pools_lock:
            pool = self._infer_pools.pop(chiave, None)
        if pool is not None:
            pool.shutdown(wait=False)

    def _shutdown_infer_pools(self):
        """Chiude tutti gli executor di inferenza a fine elaborazione."""
        with self._infer_pools_lock:
            pools = list(self._infer_pools.values())
            self._infer_pools.clear()
        for pool in pools:
            pool.shutdown(wait=False)

    def _avvisa_altro_percorso(self, n):
        """Segnala le foto già in archivio trovate in un'altra cartella.

        Possono essere copie oppure foto spostate: OffGallery non lo può sapere e
        non cambia il percorso da sola, dice all'utente come farlo.
        """
        if n:
            self.log_message.emit(t("processing.log.other_path", n=n), "warning")

    def _wait_if_paused(self):
        """Attende se in pausa. Ritorna True se si può continuare, False se stoppato."""
        while self.is_paused and self.is_running:
            time.sleep(0.1)
        return self.is_running

    def _emit_progress_throttled(self, model_key, current, total):
        """Emette model_progress con throttle temporale per ridurre il carico sulla GUI.

        ExifTool: 0.5s di intervallo (aggiorna counter visibile).
        Modelli AI: 1.0s di intervallo (aggiorna solo barre, meno urgente).
        Emette sempre all'ultimo elemento.
        """
        is_last = (current >= total and total > 0)
        interval = (self._PROGRESS_INTERVAL_EXIFTOOL if model_key == 'exiftool'
                    else self._PROGRESS_INTERVAL_MODEL)
        now = time.monotonic()
        with self._progress_throttle_lock:
            last = self._progress_last_emit.get(model_key, 0.0)
            should_emit = is_last or (now - last >= interval)
            if should_emit:
                self._progress_last_emit[model_key] = now
        if should_emit:
            self.model_progress.emit(model_key, current, total)

    def _is_model_on_gpu(self, emb_gen, model_key):
        """Verifica se un modello è allocato su GPU (qualsiasi backend: cuda, mps, directml)."""
        try:
            device = emb_gen._device_for(model_key)
            return str(device) != 'cpu'
        except Exception:
            return False

    # ─────────────────────────────────────────────────────────────
    # RUN — Orchestratore principale
    # ─────────────────────────────────────────────────────────────
    def run(self):
        """Fase 0 (prep sequenziale) + Fase 1 (modelli paralleli)"""
        try:
            import sys
            sys.path.insert(0, str(get_app_dir()))

            from db_manager_new import DatabaseManager
            from raw_processor import RAWProcessor
            from embedding_generator import EmbeddingGenerator

            # === CARICAMENTO CONFIG ===
            with open(self.config_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)

            self.log_message.emit("🔧 Config caricato", "info")

            db_path = config['paths']['database']
            db_path_obj = Path(db_path)
            if not db_path_obj.parent.exists():
                db_path_obj.parent.mkdir(parents=True, exist_ok=True)

            db_manager = DatabaseManager(db_path)
            raw_processor = RAWProcessor(config)

            # === EMBEDDING GENERATOR ===
            embedding_enabled = config.get('embedding', {}).get('enabled', False)
            embedding_generator = None

            # Configurazione LLM dal YAML
            llm_auto_import = config.get('embedding', {}).get('models', {}).get('llm_vision', {}).get('auto_import', {})
            llm_gen_config = {
                'tags': {
                    'enabled': llm_auto_import.get('tags', {}).get('enabled', False),
                    'overwrite': llm_auto_import.get('tags', {}).get('overwrite', False),
                    'max': llm_auto_import.get('tags', {}).get('max_tags', 10),
                },
                'description': {
                    'enabled': llm_auto_import.get('description', {}).get('enabled', False),
                    'overwrite': llm_auto_import.get('description', {}).get('overwrite', False),
                    'max': llm_auto_import.get('description', {}).get('max_words', 100),
                },
                'title': {
                    'enabled': llm_auto_import.get('title', {}).get('enabled', False),
                    'overwrite': llm_auto_import.get('title', {}).get('overwrite', False),
                    'max': llm_auto_import.get('title', {}).get('max_words', 5),
                },
            }

            # Log configurazione LLM
            gen_items = []
            for k, cfg in llm_gen_config.items():
                if cfg['enabled']:
                    gen_items.append(f"{k} (max:{cfg['max']}, sovr:{cfg['overwrite']})")
            if gen_items:
                self.log_message.emit(f"🤖 LLM Auto-import attivo: {', '.join(gen_items)}", "info")
            else:
                self.log_message.emit("🤖 LLM Auto-import: disabilitato", "info")

            models_status = {}  # disponibilità reale dei modelli

            if embedding_enabled:
                if self.embedding_gen:
                    self.log_message.emit("🧠 Utilizzo EmbeddingGenerator già inizializzato", "info")
                    embedding_generator = self.embedding_gen
                else:
                    self.log_message.emit("🧠 Inizializzazione EmbeddingGenerator...", "info")
                    embedding_generator = EmbeddingGenerator(config)

                models_status = embedding_generator.test_models()
                for model_name, available in models_status.items():
                    status = "[✓ OK]" if available else "[❌ NO]"
                    self.log_message.emit(f"  {status} {model_name.upper()}", "info")

                if not any(models_status.values()):
                    self.log_message.emit("⚠️ Nessun modello AI disponibile - processing senza embedding", "warning")
                    embedding_generator = None
                    embedding_enabled = False
            else:
                self.log_message.emit("➡️ Embedding disabilitato nel config", "info")

            # === GEO ENRICHER: plugin o builtin ===
            # Se è presente e abilitato un plugin con plugin_type='geo_enricher',
            # viene usato al posto del builtin. Nessun flag esplicito: basta controllare
            # la presenza del manifest e lo stato della checkbox in processing tab.
            _geo_plugin = None
            _geo_plugin_cfg = {}
            try:
                _plugins_dir = get_app_dir() / 'plugins'
                for _manifest_path in _plugins_dir.glob('*/manifest.json'):
                    try:
                        with open(_manifest_path, 'r', encoding='utf-8') as _f:
                            _m = json.load(_f)
                        if _m.get('plugin_type') == 'geo_enricher' and _m.get('replaces_builtin') == 'geo_enricher':
                            _plugin_id = _m.get('id', '')
                            _plugin_cfg_path = _manifest_path.parent / 'config.json'
                            if _plugin_cfg_path.exists():
                                with open(_plugin_cfg_path, 'r', encoding='utf-8') as _f:
                                    _geo_plugin_cfg = json.load(_f)
                            # Carica il plugin tramite importlib
                            import importlib.util as _ilu
                            _core_file = _manifest_path.parent / f"{_plugin_id}.py"
                            if _core_file.exists():
                                _spec = _ilu.spec_from_file_location(f"{_plugin_id}_geo", str(_core_file))
                                _mod = _ilu.module_from_spec(_spec)
                                _spec.loader.exec_module(_mod)
                                if hasattr(_mod, 'GeoNamesEnricher'):
                                    _geo_plugin = _mod.GeoNamesEnricher(_geo_plugin_cfg)
                                    if _geo_plugin.is_ready():
                                        _only_no_gps = _geo_plugin_cfg.get('only_no_gps', False)
                                        _mode_label = "Solo no-GPS" if _only_no_gps else "Solo GPS"
                                        self.log_message.emit(f"🌍 Geo enricher: plugin {_plugin_id} attivo [{_mode_label}]", "info")
                                    else:
                                        self.log_message.emit(f"⚠️ Plugin {_plugin_id} non pronto (DB mancante?) — fallback builtin", "warning")
                                        _geo_plugin = None
                            break
                    except Exception as _e:
                        logger.debug(f"Errore caricamento plugin geo_enricher: {_e}")
            except Exception as _e:
                logger.debug(f"Errore scan plugin geo_enricher: {_e}")

            # === SCANSIONE IMMAGINI ===
            supported_formats = config.get('image_processing', {}).get('supported_formats', [])
            if not supported_formats:
                self.log_message.emit("❌ Nessun formato supportato configurato", "error")
                self.finished.emit({'total': 0, 'processed': 0, 'errors': 1})
                return

            if self.image_list is not None:
                all_images = list(self.image_list)
                self.log_message.emit(f"📋 Sorgente: catalogo — {len(all_images)} immagini", "info")
            else:
                input_dir = self.input_directory
                if not input_dir or not input_dir.exists():
                    self.log_message.emit(f"❌ Directory input non trovata: {input_dir}", "error")
                    self.finished.emit({'total': 0, 'processed': 0, 'errors': 1})
                    return
                all_images = []
                seen_files = set()
                for ext in supported_formats:
                    for pattern in [f"*{ext}", f"*{ext.upper()}"]:
                        found = input_dir.rglob(pattern) if self.include_subdirs else input_dir.glob(pattern)
                        for fp in found:
                            if fp.name.startswith('.'):
                                continue
                            dk = str(fp).lower() if self.include_subdirs else fp.name.lower()
                            if dk not in seen_files:
                                seen_files.add(dk)
                                all_images.append(fp)

            if not all_images:
                self.log_message.emit("⚠️ Nessuna immagine trovata nella directory input", "warning")
                self.finished.emit({'total': 0, 'processed': 0, 'errors': 0})
                return

            self.log_message.emit(f"🔍 Trovate {len(all_images)} immagini uniche", "info")

            # === STEPS RICHIESTI — usati da reprocess_all per smart-skip ===
            # (db_field, overwrite): un'immagine entra in coda solo se almeno
            # uno step ha overwrite=True oppure il suo campo è assente nel DB.
            _required_steps = []
            _emb_flags_early = self.options.get('embedding_model_flags', {})
            for _mk, _dbf in [('clip', 'clip_embedding'), ('dinov2', 'dinov2_embedding'),
                               ('bioclip', 'bioclip_taxonomy'), ('aesthetic', 'aesthetic_score'),
                               ('technical', 'technical_score')]:
                _fl = _emb_flags_early.get(_mk, {})
                if _fl.get('active', False):
                    _required_steps.append((_dbf, bool(_fl.get('overwrite', False))))
            for _llm_key, _llm_field in [('tags', 'llm_tags'),
                                          ('description', 'description'),
                                          ('title', 'title')]:
                if llm_gen_config[_llm_key]['enabled']:
                    _required_steps.append((_llm_field, bool(llm_gen_config[_llm_key]['overwrite'])))
            # Il geo_enricher non entra negli step per campo: i suoi campi di
            # uscita (gps_*, geo_hierarchy) restano NULL su tutte le foto senza
            # GPS, che risulterebbero "incomplete" per sempre e rientrerebbero
            # in coda a ogni "Completa" (22.174 foto su 22.581 nel DB reale).
            # Serve davvero solo dove c'è un GPS ma manca la gerarchia.
            _geo_check = False
            for _p in self.pre_llm_plugins:
                if _p.get('plugin_type') == 'geo_enricher':
                    _geo_check = True
                    continue
                for _f in _p.get('output_fields', []):
                    _required_steps.append((_f, False))

            # === FILTRO MODALITÀ ===
            processing_mode = self.options.get('processing_mode', 'new_only')

            # Bulk pre-check per reprocess_all: una sola query SQL evita I/O
            # su immagini già complete per tutti gli step selezionati.
            _fields_bulk = {}
            if processing_mode == 'reprocess_all' and (_required_steps or _geo_check):
                _all_fpaths = [str(p) for p in all_images]
                _check_fields = list(dict.fromkeys(f for f, _ in _required_steps))
                if _geo_check:
                    _check_fields += [f for f in ('gps_latitude', 'geo_hierarchy')
                                      if f not in _check_fields]
                _fields_bulk = db_manager.get_fields_presence_bulk(_all_fpaths, _check_fields)

            images_to_process = []
            for image_path in all_images:
                should = False
                _fpath_str = str(image_path)
                if processing_mode == 'new_only':
                    should = not db_manager.filepath_exists(_fpath_str)
                elif processing_mode == 'reprocess_all':
                    if not _required_steps and not _geo_check:
                        should = True  # nessun step attivo: processa comunque
                    elif _fpath_str not in _fields_bulk:
                        should = True  # non in DB: immagine nuova
                    else:
                        _ai = _fields_bulk[_fpath_str]
                        should = any(
                            overwrite or not _ai.get(db_field, False)
                            for db_field, overwrite in _required_steps
                        )
                        # Geo: solo se c'è un GPS ma la gerarchia è ancora vuota
                        if not should and _geo_check:
                            should = bool(_ai.get('gps_latitude', False)
                                          and not _ai.get('geo_hierarchy', False))
                elif processing_mode == 'new_plus_errors':
                    has_err = db_manager.had_processing_errors(_fpath_str)
                    should = not db_manager.filepath_exists(_fpath_str) or has_err
                if should:
                    images_to_process.append(image_path)

            total_to_process = len(images_to_process)
            skipped_count = len(all_images) - total_to_process

            if skipped_count > 0:
                self.log_message.emit(f"⏭️ {skipped_count} già processate, {total_to_process} da elaborare", "info")
            if total_to_process == 0:
                self.log_message.emit("✅ Tutte le immagini sono già state processate", "info")
                self.finished.emit({'total': len(all_images), 'processed': len(all_images),
                                    'errors': 0, 'skipped_existing': len(all_images)})
                return

            # Stats thread-safe
            stats = {
                'total': len(all_images), 'processed': 0, 'success': 0,
                'errors': 0, 'with_embedding': 0, 'with_tags': 0,
                'skipped_existing': skipped_count,
                # Già in archivio ma trovate in un'altra cartella (vedi _prep_image)
                'altro_percorso': 0,
                # Contatori per-modello
                'clip': 0, 'dinov2': 0, 'aesthetic': 0, 'technical': 0,
                'bioclip': 0, 'llm_tags': 0, 'llm_desc': 0, 'llm_title': 0,
                'geospecies_skipped_no_gps': 0,
                # Lista ID immagini processate in questo import (per plugin post-import)
                'processed_ids': [],
                # File con timeout inferenza per-modello (fname → set di modelli)
                'model_timeouts': {},
            }
            start_time = time.time()

            emb_flags = self.options.get('embedding_model_flags', {})

            # Dizionario condiviso: filename → dict prep (thumbnail PIL in RAM)
            prep_cache = {}

            # Directory temp per file temporanei (SSD locale, configurabile)
            _temp_cache_dir_cfg = config.get('paths', {}).get('temp_cache_dir', None)
            if _temp_cache_dir_cfg:
                _temp_dir = Path(_temp_cache_dir_cfg)
                if not _temp_dir.is_absolute():
                    _temp_dir = get_app_dir() / _temp_dir
                _temp_dir.mkdir(parents=True, exist_ok=True)
            else:
                _temp_dir = None  # tempfile usa cartella di sistema

            # ─── CONFIGURAZIONE MODELLI ATTIVI ───
            _models_avail = models_status if embedding_enabled else {}
            _avail_map = {
                'clip':      _models_avail.get('clip', False),
                'dinov2':    _models_avail.get('dinov2', False),
                'aesthetic': _models_avail.get('aesthetic', False),
                'technical': _models_avail.get('musiq', False),
                'bioclip':   _models_avail.get('bioclip', False),
            }

            # Avvisa modelli selezionati ma non disponibili
            _non_caricati = []
            for _mk in ('clip', 'dinov2', 'aesthetic', 'technical', 'bioclip'):
                if emb_flags.get(_mk, {}).get('active', False) and not _avail_map.get(_mk, False):
                    self.log_message.emit(
                        f"⚠️ {_mk.upper()} selezionato ma non caricato — saltato", "warning")
                    _non_caricati.append(_mk)

            # Un modello selezionato che non parte lascia il lavoro incompleto in
            # silenzio: la sua barra resta a zero e nessuno se ne accorge finché
            # la ricerca non restituisce nulla. Va detto a schermo, non solo nel log.
            if _non_caricati:
                self.models_unavailable.emit(_non_caricati)

            # Modelli embedding attivi (escluso BioCLIP che ha thread dedicato)
            _EMB_MODELS = [
                ('clip',      'clip_embedding',   lambda t, eg=embedding_generator: eg._generate_clip_embedding_batch(t),    True),
                ('dinov2',    'dinov2_embedding',  lambda t, eg=embedding_generator: eg._generate_dinov2_embedding_batch(t),  True),
                ('aesthetic', 'aesthetic_score',   lambda t, eg=embedding_generator: eg._generate_aesthetic_score_batch(t),  False),
                ('technical', 'technical_score',   lambda t, eg=embedding_generator: eg._generate_musiq_score_batch(t),      False),
            ]
            active_emb_models = [
                (mk, db_field, fn, is_emb, emb_flags.get(mk, {}).get('disk_queue', False))
                for mk, db_field, fn, is_emb in _EMB_MODELS
                if (emb_flags.get(mk, {}).get('active', False)
                    and _avail_map.get(mk, False)
                    and embedding_enabled
                    and embedding_generator is not None)
            ]

            bioclip_active = (emb_flags.get('bioclip', {}).get('active', False)
                              and embedding_enabled and embedding_generator is not None
                              and _avail_map.get('bioclip', False))
            bioclip_use_disk = emb_flags.get('bioclip', {}).get('disk_queue', False)

            llm_active = bool(llm_gen_config.get('tags', {}).get('enabled') or
                              llm_gen_config.get('description', {}).get('enabled') or
                              llm_gen_config.get('title', {}).get('enabled'))

            # Conta modelli che usano thumbnail da disco (DiskThumbRef)
            _disk_consumers = sum(1 for *_, use_disk in active_emb_models if use_disk)
            if bioclip_active and bioclip_use_disk:
                _disk_consumers += 1
            if llm_active:
                _disk_consumers += 1  # LLM usa sempre disco (disk_queue: true)

            # Generatore per LLM (può essere indipendente dai modelli embedding)
            llm_generator = None
            if llm_active:
                llm_generator = embedding_generator or self.embedding_gen
                if llm_generator is None:
                    self.log_message.emit("🧠 Inizializzazione EmbeddingGenerator per LLM...", "info")
                    llm_generator = EmbeddingGenerator(config, initialization_mode='llm_only')

            model_total = len(images_to_process)

            # ─── CALCOLO BACKPRESSURE QUEUE ───
            # Budget: 1 GB di preview in volo contemporaneamente.
            # Ogni immagine in coda occupa circa max_preview_mb MB.
            _PREVIEW_MB = {
                'clip': 0.6, 'dinov2': 0.6, 'aesthetic': 0.25,
                'technical': 0.6, 'bioclip': 0.33, 'llm': 2.4,
            }
            _modelli_queued = (
                [mk for mk, *_ in active_emb_models]
                + (['bioclip'] if bioclip_active else [])
            )
            if _modelli_queued:
                _max_preview_mb = max(_PREVIEW_MB.get(m, 0.6) for m in _modelli_queued)
                _n_code = len(_modelli_queued)
                import math
                _QUEUE_MAXSIZE = max(4, math.floor(1024 / (_max_preview_mb * _n_code)))
            else:
                _QUEUE_MAXSIZE = 32  # solo LLM o nessun modello

            # ─── CODE PER OGNI MODELLO ───
            # model_queues: dict model_key → Queue(maxsize)
            # Ogni elemento: (image_path, PhotoBarrier) oppure None (sentinella)
            model_queues = {}
            for mk, *_ in active_emb_models:
                model_queues[mk] = queue.Queue(maxsize=_QUEUE_MAXSIZE)
            if bioclip_active:
                model_queues['bioclip'] = queue.Queue(maxsize=_QUEUE_MAXSIZE)

            # Coda LLM: alimentata da PhotoBarrier quando tutti i modelli attivi
            # hanno finito la foto. Se nessun modello attivo → ExifTool accoda direttamente.
            llm_queue = queue.Queue()

            # Contesto BioCLIP per LLM (in memoria)
            bioclip_results = {}
            bioclip_lock    = threading.Lock()

            # Modelli che partecipano alla barrier (tutti eccetto LLM)
            _barrier_modelli = list(model_queues.keys())  # es. ['clip','dinov2','bioclip']

            # ─── EVENTO PRE-LLM ───
            # I plugin pre_llm girano in parallelo agli embedding, avviandosi appena
            # ExifTool finisce (tutti i record DB esistono). L'LLM attende pre_llm_done
            # prima di processare la prima immagine — le immagini si accumulano in llm_queue.
            # GeoNames (geo_enricher) gira sempre, anche senza LLM attivo
            has_pre_llm = bool(self.pre_llm_plugins)
            pre_llm_done = threading.Event()
            if not has_pre_llm:
                pre_llm_done.set()  # nessun plugin → LLM parte libero

            # ─── EVENTO MODELLI-DONE ───
            # LLM aspetta che tutti i thread embedding (CLIP, DINOv2, Aesthetic, MUSIQ,
            # BioCLIP) abbiano finito prima di iniziare. Su GPU unificata (MPS) e su
            # sistemi con GPU singola condivisa, i modelli si contendono lo stesso
            # scheduler — girare LLM in parallelo li degrada entrambi.
            models_done_event = threading.Event()

            # ─── AVVIO THREAD ───
            _pre_llm_label = f" + {len(self.pre_llm_plugins)} Plugin Pre-LLM" if has_pre_llm else ""
            self.log_message.emit("═" * 50, "info")
            _thread_labels = [mk.upper() for mk in _barrier_modelli] + (['LLM'] if llm_active else [])
            self.log_message.emit(
                f"Avvio thread: ExifTool + {', '.join(_thread_labels) if _thread_labels else 'nessun modello'}{_pre_llm_label}",
                "info")
            self.log_message.emit("═" * 50, "info")

            model_threads = []

            # Thread per ogni modello embedding (CLIP, DINOv2, Aesthetic, MUSIQ)
            for mk, db_field, infer_fn, is_emb, use_disk in active_emb_models:
                t = threading.Thread(
                    target=self._thread_model_worker,
                    args=(mk, db_field, infer_fn, is_emb,
                          model_queues[mk], prep_cache,
                          embedding_generator, db_manager,
                          emb_flags, stats, model_total, processing_mode, use_disk),
                    name=f"model-{mk}", daemon=True
                )
                model_threads.append(t)
                self.log_message.emit(f"🚀 Thread {mk.upper()} pronto", "info")

            # Thread BioCLIP (separato — produce anche contesto per LLM)
            if bioclip_active:
                t = threading.Thread(
                    target=self._thread_bioclip_worker,
                    args=(model_queues['bioclip'], prep_cache,
                          embedding_generator, db_manager,
                          emb_flags, stats, model_total, processing_mode,
                          bioclip_results, bioclip_lock, bioclip_use_disk),
                    name="model-bioclip", daemon=True
                )
                model_threads.append(t)
                self.log_message.emit("🚀 Thread BioCLIP pronto", "info")

            # Thread LLM Vision
            if llm_active and llm_generator is not None:
                t = threading.Thread(
                    target=self._thread_llm,
                    args=(prep_cache, llm_generator, db_manager,
                          llm_gen_config, stats, model_total,
                          bioclip_results, bioclip_lock, llm_queue,
                          pre_llm_done if has_pre_llm else None,
                          models_done_event),
                    name="model-llm", daemon=True
                )
                model_threads.append(t)
                self.log_message.emit("🚀 Thread LLM pronto (attende completamento modelli embedding)", "info")

            # Thread ExifTool (produttore — ultimo perché usa model_queues e llm_queue)
            exif_thread = threading.Thread(
                target=self._thread_exiftool,
                args=(images_to_process, prep_cache,
                      raw_processor, config, db_manager,
                      processing_mode, emb_flags, llm_gen_config,
                      stats, total_to_process,
                      model_queues, _barrier_modelli, llm_queue, llm_active,
                      _temp_dir, _disk_consumers),
                kwargs={'geo_plugin': _geo_plugin, 'geo_plugin_cfg': _geo_plugin_cfg},
                name="model-exiftool", daemon=True
            )
            model_threads.append(exif_thread)
            self.log_message.emit(f"🚀 Thread ExifTool pronto ({total_to_process} immagini)", "info")

            self._model_threads = model_threads

            # Avvia i thread modello prima di ExifTool (si bloccheranno sulla Queue vuota)
            for t in model_threads:
                if t.name != "model-exiftool":
                    t.start()

            # ExifTool parte per primo e alimenta le code con backpressure naturale
            exif_thread.start()

            # Watcher pre_llm: parte appena ExifTool finisce (tutti i record DB esistono)
            # ed esegue i plugin pre_llm in parallelo agli embedding.
            # Plugin con run_condition='bioclip_not_null' attendono anche il join di BioCLIP.
            # L'LLM thread aspetta pre_llm_done prima di processare la prima immagine.
            if has_pre_llm:
                _db_path_for_plugins = db_path
                _bioclip_thread = next(
                    (t for t in model_threads if t.name == "model-bioclip"), None
                )
                # Separa plugin indipendenti da BioCLIP da quelli che ne dipendono
                _plugins_no_bioclip = [
                    p for p in self.pre_llm_plugins
                    if p.get('run_condition') != 'bioclip_not_null'
                ]
                _plugins_bioclip = [
                    p for p in self.pre_llm_plugins
                    if p.get('run_condition') == 'bioclip_not_null'
                ]

                def _pre_llm_watcher():
                    exif_thread.join()
                    if not self.is_running:
                        pre_llm_done.set()
                        return
                    ids = list(stats.get('processed_ids', []))
                    # Solo foto già in archivio con un altro percorso: senza ID i
                    # plugin lavorerebbero su tutto l'archivio
                    if not ids and stats['altro_percorso']:
                        pre_llm_done.set()
                        return

                    # Fase A: plugin indipendenti da BioCLIP (partono subito)
                    if _plugins_no_bioclip:
                        self._run_pre_llm_plugins_sync(
                            _plugins_no_bioclip, _db_path_for_plugins, ids
                        )

                    # Fase B: plugin che dipendono da BioCLIP (aspettano il suo thread)
                    if _plugins_bioclip and self.is_running:
                        if _bioclip_thread is not None and _bioclip_thread.is_alive():
                            self.log_message.emit(
                                "⏳ Plugin Pre-LLM: attesa completamento BioCLIP...", "info"
                            )
                            _bioclip_thread.join()
                        self._run_pre_llm_plugins_sync(
                            _plugins_bioclip, _db_path_for_plugins, ids
                        )

                    self._pre_llm_plugins_ran = True
                    pre_llm_done.set()

                threading.Thread(
                    target=_pre_llm_watcher, daemon=True, name="pre-llm-watcher"
                ).start()

            # Watcher modelli: aspetta tutti i thread embedding (esclude LLM) poi setta
            # models_done_event — il thread LLM non inizia finché questo non scatta.
            _embedding_threads = [t for t in model_threads if t.name != "model-llm"]

            def _models_done_watcher():
                for _t in _embedding_threads:
                    _t.join()
                models_done_event.set()
                self.log_message.emit("✅ Modelli embedding completati — avvio LLM", "info")

            if llm_active and llm_generator is not None:
                threading.Thread(
                    target=_models_done_watcher, daemon=True, name="models-done-watcher"
                ).start()
            else:
                models_done_event.set()  # LLM non attivo, non serve aspettare

            # Attendi completamento con check is_running (permette stop reattivo)
            for t in model_threads:
                # Quando raggiungiamo il thread LLM (embedding già terminati),
                # invia la sentinella per sbloccare llm_queue.get() e permettere uscita
                if t.name == "model-llm" and llm_active and model_queues:
                    llm_queue.put(None)
                while t.is_alive():
                    t.join(timeout=0.5)
                    if not self.is_running:
                        # Stop richiesto: svuota code e invia sentinelle
                        for _q in model_queues.values():
                            try:
                                while not _q.empty():
                                    _q.get_nowait()
                            except queue.Empty:
                                pass
                            try:
                                _q.put_nowait(None)
                            except queue.Full:
                                pass
                        try:
                            while not llm_queue.empty():
                                llm_queue.get_nowait()
                        except queue.Empty:
                            pass
                        llm_queue.put(None)
                        break

            # Attendi termine effettivo di tutti i thread
            for t in model_threads:
                if 'llm' in t.name:
                    _timeout = 60
                elif 'exiftool' in t.name:
                    _timeout = 30
                else:
                    _timeout = 15
                t.join(timeout=_timeout)
                if t.is_alive():
                    self.log_message.emit(f"⚠️ Thread {t.name} non terminato in tempo", "warning")

            self._model_threads = []

            # Libera esplicitamente prep_cache: eventuali voci residue (stop anticipato,
            # immagini saltate) vengono rimosse prima del GC, restituendo memoria al pool Python.
            # Prima si cancellano le miniature su disco rimaste senza consumatore (stop
            # anticipato): i nomi sono unici e nessuna sessione successiva le riscriverebbe.
            for _prep_res in list(prep_cache.values()):
                _ref_res = _prep_res.get('thumbnail_disk') if _prep_res else None
                if _ref_res is not None:
                    try:
                        _ref_res.path.unlink(missing_ok=True)
                    except Exception:
                        logger.warning("Miniatura temporanea non cancellata: %s",
                                       _ref_res.path, exc_info=True)
            prep_cache.clear()

            # Chiude i thread di inferenza persistenti dei modelli
            self._shutdown_infer_pools()

            # Libera VRAM e forza due passaggi GC (il secondo raccoglie cicli circolari)
            self._cleanup_gpu_memory()
            import gc
            gc.collect()

            # Checkpoint WAL finale — tutti i thread sono terminati, nessuna contesa
            try:
                db_manager.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except Exception:
                pass

            # === STATISTICHE FINALI ===
            total_time = time.time() - start_time
            stats['processing_time'] = total_time

            self.log_message.emit("═" * 50, "info")
            self.log_message.emit("PROCESSING COMPLETATO", "info")
            self.log_message.emit(f"Totali: {stats['total']}  |  Nuove: {stats['processed']}  |  Già indicizzate: {stats['skipped_existing']}  |  Errori: {stats['errors']}", "info")
            self.log_message.emit(f"Tempo totale: {total_time // 60:02.0f}:{total_time % 60:02.0f}", "info")

            self._avvisa_altro_percorso(stats['altro_percorso'])

            # Conteggi per-modello (solo modelli che hanno lavorato)
            model_parts = []
            if stats['clip']:       model_parts.append(f"SigLIP: {stats['clip']}")
            if stats['dinov2']:     model_parts.append(f"DINOv2: {stats['dinov2']}")
            if stats['aesthetic']:  model_parts.append(f"Aesthetic: {stats['aesthetic']}")
            if stats['technical']:  model_parts.append(f"MUSIQ: {stats['technical']}")
            if stats['bioclip']:    model_parts.append(f"BioCLIP: {stats['bioclip']}")
            if stats['llm_tags']:   model_parts.append(f"Tags: {stats['llm_tags']}")
            if stats['llm_desc']:   model_parts.append(f"Descrizioni: {stats['llm_desc']}")
            if stats['llm_title']:  model_parts.append(f"Titoli: {stats['llm_title']}")
            if model_parts:
                self.log_message.emit("  ".join(model_parts), "info")

            # Avviso GeoSpecies non attivo per foto senza GPS
            geo_skipped = stats.get('geospecies_skipped_no_gps', 0)
            if geo_skipped > 0 and stats.get('bioclip', 0) > 0:
                self.log_message.emit(
                    f"ℹ️ GeoSpecies non attivo per {geo_skipped} foto: GPS assente — "
                    f"BioCLIP ha usato TreeOfLife globale (450k specie)",
                    "info"
                )

            # Avviso file con timeout inferenza
            _timeouts = stats.get('model_timeouts', {})
            if _timeouts:
                self.log_message.emit(
                    f"⚠️ {len(_timeouts)} file hanno subito timeout di inferenza — "
                    f"eventuali dati AI potrebbero essere incompleti:",
                    "warning")
                for _fname, _models in sorted(_timeouts.items()):
                    _model_list = ', '.join(sorted(_models))
                    self.log_message.emit(
                        f"  • {_fname} — modelli in timeout: {_model_list}",
                        "warning")

            self.log_message.emit("═" * 50, "info")

            self.finished.emit(stats)

        except Exception as e:
            self.log_message.emit(f"❌ Errore critico processing: {e}", "error")
            import traceback
            self.log_message.emit(f"Traceback: {traceback.format_exc()}", "error")
            self.finished.emit({'total': 0, 'processed': 0, 'errors': 1})

    # ─────────────────────────────────────────────────────────────
    # FASE 0 — Preparazione singola immagine
    # ─────────────────────────────────────────────────────────────
    def _prep_image(self, image_path, raw_processor, config, db_manager,
                    processing_mode, emb_flags, llm_gen_config,
                    temp_dir=None, geo_plugin=None, geo_plugin_cfg=None,
                    disk_consumers=0):
        """Estrae EXIF + thumbnail in parallelo, poi geo + hash + DB insert.
        Le due operazioni più lente (exif e thumb) vengono sovrapposte con
        due thread interni sincronizzati tramite threading.Event.
        temp_dir: directory SSD per file temporanei (None → temp di sistema).
        Ritorna dict con dati prep oppure None in caso di errore fatale."""
        _tmp_path = None  # file temporaneo su SSD locale — pulito nel finally
        try:
            fname  = image_path.name
            _t0    = time.monotonic()
            is_raw = raw_processor.is_raw_file(image_path)
            self.log_message.emit(f"📂 Prep: {fname}", "debug")

            # Calcola target size thumbnail prima di avviare i thread
            any_model_active = any(
                emb_flags.get(k, {}).get('active', False)
                for k in ('clip', 'dinov2', 'bioclip', 'aesthetic', 'technical')
            )
            llm_active = (llm_gen_config.get('tags', {}).get('enabled') or
                          llm_gen_config.get('description', {}).get('enabled') or
                          llm_gen_config.get('title', {}).get('enabled'))

            need_thumb = any_model_active or llm_active
            if need_thumb:
                active_profiles = []
                _profile_map = {
                    'clip': 'clip_embedding', 'dinov2': 'dinov2_embedding',
                    'bioclip': 'bioclip_classification', 'aesthetic': 'aesthetic_score',
                    'technical': 'technical_score',
                }
                for mk, prof in _profile_map.items():
                    if emb_flags.get(mk, {}).get('active', False):
                        active_profiles.append(prof)
                if llm_active:
                    active_profiles.append('llm_vision')
                max_size = raw_processor.get_max_target_size(active_profiles) if active_profiles else 1024
                # Quale profilo detta il METODO di estrazione. Finora non se ne
                # passava nessuno e il metodo veniva dedotto dal nome del file
                # chiamante (CallerOptimizer), che da qui risponde sempre
                # 'ai_processing': l'impostazione llm_vision scelta dall'utente
                # veniva ignorata dal Processing e rispettata dalla Gallery, e
                # le due strade davano descrizioni diverse sulla stessa foto
                # (segnalazione Motofoto, agosto 2026). Quando si genera anche
                # la descrizione, comanda il profilo llm_vision: e' l'unico
                # visibile e modificabile dall'utente in Config Tab.
                profilo_estrazione = 'llm_vision' if llm_active else None
            else:
                max_size = 0
                profilo_estrazione = None

            # ── Lettura unica del file in RAM ────────────────────────
            # Su HDD USB meccanico (13MB/s), 3 thread che leggono lo stesso
            # file in parallelo causano seek multipli devastanti. Leggiamo
            # il file una volta sola in RAM, poi i thread lavorano dalla cache.
            _t_read = time.monotonic()
            try:
                _file_bytes = image_path.read_bytes()
            except Exception as _re:
                self.log_message.emit(f"⚠️ Impossibile leggere {fname}: {_re}", "error")
                return None
            _read_dur = time.monotonic() - _t_read

            # File temporaneo su disco locale (SSD) per ExifTool e rawpy
            # (entrambi richiedono un path, non accettano bytes direttamente)
            import tempfile
            _suffix = image_path.suffix
            _tmp_file = tempfile.NamedTemporaryFile(
                suffix=_suffix, delete=False,
                dir=str(temp_dir) if temp_dir else None)  # temp_dir configurabile via config
            _tmp_path = Path(_tmp_file.name)
            try:
                _tmp_file.write(_file_bytes)
                _tmp_file.flush()
            finally:
                _tmp_file.close()

            # ── Thread A: EXIF (path originale — stay_open + sidecar XMP) ──
            # Usa image_path originale: ExifTool stay_open è già ottimizzato
            # e il sidecar .xmp deve trovarsi accanto al file originale.
            exif_result  = {}   # {'metadata': dict, 'exif_dur': float}
            exif_done    = threading.Event()

            def _do_exif():
                _t = time.monotonic()
                try:
                    md = raw_processor.extract_raw_metadata(image_path, local_path=_tmp_path)
                except Exception as e:
                    self.log_message.emit(f"⚠️ Errore EXIF {fname}: {e}", "warning")
                    md = {}
                exif_result['metadata'] = md
                exif_result['exif_dur'] = time.monotonic() - _t
                exif_done.set()

            # ── Thread B: thumbnail (dal file temporaneo su SSD locale) ──
            # rawpy e PIL beneficiano del file su SSD invece che USB.
            thumb_result = {}   # {'thumbnail': PIL|None, 'thumb_dur': float}
            thumb_done   = threading.Event()

            def _do_thumb():
                if not need_thumb:
                    thumb_result['thumbnail'] = None
                    thumb_result['thumb_dur'] = 0.0
                    thumb_done.set()
                    return
                _t = time.monotonic()
                thumb_result['thumbnail'] = self._prepare_image_for_ai_corrected(
                    _tmp_path, raw_processor, is_raw, target_size=max_size,
                    profile_name=profilo_estrazione)
                thumb_result['thumb_dur'] = time.monotonic() - _t
                thumb_done.set()

            # ── Thread C: hash MD5 (dai bytes già in RAM) ────────────
            hash_result  = {}   # {'file_hash': str|None, 'hash_dur': float}
            hash_done    = threading.Event()

            def _do_hash():
                import hashlib
                _th = time.monotonic()
                try:
                    hash_result['file_hash'] = hashlib.md5(_file_bytes).hexdigest()
                except Exception:
                    hash_result['file_hash'] = None
                hash_result['hash_dur'] = time.monotonic() - _th
                hash_done.set()

            # Avvia tutti e tre i thread in parallelo
            t_exif  = threading.Thread(target=_do_exif,  daemon=True)
            t_thumb = threading.Thread(target=_do_thumb, daemon=True)
            t_hash  = threading.Thread(target=_do_hash,  daemon=True)
            t_exif.start()
            t_thumb.start()
            t_hash.start()

            # Aspetta EXIF (serve per geo + DB insert)
            exif_done.wait()
            _t_exif_dur = exif_result['exif_dur']

            # Assembla image_data con i metadati EXIF
            image_data = {
                'filename': fname,
                # Radice del percorso in minuscolo: Windows la consegna con
                # maiuscole variabili e la stessa cartella finirebbe nel DB
                # come due voci distinte (vedi canonical_filepath)
                'filepath': canonical_filepath(image_path.resolve()),
                'file_size': image_path.stat().st_size,
                'file_format': image_path.suffix.lower().replace('.', ''),
                'is_raw': is_raw,
                'success': True,
                'error_message': None,
                'embedding_generated': False,
                'llm_generated': False,
                'app_version': '1.0',
                'tags': json.dumps([], ensure_ascii=False),
            }
            extracted_metadata = exif_result.get('metadata', {})
            if extracted_metadata:
                for key, value in extracted_metadata.items():
                    if key not in ['is_raw', 'raw_info']:
                        image_data[key] = value
            # file_hash aggiunto dopo hash_done.wait() (thread C in parallelo)

            # --- Geo hierarchy (dopo EXIF, GPS disponibile) ---
            _t_geo = time.monotonic()
            geo_hierarchy  = None
            location_hint  = None
            gps_lat = image_data.get('gps_latitude')
            gps_lon = image_data.get('gps_longitude')

            if gps_lat is not None and gps_lon is not None:
                try:
                    if geo_plugin is not None:
                        geo_hierarchy = geo_plugin.get_hierarchy(float(gps_lat), float(gps_lon))
                        if geo_hierarchy:
                            image_data['geo_hierarchy'] = geo_hierarchy
                            location_hint = geo_plugin.get_location_hint(geo_hierarchy)
                            self.log_message.emit(f"🌍 {fname}: {geo_hierarchy}", "debug")
                    else:
                        from geo_enricher import get_geo_hierarchy, get_location_hint
                        geo_hierarchy = get_geo_hierarchy(float(gps_lat), float(gps_lon))
                        if geo_hierarchy:
                            image_data['geo_hierarchy'] = geo_hierarchy
                            location_hint = get_location_hint(geo_hierarchy)
                            self.log_message.emit(f"🌍 {fname}: {geo_hierarchy}", "debug")
                except Exception as geo_err:
                    self.log_message.emit(f"⚠️ Geo enricher {fname}: {geo_err}", "warning")
            elif geo_plugin is not None and (geo_plugin_cfg or {}).get('only_no_gps', False):
                try:
                    _last = (geo_plugin_cfg or {}).get('last_location', {}) or {}
                    _lat  = _last.get('latitude')
                    _lon  = _last.get('longitude')
                    _alt  = _last.get('altitude')
                    if _lat is not None and _lon is not None:
                        _preset = _last.get('preset_hierarchy')
                        geo_hierarchy = _preset if _preset else geo_plugin.get_hierarchy(float(_lat), float(_lon))
                        if geo_hierarchy:
                            image_data['gps_latitude']  = _lat
                            image_data['gps_longitude'] = _lon
                            image_data['gps_altitude']  = _alt
                            image_data['geo_hierarchy'] = geo_hierarchy
                            location_hint = geo_plugin.get_location_hint(geo_hierarchy)
                            self.log_message.emit(f"📍 {fname}: posizione assegnata → {geo_hierarchy}", "debug")
                except Exception as geo_err:
                    self.log_message.emit(f"⚠️ Geo no-GPS {fname}: {geo_err}", "warning")
            _t_geo_dur = time.monotonic() - _t_geo

            # --- Aspetta hash (serve prima del blocco DB per il check duplicati) ---
            hash_done.wait()
            _t_hash_dur = hash_result['hash_dur']
            file_hash = hash_result.get('file_hash')
            if file_hash:
                image_data['file_hash'] = file_hash

            # --- DB insert (dopo EXIF+geo+hash, thumb ancora in corso) ---
            _t_db = time.monotonic()
            is_new    = False
            ai_fields = {}
            # Deve esistere anche quando l'immagine è già nel DB e viene saltata:
            # in quel ramo nessuno assegna image_id, e il return finale lo legge
            image_id  = None
            # Stesso contenuto già in archivio con un altro percorso: copia o foto
            # spostata, lo sa solo l'utente. Vale per tutte le modalità
            altro_percorso = False
            with self._db_lock:
                # image_exists va chiamata dentro il lock: evita race condition
                # tra check e INSERT (snapshot WAL vecchio su cursore thread-local)
                image_exists = db_manager.image_exists(file_hash)
                if image_exists:
                    altro_percorso = (processing_mode == 'new_only'
                                      or db_manager.is_at_other_path(file_hash, image_path))
                elif db_manager.adopt_changed_file(image_data['filepath'], file_hash):
                    image_exists = True
                    self.log_message.emit(f"🔄 File cambiato, stessa foto in archivio: {fname}", "debug")
                if altro_percorso:
                    self.log_message.emit(
                        f"⏭️ Già in archivio con un altro percorso, saltato: {image_path}", "debug")
                elif image_exists and processing_mode in ['reprocess_all', 'new_plus_errors']:
                    ai_fields = db_manager.get_ai_fields_status(file_hash)
                    # Tag umani: unione con quelli già nel DB. Prima venivano sostituiti
                    # da quelli letti dal file, e i tag aggiunti in OffGallery sparivano
                    _row_tags = db_manager.conn.execute(
                        "SELECT tags FROM images WHERE file_hash = ?", (file_hash,)
                    ).fetchone()
                    image_data['tags'] = merge_tags_json(
                        _row_tags[0] if _row_tags else None, image_data.get('tags'))
                    db_manager.update_image(file_hash, image_data)
                    _row = db_manager.conn.execute(
                        "SELECT id FROM images WHERE file_hash = ?", (file_hash,)
                    ).fetchone()
                    if _row:
                        image_id = _row[0]
                    self.log_message.emit(f"🔄 DB aggiornato (reprocess): {fname}", "debug")
                elif image_exists:
                    self.log_message.emit(f"⏭️ Già nel DB, saltato: {fname}", "debug")
                else:
                    image_id = db_manager.insert_image(image_data)
                    is_new = True
                    if image_id:
                        self.log_message.emit(f"✅ DB inserito: {fname} (ID: {image_id})", "debug")
                    else:
                        self.log_message.emit(f"❌ DB inserimento fallito: {fname}", "error")
                        thumb_done.wait()
                        _file_bytes = None
                        return None
            _t_db_dur = time.monotonic() - _t_db

            # --- Aspetta thumbnail (hash già atteso sopra) ---
            thumb_done.wait()
            _t_thumb_dur = thumb_result['thumb_dur']
            thumbnail    = thumb_result.get('thumbnail')

            # Libera bytes in RAM (il file temporaneo viene pulito nel finally)
            _file_bytes = None

            # Foto già in archivio con un altro percorso: né analisi né modifiche.
            # Passa comunque nelle code, perché le barre arrivino in fondo, ma senza
            # miniatura: ogni modello la salta da sé.
            if altro_percorso:
                return {
                    'image_path':     image_path,
                    'thumbnail':      None,
                    'thumbnail_disk': None,
                    'image_data':     image_data,
                    'is_new':         False,
                    'altro_percorso': True,
                }

            # Salva thumbnail cache gallery (per UI) — il thumbnail PIL
            # resta in RAM nel prep_cache per i thread modello (no disco)
            if thumbnail and hasattr(thumbnail, 'size'):
                try:
                    # Nessuna rotazione qui: extract_thumbnail consegna gia'
                    # l'immagine dritta. Ruotarla di nuovo la rimetterebbe
                    # coricata — e' esattamente cio' che accadeva.
                    from utils.thumb_cache import save_gallery_thumb
                    save_gallery_thumb(image_path, thumbnail)
                except Exception as _e:
                    logger.warning(f"Errore thumbnail cache gallery: {_e}")
            elif need_thumb and is_raw:
                self.log_message.emit(
                    f"⚠️ {fname}: nessuna immagine estraibile dal RAW — "
                    f"embedding e LLM saltati", "warning")

            # Salva thumbnail su disco per modelli lenti (LLM, MUSIQ su CPU).
            # L'ultimo modello lento a finire cancella il file via DiskThumbRef.release().
            thumbnail_disk = None
            if disk_consumers > 0 and thumbnail and hasattr(thumbnail, 'size'):
                try:
                    import tempfile as _tf
                    _disk_dir = temp_dir or Path(_tf.gettempdir())
                    # Nome unico per ogni foto elaborata: con il solo nome file, due foto
                    # omonime in cartelle diverse condividevano lo stesso JPEG e una
                    # riceveva tag e descrizione dell'altra (issue #22)
                    import uuid as _uuid
                    _disk_path = _disk_dir / f"llmthumb_{_uuid.uuid4().hex}_{fname}.jpg"
                    _dt = thumbnail.copy()
                    if _dt.mode not in ('RGB', 'L'):
                        _dt = _dt.convert('RGB')
                    _dt.save(str(_disk_path), 'JPEG', quality=90)
                    _dt = None
                    thumbnail_disk = DiskThumbRef(_disk_path, disk_consumers)
                    logger.debug(f"Thumbnail disco salvata: {fname} → {_disk_path.name}")
                except Exception as _e:
                    logger.warning(f"Impossibile salvare thumbnail disco per {fname}: {_e}")

            _t_total = time.monotonic() - _t0
            self.log_message.emit(
                f"⏱ prep {fname}: read={_read_dur:.2f}s exif={_t_exif_dur:.2f}s "
                f"hash={_t_hash_dur:.2f}s geo={_t_geo_dur:.2f}s db={_t_db_dur:.2f}s "
                f"thumb={_t_thumb_dur:.2f}s tot={_t_total:.2f}s", "debug")

            return {
                'image_path':     image_path,
                'thumbnail':      thumbnail,       # PIL Image in RAM per modelli veloci GPU
                'thumbnail_disk': thumbnail_disk,  # DiskThumbRef JPEG per modelli lenti CPU
                'image_data':     image_data,
                'geo_hierarchy':  geo_hierarchy,
                'location_hint':  location_hint,
                'is_new':         is_new,
                'ai_fields':      ai_fields,
                'image_id':       image_id,        # ID DB per processed_ids (raccolto in _thread_exiftool)
            }

        except Exception as e:
            self.log_message.emit(f"❌ Errore prep {image_path.name}: {e}", "error")
            import traceback
            self.log_message.emit(f"Traceback: {traceback.format_exc()}", "error")
            return None
        finally:
            # Pulizia file temporaneo su SSD locale in ogni caso
            if _tmp_path is not None:
                try:
                    _tmp_path.unlink(missing_ok=True)
                except Exception:
                    pass

    # Dimensione batch DB commit — accumula risultati per N immagini
    # prima di fare un singolo commit, riducendo I/O SQLite del 80-90%
    _DB_COMMIT_BATCH = 10

    # ─────────────────────────────────────────────────────────────
    # THREAD MODELLO GENERICO (CLIP / DINOv2 / Aesthetic / MUSIQ)
    # ─────────────────────────────────────────────────────────────
    def _thread_model_worker(self, model_key, db_field, infer_fn, is_embedding,
                             model_queue, prep_cache,
                             emb_gen, db_manager,
                             emb_flags, stats, total, processing_mode, use_disk=False):
        """Thread dedicato a un singolo modello embedding.

        Consuma (image_path, barrier) dalla propria Queue con backpressure.
        Al termine di ogni foto chiama barrier.done(model_key) per segnalare
        al PhotoBarrier che questo modello ha completato.
        """
        import numpy as np

        overwrite   = emb_flags.get(model_key, {}).get('overwrite', False)
        _db_pending = 0
        i = 0  # contatore foto elaborate da questo thread

        self.log_message.emit(f"🧠 Thread {model_key.upper()} avviato", "info")

        while self.is_running:
            try:
                item = model_queue.get(timeout=2.0)
            except queue.Empty:
                continue

            if item is None:
                break  # sentinella

            if not self._wait_if_paused():
                break

            i += 1
            image_path, barrier = item
            fname = image_path.name        # solo per log
            pkey  = str(image_path)        # chiave prep_cache (percorso completo)

            # Attendi che ExifTool abbia scritto il prep (raramente necessario:
            # ExifTool mette la foto in coda solo dopo aver scritto il prep)
            _waited = 0
            while pkey not in prep_cache:
                if not self.is_running:
                    barrier.done(model_key)
                    return
                time.sleep(0.01)
                _waited += 1
                if _waited > 500:
                    self.log_message.emit(f"⚠️ {model_key.upper()} timeout attesa prep {fname}", "warning")
                    break

            prep = prep_cache.get(pkey)
            if prep is None:
                barrier.done(model_key)
                self._emit_progress_throttled(model_key, i, total)
                continue

            file_hash = prep.get('image_data', {}).get('file_hash')
            is_new    = prep.get('is_new', True)
            ai_fields = prep.get('ai_fields', {})

            # Legge thumbnail da disco o da RAM in base a disk_queue del modello
            if use_disk:
                disk_ref = prep.get('thumbnail_disk')
                if disk_ref is not None:
                    try:
                        from PIL import Image as _PILImg
                        thumb = _PILImg.open(str(disk_ref.path)).copy()
                    except Exception as _de:
                        self.log_message.emit(
                            f"❌ {model_key.upper()} {fname}: lettura thumbnail disco: {_de}", "error")
                        thumb = None
                else:
                    thumb = None
            else:
                thumb = prep.get('thumbnail')

            update_data = {}

            if thumb is not None:
                # Skip se campo già presente e overwrite OFF
                if overwrite or is_new or not ai_fields.get(db_field, False):
                    try:
                        from concurrent.futures import TimeoutError as _FuturesTimeout
                        _INFER_TIMEOUT = 120  # secondi max per foto
                        _t = time.monotonic()
                        # Thread di inferenza persistente (vedi _get_infer_pool)
                        _ex = self._get_infer_pool(f"model_{model_key}")
                        _future = _ex.submit(infer_fn, [thumb])
                        try:
                            results = _future.result(timeout=_INFER_TIMEOUT)
                        except _FuturesTimeout:
                            self.log_message.emit(
                                f"⏰ {model_key.upper()} timeout ({_INFER_TIMEOUT}s) su {fname} — foto saltata",
                                "warning")
                            with self._stats_lock:
                                stats['model_timeouts'].setdefault(pkey, set()).add(model_key)
                            results = None
                            self._reset_infer_pool(f"model_{model_key}")
                        _dur = time.monotonic() - _t

                        if results and results[0] is not None:
                            result = results[0]
                            if is_embedding:
                                if isinstance(result, np.ndarray):
                                    if np.any(np.isnan(result)):
                                        self.log_message.emit(
                                            f"🚨 {model_key.upper()} NaN: {fname}", "error")
                                    else:
                                        update_data[db_field] = result
                                        update_data['embedding_generated'] = True
                                        with self._stats_lock:
                                            stats['with_embedding'] += 1
                                            stats[model_key] += 1
                            else:
                                update_data[db_field] = result
                                with self._stats_lock:
                                    stats[model_key] += 1

                            self.log_message.emit(
                                f"⏱ {model_key.upper()} {fname}: {_dur:.2f}s", "debug")

                    except Exception as e:
                        self.log_message.emit(f"❌ {model_key.upper()} {fname}: {e}", "error")

            if update_data:
                with self._db_lock:
                    db_manager.update_image(file_hash, update_data)
                _db_pending += 1
                if _db_pending >= self._DB_COMMIT_BATCH:
                    with self._db_lock:
                        try:
                            db_manager.conn.commit()
                        except Exception:
                            pass
                    _db_pending = 0

            # Segnala alla barrier che questo modello ha finito la foto
            barrier.done(model_key)
            if prep and use_disk:
                # Modello su disco: rilascia DiskThumbRef (l'ultimo cancella il file)
                disk_ref = prep.get('thumbnail_disk')
                if disk_ref is not None:
                    disk_ref.release()
            # NON azzerare prep['thumbnail'] qui: è condivisa tra tutti i modelli GPU.
            # Viene liberata dal thread LLM (che legge dal disco) o alla fine della sessione.
            self._emit_progress_throttled(model_key, i, total)

            # GPU crash rilevato: interrompe il thread dopo aver soddisfatto la barrier
            if getattr(emb_gen, '_gpu_dead', False):
                if not self._gpu_error_reported:
                    self._gpu_error_reported = True
                    self.critical_gpu_error.emit(model_key, "GPU device removed (TDR)")
                self.is_running = False
                return

        # Commit finale residui
        if _db_pending > 0:
            with self._db_lock:
                try:
                    db_manager.conn.commit()
                except Exception:
                    pass

        self.log_message.emit(f"✅ Thread {model_key.upper()} completato", "info")

    # ─────────────────────────────────────────────────────────────
    # THREAD BIOCLIP (separato — produce contesto per LLM)
    # ─────────────────────────────────────────────────────────────
    def _thread_bioclip_worker(self, model_queue, prep_cache,
                               emb_gen, db_manager,
                               emb_flags, stats, total, processing_mode,
                               bioclip_results, bioclip_lock, use_disk=False):
        """Thread dedicato a BioCLIP.

        Come _thread_model_worker ma in più salva il contesto
        tassonomico in bioclip_results per il thread LLM.
        Chiama barrier.done('bioclip') al termine di ogni foto.
        """
        from embedding_generator import EmbeddingGenerator

        overwrite   = emb_flags.get('bioclip', {}).get('overwrite', False)
        _db_pending = 0
        i = 0  # contatore foto elaborate da questo thread

        self.log_message.emit("🌿 Thread BioCLIP avviato", "info")

        while self.is_running:
            try:
                item = model_queue.get(timeout=2.0)
            except queue.Empty:
                continue

            if item is None:
                break

            if not self._wait_if_paused():
                break

            i += 1
            image_path, barrier = item
            fname = image_path.name        # solo per log
            pkey  = str(image_path)        # chiave prep_cache (percorso completo)

            _waited = 0
            while pkey not in prep_cache:
                if not self.is_running:
                    barrier.done('bioclip')
                    return
                time.sleep(0.01)
                _waited += 1
                if _waited > 500:
                    self.log_message.emit(f"⚠️ BioCLIP timeout attesa prep {fname}", "warning")
                    break

            prep = prep_cache.get(pkey)
            if prep is None:
                barrier.done('bioclip')
                self._emit_progress_throttled('bioclip', i, total)
                continue

            file_hash = prep.get('image_data', {}).get('file_hash')
            is_new    = prep.get('is_new', True)
            ai_fields = prep.get('ai_fields', {})

            # Legge thumbnail da disco o da RAM in base a disk_queue di BioCLIP
            if use_disk:
                _bc_disk_ref = prep.get('thumbnail_disk')
                if _bc_disk_ref is not None:
                    try:
                        from PIL import Image as _PILImg
                        thumb = _PILImg.open(str(_bc_disk_ref.path)).copy()
                    except Exception as _de:
                        self.log_message.emit(
                            f"❌ BioCLIP {fname}: lettura thumbnail disco: {_de}", "error")
                        thumb = None
                else:
                    thumb = None
            else:
                thumb = prep.get('thumbnail')

            update_data = {}

            if thumb is not None:
                skip = (not overwrite and not is_new
                        and ai_fields.get('bioclip_taxonomy', False))
                if not skip:
                    try:
                        from concurrent.futures import TimeoutError as _FuturesTimeout
                        _BIOCLIP_TIMEOUT = 120  # secondi max per foto
                        _geo_hierarchy = prep.get('geo_hierarchy')
                        _gps_lat = prep.get('gps_latitude')
                        _gps_lon = prep.get('gps_longitude')

                        # Thread di inferenza persistente (vedi _get_infer_pool)
                        _ex = self._get_infer_pool("bioclip")
                        _future = _ex.submit(
                            emb_gen.generate_bioclip_tags, thumb,
                            geo_hierarchy=_geo_hierarchy,
                            gps_lat=_gps_lat, gps_lon=_gps_lon)
                        try:
                            bioclip_tags, bioclip_taxonomy = _future.result(timeout=_BIOCLIP_TIMEOUT)
                        except _FuturesTimeout:
                            self.log_message.emit(
                                f"⏰ BioCLIP timeout ({_BIOCLIP_TIMEOUT}s) su {fname} — "
                                f"foto saltata, tag/descrizione/titolo potrebbero essere incompleti",
                                "warning")
                            with self._stats_lock:
                                stats['model_timeouts'].setdefault(pkey, set()).add('bioclip')
                            bioclip_tags, bioclip_taxonomy = None, None
                            self._reset_infer_pool("bioclip")

                        if bioclip_taxonomy and isinstance(bioclip_taxonomy, list):
                            update_data['bioclip_taxonomy'] = json.dumps(
                                bioclip_taxonomy, ensure_ascii=False)
                            with self._stats_lock:
                                stats['bioclip'] += 1
                            self.log_message.emit(
                                f"🌿 BioCLIP {fname}: "
                                f"{len([l for l in bioclip_taxonomy if l])} livelli", "debug")
                        elif bioclip_taxonomy is not None:
                            # Nessun risultato (non timeout): segna come elaborata per evitare ri-esecuzioni
                            update_data['bioclip_taxonomy'] = 'null'

                        if bioclip_taxonomy is not None:
                            with self._stats_lock:
                                stats['geospecies_skipped_no_gps'] = emb_gen.geospecies_skipped_no_gps

                        # Contesto tassonomico per LLM (in memoria) — solo se non in timeout
                        if bioclip_tags is not None or bioclip_taxonomy is not None:
                            ctx = EmbeddingGenerator.extract_bioclip_context(bioclip_tags or [])
                            cat = EmbeddingGenerator.extract_category_hint(bioclip_taxonomy or [])
                            with bioclip_lock:
                                bioclip_results[pkey] = {'context': ctx, 'category_hint': cat}

                    except Exception as e:
                        self.log_message.emit(f"❌ BioCLIP {fname}: {e}", "error")

            if update_data:
                with self._db_lock:
                    db_manager.update_image(file_hash, update_data)
                _db_pending += 1
                if _db_pending >= self._DB_COMMIT_BATCH:
                    with self._db_lock:
                        try:
                            db_manager.conn.commit()
                        except Exception:
                            pass
                    _db_pending = 0

            barrier.done('bioclip')
            if prep:
                if use_disk:
                    _bc_disk_ref = prep.get('thumbnail_disk')
                    if _bc_disk_ref is not None:
                        _bc_disk_ref.release()
                # NON azzerare prep['thumbnail']: se BioCLIP finisce prima, gli altri
                # modelli trovano None e saltano la foto in silenzio (restava senza
                # embedding, quindi introvabile). La libera PhotoBarrier alla fine.
            self._emit_progress_throttled('bioclip', i, total)

        if _db_pending > 0:
            with self._db_lock:
                try:
                    db_manager.conn.commit()
                except Exception:
                    pass

        self.log_message.emit("✅ Thread BioCLIP completato", "info")

        # Aggiorna progress bar dei plugin pre_bioclip (giravano dentro questo thread)
        for _pb_plugin in self.pre_bioclip_plugins:
            _pb_id = _pb_plugin.get('id', '')
            if _pb_id:
                self.plugin_progress.emit(_pb_id, max(total, 1), max(total, 1))

    # ─────────────────────────────────────────────────────────────
    # PLUGIN PRE-LLM — esecuzione sincrona dentro il worker
    # ─────────────────────────────────────────────────────────────

    def _purge_vernacular(self, db_manager, file_hash, vernacular_name):
        """Azzera vernacular_name e rimuove il tag corrispondente da tags/llm_tags.

        Rimuove SOLO il tag esattamente uguale a `vernacular_name` (case-insensitive):
        usiamo il valore noto del campo, quindi non indoviniamo e non tocchiamo tag
        legittimi. Agisce su una singola immagine (file_hash), mai sull'intero DB.
        """
        if not file_hash or not vernacular_name:
            return
        _target = vernacular_name.strip().lower()

        def _strip(json_str):
            """Rimuove il tag == target dal JSON array; ritorna (nuovo_json, cambiato)."""
            try:
                arr = json.loads(json_str) if json_str else []
                if not isinstance(arr, list):
                    return json_str, False
            except Exception:
                return json_str, False
            filtered = [t for t in arr
                        if not (isinstance(t, str) and t.strip().lower() == _target)]
            if len(filtered) == len(arr):
                return json_str, False
            return json.dumps(filtered, ensure_ascii=False), True

        try:
            with self._db_lock:
                row = db_manager.conn.execute(
                    "SELECT tags, llm_tags FROM images WHERE file_hash = ?", (file_hash,)
                ).fetchone()
                if row is None:
                    return
                new_tags, ch1 = _strip(row[0])
                new_llm,  ch2 = _strip(row[1])
                db_manager.conn.execute(
                    "UPDATE images SET vernacular_name = '', tags = ?, llm_tags = ? "
                    "WHERE file_hash = ?",
                    (new_tags, new_llm, file_hash),
                )
                db_manager.conn.commit()
        except Exception:
            # In multi-thread non silenziamo del tutto: logghiamo con stacktrace
            logger.warning("Pulizia vernacular_name fallita per %s", file_hash, exc_info=True)

    def _run_pre_llm_plugins_sync(self, plugins, db_path, processed_ids):
        """Esegue i plugin pre_llm in sequenza sincrona, dentro il worker thread.
        Avviato dal watcher thread dopo che ExifTool ha completato tutti i DB insert.
        Emette log_message e plugin_progress verso la UI principale.
        """
        import os as _os
        import tempfile

        n_plugins = len(plugins)
        n_ids = len(processed_ids)

        self.log_message.emit("═" * 50, "info")
        self.log_message.emit(
            f"▌ FASE 1.5 — Plugin Pre-LLM  ({n_plugins} plugin · {n_ids} immagini)",
            "info"
        )
        self.log_message.emit("═" * 50, "info")

        tmp_files = []

        for idx, manifest in enumerate(plugins, 1):
            if not self.is_running:
                break

            plugin_id   = manifest.get('id', '')
            plugin_name = manifest.get('name', plugin_id)
            plugin_dir  = manifest.get('_dir', '')
            entry_point = manifest.get('entry_point', '')
            entry_path  = Path(plugin_dir) / entry_point

            if not entry_path.exists():
                self.log_message.emit(
                    f"  ⚠️ [{idx}/{n_plugins}] {plugin_name}: entry point non trovato — saltato",
                    "warning"
                )
                continue

            t_start = time.time()
            self.log_message.emit(
                f"  ▶ [{idx}/{n_plugins}] {plugin_name} — {n_ids} immagini",
                "info"
            )
            # Barra a 0 visibile
            self.plugin_progress.emit(plugin_id, 0, max(n_ids, 1))

            # Costruisce comando headless
            cmd = [sys.executable, str(entry_path)]
            if db_path:
                cmd += ['--db', db_path]

            # File temporaneo IDs
            _ids_tmp = None
            if processed_ids:
                _ids_tmp = tempfile.NamedTemporaryFile(
                    mode='w', suffix='.json', delete=False, encoding='utf-8'
                )
                import json as _json
                _json.dump(processed_ids, _ids_tmp)
                _ids_tmp.flush()
                _ids_tmp.close()
                tmp_files.append(_ids_tmp.name)

            is_geo_enricher = manifest.get('plugin_type') == 'geo_enricher'
            if is_geo_enricher:
                cmd += ['--mode', 'overwrite', '--overwrite']
                if _ids_tmp:
                    cmd += ['--ids-file', _ids_tmp.name]
            else:
                if _ids_tmp:
                    cmd += ['--ids-file', _ids_tmp.name, '--mode', 'ids']
                else:
                    cmd += ['--mode', 'unprocessed']

            if manifest.get('run_condition') == 'bioclip_not_null':
                cmd += ['--filter-bioclip']

            config_json = Path(plugin_dir) / 'config.json'
            if config_json.exists():
                cmd += ['--config', str(config_json)]
            # Il config_new.yaml di OffGallery serve solo ai plugin che lo
            # dichiarano (BioNomen, per ereditare la lingua in modalità "auto").
            # Passarlo a tutti faceva uscire con errore quelli che non lo
            # conoscono — NaturArea e Meteo non partivano affatto (log 01/09/2026).
            if _plugin_accetta_opzione(entry_path, '--offgallery-config'):
                try:
                    _og_cfg = getattr(self, 'config_path', None)
                    if _og_cfg and Path(_og_cfg).exists():
                        cmd += ['--offgallery-config', str(_og_cfg)]
                except Exception:
                    logger.debug("config OffGallery non passato al plugin", exc_info=True)

            cmd += ['--headless']

            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1
                )
                for line in proc.stdout:
                    line = line.rstrip()
                    if not line:
                        continue
                    if line.startswith('PROGRESS:'):
                        try:
                            parts = line.split(':')
                            curr_p, tot_p = int(parts[1]), int(parts[2])
                            self.plugin_progress.emit(plugin_id, curr_p, max(tot_p, 1))
                        except Exception:
                            pass
                    else:
                        self.log_message.emit(f"    {plugin_id}: {line}", "debug")
                proc.wait()
                rc = proc.returncode
                elapsed = time.time() - t_start
                if rc == 0:
                    self.log_message.emit(
                        f"  ✅ [{idx}/{n_plugins}] {plugin_name} — completato in {elapsed:.1f}s",
                        "success"
                    )
                else:
                    self.log_message.emit(
                        f"  ⚠️ [{idx}/{n_plugins}] {plugin_name} — exit code {rc} ({elapsed:.1f}s)",
                        "warning"
                    )
            except Exception as e:
                self.log_message.emit(
                    f"  ❌ [{idx}/{n_plugins}] {plugin_name} — errore avvio: {e}",
                    "error"
                )

            # Barra al 100%
            self.plugin_progress.emit(plugin_id, n_ids, max(n_ids, 1))

        # Pulizia file temporanei
        for f in tmp_files:
            try:
                _os.unlink(f)
            except Exception:
                pass

        self.log_message.emit("═" * 50, "info")
        self.log_message.emit(
            f"▌ Plugin Pre-LLM completati — avvio generazione LLM",
            "info"
        )
        self.log_message.emit("═" * 50, "info")

    # ─────────────────────────────────────────────────────────────
    # THREAD LLM VISION
    # ─────────────────────────────────────────────────────────────
    def _thread_llm(self, prep_cache, emb_gen, db_manager, llm_gen_config, stats, total,
                    bioclip_results, bioclip_lock, llm_queue, pre_llm_done_event=None,
                    models_done_event=None):
        """Thread LLM: consuma dalla coda, genera tags/descrizione/titolo."""
        gen_tags_cfg = llm_gen_config.get('tags', {})
        gen_desc_cfg = llm_gen_config.get('description', {})
        gen_title_cfg = llm_gen_config.get('title', {})
        processed = 0

        # BioNomen attivo in questo run? Se NON lo è ma esiste un vernacular_name
        # residuo (da una passata precedente), quando si (ri)genera il testo di
        # un'immagine ne ripuliamo campo e tag: disattivare il plugin significa
        # non volere più il nome comune. La pulizia riguarda solo le immagini
        # effettivamente rigenerate (Sovrascrivi o immagini nuove), mai l'intero DB.
        bionomen_active_this_run = any(
            p.get('id') == 'bionomen' for p in self.pre_llm_plugins
        )

        # Attende i plugin Pre-LLM prima di iniziare (se presenti)
        if pre_llm_done_event is not None:
            self.log_message.emit("⏳ LLM: in attesa completamento Plugin Pre-LLM...", "info")
            while not pre_llm_done_event.wait(timeout=2.0):
                if not self.is_running:
                    return

        # Attende che tutti i modelli embedding abbiano finito (CLIP, DINOv2, Aesthetic,
        # MUSIQ, BioCLIP) — su GPU unificata (MPS) o GPU singola condivisa con Ollama
        # girare in parallelo degrada entrambi. Le immagini si accumulano in llm_queue.
        if models_done_event is not None:
            self.log_message.emit("⏳ LLM: in attesa completamento modelli embedding...", "info")
            while not models_done_event.wait(timeout=2.0):
                if not self.is_running:
                    return
            self.log_message.emit("✅ Modelli embedding pronti — avvio generazione LLM", "info")

        while self.is_running:
            # Attendi prossima immagine dalla coda (timeout per controllare is_running)
            try:
                image_path = llm_queue.get(timeout=2.0)
            except queue.Empty:
                continue

            if image_path is None:
                break  # sentinella: fine coda

            if not self._wait_if_paused():
                break

            fname = image_path.name        # solo per log
            pkey  = str(image_path)        # chiave prep_cache (percorso completo)
            t_start = time.time()

            # Attendi che ExifTool abbia preparato questa foto.
            # Attesa con timeout: la voce viene scritta PRIMA dell'accodamento, quindi
            # deve già esserci — se manca dopo 10s la foto viene saltata invece di
            # bloccare il thread (e la barra) per sempre.
            _waited = 0
            while pkey not in prep_cache:
                if not self.is_running:
                    return
                time.sleep(0.05)
                _waited += 1
                if _waited > 200:
                    self.log_message.emit(
                        f"⚠️ LLM: prep non trovata per {fname} — foto saltata", "warning")
                    break
            t_prep_wait = time.time()

            # LLM è l'ultimo modello: rimuove la voce da prep_cache (thumbnail RAM già
            # liberata dal PhotoBarrier; prep locale rimane valido per questa iterazione)
            prep = prep_cache.pop(pkey, None)
            if not prep:
                processed += 1
                self._emit_progress_throttled('llm', processed, total)
                continue

            file_hash = prep.get('image_data', {}).get('file_hash')
            disk_ref = prep.get('thumbnail_disk')
            t_thumb_load = time.time()
            if disk_ref is None:
                processed += 1
                self._emit_progress_throttled('llm', processed, total)
                continue
            try:
                from PIL import Image as _PILImg
                thumb = _PILImg.open(str(disk_ref.path)).copy()
            except Exception as _te:
                logger.warning(f"LLM: impossibile leggere thumbnail disco per {fname}: {_te}")
                disk_ref.release()
                processed += 1
                self._emit_progress_throttled('llm', processed, total)
                continue

            # Contesto BioCLIP (potrebbe non esserci se BioCLIP disabilitato)
            with bioclip_lock:
                bc = bioclip_results.get(pkey, {})
            bioclip_context = bc.get('context')
            category_hint = bc.get('category_hint')
            location_hint = prep.get('location_hint')
            geo_hierarchy = prep.get('geo_hierarchy')

            # Leggi vernacular_name da BioNomen (scritto in DB durante fase pre_llm)
            vernacular_name = None
            _llm_file_hash = prep.get('image_data', {}).get('file_hash')
            try:
                with self._db_lock:
                    _vrow = db_manager.conn.execute(
                        "SELECT vernacular_name FROM images WHERE file_hash = ?", (_llm_file_hash,)
                    ).fetchone()
                if _vrow and _vrow[0]:
                    vernacular_name = _vrow[0]
            except Exception:
                pass

            try:
                # Determina cosa generare (rispettando overwrite)
                # Usa ai_fields per sapere se tags/desc/title sono già nel DB
                ai_fields = prep.get('ai_fields', {})
                is_new = prep.get('is_new', True)

                # Tags: overwrite OFF = skip se già presenti (come descrizione e titolo)
                should_gen_tags = gen_tags_cfg.get('enabled', False)
                if should_gen_tags and not gen_tags_cfg.get('overwrite') and not is_new:
                    if ai_fields.get('llm_tags', False):
                        should_gen_tags = False

                should_gen_desc = gen_desc_cfg.get('enabled', False)
                if should_gen_desc and not gen_desc_cfg.get('overwrite') and not is_new:
                    if ai_fields.get('description', False):
                        should_gen_desc = False

                should_gen_title = gen_title_cfg.get('enabled', False)
                if should_gen_title and not gen_title_cfg.get('overwrite') and not is_new:
                    if ai_fields.get('title', False):
                        should_gen_title = False

                if not (should_gen_tags or should_gen_desc or should_gen_title):
                    disk_ref.release()
                    processed += 1
                    self._emit_progress_throttled('llm', processed, total)
                    continue

                # Pulizia nome comune residuo: BioNomen disattivato in questo run ma
                # l'immagine ha ancora un vernacular_name di una passata precedente.
                # Poiché stiamo rigenerando il testo, azzeriamo campo e tag corrispondente
                # (per qualsiasi lingua) così non contamina il nuovo output.
                if not bionomen_active_this_run and vernacular_name:
                    self._purge_vernacular(db_manager, _llm_file_hash, vernacular_name)
                    self.log_message.emit(
                        f"🧹 Nome comune rimosso ({fname}): BioNomen non attivo", "debug")
                    vernacular_name = None

                self.log_message.emit(f"🤖 LLM: {fname}", "info")

                # Chiamata combinata unica — tutti i modi in un solo round-trip Ollama.
                modes = []
                if should_gen_tags:    modes.append('tags')
                if should_gen_desc:    modes.append('description')
                if should_gen_title:   modes.append('title')

                llm_results = {'tags': None, 'description': None, 'title': None}
                t_llm_start = time.time()
                try:
                    from concurrent.futures import ThreadPoolExecutor, TimeoutError as _FuturesTimeout
                    _LLM_TIMEOUT = emb_gen.config.get('embedding', {}).get(
                        'models', {}).get('llm_vision', {}).get('llm_timeout', 120)
                    # Sempre una sola chiamata con nucleo analitico unificato,
                    # indipendentemente dal numero di campi richiesti
                    with ThreadPoolExecutor(max_workers=1) as _ex:
                        _future = _ex.submit(
                            emb_gen.generate_llm_combined,
                            thumb, modes,
                            max_tags=gen_tags_cfg.get('max', 10),
                            max_description_words=gen_desc_cfg.get('max', 100),
                            max_title_words=gen_title_cfg.get('max', 5),
                            bioclip_context=bioclip_context,
                            category_hint=category_hint,
                            location_hint=location_hint,
                            vernacular_name=vernacular_name,
                        )
                        try:
                            combined = _future.result(timeout=_LLM_TIMEOUT)
                            llm_results.update(combined)
                        except _FuturesTimeout:
                            self.log_message.emit(
                                f"⏰ LLM timeout ({_LLM_TIMEOUT}s) su {fname} — foto saltata",
                                "warning")
                            with self._stats_lock:
                                stats['model_timeouts'].setdefault(pkey, set()).add('llm')
                except Exception as e:
                    self.log_message.emit(f"⚠️ LLM {fname}: {e}", "warning")
                t_llm_end = time.time()

                # Pulisci cache immagine LLM
                emb_gen._cleanup_llm_image_cache()

                # ⏱ Timer diagnostico per-fase LLM
                queue_wait_ms = (t_prep_wait - t_start) * 1000
                thumb_load_ms = (t_thumb_load - t_prep_wait) * 1000
                llm_call_ms = (t_llm_end - t_llm_start) * 1000
                total_ms = (t_llm_end - t_start) * 1000
                overhead_ms = total_ms - llm_call_ms
                self.log_message.emit(
                    f"⏱ LLM {fname}: totale {total_ms:.0f}ms "
                    f"(coda {queue_wait_ms:.0f}ms + thumb {thumb_load_ms:.0f}ms + "
                    f"LLM {llm_call_ms:.0f}ms + overhead {overhead_ms - queue_wait_ms - thumb_load_ms:.0f}ms)",
                    "debug"
                )

                # Costruisci update dict per DB
                update_data = {'llm_generated': True}

                # Tags
                if llm_results['tags']:
                    llm_tags = llm_results['tags']
                    # Estrai nome scientifico da bioclip_context per normalize_tags
                    sci_name = None
                    if bioclip_context:
                        sci_name = bioclip_context.split('(')[0].split(',')[0].strip() or None

                    final_tags = normalize_tags(
                        llm_tags, scientific_name=sci_name, vernacular_name=vernacular_name
                    )

                    # Aggiungi città geo come tag (plugin o builtin)
                    if geo_hierarchy:
                        try:
                            if _geo_plugin is not None:
                                city_tag = _geo_plugin.get_geo_leaf(geo_hierarchy)
                            else:
                                from geo_enricher import get_geo_leaf
                                city_tag = get_geo_leaf(geo_hierarchy)
                            if city_tag and city_tag.lower() not in {t.lower() for t in final_tags}:
                                final_tags.append(city_tag)
                        except Exception:
                            pass

                    update_data['llm_tags'] = json.dumps(final_tags, ensure_ascii=False)
                    self.log_message.emit(f"🏷️ LLM tags {fname}: {len(final_tags)} tag", "debug")
                    with self._stats_lock:
                        stats['with_tags'] += 1
                        stats['llm_tags'] += 1

                # Descrizione
                if llm_results['description']:
                    update_data['description'] = llm_results['description']
                    self.log_message.emit(f"📝 LLM desc {fname}: {len(llm_results['description'])} car", "debug")
                    with self._stats_lock:
                        stats['llm_desc'] += 1

                # Titolo
                if llm_results['title']:
                    update_data['title'] = llm_results['title']
                    self.log_message.emit(f"📌 LLM title {fname}: {llm_results['title']}", "debug")
                    with self._stats_lock:
                        stats['llm_title'] += 1

                # Aggiorna DB
                with self._db_lock:
                    db_manager.update_image(file_hash, update_data)

            except Exception as e:
                self.log_message.emit(f"❌ LLM {fname}: {e}", "error")
                import traceback
                self.log_message.emit(f"Traceback: {traceback.format_exc()}", "error")

            # Ultimo consumatore del file disco — cancella il JPEG
            disk_ref.release()

            processed += 1
            self._emit_progress_throttled('llm', processed, total)

            # GC periodico — libera buffer accumulati (psd-tools, PIL, numpy)
            if processed % 100 == 0:
                import gc
                gc.collect()

    # ─────────────────────────────────────────────────────────────
    # THREAD EXIFTOOL (produttore — estrae EXIF + distribuisce su code)
    # ─────────────────────────────────────────────────────────────
    def _thread_exiftool(self, images_to_process, prep_cache,
                         raw_processor, config, db_manager,
                         processing_mode, emb_flags, llm_gen_config,
                         stats, total_to_process,
                         model_queues, barrier_modelli, llm_queue, llm_active,
                         temp_dir=None, disk_consumers=0,
                         geo_plugin=None, geo_plugin_cfg=None):
        """Thread ExifTool (produttore).

        Per ogni immagine:
          1. Lettura unica da USB in RAM
          2. File temp su SSD (temp_dir configurabile)
          3. EXIF + geo + hash + thumbnail in parallelo
          4. DB INSERT
          5. Crea PhotoBarrier per questa foto
          6. Distribuisce (image_path, barrier) su tutte le code modello attive
             → la backpressure di Queue(maxsize) blocca ExifTool se un modello è lento
          7. Se nessun modello attivo, accoda direttamente in llm_queue

        Al termine invia sentinella None a ogni coda modello e alla llm_queue.
        """
        _has_model_queues = bool(model_queues)
        _feed_llm_direct  = llm_active and not _has_model_queues
        _EXIFTOOL_RESTART_EVERY = 200
        _mem_diag_prev = 0.0  # ultimo commit campionato (MB), per la diagnostica memoria

        for i, image_path in enumerate(images_to_process, 1):
            if not self._wait_if_paused():
                break

            # Reset periodico ExifTool stay_open
            if i > 1 and i % _EXIFTOOL_RESTART_EVERY == 0:
                try:
                    from raw_processor import get_exiftool
                    get_exiftool().restart()
                    self.log_message.emit(
                        f"🔄 ExifTool stay_open riavviato (foto {i})", "info")
                except Exception:
                    pass

            # GC periodico — copre il caso LLM disabilitato (prep_cache pulita da PhotoBarrier,
            # ma buffer psd-tools/PIL/numpy nel heap Python vanno rilasciati esplicitamente)
            if i % 100 == 0:
                import gc
                gc.collect()

            prep = self._prep_image(
                image_path, raw_processor, config, db_manager,
                processing_mode, emb_flags, llm_gen_config,
                temp_dir=temp_dir,
                geo_plugin=geo_plugin, geo_plugin_cfg=geo_plugin_cfg,
                disk_consumers=disk_consumers,
            )

            # Diagnostica memoria: ogni 25 foto, oppure subito se il commit del
            # processo salta di oltre 1 GB rispetto al campione precedente
            # (permette di individuare un file che gonfia la memoria).
            try:
                import psutil
                _mi = psutil.Process().memory_info()
                _rss_mb = _mi.rss / 1048576
                _vms_mb = _mi.vms / 1048576   # su Windows = commit privato
                _salto = _vms_mb - _mem_diag_prev
                if i % 25 == 0 or _salto > 1024:
                    try:
                        _sz_mb = image_path.stat().st_size / 1048576
                    except OSError:
                        _sz_mb = -1
                    _code = {mk: q.qsize() for mk, q in model_queues.items()}
                    self.log_message.emit(
                        f"🧮 MEM foto {i}/{total_to_process} {image_path.name} "
                        f"({_sz_mb:.0f} MB su disco): rss={_rss_mb:.0f} MB "
                        f"commit={_vms_mb:.0f} MB (Δ{_salto:+.0f}) "
                        f"prep_cache={len(prep_cache)} code={_code}",
                        "warning" if _salto > 1024 else "info")
                _mem_diag_prev = _vms_mb
            except Exception:
                logger.debug("Diagnostica memoria non disponibile", exc_info=True)

            if prep:
                # Chiave = percorso completo: nomi duplicati in sotto-cartelle diverse
                # non devono sovrascriversi a vicenda (causava stallo del thread LLM)
                prep_cache[str(image_path)] = prep
                with self._stats_lock:
                    stats['success'] += 1
                    if prep.get('altro_percorso'):
                        stats['altro_percorso'] += 1
                        stats['skipped_existing'] += 1
                    else:
                        stats['processed'] += 1
                    if prep.get('image_id'):
                        stats['processed_ids'].append(prep['image_id'])

                if _has_model_queues:
                    # Crea una barrier per questa foto: si sblocca quando tutti i
                    # thread modello hanno chiamato done() → accoda in llm_queue
                    _llm_q = llm_queue if llm_active else None
                    barrier = PhotoBarrier(barrier_modelli, _llm_q, image_path, prep_cache)
                    # Distribuisce su ogni coda modello con timeout per rispondere a stop/pausa
                    for mk, q in model_queues.items():
                        while self.is_running:
                            try:
                                q.put((image_path, barrier), timeout=0.2)
                                break
                            except queue.Full:
                                continue  # riprova dopo aver controllato is_running
                        if not self.is_running:
                            break
                elif _feed_llm_direct:
                    # Nessun modello attivo: LLM riceve direttamente
                    llm_queue.put(image_path)
            else:
                # Prep fallita: marker None in prep_cache per sbloccare eventuali attese
                prep_cache[str(image_path)] = None
                with self._stats_lock:
                    stats['errors'] += 1

                if _has_model_queues:
                    # Barrier vuota (nessun modello da aspettare): accoda subito in LLM se attivo
                    _llm_q = llm_queue if llm_active else None
                    barrier = PhotoBarrier([], _llm_q, image_path, prep_cache)
                    # barrier con pending vuoto → done() non viene mai chiamata,
                    # ma LLM vedrà prep=None e salterà la foto
                    # Alternativa più robusta: accodiamo None nei modelli per saltare,
                    # oppure accendiamo llm_queue direttamente se llm_active
                    if llm_active:
                        llm_queue.put(image_path)
                elif _feed_llm_direct and llm_active:
                    llm_queue.put(image_path)

            if not self.is_running:
                break

            self._emit_progress_throttled('exiftool', i, total_to_process)

        # Sentinelle di fine per ogni coda modello
        for mk, q in model_queues.items():
            q.put(None)

        # Sentinella LLM solo se ExifTool la gestisce direttamente (nessun modello attivo)
        if _feed_llm_direct:
            llm_queue.put(None)

        self.log_message.emit(
            f"✅ ExifTool completato: {stats.get('success', 0)}/{total_to_process} immagini preparate",
            "info"
        )

    # ─────────────────────────────────────────────────────────────
    # UTILITY
    # ─────────────────────────────────────────────────────────────
    def _cleanup_gpu_memory(self):
        """Libera memoria GPU al termine del processing."""
        try:
            import torch
            import gc
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
            elif torch.backends.mps.is_available():
                torch.mps.empty_cache()
            gc.collect()
        except Exception:
            pass

    def _prepare_image_for_ai_corrected(self, image_path, raw_processor, is_raw,
                                        target_size=1024, profile_name=None):
        """Prepara immagine PIL per modelli AI con dimensioni ottimali.
        Estrae a risoluzione massima per cache condivisa fra tutti i modelli.

        profile_name detta il METODO di estrazione (anteprima della fotocamera
        o sviluppo da rawpy). La dimensione resta target_size, che e' la
        massima fra i modelli attivi: l'immagine e' una sola e serve tutti.
        """
        try:
            if is_raw:
                self.log_message.emit(f"🔄 Preparazione RAW: {image_path.name}", "debug")
                pil_image = raw_processor.extract_thumbnail(
                    image_path, target_size=target_size, profile_name=profile_name)
                if pil_image:
                    return pil_image
                else:
                    self.log_message.emit(f"❌ Conversione RAW fallita: {image_path.name}", "error")
                    return None
            else:
                try:
                    from PIL import Image
                    with Image.open(image_path) as img:
                        pil_image = img.copy()
                        if pil_image.mode not in ['RGB', 'L']:
                            pil_image = pil_image.convert('RGB')
                        if max(pil_image.size) > target_size:
                            pil_image.thumbnail((target_size, target_size), Image.Resampling.LANCZOS)
                        return pil_image
                except Exception:
                    # PIL non riconosce il formato (es. PSD senza composite) —
                    # fallback a raw_processor che tenta ExifTool preview embedded
                    pil_image = raw_processor.extract_thumbnail(image_path, target_size=target_size)
                    if pil_image:
                        return pil_image
                    self.log_message.emit(f"⚠️ Thumbnail non estraibile: {image_path.name}", "warning")
                    return None
        except Exception as e:
            self.log_message.emit(f"❌ Errore prepare_image {image_path.name}: {e}", "error")
            return None


    def stop(self):
        """Ferma processing — tutti i thread controllano is_running e si fermano."""
        self.is_running = False

    def pause(self):
        """Pausa processing — tutti i thread si bloccano in _wait_if_paused()."""
        self.is_paused = True

    def resume(self):
        """Riprendi processing"""
        self.is_paused = False


class PluginStdoutReader(QThread):
    """Legge stdout di un subprocess plugin e traduce PROGRESS:n:total in signal."""

    plugin_progress = pyqtSignal(str, int, int)  # plugin_id, current, total
    plugin_log      = pyqtSignal(str, str)        # message, level
    plugin_finished = pyqtSignal(str)             # plugin_id

    def __init__(self, plugin_id: str, process: subprocess.Popen):
        super().__init__()
        self.plugin_id = plugin_id
        self.process   = process

    def run(self):
        try:
            for raw_line in self.process.stdout:
                line = raw_line.strip()
                if not line:
                    continue
                if line.startswith("PROGRESS:"):
                    # Formato atteso: PROGRESS:<current>:<total>
                    parts = line.split(":")
                    if len(parts) == 3:
                        try:
                            current = int(parts[1])
                            total   = int(parts[2])
                            self.plugin_progress.emit(self.plugin_id, current, total)
                        except ValueError:
                            pass
                elif line.startswith("DONE:"):
                    # Formato: DONE:<total>:<matched>:<not_matched>
                    parts = line.split(":")
                    if len(parts) == 4:
                        try:
                            total       = int(parts[1])
                            matched     = int(parts[2])
                            not_matched = int(parts[3])
                            self.plugin_log.emit(
                                f"[{self.plugin_id}] ✓ {matched} con nome  ✗ {not_matched} senza  (tot. {total})",
                                "success"
                            )
                        except ValueError:
                            pass
                elif line.startswith("ERROR:"):
                    self.plugin_log.emit(f"[{self.plugin_id}] {line}", "error")
                else:
                    self.plugin_log.emit(f"[{self.plugin_id}] {line}", "info")
            self.process.wait()
        except Exception as e:
            self.plugin_log.emit(f"[{self.plugin_id}] Errore lettura output: {e}", "error")
        finally:
            self.plugin_finished.emit(self.plugin_id)


class ProcessingTab(QWidget):
    # Emesso per bloccare/sbloccare il tab Plugin mentre i plugin girano
    plugins_lock = pyqtSignal(bool)  # True = blocca, False = sblocca

    def __init__(self, main_window):
        super().__init__(main_window)

        self.main_window = main_window
        self.config_path = main_window.config_path

        # Riutilizza EmbeddingGenerator centralizzato da MainWindow
        # (evita doppio caricamento modelli e doppio consumo VRAM)
        if hasattr(main_window, 'ai_models') and main_window.ai_models.get('initialized'):
            self.embedding_gen = main_window.ai_models.get('embedding_generator')
        else:
            self.embedding_gen = None

        self.worker = None
        self.images_to_process_count = 0
        self.processing_log_file = None  # File handle per log processing su disco
        self.catalog_path = None          # Path catalogo selezionato
        self.catalog_files = []           # Lista file dal catalogo

        # Plugin standalone scoperti via manifest (autodiscovery)
        self._discovered_plugins: list[dict] = []
        # Riferimenti UI per riga plugin: plugin_id → {check, bar, pb_widget}
        self._plugin_rows: dict[str, dict] = {}
        # Label modalità geo enricher (aggiornata in on_activated)
        self._geo_mode_label: 'QLabel | None' = None
        self._geo_mode_manifest: dict | None = None
        self._bionomen_lang_label: 'QLabel | None' = None
        # Combo preset PromptContext (None se plugin non installato)
        self._prompt_context_combo: 'QComboBox | None' = None
        # Segnato quando l'archivio cambia da un altro pannello (es. eliminazioni
        # dalla Gallery): il conteggio delle immagini da elaborare e' da rifare.
        self._archive_changed_elsewhere = False
        # Reader thread attivi durante esecuzione post-import
        self._active_plugin_readers: list[PluginStdoutReader] = []
        # Contatore plugin ancora in esecuzione (per sapere quando sbloccare il tab)
        self._plugins_running = 0
        # Cache model_key per cui setRange è già stato chiamato in questa sessione
        self._progress_range_set: set = set()
        # Contatore messaggi log per throttling trim documento
        self._log_msg_count = 0

        self.init_ui()
    
    def _get_config_path(self):
        """Determina il path del file di configurazione"""
        app_dir = get_app_dir()

        possible_configs = [
            app_dir / 'config_new.yaml',                      # Directory app
            Path.cwd() / 'config_new.yaml',                   # Directory corrente
            Path.home() / '.offgallery' / 'config_new.yaml',  # Home utente
        ]

        # Cerca primo config esistente
        for config_path in possible_configs:
            if config_path.exists():
                return str(config_path)

        # Se nessun config trovato, usa default
        return str(app_dir / 'config_new.yaml')

    # ─────────────────────────────────────────────────────────────
    # PLUGIN AUTODISCOVERY
    # ─────────────────────────────────────────────────────────────

    def _discover_standalone_plugins(self) -> list[dict]:
        """Scansiona plugins/**/manifest.json e ritorna i plugin di tipo 'standalone',
        ordinati per priority (default 100 se assente)."""
        plugins_dir = get_app_dir() / 'plugins'
        found = []
        if not plugins_dir.is_dir():
            return found
        for manifest_path in sorted(plugins_dir.rglob('manifest.json')):
            try:
                with open(manifest_path, 'r', encoding='utf-8') as f:
                    manifest = json.load(f)
                if manifest.get('type') == 'standalone':
                    manifest['_dir'] = str(manifest_path.parent)
                    found.append(manifest)
            except Exception as e:
                logger.warning(f"Errore lettura manifest {manifest_path}: {e}")
        found.sort(key=lambda m: m.get('priority', 100))
        return found

    def _build_plugins_section(self, parent_layout: 'QVBoxLayout'):
        """Costruisce il pannello Plugin nella colonna destra del GroupBox Generazione AI.

        Riceve un QVBoxLayout in cui aggiungere il titolo e le righe plugin.
        Se non ci sono plugin installati, non aggiunge nulla.
        """
        self._discovered_plugins = self._discover_standalone_plugins()
        if not self._discovered_plugins:
            # Nessun plugin standalone, ma il dropdown PromptContext va mostrato comunque
            self._build_prompt_context_row(parent_layout)
            parent_layout.addStretch()
            return

        # Stile progress bar plugin: gradiente blu, distinto dal gold dei modelli
        _pb_plugin_style = """
            QProgressBar { border: 1px solid #555; background: #2a2a2a;
                           border-radius: 3px; max-height: 8px; }
            QProgressBar::chunk { background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
                stop:0 #2563a8, stop:1 #4a90d9); border-radius: 2px; }
        """

        # Intestazione colonna Plugin (stile analogo ai separatori nella griglia modelli)
        hdr_w = QWidget()
        hdr_lay = QHBoxLayout(hdr_w)
        hdr_lay.setContentsMargins(0, 0, 0, 2)
        hdr_lay.setSpacing(4)
        hdr_l = QLabel("")
        hdr_l.setFixedHeight(1)
        hdr_l.setStyleSheet("background-color: #2563a8;")
        hdr_lay.addWidget(hdr_l, stretch=1)
        hdr_lbl = QLabel("Plugin")
        hdr_lbl.setStyleSheet("font-size: 10px; font-weight: bold; color: #4a90d9;")
        hdr_lay.addWidget(hdr_lbl)
        hdr_r = QLabel("")
        hdr_r.setFixedHeight(1)
        hdr_r.setStyleSheet("background-color: #2563a8;")
        hdr_lay.addWidget(hdr_r, stretch=1)
        parent_layout.addWidget(hdr_w)

        # Plugin già ordinati per priority da _discover_standalone_plugins — lista piatta
        for manifest in self._discovered_plugins:
                plugin_id   = manifest.get('id', '')
                plugin_name = manifest.get('name', plugin_id)
                # Descrizione nella lingua dell'interfaccia (description_en nei manifest)
                plugin_desc = (manifest.get('description_en') if current_language() == 'en' else None) \
                    or manifest.get('description', '')
                is_geo_enricher = manifest.get('plugin_type') == 'geo_enricher'
                # Descrizione breve: prima frase, max 40 caratteri
                short_desc = (plugin_desc[:40] + '…') if len(plugin_desc) > 40 else plugin_desc

                # Riga plugin: [checkbox] [nome] [desc/modalità] [progress bar]
                row_w = QWidget()
                row_lay = QHBoxLayout(row_w)
                row_lay.setContentsMargins(0, 2, 0, 2)
                row_lay.setSpacing(4)

                # Contenitore larghezza fissa per checkbox o indicatore — garantisce allineamento
                chk_container = QWidget()
                chk_container.setFixedWidth(20)
                chk_lay = QHBoxLayout(chk_container)
                chk_lay.setContentsMargins(0, 0, 0, 0)
                chk_lay.setSpacing(0)

                chk = QCheckBox()
                if is_geo_enricher:
                    chk.setChecked(True)
                    chk.setEnabled(False)
                    chk.setToolTip(t("processing.tooltip.plugin_always_on", name=plugin_name))
                    # Spunta visibile anche qui: "image: url(none)" la
                    # sopprimeva, lasciando un quadratino pieno. Il colore
                    # resta diverso dall'ambra delle altre caselle perche'
                    # segnala "sempre attivo, non modificabile".
                    _chk_svg = (get_app_dir() / 'assets' / 'check_disabled.svg').as_posix()
                    chk.setStyleSheet(
                        "QCheckBox::indicator:disabled:checked {"
                        "  background-color: #3A6A94;"
                        "  border: 1px solid #8A8A8A;"
                        "  border-radius: 3px;"
                        f"  image: url({_chk_svg});"
                        "}"
                    )
                    chk_lay.addWidget(chk)
                else:
                    chk.setToolTip(t("processing.tooltip.plugin_enable", name=plugin_name))
                    chk_lay.addWidget(chk)
                row_lay.addWidget(chk_container)

                lbl = QLabel(plugin_name)
                lbl.setStyleSheet("font-size: 11px; font-weight: bold; color: #4a90d9;")
                lbl.setFixedWidth(120)
                row_lay.addWidget(lbl)

                if is_geo_enricher:
                    # Mostra la modalità corrente in ambra (letta dalla config del plugin)
                    _ui_lang = 'it'
                    try:
                        import yaml as _yaml_ui
                        _app_cfg = _yaml_ui.safe_load(
                            (get_app_dir() / 'config_new.yaml').read_text(encoding='utf-8')
                        ) or {}
                        _ui_lang = _app_cfg.get('ui', {}).get('user_language', 'it')  # chiave reale (era 'language')
                    except Exception:
                        pass
                    _geo_cfg_path = manifest.get('_dir', '') and \
                        (get_app_dir() / 'plugins' / plugin_id / 'config.json')
                    _only_no_gps = False
                    try:
                        if _geo_cfg_path and Path(_geo_cfg_path).exists():
                            import json as _json_ui
                            _only_no_gps = _json_ui.loads(
                                Path(_geo_cfg_path).read_text(encoding='utf-8')
                            ).get('only_no_gps', False)
                    except Exception:
                        pass
                    _labels = manifest.get('labels', {}).get(_ui_lang, manifest.get('labels', {}).get('it', {}))
                    if _only_no_gps:
                        _mode_str = _labels.get('processing.mode.only_no_gps', 'Solo no-GPS')
                    else:
                        _mode_str = _labels.get('processing.mode.all_gps', 'Solo GPS')
                    mode_lbl = QLabel(_mode_str)
                    mode_lbl.setStyleSheet("font-size: 9px; color: #C88B2E; font-weight: bold;")
                    row_lay.addWidget(mode_lbl)
                    # Salva riferimento per aggiornamento in on_activated()
                    self._geo_mode_label = mode_lbl
                    self._geo_mode_manifest = manifest
                elif plugin_id == 'bionomen':
                    # Sigla a 2 lettere della lingua nome comune in uso (stessa dimensione
                    # della label plugin, colore diverso). Aggiornata in on_activated().
                    lang_lbl = QLabel(self._bionomen_lang_sigla())
                    lang_lbl.setStyleSheet("font-size: 11px; font-weight: bold; color: #3FA66A;")
                    lang_lbl.setToolTip(t("processing.tooltip.bionomen_lang"))
                    row_lay.addWidget(lang_lbl)
                    self._bionomen_lang_label = lang_lbl
                    if short_desc:
                        desc_lbl = QLabel(short_desc)
                        desc_lbl.setStyleSheet("font-size: 9px; color: #7f8c8d;")
                        row_lay.addWidget(desc_lbl)
                elif short_desc:
                    desc_lbl = QLabel(short_desc)
                    desc_lbl.setStyleSheet("font-size: 9px; color: #7f8c8d;")
                    row_lay.addWidget(desc_lbl)

                # Progress bar a destra della riga, si espande nello spazio rimasto
                pb = QProgressBar()
                pb.setRange(0, 100)
                pb.setValue(0)
                pb.setTextVisible(False)
                pb.setStyleSheet(_pb_plugin_style)
                pb.setFixedHeight(8)
                pb.setMinimumWidth(60)
                pb.setVisible(False)
                row_lay.addWidget(pb, stretch=1)

                parent_layout.addWidget(row_w)
                self._plugin_rows[plugin_id] = {'check': chk, 'bar': pb}

        # --- Dropdown preset PromptContext (se plugin installato) ---
        self._build_prompt_context_row(parent_layout)

        parent_layout.addStretch()

    def _build_prompt_context_row(self, parent_layout: 'QVBoxLayout'):
        """Aggiunge il dropdown di selezione preset PromptContext alla colonna plugin.

        Se il plugin prompt_context non è installato o non ha preset, non aggiunge nulla.
        """
        try:
            import sys
            _pd = str(get_app_dir() / 'plugins')
            if _pd not in sys.path:
                sys.path.insert(0, _pd)
            from plugins.prompt_context.plugin import load_all_presets
            presets = load_all_presets()
        except Exception as e:
            logger.debug(f"PromptContext dropdown non disponibile: {e}")
            return

        # Separatore sottile prima della riga
        sep = QWidget()
        sep.setFixedHeight(1)
        sep.setStyleSheet("background-color: #3a3a3a;")
        parent_layout.addWidget(sep)

        row_w = QWidget()
        row_lay = QHBoxLayout(row_w)
        row_lay.setContentsMargins(0, 3, 0, 1)
        row_lay.setSpacing(4)

        lbl = QLabel("📋")
        lbl.setFixedWidth(18)
        lbl.setToolTip(t("processing.tooltip.prompt_context"))
        row_lay.addWidget(lbl)

        from PyQt6.QtWidgets import QComboBox as _QCB
        combo = _QCB()
        combo.setFixedHeight(20)
        combo.setStyleSheet(
            "QComboBox { font-size: 10px; background: #2a2a2a; color: #ccc;"
            "  border: 1px solid #555; border-radius: 3px; padding: 1px 4px; }"
            "QComboBox::drop-down { border: none; }"
            "QComboBox QAbstractItemView { background: #2a2a2a; color: #ccc; }"
        )
        combo.setToolTip(t("processing.tooltip.prompt_preset"))

        combo.addItem("⬜ Standard", "")
        for p in presets:
            icon = p.get('icon', '')
            name = p.get('name', p.get('id', ''))
            label = f"{icon} {name}".strip()
            combo.addItem(label, p.get('id', ''))

        # Leggi preset attivo dalla config
        try:
            import yaml as _yaml_pc
            cfg = _yaml_pc.safe_load(
                (get_app_dir() / 'config_new.yaml').read_text(encoding='utf-8')
            ) or {}
            active_id = cfg.get('prompt_context', {}).get('active_preset', '')
            for i in range(combo.count()):
                if combo.itemData(i) == active_id:
                    combo.setCurrentIndex(i)
                    break
        except Exception:
            pass

        combo.currentIndexChanged.connect(self._on_prompt_context_changed)
        self._prompt_context_combo = combo
        row_lay.addWidget(combo, stretch=1)

        parent_layout.addWidget(row_w)

    def _on_prompt_context_changed(self, _index: int):
        """Salva il preset selezionato in config e lo propaga all'EmbeddingGenerator."""
        if self._prompt_context_combo is None:
            return
        preset_id = self._prompt_context_combo.currentData() or ''
        try:
            import yaml as _yaml_pc
            cfg_path = get_app_dir() / 'config_new.yaml'
            cfg = _yaml_pc.safe_load(cfg_path.read_text(encoding='utf-8')) or {}
            if 'prompt_context' not in cfg:
                cfg['prompt_context'] = {}
            cfg['prompt_context']['enabled'] = True
            cfg['prompt_context']['active_preset'] = preset_id
            with open(cfg_path, 'w', encoding='utf-8') as f:
                _yaml_pc.dump(cfg, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
        except Exception as e:
            logger.warning(f"Errore salvataggio preset prompt_context: {e}")

        # Propaga a runtime all'EmbeddingGenerator se già inizializzato
        emb = self.embedding_gen
        if emb is not None and hasattr(emb, 'prompt_context_plugin') and emb.prompt_context_plugin is not None:
            try:
                emb.prompt_context_plugin.set_active_preset(preset_id)
            except Exception as e:
                logger.warning(f"Errore aggiornamento preset a runtime: {e}")

        preset_label = self._prompt_context_combo.currentText()
        logger.info(f"Preset contesto prompt: {preset_label!r} (id={preset_id!r})")

    def _refresh_prompt_context_combo(self) -> None:
        """Rilegge active_preset dalla config e aggiorna il dropdown senza triggerare il save."""
        if self._prompt_context_combo is None:
            return
        try:
            import yaml as _yaml_rpc
            cfg = _yaml_rpc.safe_load(
                (get_app_dir() / 'config_new.yaml').read_text(encoding='utf-8')
            ) or {}
            active_id = cfg.get('prompt_context', {}).get('active_preset', '')
        except Exception:
            return
        combo = self._prompt_context_combo
        combo.blockSignals(True)
        for i in range(combo.count()):
            if combo.itemData(i) == active_id:
                combo.setCurrentIndex(i)
                break
        combo.blockSignals(False)
        # Propaga anche all'EmbeddingGenerator se già caricato
        emb = self.embedding_gen
        if emb is not None and hasattr(emb, 'prompt_context_plugin') and emb.prompt_context_plugin:
            try:
                emb.prompt_context_plugin.set_active_preset(active_id)
            except Exception as e:
                logger.warning(f"Errore propagazione preset a EmbGen: {e}")

    def refresh_prompt_context_preset(self, preset_id: str) -> None:
        """Slot pubblico: aggiorna dropdown e EmbeddingGenerator con il preset scelto.
        Chiamato da main_window quando plugins_tab emette prompt_context_preset_changed."""
        if self._prompt_context_combo is None:
            return
        combo = self._prompt_context_combo
        combo.blockSignals(True)
        for i in range(combo.count()):
            if combo.itemData(i) == preset_id:
                combo.setCurrentIndex(i)
                break
        combo.blockSignals(False)
        emb = self.embedding_gen
        if emb is not None and hasattr(emb, 'prompt_context_plugin') and emb.prompt_context_plugin:
            try:
                emb.prompt_context_plugin.set_active_preset(preset_id)
            except Exception as e:
                logger.warning(f"Errore propagazione preset a EmbGen: {e}")
        logger.info(f"Preset contesto prompt aggiornato da plugins_tab: {preset_id!r}")

    def _bionomen_lang_sigla(self) -> str:
        """Sigla 2 lettere (maiuscola) della lingua nome comune BioNomen risolta.
        Rispetta language_mode del plugin (o eredita dall'interfaccia se 'auto')."""
        try:
            _bio_dir = get_app_dir() / 'plugins' / 'bionomen'
            if str(_bio_dir) not in sys.path:
                sys.path.insert(0, str(_bio_dir))
            import bionomen as _bio
            _og_cfg = getattr(self, 'config_path', None) or str(get_app_dir() / 'config_new.yaml')
            return (_bio.resolve_language(_og_cfg) or 'it')[:2].upper()
        except Exception:
            return 'IT'

    def on_images_removed_from_db(self, count: int) -> None:
        """Le immagini eliminate altrove non sono piu' elaborate: il conteggio va rifatto.

        Non si rilegge subito: la scansione puo' essere lunga su cartelle grandi e
        l'utente sta ancora lavorando in Gallery. Si segna il da farsi e si rilegge
        al rientro nel pannello, che e' il momento in cui il numero viene guardato.
        """
        self._archive_changed_elsewhere = True
        logger.debug("Gallery ha eliminato %d immagini: conteggio da rifare al rientro", count)

    def on_activated(self) -> None:
        """Chiamato da main_window quando si passa alla processing tab.
        Rilegge la config del geo enricher e aggiorna la label modalità.
        Sincronizza anche il dropdown preset prompt_context con la config.
        Rifà il conteggio se l'archivio è cambiato da un altro pannello."""
        if self._archive_changed_elsewhere:
            self._archive_changed_elsewhere = False
            try:
                self.scan_directory()
            except Exception as e:
                logger.warning("Riconteggio dopo eliminazione fallito: %s", e, exc_info=True)
        self._refresh_prompt_context_combo()
        # Aggiorna la sigla lingua BioNomen (la lingua può essere cambiata nel frattempo)
        if self._bionomen_lang_label is not None:
            self._bionomen_lang_label.setText(self._bionomen_lang_sigla())
        if self._geo_mode_label is None or self._geo_mode_manifest is None:
            return
        manifest = self._geo_mode_manifest
        plugin_id = manifest.get('id', '')
        _ui_lang = 'it'
        try:
            import yaml as _yaml_oa
            _app_cfg = _yaml_oa.safe_load(
                (get_app_dir() / 'config_new.yaml').read_text(encoding='utf-8')
            ) or {}
            _ui_lang = _app_cfg.get('ui', {}).get('user_language', 'it')  # chiave reale (era 'language')
        except Exception:
            pass
        _only_no_gps = False
        try:
            _geo_cfg_path = get_app_dir() / 'plugins' / plugin_id / 'config.json'
            if _geo_cfg_path.exists():
                import json as _json_oa
                _only_no_gps = _json_oa.loads(
                    _geo_cfg_path.read_text(encoding='utf-8')
                ).get('only_no_gps', False)
        except Exception:
            pass
        _labels = manifest.get('labels', {}).get(_ui_lang, manifest.get('labels', {}).get('it', {}))
        if _only_no_gps:
            _mode_str = _labels.get('processing.mode.only_no_gps', 'Geotag: solo foto senza GPS')
        else:
            _mode_str = _labels.get('processing.mode.all_gps', 'Geotag: tutte le foto')
        self._geo_mode_label.setText(_mode_str)

    # ─────────────────────────────────────────────────────────────
    # LANCIO PLUGIN POST-IMPORT
    # ─────────────────────────────────────────────────────────────

    def _launch_post_import_plugins(self, processed_ids=None):
        """Lancia in sequenza i plugin abilitati dopo il completamento dell'import.
        I plugin pre_llm già eseguiti dentro il worker vengono saltati.
        """
        # I plugin pre_llm sono già stati eseguiti se il worker li ha gestiti
        _pre_llm_ran = getattr(self.worker, '_pre_llm_plugins_ran', False)

        to_run = [
            m for m in self._discovered_plugins
            if self._plugin_rows.get(m.get('id', ''), {}).get('check', QCheckBox()).isChecked()
            and not (_pre_llm_ran and m.get('pipeline_stage') == 'pre_llm')
            and m.get('pipeline_stage') != 'pre_bioclip'
        ]
        if not to_run:
            return

        # Ottieni percorso DB dalla config
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                cfg = yaml.safe_load(f)
            db_path = cfg.get('paths', {}).get('database', '')
        except Exception:
            db_path = ''

        # Directory corrente selezionata
        current_dir = self.input_dir_label.text() if self.source_dir_radio.isChecked() else ''

        # Assicura che le colonne richieste dai plugin esistano nel DB
        if db_path:
            try:
                from db_manager_new import DatabaseManager
                _tmp_db = DatabaseManager(db_path)
                for _m in to_run:
                    _tmp_db.ensure_plugin_columns(_m)
                _tmp_db.close()
            except Exception as _e:
                logger.warning(f"ensure_plugin_columns: {_e}")

        # Blocca tab Plugin finché almeno un plugin gira
        self._plugins_running = len(to_run)
        self.plugins_lock.emit(True)

        # Lancia sequenzialmente: ogni plugin parte quando il precedente finisce
        # — implementato concatenando il signal plugin_finished
        self._plugin_queue = list(to_run)
        self._plugin_db_path = db_path
        self._plugin_dir = current_dir
        self._plugin_image_ids = processed_ids if processed_ids else None
        self._plugin_tmp_files = []
        self._launch_next_plugin()

    def _launch_next_plugin(self):
        """Lancia il prossimo plugin nella coda, se presente."""
        if not self._plugin_queue:
            return

        manifest   = self._plugin_queue.pop(0)
        plugin_id  = manifest.get('id', '')
        plugin_dir = manifest.get('_dir', '')
        entry_point = manifest.get('entry_point', '')

        # Plugin config_only senza subprocess headless: saltati silenziosamente.
        # Eccezione: geo_enricher ha un subprocess reale (es. geonames) e gira post-import
        # in overwrite mode per raffinare la geo_hierarchy del builtin.
        is_geo_enricher = manifest.get('plugin_type') == 'geo_enricher'
        if manifest.get('config_only', False) and not is_geo_enricher:
            self._on_plugin_finished(plugin_id)
            return

        entry_path = Path(plugin_dir) / entry_point
        if not entry_path.exists():
            self.add_log_message(
                f"⚠️ Plugin {plugin_id}: entry point non trovato ({entry_path})", "warning"
            )
            self._on_plugin_finished(plugin_id)
            return

        # Mostra progress bar
        row = self._plugin_rows.get(plugin_id, {})
        if row.get('bar'):
            row['bar'].setValue(0)
            row['bar'].setVisible(True)

        self.add_log_message(f"▶ Avvio plugin: {manifest.get('name', plugin_id)}", "info")

        # Costruisce comando — modalità headless (niente finestra Qt)
        cmd = [sys.executable, str(entry_path)]
        if self._plugin_db_path:
            cmd += ['--db', self._plugin_db_path]
        if self._plugin_dir:
            cmd += ['--directory', self._plugin_dir]

        # Scrive file temporaneo con gli ID immagini dell'import corrente
        _ids_tmp = None
        if self._plugin_image_ids is not None:
            import tempfile, json as _json
            _ids_tmp = tempfile.NamedTemporaryFile(
                mode='w', suffix='.json', delete=False, encoding='utf-8'
            )
            _json.dump(self._plugin_image_ids, _ids_tmp)
            _ids_tmp.flush()
            _ids_tmp.close()
            self._plugin_tmp_files.append(_ids_tmp.name)

        if is_geo_enricher:
            # GeoNames: ricalcola geo_hierarchy con più precisione del builtin.
            # overwrite=True sovrascrive la geo_hierarchy già assegnata durante import.
            cmd += ['--mode', 'overwrite', '--overwrite']
            if _ids_tmp:
                cmd += ['--ids-file', _ids_tmp.name]
        else:
            if _ids_tmp:
                cmd += ['--ids-file', _ids_tmp.name, '--mode', 'ids']
            else:
                cmd += ['--mode', 'unprocessed']

        config_json = Path(plugin_dir) / 'config.json'
        if config_json.exists():
            cmd += ['--config', str(config_json)]
        # Vedi sopra: solo ai plugin che dichiarano questa opzione.
        if _plugin_accetta_opzione(entry_path, '--offgallery-config'):
            try:
                _og_cfg = getattr(self, 'config_path', None)
                if _og_cfg and Path(_og_cfg).exists():
                    cmd += ['--offgallery-config', str(_og_cfg)]
            except Exception:
                logger.debug("config OffGallery non passato al plugin", exc_info=True)
        # Applica run_condition: bioclip_not_null → passa flag al subprocess
        if manifest.get('run_condition') == 'bioclip_not_null':
            cmd += ['--filter-bioclip']
        cmd += ['--headless']

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1
            )
        except Exception as e:
            self.add_log_message(f"⚠️ Plugin {plugin_id}: errore avvio — {e}", "error")
            self._on_plugin_finished(plugin_id)
            return

        # Avvia reader thread
        reader = PluginStdoutReader(plugin_id, proc)
        reader.plugin_progress.connect(self._on_plugin_progress)
        reader.plugin_log.connect(self.add_log_message)
        reader.plugin_finished.connect(self._on_plugin_finished)
        self._active_plugin_readers.append(reader)
        reader.start()

    def _on_plugin_progress(self, plugin_id: str, current: int, total: int):
        """Aggiorna la progress bar del plugin (usato sia da pre_llm che da post-import)."""
        row = self._plugin_rows.get(plugin_id, {})
        pb = row.get('bar')
        if pb:
            pb.setVisible(True)
            if total > 0:
                pb.setValue(int(current * 100 / total))

    def _on_plugin_finished(self, plugin_id: str):
        """Chiamato quando un plugin subprocess termina."""
        row = self._plugin_rows.get(plugin_id, {})
        pb = row.get('bar')
        if pb:
            pb.setVisible(True)
            pb.setValue(100)

        self.add_log_message(f"✅ Plugin completato: {plugin_id}", "success")

        self._plugins_running -= 1

        # Se ci sono altri plugin in coda, lancia il prossimo
        if self._plugin_queue:
            self._launch_next_plugin()
        elif self._plugins_running <= 0:
            # Tutti i plugin terminati: riabilita tab Plugin e pulsante Start
            self.plugins_lock.emit(False)
            self.start_btn.setEnabled(True)
            # Pulizia file temporanei IDs
            import os as _os
            for _f in getattr(self, '_plugin_tmp_files', []):
                try:
                    _os.unlink(_f)
                except Exception:
                    pass
            self._plugin_tmp_files = []

    def _build_sidecar_bar(self) -> 'QWidget':
        """Barra in cima alle tab: selettore modalità sidecar (Standard / Esteso)."""
        bar = QWidget()
        bar.setStyleSheet(
            "background-color: #1a3a50; border-radius: 5px; padding: 2px 4px;"
        )
        row = QHBoxLayout(bar)
        row.setContentsMargins(10, 5, 10, 5)
        row.setSpacing(10)

        lbl = QLabel(t("sidecar.mode.label"))
        lbl.setStyleSheet("color: #87CEEB; font-size: 11px; font-weight: bold; background: transparent;")
        row.addWidget(lbl)

        self._sidecar_mode_group = QButtonGroup(self)
        self._sidecar_std_radio = QRadioButton(t("sidecar.mode.standard"))
        self._sidecar_std_radio.setToolTip(t("sidecar.mode.tooltip.standard"))
        self._sidecar_std_radio.setStyleSheet("color: #87CEEB; font-size: 11px; background: transparent;")
        self._sidecar_ext_radio = QRadioButton(t("sidecar.mode.extended"))
        self._sidecar_ext_radio.setToolTip(t("sidecar.mode.tooltip.extended"))
        self._sidecar_ext_radio.setStyleSheet("color: #87CEEB; font-size: 11px; background: transparent;")
        self._sidecar_mode_group.addButton(self._sidecar_std_radio, 0)
        self._sidecar_mode_group.addButton(self._sidecar_ext_radio, 1)

        # Carica valore da config
        try:
            with open(self.config_path, 'r', encoding='utf-8') as _f:
                import yaml as _yaml
                _cfg = _yaml.safe_load(_f) or {}
            _naming = _cfg.get('export', {}).get('sidecar_naming', 'standard')
            if _naming in ('darktable', 'extended'):
                self._sidecar_ext_radio.setChecked(True)
            else:
                self._sidecar_std_radio.setChecked(True)
        except Exception:
            self._sidecar_std_radio.setChecked(True)

        self._sidecar_std_radio.toggled.connect(self._on_sidecar_mode_changed)
        self._sidecar_ext_radio.toggled.connect(self._on_sidecar_mode_changed)

        row.addWidget(self._sidecar_std_radio)
        row.addWidget(self._sidecar_ext_radio)
        row.addStretch()
        return bar

    def _on_sidecar_mode_changed(self):
        """Salva la modalità sidecar in config quando cambia il radio."""
        naming = 'extended' if self._sidecar_ext_radio.isChecked() else 'standard'
        try:
            with open(self.config_path, 'r', encoding='utf-8') as _f:
                import yaml as _yaml
                _cfg = _yaml.safe_load(_f) or {}
            _cfg.setdefault('export', {})['sidecar_naming'] = naming
            with open(self.config_path, 'w', encoding='utf-8') as _f:
                import yaml as _yaml2
                _yaml2.dump(_cfg, _f, allow_unicode=True, default_flow_style=False)
        except Exception as e:
            logger.warning(f"Impossibile salvare sidecar_naming in config: {e}")

    def _get_sidecar_style(self) -> str:
        """Restituisce 'standard' o 'extended' in base al radio attivo."""
        return 'extended' if self._sidecar_ext_radio.isChecked() else 'standard'

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 2)
        layout.setSpacing(2)

        # ===== BARRA MODALITÀ SIDECAR =====
        layout.addWidget(self._build_sidecar_bar())

        path_label_style = """
            QLabel {
                color: #2c3e50; padding: 4px 8px;
                background-color: #ecf0f1;
                border: 1px solid #bdc3c7;
                border-radius: 3px; font-size: 11px;
            }
        """

        # ===== SORGENTE IMMAGINI (unica sezione per dir + catalogo) =====
        source_group = QGroupBox(t("processing.group.source_icon"))
        fit_group_title(source_group)
        source_grid = QGridLayout()
        source_grid.setVerticalSpacing(2)
        source_grid.setHorizontalSpacing(6)

        self.source_btn_group = QButtonGroup()

        # --- Riga 0: Directory ---
        self.source_dir_radio = QRadioButton(t("processing.radio.source_dir_colon"))
        self.source_dir_radio.setChecked(True)
        self.source_dir_radio.setToolTip(t("processing.tooltip.source_dir"))
        self.source_btn_group.addButton(self.source_dir_radio, 0)
        source_grid.addWidget(self.source_dir_radio, 0, 0)

        # Campo percorso scrivibile: su Linux i percorsi si copiano dal
        # terminale, e una QLabel costringeva a navigare col dialog.
        # Il percorso digitato viene validato alla pressione di Invio o
        # quando il campo perde il fuoco.
        self.input_dir_label = QLineEdit()
        self.input_dir_label.setPlaceholderText(t("processing.label.no_dir"))
        # Stile proprio: path_label_style è scritto per QLabel e non si
        # applicherebbe a un QLineEdit
        self.input_dir_label.setStyleSheet("""
            QLineEdit {
                color: #2c3e50; padding: 4px 8px;
                background-color: #ecf0f1;
                border: 1px solid #bdc3c7;
                border-radius: 3px; font-size: 11px;
            }
        """)
        self.input_dir_label.setClearButtonEnabled(True)
        self.input_dir_label.returnPressed.connect(self._on_input_dir_return)
        self.input_dir_label.editingFinished.connect(self._on_input_dir_typed)
        source_grid.addWidget(self.input_dir_label, 0, 1)

        self.browse_btn = QPushButton(t("processing.btn.select"))
        self.browse_btn.clicked.connect(self.select_input_directory)
        self.browse_btn.setFixedWidth(90)
        source_grid.addWidget(self.browse_btn, 0, 2)

        self.refresh_btn = QPushButton("🔄")
        self.refresh_btn.clicked.connect(self.refresh_scan)
        self.refresh_btn.setFixedWidth(32)
        self.refresh_btn.setToolTip(t("processing.tooltip.refresh"))
        source_grid.addWidget(self.refresh_btn, 0, 3)

        self.include_subdirs_cb = QCheckBox(t("processing.check.subdirs"))
        self.include_subdirs_cb.setToolTip(t("processing.tooltip.subdirs"))
        self.include_subdirs_cb.stateChanged.connect(self._on_subdirs_changed)
        source_grid.addWidget(self.include_subdirs_cb, 0, 4)

        # --- Riga 1: Catalogo Lightroom ---
        self.source_catalog_radio = QRadioButton(t("processing.radio.source_catalog_colon"))
        self.source_catalog_radio.setToolTip(t("processing.tooltip.source_catalog"))
        self.source_btn_group.addButton(self.source_catalog_radio, 1)
        source_grid.addWidget(self.source_catalog_radio, 1, 0)

        self.catalog_path_label = QLabel(t("processing.label.no_catalog_selected"))
        self.catalog_path_label.setStyleSheet(path_label_style)
        source_grid.addWidget(self.catalog_path_label, 1, 1)

        self.catalog_browse_btn = QPushButton(t("processing.btn.select"))
        self.catalog_browse_btn.setFixedWidth(90)
        self.catalog_browse_btn.clicked.connect(self.select_catalog)
        self.catalog_browse_btn.setEnabled(False)
        source_grid.addWidget(self.catalog_browse_btn, 1, 2)

        # Info catalogo (span colonne 1-4)
        self.catalog_info_label = QLabel("")
        self.catalog_info_label.setStyleSheet("color: #27ae60; font-size: 10px; font-style: italic;")
        self.catalog_info_label.setVisible(False)
        source_grid.addWidget(self.catalog_info_label, 2, 1, 1, 4)

        # Riga status integrata nel gruppo sorgente (risparmia un QGroupBox)
        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        self.scan_label = QLabel(t("processing.label.select_source"))
        self.scan_label.setStyleSheet("font-size: 10px; color: #7f8c8d;")
        status_row.addWidget(self.scan_label)
        status_row.addStretch()
        source_grid.addLayout(status_row, 3, 0, 1, 5)

        source_grid.setColumnStretch(1, 1)  # Path label si espande
        source_group.setLayout(source_grid)
        layout.addWidget(source_group)

        self.source_btn_group.idClicked.connect(self._on_source_changed)

        # ===== MODALITÀ + GENERAZIONE AI (fianco a fianco) =====
        mid_layout = QHBoxLayout()
        mid_layout.setSpacing(4)

        # --- Modalità Processing ---
        options_group = QGroupBox(t("processing.group.mode"))
        fit_group_title(options_group)
        options_layout = QVBoxLayout()
        options_layout.setContentsMargins(6, 4, 6, 4)
        options_layout.setSpacing(2)

        self.processing_mode_group = QButtonGroup()

        self.mode_new_only = QRadioButton(t("processing.radio.new_only"))
        self.mode_new_only.setChecked(True)
        self.mode_new_only.setToolTip(t("processing.tooltip.mode_new_only"))
        self.processing_mode_group.addButton(self.mode_new_only, 0)
        options_layout.addWidget(self.mode_new_only)

        self.mode_new_plus_errors = QRadioButton(t("processing.radio.new_errors"))
        self.mode_new_plus_errors.setToolTip(t("processing.tooltip.mode_new_errors"))
        self.processing_mode_group.addButton(self.mode_new_plus_errors, 1)
        options_layout.addWidget(self.mode_new_plus_errors)

        self.mode_reprocess_all = QRadioButton(t("processing.radio.reprocess_all"))
        self.mode_reprocess_all.setToolTip(t("processing.tooltip.mode_reprocess_all"))
        self.processing_mode_group.addButton(self.mode_reprocess_all, 2)

        options_layout.addWidget(self.mode_reprocess_all)

        self.processing_mode_group.idClicked.connect(self.update_start_button_state)

        self.enable_file_log_cb = QCheckBox(t("processing.check.file_log"))
        self.enable_file_log_cb.setToolTip(t("processing.tooltip.file_log"))
        self.enable_file_log_cb.setChecked(False)
        options_layout.addWidget(self.enable_file_log_cb)
        options_layout.addStretch()

        # Pulsanti comando dentro il box modalità
        _btn_layout = QHBoxLayout()
        _btn_layout.setContentsMargins(0, 4, 0, 0)
        _btn_layout.setSpacing(4)
        self.start_btn = QPushButton(t("processing.btn.start"))
        self.start_btn.clicked.connect(self.start_processing)
        self.start_btn.setStyleSheet("font-weight: bold; background-color: #2e7d32;")
        _btn_layout.addWidget(self.start_btn)
        self.pause_btn = QPushButton(t("processing.btn.pause"))
        self.pause_btn.clicked.connect(self.pause_processing)
        self.pause_btn.setEnabled(False)
        _btn_layout.addWidget(self.pause_btn)
        self.stop_btn = QPushButton(t("processing.btn.stop"))
        self.stop_btn.clicked.connect(self.stop_processing)
        self.stop_btn.setEnabled(False)
        _btn_layout.addWidget(self.stop_btn)
        options_layout.addLayout(_btn_layout)

        options_group.setLayout(options_layout)
        mid_layout.addWidget(options_group, stretch=1)

        # --- Modelli AI (griglia unica: embedding + LLM con progress bar per modello) ---
        models_group = QWidget()
        models_grid = QGridLayout()
        models_grid.setHorizontalSpacing(4)
        models_grid.setVerticalSpacing(1)
        models_grid.setContentsMargins(6, 3, 6, 3)

        # Stile progress bar compatta per singolo modello
        _pb_style = """
            QProgressBar { border: 1px solid #555; background: #2a2a2a;
                           border-radius: 3px; max-height: 8px; }
            QProgressBar::chunk { background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
                stop:0 #C88B2E, stop:1 #E0A84A); border-radius: 2px; }
        """

        # Colonne: 0=Nome  1=Genera  2=Sovrascrivi  3=Max  4=ProgressBar
        #
        # Riga 0: header
        _COL_NAME, _COL_GEN, _COL_OVR, _COL_MAX, _COL_BAR = range(5)
        _hdr_style = "font-weight: bold; font-size: 10px;"

        # Header: solo Genera / Sovrascrivi / Max (le altre colonne senza header)
        for ci, col_text in [(_COL_GEN, t("processing.label.col_generate")),
                             (_COL_OVR, t("processing.label.col_overwrite")),
                             (_COL_MAX, t("processing.label.col_max"))]:
            _h = QLabel(col_text)
            _h.setStyleSheet(_hdr_style)
            _h.setAlignment(Qt.AlignmentFlag.AlignCenter)
            models_grid.addWidget(_h, 0, ci)

        _cur_row = 1  # riga corrente nella griglia

        # === Separatore Preparazione + riga ExifTool ===
        _sep_prep = QWidget()
        _sep_prep_lay = QHBoxLayout(_sep_prep)
        _sep_prep_lay.setContentsMargins(0, 2, 0, 1)
        _sep_prep_lay.setSpacing(4)
        _sep_prep_l = QLabel("")
        _sep_prep_l.setFixedHeight(1)
        _sep_prep_l.setStyleSheet("background-color: #bdc3c7;")
        _sep_prep_lay.addWidget(_sep_prep_l, stretch=1)
        _sep_prep_lbl = QLabel(t("processing.label.preparation"))
        _sep_prep_lbl.setStyleSheet("font-size: 10px; font-weight: bold; color: #7f8c8d;")
        _sep_prep_lay.addWidget(_sep_prep_lbl)
        _sep_prep_r = QLabel("")
        _sep_prep_r.setFixedHeight(1)
        _sep_prep_r.setStyleSheet("background-color: #bdc3c7;")
        _sep_prep_lay.addWidget(_sep_prep_r, stretch=1)
        models_grid.addWidget(_sep_prep, _cur_row, 0, 1, 5); _cur_row += 1

        # Riga ExifTool (estrazione metadati + thumbnail)
        _exif_name_w = QWidget()
        _exif_name_lay = QHBoxLayout(_exif_name_w)
        _exif_name_lay.setContentsMargins(0, 0, 0, 0)
        _exif_name_lay.setSpacing(4)
        _exif_lbl = QLabel("ExifTool")
        _exif_lbl.setStyleSheet("font-size: 10px;")
        _exif_name_lay.addWidget(_exif_lbl)
        _exif_desc = QLabel(t("processing.check.exiftool"))
        _exif_desc.setStyleSheet("font-size: 9px; color: #7f8c8d;")
        _exif_name_lay.addWidget(_exif_desc)
        _exif_name_lay.addStretch()
        models_grid.addWidget(_exif_name_w, _cur_row, _COL_NAME)
        self.pt_exif_bar = QProgressBar()
        self.pt_exif_bar.setRange(0, 100)
        self.pt_exif_bar.setValue(0)
        self.pt_exif_bar.setTextVisible(False)
        self.pt_exif_bar.setStyleSheet(_pb_style)
        self.pt_exif_bar.setFixedHeight(8)
        models_grid.addWidget(self.pt_exif_bar, _cur_row, _COL_BAR)
        _cur_row += 1

        # === Separatore Modelli Embedding ===
        _sep_emb = QWidget()
        _sep_emb_lay = QHBoxLayout(_sep_emb)
        _sep_emb_lay.setContentsMargins(0, 2, 0, 1)
        _sep_emb_lay.setSpacing(4)
        _sep_emb_l = QLabel("")
        _sep_emb_l.setFixedHeight(1)
        _sep_emb_l.setStyleSheet("background-color: #bdc3c7;")
        _sep_emb_lay.addWidget(_sep_emb_l, stretch=1)
        _sep_emb_lbl = QLabel(t("processing.label.embedding_models"))
        _sep_emb_lbl.setStyleSheet("font-size: 10px; font-weight: bold; color: #7f8c8d;")
        _sep_emb_lay.addWidget(_sep_emb_lbl)
        _sep_emb_r = QLabel("")
        _sep_emb_r.setFixedHeight(1)
        _sep_emb_r.setStyleSheet("background-color: #bdc3c7;")
        _sep_emb_lay.addWidget(_sep_emb_r, stretch=1)
        models_grid.addWidget(_sep_emb, _cur_row, 0, 1, 5); _cur_row += 1

        # === Helper: aggiunge riga modello embedding ===
        def _add_emb_row(row, label, description):
            # Nome + descrizione nella stessa cella
            name_w = QWidget()
            name_lay = QHBoxLayout(name_w)
            name_lay.setContentsMargins(0, 0, 0, 0)
            name_lay.setSpacing(4)
            lbl = QLabel(label)
            lbl.setStyleSheet("font-size: 10px;")
            name_lay.addWidget(lbl)
            desc_lbl = QLabel(description)
            desc_lbl.setStyleSheet("font-size: 9px; color: #7f8c8d;")
            name_lay.addWidget(desc_lbl)
            name_lay.addStretch()
            models_grid.addWidget(name_w, row, _COL_NAME)
            chk = QCheckBox()
            chk.setToolTip(t("processing.tooltip.model_enable", model=label))
            models_grid.addWidget(chk, row, _COL_GEN, alignment=Qt.AlignmentFlag.AlignCenter)
            sovr = QCheckBox()
            sovr.setToolTip(t("processing.tooltip.model_overwrite", model=label))
            sovr.setEnabled(False)
            models_grid.addWidget(sovr, row, _COL_OVR, alignment=Qt.AlignmentFlag.AlignCenter)
            # Col Max vuota per embedding
            pb = QProgressBar()
            pb.setRange(0, 100)
            pb.setValue(0)
            pb.setTextVisible(False)
            pb.setStyleSheet(_pb_style)
            pb.setFixedHeight(8)
            models_grid.addWidget(pb, row, _COL_BAR)
            chk.stateChanged.connect(lambda state, s=sovr: s.setEnabled(state == 2))
            return chk, sovr, pb, lbl

        self.pt_clip_check, self.pt_clip_overwrite, self.pt_clip_bar, self.pt_clip_lbl = \
            _add_emb_row(_cur_row, 'SigLIP', t("processing.check.clip")); _cur_row += 1

        self.pt_dinov2_check, self.pt_dinov2_overwrite, self.pt_dinov2_bar, self.pt_dinov2_lbl = \
            _add_emb_row(_cur_row, 'DINOv2', t("processing.check.dinov2")); _cur_row += 1

        self.pt_bioclip_check, self.pt_bioclip_overwrite, self.pt_bioclip_bar, self.pt_bioclip_lbl = \
            _add_emb_row(_cur_row, 'BioCLIP', t("processing.check.bioclip")); _cur_row += 1

        self.pt_aesthetic_check, self.pt_aesthetic_overwrite, self.pt_aesthetic_bar, self.pt_aesthetic_lbl = \
            _add_emb_row(_cur_row, 'Aesthetic', t("processing.check.aesthetic")); _cur_row += 1

        self.pt_musiq_check, self.pt_musiq_overwrite, self.pt_musiq_bar, self.pt_musiq_lbl = \
            _add_emb_row(_cur_row, 'Technical', t("processing.check.technical")); _cur_row += 1

        # Separatore embedding / LLM con label
        _sep_w = QWidget()
        _sep_lay = QHBoxLayout(_sep_w)
        _sep_lay.setContentsMargins(0, 2, 0, 1)
        _sep_lay.setSpacing(4)
        _sep_line_l = QLabel("")
        _sep_line_l.setFixedHeight(1)
        _sep_line_l.setStyleSheet("background-color: #bdc3c7;")
        _sep_lay.addWidget(_sep_line_l, stretch=1)
        _sep_lbl = QLabel("LLM Vision")
        _sep_lbl.setStyleSheet("font-size: 10px; font-weight: bold; color: #7f8c8d;")
        _sep_lay.addWidget(_sep_lbl)
        _sep_line_r = QLabel("")
        _sep_line_r.setFixedHeight(1)
        _sep_line_r.setStyleSheet("background-color: #bdc3c7;")
        _sep_lay.addWidget(_sep_line_r, stretch=1)
        models_grid.addWidget(_sep_w, _cur_row, 0, 1, 5); _cur_row += 1

        # === Helper: aggiunge riga LLM (senza progress bar individuale) ===
        def _add_llm_row(row, label, tooltip_chk, tooltip_sovr, spin_min, spin_max, spin_val):
            lbl = QLabel(label)
            lbl.setStyleSheet("font-size: 11px;")
            lbl.setMinimumHeight(26)
            models_grid.addWidget(lbl, row, _COL_NAME)
            chk = QCheckBox()
            chk.setToolTip(tooltip_chk)
            models_grid.addWidget(chk, row, _COL_GEN, alignment=Qt.AlignmentFlag.AlignCenter)
            sovr = QCheckBox()
            sovr.setToolTip(tooltip_sovr)
            sovr.setEnabled(False)
            models_grid.addWidget(sovr, row, _COL_OVR, alignment=Qt.AlignmentFlag.AlignCenter)
            spin = QSpinBox()
            spin.setRange(spin_min, spin_max)
            spin.setValue(spin_val)
            spin.setEnabled(False)
            spin.setFixedWidth(50)
            spin.setMinimumHeight(26)
            models_grid.addWidget(spin, row, _COL_MAX)
            chk.stateChanged.connect(lambda state, s=sovr, sp=spin: (
                s.setEnabled(state == 2), sp.setEnabled(state == 2)))
            return chk, sovr, spin

        self.pt_gen_tags_check, self.pt_gen_tags_overwrite, self.pt_llm_max_tags = \
            _add_llm_row(_cur_row, t("processing.label.row_tags_colon"),
                         t("processing.tooltip.gen_tags"), t("processing.tooltip.overwrite_tags"),
                         1, 20, 10); _cur_row += 1

        self.pt_gen_desc_check, self.pt_gen_desc_overwrite, self.pt_llm_max_words = \
            _add_llm_row(_cur_row, t("processing.label.row_desc_colon"),
                         t("processing.tooltip.gen_desc"), t("processing.tooltip.overwrite_desc"),
                         20, 300, 100); _cur_row += 1

        self.pt_gen_title_check, self.pt_gen_title_overwrite, self.pt_llm_max_title = \
            _add_llm_row(_cur_row, t("processing.label.row_title_colon"),
                         t("processing.tooltip.gen_title"), t("processing.tooltip.overwrite_title"),
                         1, 10, 5)

        # Auto-salvataggio impostazioni LLM: ogni modifica è persista nel YAML
        for _chk in (self.pt_gen_tags_check, self.pt_gen_tags_overwrite,
                     self.pt_gen_desc_check, self.pt_gen_desc_overwrite,
                     self.pt_gen_title_check, self.pt_gen_title_overwrite):
            _chk.toggled.connect(self._autosave_llm_config)
        for _spin in (self.pt_llm_max_tags, self.pt_llm_max_words, self.pt_llm_max_title):
            _spin.editingFinished.connect(self._autosave_llm_config)

        # Progress bar unica LLM (span su tutte e 3 le righe LLM, colonna BAR+LED)
        self.pt_llm_bar = QProgressBar()
        self.pt_llm_bar.setRange(0, 100)
        self.pt_llm_bar.setValue(0)
        self.pt_llm_bar.setTextVisible(False)
        self.pt_llm_bar.setStyleSheet(_pb_style)
        self.pt_llm_bar.setFixedHeight(8)
        _llm_first_row = _cur_row - 2  # prima riga LLM (Tags)
        models_grid.addWidget(self.pt_llm_bar, _llm_first_row, _COL_BAR, 3, 1)
        _cur_row += 1

        # (riga info rimossa — lo spazio è recuperato per ExifTool)

        # Larghezze colonne
        models_grid.setColumnMinimumWidth(_COL_NAME, 75)
        models_grid.setColumnMinimumWidth(_COL_GEN, 22)
        models_grid.setColumnMinimumWidth(_COL_OVR, 22)
        models_grid.setColumnMinimumWidth(_COL_MAX, 40)
        models_grid.setColumnStretch(_COL_BAR, 1)  # progress bar si espande

        # Layout interno del GroupBox: griglia modelli a sinistra, plugin a destra
        _inner_layout = QHBoxLayout()
        _inner_layout.setSpacing(8)
        _inner_layout.setContentsMargins(0, 0, 0, 0)

        _models_widget = QWidget()
        _models_widget.setLayout(models_grid)
        _inner_layout.addWidget(_models_widget, stretch=3)

        # Separatore verticale tra modelli e plugin
        _vsep = QWidget()
        _vsep.setFixedWidth(1)
        _vsep.setStyleSheet("background-color: #444;")
        _inner_layout.addWidget(_vsep)

        # Colonna Plugin (costruita da _build_plugins_section)
        _plugins_col = QVBoxLayout()
        _plugins_col.setSpacing(2)
        _plugins_col.setContentsMargins(4, 3, 4, 3)
        self._build_plugins_section(_plugins_col)

        _plugins_widget = QWidget()
        _plugins_widget.setLayout(_plugins_col)
        _inner_layout.addWidget(_plugins_widget, stretch=2)

        models_group.setLayout(_inner_layout)
        mid_layout.addWidget(models_group, stretch=2)

        layout.addLayout(mid_layout)


        # ===== TERMINAL LOG (si espande per riempire lo spazio disponibile) =====
        terminal_group = QGroupBox(t("processing.group.terminal_log"))
        fit_group_title(terminal_group)
        self._terminal_group = terminal_group
        terminal_layout = QVBoxLayout()
        terminal_layout.setContentsMargins(5, 2, 5, 2)

        self.log_display = QTextEdit()
        self.log_display.setMinimumHeight(80)
        self.log_display.setFont(QFont("Courier New", 10))
        self.log_display.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.log_display.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.log_display.setStyleSheet("""
            QTextEdit {
                background-color: #000000; color: #00ff00;
                border: 2px solid #333333; border-radius: 6px; padding: 3px;
                font-family: 'Courier New', 'Monaco', monospace; font-size: 10px;
            }
            QScrollBar:vertical { background-color: #1a1a1a; width: 14px;
                border: 1px solid #333333; border-radius: 7px; }
            QScrollBar::handle:vertical { background-color: #00ff00; border-radius: 6px;
                min-height: 20px; margin: 2px; }
            QScrollBar::handle:vertical:hover { background-color: #00cc00; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
        """)
        self.log_display.setReadOnly(True)
        self.log_display.textChanged.connect(self._auto_scroll_terminal)

        terminal_layout.addWidget(self.log_display)
        terminal_group.setLayout(terminal_layout)
        layout.addWidget(terminal_group, stretch=1)  # stretch=1: prende tutto lo spazio rimanente

        # Carica directory salvata e impostazioni LLM
        self.load_saved_input_directory()

        # Messaggio di benvenuto nel terminale
        self._init_terminal_welcome()
    
    def _auto_scroll_terminal(self):
        """Auto-scroll del terminale alle ultime righe"""
        try:
            scrollbar = self.log_display.verticalScrollBar()
            scrollbar.setValue(scrollbar.maximum())
        except Exception as e:
            logger.debug(f"Errore auto-scroll: {e}")
    
    def _init_terminal_welcome(self):
        """Inizializza il terminale con messaggio di benvenuto e scarica il log di avvio."""
        try:
            self.log_display.clear()
            welcome_msg = """<span style="color: #00ff00; font-weight: bold;">
==================================================
    OFFGALLERY PROCESSING TERMINAL v1.0
==================================================</span>
<span style="color: #00cc00;">System initialized and ready for image processing...</span>
"""
            self.log_display.append(welcome_msg)

            # Scarica i messaggi accumulati durante il caricamento modelli (prima che la tab esistesse)
            if self.embedding_gen and self.embedding_gen.startup_log:
                self.add_log_message("── Log avvio modelli AI ──────────────────────────", "info")
                for msg, level in self.embedding_gen.startup_log:
                    self.add_log_message(msg, level)
                self.add_log_message("─────────────────────────────────────────────────", "info")
                self.embedding_gen.startup_log.clear()

        except Exception as e:
            logger.debug(f"Errore init terminale: {e}")
    
    def _on_input_dir_typed(self):
        """Valida il percorso digitato a mano nel campo directory.

        Collegato sia a returnPressed sia a editingFinished: quest'ultimo
        scatta a ogni perdita di fuoco, quindi si esce subito se il testo
        non è cambiato, per non riscansionare la cartella a ogni click.
        """
        testo = self.input_dir_label.text().strip()
        if not testo:
            return

        # Nessuna modifica rispetto alla directory già impostata: niente da fare
        if testo == getattr(self, '_input_dir_confirmed', None):
            return

        percorso = Path(testo).expanduser()
        if not percorso.is_dir():
            # Avviso solo su Invio esplicito (il flag è impostato dallo slot
            # _on_input_dir_return): mostrarlo anche a ogni perdita di fuoco
            # aprirebbe una finestra a ogni click mentre si digita.
            if not getattr(self, '_input_dir_enter_pressed', False):
                return
            self._input_dir_enter_pressed = False
            QMessageBox.warning(
                self,
                t("processing.msg.error_title"),
                t("processing.msg.dir_not_exist", path=percorso)
            )
            return

        self._input_dir_enter_pressed = False
        self.set_input_directory(str(percorso))

    def _on_input_dir_return(self):
        """Invio nel campo directory: segnala che l'utente ha confermato,
        così un percorso errato produce un avviso invece di essere ignorato."""
        self._input_dir_enter_pressed = True
        self._on_input_dir_typed()

    def select_input_directory(self):
        """Apre dialog per selezione directory input"""
        from PyQt6.QtWidgets import QFileDialog
        
        previous_folder = self.input_dir_label.text()
        directory = QFileDialog.getExistingDirectory(
            self,
            t("processing.group.source_icon"),
            previous_folder if Path(previous_folder).exists() else str(Path.home())
        )
        
        if directory:
            self.set_input_directory(directory)
    
    def set_input_directory(self, directory_path):
        """Imposta directory input e salva in config"""
        try:
            directory = Path(directory_path)
            if not directory.exists():
                QMessageBox.warning(self, t("processing.msg.error_title"), t("processing.msg.dir_not_exist", path=directory))
                return
            
            # Aggiorna UI
            self.input_dir_label.setText(str(directory))
            self.input_dir_label.setStyleSheet("""
                QLineEdit {
                    color: #2c3e50; padding: 4px 8px;
                    background-color: #ecf0f1;
                    border: 1px solid #bdc3c7;
                    border-radius: 3px; font-size: 11px;
                }
            """)
            # Percorso accettato: evita di riscansionare a ogni perdita di fuoco
            self._input_dir_confirmed = str(directory)
            # Directory selezionata, abilita processing
            
            # Salva in config
            self.save_input_directory_to_config(str(directory))
            
            # Auto-scansiona
            self.scan_directory()
            
        except Exception as e:
            QMessageBox.critical(self, t("processing.msg.error_title"), t("processing.msg.dir_set_error", error=e))
    
    def _save_llm_config_to_yaml(self, llm_gen_config: dict):
        """Salva impostazioni generazione AI nel YAML per la prossima sessione"""
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)

            llm = (config.setdefault('embedding', {})
                         .setdefault('models', {})
                         .setdefault('llm_vision', {}))
            ai = llm.setdefault('auto_import', {})

            ai['tags'] = {
                'enabled': llm_gen_config['tags']['enabled'],
                'overwrite': llm_gen_config['tags']['overwrite'],
                'max_tags': llm_gen_config['tags']['max'],
            }
            ai['description'] = {
                'enabled': llm_gen_config['description']['enabled'],
                'overwrite': llm_gen_config['description']['overwrite'],
                'max_words': llm_gen_config['description']['max'],
            }
            ai['title'] = {
                'enabled': llm_gen_config['title']['enabled'],
                'overwrite': llm_gen_config['title']['overwrite'],
                'max_words': llm_gen_config['title']['max'],
            }

            with open(self.config_path, 'w', encoding='utf-8') as f:
                yaml.dump(config, f, allow_unicode=True, default_flow_style=False)

        except Exception as e:
            import logging
            logging.getLogger(__name__).warning(f"Errore salvataggio config LLM: {e}")

    def _autosave_llm_config(self):
        """Salva le impostazioni LLM nel YAML ogni volta che l'utente cambia
        un valore — così le preferenze sono persistite anche senza cliccare Avvia."""
        try:
            llm_gen_config = {
                'tags': {
                    'enabled': self.pt_gen_tags_check.isChecked(),
                    'overwrite': self.pt_gen_tags_overwrite.isChecked(),
                    'max': self.pt_llm_max_tags.value(),
                },
                'description': {
                    'enabled': self.pt_gen_desc_check.isChecked(),
                    'overwrite': self.pt_gen_desc_overwrite.isChecked(),
                    'max': self.pt_llm_max_words.value(),
                },
                'title': {
                    'enabled': self.pt_gen_title_check.isChecked(),
                    'overwrite': self.pt_gen_title_overwrite.isChecked(),
                    'max': self.pt_llm_max_title.value(),
                },
            }
            self._save_llm_config_to_yaml(llm_gen_config)
        except Exception:
            pass

    def save_input_directory_to_config(self, directory_path):
        """Salva directory input nel config YAML"""
        try:
            # Carica config esistente
            with open(self.config_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)
            
            # Assicurati che paths esista
            if 'paths' not in config:
                config['paths'] = {}
            
            # Aggiorna input_dir
            config['paths']['input_dir'] = directory_path
            
            # Salva config
            with open(self.config_path, 'w', encoding='utf-8') as f:
                yaml.dump(config, f, allow_unicode=True, default_flow_style=False)
                
        except Exception as e:
            logger.warning(f"Errore salvataggio directory in config: {e}")
    
    def load_saved_input_directory(self):
        """Carica directory input e impostazioni LLM dal config YAML"""
        try:
            if not Path(self.config_path).exists():
                return

            with open(self.config_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)

            # Carica directory salvata
            if 'paths' in config and 'input_dir' in config['paths']:
                input_dir = config['paths']['input_dir']
                # Path Windows (es. D:\...) ignorato su Linux/macOS
                import re as _re
                import platform as _platform
                is_windows_path = bool(_re.match(r'^[A-Za-z]:[/\\]', str(input_dir)))
                if is_windows_path and _platform.system() != 'Windows':
                    input_dir = ''
                if input_dir and Path(input_dir).exists():
                    self.set_input_directory(input_dir)
                elif input_dir:
                    # Il campo è scrivibile: si lascia il percorso salvato in
                    # chiaro (l'utente può correggerlo) segnalandolo in rosso,
                    # anziché sostituirlo con un testo non utilizzabile.
                    self.input_dir_label.setText(str(input_dir))
                    self.input_dir_label.setToolTip(t("processing.label.dir_not_available"))
                    self.input_dir_label.setStyleSheet(
                        "QLineEdit { color: #cc3333; padding: 4px 8px;"
                        " border: 1px solid #cc3333; border-radius: 3px; font-size: 11px; }"
                    )

            # Carica stato Active modelli embedding da config
            models_cfg = config.get('embedding', {}).get('models', {})
            emb_mapping = [
                (self.pt_clip_check,      self.pt_clip_lbl,      'clip'),
                (self.pt_dinov2_check,    self.pt_dinov2_lbl,    'dinov2'),
                (self.pt_bioclip_check,   self.pt_bioclip_lbl,   'bioclip'),
                (self.pt_aesthetic_check, self.pt_aesthetic_lbl, 'aesthetic'),
                (self.pt_musiq_check,     self.pt_musiq_lbl,     'technical'),
            ]
            for chk, lbl, key in emb_mapping:
                model_enabled = models_cfg.get(key, {}).get('enabled', False)
                if not model_enabled:
                    chk.setChecked(False)
                    chk.setEnabled(False)
                    chk.setToolTip(t("processing.tooltip.model_disabled_config"))
                    lbl.setStyleSheet("font-size: 11px; font-weight: bold; color: #505050;")
                else:
                    chk.setChecked(True)
                    chk.setEnabled(True)
                    chk.setToolTip(t("processing.tooltip.model_enable", model=key.upper()))
                    lbl.setStyleSheet("font-size: 11px; font-weight: bold;")

            # Carica impostazioni generazione AI (tags/desc/title)
            llm_vision_cfg = config.get('embedding', {}).get('models', {}).get('llm_vision', {})
            llm_vision_enabled = llm_vision_cfg.get('enabled', True)
            auto_import = llm_vision_cfg.get('auto_import', {})

            tags_cfg = auto_import.get('tags', {})
            self.pt_gen_tags_check.setChecked(tags_cfg.get('enabled', False))
            self.pt_gen_tags_overwrite.setChecked(tags_cfg.get('overwrite', False))
            self.pt_llm_max_tags.setValue(tags_cfg.get('max_tags', 10))

            desc_cfg = auto_import.get('description', {})
            self.pt_gen_desc_check.setChecked(desc_cfg.get('enabled', False))
            self.pt_gen_desc_overwrite.setChecked(desc_cfg.get('overwrite', False))
            self.pt_llm_max_words.setValue(desc_cfg.get('max_words', 100))

            title_cfg = auto_import.get('title', {})
            self.pt_gen_title_check.setChecked(title_cfg.get('enabled', False))
            self.pt_gen_title_overwrite.setChecked(title_cfg.get('overwrite', False))
            self.pt_llm_max_title.setValue(title_cfg.get('max_words', 5))

            # Se LLM è disabilitato in Config Tab, blocca tutti i controlli LLM
            if not llm_vision_enabled:
                _llm_tip = t("processing.tooltip.model_disabled_config")
                for _w in (self.pt_gen_tags_check, self.pt_gen_tags_overwrite,
                           self.pt_gen_desc_check, self.pt_gen_desc_overwrite,
                           self.pt_gen_title_check, self.pt_gen_title_overwrite,
                           self.pt_llm_max_tags, self.pt_llm_max_words, self.pt_llm_max_title):
                    _w.setEnabled(False)
                    _w.setToolTip(_llm_tip)
                self.pt_gen_tags_check.setChecked(False)
                self.pt_gen_desc_check.setChecked(False)
                self.pt_gen_title_check.setChecked(False)

        except Exception as e:
            import logging
            logging.getLogger(__name__).warning(f"Errore caricamento config in processing tab: {e}")

    def _on_subdirs_changed(self, state):
        """Ri-scansiona quando cambia il checkbox sotto-cartelle"""
        input_dir_text = self.input_dir_label.text().strip()
        if input_dir_text and input_dir_text not in [t("processing.label.no_dir"), t("processing.label.dir_not_available")]:
            self.scan_directory()

    def _on_source_changed(self, source_id):
        """Abilita/disabilita controlli in base alla sorgente selezionata"""
        is_catalog = (source_id == 1)
        # Controlli directory
        self.browse_btn.setEnabled(not is_catalog)
        self.refresh_btn.setEnabled(not is_catalog)
        self.include_subdirs_cb.setEnabled(not is_catalog)
        # Controlli catalogo
        self.catalog_browse_btn.setEnabled(is_catalog)
        # Aggiorna stato pulsante avvia
        self.update_start_button_state()

    def _save_models_config_to_yaml(self):
        """Salva stato Active dei modelli embedding nel YAML per la prossima sessione."""
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)

            models = config.setdefault('embedding', {}).setdefault('models', {})

            # Non scriviamo 'enabled' qui: il caricamento dei modelli è controllato
            # esclusivamente dalla Config Tab (combo GPU/CPU/OFF). Il processing tab
            # gestisce solo la scelta di QUALI modelli usare in questa esecuzione.

            with open(self.config_path, 'w', encoding='utf-8') as f:
                yaml.dump(config, f, allow_unicode=True, default_flow_style=False)

        except Exception as e:
            import logging
            logging.getLogger(__name__).warning(f"Errore salvataggio config modelli: {e}")


    def select_catalog(self):
        """Apre dialog per selezione catalogo Lightroom"""
        path, _ = QFileDialog.getOpenFileName(
            self,
            t("processing.dialog.select_catalog"),
            str(Path.home()),
            t("processing.filter.lrcat")
        )
        if not path:
            return

        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)
            supported_formats = config.get('image_processing', {}).get('supported_formats', [])

            reader = LightroomCatalogReader()
            result = reader.read_catalog(Path(path), supported_formats)

            self.catalog_path = Path(path)
            self.catalog_files = result['files']
            stats = result['stats']

            self.catalog_path_label.setText(str(self.catalog_path))

            info_parts = [
                f"Catalogo: {stats['catalog_name']}",
                f"{stats['found_on_disk']} foto compatibili",
            ]
            if stats['missing_on_disk'] > 0:
                info_parts.append(f"⚠️ {stats['missing_on_disk']} non trovate su disco")
            self.catalog_info_label.setText("  |  ".join(info_parts))
            self.catalog_info_label.setVisible(True)

            # Aggiorna status
            self.scan_label.setText(
                t("processing.label.catalog_stats", found=stats['found_on_disk'],
                  total=stats['total_in_catalog'])
            )
            self.images_to_process_count = stats['found_on_disk']
            self.update_start_button_state()

        except Exception as e:
            QMessageBox.warning(self, t("processing.msg.catalog_error_title"), str(e))

    def refresh_scan(self):
        """Aggiorna scansione directory e stato database"""
        try:
            input_dir_text = self.input_dir_label.text().strip()
            if not input_dir_text or input_dir_text in [t("processing.label.no_dir"), t("processing.label.dir_not_available")]:
                QMessageBox.warning(self, t("processing.msg.warning_title"), t("processing.msg.select_dir_first"))
                return

            # Feedback visivo
            self.scan_label.setText(t("processing.msg.refresh_updating"))
            QApplication.processEvents()

            # Esegui scansione
            self.scan_directory()

            logger.debug("Refresh completato")

        except Exception as e:
            logger.error(f"Errore refresh: {e}")
            self.scan_label.setText(t("processing.label.refresh_error", error=e))

    def scan_directory(self):
        """Scansiona directory per contare immagini NON processate"""
        try:
            # Ottieni directory input dall'UI
            input_dir_text = self.input_dir_label.text().strip()
            if not input_dir_text or input_dir_text in [t("processing.label.no_dir"), t("processing.label.dir_not_available")]:
                self.scan_label.setText(t("processing.msg.select_dir_stats"))
                return

            input_dir = Path(input_dir_text)
            if not input_dir.exists():
                self.scan_label.setText(t("processing.msg.dir_not_exist_scan", path=input_dir))
                return

            # Carica config per formati supportati e database
            with open(self.config_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)

            db_path = Path(config['paths']['database'])
            supported_formats = config.get('image_processing', {}).get('supported_formats', [])

            if not supported_formats:
                self.scan_label.setText(t("processing.msg.no_formats"))
                return

            # Conta immagini (CORRETTO: evita duplicati case-sensitive)
            all_images = []
            seen_files = set()
            include_subdirs = self.include_subdirs_cb.isChecked()

            for ext in supported_formats:
                # Cerca sia minuscole che maiuscole
                for pattern in [f"*{ext}", f"*{ext.upper()}"]:
                    if include_subdirs:
                        found_files = input_dir.rglob(pattern)
                    else:
                        found_files = input_dir.glob(pattern)
                    for file_path in found_files:
                        # Salta file nascosti (es. ._filename.jpg su macOS/Linux)
                        if file_path.name.startswith('.'):
                            continue
                        # Con sotto-cartelle usa path completo per dedup, altrimenti solo nome
                        dedup_key = str(file_path).lower() if include_subdirs else file_path.name.lower()
                        if dedup_key not in seen_files:
                            seen_files.add(dedup_key)
                            all_images.append(file_path)
            
            # Verifica quali sono già nel database
            images_to_process = all_images
            already_processed = 0
            
            if db_path.exists():
                try:
                    import sys
                    sys.path.insert(0, str(get_app_dir()))
                    from db_manager_new import DatabaseManager
                    
                    db_manager = DatabaseManager(str(db_path))
                    processed_files = db_manager.get_all_images()
                    if include_subdirs:
                        processed_paths = {Path(f['filepath']).resolve().as_posix().lower() for f in processed_files}
                        images_to_process = [img for img in all_images
                                           if img.resolve().as_posix().lower() not in processed_paths]
                    else:
                        processed_names = {Path(f['filepath']).name.lower() for f in processed_files}
                        images_to_process = [img for img in all_images
                                           if img.name.lower() not in processed_names]
                    already_processed = len(all_images) - len(images_to_process)

                    # Copertura per-modello — query aggregata veloce anche su 100k foto
                    coverage = db_manager.get_model_coverage()

                except Exception as e:
                    self.scan_label.setText(t("processing.msg.db_error", error=e))
                    return
            else:
                coverage = {}

            total_found = len(all_images)
            to_process = len(images_to_process)

            # Riga copertura modelli in ambra (solo se ci sono file già indicizzati)
            coverage_html = ""
            if coverage and already_processed > 0:
                parts = []
                if coverage.get('clip'):        parts.append(f"SigLIP: {coverage['clip']}")
                if coverage.get('dinov2'):      parts.append(f"DINOv2: {coverage['dinov2']}")
                if coverage.get('aesthetic'):   parts.append(f"Aesthetic: {coverage['aesthetic']}")
                if coverage.get('technical'):   parts.append(f"MUSIQ: {coverage['technical']}")
                if coverage.get('bioclip'):     parts.append(f"BioCLIP: {coverage['bioclip']}")
                if coverage.get('tags'):        parts.append(f"Tags: {coverage['tags']}")
                if coverage.get('description'): parts.append(f"Desc: {coverage['description']}")
                if coverage.get('title'):       parts.append(f"Titoli: {coverage['title']}")
                if parts:
                    coverage_html = (
                        '<br><span style="color: #C88B2E;">'
                        + ' &nbsp;|&nbsp; '.join(parts)
                        + '</span>'
                    )

            # Salva il numero di immagini da processare per la logica del pulsante
            self.images_to_process_count = to_process

            if to_process == 0:
                self.scan_label.setText(t("processing.msg.all_processed", total=total_found) + coverage_html)
                # Aggiorna stato pulsante in base alle modalità
                self.update_start_button_state()
            else:
                self.scan_label.setText(
                    t("processing.msg.scan_result", total=total_found, to_process=to_process, already=already_processed)
                    + coverage_html
                )
                # Abilita pulsante se ci sono immagini da processare
                self.start_btn.setEnabled(True)
            
        except Exception as e:
            self.scan_label.setText(t("processing.msg.scan_error", error=e))
    
    def update_start_button_state(self):
        """Aggiorna stato pulsante START in base a modalità e immagini disponibili"""
        try:
            # Controlla se ci sono immagini da processare
            images_available = getattr(self, 'images_to_process_count', 0)
            
            # Ottieni modalità selezionata
            mode_id = self.processing_mode_group.checkedId() if hasattr(self, 'processing_mode_group') else 0
            
            if mode_id == 0:  # Solo nuove immagini
                if images_available == 0:
                    self.start_btn.setEnabled(False)
                    self.start_btn.setToolTip(t("processing.tooltip.start_no_new"))
                else:
                    self.start_btn.setEnabled(True)
                    self.start_btn.setToolTip(t("processing.tooltip.start_new"))
            else:  # Altre modalità
                self.start_btn.setEnabled(True)
                if mode_id == 1:  # new_plus_errors
                    self.start_btn.setToolTip(t("processing.tooltip.start_errors"))
                else:  # reprocess_all
                    self.start_btn.setToolTip(t("processing.tooltip.start_reprocess"))
                    
        except Exception as e:
            logger.debug(f"Errore update_start_button_state: {e}")
            # Fallback: abilita sempre
            self.start_btn.setEnabled(True)
    
    def start_processing(self):
        """Avvia processing"""
        if self.worker and self.worker.isRunning():
            return

        # Determina sorgente
        use_catalog = self.source_catalog_radio.isChecked()

        if use_catalog:
            # Verifica catalogo selezionato
            if not self.catalog_files:
                QMessageBox.warning(self, t("processing.msg.error_title"), t("processing.msg.select_catalog_first"))
                return
        else:
            # Verifica directory selezionata
            input_dir_text = self.input_dir_label.text().strip()
            if not input_dir_text or input_dir_text in [t("processing.label.no_dir"), t("processing.label.dir_not_available")]:
                QMessageBox.warning(self, t("processing.msg.error_title"), t("processing.msg.select_input_dir_first"))
                return
            if not Path(input_dir_text).exists():
                QMessageBox.warning(self, t("processing.msg.error_title"), t("processing.msg.dir_not_exist", path=input_dir_text))
                return


        try:
            # Costruisce llm_gen_config dai widget locali
            llm_gen_config = {
                'tags': {
                    'enabled': self.pt_gen_tags_check.isChecked(),
                    'overwrite': self.pt_gen_tags_overwrite.isChecked(),
                    'max': self.pt_llm_max_tags.value(),
                },
                'description': {
                    'enabled': self.pt_gen_desc_check.isChecked(),
                    'overwrite': self.pt_gen_desc_overwrite.isChecked(),
                    'max': self.pt_llm_max_words.value(),
                },
                'title': {
                    'enabled': self.pt_gen_title_check.isChecked(),
                    'overwrite': self.pt_gen_title_overwrite.isChecked(),
                    'max': self.pt_llm_max_title.value(),
                },
            }

            # Salva valori nel YAML per la prossima sessione
            self._save_llm_config_to_yaml(llm_gen_config)
            self._save_models_config_to_yaml()

            # Configurazione per-modello embedding: Active + Overwrite
            embedding_model_flags = {
                'clip': {'active': self.pt_clip_check.isChecked(), 'overwrite': self.pt_clip_overwrite.isChecked()},
                'dinov2': {'active': self.pt_dinov2_check.isChecked(), 'overwrite': self.pt_dinov2_overwrite.isChecked()},
                'bioclip': {'active': self.pt_bioclip_check.isChecked(), 'overwrite': self.pt_bioclip_overwrite.isChecked()},
                'aesthetic': {'active': self.pt_aesthetic_check.isChecked(), 'overwrite': self.pt_aesthetic_overwrite.isChecked()},
                'technical': {'active': self.pt_musiq_check.isChecked(), 'overwrite': self.pt_musiq_overwrite.isChecked()},
            }

            # Cross-check con il config attuale: se un modello è disabilitato in Config Tab
            # forza active=False anche se il checkbox di processing è rimasto checked
            # (accade quando si disabilita un modello in Config Tab senza riavviare)
            try:
                with open(self.config_path, 'r', encoding='utf-8') as _cf:
                    _cur_cfg = yaml.safe_load(_cf)
                _mcfg = _cur_cfg.get('embedding', {}).get('models', {})
                for _fk, _ck in [('clip', 'clip'), ('dinov2', 'dinov2'), ('aesthetic', 'aesthetic'),
                                  ('technical', 'technical'), ('bioclip', 'bioclip')]:
                    _mnode = _mcfg.get(_ck, {})
                    if not _mnode.get('enabled', True):
                        embedding_model_flags[_fk]['active'] = False
                    # disk_queue non esposto in UI — letto direttamente da config
                    embedding_model_flags[_fk]['disk_queue'] = _mnode.get('disk_queue', False)
            except Exception:
                pass

            # Reset terminale
            self.log_display.clear()

            # Apri file log se richiesto
            if self.enable_file_log_cb.isChecked():
                self._open_processing_log()

            self.log_display.append("[{}] {}".format(
                datetime.now().strftime("%H:%M:%S"), t("processing.log.starting")
            ))

            # Determina modalità processing
            mode_id = self.processing_mode_group.checkedId()
            if mode_id == 0:
                processing_mode = 'new_only'
                mode_text = t("processing.log.mode_new_only")
            elif mode_id == 1:
                processing_mode = 'new_plus_errors'
                mode_text = t("processing.log.mode_new_errors")
            else:  # mode_id == 2
                processing_mode = 'reprocess_all'
                mode_text = t("processing.log.mode_reprocess_all")

            self.log_display.append(t("processing.log.mode", mode=mode_text))

            if self.processing_log_file:
                timestamp = datetime.now().strftime("%H:%M:%S")
                self.processing_log_file.write(f"[{timestamp}] [INFO] {t('processing.log.starting')}\n")
                self.processing_log_file.write(f"[{timestamp}] [INFO] {t('processing.log.mode', mode=mode_text)}\n")
                self.processing_log_file.flush()

            # Crea worker
            if use_catalog:
                input_dir_text = None
                image_list = self.catalog_files
            else:
                image_list = None

            # Raccogli plugin pre_bioclip abilitati da passare al worker
            _pre_bioclip_plugins = [
                m for m in self._discovered_plugins
                if m.get('pipeline_stage') == 'pre_bioclip'
                and self._plugin_rows.get(m.get('id', ''), {}).get('check', QCheckBox()).isChecked()
            ]

            # Raccogli plugin pre_llm abilitati da passare al worker
            _llm_active = bool(
                llm_gen_config.get('tags', {}).get('enabled') or
                llm_gen_config.get('description', {}).get('enabled') or
                llm_gen_config.get('title', {}).get('enabled')
            )
            # Geo_enricher pre_llm girano sempre (indipendenti da LLM)
            _pre_llm_plugins = [
                m for m in self._discovered_plugins
                if m.get('pipeline_stage') == 'pre_llm'
                and m.get('plugin_type') == 'geo_enricher'
                and self._plugin_rows.get(m.get('id', ''), {}).get('check', QCheckBox()).isChecked()
            ]
            if _llm_active:
                _pre_llm_plugins += [
                    m for m in self._discovered_plugins
                    if m.get('pipeline_stage') == 'pre_llm'
                    and not m.get('config_only', False)
                    and m.get('plugin_type') != 'geo_enricher'
                    and m.get('type') != 'llm_backend'
                    and self._plugin_rows.get(m.get('id', ''), {}).get('check', QCheckBox()).isChecked()
                ]

            self.worker = ProcessingWorker(
                self.config_path,
                input_dir_text,
                self.embedding_gen,
                {
                    'processing_mode': processing_mode,
                    'embedding_model_flags': embedding_model_flags,
                },
                include_subdirs=self.include_subdirs_cb.isChecked(),
                image_list=image_list,
                pre_llm_plugins=_pre_llm_plugins,
                pre_bioclip_plugins=_pre_bioclip_plugins
            )

            # Connetti segnali
            self.worker.progress.connect(self.update_progress)
            self.worker.model_progress.connect(self._update_model_progress)
            self.worker.log_message.connect(self.add_log_message)
            self.worker.stats_update.connect(self.update_stats)
            self.worker.finished.connect(self.processing_finished)
            self.worker.plugin_progress.connect(self._on_plugin_progress)
            self.worker.critical_gpu_error.connect(self._on_critical_gpu_error)
            self.worker.models_unavailable.connect(self._on_models_unavailable)

            # Reset progress bar per-modello e cache setRange
            self._progress_range_set.clear()
            for _bar in (self.pt_exif_bar, self.pt_clip_bar, self.pt_dinov2_bar,
                         self.pt_bioclip_bar, self.pt_aesthetic_bar, self.pt_musiq_bar,
                         self.pt_llm_bar):
                _bar.setValue(0)
                _bar.setRange(0, 100)

            # Reset progress bar plugin (nascondi finché non girano di nuovo)
            for row in self._plugin_rows.values():
                pb = row.get('bar')
                if pb:
                    pb.setValue(0)
                    pb.setVisible(False)

            self.worker.start()

            # UI state
            self.start_btn.setEnabled(False)
            self.pause_btn.setEnabled(True)
            self.stop_btn.setEnabled(True)

        except Exception as e:
            self.add_log_message(t("processing.log.start_error", error=e), "error")
    
    def _open_processing_log(self):
        """Apre file log processing nella directory log da config"""
        try:
            import yaml
            with open(self.config_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)
            log_dir = Path(config.get('paths', {}).get('log_dir', 'logs'))

            # Se path relativo, rendi relativo alla directory dell'app
            if not log_dir.is_absolute():
                log_dir = get_app_dir() / log_dir

            log_dir.mkdir(parents=True, exist_ok=True)

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            log_path = log_dir / f"processing_log_{timestamp}.txt"

            self.processing_log_file = open(log_path, 'w', encoding='utf-8')
            self.processing_log_file.write("=" * 70 + "\n")
            self.processing_log_file.write(f"LOG PROCESSING OFFGALLERY\n")
            self.processing_log_file.write(f"Sessione: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            self.processing_log_file.write("=" * 70 + "\n\n")
            self.processing_log_file.flush()

            self.add_log_message(t("processing.log.log_file", path=log_path), "info")

        except Exception as e:
            self.processing_log_file = None
            self.add_log_message(t("processing.log.log_file_error", error=e), "warning")

    def _close_processing_log(self):
        """Chiude file log processing"""
        if self.processing_log_file:
            try:
                self.processing_log_file.write("\n" + "=" * 70 + "\n")
                self.processing_log_file.write("FINE LOG\n")
                self.processing_log_file.write("=" * 70 + "\n")
                self.processing_log_file.close()
            except Exception:
                pass
            finally:
                self.processing_log_file = None

    def pause_processing(self):
        """Pausa processing"""
        if self.worker:
            if self.worker.is_paused:
                self.worker.resume()
                self.pause_btn.setText(t("processing.btn.pause"))
                self.add_log_message(t("processing.log.resumed"), "info")
            else:
                self.worker.pause()
                self.pause_btn.setText(t("processing.btn.start"))
                self.add_log_message(t("processing.log.paused"), "info")
    
    def stop_processing(self):
        """Ferma processing"""
        if self.worker:
            self.worker.stop()
            self.add_log_message(t("processing.log.stopping"), "info")
        # Termina i subprocess plugin ancora in esecuzione
        for reader in list(self._active_plugin_readers):
            try:
                reader.process.terminate()
            except Exception:
                pass
    
    def _update_model_progress(self, model_key, current, total):
        """Aggiorna progress bar del singolo modello e il contatore live in scan_label.
        setRange viene chiamato solo al primo emit per ogni model_key (invariante)."""
        _bar_map = {
            'exiftool':  self.pt_exif_bar,
            'clip':      self.pt_clip_bar,
            'dinov2':    self.pt_dinov2_bar,
            'bioclip':   self.pt_bioclip_bar,
            'aesthetic': self.pt_aesthetic_bar,
            'technical': self.pt_musiq_bar,
            'llm':       self.pt_llm_bar,
        }
        bar = _bar_map.get(model_key)
        if bar and total > 0:
            # setRange è invariante per tutta la sessione — farlo solo una volta
            if model_key not in self._progress_range_set:
                bar.setRange(0, total)
                self._progress_range_set.add(model_key)
            bar.setValue(current)

        # Aggiorna contatore live in scan_label — solo ExifTool conta le foto scritte in DB
        if model_key == 'exiftool' and total > 0:
            pct = int(current * 100 / total)
            self.scan_label.setText(f"⏳ {current:,} / {total:,}  ({pct}%)")

    def _on_models_unavailable(self, model_keys: list):
        """Modelli selezionati ma non caricati: avviso a schermo.

        Senza questo avviso l'elaborazione prosegue e sembra riuscita, ma i
        dati di quei modelli non vengono mai prodotti: la barra resta a zero e
        il problema emerge molto più tardi, quando la ricerca non trova nulla.
        """
        _nomi = {
            'clip':      'SigLIP (ricerca per frase)',
            'dinov2':    'DINOv2 (foto simili)',
            'aesthetic': 'Punteggio estetico',
            'technical': 'Punteggio tecnico',
            'bioclip':   'BioCLIP (riconoscimento specie)',
        }
        elenco = "<br>".join(f"• <b>{_nomi.get(k, k.upper())}</b>" for k in model_keys)

        # Barra grigia con etichetta esplicita: resterebbe a zero senza spiegazione
        _bar_map = {
            'clip':      getattr(self, 'pt_clip_bar', None),
            'dinov2':    getattr(self, 'pt_dinov2_bar', None),
            'aesthetic': getattr(self, 'pt_aesthetic_bar', None),
            'technical': getattr(self, 'pt_musiq_bar', None),
            'bioclip':   getattr(self, 'pt_bioclip_bar', None),
        }
        for k in model_keys:
            bar = _bar_map.get(k)
            if bar is not None:
                bar.setToolTip(t("processing.tooltip.model_not_loaded"))
                bar.setStyleSheet("""
                    QProgressBar { border: 1px solid #555; background: #2a2a2a;
                                   border-radius: 3px; max-height: 8px; }
                """)

        msg = QMessageBox(self)
        msg.setWindowTitle(t("processing.msg.models_missing_title"))
        msg.setIcon(QMessageBox.Icon.Warning)
        msg.setText(
            t("processing.msg.models_missing", models=elenco)
        )
        msg.setStandardButtons(QMessageBox.StandardButton.Ok)
        msg.exec()

    def _on_critical_gpu_error(self, model_key: str, error_msg: str):
        """GPU crash rilevato durante il processing: LED rosso + popup bloccante."""
        # LED rosso nella sidebar della main window
        if hasattr(self, 'main_window') and hasattr(self.main_window, 'update_model_status'):
            self.main_window.update_model_status(model_key, 'error')

        # Barra di progresso rossa (feedback visivo immediato anche nel pannello)
        _bar_map = {
            'clip':      self.pt_clip_bar,
            'dinov2':    self.pt_dinov2_bar,
            'aesthetic': self.pt_aesthetic_bar,
            'technical': self.pt_musiq_bar,
        }
        bar = _bar_map.get(model_key)
        if bar:
            bar.setStyleSheet("""
                QProgressBar { border: 1px solid #555; background: #2a2a2a;
                               border-radius: 3px; max-height: 8px; }
                QProgressBar::chunk { background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0 #8b0000, stop:1 #c0392b); border-radius: 2px; }
            """)

        # Popup bloccante — l'utente deve leggere e confermare
        msg = QMessageBox(self)
        msg.setWindowTitle(t("processing.msg.gpu_crash_title"))
        msg.setIcon(QMessageBox.Icon.Critical)
        msg.setText(
            t("processing.msg.gpu_crash", model=model_key.upper())
        )
        msg.setStandardButtons(QMessageBox.StandardButton.Ok)
        msg.exec()

    def update_progress(self, current, total):
        """Aggiorna progresso generale (legacy — non utilizzato nel flusso multi-thread)"""
        pass
    
    def add_log_message(self, message, level):
        """Aggiunge messaggio al log terminale e, se attivo, al file log.
        I messaggi debug vengono soppressi dalla GUI durante il processing attivo
        per ridurre il carico sulla coda eventi Qt, ma vengono sempre scritti
        sul file log se abilitato."""
        timestamp = datetime.now().strftime("%H:%M:%S")

        # Scrivi su file log se attivo — sempre, anche i debug (è il punto del file log)
        if self.processing_log_file:
            try:
                self.processing_log_file.write(f"[{timestamp}] [{level.upper()}] {message}\n")
                self.processing_log_file.flush()
            except Exception:
                pass

        # Filtra i messaggi debug dalla GUI durante il processing: le progress bar già
        # mostrano l'avanzamento — il dettaglio verboso causerebbe flood della coda eventi Qt
        if level == 'debug' and self.worker is not None and self.worker.isRunning():
            return

        # Colori terminale: diverse tonalità di verde per i diversi livelli
        color_map = {
            'info': '#00ff00',      # Verde brillante per info
            'warning': '#ffff00',   # Giallo per warning
            'error': '#ff6600',     # Arancione per errori
            'success': '#00ff88',   # Verde acqua per successi
            'debug': '#88ff88'      # Verde chiaro per debug
        }

        color = color_map.get(level, '#00ff00')

        # Formato terminale classico
        formatted = f'<span style="color: #00cc00;">[{timestamp}]</span> <span style="color: {color};">{message}</span>'

        self.log_display.append(formatted)

        # Limita buffer terminale a 500 righe — operazione costosa, eseguita ogni 50 messaggi
        self._log_msg_count += 1
        if self._log_msg_count % 50 == 0:
            max_lines = 500
            doc = self.log_display.document()
            if doc.blockCount() > max_lines:
                cursor = self.log_display.textCursor()
                cursor.movePosition(cursor.MoveOperation.Start)
                cursor.movePosition(cursor.MoveOperation.Down, cursor.MoveMode.KeepAnchor,
                                    doc.blockCount() - max_lines)
                cursor.removeSelectedText()
                cursor.deleteChar()  # Rimuove newline residuo

        # Auto-scroll gestito dal signal textChanged
    
    def update_stats(self, stats):
        """Update stats - non più necessario dato che tutto è nella progress bar"""
        # Manteniamo il metodo per compatibilità con il worker ma non fa nulla
        # Tutte le statistiche sono ora nella progress bar tramite update_progress
        pass
    
    def processing_finished(self, stats):
        """Processing completato"""
        # Chiudi file log processing
        self._close_processing_log()

        self.start_btn.setEnabled(True)
        self.pause_btn.setEnabled(False)
        self.stop_btn.setEnabled(False)

        # Ripristina titolo terminale
        self._terminal_group.setTitle(t("processing.group.terminal_log"))

        # Statistiche di completamento nel terminale
        total = stats.get('total', 0)
        success = stats.get('success', 0)
        errors = stats.get('errors', 0)
        processed = stats.get('processed', 0)
        processing_time = stats.get('processing_time', 0)

        if total > 0:
            success_rate = round((success / total) * 100, 1)
            completion_text = f"✅ Completato! {success}/{total} ({success_rate}%)"
            if errors > 0:
                completion_text += f" — ⚠️ {errors} errori"
            self.add_log_message(completion_text, "success")
        else:
            self.add_log_message("✅ Completato!", "success")

        # Aggiorna scan per refresh statistiche
        self.scan_directory()

        # Lancia plugin post-import se abilitati (start_btn rimane disabilitato
        # finché tutti i plugin non hanno terminato)
        processed_ids = stats.get('processed_ids', [])
        # Senza ID i plugin lavorerebbero su tutto l'archivio: se le foto erano solo
        # già in archivio con un altro percorso, non c'è niente da far fare
        if processed_ids or not stats.get('altro_percorso'):
            self._launch_post_import_plugins(processed_ids=processed_ids)
    
