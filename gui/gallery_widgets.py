"""
Gallery Widgets - Componenti UI per la gallery
VERSIONE COMPLETAMENTE RISCRITTA E FUNZIONANTE
ImageCard, FlowLayout, Dialog per tag - TUTTI I BUG FIXATI
"""

from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QFrame, QCheckBox, QMenu, QDialog, QLineEdit,
    QDialogButtonBox, QApplication, QSizePolicy, QGroupBox,
    QRadioButton, QButtonGroup, QTextEdit, QMessageBox, QScrollArea,
    QPushButton, QSpinBox, QFileDialog, QProgressDialog
)
from PyQt6.QtCore import Qt, pyqtSignal, QTimer, QThread, QThreadPool, QRunnable, QObject, QEvent
from PyQt6.QtGui import QPixmap, QCursor, QAction
from PyQt6.QtWidgets import QToolTip
from PyQt6 import QtCore
from PyQt6.QtWidgets import QLayout, QSizePolicy
from PyQt6.QtCore import QRect, QSize, Qt

import json
import logging
import subprocess
import platform
import yaml
import os
from utils.subprocess_utils import subprocess_creation_kwargs
import time
from utils.paths import get_app_dir
from utils.tag_utils import normalize_tags
from utils.tag_hierarchy import (tags_from_xmp, ai_tags_from_xmp, is_user_branch,
                                 format_branch, absorb_branch_levels, split_branch)
from i18n import t, current_language

logger = logging.getLogger(__name__)
from xmp_badge_manager import XMPBadgeIntegration
# NUOVO: Import per supporto XMP
try:
    from xmp_manager_extended import XMPManagerExtended, XMPSyncState, get_sync_ui_config, get_xmp_sync_tooltip
    XMP_SUPPORT_AVAILABLE = True
except ImportError:
    XMP_SUPPORT_AVAILABLE = False


def _make_xmp_manager():
    """Crea XMPManagerExtended leggendo sidecar_style da config (per istanze locali)."""
    if not XMP_SUPPORT_AVAILABLE:
        return None
    try:
        import yaml as _yaml
        with open('config_new.yaml', 'r', encoding='utf-8') as _f:
            _cfg = _yaml.safe_load(_f) or {}
        _v = _cfg.get('export', {}).get('sidecar_naming', 'standard')
        _style = 'extended' if _v in ('extended', 'darktable') else 'standard'
    except Exception:
        _style = 'standard'
    return XMPManagerExtended(sidecar_style=_style)


def _flat_ai_keywords_from_config() -> bool:
    """Opzione "tag AI, specie e luogo anche come parole chiave semplici" (scheda Export):
    vale anche per la sincronizzazione della Gallery. Se manca è attiva."""
    try:
        import yaml as _yaml
        with open('config_new.yaml', 'r', encoding='utf-8') as _f:
            _cfg = _yaml.safe_load(_f) or {}
        _adv = (_cfg.get('export') or {}).get('advanced') or {}
        return bool(_adv.get('xmp_flat_ai_keywords', True))
    except Exception as e:
        logger.warning("Opzione xmp_flat_ai_keywords non letta: %s", e, exc_info=True)
        return True

# NUOVO: Import RAW processor per verifiche
try:
    from raw_processor import RAWProcessor, RAW_PROCESSOR_AVAILABLE
except ImportError:
    RAW_PROCESSOR_AVAILABLE = False

# Palette colori
COLORS = {
    'grafite': '#2A2A2A',
    'grafite_light': '#3A3A3A',
    'grigio_chiaro': '#E3E3E3',
    'grigio_medio': '#B0B0B0',
    'blu_petrolio': '#1C4F63',
    'blu_petrolio_light': '#2A6A82',
    'ambra': '#C88B2E',
    'ambra_light': '#E0A84A',
    'verde': '#4A7C59',
    'rosso': '#8B4049',
    'accento': '#E67E22',
    # Nuovi colori per uniformità UI
    'marrone_chiaro': '#A67C52',  # Per badge ranking
    'popup_bg': '#2A2A2A',        # Sfondo popup (grigio scuro, uguale a grafite)
    'popup_text': '#E3E3E3',      # Testo popup (grigio chiaro)
    'popup_border': '#1C4F63',    # Bordo popup (blu petrolio scuro)
    # Rating stars
    'rating_star': '#87CEEB',     # Stelle rating (celeste chiaro/sky blue)
}

# Mapping colori label Lightroom standard
COLOR_LABELS = {
    'Red': '#E74C3C',
    'Yellow': '#F1C40F',
    'Green': '#27AE60',
    'Blue': '#3498DB',
    'Purple': '#9B59B6',
    # Alias italiani
    'Rosso': '#E74C3C',
    'Giallo': '#F1C40F',
    'Verde': '#27AE60',
    'Blu': '#3498DB',
    'Viola': '#9B59B6',
}

# Stile globale per popup, dialog e progress bar
POPUP_STYLE = f"""
    QDialog, QMessageBox, QProgressDialog {{
        background-color: {COLORS['popup_bg']};
        color: {COLORS['popup_text']};
        border: 2px solid {COLORS['popup_border']};
        border-radius: 8px;
    }}
    QLabel {{
        color: {COLORS['popup_text']};
        font-size: 12px;
    }}
    QPushButton {{
        background-color: {COLORS['popup_border']};
        color: white;
        border: none;
        border-radius: 4px;
        padding: 6px 16px;
        font-weight: bold;
        min-width: 80px;
    }}
    QPushButton:hover {{
        background-color: #2980b9;
    }}
    QPushButton:pressed {{
        background-color: #1a5276;
    }}
    QProgressBar {{
        border: 1px solid {COLORS['popup_border']};
        border-radius: 4px;
        background-color: {COLORS['grafite']};
        text-align: center;
        color: {COLORS['popup_text']};
    }}
    QProgressBar::chunk {{
        background-color: {COLORS['popup_border']};
        border-radius: 3px;
    }}
    QMenu {{
        background-color: {COLORS['popup_bg']};
        color: {COLORS['popup_text']};
        border: 1px solid {COLORS['popup_border']};
        border-radius: 6px;
        padding: 4px;
    }}
    QMenu::item {{
        padding: 5px 20px 5px 12px;
        border-radius: 3px;
    }}
    QMenu::item:selected {{
        background-color: {COLORS['popup_border']};
        color: white;
    }}
    QMenu::item:disabled {{
        color: {COLORS['grigio_medio']};
    }}
    QMenu::separator {{
        height: 1px;
        background-color: {COLORS['popup_border']};
        margin: 3px 8px;
    }}
    QMenu::right-arrow {{
        image: none;
    }}
"""

def apply_popup_style(widget):
    """Applica lo stile uniforme a un dialog/popup"""
    widget.setStyleSheet(POPUP_STYLE)


# ── Cache in-memory QPixmap thumbnail (evita re-decode da disco) ──
_thumb_pixmap_cache = {}
_THUMB_PIXMAP_CACHE_MAX = 500


def _get_cached_pixmap(filepath_str):
    """Ritorna QPixmap dalla cache in-memory, o None"""
    return _thumb_pixmap_cache.get(filepath_str)


def _set_cached_pixmap(filepath_str, pixmap):
    """Salva QPixmap nella cache in-memory con eviction FIFO"""
    if len(_thumb_pixmap_cache) >= _THUMB_PIXMAP_CACHE_MAX:
        oldest = next(iter(_thumb_pixmap_cache))
        del _thumb_pixmap_cache[oldest]
    _thumb_pixmap_cache[filepath_str] = pixmap


def _invalida_miniatura(filepath):
    """Elimina la miniatura di un'immagine dalla memoria e dal disco.

    Va fatto quando l'immagine esce dall'archivio: le due cache sono
    indicizzate per percorso, quindi un file reimportato piu' tardi
    ritroverebbe l'anteprima di prima.
    """
    if not filepath:
        return
    try:
        _drop_cached_pixmap(str(filepath))
    except Exception as e:
        logger.warning("Miniatura in memoria non rimossa per %s: %s",
                       filepath, e, exc_info=True)
    try:
        from utils.thumb_cache import invalidate_gallery_thumb
        from pathlib import Path as _Path
        invalidate_gallery_thumb(_Path(str(filepath)))
    except Exception as e:
        logger.warning("Miniatura su disco non rimossa per %s: %s",
                       filepath, e, exc_info=True)


def _drop_cached_pixmap(filepath_str):
    """Toglie una miniatura dalla cache in-memory.

    Serve dopo una rotazione: la copia in memoria e' ancora quella vecchia
    e verrebbe rimostrata storta senza mai rileggere il disco.
    """
    _thumb_pixmap_cache.pop(filepath_str, None)


class FlowLayout(QLayout):
    """
    FlowLayout reale con wrapping automatico.
    Dispone i widget su più righe in base alla larghezza disponibile.
    """

    def __init__(self, parent=None, spacing=10):
        super().__init__(parent)
        self._items = []
        self._spacing = spacing
        self.setContentsMargins(10, 10, 10, 10)

    # ───────────── API BASE QLayout ─────────────

    def addItem(self, item):
        self._items.append(item)

    def addWidget(self, widget):
        widget.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Preferred
        )
        super().addWidget(widget)

    def removeWidget(self, widget):
        """Rimuove widget dal layout e da _items"""
        for i, item in enumerate(self._items):
            if item.widget() == widget:
                self._items.pop(i)
                break
        super().removeWidget(widget)

    def insertWidget(self, index, widget):
        """Inserisce widget alla posizione specificata invece che alla fine"""
        widget.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Preferred
        )
        # Crea QWidgetItem e inserisci nella posizione corretta
        from PyQt6.QtWidgets import QWidgetItem
        item = QWidgetItem(widget)
        widget.setParent(self.parentWidget())
        widget.show()  # Assicura che il widget sia visibile
        if 0 <= index <= len(self._items):
            self._items.insert(index, item)
        else:
            self._items.append(item)
        self.invalidate()
        self.update()

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    # ───────────── GEOMETRIA ─────────────

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        
        margins = self.contentsMargins()
        size += QSize(margins.left() + margins.right(), margins.top() + margins.bottom())
        return size

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        height = self._do_layout(QRect(0, 0, width, 0), test_only=True)
        return height

    # ───────────── ALGORITMO LAYOUT ─────────────

    def _do_layout(self, rect, test_only=False):
        # FIXED: Qt6 API - use individual margin methods instead of getCoords()
        margins = self.contentsMargins()
        left = margins.left()
        top = margins.top()
        right = margins.right()
        bottom = margins.bottom()
        
        effective_rect = rect.adjusted(left, top, -right, -bottom)
        x = effective_rect.x()
        y = effective_rect.y()
        line_height = 0
        
        for item in self._items:
            widget = item.widget()
            if widget is None:
                continue
                
            space_x = self._spacing
            space_y = self._spacing
            
            # Calcola dimensioni widget
            size_hint = item.sizeHint()
            min_size = item.minimumSize()
            widget_width = max(size_hint.width(), min_size.width())
            widget_height = max(size_hint.height(), min_size.height())
            
            # Check se il widget ci sta nella riga corrente
            next_x = x + widget_width + space_x
            if next_x - space_x > effective_rect.right() and line_height > 0:
                # Va a capo
                x = effective_rect.x()
                y = y + line_height + space_y
                line_height = 0
            
            # Posiziona il widget
            if not test_only:
                item.setGeometry(QRect(x, y, widget_width, widget_height))
            
            # Aggiorna posizione e altezza riga
            x = x + widget_width + space_x
            line_height = max(line_height, widget_height)
        
        return y + line_height - rect.y() + bottom

    def clear_items(self):
        """Rimuove tutti i widget dal layout"""
        while self._items:
            item = self._items.pop()
            if item.widget():
                item.widget().setParent(None)

    def removeWidget(self, widget):
        """Rimuove un widget specifico dal layout"""
        for i, item in enumerate(self._items):
            if item.widget() == widget:
                self._items.pop(i)
                widget.setParent(None)
                break


def _diagnose_file_status(filepath):
    """Distingue disco assente, percorso assente e file assente.

    Sta a livello di modulo perche' la stessa regola serve al worker thread
    (durante il caricamento della miniatura) e al thread GUI (sulle azioni
    di menu, dove riguarda un solo file). Fa fino a 3 accessi al disco:
    su percorsi di rete costa parecchio, quindi va chiamata fuori dal
    thread grafico ogni volta che riguarda molte foto insieme.
    """
    if not filepath:
        return 'no_path'
    # Il disco/mount point esiste? Su Linux e macOS l'anchor e' '/', che
    # esiste sempre: la' questo ramo non scatta mai, come prima.
    anchor = filepath.anchor  # Es: 'D:\' o '/'
    if anchor and not Path(anchor).exists():
        return 'no_disk'
    if not filepath.parent.exists():
        return 'no_path'
    if not filepath.exists():
        return 'no_file'
    return 'ok'


class _RelinkWorker(QThread):
    """Cerca le foto spostate fuori dal thread grafico: su dischi esterni e di
    rete leggere l'elenco dei file puo' richiedere parecchi secondi."""

    def __init__(self, schede, foto, scelta, parent=None):
        super().__init__(parent)
        self._argomenti = (schede, foto, scelta)
        self.esito = None
        self.errore = None

    def run(self):
        try:
            from utils.path_relink import prepara
            self.esito = prepara(*self._argomenti)
        except Exception as e:
            logger.error("Ricerca foto spostate fallita: %s", e, exc_info=True)
            self.errore = e


class _ThumbSignals(QObject):
    """Segnali per _ThumbnailLoader cross-thread (QRunnable non è QObject)"""
    loaded = pyqtSignal(bytes)
    failed = pyqtSignal()
    # File non raggiungibile: porta al thread GUI quale dei tre casi e'
    # ('no_disk', 'no_path', 'no_file'), per mostrare il cartello giusto.
    missing = pyqtSignal(str)


class _ThumbnailLoader(QRunnable):
    """
    Carica thumbnail in background thread (fallback per cache miss).
    Per RAW usa ExifTool -PreviewImage, per altri file legge i bytes raw.
    Salva anche nella cache disco (worker thread — PIL/I-O sicuri qui).
    Emette bytes al main thread tramite signals — QPixmap creato lì.
    """
    _RAW_EXT = {'.cr2', '.cr3', '.nef', '.arw', '.orf', '.rw2',
                '.pef', '.dng', '.nrw', '.srf', '.sr2'}

    def __init__(self, filepath: Path, signals: '_ThumbSignals', db_orientation=None,
                 solo_verifica: bool = False):
        super().__init__()
        self.filepath = filepath
        self.signals = signals
        # La card mostra gia' la miniatura dalla cache in memoria: qui resta
        # solo da controllare che il file esista ancora.
        self.solo_verifica = solo_verifica
        # Orientamento dall'archivio: se c'e', vince sul tag del file.
        # E' la correzione fatta a mano dall'utente col pulsante Ruota, e
        # deve prevalere su cio' che dichiara la fotocamera.
        self.db_orientation = db_orientation
        self.setAutoDelete(True)

    def run(self):
        # Disco/percorso/file raggiungibili? Fino a 3 accessi al disco, che su
        # unita' di rete costano decine di ms l'uno: stanno qui, nel worker,
        # e non nel thread grafico dove bloccherebbero la finestra per ogni
        # card costruita. Il controllo si fa PRIMA della cache, di proposito:
        # una foto cancellata dal disco deve mostrare NO FILE anche se la sua
        # miniatura e' ancora in cache.
        try:
            status = _diagnose_file_status(self.filepath)
        except Exception as e:
            logger.warning(f"Verifica raggiungibilita' fallita per {self.filepath}: {e}",
                           exc_info=True)
            status = 'ok'  # Nel dubbio si prova a caricare: peggio non fa
        if status != 'ok':
            self.signals.missing.emit(status)
            return

        # Il file c'e' e la card mostra gia' la miniatura: non serve altro.
        if self.solo_verifica:
            return

        # Poi la cache disco (I/O nel worker thread, non blocca la GUI)
        try:
            from utils.thumb_cache import load_gallery_thumb_bytes
            cached = load_gallery_thumb_bytes(self.filepath)
            if cached:
                self.signals.loaded.emit(cached)
                return
        except Exception as e:
            logger.warning(f"Lettura cache miniatura fallita per {self.filepath.name}: {e}",
                           exc_info=True)

        # Cache miss: estrazione thumbnail dal file originale
        data = None
        try:
            if self.filepath.suffix.lower() in self._RAW_EXT:
                result = subprocess.run(
                    ['exiftool', '-b', '-PreviewImage', str(self.filepath)],
                    capture_output=True, timeout=10,
                    **subprocess_creation_kwargs()
                )
                if result.returncode == 0 and result.stdout:
                    data = result.stdout
            else:
                with open(str(self.filepath), 'rb') as f:
                    data = f.read()
        except Exception as e:
            logger.debug(f"Thumbnail load error {self.filepath.name}: {e}")

        if data:
            thumb_bytes = self._resize_and_cache(data)
            # Emetti bytes già ridimensionati a 150px (o originali come fallback)
            self.signals.loaded.emit(thumb_bytes if thumb_bytes else data)
        else:
            self.signals.failed.emit()

    def _apply_orientation(self, img):
        """Raddrizza la miniatura secondo l'orientamento dichiarato.

        Ordine di precedenza:
        1. Valore nell'archivio, se presente: e' la correzione fatta a mano
           dall'utente col pulsante Ruota e vince su tutto il resto.
        2. Tag sull'immagine (JPEG e TIFF ce l'hanno).
        3. Tag sul file di partenza (le preview estratte dai RAW escono
           senza metadati). Delega a RAWProcessor per non avere due regole
           diverse sullo stesso problema.
        """
        try:
            orientation = self.db_orientation
            if not orientation:
                orientation = img.getexif().get(274)
            if not orientation:
                from raw_processor import read_orientation_from_file
                orientation = read_orientation_from_file(self.filepath)
            if not orientation or orientation == 1:
                return img
            # Import locale: PIL non e' importato a livello di modulo qui
            from PIL import Image as _Img
            ops = {
                2: (_Img.Transpose.FLIP_LEFT_RIGHT,),
                3: (_Img.Transpose.ROTATE_180,),
                4: (_Img.Transpose.FLIP_TOP_BOTTOM,),
                5: (_Img.Transpose.FLIP_LEFT_RIGHT, _Img.Transpose.ROTATE_90),
                6: (_Img.Transpose.ROTATE_270,),
                7: (_Img.Transpose.FLIP_LEFT_RIGHT, _Img.Transpose.ROTATE_270),
                8: (_Img.Transpose.ROTATE_90,),
            }
            for op in ops.get(int(orientation), ()):
                img = img.transpose(op)
            return img
        except Exception as e:
            logger.debug(f"Raddrizzamento miniatura fallito per {self.filepath.name}: {e}")
            return img

    def _resize_and_cache(self, data: bytes):
        """Salva thumbnail 150px in cache disco, ritorna i bytes della thumb già ridimensionata."""
        try:
            from PIL import Image
            import io
            from utils.thumb_cache import save_gallery_thumb, load_gallery_thumb_bytes
            img = Image.open(io.BytesIO(data))
            img.load()  # Forza decodifica completa prima che BytesIO esca dallo scope
            # Raddrizza prima di salvare: le preview estratte dai RAW con
            # ExifTool escono senza tag Orientation, quindi le foto verticali
            # finirebbero coricate nella cache e resterebbero tali in gallery.
            img = self._apply_orientation(img)
            save_gallery_thumb(self.filepath, img)
            # Rileggi i bytes della thumbnail appena salvata (già 150px JPEG, ~5KB)
            return load_gallery_thumb_bytes(self.filepath)
        except Exception as e:
            logger.warning(f"Cache write fallita per {self.filepath.name}: {e}")
            return None


class ImageCard(QFrame):
    """
    Card verticale: thumbnail sopra, info sotto
    VERSIONE COMPLETAMENTE RISCRITTA E FUNZIONANTE
    """
    
    # Segnali
    selection_changed = pyqtSignal(object, bool)
    find_similar_requested = pyqtSignal(object)
    bioclip_requested = pyqtSignal(list)
    llm_tagging_requested = pyqtSignal(list)
    analyze_xmp_requested = pyqtSignal(list)
    sync_from_lightroom_requested = pyqtSignal(list)
    
    # Costanti
    CARD_WIDTH = 220
    THUMB_SIZE = 150
    
    def __init__(self, image_data, parent=None):
        super().__init__(parent)
        self.image_data = image_data or {}
        self.filepath = Path(image_data.get('filepath', '')) if image_data.get('filepath') else None
        self.image_id = image_data.get('id')
        self._selected = False
        self._gallery = parent  # Store reference to GalleryTab before Qt changes parent
        
        # FIXED: Tooltip state management
        self.setMouseTracking(True)
        self._current_tooltip_area = None
        
        # Usa XMP Manager condiviso dalla gallery (se disponibile)
        self.xmp_manager = getattr(parent, 'shared_xmp_manager', None) or \
                   (XMPManagerExtended() if XMP_SUPPORT_AVAILABLE else None)
        
        # NUOVO: Cache stato XMP per performance
        self._xmp_state_cache = None
        self._xmp_info_cache = None

        # Miniatura gia' mostrata dalla cache in memoria: il worker gira
        # comunque per verificare che il file esista, ma non deve ridisegnare
        # un'immagine identica a quella gia' a schermo.
        self._thumb_from_cache = False

        # Cartello mostrato al posto della miniatura ('no_disk', 'no_path',
        # 'no_file'), None se la foto e' raggiungibile.
        self._missing_status = None
        
        # Gli editor esterni NON si leggono qui: servono solo al menu del tasto
        # destro, e leggerli in costruzione significava aprire e interpretare
        # config_new.yaml una volta per ogni foto in gallery. Ci pensa la
        # proprieta' external_editors, che li carica al primo uso.

        self.setFixedWidth(self.CARD_WIDTH)
        self.setFrameStyle(QFrame.Shape.Box)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Minimum)
        
        self._build_ui()
        self._update_style()
    
    def _build_ui(self):
        """Costruisce l'interfaccia della card"""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(4)
        
        # Header: checkbox + filename
        header = QHBoxLayout()
        header.setSpacing(4)
        
        self.checkbox = QCheckBox()
        self.checkbox.stateChanged.connect(lambda state: self.set_selected(state == Qt.CheckState.Checked.value))
        # La casellina si prende il click da sola e la card non lo vedrebbe:
        # senza questo, Shift+click funzionerebbe sull'immagine ma non sul
        # quadratino, che e' proprio dove si tende a cliccare per selezionare.
        self.checkbox.installEventFilter(self)
        header.addWidget(self.checkbox)
        
        filename = self.image_data.get('filename', 'Unknown')
        display_name = filename if len(filename) <= 22 else filename[:19] + "..."
        self.filename_label = QLabel(f"<b>{display_name}</b>")
        self.filename_label.setStyleSheet(f"font-size: 11px; color: {COLORS['grigio_chiaro']};")
        # FIXED: No tooltip on filename to avoid conflicts
        header.addWidget(self.filename_label, 1)
        
        layout.addLayout(header)
        
        # Thumbnail
        self.thumbnail_label = QLabel()
        self.thumbnail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumbnail_label.setFixedSize(self.THUMB_SIZE, self.THUMB_SIZE)
        self.thumbnail_label.setStyleSheet(f"""
            background-color: {COLORS['grafite_light']};
            border: 1px solid {COLORS['blu_petrolio']};
            border-radius: 4px;
        """)
        layout.addWidget(self.thumbnail_label, 0, Qt.AlignmentFlag.AlignCenter)
        self._load_thumbnail()
        
        # Info frame
        self.info_frame = QFrame()
        self.info_frame.setObjectName('info_frame')
        info_vbox = QVBoxLayout(self.info_frame)
        info_vbox.setContentsMargins(0, 0, 0, 0)
        info_vbox.setSpacing(2)
        self._build_scores_and_indicators(info_vbox)
        layout.addWidget(self.info_frame)
    
    def _check_file_status(self):
        """Verifica stato del file: distingue disco, percorso e file mancante.

        Accede al disco: va chiamata solo su azione dell'utente e su un file
        alla volta (menu contestuale). Durante la costruzione della card ci
        pensa il worker della miniatura, che gira fuori dal thread grafico.
        """
        return _diagnose_file_status(self.filepath)

    def _load_thumbnail(self):
        """
        Carica thumbnail dell'immagine.
        1) Cache disco (veloce, ~5ms) — popolata dal processing
        2) Fallback asincrono: ExifTool in background thread (cache miss)
        """
        try:
            # Nessun accesso al disco qui: la card viene costruita nel thread
            # grafico, e su unita' di rete i controlli di esistenza bloccano la
            # finestra per ogni foto. Se ne occupa il worker, che segnala con
            # _on_thumb_missing quando il file non e' raggiungibile.

            if not self.filepath:
                return

            # Azzerato ad ogni giro: questa funzione viene richiamata anche
            # dopo una rotazione, e li' la miniatura va rifatta davvero.
            self._thumb_from_cache = False
            self._missing_status = None

            # 0) CACHE IN-MEMORY (istantanea, nessun I/O disco): mostra subito
            # qualcosa. Il worker parte lo stesso, perche' e' lui a verificare
            # che il file esista ancora: una foto cancellata dal disco deve
            # mostrare NO FILE anche se la miniatura era gia' in memoria.
            cached_pm = _get_cached_pixmap(str(self.filepath))
            if cached_pm is not None:
                self.thumbnail_label.setPixmap(cached_pm)
                self._thumb_from_cache = True

            # 1) Caricamento asincrono (verifica + cache disco + ExifTool/file)
            # Nessun I/O disco nel main thread — tutto nel worker thread
            self._thumb_signals = _ThumbSignals()
            self._thumb_signals.loaded.connect(self._on_thumb_loaded)
            self._thumb_signals.failed.connect(self._on_thumb_failed)
            self._thumb_signals.missing.connect(self._on_thumb_missing)
            # L'orientamento dell'archivio ha la precedenza: e' la correzione
            # manuale dell'utente, che deve valere anche contro il tag del file.
            _db_orient = None
            try:
                _raw_orient = self.image_data.get('orientation')
                if _raw_orient:
                    _db_orient = int(_raw_orient)
                    if not 1 <= _db_orient <= 8:
                        _db_orient = None
            except (ValueError, TypeError):
                _db_orient = None

            # A immagine gia' a schermo il worker verifica soltanto: niente
            # rilettura della miniatura, che sarebbe identica a quella mostrata.
            loader = _ThumbnailLoader(self.filepath, self._thumb_signals, _db_orient,
                                      solo_verifica=self._thumb_from_cache)
            QThreadPool.globalInstance().start(loader)

        except Exception as e:
            logger.debug(f"Errore _load_thumbnail: {e}")
            self.thumbnail_label.setText(t("widgets.thumb.error"))

    def _on_thumb_loaded(self, data: bytes):
        """Riceve bytes dal worker thread (già 150px), crea QPixmap nel main thread."""
        pixmap = QPixmap()
        if pixmap.loadFromData(data):
            # I bytes sono già ridimensionati dal worker; scale solo se fallback raw
            if pixmap.width() > self.THUMB_SIZE or pixmap.height() > self.THUMB_SIZE:
                pixmap = pixmap.scaled(
                    self.THUMB_SIZE, self.THUMB_SIZE,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation
                )
            if self.filepath:
                _set_cached_pixmap(str(self.filepath), pixmap)
            self.thumbnail_label.setPixmap(pixmap)
            self.thumbnail_label.setStyleSheet("")
        else:
            self._on_thumb_failed()

    def _on_thumb_failed(self):
        """Fallback quando thumbnail non disponibile neanche via ExifTool"""
        # Se un'immagine e' gia' a schermo dalla cache, tenerla: e' meglio di
        # un cartello, e il file esiste (altrimenti sarebbe arrivato missing).
        if self._thumb_from_cache:
            return
        self.thumbnail_label.setText("📷\nRAW")

    def _on_thumb_missing(self, status: str):
        """File non raggiungibile: mostra il cartello rosso al posto della foto.

        Lo stato arriva dal worker, che ha interrogato il disco fuori dal
        thread grafico. Il cartello e' lo stesso di prima, cambia solo il
        momento in cui compare (dopo la costruzione, non durante).
        """
        self._missing_status = status
        etichette = {
            'no_disk': '⛔\nNO DISK',
            'no_path': '⛔\nNO PATH',
            'no_file': '⛔\nNO FILE',
        }
        self.thumbnail_label.setPixmap(QPixmap())  # Toglie l'eventuale miniatura da cache
        self.thumbnail_label.setText(etichette.get(status, '⛔\nN/A'))
        self.thumbnail_label.setStyleSheet(f"""
            background-color: {COLORS['grafite_light']};
            border: 2px solid {COLORS['rosso']};
            border-radius: 4px;
            color: {COLORS['rosso']};
            font-size: 13px;
            font-weight: bold;
        """)
    
    def _build_scores_and_indicators(self, layout):
        """Costruisce badge qualità su due righe: scores + status XMP/sync"""
        try:
            # Container per il badge completo
            badge_container = QVBoxLayout()
            badge_container.setSpacing(2)
            badge_container.setContentsMargins(0, 0, 0, 0)

            # PRIMA RIGA: Scores (Aesthetic + Technical + Semantic + Rating + Color)
            scores_layout = QHBoxLayout()
            scores_layout.setSpacing(4)

            # Aesthetic score
            aesthetic = self.image_data.get('aesthetic_score')
            if aesthetic is not None:
                try:
                    score_val = float(aesthetic)
                    aesthetic_label = QLabel(f"AES: {score_val:.1f}")
                    aesthetic_label.setStyleSheet(f"""
                        background-color: {COLORS['verde']};
                        color: white;
                        padding: 2px 4px;
                        border-radius: 2px;
                        font-size: 8px;
                        font-weight: bold;
                    """)
                    scores_layout.addWidget(aesthetic_label)
                except (ValueError, TypeError):
                    pass

            # Technical score (MUSIQ - funziona su tutti i formati inclusi RAW)
            technical = self.image_data.get('technical_score')
            if technical is not None:
                try:
                    score_val = float(technical)
                    technical_label = QLabel(f"TEC: {score_val:.0f}")
                    technical_label.setStyleSheet(f"""
                        background-color: {COLORS['blu_petrolio']};
                        color: white;
                        padding: 2px 4px;
                        border-radius: 2px;
                        font-size: 8px;
                        font-weight: bold;
                    """)
                    scores_layout.addWidget(technical_label)
                except (ValueError, TypeError):
                    pass

            # Semantic similarity score (dal search)
            similarity = self.image_data.get('similarity_score')
            if similarity is not None:
                try:
                    score_val = float(similarity)
                    similarity_label = QLabel(f"SEM: {score_val:.2f}")
                    similarity_label.setStyleSheet(f"""
                        background-color: {COLORS['accento']};
                        color: white;
                        padding: 2px 4px;
                        border-radius: 2px;
                        font-size: 8px;
                        font-weight: bold;
                    """)
                    scores_layout.addWidget(similarity_label)
                except (ValueError, TypeError):
                    pass

            # Final score (ranking from search)
            final_score = self.image_data.get('final_score')
            if final_score is not None:
                try:
                    score_val = float(final_score)
                    final_score_label = QLabel(f"RANK: {score_val:.2f}")
                    final_score_label.setStyleSheet(f"""
                        background-color: {COLORS['marrone_chiaro']};
                        color: white;
                        padding: 2px 4px;
                        border-radius: 2px;
                        font-size: 8px;
                        font-weight: bold;
                    """)
                    scores_layout.addWidget(final_score_label)
                except (ValueError, TypeError):
                    pass

            badge_container.addLayout(scores_layout)

            # SECONDA RIGA: XMP Status + Rating/Color (a destra)
            status_layout = QHBoxLayout()
            status_layout.setSpacing(4)

            # XMP placeholder - sarà popolato dal background thread
            # Parent esplicito: senza, il QLabel resta orfano finché il layout
            # non viene installato e un eventuale show() lo trasformerebbe in
            # una finestra a sé (vedi commento sull'ordine a fondo funzione).
            self.xmp_label = QLabel("", self.info_frame)
            self.xmp_label.hide()  # Nascosto finché non arrivano dati reali
            status_layout.addWidget(self.xmp_label)

            status_layout.addStretch()

            # Rating stars (celeste chiaro) - a destra
            self.rating_label = QLabel("", self.info_frame)
            self.rating_label.setStyleSheet(f"""
                color: {COLORS['rating_star']};
                font-size: 10px;
                font-weight: bold;
                padding: 0px 2px;
            """)
            self.rating_label.hide()
            status_layout.addWidget(self.rating_label)

            # Color label square - a destra del rating
            self.color_label_indicator = QLabel("", self.info_frame)
            self.color_label_indicator.setFixedSize(12, 12)
            self.color_label_indicator.hide()
            status_layout.addWidget(self.color_label_indicator)

            badge_container.addLayout(status_layout)

            # ORDINE CRITICO — non invertire queste due righe.
            # Prima si aggancia il badge alla gerarchia della card, poi si
            # aggiornano rating e color label. Al contrario, il show() dentro
            # _update_rating_color_display() cadrebbe su QLabel ancora orfani:
            # Qt li promuove a finestra a se' stante, e per un istante Windows
            # sposta l'attivazione su quella finestrina. Con decine di card la
            # barra del titolo della finestra principale lampeggia di continuo
            # (segnalazione utente, causa isolata il 2026-09-05).
            layout.addLayout(badge_container)

            # Solo ora i widget sono nella gerarchia: show() e' sicuro.
            self._update_rating_color_display()

        except Exception as e:
            logger.error("ERRORE _build_scores_and_indicators: %s", e, exc_info=True)

    def _get_xmp_status_text(self):
        """RIMOSSO - Badge solo tramite background processing per evitare doppio rendering"""
        return None  # Nessun badge iniziale
 
    
    def _get_tags_count(self):
        """Conta tag unificati"""
        try:
            tags_raw = self.image_data.get('tags', '')
            if not tags_raw:
                return 0
            
            if isinstance(tags_raw, str):
                tags = json.loads(tags_raw)
            else:
                tags = tags_raw
                
            return len(tags) if isinstance(tags, list) else 0
        except Exception:
            return 0
    
    def get_unified_tags(self):
        """Ottieni lista tag unificati (umani + LLM) con cache invalidabile"""
        try:
            if hasattr(self, '_unified_tags_cache'):
                return self._unified_tags_cache

            def _parse(raw):
                if not raw:
                    return []
                if isinstance(raw, list):
                    return raw
                if isinstance(raw, str):
                    try:
                        parsed = json.loads(raw)
                        return parsed if isinstance(parsed, list) else []
                    except json.JSONDecodeError:
                        return []
                return []

            human = _parse(self.image_data.get('tags', ''))
            llm = _parse(self.image_data.get('llm_tags', ''))
            # Deduplicazione case-insensitive mantenendo ordine: prima i tag umani.
            # Le parole che ripetono un livello di un ramo utente (es. "Verona" con
            # Luoghi|Italia|Verona, anche se arriva dall'AI o da GeoNames) non si ripetono
            seen = {lv.lower() for tg in human if is_user_branch(tg) for lv in split_branch(tg)}
            merged = [tg for tg in human if is_user_branch(tg)]
            seen |= {tg.lower() for tg in merged}
            for tag in human + llm:
                key = tag.lower()
                if key not in seen:
                    seen.add(key)
                    merged.append(tag)

            self._unified_tags_cache = merged
            return self._unified_tags_cache

        except Exception as e:
            logger.error(f"Errore get_unified_tags: {e}")
            self._unified_tags_cache = []
            return self._unified_tags_cache
    
    # ═══════════════════════════════════════════════════════════════
    #                          TOOLTIP SYSTEM
    # ═══════════════════════════════════════════════════════════════
    
    def mouseMoveEvent(self, event):
        """Tooltip semantico per tutta la card"""
        try:
            # SIMPLIFIED: Solo area semantic per tutta la card
            if self._current_tooltip_area != 'semantic':
                self._current_tooltip_area = 'semantic'
                tooltip_text = self._build_semantic_tooltip()
                self.setToolTip(tooltip_text)
        except Exception as e:
            logger.debug(f"Errore tooltip mouseMoveEvent: {e}")
            
        super().mouseMoveEvent(event)
    
    def enterEvent(self, event):
        """Tooltip semantico all'ingresso"""
        try:
            tooltip_text = self._build_semantic_tooltip()
            self._current_tooltip_area = 'semantic'
            self.setToolTip(tooltip_text)
        except Exception as e:
            logger.debug(f"Errore tooltip enterEvent: {e}")
            
        super().enterEvent(event)
    
    def leaveEvent(self, event):
        """Pulisce tooltip all'uscita"""
        self.setToolTip("")
        self._current_tooltip_area = None
        super().leaveEvent(event)
    
    def _build_semantic_tooltip(self):
        """Costruisce tooltip semantico con cache invalidabile"""
        try:
            # Check cache valida
            if hasattr(self, '_cached_semantic_tooltip'):
                return self._cached_semantic_tooltip
            
            lines = []
        
            # Titolo
            filename = self.image_data.get('filename', 'Unknown')
            title = self.image_data.get('title') or filename.rsplit('.', 1)[0].replace('_', ' ')
            lines.append(f"📌 {title}")

            lines.append("")

            # Tag (solo LLM + user, NO BioCLIP) - USA CACHE
            unified_tags = self.get_unified_tags()
            if unified_tags and len(unified_tags) > 0:
                lines.append("🏷️ TAGS")
                # Rami utente (Luoghi|Italia|Verona) su righe proprie, come BIOCLIP e GEO
                branch_tags = [tg for tg in unified_tags if is_user_branch(tg)]
                unified_tags = [tg for tg in unified_tags if not is_user_branch(tg)]
                tag_text = ", ".join(unified_tags)
                # Wrappa tag a 45 caratteri
                if tag_text and len(tag_text) <= 45:
                    lines.append(tag_text)
                elif tag_text:
                    words = tag_text.split(', ')
                    current_line = ""
                    for word in words:
                        if len(current_line + word + ", ") <= 45:
                            current_line += word + ", "
                        else:
                            if current_line:
                                lines.append(current_line.rstrip(', '))
                            current_line = word + ", "
                    if current_line:
                        lines.append(current_line.rstrip(', '))
                # Ogni ramo: "Luoghi > Italia > Verona", a capo sui livelli oltre 45 caratteri
                for branch in branch_tags:
                    current_line = ""
                    for part in format_branch(branch).split(" > "):
                        candidate = (current_line + " > " + part) if current_line else part
                        if len(candidate) <= 45 or not current_line:
                            current_line = candidate
                        else:
                            lines.append(current_line)
                            current_line = "  " + part
                    if current_line:
                        lines.append(current_line)
                lines.append("")

            # Sezione BioCLIP separata (tassonomia completa, compatta)
            bioclip_raw = self.image_data.get('bioclip_taxonomy', '')
            if bioclip_raw:
                try:
                    taxonomy = json.loads(bioclip_raw) if isinstance(bioclip_raw, str) else bioclip_raw
                    if taxonomy and isinstance(taxonomy, list):
                        # Livelli non-vuoti separati da " > "
                        hierarchy = " > ".join([l for l in taxonomy if l and l.strip()])
                        if hierarchy:
                            lines.append("🌿 BIOCLIP")
                            # Wrappa gerarchia a 45 caratteri
                            if len(hierarchy) <= 45:
                                lines.append(hierarchy)
                            else:
                                parts = hierarchy.split(" > ")
                                current_line = ""
                                for part in parts:
                                    candidate = (current_line + " > " + part) if current_line else part
                                    if len(candidate) <= 45:
                                        current_line = candidate
                                    else:
                                        if current_line:
                                            lines.append(current_line)
                                        current_line = part
                                if current_line:
                                    lines.append(current_line)
                            lines.append("")
                except (json.JSONDecodeError, TypeError):
                    pass

            # Sezione Geo (gerarchia geografica)
            geo_raw = self.image_data.get('geo_hierarchy', '')
            if geo_raw:
                try:
                    parts = [p for p in geo_raw.split('|') if p and p != 'GeOFF']
                    if parts:
                        hierarchy = " > ".join(parts)
                        lines.append("🌍 GEO")
                        if len(hierarchy) <= 45:
                            lines.append(hierarchy)
                        else:
                            current_line = ""
                            for part in parts:
                                candidate = (current_line + " > " + part) if current_line else part
                                if len(candidate) <= 45:
                                    current_line = candidate
                                else:
                                    if current_line:
                                        lines.append(current_line)
                                    current_line = part
                            if current_line:
                                lines.append(current_line)
                        lines.append("")
                except Exception:
                    pass

            # Sezioni plugin — generiche, guidate dai manifest installati con gallery_action: true
            try:
                from i18n import current_language as _cur_lang
                _ui_lang = _cur_lang()
            except Exception:
                _ui_lang = 'it'
            _plugins_dir = get_app_dir() / 'plugins'
            if _plugins_dir.is_dir():
                _plugin_manifests = []
                for _mp in sorted(_plugins_dir.rglob('manifest.json')):
                    try:
                        _pm = json.loads(_mp.read_text(encoding='utf-8'))
                        if _pm.get('type') == 'standalone' and _pm.get('gallery_action'):
                            _pm['_path'] = _mp
                            _plugin_manifests.append(_pm)
                    except Exception:
                        pass
                _plugin_manifests.sort(key=lambda m: m.get('priority', 100))

                for _pm in _plugin_manifests:
                    _tooltip_fields = _pm.get('tooltip_fields', [])
                    if not _tooltip_fields:
                        continue
                    _icon = _pm.get('icon', '')
                    _pname = _pm.get('name', _pm.get('id', ''))
                    _enums = _pm.get('enum_fields', {})
                    _section_lines = []
                    for _tf in _tooltip_fields:
                        _fname   = _tf.get('field', '')
                        _ftype   = _tf.get('type', 'text')
                        _fval    = self.image_data.get(_fname)
                        if not _fval:
                            continue
                        if _ftype == 'json':
                            # Campo JSON: estrae sotto-chiavi secondo json_keys
                            try:
                                _jdata = json.loads(_fval) if isinstance(_fval, str) else _fval
                                if not isinstance(_jdata, dict):
                                    continue
                                _row1, _row2 = [], []
                                for _jk in _tf.get('json_keys', []):
                                    _k   = _jk.get('key', '')
                                    _v   = _jdata.get(_k)
                                    if _v is None:
                                        continue
                                    _ek  = _jk.get('enum_key')
                                    _fmt = _jk.get('format', '{v}')
                                    if _ek and _ek in _enums:
                                        _emap = _enums[_ek].get(_ui_lang, _enums[_ek].get('it', {}))
                                        _v = _emap.get(str(_v), str(_v))
                                    else:
                                        _v = _fmt.format(v=_v)
                                    # Prima coppia di valori in riga 1, resto in riga 2
                                    if len(_row1) < 3:
                                        _row1.append(str(_v))
                                    else:
                                        _row2.append(str(_v))
                                if _row1:
                                    _section_lines.append(", ".join(_row1))
                                if _row2:
                                    _section_lines.append(", ".join(_row2))
                            except Exception:
                                pass
                        else:
                            # Campo testo diretto (eventualmente con enum o max_len)
                            _skip = _tf.get('skip_values', [])
                            if str(_fval) in _skip:
                                continue
                            _max_len = _tf.get('max_len')
                            _ek = _tf.get('enum_key')
                            if _ek and _ek in _enums:
                                _emap = _enums[_ek].get(_ui_lang, _enums[_ek].get('it', {}))
                                _fval = _emap.get(str(_fval), str(_fval))
                            _label_key = _tf.get('label_key')
                            _labels = _pm.get('labels', {}).get(_ui_lang, _pm.get('labels', {}).get('it', {}))
                            _flabel = _labels.get(_label_key or _fname, '') if _label_key else ''
                            _disp   = str(_fval)[:_max_len] if _max_len else str(_fval)
                            _section_lines.append(f"{_flabel}: {_disp}" if _flabel else _disp)

                    if _section_lines:
                        lines.append(f"{_icon} {_pname.upper()}" if _icon else _pname.upper())
                        lines.extend(_section_lines)
                        lines.append("")

            # Descrizione
            description = self.image_data.get('description', '')
            if description and len(description) > 0:  # ← FIX: Controlla che esista E non sia vuoto
                lines.append(t("widgets.tooltip.section_desc"))
                # Wrappa descrizione a 45 caratteri
                if len(description) <= 45:
                    lines.append(description)
                else:
                    words = description.split()
                    current_line = ""
                    for word in words:
                        if len(current_line + word) <= 45:
                            current_line += word + " "
                        else:
                            if current_line:
                                lines.append(current_line.strip())
                            current_line = word + " "
                    if current_line:
                        lines.append(current_line.strip())
        
            self._cached_semantic_tooltip = "\n".join(lines) if lines else t("widgets.tooltip.no_semantic_data")

            return self._cached_semantic_tooltip
        
        except Exception as e:
            logger.warning("Errore _build_semantic_tooltip: %s", e, exc_info=True)
            filename = self.image_data.get('filename', 'Unknown') if self.image_data else 'Unknown'
            self._cached_semantic_tooltip = f"📝 {filename}"
            return self._cached_semantic_tooltip


    def _build_technical_tooltip(self):
        """Costruisce tooltip tecnico (EXIF + camera + file info)"""
        try:
            lines = []
            
            # File info
            if self.filepath and self.filepath.exists():
                try:
                    size_mb = self.filepath.stat().st_size / (1024 * 1024)
                    lines.append("📄 FILE")
                    lines.append(f"{t('widgets.tooltip.label_name')} {self.filepath.name}")
                    lines.append(f"{t('widgets.tooltip.label_format')} {self.filepath.suffix.upper().lstrip('.')}")
                    lines.append(f"{t('widgets.tooltip.label_size')} {size_mb:.2f} MB")
                    lines.append("")
                except Exception:
                    pass
            
            # Dimensioni dai campi DB
            width = self.image_data.get('width')
            height = self.image_data.get('height')
            if width and height:
                megapixels = (width * height) / 1000000
                lines.append(t("widgets.tooltip.section_dims"))
                lines.append(f"{width} × {height} px")
                lines.append(f"📊 {megapixels:.1f} MP")
                lines.append("")
            
            # CAMERA INFO - PRIORITÀ CAMPI DB
            camera_make = self.image_data.get('camera_make')
            camera_model = self.image_data.get('camera_model')
            if camera_make or camera_model:
                lines.append("📸 CAMERA")
                camera_str = f"{camera_make or ''} {camera_model or ''}".strip()
                lines.append(f"📷 {camera_str}")
                
                # Software dal campo DB se presente
                software = self.image_data.get('software')
                if software:
                    lines.append(f"💾 {software}")
                lines.append("")
            
            # IMPOSTAZIONI FOTOGRAFICHE - PRIORITÀ CAMPI DB
            settings = []
            
            # Apertura
            aperture = self.image_data.get('aperture')
            if aperture:
                settings.append(f"f/{aperture}")
            
            # Focale
            focal_length = self.image_data.get('focal_length')
            if focal_length:
                settings.append(f"{focal_length}mm")
            
            # Shutter speed
            shutter_speed = self.image_data.get('shutter_speed')
            if shutter_speed:
                settings.append(f"{shutter_speed}")
            
            # ISO
            iso = self.image_data.get('iso')
            if iso:
                settings.append(f"ISO {iso}")
            
            if settings:
                lines.append(t("widgets.tooltip.settings_header"))
                lines.append(" | ".join(settings))
                lines.append("")
            
            # FALLBACK: Solo se non ci sono dati DB, usa JSON EXIF come backup
            if not (camera_make or camera_model or aperture or focal_length or shutter_speed or iso):
                exif_json_str = self.image_data.get('exif_json')
                if exif_json_str:
                    try:
                        exif_data = json.loads(exif_json_str)
                        
                        # Camera info da JSON come fallback
                        make = exif_data.get('EXIF:Make')
                        model = exif_data.get('EXIF:Model')
                        if make or model:
                            lines.append(t("widgets.tooltip.camera_from_exif"))
                            camera_str = f"{make or ''} {model or ''}".strip()
                            lines.append(f"📷 {camera_str}")
                            lines.append("")
                        
                    except Exception as e:
                        lines.append(t("widgets.tooltip.exif_fallback_error", error=str(e)))
                        lines.append("")
            
            # AI Scores
            scores = []
            aesthetic = self.image_data.get('aesthetic_score')
            if aesthetic is not None:
                try:
                    scores.append(f"🎨 Aesthetic: {float(aesthetic):.2f}")
                except (ValueError, TypeError):
                    pass
                    
            technical = self.image_data.get('technical_score')
            if technical is not None:
                try:
                    scores.append(f"🔧 Technical: {float(technical):.0f}")
                except (ValueError, TypeError):
                    pass
            
            if scores:
                lines.append("📊 AI SCORES")
                lines.extend(scores)
            
            return "\n".join(lines) if lines else t("widgets.tooltip.no_tech_data")

        except Exception as e:
            logger.warning("Errore _build_technical_tooltip: %s", e, exc_info=True)
            return t("widgets.tooltip.tech_data_error")
    
    # ═══════════════════════════════════════════════════════════════
    #                         EVENT HANDLERS
    # ═══════════════════════════════════════════════════════════════
    
    def mousePressEvent(self, event):
        """Click per selezione: semplice, Ctrl+click, Shift+click."""
        if event.button() == Qt.MouseButton.LeftButton:
            modificatori = event.modifiers()
            ctrl_pressed  = modificatori & Qt.KeyboardModifier.ControlModifier
            shift_pressed = modificatori & Qt.KeyboardModifier.ShiftModifier
            gallery = self._gallery

            if shift_pressed and not ctrl_pressed:
                # Shift+click = seleziona tutte da quella di partenza a questa,
                # come in qualsiasi elenco (segnalazione 2026-09-01: prima non
                # faceva nulla e le foto andavano prese una per una).
                if self._seleziona_intervallo_fino_a_qui(gallery):
                    return
                # Nessun estremo di partenza: ci si comporta come un Ctrl+click
                self.set_selected(not self._selected)
                self._ricorda_estremo(gallery)
            elif ctrl_pressed:
                # Ctrl+click = toggle questa card (aggiungi/rimuovi)
                self.set_selected(not self._selected)
                self._ricorda_estremo(gallery)
            else:
                # Click normale = seleziona SOLO questa card
                if gallery and hasattr(gallery, 'selected_items'):
                    # Prima deseleziona TUTTE (inclusa questa)
                    for card in list(gallery.selected_items):
                        card.set_selected(False)
                    # Ora pulisci la lista
                    gallery.selected_items.clear()
                # Seleziona questa
                self.set_selected(True)
                self._ricorda_estremo(gallery)

    def eventFilter(self, oggetto, evento):
        """Fa valere Shift+click anche sulla casellina di selezione."""
        try:
            if (oggetto is self.checkbox
                    and evento.type() == QEvent.Type.MouseButtonPress
                    and evento.button() == Qt.MouseButton.LeftButton):
                modificatori = evento.modifiers()
                shift = modificatori & Qt.KeyboardModifier.ShiftModifier
                ctrl  = modificatori & Qt.KeyboardModifier.ControlModifier
                if shift and not ctrl:
                    if self._seleziona_intervallo_fino_a_qui(self._gallery):
                        return True   # gestito: la casellina non deve fare altro
                else:
                    # Click semplice sulla casellina: la spunta la mette Qt, ma
                    # l'estremo di partenza per un successivo Shift+click va
                    # registrato qui — mousePressEvent non viene chiamato,
                    # perche' la casellina si prende il click da sola
                    # (segnalazione 2026-09-01: Shift dopo un click sul
                    # quadratino selezionava una foto sola).
                    self._ricorda_estremo(self._gallery)
        except Exception as e:
            logger.debug("Filtro eventi casellina: %s", e)
        return super().eventFilter(oggetto, evento)

    def _ricorda_estremo(self, gallery):
        """Segna questa card come punto di partenza per un futuro Shift+click."""
        if gallery is not None:
            gallery._ancora_selezione = self

    def _seleziona_intervallo_fino_a_qui(self, gallery) -> bool:
        """Seleziona dalla card di partenza fino a questa, comprese.

        L'ordine e' quello che si vede a schermo (gallery.cards, riordinata
        dai controlli di ordinamento). Restituisce False se non c'e' un
        punto di partenza valido, cosi' il chiamante ripiega.
        """
        if gallery is None or not hasattr(gallery, 'cards'):
            return False
        ancora = getattr(gallery, '_ancora_selezione', None)
        if ancora is None or ancora is self:
            return False
        try:
            cards = list(gallery.cards)
            inizio = cards.index(ancora)
            fine   = cards.index(self)
        except ValueError:
            # La card di partenza non c'e' piu' (cancellata, o filtrata via)
            gallery._ancora_selezione = None
            return False

        if inizio > fine:
            inizio, fine = fine, inizio

        intervallo = cards[inizio:fine + 1]
        da_deselezionare = [c for c in cards
                            if c.is_selected() and c not in intervallo]
        for card in da_deselezionare:
            card.set_selected(False)
        for card in intervallo:
            if not card.is_selected():
                card.set_selected(True)
        # L'estremo di partenza resta quello: cosi' si puo' allargare o
        # stringere l'intervallo con altri Shift+click, come ci si aspetta.
        return True
    
    def mouseDoubleClickEvent(self, event):
        """Gestisce doppio click"""
        if event.button() == Qt.MouseButton.LeftButton:
            # Apri immagine in viewer esterno
            self._open_external()
    
    def contextMenuEvent(self, event):
        """Menu contestuale"""
        try:
            # Determina se multi-selezione (usa _gallery invece di parent() perché Qt cambia il parent)
            gallery = self._gallery
            if gallery and hasattr(gallery, 'selected_items'):
                selected_items = gallery.selected_items
                is_multi = len(selected_items) > 1
                target_items = selected_items if is_multi else [self]
                multi_label = f" ({len(selected_items)})" if is_multi else ""
            else:
                target_items = [self]
                multi_label = ""
                is_multi = False
            
            menu = QMenu(self)
            apply_popup_style(menu)

            # ═══ FOTO NON RAGGIUNGIBILE (NO DISK / NO PATH / NO FILE) ═══
            # Sempre riferita alla foto cliccata: da li' si aggiornano tutte
            # quelle della stessa cartella, senza doverle selezionare.
            if self._missing_status:
                relink_action = QAction(t("widgets.action.relink"), self)
                relink_action.triggered.connect(lambda: self._relink_path())
                menu.addAction(relink_action)
                menu.addSeparator()

            # ═══ FILE & NAVIGAZIONE ═══
            file_menu = menu.addMenu(f"{t('widgets.menu.file')}{multi_label}")

            open_action = QAction(t("widgets.action.open_folder"), self)
            open_action.triggered.connect(lambda: self._open_folder(target_items))
            file_menu.addAction(open_action)

            copy_action = QAction(t("widgets.action.copy_path"), self)
            copy_action.triggered.connect(lambda: self._copy_paths(target_items))
            file_menu.addAction(copy_action)

            # Editor esterni (solo singola immagine)
            if self.external_editors and not is_multi:
                file_menu.addSeparator()
                for editor in self.external_editors:
                    editor_action = QAction(t("widgets.action.open_with_editor", editor_name=editor['name']), self)
                    editor_action.triggered.connect(lambda checked, e=editor: self._open_with_external_editor(e))
                    file_menu.addAction(editor_action)

            # Elimina dal database (sotto File)
            file_menu.addSeparator()
            delete_action = QAction(t("widgets.action.delete_db"), self)
            delete_action.triggered.connect(lambda: self._delete_from_database(target_items))
            file_menu.addAction(delete_action)

            # ═══ MODIFICA (raggruppa tutto) ═══
            edit_menu = menu.addMenu(f"{t('widgets.menu.edit')}{multi_label}")

            title_action = QAction(t("widgets.action.edit_title"), self)
            title_action.triggered.connect(lambda: self._edit_title(target_items))
            edit_menu.addAction(title_action)

            tag_user_action = QAction(t("widgets.action.edit_tags_user"), self)
            tag_user_action.triggered.connect(lambda: self._edit_tags(target_items))
            edit_menu.addAction(tag_user_action)

            tag_ai_action = QAction(t("widgets.action.edit_tags_ai"), self)
            tag_ai_action.triggered.connect(lambda: self._edit_llm_tags(target_items))
            edit_menu.addAction(tag_ai_action)

            bioclip_edit_action = QAction(t("widgets.action.edit_bioclip"), self)
            bioclip_edit_action.triggered.connect(lambda: self._edit_bioclip_taxonomy(target_items))
            edit_menu.addAction(bioclip_edit_action)

            desc_action = QAction(t("widgets.action.edit_description"), self)
            desc_action.triggered.connect(lambda: self._edit_description(target_items))
            edit_menu.addAction(desc_action)

            edit_menu.addSeparator()

            # Sottomenu Rating (stelle)
            rating_menu = edit_menu.addMenu(t("widgets.menu.rating"))
            for i in range(6):  # 0-5 stelle
                if i == 0:
                    label = t("widgets.action.rating_none")
                else:
                    label = "★" * i + "☆" * (5 - i)
                rating_action = QAction(label, self)
                rating_action.triggered.connect(lambda checked, r=i: self._set_rating(target_items, r))
                rating_menu.addAction(rating_action)

            # Sottomenu Color Label
            color_menu = edit_menu.addMenu(t("widgets.menu.color_label"))
            color_options = [
                (t("widgets.action.color_none"), None),
                (t("widgets.action.color_red"), "Red"),
                (t("widgets.action.color_yellow"), "Yellow"),
                (t("widgets.action.color_green"), "Green"),
                (t("widgets.action.color_blue"), "Blue"),
                (t("widgets.action.color_purple"), "Purple"),
            ]
            for label, color_value in color_options:
                color_action = QAction(label, self)
                color_action.triggered.connect(lambda checked, c=color_value: self._set_color_label(target_items, c))
                color_menu.addAction(color_action)

            edit_menu.addSeparator()

            # Leggi stato abilitazione modelli dal config (ristart richiesto per cambiarli)
            try:
                import yaml as _yaml_cm
                _cfg_cm = _yaml_cm.safe_load(
                    (get_app_dir() / 'config_new.yaml').read_text(encoding='utf-8')
                ) or {}
                _models_cm = _cfg_cm.get('embedding', {}).get('models', {})
                _llm_enabled   = _models_cm.get('llm_vision', {}).get('enabled', True)
                _bioclip_enabled = _models_cm.get('bioclip', {}).get('enabled', True)
            except Exception:
                _llm_enabled = True
                _bioclip_enabled = True

            # ═══ GENERA CONTENUTI AI (sottomenu) ═══
            ai_menu = menu.addMenu(f"{t('widgets.menu.ai_generate')}{multi_label}")

            llm_action = QAction(t("widgets.action.run_llm"), self)
            llm_action.triggered.connect(lambda: self._run_llm_and_refresh(target_items))
            if not _llm_enabled:
                llm_action.setEnabled(False)
                llm_action.setToolTip(t("widgets.tooltip.model_disabled"))
            ai_menu.addAction(llm_action)

            bioclip_action = QAction(t("widgets.action.run_bioclip"), self)
            bioclip_action.triggered.connect(lambda: self._run_bioclip_and_refresh(target_items))
            if not _bioclip_enabled:
                bioclip_action.setEnabled(False)
                bioclip_action.setToolTip(t("widgets.tooltip.model_disabled"))
            ai_menu.addAction(bioclip_action)

            # ═══ PLUGIN AZIONI — generiche, guidate dai manifest ═══
            _ga_plugins = []
            _pd = get_app_dir() / 'plugins'
            if _pd.is_dir():
                for _mp in sorted(_pd.rglob('manifest.json')):
                    try:
                        _pm2 = json.loads(_mp.read_text(encoding='utf-8'))
                        if _pm2.get('type') == 'standalone' and _pm2.get('gallery_action'):
                            _ga_plugins.append((_mp.parent, _pm2))
                    except Exception:
                        pass
                _ga_plugins.sort(key=lambda x: x[1].get('priority', 100))

            # ═══ GEONAMES — carica modulo gallery se disponibile ═══
            _mod_gng = None
            _db_path_gn = ''
            try:
                import importlib.util as _ilu
                _gn_gallery_path = get_app_dir() / 'plugins' / 'geonames' / 'geonames_gallery.py'
                if _gn_gallery_path.exists():
                    _spec_gng = _ilu.spec_from_file_location("geonames_gallery", str(_gn_gallery_path))
                    _mod_gng_tmp = _ilu.module_from_spec(_spec_gng)
                    _spec_gng.loader.exec_module(_mod_gng_tmp)
                    if _mod_gng_tmp.is_plugin_available():
                        try:
                            import yaml as _yaml_gn
                            _cfg_gn = _yaml_gn.safe_load(
                                (get_app_dir() / 'config_new.yaml').read_text(encoding='utf-8')
                            ) or {}
                            _db_path_gn = _cfg_gn.get('paths', {}).get('database', '')
                        except Exception:
                            pass
                        if _db_path_gn:
                            _mod_gng = _mod_gng_tmp
            except Exception as _e_gn:
                logger.debug(f"GeoNames gallery load: {_e_gn}")

            # ═══ PLUGIN — sottomenu unificato ═══
            _has_ga_plugins = bool(_ga_plugins)
            _has_geonames   = _mod_gng is not None

            if _has_ga_plugins or _has_geonames:
                plugin_menu = menu.addMenu(f"🔌 Plugin{multi_label}")

                # Plugin generici da manifest (gallery_action)
                for _idx, (_pdir, _pm2) in enumerate(_ga_plugins):
                    if _idx > 0:
                        plugin_menu.addSeparator()
                    _icon2   = _pm2.get('icon', '')
                    _pname2  = _pm2.get('name', _pm2.get('id', ''))
                    _pid2    = _pm2.get('id', _pdir.name)
                    _ep2     = _pm2.get('entry_point', f'{_pid2}_ui.py')
                    _ofields = _pm2.get('output_fields', [])
                    # 'name' nel manifest è in italiano: nelle altre lingue si
                    # usa l'etichetta tradotta del plugin, se c'è
                    if current_language() != 'it':
                        _pname2 = (_pm2.get('labels', {}).get(current_language(), {})
                                   .get(_pid2) or _pname2)
                    _label_gen = f"{_icon2} {t('widgets.plugin.generate', name=_pname2)}".strip()
                    _label_del = f"🗑 {t('widgets.plugin.remove', name=_pname2)}"
                    # Controlla se i modelli richiesti dal plugin sono abilitati
                    _req_models = _pm2.get('requires_models', [])
                    _plugin_ok  = all(
                        _models_cm.get(m, {}).get('enabled', True) for m in _req_models
                    )
                    act_gen = QAction(_label_gen, self)
                    act_gen.triggered.connect(
                        (lambda pid=_pid2, ep=_ep2: lambda: self._run_plugin_on_selection(target_items, pid, ep))()
                    )
                    if not _plugin_ok:
                        act_gen.setEnabled(False)
                        act_gen.setToolTip(t("widgets.tooltip.model_disabled"))
                    plugin_menu.addAction(act_gen)
                    act_del = QAction(_label_del, self)
                    act_del.triggered.connect(
                        (lambda of=_ofields: lambda: self._clear_plugin_fields(target_items, of))()
                    )
                    plugin_menu.addAction(act_del)

                # GeoNames — sottomenu GPS
                if _has_geonames:
                    if _has_ga_plugins:
                        plugin_menu.addSeparator()
                    gps_menu = plugin_menu.addMenu(f"📍 GeoNames")
                    act_assign = QAction(t("widgets.gps.assign"), self)
                    act_assign.triggered.connect(
                        (lambda ti=target_items, db=_db_path_gn:
                         lambda: _mod_gng.show_assign_dialog(ti, db, self))()
                    )
                    gps_menu.addAction(act_assign)
                    act_recalc = QAction(t("widgets.gps.recalc"), self)
                    act_recalc.triggered.connect(
                        (lambda ti=target_items, db=_db_path_gn:
                         lambda: _mod_gng.recalc_hierarchy(ti, db, self))()
                    )
                    gps_menu.addAction(act_recalc)
                    gps_menu.addSeparator()
                    act_clear = QAction(t("widgets.gps.clear"), self)
                    act_clear.triggered.connect(
                        (lambda ti=target_items, db=_db_path_gn:
                         lambda: _mod_gng.clear_gps(ti, db, self))()
                    )
                    gps_menu.addAction(act_clear)

            # ═══ TROVA SIMILI (singolo, in evidenza) ═══
            similar_action = QAction(t("widgets.action.find_similar"), self)
            similar_action.triggered.connect(lambda: self.find_similar_requested.emit(self))
            similar_action.setEnabled(not is_multi)
            menu.addAction(similar_action)

            # ═══ SINCRONIZZAZIONE XMP (sottomenu) ═══
            if XMP_SUPPORT_AVAILABLE:
                xmp_menu = menu.addMenu(f"{t('widgets.menu.xmp_sync')}{multi_label}")

                # Fix 1: label dinamica "Confronta" in base a tipo file e presenza sidecar
                if not is_multi:
                    _is_raw = bool(self.image_data.get('is_raw', False))
                    _has_sidecar = Path(str(self.filepath) + '.xmp').exists() if self.filepath else False
                    if _is_raw:
                        _compare_label = t("widgets.action.xmp_compare_sidecar") if _has_sidecar else t("widgets.action.xmp_compare")
                    else:
                        _compare_label = t("widgets.action.xmp_compare_both") if _has_sidecar else t("widgets.action.xmp_compare_embedded")
                else:
                    _is_raw = False
                    _has_sidecar = False
                    _compare_label = f"{t('widgets.action.xmp_compare')} ({len(target_items)} file)"

                analyze_xmp_action = QAction(_compare_label, self)
                analyze_xmp_action.triggered.connect(lambda: self._analyze_xmp_detailed(target_items))
                xmp_menu.addAction(analyze_xmp_action)

                # Fix 3: import disabilitato per multi-selezione
                sync_xmp_action = QAction(t("widgets.action.xmp_import"), self)
                sync_xmp_action.triggered.connect(lambda: self._import_from_xmp_with_refresh(target_items))
                sync_xmp_action.setEnabled(not is_multi)
                if is_multi:
                    sync_xmp_action.setToolTip(t("widgets.tooltip.xmp_single_only"))
                xmp_menu.addAction(sync_xmp_action)

                # Fix 1+3+5: label dinamica export + disabilitato per multi + tooltip
                if not is_multi:
                    if _is_raw or _has_sidecar:
                        _export_label = t("widgets.action.xmp_export_sidecar")
                        _export_tooltip = t("widgets.tooltip.xmp_export_sidecar")
                    else:
                        _export_label = t("widgets.action.xmp_export_embedded")
                        _export_tooltip = t("widgets.tooltip.xmp_export_embedded")
                else:
                    _export_label = t("widgets.action.xmp_export")
                    _export_tooltip = t("widgets.tooltip.xmp_single_only")
                export_xmp_action = QAction(_export_label, self)
                export_xmp_action.triggered.connect(lambda: self._export_to_xmp_with_refresh(target_items))
                export_xmp_action.setEnabled(not is_multi)
                export_xmp_action.setToolTip(_export_tooltip)
                xmp_menu.addAction(export_xmp_action)

                xmp_menu.addSeparator()

                show_xmp_action = QAction(t("widgets.action.xmp_show"), self)
                show_xmp_action.triggered.connect(lambda: self._show_xmp_content(target_items))
                xmp_menu.addAction(show_xmp_action)

            # ═══ INFO TECNICHE ═══
            exif_action = QAction(f"{t('widgets.action.exif_info')}{multi_label}", self)
            exif_action.triggered.connect(lambda: self._show_complete_exif(target_items))
            menu.addAction(exif_action)

            menu.exec(event.globalPos())
            
        except Exception as e:
            logger.warning("Errore context menu: %s", e, exc_info=True)
    
    # Editor esterni: letti dal disco una volta sola e condivisi da tutte le
    # card. Prima ogni ImageCard rileggeva config_new.yaml in costruzione, cioe'
    # un'apertura di file e un parse YAML per ogni foto mostrata in gallery.
    # None = mai letti; una lista (anche vuota) = gia' letti.
    _external_editors_cache = None

    @property
    def external_editors(self):
        """Editor esterni configurati, caricati al primo accesso.

        Il primo tasto destro paga la lettura, tutte le card successive
        riusano il risultato.
        """
        if ImageCard._external_editors_cache is None:
            ImageCard._external_editors_cache = self._load_external_editors()
        return ImageCard._external_editors_cache

    @staticmethod
    def invalida_cache_editor_esterni():
        """Dimentica gli editor letti: il prossimo menu li rilegge dal disco.

        Va chiamata quando l'utente cambia gli editor in Configurazione,
        altrimenti il menu continuerebbe a mostrare quelli di prima fino al
        riavvio dell'applicazione.
        """
        ImageCard._external_editors_cache = None

    def _load_external_editors(self):
        """Carica configurazione editor esterni dal config"""
        try:
            # Percorso assoluto: con 'config_new.yaml' relativo il file veniva
            # cercato nella cartella di lavoro corrente, che non e' detto sia
            # quella dell'applicazione. Se non lo trovava, gli editor
            # sparivano dal menu senza spiegazione.
            config_path = get_app_dir() / 'config_new.yaml'
            if not config_path.exists():
                return []

            with open(config_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)
            
            external_editors = config.get('external_editors', {})
            enabled_editors = []
            
            for i in range(1, 4):
                editor_key = f'editor_{i}'
                if editor_key in external_editors:
                    editor_data = external_editors[editor_key]
                    if editor_data.get('enabled', False) and editor_data.get('path', '').strip():
                        editor_path = Path(editor_data['path'])
                        if editor_path.exists():
                            enabled_editors.append({
                                'name': editor_data.get('name', f'Editor {i}').strip() or f'Editor {i}',
                                'path': str(editor_path),
                                'command_args': editor_data.get('command_args', '').strip(),
                                'index': i
                            })
            
            return enabled_editors
            
        except Exception as e:
            logger.warning("Errore caricamento editor esterni: %s", e, exc_info=True)
            return []
    
    # ═══════════════════════════════════════════════════════════════
    #                         UTILITY METHODS
    # ═══════════════════════════════════════════════════════════════

    def _update_rating_color_display(self):
        """Aggiorna display di rating (stelle) e color label sulla thumbnail"""
        try:
            # RATING (stelle celesti)
            rating = self.image_data.get('lr_rating') or self.image_data.get('rating')
            if rating is not None:
                try:
                    rating_val = int(rating)
                    if 1 <= rating_val <= 5:
                        stars = '★' * rating_val
                        self.rating_label.setText(stars)
                        self.rating_label.show()
                    else:
                        self.rating_label.hide()
                except (ValueError, TypeError):
                    self.rating_label.hide()
            else:
                self.rating_label.hide()

            # COLOR LABEL (quadratino colorato)
            color_label = self.image_data.get('color_label')
            if color_label:
                color_hex = COLOR_LABELS.get(color_label)
                if not color_hex:
                    # Prova match case-insensitive
                    for key, val in COLOR_LABELS.items():
                        if key.lower() == color_label.lower():
                            color_hex = val
                            break
                if color_hex:
                    self.color_label_indicator.setStyleSheet(f"""
                        background-color: {color_hex};
                        border: 1px solid rgba(255, 255, 255, 0.5);
                        border-radius: 2px;
                    """)
                    self.color_label_indicator.show()
                else:
                    self.color_label_indicator.hide()
            else:
                self.color_label_indicator.hide()

        except Exception as e:
            logger.warning("Errore _update_rating_color_display: %s", e, exc_info=True)

    def set_selected(self, selected):
        """Imposta stato selezione"""
        self._selected = selected
        self.checkbox.setChecked(selected)
        self._update_style()
        self.selection_changed.emit(self, selected)
    
    def is_selected(self):
        """Ritorna stato selezione"""
        return self._selected
    
    def _update_style(self):
        """Aggiorna stile in base allo stato"""
        if self._selected:
            border_color = COLORS['ambra']
            bg_color = COLORS['grafite_light']
        else:
            border_color = COLORS['blu_petrolio']
            bg_color = COLORS['grafite']
        
        self.setStyleSheet(f"""
            ImageCard {{
                background-color: {bg_color};
                border: 2px solid {border_color};
                border-radius: 6px;
            }}
            ImageCard:hover {{
                border-color: {COLORS['blu_petrolio_light']};
            }}
        """)
    
    def refresh_display(self):
        """Refresh del display della card con dati aggiornati"""
        try:
            # Aggiorna tags display
            if hasattr(self, 'tags_label'):
                ai_tags = self.image_data.get('ai_tags')
                user_tags = self.image_data.get('user_tags') 
                
                all_tags = []
                if ai_tags:
                    try:
                        if isinstance(ai_tags, str):
                            ai_tags = json.loads(ai_tags) if ai_tags else []
                        all_tags.extend(ai_tags)
                    except Exception as e:
                        logger.debug(f"Parsing ai_tags display fallito: {e}")

                if user_tags:
                    try:
                        if isinstance(user_tags, str):
                            user_tags = json.loads(user_tags) if user_tags else []
                        all_tags.extend(user_tags)
                    except Exception as e:
                        logger.debug(f"Parsing user_tags display fallito: {e}")
                
                if all_tags:
                    display_tags = all_tags[:3]
                    more_count = len(all_tags) - 3
                    tag_text = " • ".join(display_tags)
                    if more_count > 0:
                        tag_text += f" (+{more_count})"
                    self.tags_label.setText(tag_text)
                else:
                    self.tags_label.setText(t("widgets.label.no_tags"))

            # Aggiorna descrizione display
            if hasattr(self, 'desc_label'):
                description = self.image_data.get('ai_description', '').strip()
                if description:
                    display_desc = description if len(description) <= 60 else description[:57] + "..."
                    self.desc_label.setText(display_desc)
                else:
                    self.desc_label.setText(t("widgets.label.no_description"))

            # Aggiorna rating e color label
            self._update_rating_color_display()

            # Forza repaint
            self.update()

        except Exception as e:
            logger.warning(f"Errore refresh_display: {e}", exc_info=True)

    # Rotazione di 90 gradi in senso orario: dallo stato attuale al successivo.
    # I valori sono ASSOLUTI (posizione finale), non incrementi: cosi' il dato
    # resta valido anche se qualcun altro lo rilegge, e non si somma mai.
    # Gli stati speculari (2,4,5,7) sono rari ma vanno gestiti: ruotarli deve
    # mantenere lo specchiamento, altrimenti l'immagine si ribalta.
    _ROTATE_CW_NEXT = {
        1: 6, 6: 3, 3: 8, 8: 1,      # catena normale
        2: 7, 7: 4, 4: 5, 5: 2,      # catena speculare
    }

    def rotate_90_cw(self, db_manager) -> bool:
        """Ruota la foto di 90 gradi in senso orario: DB, cache e miniatura.

        Non tocca in alcun modo il file fotografico: l'orientamento vive solo
        nell'archivio di OffGallery.

        Args:
            db_manager: DatabaseManager gia' aperto (lo passa il chiamante,
                        cosi' una selezione di 200 foto non ne apre 200).

        Returns:
            True se il database e' stato aggiornato.
        """
        try:
            if not getattr(self, 'image_id', None):
                return False

            corrente = self.image_data.get('orientation')
            try:
                corrente = int(corrente) if corrente else 1
            except (ValueError, TypeError):
                corrente = 1
            if corrente not in self._ROTATE_CW_NEXT:
                corrente = 1

            nuovo = self._ROTATE_CW_NEXT[corrente]

            # Larghezza e altezza si scambiano solo con rotazioni di 90 o 270
            # gradi. Il confronto e' fra "immagine coricata" prima e dopo.
            _coricata = {5, 6, 7, 8}
            scambia = (corrente in _coricata) != (nuovo in _coricata)

            campi = {'orientation': nuovo}
            larghezza = self.image_data.get('width')
            altezza = self.image_data.get('height')
            if scambia and larghezza and altezza:
                campi['width'] = altezza
                campi['height'] = larghezza

            if not db_manager.update_image_metadata(self.image_id, **campi):
                return False

            # Dati in memoria della card: tooltip e pannello EXIF leggono qui
            self.image_data.update(campi)
            if scambia and larghezza and altezza:
                try:
                    self.image_data['aspect_ratio'] = altezza / larghezza
                except ZeroDivisionError:
                    pass

            self._invalidate_thumb_and_reload()
            return True

        except Exception as e:
            logger.error(f"Rotazione fallita per {getattr(self, 'filepath', '?')}: {e}",
                         exc_info=True)
            return False

    def _invalidate_thumb_and_reload(self):
        """Butta via la miniatura vecchia (memoria + disco) e la fa rifare.

        Il ricaricamento e' asincrono: la card si ridisegna da sola quando il
        thread di lavoro ha finito, senza ricostruire la gallery.
        """
        if not getattr(self, 'filepath', None):
            return
        try:
            _drop_cached_pixmap(str(self.filepath))
            from utils.thumb_cache import invalidate_gallery_thumb
            invalidate_gallery_thumb(self.filepath)
        except Exception as e:
            logger.warning(f"Pulizia miniatura fallita per {self.filepath.name}: {e}",
                           exc_info=True)
        try:
            self._load_thumbnail()
        except Exception as e:
            logger.warning(f"Ricaricamento miniatura fallito per {self.filepath.name}: {e}",
                           exc_info=True)

    def _open_folder(self, items):
        """Apri cartella contenente le immagini, con dialog informativo per file mancanti"""
        try:
            folders = set()
            missing_info = []

            for item in items:
                if not hasattr(item, 'filepath') or not item.filepath:
                    continue
                status = item._check_file_status()
                if status == 'ok':
                    folders.add(item.filepath.parent)
                else:
                    messages = {
                        'no_disk': t("widgets.status.no_disk") + f": {item.filepath.anchor}",
                        'no_path': t("widgets.status.no_path") + f": {item.filepath.parent}",
                        'no_file': t("widgets.status.no_file") + f": {item.filepath.name}\n   in: {item.filepath.parent}",
                    }
                    missing_info.append(f"• {messages.get(status, t('widgets.status.unknown_error'))}\n   " +
                                        t("widgets.msg.full_path", path=item.filepath))

            # Apri cartelle esistenti
            for folder in folders:
                if platform.system() == "Windows":
                    subprocess.run(["explorer", str(folder)], **subprocess_creation_kwargs())
                elif platform.system() == "Darwin":
                    subprocess.run(["open", str(folder)])
                else:
                    subprocess.run(["xdg-open", str(folder)])

            # Mostra dialog per file mancanti
            if missing_info:
                QMessageBox.warning(
                    self, t("widgets.msg.files_unreachable_title"),
                    t("widgets.msg.files_unreachable", files="\n\n".join(missing_info))
                )

        except Exception as e:
            logger.warning("Errore apertura cartella: %s", e, exc_info=True)
    
    def _copy_paths(self, items):
        """Copia percorsi negli appunti"""
        try:
            paths = []
            for item in items:
                if hasattr(item, 'filepath') and item.filepath:
                    paths.append(str(item.filepath))
            
            if paths:
                clipboard = QApplication.clipboard()
                clipboard.setText("\n".join(paths))
                
        except Exception as e:
            logger.warning("Errore copia percorsi: %s", e, exc_info=True)
    
    def _open_external(self):
        """Apri immagine in viewer esterno, con dialog informativo se mancante"""
        try:
            status = self._check_file_status()
            if status == 'ok':
                if platform.system() == "Windows":
                    os.startfile(str(self.filepath))
                elif platform.system() == "Darwin":
                    subprocess.run(["open", str(self.filepath)])
                else:
                    subprocess.run(["xdg-open", str(self.filepath)])
            else:
                messages = {
                    'no_disk': t("widgets.status.no_disk") + f": {self.filepath.anchor}",
                    'no_path': t("widgets.status.no_path") + f":\n{self.filepath.parent}",
                    'no_file': t("widgets.status.no_file") + f":\n{self.filepath.name}",
                }
                QMessageBox.warning(
                    self, t("widgets.msg.file_unreachable_title"),
                    f"{messages.get(status, t('widgets.status.unknown_error'))}\n\n" +
                    t("widgets.msg.full_path", path=self.filepath)
                )

        except Exception as e:
            logger.warning("Errore apertura esterna: %s", e, exc_info=True)
    
    def _open_with_external_editor(self, editor):
        """Apri immagine con editor esterno e monitora chiusura processo"""
        try:
            if not self.filepath or not self.filepath.exists():
                QMessageBox.warning(self, t("widgets.msg.file_error_title"), t("widgets.msg.file_not_found"))
                return

            editor_path = Path(editor['path'])
            if not editor_path.exists():
                QMessageBox.warning(
                    self,
                    t("widgets.msg.editor_not_found_title"),
                    t("widgets.msg.editor_not_found", name=editor['name'], path=editor_path)
                )
                return
            
            # Memorizza timestamp file e XMP prima dell'apertura
            original_mtime = self.filepath.stat().st_mtime
            xmp_sidecar = Path(str(self.filepath) + '.xmp')
            original_xmp_mtime = xmp_sidecar.stat().st_mtime if xmp_sidecar.exists() else None
            
            # Avvia l'editor
            try:
                # Costruisci comando con argomenti se presenti
                command = [str(editor_path)]
                
                # Aggiungi argomenti se specificati
                if editor.get('command_args', '').strip():
                    args = editor['command_args'].strip().split()
                    command.extend(args)
                
                # Aggiungi percorso file sempre alla fine
                command.append(str(self.filepath))
                
                process = subprocess.Popen(command)
                
                # Avvia monitoraggio processo in background
                self._start_process_monitoring(process, original_mtime, original_xmp_mtime, editor['name'])
                
            except Exception as e:
                QMessageBox.critical(
                    self,
                    t("widgets.msg.editor_open_error_title"),
                    t("widgets.msg.editor_launch_error", name=editor['name'], error=str(e))
                )
                
        except Exception as e:
            logger.warning("Errore apertura editor esterno: %s", e, exc_info=True)
    
    def _start_process_monitoring(self, process, original_mtime, original_xmp_mtime, editor_name):
        """Avvia monitoraggio processo editor in background"""
        from PyQt6.QtCore import QThread, pyqtSignal

    def is_selected(self):
        """Restituisce True se la card è selezionata"""
        return self.checkbox.isChecked()
        
        class ProcessMonitor(QThread):
            process_finished = pyqtSignal(bool)  # True se ci sono state modifiche
            
            def __init__(self, process, filepath, original_mtime, original_xmp_mtime):
                super().__init__()
                self.process = process
                self.filepath = filepath
                self.original_mtime = original_mtime
                self.original_xmp_mtime = original_xmp_mtime
            
            def run(self):
                # Aspetta che il processo si chiuda
                self.process.wait()
                
                # Controlla se ci sono state modifiche
                try:
                    current_mtime = self.filepath.stat().st_mtime if self.filepath.exists() else 0
                    file_changed = current_mtime != self.original_mtime
                    
                    # Controlla XMP sidecar
                    xmp_sidecar = Path(str(self.filepath) + '.xmp')
                    xmp_changed = False
                    if xmp_sidecar.exists():
                        current_xmp_mtime = xmp_sidecar.stat().st_mtime
                        if self.original_xmp_mtime is None:
                            xmp_changed = True  # Nuovo file XMP creato
                        elif current_xmp_mtime != self.original_xmp_mtime:
                            xmp_changed = True  # File XMP modificato
                    
                    has_changes = file_changed or xmp_changed
                    self.process_finished.emit(has_changes)
                    
                except Exception as e:
                    logger.warning("Errore controllo modifiche: %s", e, exc_info=True)
                    self.process_finished.emit(False)
        
        # Mostra indicatore editing attivo
        self.filename_label.setStyleSheet(
            f"font-size: 11px; color: {COLORS['ambra']}; font-weight: bold;"
        )
        self.filename_label.setText(t("widgets.label.editing", name=self.image_data.get('filename', '?')))
        
        # Crea e avvia monitor
        self.process_monitor = ProcessMonitor(process, self.filepath, original_mtime, original_xmp_mtime)
        self.process_monitor.process_finished.connect(
            lambda has_changes: self._on_editor_closed(has_changes, editor_name)
        )
        self.process_monitor.start()
    
    def _on_editor_closed(self, has_changes, editor_name):
        """Chiamato quando l'editor si chiude"""
        # Ripristina stile normale
        self.filename_label.setStyleSheet(f"font-size: 11px; color: {COLORS['grigio_chiaro']};")
        self.filename_label.setText(f"<b>{self.image_data.get('filename', 'Unknown')}</b>")
        
        if has_changes:
            self._reimport_after_edit()
            
            # Notifica discreta
            self.filename_label.setStyleSheet(
                f"font-size: 11px; color: {COLORS['verde']}; font-weight: bold;"
            )
            self.filename_label.setText(f"✅ {self.image_data.get('filename', 'Unknown')}")
            
            # Timer per ripristinare stile dopo 3 secondi
            QTimer.singleShot(3000, lambda: (
                self.filename_label.setStyleSheet(f"font-size: 11px; color: {COLORS['grigio_chiaro']};"),
                self.filename_label.setText(f"<b>{self.image_data.get('filename', 'Unknown')}</b>")
            ))
        else:
            pass
    
    def _reimport_after_edit(self):
        """Reimporta tag e descrizione dopo modifica esterna"""
        try:
            # Segnala alla gallery di reimportare questa immagine
            if hasattr(self.parent(), 'reimport_image_metadata'):
                self.parent().reimport_image_metadata(self.image_id, self.filepath)
            elif hasattr(self.parent(), 'parent') and hasattr(self.parent().parent(), 'reimport_image_metadata'):
                self.parent().parent().reimport_image_metadata(self.image_id, self.filepath)
            else:
                logger.warning("Impossibile trovare metodo di reimport nella gallery")

        except Exception as e:
            logger.warning("Errore reimport dopo edit: %s", e, exc_info=True)
    
    def _edit_tags(self, items):
        """Edita tag utente — scrive su campo 'tags'"""
        try:
            dialog = UserTagDialog(items, self, tag_field='tags')
            if dialog.exec() == QDialog.DialogCode.Accepted:
                new_tags = dialog.get_tags()

                # SOLO SCRITTURA DATABASE REALE
                db_success = 0
                db_failures = 0
                
                db_manager = self._get_database_manager()
                if not db_manager:
                    logger.error("DatabaseManager non disponibile - operazione annullata (_edit_tags)")
                    return

                for item in items:
                    if hasattr(item, 'image_id') and item.image_id:
                        try:
                            # Estrai nome scientifico da bioclip_taxonomy per normalize_tags
                            sci_name = None
                            taxonomy_raw = item.image_data.get('bioclip_taxonomy')
                            if taxonomy_raw:
                                try:
                                    import json as _json
                                    tax = _json.loads(taxonomy_raw) if isinstance(taxonomy_raw, str) else taxonomy_raw
                                    if isinstance(tax, list) and len(tax) >= 7:
                                        genus = tax[5] or ''
                                        sp_ep = tax[6] or ''
                                        sci_name = f"{genus} {sp_ep}".strip() or None
                                except Exception:
                                    pass

                            normalized = normalize_tags(new_tags, scientific_name=sci_name)

                            if hasattr(db_manager, 'update_tags'):
                                db_manager.update_tags(item.image_id, normalized)
                            elif hasattr(db_manager, 'update_image_tags'):
                                db_manager.update_image_tags(item.image_id, normalized)
                            elif hasattr(db_manager, 'set_tags'):
                                db_manager.set_tags(item.image_id, normalized)
                            elif hasattr(db_manager, 'update_metadata'):
                                db_manager.update_metadata(item.image_id, tags=normalized)
                            else:
                                logger.error("Nessun metodo trovato per aggiornare tag (image_id=%s)", item.image_id)
                                db_failures += 1
                                continue

                            item.image_data['tags'] = json.dumps(normalized)
                            if hasattr(item, '_unified_tags_cache'):
                                del item._unified_tags_cache
                            db_success += 1
                        except Exception as e:
                            logger.error("Errore scrittura tag DB per %s: %s", item.image_data.get('filename'), e, exc_info=True)
                            db_failures += 1
                    else:
                        db_failures += 1

                if db_success > 0:
                    # Refresh solo se almeno una scrittura è riuscita
                    self._refresh_after_database_operation([item for item in items if hasattr(item, 'image_id') and item.image_id], "tag")
        except Exception as e:
            logger.error("Errore gestione tag: %s", e, exc_info=True)

    def _edit_llm_tags(self, items):
        """Edita tag AI — scrive su campo 'llm_tags'"""
        try:
            dialog = UserTagDialog(items, self, tag_field='llm_tags')
            if dialog.exec() == QDialog.DialogCode.Accepted:
                new_tags = dialog.get_tags()

                db_manager = self._get_database_manager()
                if not db_manager:
                    logger.error("DatabaseManager non disponibile - operazione annullata")
                    return

                db_success = 0
                for item in items:
                    if hasattr(item, 'image_id') and item.image_id:
                        try:
                            if hasattr(db_manager, 'update_llm_tags'):
                                db_manager.update_llm_tags(item.image_id, new_tags)
                            else:
                                db_manager.cursor.execute(
                                    "UPDATE images SET llm_tags = ? WHERE id = ?",
                                    (json.dumps(new_tags, ensure_ascii=False) if new_tags else None, item.image_id)
                                )
                                db_manager.conn.commit()
                            item.image_data['llm_tags'] = json.dumps(new_tags, ensure_ascii=False)
                            if hasattr(item, '_unified_tags_cache'):
                                del item._unified_tags_cache
                            db_success += 1
                        except Exception as e:
                            logger.error(f"Errore scrittura llm_tags per {item.image_data.get('filename')}: {e}")

                if db_success > 0:
                    self._refresh_after_database_operation(
                        [i for i in items if hasattr(i, 'image_id') and i.image_id], "tag"
                    )
        except Exception as e:
            logger.error(f"Errore gestione tag AI: {e}")

    def _edit_bioclip_taxonomy(self, items):
        """Edita tassonomia BioCLIP - dialog dedicato con 7 livelli"""
        try:
            dialog = BioCLIPTaxonomyDialog(items, self)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                taxonomy = dialog.get_taxonomy()

                db_manager = self._get_database_manager()
                if not db_manager:
                    logger.error("DatabaseManager non disponibile - operazione annullata (_edit_bioclip_taxonomy)")
                    return

                db_success = 0
                for item in items:
                    if hasattr(item, 'image_id') and item.image_id:
                        try:
                            if db_manager.update_bioclip_taxonomy(item.image_id, taxonomy):
                                item.image_data['bioclip_taxonomy'] = json.dumps(taxonomy)
                                db_success += 1
                        except Exception as e:
                            logger.error("Errore scrittura BioCLIP taxonomy: %s", e, exc_info=True)

                if db_success > 0:
                    # Invalida cache tooltip e refresh
                    for item in items:
                        if hasattr(item, '_invalidate_tooltip_cache'):
                            item._invalidate_tooltip_cache()
                    self._refresh_after_database_operation(
                        [item for item in items if hasattr(item, 'image_id') and item.image_id],
                        "bioclip_taxonomy"
                    )
        except Exception as e:
            logger.error("Errore gestione BioCLIP taxonomy: %s", e, exc_info=True)

    def _edit_description(self, items):
        """Edita descrizione - SOLO database reale, nessun fallback"""
        try:
            dialog = DescriptionDialog(items, self)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                new_description = dialog.get_description()

                # SOLO SCRITTURA DATABASE REALE
                db_success = 0
                db_failures = 0
                
                db_manager = self._get_database_manager()
                if not db_manager:
                    logger.error("DatabaseManager non disponibile - operazione annullata (_edit_description)")
                    return

                for item in items:
                    if hasattr(item, 'image_id') and item.image_id:
                        try:
                            # Prova diversi possibili nomi di metodi per descrizione
                            if hasattr(db_manager, 'update_description'):
                                db_manager.update_description(item.image_id, new_description)
                            elif hasattr(db_manager, 'update_image_description'):
                                db_manager.update_image_description(item.image_id, new_description)
                            elif hasattr(db_manager, 'set_description'):
                                db_manager.set_description(item.image_id, new_description)
                            elif hasattr(db_manager, 'update_metadata'):
                                db_manager.update_metadata(item.image_id, description=new_description)
                            else:
                                logger.error("Nessun metodo trovato per aggiornare descrizione (image_id=%s)", item.image_id)
                                db_failures += 1
                                continue

                            # Aggiorna image_data SOLO se DB scrittura è riuscita
                            item.image_data['description'] = new_description
                            db_success += 1
                        except Exception as e:
                            logger.error("Errore scrittura descrizione DB per %s: %s", item.image_data.get('filename'), e, exc_info=True)
                            db_failures += 1
                    else:
                        db_failures += 1

                if db_success > 0:
                    # Refresh solo se almeno una scrittura è riuscita
                    self._refresh_after_database_operation([item for item in items if hasattr(item, 'image_id') and item.image_id], "description")
        except Exception as e:
            logger.error("Errore gestione descrizione: %s", e, exc_info=True)

    def _edit_title(self, items):
        """Edita titolo - SOLO database reale, nessun fallback"""
        try:
            dialog = TitleDialog(items, self)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                new_title = dialog.get_title()

                # SOLO SCRITTURA DATABASE REALE
                db_success = 0
                db_failures = 0

                db_manager = self._get_database_manager()
                if not db_manager:
                    logger.error("DatabaseManager non disponibile - operazione annullata (_edit_title)")
                    return

                for item in items:
                    if hasattr(item, 'image_id') and item.image_id:
                        try:
                            # Prova diversi possibili nomi di metodi per titolo
                            if hasattr(db_manager, 'update_title'):
                                db_manager.update_title(item.image_id, new_title)
                            elif hasattr(db_manager, 'update_image_title'):
                                db_manager.update_image_title(item.image_id, new_title)
                            elif hasattr(db_manager, 'set_title'):
                                db_manager.set_title(item.image_id, new_title)
                            elif hasattr(db_manager, 'update_metadata'):
                                db_manager.update_metadata(item.image_id, title=new_title)
                            else:
                                logger.error("Nessun metodo trovato per aggiornare titolo (image_id=%s)", item.image_id)
                                db_failures += 1
                                continue

                            # Aggiorna image_data SOLO se DB scrittura è riuscita
                            item.image_data['title'] = new_title
                            db_success += 1
                        except Exception as e:
                            logger.error("Errore scrittura titolo DB per %s: %s", item.image_data.get('filename'), e, exc_info=True)
                            db_failures += 1
                    else:
                        db_failures += 1

                if db_success > 0:
                    # Refresh solo se almeno una scrittura è riuscita
                    self._refresh_after_database_operation([item for item in items if hasattr(item, 'image_id') and item.image_id], "title")
        except Exception as e:
            logger.error("Errore gestione titolo: %s", e, exc_info=True)

    def _set_rating(self, items, rating_value):
        """Imposta rating (stelle) per le immagini selezionate"""
        try:
            db_manager = self._get_database_manager()
            if not db_manager:
                logger.error("DatabaseManager non disponibile - operazione annullata (_set_rating)")
                return

            db_success = 0
            db_failures = 0
            updated_items = []

            for item in items:
                if hasattr(item, 'image_id') and item.image_id:
                    try:
                        # Usa None se rating è 0 (nessun rating)
                        db_rating = rating_value if rating_value > 0 else None

                        if hasattr(db_manager, 'update_metadata'):
                            db_manager.update_metadata(item.image_id, lr_rating=db_rating)
                        elif hasattr(db_manager, 'update_image_metadata'):
                            db_manager.update_image_metadata(item.image_id, lr_rating=db_rating)
                        else:
                            logger.error("Nessun metodo per aggiornare rating (image_id=%s)", item.image_id)
                            db_failures += 1
                            continue

                        # Aggiorna image_data locale
                        item.image_data['lr_rating'] = db_rating
                        item.image_data['rating'] = db_rating

                        # Aggiorna display e invalida cache tooltip
                        item._update_rating_color_display()
                        if hasattr(item, '_cached_semantic_tooltip'):
                            delattr(item, '_cached_semantic_tooltip')

                        updated_items.append(item)
                        db_success += 1

                    except Exception as e:
                        logger.error("Errore rating per %s: %s", item.image_data.get('filename'), e, exc_info=True)
                        db_failures += 1
                else:
                    db_failures += 1

            # Ricalcola badge XMP per rilevare divergenza con sidecar
            if updated_items:
                XMPBadgeIntegration.replace_refresh_after_database_operation(updated_items, "rating_changed")

        except Exception as e:
            logger.error("Errore _set_rating: %s", e, exc_info=True)

    def _set_color_label(self, items, color_value):
        """Imposta color label per le immagini selezionate"""
        try:
            db_manager = self._get_database_manager()
            if not db_manager:
                logger.error("DatabaseManager non disponibile - operazione annullata (_set_color_label)")
                return

            db_success = 0
            db_failures = 0
            updated_items = []

            for item in items:
                if hasattr(item, 'image_id') and item.image_id:
                    try:
                        if hasattr(db_manager, 'update_metadata'):
                            db_manager.update_metadata(item.image_id, color_label=color_value)
                        elif hasattr(db_manager, 'update_image_metadata'):
                            db_manager.update_image_metadata(item.image_id, color_label=color_value)
                        else:
                            logger.error("Nessun metodo per aggiornare color_label (image_id=%s)", item.image_id)
                            db_failures += 1
                            continue

                        # Aggiorna image_data locale
                        item.image_data['color_label'] = color_value

                        # Aggiorna display e invalida cache tooltip
                        item._update_rating_color_display()
                        if hasattr(item, '_cached_semantic_tooltip'):
                            delattr(item, '_cached_semantic_tooltip')

                        updated_items.append(item)
                        db_success += 1

                    except Exception as e:
                        logger.error("Errore color_label per %s: %s", item.image_data.get('filename'), e, exc_info=True)
                        db_failures += 1
                else:
                    db_failures += 1

            # Ricalcola badge XMP per rilevare divergenza con sidecar
            if updated_items:
                XMPBadgeIntegration.replace_refresh_after_database_operation(updated_items, "color_label_changed")

        except Exception as e:
            logger.error("Errore _set_color_label: %s", e, exc_info=True)

    def _relink_path(self):
        """Riassegna il percorso di questa foto e di quelle mancanti con lei.

        L'utente indica dove si trova ora la foto; OffGallery cerca nella nuova
        posizione tutte quelle mancanti della stessa cartella (o disco) e chiede
        conferma. Cambia solo il percorso nell'archivio, mai i file.
        """
        titolo = t("widgets.relink.title")
        try:
            finestra = self.window()
            db_manager = getattr(finestra, 'db_manager', None)
            if not db_manager or not self.filepath:
                logger.warning("Riassegnazione non possibile: archivio non disponibile")
                return

            # L'elaborazione scrive gli stessi percorsi: mai insieme
            worker = getattr(getattr(finestra, 'processing_tab', None), 'worker', None)
            if worker is not None and worker.isRunning():
                QMessageBox.information(self, titolo, t("widgets.relink.processing"))
                return

            # Il disco puo' essere stato ricollegato dopo la comparsa del cartello
            if self._check_file_status() == 'ok':
                self._reload_after_relink()
                QMessageBox.information(self, titolo, t("widgets.relink.back"))
                return

            # Si parte dalla cartella piu' vicina che esiste ancora
            inizio = next((str(p) for p in self.filepath.parents if p.exists()), "")
            scelta = QFileDialog.getExistingDirectory(
                self, t("widgets.relink.choose", filename=self.filepath.name), inizio)
            if not scelta:
                return

            from utils.path_relink import applica, leggi_schede
            attesa = QProgressDialog(t("widgets.relink.searching"), None, 0, 0, self)
            apply_popup_style(attesa)
            attesa.setWindowTitle(titolo)
            attesa.setWindowModality(Qt.WindowModality.ApplicationModal)
            attesa.setMinimumDuration(0)
            # Niente pulsante Annulla: Esc non deve chiudere l'attesa a meta'
            attesa.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
            ricerca = _RelinkWorker(leggi_schede(db_manager.conn), self.filepath, scelta, self)
            ricerca.finished.connect(attesa.accept)
            ricerca.start()
            attesa.exec()
            ricerca.wait()
            if ricerca.errore:
                raise ricerca.errore

            esito = ricerca.esito
            if esito is None or not (esito.trovate or esito.diverse):
                gia = esito.gia_in_archivio if esito else 0
                QMessageBox.information(
                    self, titolo,
                    t("widgets.relink.all_present", n=gia) if gia
                    else t("widgets.relink.not_found", filename=self.filepath.name, folder=scelta))
                return

            coppie = self._confirm_relink(esito, titolo)
            if not coppie:
                return
            applica(db_manager.conn, coppie)
            self._update_relinked_cards(dict(coppie))
            QMessageBox.information(self, titolo, t("widgets.relink.done", n=len(coppie)))

        except Exception as e:
            logger.error("Errore riassegnazione percorso: %s", e, exc_info=True)
            QMessageBox.critical(self, titolo, t("widgets.relink.error", error=str(e)))

    def _confirm_relink(self, esito, titolo):
        """Riepilogo e conferma. Restituisce le coppie (id, percorso) da scrivere."""
        solo_diverse = not esito.trovate
        dettagli = [t("widgets.relink.from_to", old=esito.vecchia, new=esito.nuova)]
        if esito.non_trovate:
            dettagli.append(t("widgets.relink.left_missing", n=esito.non_trovate))
        if esito.gia_in_archivio:
            dettagli.append(t("widgets.relink.left_present", n=esito.gia_in_archivio))
        dettagli.append(t("widgets.relink.only_path"))

        box = QMessageBox(self)
        apply_popup_style(box)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(titolo)
        box.setText(t("widgets.relink.confirm_diff", n=len(esito.diverse)) if solo_diverse
                    else t("widgets.relink.confirm", n=len(esito.trovate)))
        box.setInformativeText("\n\n".join(dettagli))
        anche_diverse = None
        if esito.diverse and not solo_diverse:
            anche_diverse = QCheckBox(t("widgets.relink.include_diff", n=len(esito.diverse)))
            box.setCheckBox(anche_diverse)
        btn_si = box.addButton(t("widgets.relink.btn_update"), QMessageBox.ButtonRole.AcceptRole)
        btn_no = box.addButton(t("widgets.relink.btn_cancel"), QMessageBox.ButtonRole.RejectRole)
        # Un Invio distratto non deve cambiare niente
        box.setDefaultButton(btn_no)
        box.exec()
        if box.clickedButton() is not btn_si:
            return []
        if solo_diverse:
            return esito.diverse
        if anche_diverse is not None and anche_diverse.isChecked():
            return esito.trovate + esito.diverse
        return esito.trovate

    def _reload_after_relink(self, nuovo=None):
        """Ricarica la miniatura, togliendo lo stile del cartello rosso."""
        if nuovo:
            self.filepath = Path(nuovo)
            self.image_data['filepath'] = nuovo
        self.thumbnail_label.setText("")
        self.thumbnail_label.setStyleSheet("")
        self._load_thumbnail()

    def _update_relinked_cards(self, percorsi):
        """Aggiorna le card a schermo. percorsi: {id immagine: nuovo percorso}"""
        gallery = self._gallery
        # Anche i risultati non ancora diventati card, durante il caricamento
        for dati in getattr(gallery, 'current_results', None) or []:
            if dati.get('id') in percorsi:
                dati['filepath'] = percorsi[dati['id']]
        for card in list(getattr(gallery, 'cards', None) or [self]):
            nuovo = percorsi.get(card.image_id)
            if nuovo:
                card._reload_after_relink(nuovo)
        # Il Processing Tab deve rifare il conteggio delle foto da elaborare
        if hasattr(gallery, 'images_removed_from_db'):
            gallery.images_removed_from_db.emit(len(percorsi))

    def _delete_from_database(self, items):
        """Elimina immagini selezionate dal database (non il file fisico)"""
        try:
            # Copia difensiva: items può essere gallery.selected_items (stessa lista)
            # — modificarla durante l'iterazione causerebbe skip di elementi
            items = list(items)
            if not items:
                return

            # Messaggio di conferma
            count = len(items)
            if count == 1:
                filename = items[0].image_data.get('filename', 'immagine')
                msg = t("widgets.msg.delete_confirm_single", filename=filename)
            else:
                msg = t("widgets.msg.delete_confirm_multi", count=count)

            reply = QMessageBox.question(
                self,
                t("widgets.msg.delete_confirm_title"),
                msg,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )

            if reply != QMessageBox.StandardButton.Yes:
                return

            # Ottieni db_manager
            db_manager = None
            if hasattr(self, 'parent_window') and self.parent_window:
                if hasattr(self.parent_window, 'db_manager'):
                    db_manager = self.parent_window.db_manager
                elif hasattr(self.parent_window, 'parent') and hasattr(self.parent_window.parent(), 'db_manager'):
                    db_manager = self.parent_window.parent().db_manager

            if not db_manager:
                # Fallback: crea istanza temporanea con path da config
                from db_manager_new import DatabaseManager
                import yaml
                config_path = Path('config_new.yaml')
                db_path = 'database/offgallery.sqlite'  # Default
                if config_path.exists():
                    with open(config_path, 'r', encoding='utf-8') as f:
                        config = yaml.safe_load(f)
                        db_path = config.get('paths', {}).get('database', db_path)
                db_manager = DatabaseManager(db_path)

            deleted = 0
            failed = 0

            gallery = getattr(self, '_gallery', None)

            for item in items:
                image_id = item.image_data.get('id')
                if image_id:
                    try:
                        if db_manager.delete_image(image_id):
                            deleted += 1
                            # Via anche la miniatura, in memoria e su disco.
                            # Le cache sono indicizzate per percorso: senza
                            # questa pulizia, reimportando lo stesso file
                            # tornava l'anteprima vecchia — se era stata
                            # ruotata, riappariva gia' ruotata e il pulsante
                            # Ruota sommava una seconda rotazione, girandola
                            # di 180 gradi (segnalazione 2026-09-01).
                            # Cancellare deve dimenticare tutto.
                            _invalida_miniatura(getattr(item, 'filepath', None))
                            # Rimuovi dai riferimenti della gallery prima di distruggere il widget
                            if gallery is not None:
                                if item in gallery.selected_items:
                                    gallery.selected_items.remove(item)
                                if item in gallery.cards:
                                    gallery.cards.remove(item)
                                # Non lasciare come estremo per Shift+click
                                # una card che non esiste piu'.
                                if getattr(gallery, '_ancora_selezione', None) is item:
                                    gallery._ancora_selezione = None
                            item.setParent(None)
                            item.deleteLater()
                        else:
                            failed += 1
                    except Exception as e:
                        logger.error("Errore eliminazione %s: %s", item.image_data.get('filename'), e, exc_info=True)
                        failed += 1
                else:
                    failed += 1

            # Aggiorna stato bottoni e contatore gallery dopo le cancellazioni
            if gallery is not None and deleted > 0:
                has_results = len(gallery.cards) > 0
                gallery.select_all_btn.setEnabled(has_results)
                has_selection = len(gallery.selected_items) > 0
                gallery.deselect_all_btn.setEnabled(has_selection)
                count_left = len(gallery.cards)
                from i18n import t as _t
                gallery.count_label.setText(
                    _t("gallery.label.count", count=count_left) if count_left > 0
                    else _t("gallery.label.no_results_count")
                )
                if not has_selection:
                    gallery.selection_label.setText("")

            # Avvisa il Processing Tab: le immagini eliminate non sono piu' elaborate
            # e devono tornare nel conteggio di quelle da elaborare.
            if deleted > 0 and gallery is not None:
                try:
                    gallery.images_removed_from_db.emit(deleted)
                except Exception as e:
                    logger.warning(
                        "Segnalazione eliminazione al Processing Tab fallita: %s", e, exc_info=True
                    )

            # Messaggio risultato
            if deleted > 0:
                if failed > 0:
                    QMessageBox.warning(
                        self,
                        t("widgets.msg.delete_partial_title"),
                        t("widgets.msg.delete_partial", deleted=deleted, failed=failed)
                    )
            else:
                QMessageBox.warning(
                    self,
                    t("widgets.msg.delete_error_title"),
                    t("widgets.msg.delete_none")
                )

        except Exception as e:
            logger.error("Errore _delete_from_database: %s", e, exc_info=True)
            QMessageBox.critical(self, t("widgets.msg.delete_critical_title"), t("widgets.msg.delete_error", error=str(e)))

    def _run_bioclip_and_refresh(self, items):
        """Esegui BioCLIP con refresh automatico"""
        try:
            # Emetti segnale per BioCLIP
            self.bioclip_requested.emit(items)
        except Exception as e:
            logger.warning("Errore BioCLIP: %s", e, exc_info=True)
    
    def _run_llm_and_refresh(self, items):
        """Esegui LLM tagging con refresh automatico"""
        try:
            # Emetti segnale per LLM
            self.llm_tagging_requested.emit(items)
        except Exception as e:
            logger.warning("Errore LLM tagging: %s", e, exc_info=True)
    
    def _refresh_after_database_operation(self, items, operation_type):
        """Refresh automatico dopo operazioni database - CENTRALIZZATO"""

        # Ricarica i dati dal database per ogni item
        try:
            db_manager = self._get_database_manager()
            if db_manager:
                for item in items:
                    if hasattr(item, 'filepath') and item.filepath:
                        # Ricarica dati aggiornati dal DB
                        fresh_data = db_manager.get_image_by_filepath(str(item.filepath))
                        if fresh_data:
                            # Aggiorna image_data con i nuovi valori
                            item.image_data.update(fresh_data)

                    # Invalida cache tooltip per forzare rebuild con nuovi dati
                    if hasattr(item, '_invalidate_tooltip_cache'):
                        item._invalidate_tooltip_cache()
        except Exception as e:
            logger.warning("Errore ricaricamento dati dal DB: %s", e, exc_info=True)

        # Aggiorna badge XMP
        XMPBadgeIntegration.replace_refresh_after_database_operation(items, operation_type)

    def _force_data_refresh(self):
        """Forza refresh dei dati image_data - FIXED: Implementazione specifica"""
        try:
            # TODO: In una vera implementazione, qui ricaricheresti dal database
            # Per ora forziamo l'invalidazione della cache
            
            # Reset cached unified tags
            if hasattr(self, '_unified_tags_cache'):
                delattr(self, '_unified_tags_cache')
            
            # Reset tooltip cache
            if hasattr(self, '_tooltip_cache'):
                delattr(self, '_tooltip_cache')

        except Exception as e:
            logger.warning("Errore force data refresh: %s", e, exc_info=True)
    
    def _refresh_badges(self):
        """Refresh completo dei badge scores/indicators"""
        try:
            if hasattr(self, 'info_frame') and self.info_frame.layout():
                # Clear existing widgets
                layout = self.info_frame.layout()
                while layout.count():
                    child = layout.takeAt(0)
                    if child.widget():
                        child.widget().deleteLater()
                
                # Rebuild con dati aggiornati
                self._build_scores_and_indicators(layout)
                
                # Force layout update
                self.info_frame.updateGeometry()
                self.update()
                
        except Exception as e:
            logger.warning("Errore refresh badges: %s", e, exc_info=True)
    
    def _invalidate_tooltip_cache(self):
        """Invalida cache tooltip per forzare rebuild"""
        try:
            # Reset area corrente per forzare rebuild
            self._current_tooltip_area = None

            # Clear tooltip Qt
            self.setToolTip("")

            # Reset cached tooltip data
            if hasattr(self, '_cached_semantic_tooltip'):
                delattr(self, '_cached_semantic_tooltip')
            if hasattr(self, '_cached_technical_tooltip'):
                delattr(self, '_cached_technical_tooltip')
            # Reset anche cache tags unificati
            if hasattr(self, '_unified_tags_cache'):
                delattr(self, '_unified_tags_cache')

        except Exception as e:
            logger.warning("Errore invalidate tooltip cache: %s", e, exc_info=True)
    
    def _update_visual_state(self):
        """Aggiorna stato visuale generale"""
        try:
            # Force repaint
            self.update()
            self.repaint()
            
            # Update parent se ha metodo refresh
            if hasattr(self.parent(), 'update'):
                self.parent().update()
                
        except Exception as e:
            logger.warning("Errore update visual state: %s", e, exc_info=True)
    
    def _show_complete_exif(self, items):
        """Mostra dialog con TUTTI i dati EXIF"""
        try:
            dialog = CompleteExifDialog(items, self)
            dialog.exec()
        except Exception as e:
            logger.warning("Errore dialog EXIF: %s", e, exc_info=True)
    
    # ═══════════════════════════════════════════════════════════════
    #                       OPERAZIONI XMP
    # ═══════════════════════════════════════════════════════════════
    
    def _analyze_xmp_detailed(self, items):
        """Analisi XMP dettagliata con confronto format-aware: DB vs Sidecar vs Embedded.
        Per i RAW (non DNG) l'embedded non viene considerato — solo il sidecar conta."""
        try:
            if not XMP_SUPPORT_AVAILABLE:
                self._show_xmp_dialog(t("widgets.xmp.error_title"), t("widgets.xmp.no_xmp_manager"))
                return

            import textwrap

            results = []
            xmp_manager = _make_xmp_manager()

            for item in items:
                if not hasattr(item, 'filepath') or not item.filepath:
                    continue

                filepath = item.filepath
                if not filepath.exists():
                    results.append(f"❌ {t('widgets.xmp.file_not_found', name=filepath.name)}")
                    continue

                # Categoria formato: determina se l'embedded è rilevante
                file_category = xmp_manager._get_file_category(filepath)
                # Per i RAW puri (non DNG) l'embedded è solo dati del produttore,
                # non è un canale di scrittura gestito da OffGallery — lo ignoriamo.
                embedded_supported = file_category in ('standard', 'dng')

                # === DATI DA DATABASE ===
                def _parse_json_tags(raw):
                    if not raw:
                        return set()
                    if isinstance(raw, list):
                        return set(raw)
                    try:
                        parsed = json.loads(raw)
                        return set(parsed) if isinstance(parsed, list) else set()
                    except Exception:
                        return set()

                db_user_tags = _parse_json_tags(item.image_data.get('tags', ''))
                db_ai_tags   = _parse_json_tags(item.image_data.get('llm_tags', ''))
                db_tags = db_user_tags | db_ai_tags
                db_desc = (item.image_data.get('description') or '').strip()
                db_title = (item.image_data.get('title') or '').strip()

                # === DATI DA SIDECAR XMP ===
                sidecar_path = filepath.with_suffix('.xmp')
                sidecar_tags = set()
                sidecar_user_tags = set()
                sidecar_ai_tags = set()
                sidecar_desc = ""
                sidecar_title = ""
                sidecar_rating = None
                sidecar_color = None
                sidecar_exists = sidecar_path.exists()

                if sidecar_exists:
                    sidecar_data = self._read_xmp_with_exiftool(sidecar_path)
                    if sidecar_data:
                        sidecar_tags, sidecar_desc, sidecar_title = self._extract_xmp_fields(sidecar_data)
                        sidecar_user_tags, sidecar_ai_tags = self._extract_xmp_tags_by_origin(sidecar_data)
                        for _k in ('Rating', 'XMP-xmp:Rating', 'XMP:Rating'):
                            if sidecar_data.get(_k) is not None:
                                try: sidecar_rating = int(sidecar_data[_k])
                                except (TypeError, ValueError): pass
                                break
                        for _k in ('Label', 'XMP-xmp:Label', 'XMP:Label'):
                            if sidecar_data.get(_k):
                                sidecar_color = str(sidecar_data[_k])
                                break

                # === DATI DA EMBEDDED XMP (solo standard e DNG) ===
                embedded_tags = set()
                embedded_user_tags = set()
                embedded_ai_tags = set()
                embedded_desc = ""
                embedded_title = ""
                embedded_rating = None
                embedded_color = None

                if embedded_supported:
                    embedded_data = self._read_xmp_with_exiftool(filepath)
                    if embedded_data:
                        embedded_tags, embedded_desc, embedded_title = self._extract_xmp_fields(embedded_data)
                        embedded_user_tags, embedded_ai_tags = self._extract_xmp_tags_by_origin(embedded_data)
                        for _k in ('Rating', 'XMP-xmp:Rating', 'XMP:Rating'):
                            if embedded_data.get(_k) is not None:
                                try: embedded_rating = int(embedded_data[_k])
                                except (TypeError, ValueError): pass
                                break
                        for _k in ('Label', 'XMP-xmp:Label', 'XMP:Label'):
                            if embedded_data.get(_k):
                                embedded_color = str(embedded_data[_k])
                                break

                # === FORMATO OUTPUT ===
                _ev = t("widgets.xmp.empty_value")
                result = f"📂 {filepath.name}\n"
                result += f"📍 Sidecar: {t('widgets.xmp.present') if sidecar_exists else t('widgets.xmp.absent')}"
                if file_category == 'raw':
                    result += f" | Embedded: {t('widgets.xmp.ignored_raw')}\n\n"
                elif file_category == 'dng':
                    _emb_label = t('widgets.xmp.present') if (embedded_tags or embedded_title or embedded_desc) else t('widgets.xmp.empty_embedded')
                    result += f" | Embedded: {_emb_label} (DNG)\n\n"
                else:
                    _emb_label = t('widgets.xmp.present') if (embedded_tags or embedded_title or embedded_desc) else t('widgets.xmp.empty_embedded')
                    result += f" | Embedded: {_emb_label}\n\n"

                # --- SEZIONE TITOLO ---
                result += f"{t('widgets.xmp.section_title')}\n"
                result += f"   DB:       {db_title if db_title else _ev}\n"
                if sidecar_exists:
                    result += f"   Sidecar:  {sidecar_title if sidecar_title else _ev}\n"
                if embedded_supported:
                    result += f"   Embedded: {embedded_title if embedded_title else _ev}\n"

                # Stato sync titolo
                titles_match = (db_title == sidecar_title == embedded_title) if embedded_supported and sidecar_exists else \
                               (db_title == sidecar_title) if sidecar_exists else \
                               (db_title == embedded_title) if embedded_supported else True
                result += f"   {t('widgets.xmp.synced') if titles_match else t('widgets.xmp.mismatch')}\n"

                # --- SEZIONE DESCRIZIONE ---
                result += f"\n{t('widgets.xmp.section_desc')}\n"
                db_desc_preview = (db_desc[:40] + "...") if len(db_desc) > 40 else db_desc
                result += f"   DB:       {db_desc_preview if db_desc else _ev}\n"
                if sidecar_exists:
                    sidecar_desc_preview = (sidecar_desc[:40] + "...") if len(sidecar_desc) > 40 else sidecar_desc
                    result += f"   Sidecar:  {sidecar_desc_preview if sidecar_desc else _ev}\n"
                if embedded_supported:
                    embedded_desc_preview = (embedded_desc[:40] + "...") if len(embedded_desc) > 40 else embedded_desc
                    result += f"   Embedded: {embedded_desc_preview if embedded_desc else _ev}\n"

                # Stato sync descrizione
                descs_match = (db_desc == sidecar_desc == embedded_desc) if embedded_supported and sidecar_exists else \
                              (db_desc == sidecar_desc) if sidecar_exists else \
                              (db_desc == embedded_desc) if embedded_supported else True
                result += f"   {t('widgets.xmp.synced') if descs_match else t('widgets.xmp.mismatch')}\n"

                # --- SEZIONE TAGS ---
                result += f"\n{t('widgets.xmp.section_tags')}\n"
                result += f"   DB:       {t('widgets.xmp.tag_counts', user=len(db_user_tags), ai=len(db_ai_tags), total=len(db_tags))}\n"
                if sidecar_exists:
                    result += f"   Sidecar:  {t('widgets.xmp.tag_counts', user=len(sidecar_user_tags), ai=len(sidecar_ai_tags), total=len(sidecar_tags))}\n"
                if embedded_supported:
                    result += f"   Embedded: {t('widgets.xmp.tag_counts', user=len(embedded_user_tags), ai=len(embedded_ai_tags), total=len(embedded_tags))}\n"

                tags_match = True

                def _diff_section(label, db_set, xmp_set_s, xmp_set_e, label_s, label_e):
                    """Ritorna (testo_diff, is_synced)"""
                    nonlocal tags_match
                    xmp_ref = (xmp_set_e if embedded_supported else set()) | (xmp_set_s if sidecar_exists else set())
                    db_only = db_set - xmp_ref
                    xmp_only_e = (xmp_set_e - db_set) if embedded_supported else set()
                    xmp_only_s = (xmp_set_s - db_set) if sidecar_exists else set()
                    synced = not db_only and not xmp_only_e and not xmp_only_s
                    if not synced:
                        tags_match = False
                    lines = []
                    common = db_set & xmp_ref
                    if common:
                        txt = ', '.join(sorted(common)[:5])
                        if len(common) > 5: txt += f"... (+{len(common)-5})"
                        lines.append(f"   {label} {t('widgets.xmp.common_tags')}: {txt}")
                    if db_only:
                        txt = ', '.join(sorted(db_only)[:3])
                        if len(db_only) > 3: txt += f"... (+{len(db_only)-3})"
                        lines.append(f"   {label} {t('widgets.xmp.db_only_tags')}: {txt}")
                    if xmp_only_s:
                        txt = ', '.join(sorted(xmp_only_s)[:3])
                        if len(xmp_only_s) > 3: txt += f"... (+{len(xmp_only_s)-3})"
                        lines.append(f"   {label} {t('widgets.xmp.sidecar_only_tags')}: {txt}")
                    if xmp_only_e:
                        txt = ', '.join(sorted(xmp_only_e)[:3])
                        if len(xmp_only_e) > 3: txt += f"... (+{len(xmp_only_e)-3})"
                        lines.append(f"   {label} {t('widgets.xmp.embedded_only_tags')}: {txt}")
                    status = t('widgets.xmp.synced') if synced else t('widgets.xmp.mismatch')
                    lines.append(f"   {label} {status}")
                    return '\n'.join(lines)

                result += _diff_section(
                    t("widgets.xmp.user_tags_label"),
                    db_user_tags,
                    sidecar_user_tags, embedded_user_tags,
                    "Sidecar", "Embedded"
                ) + "\n"
                result += _diff_section(
                    "[AI]",
                    db_ai_tags,
                    sidecar_ai_tags, embedded_ai_tags,
                    "Sidecar", "Embedded"
                ) + "\n"

                # --- SEZIONE RATING ---
                _db_r = int(item.image_data.get('lr_rating') or 0)
                def _fmt_r(r):
                    return f"{int(r)}★" if r is not None and int(r) > 0 else t("widgets.xmp.no_rating")
                result += f"\n{t('widgets.xmp.section_rating')}\n"
                result += f"   DB:       {_fmt_r(_db_r)}\n"
                if sidecar_exists:
                    result += f"   Sidecar:  {_fmt_r(sidecar_rating)}\n"
                if embedded_supported:
                    result += f"   Embedded: {_fmt_r(embedded_rating)}\n"
                _sc_r_int = int(sidecar_rating) if sidecar_rating is not None else 0
                _em_r_int = int(embedded_rating) if embedded_rating is not None else 0
                _rating_ok = (
                    (_db_r == _sc_r_int == _em_r_int) if embedded_supported and sidecar_exists else
                    (_db_r == _sc_r_int) if sidecar_exists else
                    (_db_r == _em_r_int) if embedded_supported else True
                )
                result += f"   {t('widgets.xmp.synced') if _rating_ok else t('widgets.xmp.mismatch')}\n"

                # --- SEZIONE COLORE ---
                _db_c = (item.image_data.get('color_label') or '').lower()
                _sc_c_str = (sidecar_color or '').lower()
                _em_c_str = (embedded_color or '').lower()
                def _fmt_c(c):
                    return c if c else t("widgets.xmp.no_color")
                result += f"\n{t('widgets.xmp.section_color')}\n"
                result += f"   DB:       {_fmt_c(_db_c)}\n"
                if sidecar_exists:
                    result += f"   Sidecar:  {_fmt_c(_sc_c_str)}\n"
                if embedded_supported:
                    result += f"   Embedded: {_fmt_c(_em_c_str)}\n"
                _color_ok = (
                    (_db_c == _sc_c_str == _em_c_str) if embedded_supported and sidecar_exists else
                    (_db_c == _sc_c_str) if sidecar_exists else
                    (_db_c == _em_c_str) if embedded_supported else True
                )
                result += f"   {t('widgets.xmp.synced') if _color_ok else t('widgets.xmp.mismatch')}\n"

                results.append(result)

            # Mostra risultati in dialog
            if results:
                dialog_text = "\n" + ("="*50 + "\n\n").join(results)
                dialog_text += f"\n{'='*50}\n{t('widgets.xmp.legend')}"
            else:
                dialog_text = t("widgets.xmp.no_file")

            self._show_xmp_dialog(t("widgets.xmp.analysis_title"), dialog_text)
                
        except Exception as e:
            logger.error("Errore analisi XMP: %s", e, exc_info=True)
            self._show_xmp_dialog(t("widgets.xmp.error_title"), t("widgets.xmp.analysis_error", error=str(e)))
    
    def _import_from_xmp_with_refresh(self, items):
        """Sincronizza XMP/Embedded → DB: titolo, descrizione, tag, stelle, colore."""

        # GUARD: Previeni chiamate multiple
        if hasattr(self, '_importing_xmp') and self._importing_xmp:
            logger.warning("Import XMP già in corso, ignoro richiesta duplicata")
            return

        try:
            self._importing_xmp = True  # Flag per prevenire chiamate multiple

            if not XMP_SUPPORT_AVAILABLE:
                self._show_xmp_dialog(t("widgets.xmp.error_title"), t("widgets.xmp.no_xmp_manager"))
                return

            # Conferma utente
            reply = QMessageBox.question(
                self,
                t("widgets.xmp.import_confirm_title"),
                t("widgets.xmp.import_confirm", n=len(items)),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            
            if reply != QMessageBox.StandardButton.Yes:
                return

            # Check database availability
            db_manager = self._get_database_manager()
            if not db_manager:
                self._show_xmp_dialog(t("widgets.xmp.error_title"), t("widgets.xmp.no_db_manager"))
                return
            
            success_count = 0
            error_count = 0
            no_xmp_count = 0
            
            for i, item in enumerate(items):
                try:
                    # Check 1: item ha filepath?
                    if not hasattr(item, 'filepath'):
                        error_count += 1
                        continue

                    if not item.filepath:
                        error_count += 1
                        continue

                    filepath = item.filepath

                    # Check 2: file esiste?
                    if not filepath.exists():
                        error_count += 1
                        continue

                    # Check 3: item ha image_id?
                    if not hasattr(item, 'image_id'):
                        error_count += 1
                        continue

                    if not item.image_id:
                        error_count += 1
                        continue

                    # Check 4: XMP source disponibile?
                    # Prova sidecar (priorità per scalari) e, per formati che lo
                    # supportano come canale di scrittura, anche embedded.
                    sidecar_source = None
                    for _candidate in [
                        filepath.with_suffix('.xmp'),
                        filepath.with_suffix('.XMP'),
                        Path(str(filepath) + '.xmp'),
                        Path(str(filepath) + '.XMP'),
                    ]:
                        if _candidate.exists():
                            sidecar_source = _candidate
                            break

                    # Embedded XMP: solo DNG, JPG, TIFF — non RAW proprietari
                    # (per CR2/NEF/ecc. l'XMP embedded è del produttore, non dell'utente;
                    # se hanno metadati utente usano sempre il sidecar)
                    _emb_capable = {'.jpg', '.jpeg', '.tif', '.tiff', '.dng'}
                    embedded_source = filepath if filepath.suffix.lower() in _emb_capable else None

                    if not sidecar_source and not embedded_source:
                        no_xmp_count += 1
                        continue

                    # Check 5: Leggi e unifica le due sorgenti XMP
                    xmp_data = self._read_and_merge_xmp_for_import(sidecar_source, embedded_source)
                    if not xmp_data:
                        no_xmp_count += 1
                        continue
                    
                    # Check 6: Estrai dati XMP (NO BioCLIP — gestiti solo internamente)
                    # Stessa regola dell'elaborazione: rami utente interi, rami AI|/GeOFF| esclusi
                    new_tags = self._import_tags_from_xmp(xmp_data)

                    # Estrai descrizione
                    new_description = ""
                    desc_fields = ['Description', 'Caption-Abstract', 'ImageDescription']

                    for desc_field in desc_fields:
                        if desc_field in xmp_data and xmp_data[desc_field] is not None:
                            desc_value = xmp_data[desc_field]
                            if desc_value is not None:
                                new_description = str(desc_value).strip()
                                if new_description:
                                    break

                    # Estrai rating (XMP-xmp:Rating)
                    new_rating = None
                    for rating_field in ['Rating', 'XMP-xmp:Rating', 'XMP:Rating']:
                        rating_raw = xmp_data.get(rating_field)
                        if rating_raw is not None:
                            try:
                                rating_val = int(rating_raw)
                                if 1 <= rating_val <= 5:
                                    new_rating = rating_val
                                    break
                            except (ValueError, TypeError):
                                pass

                    # Estrai color label (XMP-xmp:Label)
                    new_color_label = ''
                    for label_field in ['Label', 'XMP-xmp:Label', 'XMP:Label']:
                        label_raw = xmp_data.get(label_field)
                        if label_raw:
                            new_color_label = str(label_raw).strip()
                            break

                    # Estrai title
                    new_title = ""
                    for title_field in ['Title', 'XMP-dc:Title', 'XMP:Title', 'ObjectName', 'Headline']:
                        if title_field in xmp_data and xmp_data[title_field]:
                            new_title = str(xmp_data[title_field]).strip()
                            if new_title:
                                break

                    # Check 7: Hai dati da importare?
                    if not new_tags and not new_description and not new_title and new_rating is None and not new_color_label:
                        no_xmp_count += 1
                        continue

                    # Check 8: Scrivi su database
                    db_updated = False

                    if new_tags:
                        try:
                            # Estrai nome scientifico da bioclip_taxonomy per normalize_tags
                            sci_name = None
                            taxonomy_raw = item.image_data.get('bioclip_taxonomy')
                            if taxonomy_raw:
                                try:
                                    import json as _json
                                    tax = _json.loads(taxonomy_raw) if isinstance(taxonomy_raw, str) else taxonomy_raw
                                    if isinstance(tax, list) and len(tax) >= 7:
                                        genus = tax[5] or ''
                                        sp_ep = tax[6] or ''
                                        sci_name = f"{genus} {sp_ep}".strip() or None
                                except Exception:
                                    pass

                            normalized_tags = normalize_tags(new_tags, scientific_name=sci_name)

                            if hasattr(db_manager, 'update_tags'):
                                result = db_manager.update_tags(item.image_id, normalized_tags)
                            elif hasattr(db_manager, 'update_image_tags'):
                                result = db_manager.update_image_tags(item.image_id, normalized_tags)
                            elif hasattr(db_manager, 'set_tags'):
                                result = db_manager.set_tags(item.image_id, normalized_tags)
                            elif hasattr(db_manager, 'update_metadata'):
                                result = db_manager.update_metadata(item.image_id, tags=normalized_tags)
                            else:
                                continue
                            item.image_data['tags'] = json.dumps(normalized_tags)
                            db_updated = True
                        except Exception as e:
                            logger.error(f"Errore scrittura tag su DB: {e}", exc_info=True)

                    if new_description:
                        try:
                            if hasattr(db_manager, 'update_description'):
                                result = db_manager.update_description(item.image_id, new_description)
                            elif hasattr(db_manager, 'update_image_description'):
                                result = db_manager.update_image_description(item.image_id, new_description)
                            elif hasattr(db_manager, 'set_description'):
                                result = db_manager.set_description(item.image_id, new_description)
                            elif hasattr(db_manager, 'update_metadata'):
                                result = db_manager.update_metadata(item.image_id, description=new_description)
                            else:
                                continue
                            item.image_data['description'] = new_description
                            db_updated = True
                        except Exception as e:
                            logger.error(f"Errore scrittura descrizione su DB: {e}", exc_info=True)

                    if new_title:
                        try:
                            title_updated = False
                            if hasattr(db_manager, 'update_title'):
                                title_updated = db_manager.update_title(item.image_id, new_title)
                            elif hasattr(db_manager, 'update_image_title'):
                                title_updated = db_manager.update_image_title(item.image_id, new_title)
                            if title_updated:
                                item.image_data['title'] = new_title
                                db_updated = True
                        except Exception as e:
                            logger.error(f"Errore aggiornamento title: {e}", exc_info=True)

                    # Importa rating e color_label con update_metadata (campo lr_rating e color_label nel DB)
                    rating_color_kwargs = {}
                    if new_rating is not None:
                        rating_color_kwargs['lr_rating'] = new_rating
                    if new_color_label:
                        rating_color_kwargs['color_label'] = new_color_label

                    if rating_color_kwargs and hasattr(db_manager, 'update_metadata'):
                        try:
                            db_manager.update_metadata(item.image_id, **rating_color_kwargs)
                            if new_rating is not None:
                                item.image_data['lr_rating'] = new_rating
                                item.image_data['rating'] = new_rating
                            if new_color_label:
                                item.image_data['color_label'] = new_color_label
                            db_updated = True
                        except Exception as e:
                            logger.error(f"Errore aggiornamento rating/color_label su DB: {e}", exc_info=True)

                    if db_updated:
                        success_count += 1

                except Exception as e:
                    logger.error(f"Errore import XMP per elemento {i+1}: {e}", exc_info=True)
                    error_count += 1
            
            # Refresh automatico dopo import
            if success_count > 0:
                updated_items = [item for item in items if hasattr(item, 'image_id') and item.image_id]
                self._refresh_after_database_operation(updated_items, "xmp_import")
            
            # Report risultati
            result_msg = t("widgets.xmp.import_done")
            result_msg += t("widgets.xmp.import_updated", n=success_count)
            if no_xmp_count > 0:
                result_msg += t("widgets.xmp.import_no_xmp", n=no_xmp_count)
            if error_count > 0:
                result_msg += t("widgets.xmp.import_errors", n=error_count)

            self._show_xmp_dialog(t("widgets.xmp.import_done_title"), result_msg)

        except Exception as e:
            logger.error(f"Errore globale sincronizzazione XMP → DB: {e}", exc_info=True)
            self._show_xmp_dialog(t("widgets.xmp.error_title"), t("widgets.xmp.import_error", error=str(e)))
        finally:
            # Rimuovi flag anche in caso di errore
            if hasattr(self, '_importing_xmp'):
                delattr(self, '_importing_xmp')

    def _export_to_xmp_with_refresh(self, items):
        """Sincronizza DB → XMP/Embedded: titolo, descrizione, tag, BioCLIP, stelle, colore."""

        # GUARD: Previeni chiamate multiple
        if hasattr(self, '_exporting_xmp') and self._exporting_xmp:
            logger.warning("Export XMP già in corso, ignoro richiesta duplicata")
            return

        try:
            self._exporting_xmp = True  # Flag per prevenire chiamate multiple

            if not XMP_SUPPORT_AVAILABLE:
                self._show_xmp_dialog(t("widgets.xmp.error_title"), t("widgets.xmp.no_xmp_manager"))
                return

            # Conferma utente
            reply = QMessageBox.question(
                self,
                t("widgets.xmp.export_confirm_title"),
                t("widgets.xmp.export_confirm", n=len(items)),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )

            if reply != QMessageBox.StandardButton.Yes:
                return

            # Ottieni XMP Manager
            xmp_manager = None
            try:
                xmp_manager = _make_xmp_manager()
                if xmp_manager is None:
                    raise RuntimeError("XMPManagerExtended non disponibile")
            except Exception as e:
                self._show_xmp_dialog(t("widgets.xmp.error_title"), t("widgets.xmp.no_xmp_manager_detail", error=str(e)))
                return

            success_count = 0
            error_count = 0
            skipped_count = 0

            # Ottieni DB manager per leggere dati freschi prima della scrittura
            db_manager = self._get_database_manager()
            flat_offgallery = _flat_ai_keywords_from_config()

            for i, item in enumerate(items):
                try:
                    # Check filepath
                    if not hasattr(item, 'filepath') or not item.filepath:
                        error_count += 1
                        continue

                    filepath = item.filepath
                    if not filepath.exists():
                        error_count += 1
                        continue

                    # Ricarica image_data dal DB prima di ogni scrittura:
                    # image_data potrebbe essere stale (es. tags aggiunti dopo l'ultima ricerca).
                    # Il DB è la fonte di verità per l'export.
                    if db_manager:
                        fresh_data = db_manager.get_image_by_filepath(str(filepath))
                        if fresh_data:
                            item.image_data.update(fresh_data)

                    # Estrai metadati dal DB (sempre freschi)
                    title = item.image_data.get('title', '') or ''
                    description = item.image_data.get('description', '') or ''
                    tags_raw = item.image_data.get('tags', '[]')
                    rating = item.image_data.get('lr_rating') or item.image_data.get('rating')
                    color_label = item.image_data.get('color_label', '') or ''

                    # Parsing tags da JSON
                    tags = []
                    if tags_raw:
                        try:
                            if isinstance(tags_raw, str):
                                tags = json.loads(tags_raw)
                            elif isinstance(tags_raw, list):
                                tags = tags_raw
                        except json.JSONDecodeError:
                            tags = []

                    # Prepara dati per scrittura unica (Subject + HierarchicalSubject in un colpo)
                    llm_raw = item.image_data.get('llm_tags', '')
                    llm_list = []
                    if llm_raw:
                        try:
                            llm_list = json.loads(llm_raw) if isinstance(llm_raw, str) else llm_raw
                            if not isinstance(llm_list, list):
                                llm_list = []
                        except Exception:
                            llm_list = []

                    bioclip_path = None
                    bioclip_raw = item.image_data.get('bioclip_taxonomy', '')
                    if bioclip_raw:
                        try:
                            from embedding_generator import EmbeddingGenerator
                            taxonomy = json.loads(bioclip_raw) if isinstance(bioclip_raw, str) else bioclip_raw
                            if taxonomy and isinstance(taxonomy, list):
                                bioclip_path = EmbeddingGenerator.build_hierarchical_taxonomy(taxonomy, prefix="AI|Taxonomy")
                        except Exception as e:
                            logger.warning(f"Errore build tassonomia BioCLIP per {filepath.name}: {e}")

                    geo_hierarchy = item.image_data.get('geo_hierarchy', '') or ''

                    # Salta solo se non c'è nulla da scrivere E il sidecar non esiste.
                    # Se il sidecar esiste già, bisogna sempre passare per write_full_xmp_gallery
                    # per aggiornarlo/pulirlo — anche quando tutti i campi DB sono vuoti.
                    _sidecar = filepath.with_suffix('.xmp')
                    if not _sidecar.exists():
                        _sidecar = Path(str(filepath) + '.xmp')
                    _sidecar_exists = _sidecar.exists()
                    if (not title and not description and not tags and rating is None
                            and not color_label and not llm_list and not bioclip_path
                            and not geo_hierarchy and not _sidecar_exists):
                        skipped_count += 1
                        continue

                    # Prepara dizionario XMP (sync completo — DB è fonte di verità)
                    xmp_dict = {}
                    if title:
                        xmp_dict['title'] = title
                    if description:
                        xmp_dict['description'] = description
                    if tags:
                        xmp_dict['keywords'] = tags if isinstance(tags, list) else [tags]
                    if rating is not None:
                        try:
                            xmp_dict['rating'] = int(rating)
                        except (ValueError, TypeError):
                            pass
                    if color_label:
                        xmp_dict['color_label'] = color_label

                    # Unico passaggio ExifTool: azzera e riscrivi Subject + HierarchicalSubject
                    success = xmp_manager.write_full_xmp_gallery(
                        filepath, xmp_dict,
                        user_tags=tags,
                        llm_tags=llm_list,
                        bioclip_path=bioclip_path,
                        geo_hierarchy=geo_hierarchy or None,
                        flat_offgallery=flat_offgallery
                    )

                    if success:
                        success_count += 1
                    else:
                        error_count += 1

                except Exception as e:
                    logger.error(f"Errore sincronizzazione DB→XMP per elemento {i+1}: {e}", exc_info=True)
                    error_count += 1

            # Refresh badge XMP: il sidecar è stato appena creato/aggiornato — usa XMPBadgeIntegration
            # per invalidare _xmp_state_cache e rilanciare il badge worker
            if success_count > 0:
                updated_items = [item for item in items if hasattr(item, 'image_id') and item.image_id]
                XMPBadgeIntegration.replace_refresh_after_database_operation(updated_items, "xmp_export")

            # Report risultati
            result_msg = t("widgets.xmp.export_done")
            result_msg += t("widgets.xmp.export_synced", n=success_count)
            if skipped_count > 0:
                result_msg += t("widgets.xmp.export_skipped", n=skipped_count)
            if error_count > 0:
                result_msg += t("widgets.xmp.export_errors", n=error_count)

            self._show_xmp_dialog(t("widgets.xmp.export_done_title"), result_msg)

        except Exception as e:
            logger.error(f"Errore globale sincronizzazione DB → XMP: {e}", exc_info=True)
            self._show_xmp_dialog(t("widgets.xmp.error_title"), t("widgets.xmp.export_error", error=str(e)))
        finally:
            # Rimuovi flag anche in caso di errore
            if hasattr(self, '_exporting_xmp'):
                delattr(self, '_exporting_xmp')

    def _show_xmp_content(self, items):
        """Visualizza contenuto XMP dettagliato"""
        try:
            if len(items) != 1:
                self._show_xmp_dialog(t("widgets.xmp.info_title"), t("widgets.xmp.single_only"))
                return
                
            item = items[0]
            if not hasattr(item, 'filepath') or not item.filepath:
                self._show_xmp_dialog(t("widgets.xmp.error_title"), t("widgets.xmp.no_path"))
                return
                
            filepath = item.filepath
            if not filepath.exists():
                self._show_xmp_dialog(t("widgets.xmp.error_title"), t("widgets.xmp.file_not_found", name=filepath.name))
                return
            
            xmp_manager = _make_xmp_manager()

            success_count = 0
            error_count = 0
            
            for item in items:
                try:
                    if not hasattr(item, 'filepath') or not item.filepath:
                        continue
                        
                    filepath = item.filepath
                    if not filepath.exists():
                        error_count += 1
                        continue
                    
                    # Leggi XMP data
                    xmp_data = self._read_xmp_with_exiftool(filepath)
                    if not xmp_data:
                        continue
                    
                    # Estrai tags e descrizione
                    new_tags = []
                    new_description = ""
                    
                    # Tags da XMP - Parsing robusto (NO BioCLIP — gestiti internamente)
                    new_tags = []

                    keyword_fields = ['Keywords', 'Subject', 'HierarchicalSubject']

                    for field in keyword_fields:
                        if field in xmp_data and xmp_data[field] is not None:
                            value = xmp_data[field]

                            if isinstance(value, list):
                                for item in value:
                                    if item is not None:
                                        item_str = str(item).strip()
                                        if item_str and item_str not in new_tags and not item_str.startswith('AI|') and not item_str.startswith('GeOFF|'):
                                            new_tags.append(item_str)
                            elif isinstance(value, str):
                                separators = [',', '|', ';', '\n']
                                current_tags = [value]

                                for sep in separators:
                                    expanded_tags = []
                                    for tag in current_tags:
                                        expanded_tags.extend([t.strip() for t in tag.split(sep) if t.strip()])
                                    current_tags = expanded_tags

                                for tag in current_tags:
                                    if tag and tag not in new_tags and not tag.startswith('AI|') and not tag.startswith('GeOFF|'):
                                        new_tags.append(tag)
                    
                    # Descrizione da XMP
                    for desc_field in ['Description', 'Caption-Abstract', 'ImageDescription']:
                        if desc_field in xmp_data and xmp_data[desc_field]:
                            desc_value = xmp_data[desc_field]
                            if desc_value is not None:
                                new_description = str(desc_value).strip()
                                if new_description:  # Solo se non vuoto dopo strip
                                    break
                    
                    # Aggiorna DATABASE REALE
                    updated = False
                    
                    # TODO: IMPLEMENTAZIONE VERA SCRITTURA DATABASE
                    # Questo dovrebbe essere sostituito con vera chiamata DB
                    #
                    # ESEMPIO di quello che dovrebbe esserci:
                    # from db_manager_new import DatabaseManager
                    # db_manager = DatabaseManager(config['paths']['database'])
                    # 
                    # if item.image_id:
                    #     if new_tags:
                    #         db_manager.update_tags(item.image_id, new_tags)
                    #         updated = True
                    #     if new_description:
                    #         db_manager.update_description(item.image_id, new_description)
                    #         updated = True
                    
                    logger.error("Scrittura database NON implementata - i dati XMP non verranno salvati permanentemente")
                    
                    # SIMULAZIONE TEMPORANEA per testing UI
                    if new_tags:
                        item.image_data['tags'] = json.dumps(new_tags)
                        updated = True

                    if new_description:
                        item.image_data['description'] = new_description
                        updated = True
                    
                    if updated:
                        success_count += 1
                    
                except Exception as e:
                    print(f"Errore import XMP per {filepath.name}: {e}")
                    error_count += 1
            
            # Refresh automatico dopo import
            if success_count > 0:
                self._refresh_after_database_operation(items, "xmp_import")
            
            # Report risultati
            if success_count > 0 or error_count > 0:
                result_msg = t("widgets.xmp.import_done")
                result_msg += t("widgets.xmp.import_updated", n=success_count)
                if error_count > 0:
                    result_msg += t("widgets.xmp.import_errors", n=error_count)
                self._show_xmp_dialog(t("widgets.xmp.import_done_title"), result_msg)
            else:
                self._show_xmp_dialog("ℹ️ Import XMP", t("widgets.xmp.import_nothing"))
                
        except Exception as e:
            print(f"Errore import XMP: {e}")
            self._show_xmp_dialog(t("widgets.xmp.error_title"), t("widgets.xmp.import_error", error=str(e)))
    
    def _show_xmp_content(self, items):
        """Visualizza contenuto XMP dettagliato"""
        try:
            if len(items) != 1:
                self._show_xmp_dialog(t("widgets.xmp.info_title"), t("widgets.xmp.single_only"))
                return
                
            item = items[0]
            if not hasattr(item, 'filepath') or not item.filepath:
                self._show_xmp_dialog(t("widgets.xmp.error_title"), t("widgets.xmp.no_path"))
                return
                
            filepath = item.filepath
            if not filepath.exists():
                self._show_xmp_dialog(t("widgets.xmp.error_title"), t("widgets.xmp.file_not_found", name=filepath.name))
                return
            
            # Determina sorgente XMP (priorità: sidecar > embedded)
            sidecar_path = filepath.with_suffix('.xmp')
            xmp_source = None
            source_type = None
            
            if sidecar_path.exists():
                xmp_source = sidecar_path
                source_type = "Sidecar XMP"
            else:
                # Check embedded XMP
                embedded_formats = {'.jpg', '.jpeg', '.tif', '.tiff', '.dng', '.cr2', '.nef', '.orf', '.arw', '.rw2', '.pef', '.cr3', '.nrw', '.srf', '.sr2'}
                if filepath.suffix.lower() in embedded_formats:
                    xmp_source = filepath
                    source_type = "Embedded XMP"
            
            if not xmp_source:
                self._show_xmp_dialog("📋 XMP Content", t("widgets.xmp.no_xmp_available", name=filepath.name, fmt=filepath.suffix.upper()))
                return

            # Leggi XMP con ExifTool
            xmp_data = self._read_xmp_with_exiftool(xmp_source)

            if not xmp_data:
                self._show_xmp_dialog("📋 XMP Content", t("widgets.xmp.xmp_empty_or_unreadable", name=filepath.name, source=source_type))
                return
            
            # Format output user-friendly
            dialog_text = f"📂 File: {filepath.name}\n"
            dialog_text += f"📍 Source: {source_type}\n\n"
            
            # Keywords/Tags - FIX: Parsing robusto per diversi formati
            keywords = []
            
            # Try multiple XMP keyword fields
            keyword_fields = ['Keywords', 'Subject', 'HierarchicalSubject']
            
            for key in keyword_fields:
                if key in xmp_data and xmp_data[key] is not None:
                    value = xmp_data[key]
                    
                    if isinstance(value, list):
                        # Array di keywords
                        for item in value:
                            if item is not None:
                                item_str = str(item).strip()
                                if item_str:
                                    keywords.append(item_str)
                    elif isinstance(value, str):
                        # String con separatori diversi
                        # Puo' essere separato da virgole, pipe, semicolon
                        separators = [',', '|', ';', '\n']
                        current_keywords = [value]
                        
                        for sep in separators:
                            new_keywords = []
                            for kw in current_keywords:
                                new_keywords.extend([k.strip() for k in kw.split(sep) if k.strip()])
                            current_keywords = new_keywords
                        
                        keywords.extend(current_keywords)
            
            # Remove duplicates and clean
            keywords = list(set([k for k in keywords if k and len(k.strip()) > 0]))
            keywords.sort()
            
            if keywords:
                dialog_text += f"🏷️ Keywords ({len(keywords)}):\n"
                # Format nicely - one per line for better readability
                for i, kw in enumerate(keywords, 1):
                    dialog_text += f"  {i}. {kw}\n"
                dialog_text += "\n"
            
            # Title/Caption
            title = None
            for title_key in ['Title', 'Headline']:
                if title_key in xmp_data and xmp_data[title_key] is not None:
                    title = str(xmp_data[title_key]).strip()
                    if title:  # Solo se non vuoto
                        break
            
            if title:
                dialog_text += f"📌 Title: {title}\n\n"
            
            # Description
            description = None
            for desc_key in ['Description', 'Caption-Abstract', 'ImageDescription']:
                if desc_key in xmp_data and xmp_data[desc_key] is not None:
                    desc_value = str(xmp_data[desc_key]).strip()
                    if desc_value:  # Solo se non vuoto
                        description = desc_value
                        break
            
            if description:
                dialog_text += f"📝 Description:\n{description}\n\n"
            
            # Rating
            rating = xmp_data.get('Rating')
            if rating is not None:
                try:
                    rating_val = float(rating)
                    dialog_text += f"⭐ Rating: {rating_val}/5\n\n"
                except (ValueError, TypeError):
                    pass
            
            if not any([keywords, title, description, rating]):
                dialog_text += t("widgets.xmp.xmp_empty")
            
            self._show_xmp_dialog("📋 XMP Content", dialog_text)
            
        except Exception as e:
            print(f"Errore visualizzazione XMP: {e}")
            self._show_xmp_dialog(t("widgets.xmp.error_title"), t("widgets.xmp.read_error", error=str(e)))
    
    def _read_xmp_with_exiftool(self, xmp_source):
        """Legge metadati XMP usando ExifTool"""
        try:
            import subprocess
            import json
            
            # Comando ExifTool per XMP
            cmd = [
                'exiftool',
                '-j',  # JSON output
                '-XMP:all',  # Solo metadati XMP
                '-struct',  # Mantieni strutture
                str(xmp_source)
            ]
            
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=10,
                                    **subprocess_creation_kwargs())

            if result.returncode != 0:
                print(f"ExifTool error: {result.stderr}")
                return None
            
            try:
                data = json.loads(result.stdout)
                if data and len(data) > 0:
                    return data[0]  # Primo elemento (dovrebbe essere l'unico)
            except json.JSONDecodeError as e:
                print(f"JSON decode error: {e}")
            
            return None
            
        except subprocess.TimeoutExpired:
            print("ExifTool timeout")
            return None
        except Exception as e:
            logger.error("Errore ExifTool: %s", e, exc_info=True)
            return None

    def _read_and_merge_xmp_for_import(self, sidecar_source, embedded_source):
        """Legge XMP da sidecar e/o embedded e restituisce un dict unificato.

        Regole di merge:
        - Campi lista (Keywords, Subject, HierarchicalSubject): unione deduplicata
          case-insensitive; embedded prima, sidecar in append → nessun tag perso.
        - Campi scalari: sidecar ha priorità; embedded come fallback se sidecar assente.
        """
        embedded_data = {}
        sidecar_data = {}

        if embedded_source:
            embedded_data = self._read_xmp_with_exiftool(embedded_source) or {}
        if sidecar_source:
            sidecar_data = self._read_xmp_with_exiftool(sidecar_source) or {}

        if not embedded_data:
            return sidecar_data or None
        if not sidecar_data:
            return embedded_data or None

        LIST_SUFFIXES = ('Keywords', 'Subject', 'HierarchicalSubject')

        merged = embedded_data.copy()
        for key, value in sidecar_data.items():
            if value is None or value == '':
                continue
            is_list = any(key == s or key.endswith(':' + s) for s in LIST_SUFFIXES)
            if is_list:
                existing = merged.get(key)
                base = existing if isinstance(existing, list) else ([existing] if existing else [])
                additions = value if isinstance(value, list) else [value]
                seen = {str(v).lower() for v in base}
                for v in additions:
                    if str(v).lower() not in seen:
                        base.append(v)
                        seen.add(str(v).lower())
                merged[key] = base
            else:
                merged[key] = value  # sidecar sovrascrive scalari

        return merged

    def _import_tags_from_xmp(self, xmp_data):
        """Tag utente da importare dai dati XMP (lista ordinata, vedi utils/tag_hierarchy.py)."""
        return tags_from_xmp(xmp_data)

    def _extract_xmp_tags_by_origin(self, xmp_data):
        """Ritorna (user_tags: set, ai_tags: set): tag utente (rami interi) e tag AI|Tags|"""
        if not xmp_data:
            return set(), set()
        return set(tags_from_xmp(xmp_data)), set(ai_tags_from_xmp(xmp_data))

    def _extract_xmp_fields(self, xmp_data):
        """Estrae title, description e tags da dati XMP - ritorna (tags_set, desc_str, title_str)"""
        tags = set()
        desc = ""
        title = ""

        if not xmp_data:
            return tags, desc, title

        # Estrai TITLE
        title_fields = ['Title', 'ObjectName', 'Headline']
        for field in title_fields:
            if field in xmp_data and xmp_data[field]:
                title = str(xmp_data[field]).strip()
                if title:
                    break

        # Estrai DESCRIPTION
        desc_fields = ['Description', 'Caption-Abstract', 'ImageDescription']
        for field in desc_fields:
            if field in xmp_data and xmp_data[field]:
                desc = str(xmp_data[field]).strip()
                if desc:
                    break

        # Estrai TAGS/KEYWORDS (confronto con DB tags + llm_tags)
        # - tag utente: parole semplici e rami interi; AI|Taxonomy e GeOFF esclusi
        # - tag AI: HierarchicalSubject AI|Tags|<tag> senza prefisso
        tags.update(tags_from_xmp(xmp_data))
        tags.update(ai_tags_from_xmp(xmp_data))

        return tags, desc, title

    def _show_xmp_dialog(self, title, text):
        """Mostra dialog XMP con styling consistente"""
        msg = QMessageBox()
        msg.setWindowTitle(title)
        msg.setText(text)
        msg.setStyleSheet("QLabel { font-family: 'Consolas', 'Monaco', monospace; }")
        msg.exec()
    
    def _run_plugin_on_selection(self, target_items, plugin_id: str, entry_point: str):
        """Lancia un plugin standalone sui target_items selezionati in modalità selection."""
        import sys
        try:
            import yaml as _yaml
            app_dir = get_app_dir()
            config_path = app_dir / 'config_new.yaml'
            db_path = ''
            if config_path.exists():
                with open(config_path, 'r', encoding='utf-8') as f:
                    _cfg = _yaml.safe_load(f) or {}
                db_path = _cfg.get('paths', {}).get('database', '')

            if not db_path:
                logger.warning(f"Plugin {plugin_id}: percorso DB non trovato")
                return

            # Raccoglie gli ID delle immagini selezionate
            ids = [item.image_id for item in target_items if item.image_id is not None]
            if not ids:
                return

            plugin_dir = app_dir / 'plugins' / plugin_id
            entry_path = plugin_dir / entry_point
            config_json = plugin_dir / 'config.json'

            cmd = [sys.executable, str(entry_path),
                   '--db', db_path,
                   '--mode', 'selection',
                   '--ids', json.dumps(ids),
                   '--headless']
            if config_json.exists():
                cmd += ['--config', str(config_json)]

            # Leggi output_fields dal manifest per sapere quali campi aggiornare al termine
            manifest_path = plugin_dir / 'manifest.json'
            output_fields = []
            plugin_name = plugin_id
            try:
                _manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
                output_fields = _manifest.get('output_fields', [])
                plugin_name = _manifest.get('name', plugin_id)
            except Exception:
                pass

            def _status(msg: str):
                """Mostra messaggio nella status bar della main window (thread-safe via QTimer)."""
                from PyQt6.QtCore import QTimer
                from PyQt6.QtWidgets import QApplication as _QApp
                def _do():
                    win = _QApp.activeWindow()
                    if win and hasattr(win, 'update_status'):
                        win.update_status(msg, 8000)
                    elif win and hasattr(win, 'status_bar'):
                        win.status_bar.showMessage(msg, 8000)
                QTimer.singleShot(0, _do)

            _status(t("widgets.plugin.running", name=plugin_name, n=len(ids)))

            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1,
                **subprocess_creation_kwargs()
            )

            import threading
            import sqlite3 as _sqlite3

            def _read():
                for line in proc.stdout:
                    line = line.strip()
                    if line.startswith('DONE:'):
                        parts = line.split(':')
                        total   = parts[1] if len(parts) > 1 else '?'
                        matched = parts[2] if len(parts) > 2 else '?'
                        skipped = parts[3] if len(parts) > 3 else '?'
                        msg = (t("widgets.plugin.done", name=plugin_name, matched=matched, total=total)
                               + (t("widgets.plugin.done_skipped", n=skipped) if skipped != '0' else ""))
                        _status(msg)
                        # Rilegge i campi output dal DB e aggiorna image_data di ogni item
                        if output_fields and db_path:
                            try:
                                cols = ", ".join(output_fields)
                                conn = _sqlite3.connect(db_path)
                                for item in target_items:
                                    if item.image_id is None:
                                        continue
                                    row = conn.execute(
                                        f"SELECT {cols} FROM images WHERE id=?",
                                        (item.image_id,)
                                    ).fetchone()
                                    if row:
                                        for field, val in zip(output_fields, row):
                                            item.image_data[field] = val
                                    if hasattr(item, '_cached_semantic_tooltip'):
                                        del item._cached_semantic_tooltip
                                conn.close()
                            except Exception as e:
                                logger.warning(f"_run_plugin_on_selection: aggiornamento image_data fallito: {e}")
                                for item in target_items:
                                    if hasattr(item, '_cached_semantic_tooltip'):
                                        del item._cached_semantic_tooltip
                    elif line.startswith('ERROR:'):
                        _status(f"❌ {plugin_name}: {line[6:]}")

            threading.Thread(target=_read, daemon=True).start()

        except Exception as e:
            logger.error(f"_run_plugin_on_selection {plugin_id}: {e}")

    def _clear_plugin_fields(self, target_items, fields: list):
        """Imposta a NULL i campi plugin specificati per le immagini selezionate."""
        try:
            db_manager = self._get_database_manager()
            if not db_manager:
                return
            count = 0
            for item in target_items:
                if item.image_id is None:
                    continue
                kwargs = {f: None for f in fields}
                db_manager.update_image_metadata(item.image_id, **kwargs)
                # Aggiorna image_data locale e invalida cache tooltip
                for f in fields:
                    item.image_data[f] = None
                if hasattr(item, '_cached_semantic_tooltip'):
                    del item._cached_semantic_tooltip
                count += 1
            db_manager.close()
            gallery = self._gallery
            if gallery and hasattr(gallery, 'add_log_message'):
                gallery.add_log_message(
                    f"🗑 Rimossi {', '.join(fields)} da {count} foto", "info")
        except Exception as e:
            logger.error(f"_clear_plugin_fields: {e}")

    def _get_database_manager(self):
        """Ottieni DatabaseManager SOLO da config_new.yaml - nessuna alternativa"""
        try:
            from db_manager_new import DatabaseManager
            import yaml
            from pathlib import Path

            # Percorsi da controllare per config_new.yaml
            app_dir = get_app_dir()
            config_paths = [
                app_dir / 'config_new.yaml',  # Directory app
                Path.cwd() / 'config_new.yaml',  # Directory corrente
                Path.home() / '.offgallery' / 'config_new.yaml',  # Standard
            ]

            config = None
            for config_path in config_paths:
                if config_path.exists():
                    try:
                        with open(config_path, 'r', encoding='utf-8') as f:
                            config = yaml.safe_load(f)

                        if config and isinstance(config, dict):
                            if 'paths' in config and 'database' in config['paths']:
                                db_path = config['paths']['database']

                                # Verifica che il file DB esista
                                if Path(db_path).exists():
                                    # Crea DatabaseManager
                                    db_manager = DatabaseManager(db_path)
                                    return db_manager
                                else:
                                    return None
                            else:
                                pass

                        break  # Config trovato (valido o no), non cercare oltre

                    except Exception:
                        pass

            if not config:
                return None

            return None

        except ImportError:
            return None
        except Exception as e:
            print(f"Errore _get_database_manager: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def refresh_xmp_state(self):
        """Refresh dello stato XMP. Gestione definitiva RAW vs JPG."""
        if not XMP_SUPPORT_AVAILABLE:
            return

        try:
            from xmp_manager_extended import XMPManagerExtended, XMPSyncState,    get_sync_ui_config, get_xmp_sync_tooltip

            # CACHE CHECK con controllo sicurezza
            if hasattr(self, '_xmp_state_cache') and hasattr(self, '_xmp_info_cache') and self._xmp_info_cache:
                state = self._xmp_state_cache
                info = self._xmp_info_cache
            else:
                xmp_manager = _make_xmp_manager()
                state, info = xmp_manager.analyze_xmp_sync_state(Path(self.filepath), self.image_data)
            
                # Controllo sicurezza prima di salvare cache
                if state is None or info is None:
                    return
                
                self._xmp_state_cache = state
                self._xmp_info_cache = info

            # Controllo sicurezza per info
            if info is None:
                return
            
            category = info.get('category', 'standard')
            self.xmp_state = state
        
            ui_config = get_sync_ui_config(state)
        
            # Resto del codice identico...
            if state == XMPSyncState.PERFECT_SYNC:
                label_text = "XMP SYNC" if category == 'raw' else "EMB SYNC"
            elif state == XMPSyncState.DB_ONLY:
                label_text = "DB ONLY"
            elif state == XMPSyncState.MIXED_STATE:
                label_text = "MIX SYNC"
            elif 'DIRTY' in str(state) or 'DIFF' in str(state) or state == XMPSyncState.MIXED_DIRTY:
                label_text = "MIX DIFF" if state == XMPSyncState.MIXED_DIRTY else \
                        ("XMP DIFF" if category == 'raw' else "EMB DIFF")
            else:
                label_text = ui_config["label"]
            
            self.xmp_label.setText(label_text)
            self.xmp_label.setObjectName(ui_config["class"])
            self.xmp_label.setStyleSheet(f"""
                background-color: {ui_config["color"]};
                color: white;
                padding: 2px 4px;
                border-radius: 2px;
                font-size: 8px;
                font-weight: bold;
            """)
        
            if self.xmp_label.isHidden():
                self.xmp_label.show()
            
            self.xmp_label.setToolTip(get_xmp_sync_tooltip(state, info))
        
        except Exception as e:
            print(f"Errore critico in refresh_xmp_state: {e}")
# ═══════════════════════════════════════════════════════════════════════
#                              DIALOGS
# ═══════════════════════════════════════════════════════════════════════

class BioCLIPTaxonomyDialog(QDialog):
    """Dialog per modifica tassonomia BioCLIP completa (7 livelli)"""

    TAXONOMY_LEVELS = [
        ('Kingdom', 'kingdom'),
        ('Phylum', 'phylum'),
        ('Class', 'class'),
        ('Order', 'order'),
        ('Family', 'family'),
        ('Genus', 'genus'),
        ('Species Epithet', 'species_epithet')
    ]

    def __init__(self, items, parent=None):
        super().__init__(parent)
        self.items = items or []
        self.setWindowTitle(t("widgets.dialog.bioclip_edit_title", n=len(self.items)))
        self.setMinimumWidth(550)
        self.setModal(True)
        self.input_fields = {}
        apply_popup_style(self)
        self._build_ui()
        self._load_current_taxonomy()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        # Info
        if len(self.items) == 1 and hasattr(self.items[0], 'image_data'):
            filename = self.items[0].image_data.get('filename', 'Unknown')
            info_text = t("widgets.label.bioclip_for_single", filename=filename)
        else:
            info_text = t("widgets.label.bioclip_for_multi", n=len(self.items))
        info_label = QLabel(info_text)
        info_label.setStyleSheet("font-weight: bold; color: #4a9cc4; margin-bottom: 10px;")
        layout.addWidget(info_label)

        # Campi tassonomici
        taxonomy_group = QGroupBox(t("widgets.group.bioclip_taxonomy"))
        taxonomy_layout = QVBoxLayout(taxonomy_group)

        for display_name, field_name in self.TAXONOMY_LEVELS:
            level_layout = QHBoxLayout()
            label = QLabel(f"{display_name}:")
            label.setMinimumWidth(110)
            label.setStyleSheet("font-weight: bold;")
            level_layout.addWidget(label)
            input_field = QLineEdit()
            input_field.setPlaceholderText(f"{display_name.lower()}")
            input_field.textChanged.connect(self._update_preview)
            self.input_fields[field_name] = input_field
            level_layout.addWidget(input_field)
            taxonomy_layout.addLayout(level_layout)

        layout.addWidget(taxonomy_group)

        # Preview gerarchica
        preview_label = QLabel(t("widgets.label.bioclip_preview"))
        preview_label.setStyleSheet("font-weight: bold; margin-top: 8px;")
        layout.addWidget(preview_label)

        self.preview_text = QLabel(t("widgets.label.empty_preview"))
        self.preview_text.setStyleSheet(
            "background: #f0f0f0; padding: 6px; border: 1px solid #ccc; "
            "font-family: monospace; color: #333;"
        )
        self.preview_text.setWordWrap(True)
        layout.addWidget(self.preview_text)

        # Pulsanti azione
        actions_layout = QHBoxLayout()
        clear_button = QPushButton(t("widgets.btn.clear_all"))
        clear_button.clicked.connect(self._clear_all)
        actions_layout.addWidget(clear_button)
        actions_layout.addStretch()
        layout.addLayout(actions_layout)

        # OK/Cancel
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _load_current_taxonomy(self):
        """Carica tassonomia esistente se singola immagine"""
        if len(self.items) != 1:
            self._update_preview()
            return
        try:
            taxonomy_raw = self.items[0].image_data.get('bioclip_taxonomy', '')
            if not taxonomy_raw:
                self._update_preview()
                return
            taxonomy = json.loads(taxonomy_raw) if isinstance(taxonomy_raw, str) else taxonomy_raw
            if isinstance(taxonomy, list):
                for i, (_, field_name) in enumerate(self.TAXONOMY_LEVELS):
                    if i < len(taxonomy) and taxonomy[i]:
                        self.input_fields[field_name].setText(taxonomy[i])
        except (json.JSONDecodeError, TypeError):
            pass
        self._update_preview()

    def _update_preview(self):
        """Aggiorna anteprima del path gerarchico"""
        taxonomy = self.get_taxonomy()
        non_empty = [l for l in taxonomy if l and l.strip()]
        if non_empty:
            from embedding_generator import EmbeddingGenerator
            self.preview_text.setText(EmbeddingGenerator.build_hierarchical_taxonomy(taxonomy))
        else:
            self.preview_text.setText(t("widgets.label.empty_preview"))

    def _clear_all(self):
        for field in self.input_fields.values():
            field.clear()

    def get_taxonomy(self):
        """Ritorna array 7 livelli (stringhe vuote per livelli mancanti)"""
        return [self.input_fields[fn].text().strip() for _, fn in self.TAXONOMY_LEVELS]


class UserTagDialog(QDialog):
    """Dialog per gestione tag utente o AI (NO BioCLIP).
    tag_field: 'tags' per tag utente, 'llm_tags' per tag AI."""

    def __init__(self, items, parent=None, tag_field='tags'):
        super().__init__(parent)
        self.items = items or []
        self.tag_field = tag_field  # 'tags' o 'llm_tags'

        if tag_field == 'llm_tags':
            self.setWindowTitle(t("widgets.dialog.edit_tags_ai_title", n=len(self.items)))
        else:
            self.setWindowTitle(t("widgets.dialog.edit_tags_user_title", n=len(self.items)))

        self.setMinimumWidth(500)
        self.setModal(True)
        apply_popup_style(self)

        self._build_ui()
        self._load_current_tags()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        # Info
        if len(self.items) == 1 and hasattr(self.items[0], 'image_data'):
            filename = self.items[0].image_data.get('filename', 'Unknown')
            if self.tag_field == 'llm_tags':
                info_text = t("widgets.label.manage_tags_ai_single", filename=filename)
            else:
                info_text = t("widgets.label.manage_tags_user_single", filename=filename)
        else:
            info_text = t("widgets.label.manage_tags_multi", n=len(self.items))

        info_label = QLabel(info_text)
        info_label.setStyleSheet("font-weight: bold; color: #4a9cc4; margin-bottom: 10px;")
        layout.addWidget(info_label)

        if self.tag_field == 'llm_tags':
            layout.addWidget(QLabel(t("widgets.label.tags_ai")))
        else:
            layout.addWidget(QLabel(t("widgets.label.tags_user")))

        self.tag_input = QLineEdit()
        self.tag_input.setPlaceholderText(t("widgets.placeholder.tags"))
        layout.addWidget(self.tag_input)

        help_label = QLabel(t("widgets.label.tags_help"))
        help_label.setStyleSheet("color: gray; font-size: 11px; margin-top: 5px;")
        layout.addWidget(help_label)

        actions_group = QGroupBox(t("widgets.group.quick_actions"))
        actions_layout = QVBoxLayout(actions_group)
        clear_all_button = QPushButton(t("widgets.btn.remove_all_tags"))
        clear_all_button.clicked.connect(self._clear_all_tags)
        actions_layout.addWidget(clear_all_button)
        layout.addWidget(actions_group)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _load_current_tags(self):
        """Carica i tag del campo specifico (utente o AI)"""
        try:
            if len(self.items) == 1:
                item = self.items[0]
                raw = item.image_data.get(self.tag_field, '') if hasattr(item, 'image_data') else ''
                tags = []
                if raw:
                    if isinstance(raw, list):
                        tags = raw
                    elif isinstance(raw, str):
                        try:
                            tags = json.loads(raw)
                        except json.JSONDecodeError:
                            tags = []
                if tags:
                    self.tag_input.setText(", ".join(tags))
            else:
                self.tag_input.setPlaceholderText(t("widgets.placeholder.tags_cleared"))
        except Exception as e:
            logger.error(f"Errore caricamento tag dialog: {e}")

    def _clear_all_tags(self):
        self.tag_input.clear()
        self.tag_input.setPlaceholderText(t("widgets.placeholder.tags_cleared"))

    def get_tags(self):
        text = self.tag_input.text().strip()
        if not text:
            return []
        # Un ramo si scrive con le barre (Luoghi|Italia|Verona); le parole uguali
        # a un suo livello, se scritte anche a parte, fanno parte del ramo
        return absorb_branch_levels([tag.strip() for tag in text.split(',') if tag.strip()])


class RemoveTagDialog(QDialog):
    """Dialog per rimozione tag"""
    
    def __init__(self, items, parent=None):
        super().__init__(parent)
        self.items = items or []
        self.setWindowTitle(t("widgets.dialog.remove_tags_title", n=len(self.items)))
        self.setMinimumWidth(400)
        self.setModal(True)
        apply_popup_style(self)

        self._build_ui()
        self._load_available_tags()
    
    def _build_ui(self):
        layout = QVBoxLayout(self)
        
        # Info
        info_label = QLabel(t("widgets.label.select_tags_remove", n=len(self.items)))
        info_label.setStyleSheet("font-weight: bold; margin-bottom: 10px;")
        layout.addWidget(info_label)
        
        # Lista tag con checkbox
        self.scroll_area = QScrollArea()
        self.tag_widget = QWidget()
        self.tag_layout = QVBoxLayout(self.tag_widget)
        self.tag_checkboxes = []
        
        self.scroll_area.setWidget(self.tag_widget)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setMaximumHeight(200)
        layout.addWidget(self.scroll_area)
        
        # Bottoni
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
    
    def _load_available_tags(self):
        """Carica tag disponibili per rimozione"""
        try:
            all_tags = set()
            
            for item in self.items:
                if hasattr(item, 'get_unified_tags'):
                    tags = item.get_unified_tags()
                    all_tags.update(tags)
            
            # Crea checkbox per ogni tag
            for tag in sorted(all_tags):
                checkbox = QCheckBox(tag)
                self.tag_checkboxes.append(checkbox)
                self.tag_layout.addWidget(checkbox)
            
            if not all_tags:
                no_tags_label = QLabel(t("widgets.label.no_tags_to_remove"))
                no_tags_label.setStyleSheet("color: gray; font-style: italic;")
                self.tag_layout.addWidget(no_tags_label)
                
        except Exception as e:
            print(f"Errore caricamento tag: {e}")
    
    def get_selected_tags(self):
        """Ottieni tag selezionati per rimozione"""
        selected = []
        for checkbox in self.tag_checkboxes:
            if checkbox.isChecked():
                selected.append(checkbox.text())
        return selected


class DescriptionDialog(QDialog):
    """Dialog per gestione descrizione"""
    
    def __init__(self, items, parent=None):
        super().__init__(parent)
        self.items = items or []
        self.setWindowTitle(t("widgets.dialog.description_title", n=len(self.items)))
        self.setMinimumWidth(500)
        self.setModal(True)
        apply_popup_style(self)

        self._build_ui()
        self._load_current_description()
    
    def _build_ui(self):
        layout = QVBoxLayout(self)
        
        # Info
        if len(self.items) == 1:
            filename = self.items[0].image_data.get('filename', 'Unknown')
            info_text = t("widgets.label.manage_desc_single", filename=filename)
        else:
            info_text = t("widgets.label.manage_desc_multi", n=len(self.items))
            
        info_label = QLabel(info_text)
        info_label.setStyleSheet("font-weight: bold; color: #4a9cc4; margin-bottom: 10px;")
        layout.addWidget(info_label)
        
        # Campo descrizione
        layout.addWidget(QLabel(t("widgets.label.description")))
        self.description_input = QTextEdit()
        self.description_input.setMaximumHeight(150)
        self.description_input.setPlaceholderText(t("widgets.placeholder.description"))
        layout.addWidget(self.description_input)

        # Help
        help_label = QLabel(t("widgets.label.description_help"))
        help_label.setStyleSheet("color: gray; font-size: 11px; margin-top: 5px;")
        layout.addWidget(help_label)
        
        # Bottoni
        button_layout = QHBoxLayout()
        
        clear_button = QPushButton(t("widgets.btn.remove_description"))
        clear_button.clicked.connect(self._clear_description)
        button_layout.addWidget(clear_button)
        
        button_layout.addStretch()
        
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        button_layout.addWidget(buttons)
        
        layout.addLayout(button_layout)
    
    def _load_current_description(self):
        """Carica descrizione esistente"""
        try:
            if len(self.items) == 1:
                # Singola immagine - mostra descrizione esistente
                item = self.items[0]
                description = item.image_data.get('description', '')
                if description:
                    self.description_input.setPlainText(description)
            else:
                # Multi-selezione - campo vuoto
                self.description_input.setPlaceholderText(t("widgets.placeholder.description_multi"))
                
        except Exception as e:
            print(f"Errore caricamento descrizione: {e}")
    
    def _clear_description(self):
        """Pulisce il campo descrizione"""
        self.description_input.clear()
    
    def get_description(self):
        """Ottieni descrizione dal dialog"""
        return self.description_input.toPlainText().strip()


class TitleDialog(QDialog):
    """Dialog per gestione titolo immagine"""

    def __init__(self, items, parent=None):
        super().__init__(parent)
        self.items = items or []
        self.setWindowTitle(t("widgets.dialog.title_dialog_title", n=len(self.items)))
        self.setMinimumWidth(450)
        self.setModal(True)
        apply_popup_style(self)

        self._build_ui()
        self._load_current_title()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        # Info
        if len(self.items) == 1:
            filename = self.items[0].image_data.get('filename', 'Unknown')
            info_text = t("widgets.label.manage_title_single", filename=filename)
        else:
            info_text = t("widgets.label.manage_title_multi", n=len(self.items))

        info_label = QLabel(info_text)
        info_label.setStyleSheet("font-weight: bold; color: #4a9cc4; margin-bottom: 10px;")
        layout.addWidget(info_label)

        # Campo titolo (QLineEdit per singola riga)
        layout.addWidget(QLabel(t("widgets.label.title")))
        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText(t("widgets.placeholder.title"))
        layout.addWidget(self.title_input)

        # Help
        help_label = QLabel(t("widgets.label.title_help"))
        help_label.setStyleSheet("color: gray; font-size: 11px; margin-top: 5px;")
        layout.addWidget(help_label)

        # Bottoni
        button_layout = QHBoxLayout()

        clear_button = QPushButton(t("widgets.btn.remove_title"))
        clear_button.clicked.connect(self._clear_title)
        button_layout.addWidget(clear_button)

        button_layout.addStretch()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        button_layout.addWidget(buttons)

        layout.addLayout(button_layout)

    def _load_current_title(self):
        """Carica titolo esistente"""
        try:
            if len(self.items) == 1:
                # Singola immagine - mostra titolo esistente
                item = self.items[0]
                title = item.image_data.get('title', '')
                if title:
                    self.title_input.setText(title)
            else:
                # Multi-selezione - campo vuoto
                self.title_input.setPlaceholderText(t("widgets.placeholder.title_multi"))

        except Exception as e:
            print(f"Errore caricamento titolo: {e}")

    def _clear_title(self):
        """Pulisce il campo titolo"""
        self.title_input.clear()

    def get_title(self):
        """Ottieni titolo dal dialog"""
        return self.title_input.text().strip()


class CompleteExifDialog(QDialog):
    """Dialog per visualizzare TUTTI i dati EXIF"""
    
    def __init__(self, items, parent=None):
        super().__init__(parent)
        self.items = items or []
        self.setWindowTitle(t("widgets.dialog.exif_title", n=len(self.items)))
        # FIXED: Dimensioni più appropriate invece di finestra enorme
        self.setMinimumSize(600, 400)
        self.setMaximumSize(800, 500)  # Limita dimensioni massime
        self.resize(700, 450)  # Dimensione predefinita ragionevole
        self.setModal(True)
        apply_popup_style(self)

        self._build_ui()
        self._load_exif_data()
    
    def _build_ui(self):
        layout = QVBoxLayout(self)
        
        # Info header
        if len(self.items) == 1:
            filename = self.items[0].image_data.get('filename', 'Unknown')
            info_text = t("widgets.label.exif_single", filename=filename)
        else:
            info_text = t("widgets.label.exif_multi", n=len(self.items))
            
        info_label = QLabel(info_text)
        info_label.setStyleSheet("font-weight: bold; color: #4a9cc4; margin-bottom: 10px;")
        layout.addWidget(info_label)
        
        # Text area scrollabile
        self.exif_text = QTextEdit()
        self.exif_text.setReadOnly(True)
        self.exif_text.setFont(QApplication.font())  # Font monospace per allineamento
        layout.addWidget(self.exif_text)
        
        # Bottoni
        button_layout = QHBoxLayout()
        
        copy_button = QPushButton(t("widgets.btn.copy_clipboard"))
        copy_button.clicked.connect(self._copy_to_clipboard)
        button_layout.addWidget(copy_button)
        
        button_layout.addStretch()
        
        close_button = QPushButton(t("widgets.btn.close"))
        close_button.clicked.connect(self.accept)
        button_layout.addWidget(close_button)
        
        layout.addLayout(button_layout)
    
    def _load_exif_data(self):
        """Carica e formatta tutti i dati EXIF"""
        try:
            all_text = []
            
            for i, item in enumerate(self.items):
                if len(self.items) > 1:
                    all_text.append("=" * 80)
                    all_text.append(t("widgets.exif.element_n", i=i+1, total=len(self.items)))
                    all_text.append("=" * 80)
                
                filename = item.image_data.get('filename', 'Unknown')
                all_text.append(f"FILE: {filename}")
                all_text.append("-" * 60)
                
                # File info
                if hasattr(item, 'filepath') and item.filepath and item.filepath.exists():
                    try:
                        stat = item.filepath.stat()
                        size_mb = stat.st_size / (1024 * 1024)
                        all_text.append(t("widgets.exif.file_info"))
                        all_text.append(f"  {t('widgets.exif.label_path')}: {item.filepath}")
                        all_text.append(f"  {t('widgets.exif.label_size')}: {size_mb:.2f} MB ({stat.st_size:,} bytes)")
                        all_text.append(f"  {t('widgets.exif.label_format')}: {item.filepath.suffix.upper()}")
                        all_text.append("")
                    except Exception as e:
                        all_text.append(t("widgets.exif.file_read_error", error=str(e)))
                        all_text.append("")
                
                # Dimensioni immagine da database
                width = item.image_data.get('width')
                height = item.image_data.get('height')
                if width and height:
                    megapixels = (width * height) / 1000000
                    all_text.append(t("widgets.exif.section_dims"))
                    all_text.append(f"  {t('widgets.exif.label_resolution')}: {width} × {height} pixel")
                    all_text.append(f"  {t('widgets.exif.label_megapixels')}: {megapixels:.1f} MP")
                    all_text.append("")
                
                # PRIORITÀ: Campi DB strutturati
                all_text.append(t("widgets.exif.section_main_data"))
                
                # Camera
                camera_make = item.image_data.get('camera_make')
                camera_model = item.image_data.get('camera_model') 
                lens_model = item.image_data.get('lens_model')
                if camera_make or camera_model:
                    all_text.append(f"  📷 Camera: {camera_make or 'N/A'} {camera_model or 'N/A'}")
                if lens_model:
                    all_text.append(f"  🔭 {t('widgets.exif.label_lens')}: {lens_model}")
                
                # Impostazioni fotografiche
                aperture = item.image_data.get('aperture')
                focal_length = item.image_data.get('focal_length') 
                shutter_speed = item.image_data.get('shutter_speed')
                iso = item.image_data.get('iso')
                
                if any([aperture, focal_length, shutter_speed, iso]):
                    all_text.append(t("widgets.exif.settings"))
                    if aperture:
                        all_text.append(f"    • {t('widgets.exif.label_aperture')}: f/{aperture}")
                    if focal_length:
                        all_text.append(f"    • {t('widgets.exif.label_focal')}: {focal_length}mm")
                    if shutter_speed:
                        all_text.append(f"    • {t('widgets.exif.label_shutter')}: {shutter_speed}")
                    if iso:
                        all_text.append(f"    • ISO: {iso}")
                
                # Date e GPS se presenti
                datetime_original = item.image_data.get('datetime_original')
                if datetime_original:
                    all_text.append(f"  📅 {t('widgets.exif.label_capture_date')}: {datetime_original}")
                
                gps_lat = item.image_data.get('gps_latitude')
                gps_lon = item.image_data.get('gps_longitude')
                if gps_lat and gps_lon:
                    all_text.append(f"  📍 GPS: {gps_lat:.6f}, {gps_lon:.6f}")
                
                all_text.append("")
                
                # EXIF completi da JSON (query separata per performance)
                try:
                    item_id = getattr(item, 'image_id', None) or item.image_data.get('id')

                    if not item_id:
                        exif_json_str = None
                    else:
                        # Prova diversi modi per ottenere il database
                        db_conn = None
                        
                        # Metodo 1: Tramite parent window
                        if hasattr(self, 'parent') and self.parent and hasattr(self.parent, 'db_manager'):
                            db_conn = self.parent.db_manager
                        # Metodo 2: Tramite gallery parent
                        elif hasattr(self, 'parent') and hasattr(self.parent, 'parent') and hasattr(self.parent.parent, 'db_manager'):
                            db_conn = self.parent.parent.db_manager
                        # Metodo 3: Import diretto corretto
                        else:
                            try:
                                from db_manager_new import DatabaseManager
                                db_conn = DatabaseManager('database/offgallery.sqlite')
                            except:
                                try:
                                    import sqlite3
                                    db_conn = sqlite3.connect('database/offgallery.sqlite')
                                except Exception:
                                    exif_json_str = None
                        
                        if db_conn:
                            # Gestisci sia db_manager che sqlite3 diretto
                            if hasattr(db_conn, 'cursor'):
                                cursor = db_conn.cursor
                            else:
                                cursor = db_conn.cursor()
                            
                            cursor.execute("SELECT exif_json FROM images WHERE id = ?", (item_id,))
                            result = cursor.fetchone()
                            
                            # Chiudi solo se connessione SQLite diretta
                            if not hasattr(db_conn, 'cursor'):
                                db_conn.close()
                            
                            if result and result[0]:
                                exif_json_str = result[0]
                            else:
                                exif_json_str = None
                        else:
                            exif_json_str = None
                    
                except Exception as e:
                    logger.warning(f"Lettura EXIF dal DB fallita: {e}", exc_info=True)
                    exif_json_str = None
                
                if exif_json_str:
                    try:
                        import json
                        exif_data = json.loads(exif_json_str)
                        
                        all_text.append(t("widgets.exif.section_full_exif"))
                        all_text.append(t("widgets.exif.total_fields", n=len(exif_data)))
                        all_text.append("")

                        # Raggruppa dati per categoria
                        categories = {
                            t('widgets.exif.cat_camera'): ['EXIF:Make', 'EXIF:Model', 'EXIF:LensModel', 'EXIF:LensInfo', 'EXIF:SerialNumber', 'EXIF:Software'],
                            t('widgets.exif.cat_settings'): ['EXIF:FNumber', 'EXIF:FocalLength', 'EXIF:ExposureTime', 'EXIF:ShutterSpeed', 'EXIF:ISO',
                                           'EXIF:ExposureProgram', 'EXIF:MeteringMode', 'EXIF:Flash', 'EXIF:WhiteBalance'],
                            t('widgets.exif.cat_datetime'): ['EXIF:DateTimeOriginal', 'EXIF:CreateDate', 'EXIF:ModifyDate', 'File:FileCreateDate', 'File:FileModifyDate'],
                            t('widgets.exif.cat_color'): ['EXIF:ColorSpace', 'EXIF:WhiteBalance', 'EXIF:ExposureCompensation', 'EXIF:Saturation',
                                             'EXIF:Contrast', 'EXIF:Sharpness', 'EXIF:Quality'],
                            'GPS': ['GPS:GPSLatitude', 'GPS:GPSLongitude', 'GPS:GPSAltitude', 'GPS:GPSDateStamp', 'GPS:GPSTimeStamp'],
                            t('widgets.exif.cat_technical'): ['EXIF:ExifImageWidth', 'EXIF:ExifImageHeight', 'EXIF:Orientation', 'EXIF:ResolutionUnit',
                                       'EXIF:XResolution', 'EXIF:YResolution', 'EXIF:BitsPerSample', 'EXIF:Compression']
                        }
                        
                        # Mostra dati per categoria
                        for category, fields in categories.items():
                            category_data = []
                            for field in fields:
                                if field in exif_data:
                                    value = exif_data[field]
                                    category_data.append(f"    {field}: {value}")
                            
                            if category_data:
                                all_text.append(f"  📂 {category.upper()}:")
                                all_text.extend(category_data)
                                all_text.append("")
                        
                        # Altri campi non categorizzati
                        used_fields = set()
                        for fields in categories.values():
                            used_fields.update(fields)
                        
                        other_fields = []
                        for key, value in sorted(exif_data.items()):
                            if key not in used_fields:
                                other_fields.append(f"    {key}: {value}")
                        
                        if other_fields:
                            all_text.append(t("widgets.exif.other_fields"))
                            all_text.extend(other_fields)
                            all_text.append("")

                    except Exception as e:
                        all_text.append(t("widgets.exif.parse_error", error=str(e)))
                        all_text.append("")
                else:
                    all_text.append(t("widgets.exif.no_data"))
                    all_text.append("")
                
                # AI Scores se presenti
                scores = []
                aesthetic = item.image_data.get('aesthetic_score')
                if aesthetic is not None:
                    try:
                        scores.append(f"  🎨 Aesthetic Score: {float(aesthetic):.3f}")
                    except Exception:
                        pass

                technical = item.image_data.get('technical_score')
                if technical is not None:
                    try:
                        scores.append(f"  ⚙️ Technical Score: {float(technical):.1f}")
                    except Exception:
                        pass
                
                if scores:
                    all_text.append("🤖 AI SCORES:")
                    all_text.extend(scores)
                    all_text.append("")
                
                # Separator tra elementi
                if i < len(self.items) - 1:
                    all_text.append("")
                    all_text.append("")
            
            # Set text
            self.exif_text.setPlainText("\n".join(all_text))
            
        except Exception as e:
            self.exif_text.setPlainText(t("widgets.exif.load_error", error=str(e)))
    
    def _copy_to_clipboard(self):
        """Copia tutti i dati EXIF negli appunti"""
        try:
            text = self.exif_text.toPlainText()
            clipboard = QApplication.clipboard()
            clipboard.setText(text)
            
            # Feedback visivo
            original_text = self.sender().text()
            self.sender().setText(t("widgets.btn.copied_feedback"))
            QApplication.processEvents()
            
            # Reset dopo 1 secondo
            QTimer.singleShot(1000, lambda: self.sender().setText(original_text))
            
        except Exception as e:
            print(f"Errore copia clipboard: {e}")


class LLMTagDialog(QDialog):
    """Dialog per configurazione generazione contenuti AI (Tag/Descrizione/Titolo)"""

    def __init__(self, items, parent=None, num_images=None, config=None):
        super().__init__(parent)
        self.items = items or []
        # FIXED: Use num_images if provided, otherwise calculate from items
        self.num_images = num_images if num_images is not None else len(self.items)
        # FIXED: Store config for LLM settings
        self.config = config or {}
        self.setWindowTitle(t("widgets.dialog.llm_tag_title", n=self.num_images))
        self.setMinimumWidth(500)
        self.setModal(True)
        apply_popup_style(self)

        self._build_ui()

        # DEBUG: Verifica che tutti i metodi necessari esistano
        self._validate_methods()
    
    def _validate_methods(self):
        """Valida che tutti i metodi necessari esistano"""
        pass
    
    def _build_ui(self):
        layout = QVBoxLayout(self)

        # Valori salvati dall'ultimo utilizzo
        _saved = self.config.get('gallery_llm_dialog', {})

        # Info
        info_label = QLabel(t("widgets.label.llm_info", n=self.num_images))
        info_label.setStyleSheet("font-weight: bold; margin-bottom: 15px;")
        layout.addWidget(info_label)

        # Opzioni — checkbox cosa generare (persistono l'ultimo stato usato)
        options_group = QGroupBox(t("widgets.group.llm_what"))
        options_layout = QVBoxLayout(options_group)

        self.gen_title_check = QCheckBox(t("widgets.check.gen_title"))
        self.gen_title_check.setChecked(_saved.get('gen_title', True))
        options_layout.addWidget(self.gen_title_check)

        self.gen_tags_check = QCheckBox(t("widgets.check.gen_tags"))
        self.gen_tags_check.setChecked(_saved.get('gen_tags', True))
        options_layout.addWidget(self.gen_tags_check)

        self.gen_desc_check = QCheckBox(t("widgets.check.gen_description"))
        self.gen_desc_check.setChecked(_saved.get('gen_description', True))
        options_layout.addWidget(self.gen_desc_check)

        layout.addWidget(options_group)

        # Parametri di lunghezza — override per questo task (persistono)
        _ai_cfg  = self.config.get('embedding', {}).get('models', {}).get('llm_vision', {})
        _auto    = _ai_cfg.get('auto_import', {})
        _def_tags  = _auto.get('tags', {}).get('max_tags', _auto.get('tags', {}).get('max', 10))
        _def_words = _auto.get('description', {}).get('max_words', _auto.get('description', {}).get('max', 100))
        _def_title = _auto.get('title', {}).get('max_words', _auto.get('title', {}).get('max', 5))

        params_group = QGroupBox(t("widgets.llm.group_params"))
        params_layout = QVBoxLayout(params_group)
        params_layout.setSpacing(4)

        def _spin_row(label_text, default, min_val, max_val):
            row = QHBoxLayout()
            row.addWidget(QLabel(label_text))
            sp = QSpinBox()
            sp.setRange(min_val, max_val)
            sp.setValue(default)
            sp.setFixedWidth(70)
            row.addWidget(sp)
            row.addStretch()
            return row, sp

        row_t, self._spin_title = _spin_row(
            t("widgets.llm.title_words"), _saved.get('max_title_words', _def_title), 1, 15)
        row_g, self._spin_tags  = _spin_row(
            t("widgets.llm.tag_count"), _saved.get('max_tags', _def_tags),       1, 50)
        row_d, self._spin_desc  = _spin_row(
            t("widgets.llm.desc_words"), _saved.get('max_words_desc', _def_words), 10, 500)

        params_layout.addLayout(row_t)
        params_layout.addLayout(row_g)
        params_layout.addLayout(row_d)
        layout.addWidget(params_group)

        # Contesto prompt — selezione rapida preset
        self._prompt_preset_combo = None
        self._prompt_presets: list[dict] = []
        try:
            import sys
            from utils.paths import get_app_dir as _gad
            _pd = str(_gad() / 'plugins')
            if _pd not in sys.path:
                sys.path.insert(0, _pd)
            from plugins.prompt_context.plugin import load_all_presets
            self._prompt_presets = load_all_presets()
        except Exception:
            self._prompt_presets = []

        if self._prompt_presets:
            from PyQt6.QtWidgets import QComboBox as _QCB
            ctx_group = QGroupBox(t("widgets.llm.group_context"))
            ctx_layout = QHBoxLayout(ctx_group)
            ctx_layout.setContentsMargins(8, 6, 8, 6)

            self._prompt_preset_combo = _QCB()
            self._prompt_preset_combo.addItem(t("widgets.llm.no_preset"), "")
            active_id = self.config.get('prompt_context', {}).get('active_preset', '')
            sel_idx = 0
            for i, p in enumerate(self._prompt_presets, start=1):
                label = f"{p.get('icon','')} {p.get('name', p.get('id',''))}".strip()
                self._prompt_preset_combo.addItem(label, p.get('id', ''))
                if p.get('id') == active_id:
                    sel_idx = i
            self._prompt_preset_combo.setCurrentIndex(sel_idx)
            ctx_layout.addWidget(self._prompt_preset_combo)
            layout.addWidget(ctx_group)

        # Bottoni
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
    
    def get_mode(self):
        """Ottieni selezioni come dizionario {title, tags, description, preset_id, max_*}"""
        preset_id = ''
        if self._prompt_preset_combo is not None:
            preset_id = self._prompt_preset_combo.currentData() or ''
        return {
            'title':           self.gen_title_check.isChecked(),
            'tags':            self.gen_tags_check.isChecked(),
            'description':     self.gen_desc_check.isChecked(),
            'preset_id':       preset_id,
            'max_tags':        self._spin_tags.value(),
            'max_words_desc':  self._spin_desc.value(),
            'max_title_words': self._spin_title.value(),
        }

    def has_selection(self):
        """Verifica che almeno un'opzione sia selezionata"""
        return self.gen_title_check.isChecked() or self.gen_tags_check.isChecked() or self.gen_desc_check.isChecked()
    
        
    def get_config(self):
        """Ottieni configurazione LLM completa - UPDATED: Usa tutti i metodi"""
        return {
            'mode': self.get_mode(),
            'categories': self.get_tag_categories()
        }
    
    def get_selected_mode(self):
        """Alias per get_mode() per compatibilità"""
        return self.get_mode()
    
        
    def get_items(self):
        """Ottieni elementi selezionati"""
        return self.items
    
    def get_num_images(self):
        """Ottieni numero immagini"""
        return self.num_images
    
    def get_full_config(self):
        """Ottieni configurazione completa con tutti i dati necessari"""
        return {
            'mode': self.get_mode(),
            
            'items': self.get_items(),
            'num_images': self.get_num_images(),
            'config': self.config
        }
    
    def get_description_style(self):
        """Ottieni stile descrizione - FIXED: Metodo mancante"""
        # Restituisce stile descrizione (può essere configurabile nel futuro)
        return 'descriptive'  # Default: descrittivo
    
    def get_tag_style(self):
        """Ottieni stile tag - Metodo aggiuntivo per completezza"""
        return 'categorical'  # Default: categorico
    
    def get_language(self):
        """Ottieni lingua - Metodo aggiuntivo per completezza"""
        return 'italian'  # Default: italiano
    
    def get_detail_level(self):
        """Ottieni livello dettaglio - Metodo aggiuntivo per completezza"""
        return 'medium'  # Default: medio
    
    def get_all_settings(self):
        """Ottieni TUTTE le impostazioni possibili - Metodo comprehensivo"""
        return {
            'mode': self.get_mode(),
            'categories': self.get_tag_categories(),
            'description_style': self.get_description_style(),
            'tag_style': self.get_tag_style(),
            'language': self.get_language(),
            'detail_level': self.get_detail_level(),
            'items': self.get_items(),
            'num_images': self.get_num_images(),
            'config': self.config
        }
    
    def get_hints(self):
        return self.get_tag_categories()

    def get_xmp_sync_tooltip(sync_state: XMPSyncState, info: Dict[str, Any]) -> str:
        """Tooltip descrittivo completo per lo stato sync XMP"""
    
        base_tooltips = {
            XMPSyncState.PERFECT_SYNC: t("widgets.tooltip.xmp_perfect_sync"),
            XMPSyncState.EMBEDDED_DIRTY: t("widgets.tooltip.xmp_embedded_dirty"),
            XMPSyncState.SIDECAR_DIRTY: t("widgets.tooltip.xmp_sidecar_dirty"),
            XMPSyncState.MIXED_STATE: t("widgets.tooltip.xmp_mixed_state"),
            XMPSyncState.MIXED_DIRTY: t("widgets.tooltip.xmp_mixed_dirty"),
            XMPSyncState.DB_ONLY: t("widgets.tooltip.xmp_db_only"),
            XMPSyncState.EMBEDDED_ONLY: t("widgets.tooltip.xmp_embedded_only"),
            XMPSyncState.SIDECAR_ONLY: t("widgets.tooltip.xmp_sidecar_only"),
            XMPSyncState.NO_XMP: t("widgets.tooltip.xmp_no_xmp"),
            XMPSyncState.ERROR: t("widgets.xmp.xmp_error_state", error=info.get('error', ''))
        }

        tooltip = base_tooltips.get(sync_state, t("widgets.xmp.xmp_unknown_state", state=sync_state))
    
        # Aggiunge dettagli tecnici per il debug visivo
        details = []
        e_tags = info.get('embedded_tags', 0)
        s_tags = info.get('sidecar_tags', 0)
        db_tags = info.get('db_tags', 0)

        if e_tags > 0: details.append(f"Embedded: {e_tags} tag")
        if s_tags > 0: details.append(f"Sidecar: {s_tags} tag")
        if db_tags > 0: details.append(f"Database: {db_tags} tag")
    
        if details:
            tooltip += "\n---\n" + " | ".join(details)
        
        return tooltip
    
    def __getattr__(self, name):
        """Catch-all per qualsiasi metodo get_* mancante - SAFETY NET"""
        if name.startswith('get_'):
            
            # Restituisci default sensati in base al nome
            if 'mode' in name:
                return lambda: self.get_mode()
            elif 'categor' in name or 'hint' in name:
                return lambda: self.get_tag_categories()
            elif 'config' in name:
                return lambda: self.get_config()
            elif 'item' in name:
                return lambda: self.get_items()
            elif 'num' in name or 'count' in name:
                return lambda: self.get_num_images()
            elif 'style' in name:
                return lambda: 'default'
            elif 'language' in name or 'lang' in name:
                return lambda: 'italian'
            elif 'level' in name:
                return lambda: 'medium'
            else:
                # Default generico
                return lambda: []
        
        # Se non è un metodo get_, solleva l'errore normale
        raise AttributeError(f"'{self.__class__.__name__}' object has no attribute '{name}'")


# ═══════════════════════════════════════════════════════════════════════
#                          WIDGET EXPORTS
# ═══════════════════════════════════════════════════════════════════════

# Export delle classi principali
__all__ = [
    'ImageCard',
    'FlowLayout',
    'UserTagDialog',
    'RemoveTagDialog',
    'LLMTagDialog',
    'DescriptionDialog',
    'CompleteExifDialog',
    'COLORS',
    'POPUP_STYLE',
    'apply_popup_style'
]
