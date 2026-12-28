"""
Gallery Tab v3 - Visualizzazione risultati a griglia + XMP Sync handlers
Logica principale: ricerca, BioCLIP, gestione tag, XMP Sync
"""

from pathlib import Path
from datetime import datetime, timedelta
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QScrollArea, QPushButton, QMessageBox,
    QApplication, QProgressDialog, QSizePolicy, QComboBox,
    QDialog, QFormLayout, QDoubleSpinBox, QSpinBox, QDialogButtonBox, QCheckBox,
    QRadioButton, QButtonGroup
)
from PyQt6.QtCore import Qt, QTimer, QThread, pyqtSignal
from PyQt6.QtGui import QPixmap
import json
import logging
import yaml
from queue import Queue

from xmp_badge_manager import refresh_xmp_badges
from i18n import t
from utils.tag_utils import normalize_tags

logger = logging.getLogger(__name__)

# Import componenti UI dal modulo widgets
from gui.gallery_widgets import (
    ImageCard, FlowLayout, UserTagDialog, RemoveTagDialog, LLMTagDialog, COLORS,
    apply_popup_style
)

# Import XMP Manager condiviso
try:
    from xmp_manager_extended import XMPManagerExtended
    XMP_SUPPORT_AVAILABLE = True
except ImportError:
    XMP_SUPPORT_AVAILABLE = False


class LightweightXMPChecker(QThread):
    """Threading Qt-compatible per XMP sync check"""
    
    card_processed = pyqtSignal(object)  # Segnale per aggiornare UI
    
    def __init__(self, gallery_tab):
        super().__init__()
        self.gallery = gallery_tab
        self.xmp_queue = Queue()
        self.checked_cards = set()
        self.running = True
        
    def request_xmp_check(self, cards):
        """Richiede XMP check su carte non ancora controllate"""
        new_cards = [c for c in cards if id(c) not in self.checked_cards]  # Tutte
        if not new_cards:
            return
            
        for card in new_cards:
            self.checked_cards.add(id(card))
            self.xmp_queue.put(card)
            
        if not self.isRunning():
            self.start()
    
    def run(self):
        """Thread Qt principale - processing sequenziale"""
        while self.running:
            try:
                card = self.xmp_queue.get(timeout=2)
                if card and hasattr(card, 'filepath') and card.filepath:
                    if hasattr(card, '_xmp_processing'):
                        continue
                    card._xmp_processing = True
                
                    # Emetti segnale e aspetta che venga processato
                    self.card_processed.emit(card)
                
                    # Aspetta che il main thread completi prima di continuare
                    self.msleep(300)  # 300ms per permettere refresh completo
                
            except Exception:
                break

    def reset(self):
        """Resetta stato tra una gallery load e l'altra.
        Svuota checked_cards e scarica card stale dalla xmp_queue."""
        self.checked_cards.clear()
        # Drena la coda senza bloccare
        while not self.xmp_queue.empty():
            try:
                self.xmp_queue.get_nowait()
            except Exception:
                break

    def stop(self):
        self.running = False
        self.quit()
        self.wait()

class ViewportXMPManager:
    """Gestisce XMP check solo per card visibili"""
    def enable_viewport_checking(self):
        """Abilita controllo viewport + check automatico post-display"""
        if hasattr(self.gallery, 'scroll_area'):
            scroll_bar = self.gallery.scroll_area.verticalScrollBar()
            scroll_bar.valueChanged.connect(self._on_scroll)
        
            # CHECK AUTOMATICO dopo che display_results è completato
            QTimer.singleShot(500, self._force_initial_check)  # 1 secondo dopo apertura
        else:
            pass
    
    def __init__(self, gallery_tab):
        self.gallery = gallery_tab
        self.xmp_checker = LightweightXMPChecker(gallery_tab)
        # Collega segnale per aggiornare UI
        self.xmp_checker.card_processed.connect(self._process_card_ui)
        self.scroll_timer = QTimer()
        self.scroll_timer.timeout.connect(self._check_viewport_xmp)
        self.scroll_timer.setSingleShot(True)
        self.scroll_timer.setSingleShot(True)
        
    def _process_card_ui(self, card):
        """Aggiorna UI nel main thread"""
        try:
            card.refresh_xmp_state()      #ATTENZIONE DA QUI DIPENDE IL RICALCOLO BADGE
        finally:
            if hasattr(card, '_xmp_processing'):
                delattr(card, '_xmp_processing')

    def reset_for_new_gallery(self):
        """Resetta stato per nuova gallery load: libera riferimenti a card stale."""
        self.xmp_checker.reset()

    def _force_initial_check(self):
        """Check iniziale XMP per le prime card visibili"""
        try:
            if hasattr(self.gallery, 'cards') and self.gallery.cards:
                test_cards = self.gallery.cards[:3]
                self.xmp_checker.request_xmp_check(test_cards)
        except Exception as e:
            print(f"Errore force check XMP: {e}")
    
    def _on_scroll(self):
        """Debounced scroll handler"""
        self.scroll_timer.start(800)  # 800ms di pausa
    
    def _check_viewport_xmp(self):
        """Trova card visibili e richiede XMP check"""
        try:
            visible_cards = self._get_visible_cards()
            if visible_cards:
                self.xmp_checker.request_xmp_check(visible_cards)
        except Exception as e:
            print(f"Error viewport XMP check: {e}")
    
    def _get_visible_cards(self):
        """
        Calcola card attualmente visibili nel viewport dello scroll area.
        Usa geometria reale: mapTo(viewport) + rect intersection.
        (isVisible() ritorna True per tutte le card nel DOM — non usare)
        """
        if not hasattr(self.gallery, 'cards') or not hasattr(self.gallery, 'scroll_area'):
            return []

        from PyQt6.QtCore import QPoint, QRect
        viewport = self.gallery.scroll_area.viewport()
        viewport_rect = viewport.rect()

        visible_cards = []
        for card in self.gallery.cards:
            try:
                pos = card.mapTo(viewport, QPoint(0, 0))
                card_rect = QRect(pos.x(), pos.y(), card.width(), card.height())
                if viewport_rect.intersects(card_rect):
                    visible_cards.append(card)
            except Exception:
                continue

        return visible_cards
#----------------------------------------------------------------


def _parse_db_datetime(value) -> "datetime | None":
    """
    Converte una stringa data dal DB in datetime.
    Gestisce i formati prodotti da _normalize_datetime:
      - ISO:  "YYYY-MM-DD HH:MM:SS"  (output standard dopo normalizzazione)
      - EXIF: "YYYY:MM:DD HH:MM:SS"  (raro, se scritto prima della normalizzazione)
      - Solo data: "YYYY-MM-DD" / "YYYY:MM:DD"
    Restituisce None se il valore è assente o non parsabile.
    """
    if not value:
        return None
    s = str(value).strip()
    # Sostituisce separatori data EXIF ":" con "-" solo nella parte data
    # es. "2024:06:15 14:30:00" → "2024-06-15 14:30:00"
    if len(s) >= 10 and s[4] == ':' and s[7] == ':':
        s = s[:4] + '-' + s[5:7] + '-' + s[8:]
    for fmt, expected_len in (("%Y-%m-%d %H:%M:%S", 19), ("%Y-%m-%d %H:%M", 16), ("%Y-%m-%d", 10)):
        try:
            return datetime.strptime(s[:expected_len], fmt)
        except ValueError:
            continue
    return None


class GalleryTab(QWidget):
    """Tab gallery con layout a griglia + XMP Sync"""

    # Emesso quando immagini vengono tolte dall'archivio: il Processing Tab deve
    # rileggere lo stato, altrimenti continua a considerarle gia' elaborate.
    images_removed_from_db = pyqtSignal(int)  # numero di immagini eliminate

    def __init__(self, parent=None, ai_models=None):
        super().__init__(parent)
        self.parent_window = parent
        self.ai_models = ai_models  # Modelli centralizzati
        self.current_results = []
        self.selected_items = []
        # Estremo di partenza per la selezione con Shift+click: e' l'ultima
        # card su cui si e' cliccato senza Shift.
        self._ancora_selezione = None
        self.config_path = Path('config_new.yaml')
        self.cards = []
        # XMP Manager condiviso — inizializzato dopo init_ui() che crea i radio
        self.shared_xmp_manager = None  # verrà creato in init_ui dopo _build_sidecar_bar               
        # Imposta policy resize
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        
        
        # Inizializza viewport XMP manager
        self.viewport_xmp_manager = ViewportXMPManager(self)
        
        self.init_ui()

    def _check_xmp_sync(self):
        """Avvia scansione XMP e collega aggiornamento automatico"""
        if not XMP_SUPPORT_AVAILABLE:
            return

        # Prendi solo le card attualmente a schermo
        visible_cards = [card for card in self.cards if card.isVisible()]
        if not visible_cards:
            return

        if not hasattr(self, 'xmp_checker') or not self.xmp_checker.isRunning():
            self.xmp_checker = LightweightXMPChecker(self)
            
            # Colleghiamo il segnale alla funzione di refresh della card
            # Usiamo un metodo diretto per evitare errori di riferimento
            self.xmp_checker.card_processed.connect(lambda card: card.refresh_xmp_state())
            
            self.xmp_checker.request_xmp_check(visible_cards)
            self.xmp_checker.start()
        else:
            self.xmp_checker.request_xmp_check(visible_cards)

    def _handle_card_xmp_updated(self, card):
        """Il pezzo mancante che aggiorna la card quando il thread finisce"""
        if card:
            # Chiama il metodo di refresh che abbiamo appena aggiornato in gallery_widgets
            card.refresh_xmp_state()

    def _load_sidecar_style(self) -> str:
        """Legge sidecar_naming da config. Ritorna 'standard' o 'extended'."""
        try:
            with open(self.config_path, 'r', encoding='utf-8') as _f:
                _cfg = yaml.safe_load(_f) or {}
            _v = _cfg.get('export', {}).get('sidecar_naming', 'standard')
            return 'extended' if _v in ('extended', 'darktable') else 'standard'
        except Exception:
            return 'standard'

    def _build_sidecar_bar(self) -> QWidget:
        """Barra in cima alla gallery: selettore modalità sidecar."""
        bar = QWidget()
        bar.setStyleSheet(
            f"background-color: #1a3a50; border-radius: 0px; padding: 0px;"
        )
        row = QHBoxLayout(bar)
        row.setContentsMargins(12, 5, 12, 5)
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

        if self._load_sidecar_style() == 'extended':
            self._sidecar_ext_radio.setChecked(True)
        else:
            self._sidecar_std_radio.setChecked(True)

        self._sidecar_std_radio.toggled.connect(self._on_sidecar_mode_changed)
        self._sidecar_ext_radio.toggled.connect(self._on_sidecar_mode_changed)

        row.addWidget(self._sidecar_std_radio)
        row.addWidget(self._sidecar_ext_radio)
        row.addStretch()
        return bar

    def _on_sidecar_mode_changed(self):
        """Salva la modalità sidecar in config e ricrea shared_xmp_manager."""
        naming = 'extended' if self._sidecar_ext_radio.isChecked() else 'standard'
        try:
            with open(self.config_path, 'r', encoding='utf-8') as _f:
                _cfg = yaml.safe_load(_f) or {}
            _cfg.setdefault('export', {})['sidecar_naming'] = naming
            with open(self.config_path, 'w', encoding='utf-8') as _f:
                yaml.dump(_cfg, _f, allow_unicode=True, default_flow_style=False)
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning(f"Impossibile salvare sidecar_naming: {e}")
        # Ricrea shared_xmp_manager con il nuovo stile
        if XMP_SUPPORT_AVAILABLE:
            self.shared_xmp_manager = XMPManagerExtended(sidecar_style=naming)
        # Invalida cache XMP su tutte le tile visibili e ricalcola i badge
        if hasattr(self, 'gallery') and hasattr(self.gallery, 'cards'):
            for card in self.gallery.cards:
                card._xmp_state_cache = None
                card._xmp_info_cache = None
            QTimer.singleShot(100, lambda: refresh_xmp_badges(self.gallery.cards, "sidecar_mode_changed"))

    def _get_sidecar_style(self) -> str:
        return 'extended' if self._sidecar_ext_radio.isChecked() else 'standard'

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ===== BARRA MODALITÀ SIDECAR =====
        layout.addWidget(self._build_sidecar_bar())
        # Crea shared_xmp_manager con lo stile caricato
        if XMP_SUPPORT_AVAILABLE:
            self.shared_xmp_manager = XMPManagerExtended(sidecar_style=self._get_sidecar_style())

        # Stile generale
        self.setStyleSheet(f"""
            QWidget {{
                background-color: {COLORS['grafite']};
            }}
            QPushButton {{
                background-color: {COLORS['blu_petrolio']};
                color: {COLORS['grigio_chiaro']};
                border: none;
                border-radius: 4px;
                padding: 8px 16px;
                font-size: 11px;
                font-weight: 500;
            }}
            QPushButton:hover {{
                background-color: {COLORS['blu_petrolio_light']};
            }}
            QPushButton:disabled {{
                background-color: {COLORS['grafite_light']};
                color: {COLORS['grigio_medio']};
            }}
        """)
        
        # Barra azioni
        action_bar = QHBoxLayout()
        action_bar.setContentsMargins(10, 8, 10, 8)
        
        self.count_label = QLabel(t("gallery.label.no_results_count"))
        self.count_label.setStyleSheet(f"font-size: 12px; font-weight: bold; color: {COLORS['grigio_chiaro']};")
        action_bar.addWidget(self.count_label)
        
        self.selection_label = QLabel("")
        self.selection_label.setStyleSheet(f"font-size: 11px; color: {COLORS['blu_petrolio_light']};")
        action_bar.addWidget(self.selection_label)
        
        action_bar.addStretch()

        # Ordinamento risultati
        sort_label = QLabel(t("gallery.label.sort"))
        sort_label.setStyleSheet(f"font-size: 11px; color: {COLORS['grigio_medio']};")
        action_bar.addWidget(sort_label)

        self.sort_combo = QComboBox()
        self.sort_combo.addItems([
            t("gallery.combo.sort_relevance"),
            t("gallery.combo.sort_date"),
            t("gallery.combo.sort_filename"),
            t("gallery.combo.sort_rating"),
            t("gallery.combo.sort_aesthetic"),
            t("gallery.combo.sort_technical"),
            t("gallery.combo.sort_composite"),
        ])
        self.sort_combo.setStyleSheet(f"""
            QComboBox {{
                background-color: {COLORS['grafite_light']};
                color: {COLORS['grigio_chiaro']};
                border: 1px solid {COLORS['grigio_medio']};
                border-radius: 4px;
                padding: 4px 8px;
                font-size: 11px;
                min-width: 120px;
            }}
            QComboBox::drop-down {{
                border: none;
            }}
            QComboBox QAbstractItemView {{
                background-color: {COLORS['grafite_light']};
                color: {COLORS['grigio_chiaro']};
                selection-background-color: {COLORS['blu_petrolio']};
            }}
        """)
        self.sort_combo.currentIndexChanged.connect(self._apply_sort)
        action_bar.addWidget(self.sort_combo)

        self.sort_dir_btn = QPushButton("↓")
        self.sort_dir_btn.setToolTip(t("gallery.tooltip.sort_desc"))
        self.sort_dir_btn.setFixedWidth(30)
        self.sort_dir_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS['grafite_light']};
                color: {COLORS['grigio_chiaro']};
                border: 1px solid {COLORS['grigio_medio']};
                border-radius: 4px;
                padding: 4px;
                font-size: 13px;
            }}
            QPushButton:hover {{
                background-color: {COLORS['blu_petrolio']};
            }}
        """)
        self.sort_dir_btn.clicked.connect(self._toggle_sort_direction)
        action_bar.addWidget(self.sort_dir_btn)

        self._sort_descending = True
        self._original_results = []

        self.select_all_btn = QPushButton(t("gallery.btn.select_all"))
        self.select_all_btn.clicked.connect(self.select_all)
        self.select_all_btn.setEnabled(False)
        action_bar.addWidget(self.select_all_btn)

        self.deselect_all_btn = QPushButton(t("gallery.btn.select_none"))
        self.deselect_all_btn.clicked.connect(self.deselect_all)
        self.deselect_all_btn.setEnabled(False)
        action_bar.addWidget(self.deselect_all_btn)

        # Rotazione delle foto selezionate: 90 gradi orari ad ogni pressione.
        # Agisce solo sull'archivio di OffGallery, mai sui file fotografici.
        self.rotate_btn = QPushButton(t("gallery.btn.rotate"))
        self.rotate_btn.setToolTip(t("gallery.tooltip.rotate"))
        self.rotate_btn.clicked.connect(self._rotate_selected)
        self.rotate_btn.setEnabled(False)
        action_bar.addWidget(self.rotate_btn)

        layout.addLayout(action_bar)
        
        # Scroll area
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setStyleSheet(f"""
            QScrollArea {{
                background-color: {COLORS['grafite']};
                border: none;
            }}
            QScrollBar:vertical {{
                background-color: {COLORS['grafite']};
                width: 12px;
            }}
            QScrollBar::handle:vertical {{
                background-color: {COLORS['grafite_light']};
                border-radius: 6px;
                min-height: 30px;
            }}
            QScrollBar::handle:vertical:hover {{
                background-color: {COLORS['blu_petrolio']};
            }}
        """)
        
        self.scroll_widget = QWidget()
        self.scroll_widget.setStyleSheet(f"background-color: {COLORS['grafite']};")
        self.scroll_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.flow_layout = FlowLayout()
        self.scroll_widget.setLayout(self.flow_layout)
        
        self.scroll_area.setWidget(self.scroll_widget)
        layout.addWidget(self.scroll_area)
        # Abilita controllo viewport XMP dopo setup UI
        self.viewport_xmp_manager.enable_viewport_checking()
     
    def get_selected_images(self):
        """Recupera la lista delle immagini selezionate nella gallery"""
        return [card for card in self.cards if card.is_selected()]   
    
    def resizeEvent(self, event):
        """Ricalcola layout quando la finestra cambia dimensione"""
        super().resizeEvent(event)
        if self.cards:
            QTimer.singleShot(50, self._do_relayout)
    
    def _do_relayout(self):
        # Forza il ricalcolo del layout
        self.flow_layout.invalidate()
        self.flow_layout.activate()

    def _toggle_sort_direction(self):
        """Inverte la direzione di ordinamento"""
        self._sort_descending = not self._sort_descending
        if self._sort_descending:
            self.sort_dir_btn.setText("↓")
            self.sort_dir_btn.setToolTip(t("gallery.tooltip.sort_desc"))
        else:
            self.sort_dir_btn.setText("↑")
            self.sort_dir_btn.setToolTip(t("gallery.tooltip.sort_asc"))
        self._apply_sort()

    def _apply_sort(self):
        """Riordina le card nel layout SENZA ricrearle (preserva badge XMP)"""
        if not self.cards:
            return

        idx = self.sort_combo.currentIndex()
        reverse = self._sort_descending

        # Costruisci lista card ordinata
        if idx == 0:
            # Rilevanza: ripristina ordine originale
            order_map = {id(img): i for i, img in enumerate(self._original_results)}
            sorted_cards = sorted(self.cards, key=lambda c: order_map.get(id(c.image_data), 0))
            if not reverse:
                sorted_cards = list(reversed(sorted_cards))
        else:
            # Funzioni di ordinamento per campo
            def _date_key(card):
                img = card.image_data
                return (img.get('datetime_original')
                        or img.get('datetime_digitized')
                        or img.get('datetime_modified')
                        or img.get('processed_date')
                        or '')

            def _composite_key(card):
                img = card.image_data
                ae = img.get('aesthetic_score') or 0
                te = img.get('technical_score') or 0
                return ae * 0.7 + te * 0.3

            sort_map = {
                1: _date_key,
                2: lambda c: (c.image_data.get('filename') or '').lower(),
                3: lambda c: c.image_data.get('lr_rating') or 0,
                4: lambda c: c.image_data.get('aesthetic_score') or 0,
                5: lambda c: c.image_data.get('technical_score') or 0,
                6: _composite_key,
            }

            key_fn = sort_map.get(idx)
            if key_fn is None:
                return
            sorted_cards = sorted(self.cards, key=key_fn, reverse=reverse)

        # Riordina _items nel FlowLayout senza distruggere i widget
        item_map = {}
        for item in self.flow_layout._items:
            w = item.widget()
            if w:
                item_map[id(w)] = item

        new_items = []
        for card in sorted_cards:
            item = item_map.get(id(card))
            if item:
                new_items.append(item)

        self.flow_layout._items = new_items
        self.cards = sorted_cards
        self.current_results = [c.image_data for c in sorted_cards]

        # Ricalcola geometria senza ricreare widget
        self.flow_layout.invalidate()
        self.flow_layout.activate()
        QTimer.singleShot(10, self._do_relayout)

        # Accoda al worker XMP le card senza badge (ora potrebbero essere visibili)
        uncached = [c for c in sorted_cards if getattr(c, '_xmp_state_cache', None) is None]
        if uncached:
            QTimer.singleShot(100, lambda: refresh_xmp_badges(uncached, "sort_reorder"))

    def display_results(self, results):
        """Mostra risultati come griglia di card (creazione a batch per evitare freeze)"""
        # Cancella eventuale batch in corso da ricerca precedente
        self._batch_gen = getattr(self, '_batch_gen', 0) + 1

        # Resetta checker e badge queue prima di ogni nuova gallery
        # per liberare riferimenti a card stale di ricerche precedenti
        self.viewport_xmp_manager.reset_for_new_gallery()

        self.flow_layout.clear_items()
        self.cards.clear()
        self.selected_items.clear()
        # Le card di prima non esistono piu': l'estremo per Shift+click
        # verrebbe cercato in un elenco che non lo contiene.
        self._ancora_selezione = None

        self.current_results = results
        self._original_results = list(results)
        # Reset ordinamento a "Rilevanza" senza triggerare _apply_sort
        self.sort_combo.blockSignals(True)
        self.sort_combo.setCurrentIndex(0)
        self.sort_combo.blockSignals(False)
        count = len(results)

        self.count_label.setText(t("gallery.label.count", count=count) if count > 0 else t("gallery.label.no_results_count"))
        self.selection_label.setText("")

        has_results = count > 0
        self.select_all_btn.setEnabled(has_results)
        self.deselect_all_btn.setEnabled(False)
        self.rotate_btn.setEnabled(False)

        if count == 0:
            no_results = QLabel(t("gallery.label.empty_state"))
            no_results.setAlignment(Qt.AlignmentFlag.AlignCenter)
            no_results.setStyleSheet(f"color: {COLORS['grigio_medio']}; font-size: 14px; padding: 50px;")
            self.flow_layout.addWidget(no_results)
            return

        # Creazione a batch: cede controllo all'event loop tra un lotto e l'altro
        self._batch_results = list(results)
        self._batch_index = 0
        self._batch_size = 25
        self._create_next_batch(self._batch_gen)

    def _create_next_batch(self, gen):
        """Crea il prossimo lotto di card, cedendo controllo all'event loop tra i lotti"""
        if gen != self._batch_gen:
            return

        end = min(self._batch_index + self._batch_size, len(self._batch_results))

        for i in range(self._batch_index, end):
            image_data = self._batch_results[i]
            card = ImageCard(image_data, parent=self)
            card.selection_changed.connect(self._on_item_selection_changed)
            card.find_similar_requested.connect(self.find_similar)
            card.bioclip_requested.connect(self.run_bioclip_batch)
            card.llm_tagging_requested.connect(self.run_llm_tagging_batch)
            self.cards.append(card)
            self.flow_layout.addWidget(card)

        is_first_batch = (self._batch_index == 0)
        self._batch_index = end

        if self._batch_index < len(self._batch_results):
            # Dopo il primo batch: relayout per mostrare subito le card visibili
            if is_first_batch:
                self._do_relayout()
            QTimer.singleShot(0, lambda g=gen: self._create_next_batch(g))
        else:
            # Tutti i batch completati
            self._batch_results = None  # Libera riferimento
            QTimer.singleShot(10, self._do_relayout)
            # Refresh badge XMP: card visibili nel viewport elaborate per prime
            QTimer.singleShot(200, self._refresh_badges_viewport_first)
    
    def _refresh_badges_viewport_first(self):
        """
        Avvia refresh badge XMP con priorità alle card visibili nel viewport.
        Le card visibili vengono elaborate per prime, poi le restanti in ordine.
        """
        all_cards = self.cards
        if not all_cards:
            return
        visible = self.viewport_xmp_manager._get_visible_cards()
        visible_ids = {id(c) for c in visible}
        ordered = ([c for c in all_cards if id(c) in visible_ids] +
                   [c for c in all_cards if id(c) not in visible_ids])
        refresh_xmp_badges(ordered, "gallery_loaded")

    def _on_item_selection_changed(self, item, selected):
        if selected:
            if item not in self.selected_items:
                self.selected_items.append(item)
        else:
            if item in self.selected_items:
                self.selected_items.remove(item)
        self._update_selection_ui()
    
    def _update_selection_ui(self):
        count = len(self.selected_items)
        if count > 0:
            self.selection_label.setText(t("gallery.label.selection_count", count=count))
            self.deselect_all_btn.setEnabled(True)
            self.rotate_btn.setEnabled(True)
        else:
            self.selection_label.setText("")
            self.deselect_all_btn.setEnabled(False)
            self.rotate_btn.setEnabled(False)
    
    def select_all(self):
        for card in self.cards:
            card.set_selected(True)
    
    def deselect_all(self):
        # Crea copia della lista prima di iterare (evita mutation durante ciclo)
        for item in list(self.selected_items):
            item.set_selected(False)
    
    def _rotate_selected(self):
        """Ruota di 90 gradi in senso orario tutte le foto selezionate.

        L'orientamento viene salvato nell'archivio di OffGallery: i file
        fotografici non vengono toccati in alcun modo. L'effetto si vede
        subito in gallery, la selezione resta.
        """
        selected = self.get_selected_images()
        if not selected:
            return

        db_manager = None
        try:
            config = self._load_config()
            if not config:
                QMessageBox.warning(self, t("gallery.rotate.error_title"),
                                    t("gallery.rotate.no_config"))
                return

            from db_manager_new import DatabaseManager
            db_manager = DatabaseManager(config['paths']['database'])

            # Un solo collegamento all'archivio per tutta la selezione
            ruotate = 0
            for card in selected:
                if card.rotate_90_cw(db_manager):
                    ruotate += 1

            falliti = len(selected) - ruotate
            if falliti:
                logger.warning(f"Rotazione: {ruotate} riuscite, {falliti} fallite")
                QMessageBox.warning(
                    self, t("gallery.rotate.error_title"),
                    t("gallery.rotate.partial", ok=ruotate, ko=falliti)
                )
            else:
                logger.info(f"Rotazione applicata a {ruotate} foto")

        except Exception as e:
            logger.error(f"Rotazione selezione fallita: {e}", exc_info=True)
            QMessageBox.warning(self, t("gallery.rotate.error_title"),
                                t("gallery.rotate.failed", error=str(e)))
        finally:
            if db_manager:
                try:
                    db_manager.close()
                except Exception as e:
                    logger.warning(f"Chiusura archivio dopo rotazione fallita: {e}",
                                   exc_info=True)

    def _reload_sync_states_from_db(self):
        """Ricarica sync_state dal database per tutti i current_results"""
        try:
            config = self._load_config()
            if not config:
                return
            
            from db_manager_new import DatabaseManager
            db_manager = DatabaseManager(config['paths']['database'])
            
            # Ricarica sync_state per tutte le immagini
            for image_data in self.current_results:
                image_id = image_data.get('id')
                if image_id:
                    db_manager.cursor.execute(
                        "SELECT sync_state FROM images WHERE id = ?",
                        (image_id,)
                    )
                    row = db_manager.cursor.fetchone()
                    if row:
                        image_data['sync_state'] = row[0]
            
            db_manager.close()
        except Exception as e:
            print(f"Errore reload sync_states: {e}")
    
    def _update_sync_states_batch(self, updates_batch):
        """Aggiorna sync_state nel DB per batch di immagini"""
        try:
            config = self._load_config()
            if not config:
                return
            
            from db_manager_new import DatabaseManager
            db_manager = DatabaseManager(config['paths']['database'])
            
            # Aggiorna DB
            for image_id, new_state in updates_batch:
                db_manager.cursor.execute(
                    "UPDATE images SET sync_state = ? WHERE id = ?",
                    (new_state, image_id)
                )
            
            db_manager.conn.commit()
            db_manager.close()
            
        except Exception as e:
            print(f"Errore aggiornamento DB sync_states: {e}")
    
    def _refresh_gallery_sync_states(self):
        """Aggiorna indicatori sync state nelle card gallery"""
        try:
            # Aggiorna tutte le card con i nuovi sync_state
            for card in self.cards:
                # Trova i dati aggiornati in current_results
                for image_data in self.current_results:
                    if image_data['id'] == card.image_id:
                        # Aggiorna sync_state nella card
                        new_sync_state = image_data.get('sync_state', 'NO_XMP')
                        card.update_sync_state(new_sync_state)
                        break
            
        except Exception as e:
            print(f"Errore refresh gallery sync states: {e}")

   
    def find_similar(self, item):
        """Trova immagini simili con DINOv2"""
        try:
            config = self._load_config()
            if not config:
                return

            default_threshold = config.get('embedding', {}).get('models', {}).get('dinov2', {}).get('similarity_threshold', 0.3)
            default_max = config.get('similarity', {}).get('max_results', 20)

            # Dialog parametri ricerca
            dlg = QDialog(self)
            dlg.setWindowTitle(t("gallery.dialog.dinov2_params_title"))
            apply_popup_style(dlg)
            form = QFormLayout(dlg)
            form.setContentsMargins(16, 16, 16, 16)
            form.setSpacing(12)

            spin_threshold = QDoubleSpinBox()
            spin_threshold.setRange(0.0, 1.0)
            spin_threshold.setSingleStep(0.05)
            spin_threshold.setDecimals(2)
            spin_threshold.setValue(default_threshold)
            spin_threshold.setToolTip(t("gallery.dialog.dinov2_threshold_tooltip"))
            form.addRow(t("gallery.dialog.dinov2_threshold_label"), spin_threshold)

            spin_max = QSpinBox()
            spin_max.setRange(1, 1000)
            spin_max.setValue(default_max)
            spin_max.setToolTip(t("gallery.dialog.dinov2_max_tooltip"))
            form.addRow(t("gallery.dialog.dinov2_max_label"), spin_max)

            chk_session = QCheckBox()
            chk_session.setChecked(False)
            chk_session.setToolTip(t("gallery.dialog.dinov2_session_tooltip"))
            form.addRow(t("gallery.dialog.dinov2_session_label"), chk_session)

            spin_minutes = QSpinBox()
            spin_minutes.setRange(1, 1440)
            spin_minutes.setValue(60)
            spin_minutes.setEnabled(False)
            spin_minutes.setToolTip(t("gallery.dialog.dinov2_session_minutes_tooltip"))
            form.addRow(t("gallery.dialog.dinov2_session_minutes_label"), spin_minutes)

            chk_session.toggled.connect(spin_minutes.setEnabled)

            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
            buttons.accepted.connect(dlg.accept)
            buttons.rejected.connect(dlg.reject)
            form.addRow(buttons)

            if dlg.exec() != QDialog.DialogCode.Accepted:
                return

            threshold = spin_threshold.value()
            max_results = spin_max.value()
            filter_session = chk_session.isChecked()
            session_minutes = spin_minutes.value()

            progress = QProgressDialog(self)
            progress.setWindowTitle(t("gallery.progress.similar_title"))
            progress.setLabelText(t("gallery.progress.similar_loading"))
            progress.setCancelButtonText(t("gallery.progress.cancel"))
            progress.setMinimumWidth(400)
            progress.setMinimumDuration(0)
            progress.setRange(0, 0)
            progress.setWindowModality(Qt.WindowModality.WindowModal)
            apply_popup_style(progress)
            progress.show()
            QApplication.processEvents()
        
            from db_manager_new import DatabaseManager
            import numpy as np
            import pickle
        
            db_manager = DatabaseManager(config['paths']['database'])
        
            ref_id = item.image_id
            db_manager.cursor.execute(
                "SELECT dinov2_embedding FROM images WHERE id = ?", (ref_id,)
            )
            row = db_manager.cursor.fetchone()

            if not row or not row[0]:
                progress.close()
                QMessageBox.warning(self, t("gallery.msg.error_title"), t("gallery.msg.no_dinov2"))
                db_manager.close()
                return

            # Data di riferimento già disponibile nella card (evita seconda query e problemi di parsing)
            ref_date_str = (item.image_data.get('datetime_original')
                            or item.image_data.get('datetime_digitized')
                            or item.image_data.get('datetime_modified'))
            ref_dt = _parse_db_datetime(ref_date_str)
            import logging as _logging; _logging.getLogger(__name__).debug(f"Filtro sessione — data riferimento raw: {ref_date_str!r} → parsed: {ref_dt}")

            # Se il filtro sessione è attivo ma la foto di riferimento non ha data → avviso e annulla filtro
            if filter_session and ref_dt is None:
                QMessageBox.warning(self, t("gallery.msg.error_title"), t("gallery.msg.no_ref_date"))
                filter_session = False

            try:
                # Deserializzazione corretta: raw float32 bytes (768 float = 3072 bytes)
                # oppure pickle (formato legacy)
                emb_raw = row[0]
                if isinstance(emb_raw, bytes) and len(emb_raw) == 3072:
                    ref_embedding = np.frombuffer(emb_raw, dtype=np.float32)
                else:
                    try:
                        ref_embedding = np.frombuffer(emb_raw, dtype=np.float32)
                        if ref_embedding.shape[0] != 768:
                            ref_embedding = pickle.loads(emb_raw)
                    except Exception:
                        ref_embedding = pickle.loads(emb_raw)
            except Exception as e:
                logger.error(f"Errore deserializzazione embedding riferimento: {e}")
                progress.close()
                db_manager.close()
                return

            ref_norm = ref_embedding / np.linalg.norm(ref_embedding)
            session_delta = timedelta(minutes=session_minutes) if filter_session else None

            progress.setLabelText(t("gallery.progress.similar_comparing"))
            QApplication.processEvents()

            db_manager.cursor.execute(
                "SELECT * FROM images WHERE dinov2_embedding IS NOT NULL",
                ()
            )
            columns = [desc[0] for desc in db_manager.cursor.description]
            all_rows = db_manager.cursor.fetchall()

            progress.setRange(0, len(all_rows))
            progress.setLabelText(t("gallery.progress.similar_analysis", n=len(all_rows)))

            results = []
            for i, row in enumerate(all_rows):
                if progress.wasCanceled():
                    db_manager.close()
                    return

                progress.setValue(i)
                QApplication.processEvents()

                image_data = dict(zip(columns, row))
                emb_blob = image_data.get('dinov2_embedding')

                if not emb_blob:
                    continue

                # Filtro sessione: scarta foto senza data o fuori finestra temporale
                if session_delta is not None:
                    img_date_str = (image_data.get('datetime_original')
                                    or image_data.get('datetime_digitized')
                                    or image_data.get('datetime_modified'))
                    img_dt = _parse_db_datetime(img_date_str)
                    if img_dt is None or abs((img_dt - ref_dt).total_seconds()) > session_delta.total_seconds():
                        continue

                try:
                    # Deserializzazione corretta: raw float32 bytes (formato nuovo)
                    # oppure pickle (formato legacy)
                    if isinstance(emb_blob, bytes) and len(emb_blob) == 3072:
                        img_embedding = np.frombuffer(emb_blob, dtype=np.float32)
                    else:
                        try:
                            img_embedding = np.frombuffer(emb_blob, dtype=np.float32)
                            if img_embedding.shape[0] != 768:
                                img_embedding = pickle.loads(emb_blob)
                        except Exception:
                            img_embedding = pickle.loads(emb_blob)
                    img_norm = img_embedding / np.linalg.norm(img_embedding)
                    similarity = float(np.dot(ref_norm, img_norm))

                    if similarity >= threshold:
                        image_data['similarity_score'] = similarity
                        results.append(image_data)
                except Exception as e:
                    logger.debug(f"Errore deserializzazione embedding DINOv2: {e}")
                    continue
                
            
            progress.close()
            db_manager.close()
            
            results.sort(key=lambda x: x['similarity_score'], reverse=True)
            results = results[:max_results]
            
            if results:
                self.display_results(results)
                if self.parent_window:
                    self.parent_window.update_status(t("gallery.status.similar_found", n=len(results)))
            else:
                QMessageBox.information(self, t("gallery.msg.result_title"), t("gallery.msg.no_similar", threshold=threshold))
        
        except Exception as e:
            QMessageBox.critical(self, t("gallery.msg.critical_title"), t("gallery.msg.similar_error", error=e))
            import traceback
            traceback.print_exc()

    def run_bioclip_batch(self, items):
        """Esegui BioCLIP su batch di immagini"""
        try:
            config = self._load_config()
            if not config:
                return
            
            # NOTA: Rimuovo controllo flag enabled - gallery permette sempre BioCLIP
            
            progress = QProgressDialog(self)
            progress.setWindowTitle(t("gallery.progress.bioclip_title"))
            progress.setLabelText(t("gallery.progress.bioclip_loading"))
            progress.setCancelButtonText(t("gallery.progress.cancel"))
            progress.setMinimumWidth(450)
            progress.setMinimumDuration(0)
            progress.setRange(0, len(items) + 1)
            progress.setValue(0)
            progress.setWindowModality(Qt.WindowModality.WindowModal)
            apply_popup_style(progress)
            progress.show()
            
            for _ in range(5):
                QApplication.processEvents()
            
            from db_manager_new import DatabaseManager

            if self.ai_models and 'embedding_generator' in self.ai_models:
                embedding_gen = self.ai_models['embedding_generator']
            else:
                from embedding_generator import EmbeddingGenerator
                if self.ai_models and 'embedding_generator' in self.ai_models:
                    embedding_gen = self.ai_models['embedding_generator']
                else:
                    embedding_gen = EmbeddingGenerator(config, initialization_mode='bioclip_only')  
            db_manager = DatabaseManager(config['paths']['database'])
            
            progress.setValue(1)
            QApplication.processEvents()
            
            updated = 0
            not_found = 0
            bio_results = []  # riepilogo per messaggio finale
            for i, item in enumerate(items):
                if progress.wasCanceled():
                    break

                progress.setValue(i + 1)
                progress.setLabelText(t("gallery.progress.bioclip_classify", filename=item.image_data.get('filename', ''), i=i+1, total=len(items)))
                QApplication.processEvents()

                filepath = Path(item.image_data.get('filepath', ''))
                if not filepath.exists():
                    continue

                flat_tags, taxonomy = embedding_gen.generate_bioclip_tags(filepath)

                if taxonomy:
                    # Salva tassonomia BioCLIP nel campo dedicato
                    taxonomy_json = json.dumps(taxonomy, ensure_ascii=False)
                    db_manager.cursor.execute(
                        "UPDATE images SET bioclip_taxonomy = ? WHERE id = ?",
                        (taxonomy_json, item.image_id)
                    )

                    # Rimuovi eventuali vecchi tag BioCLIP dal campo tags
                    bioclip_prefixes = ("Specie: ", "Genere: ", "Famiglia: ", "Confidenza: ", "Nome comune: ")
                    existing_tags = []
                    if 'tags' in item.image_data and item.image_data['tags']:
                        try:
                            existing_tags = json.loads(item.image_data['tags'])
                        except Exception as e:
                            logger.debug(f"Parsing tags BioCLIP fallito: {e}")
                            existing_tags = []

                    clean_tags = [t for t in existing_tags if not any(t.startswith(p) for p in bioclip_prefixes)]
                    if clean_tags != existing_tags:
                        clean_json = json.dumps(clean_tags, ensure_ascii=False) if clean_tags else None
                        db_manager.cursor.execute(
                            "UPDATE images SET tags = ? WHERE id = ?",
                            (clean_json, item.image_id)
                        )
                        item.image_data['tags'] = clean_json or '[]'

                    db_manager.conn.commit()
                    item.image_data['bioclip_taxonomy'] = taxonomy_json
                    updated += 1

                    # Estrai nome specie per riepilogo
                    genus = taxonomy[5] if len(taxonomy) > 5 else ''
                    species_ep = taxonomy[6] if len(taxonomy) > 6 else ''
                    species_name = f"{genus} {species_ep}".strip() if genus else ''
                    bio_results.append(f"✅ {item.image_data.get('filename', '')}: {species_name or t('gallery.bio.class_found')}")
                else:
                    not_found += 1
                    bio_results.append(f"❌ {item.image_data.get('filename', '')}: {t('gallery.bio.no_species')}")

            progress.setValue(len(items) + 1)
            db_manager.close()

            # Invalida cache tooltip prima del refresh
            for item in items:
                if hasattr(item, '_invalidate_tooltip_cache'):
                    item._invalidate_tooltip_cache()

            self._refresh_cards(items)

            if self.parent_window:
                self.parent_window.update_status(t("gallery.status.bioclip_done", updated=updated, not_found=not_found))

            # Mostra riepilogo risultati con dialog scrollabile
            from PyQt6.QtWidgets import QDialog, QVBoxLayout, QLabel, QTextEdit, QDialogButtonBox
            dlg = QDialog(self)
            dlg.setWindowTitle(t("gallery.dialog.bioclip_results"))
            dlg.setMinimumWidth(500)
            dlg.setMaximumHeight(500)
            layout = QVBoxLayout(dlg)
            header = QLabel(t("gallery.label.bioclip_summary", updated=updated, not_found=not_found))
            header.setStyleSheet("font-weight: bold; font-size: 13px; margin-bottom: 6px;")
            layout.addWidget(header)
            text = QTextEdit()
            text.setReadOnly(True)
            text.setPlainText("\n".join(bio_results))
            layout.addWidget(text)
            btn = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
            btn.accepted.connect(dlg.accept)
            layout.addWidget(btn)
            apply_popup_style(dlg)
            dlg.exec()

        except Exception as e:
            QMessageBox.critical(self, t("gallery.msg.bioclip_error_title"), t("gallery.msg.bioclip_error", error=e))
            import traceback
            traceback.print_exc()

    def run_llm_tagging_batch(self, items):
        """Esegui generazione AI (tag e/o descrizione) su batch di immagini"""
        try:
            config = self._load_config()
            if not config:
                return
            
            llm_config = config.get('embedding', {}).get('models', {}).get('llm_vision', {})
            
            
            dialog = LLMTagDialog(items, parent=self, num_images=len(items), config=config)
            if not dialog.exec():
                return

            # Ottieni selezioni come dizionario
            gen_options = dialog.get_mode()
            if not dialog.has_selection():
                return  # Nessuna selezione

            # Salva impostazioni dialog in config per il prossimo utilizzo (Fix 4)
            try:
                import yaml as _yaml_gc
                cfg_path = str(self.config_path)
                cfg = _yaml_gc.safe_load(open(cfg_path, encoding='utf-8').read()) or {}
                cfg['gallery_llm_dialog'] = {
                    'gen_title':       gen_options.get('title', True),
                    'gen_tags':        gen_options.get('tags', True),
                    'gen_description': gen_options.get('description', True),
                    'max_tags':        gen_options.get('max_tags', 10),
                    'max_words_desc':  gen_options.get('max_words_desc', 100),
                    'max_title_words': gen_options.get('max_title_words', 5),
                }
                # Aggiorna anche preset PromptContext se cambiato
                chosen_preset = gen_options.get('preset_id', '')
                cfg.setdefault('prompt_context', {})['active_preset'] = chosen_preset
                cfg['prompt_context']['enabled'] = True
                with open(cfg_path, 'w', encoding='utf-8') as f:
                    _yaml_gc.dump(cfg, f, allow_unicode=True, default_flow_style=False,
                                  sort_keys=False)
            except Exception as e:
                logger.warning(f"Errore salvataggio impostazioni gallery dialog: {e}")

            # Propaga preset a runtime all'EmbeddingGenerator se cambiato
            chosen_preset = gen_options.get('preset_id', '')
            current_preset = config.get('prompt_context', {}).get('active_preset', '')
            if chosen_preset != current_preset:
                if self.ai_models and 'embedding_generator' in self.ai_models:
                    emb = self.ai_models['embedding_generator']
                    if hasattr(emb, 'prompt_context_plugin') and emb.prompt_context_plugin:
                        try:
                            emb.prompt_context_plugin.set_active_preset(chosen_preset)
                        except Exception:
                            pass

            # Costruisci testo per titolo progress
            selected = []
            if gen_options.get('title'): selected.append(t('gallery.progress.field_title'))
            if gen_options.get('tags'): selected.append(t('gallery.progress.field_tags'))
            if gen_options.get('description'): selected.append(t('gallery.progress.field_desc'))
            mode_text = ' + '.join(selected)

            progress = QProgressDialog(self)
            progress.setWindowTitle(t("gallery.progress.llm_title", mode_text=mode_text))
            progress.setLabelText(t("gallery.progress.llm_connecting", model=llm_config.get('model', 'qwen3-vl:8b-instruct-q4_K_M')))
            progress.setCancelButtonText(t("gallery.progress.cancel"))
            progress.setMinimumWidth(450)
            progress.setMinimumDuration(0)
            progress.setRange(0, len(items) + 1)
            progress.setValue(0)
            progress.setWindowModality(Qt.WindowModality.WindowModal)
            apply_popup_style(progress)
            progress.show()

            for _ in range(5):
                QApplication.processEvents()
            
            from db_manager_new import DatabaseManager

            if self.ai_models and 'embedding_generator' in self.ai_models:
                embedding_gen = self.ai_models['embedding_generator']
            else:
                from embedding_generator import EmbeddingGenerator
                if self.ai_models and 'embedding_generator' in self.ai_models:
                    embedding_gen = self.ai_models['embedding_generator']
                else:
                    embedding_gen = EmbeddingGenerator(config, initialization_mode='llm_only')
            db_manager = DatabaseManager(config['paths']['database'])
            
            progress.setValue(1)
            QApplication.processEvents()
            
            # Il lavoro lento passa a un thread separato: la chiamata al modello
            # dura 40-50 secondi per immagine e nel thread della finestra la
            # bloccherebbe per tutto quel tempo. Le scritture sul database
            # restano qui, nel thread principale.
            from gui.llm_worker import LLMWorkerThread

            self._llm_state = {
                'items': items,
                'db_manager': db_manager,
                'progress': progress,
                'updated_title': 0,
                'updated_tags': 0,
                'updated_desc': 0,
                'skipped': 0,
            }

            worker = LLMWorkerThread(
                items=items,
                embedding_gen=embedding_gen,
                config=config,
                db_path=config['paths']['database'],
                gen_options=gen_options,
                parent=self,
            )
            self._llm_worker = worker

            worker.progress.connect(self._on_llm_progress)
            worker.context_ready.connect(self._on_llm_context)
            worker.result_ready.connect(self._on_llm_result)
            worker.item_skipped.connect(self._on_llm_skipped)
            worker.finished_all.connect(self._on_llm_finished)
            worker.error.connect(self._on_llm_error)
            progress.canceled.connect(worker.cancel)

            worker.start()

        except Exception as e:
            QMessageBox.critical(self, t("gallery.msg.llm_error_title"), t("gallery.msg.llm_error", error=e))
            logger.error("Errore avvio generazione AI: %s", e, exc_info=True)

    # ── generazione AI: risposte dal thread di lavoro ────────────────────────

    def _on_llm_progress(self, i: int, total: int, filename: str):
        """Nuova immagine in lavorazione."""
        st = getattr(self, '_llm_state', None)
        if not st:
            return
        st['progress'].setValue(i + 1)
        st['progress'].setLabelText(
            t("gallery.progress.llm_analyzing", filename=filename, i=i + 1, total=total)
        )

    def _on_llm_context(self, i: int, filename: str, info: str):
        """Contesto raccolto: si sa cosa raffigura l'immagine, prima di chiedere al modello."""
        st = getattr(self, '_llm_state', None)
        if not st:
            return
        if info:
            ctx_info = t("gallery.label.context", info=info)
        else:
            ctx_info = t("gallery.label.context_none")
        st['progress'].setLabelText(
            t("gallery.progress.llm_generating", filename=filename, ctx_info=ctx_info,
              i=i + 1, total=len(st['items']))
        )

    def _on_llm_result(self, i: int, result: dict):
        """Risultato pronto: si salva qui, nel thread principale, una immagine per volta."""
        st = getattr(self, '_llm_state', None)
        if not st:
            return
        try:
            item = st['items'][i]
        except IndexError:
            logger.warning("Risultato per un'immagine fuori elenco (indice %d)", i)
            return

        db_manager = st['db_manager']
        bioclip_context = result.get('_bioclip_context')

        try:
            if result.get('title'):
                db_manager.cursor.execute(
                    "UPDATE images SET title = ? WHERE id = ?",
                    (result['title'], item.image_id)
                )
                item.image_data['title'] = result['title']
                st['updated_title'] += 1

            if result.get('tags'):
                existing_tags = []
                if item.image_data.get('llm_tags'):
                    try:
                        existing_tags = json.loads(item.image_data['llm_tags'])
                    except Exception:
                        existing_tags = []

                # Merge: unione senza duplicati, poi normalize con nome scientifico
                existing_lower = {tg.lower() for tg in existing_tags}
                merged = list(existing_tags) + [
                    tag for tag in result['tags'] if tag.lower() not in existing_lower
                ]
                final_tags = normalize_tags(merged, scientific_name=bioclip_context or None)
                tags_json = json.dumps(final_tags, ensure_ascii=False)

                db_manager.cursor.execute(
                    "UPDATE images SET llm_tags = ? WHERE id = ?",
                    (tags_json, item.image_id)
                )
                item.image_data['llm_tags'] = tags_json
                st['updated_tags'] += 1

            if result.get('description'):
                db_manager.cursor.execute(
                    "UPDATE images SET description = ? WHERE id = ?",
                    (result['description'], item.image_id)
                )
                item.image_data['description'] = result['description']
                st['updated_desc'] += 1

            db_manager.conn.commit()

        except Exception as e:
            logger.error("Salvataggio fallito per %s: %s",
                         item.image_data.get('filename', '?'), e, exc_info=True)

    def _on_llm_skipped(self, i: int, motivo: str):
        """Immagine saltata: si annota e si prosegue."""
        st = getattr(self, '_llm_state', None)
        if not st:
            return
        st['skipped'] += 1
        try:
            nome = st['items'][i].image_data.get('filename', '?')
        except IndexError:
            nome = '?'
        logger.info("Immagine saltata (%s): %s", nome, motivo)

    def _on_llm_error(self, messaggio: str):
        """Errore che ha interrotto tutto il lavoro."""
        self._chiudi_generazione_llm()
        QMessageBox.critical(
            self, t("gallery.msg.llm_error_title"),
            t("gallery.msg.llm_error", error=messaggio)
        )

    def _on_llm_finished(self, annullato: bool):
        """Lavoro concluso: si aggiorna la gallery e si tira le somme."""
        st = getattr(self, '_llm_state', None)
        if not st:
            return
        items = st['items']
        st['progress'].setValue(len(items) + 1)

        # Tooltip delle card elaborate
        for item in items:
            for card in self.cards:
                if hasattr(card, 'image_id') and card.image_id == item.image_id:
                    card.image_data.update(item.image_data)
                    if hasattr(card, '_invalidate_tooltip_cache'):
                        card._invalidate_tooltip_cache()
                    break

        self._refresh_cards(items)

        updated_cards = [c for c in self.cards
                         if any(c.image_id == item.image_id for item in items)]
        if updated_cards:
            QTimer.singleShot(100, lambda: refresh_xmp_badges(updated_cards, "llm_generation"))

        status_parts = []
        if st['updated_title'] > 0:
            status_parts.append(t("gallery.status.titles", n=st['updated_title']))
        if st['updated_tags'] > 0:
            status_parts.append(f"{st['updated_tags']} tag")
        if st['updated_desc'] > 0:
            status_parts.append(t("gallery.status.descs", n=st['updated_desc']))

        if self.parent_window and status_parts:
            testo = t("gallery.status.ai_generated", parts=', '.join(status_parts))
            if annullato:
                testo = t("gallery.status.ai_canceled", parts=testo)
            self.parent_window.update_status(testo)

        self._chiudi_generazione_llm()

    def _chiudi_generazione_llm(self):
        """Chiude database e finestra di avanzamento, e libera il thread."""
        st = getattr(self, '_llm_state', None)
        if st:
            try:
                st['db_manager'].close()
            except Exception as e:
                logger.debug("Chiusura database fallita: %s", e)
            try:
                st['progress'].close()
            except Exception as e:
                logger.debug("Chiusura finestra avanzamento fallita: %s", e)
        self._llm_state = None

        worker = getattr(self, '_llm_worker', None)
        if worker is not None:
            # Attende che il thread finisca davvero prima di lasciarlo andare:
            # un QThread distrutto mentre e' in esecuzione fa cadere il programma.
            if worker.isRunning():
                worker.wait(60000)
            worker.deleteLater()
        self._llm_worker = None

    def add_user_tags_to_images(self, items, new_tags):
        try:
            config = self._load_config()
            if not config:
                return
            
            from db_manager_new import DatabaseManager
            db_manager = DatabaseManager(config['paths']['database'])
            
            for item in items:
                # Ottieni tag esistenti unificati
                existing_tags = []
                if 'tags' in item.image_data and item.image_data['tags']:
                    try:
                        existing_tags = json.loads(item.image_data['tags'])
                    except Exception as e:
                        logger.debug(f"Parsing tags merge fallito: {e}")
                        existing_tags = []

                _seen = {t.lower() for t in existing_tags}
                merged = list(existing_tags)
                for t in new_tags:
                    if t.lower() not in _seen:
                        merged.append(t)
                        _seen.add(t.lower())
                tags_json = json.dumps(merged, ensure_ascii=False)

                db_manager.cursor.execute(
                    "UPDATE images SET tags = ? WHERE id = ?",
                    (tags_json, item.image_id)
                )
                item.image_data['tags'] = tags_json
            
            db_manager.conn.commit()
            db_manager.close()

            # Invalida cache tooltip prima del refresh
            for item in items:
                if hasattr(item, '_invalidate_tooltip_cache'):
                    item._invalidate_tooltip_cache()

            self._refresh_cards(items)

            if self.parent_window:
                self.parent_window.update_status(t("gallery.status.tags_added", n=len(items)))

        except Exception as e:
            QMessageBox.critical(self, t("gallery.msg.add_tags_error_title"), t("gallery.msg.add_tags_error", error=e))

    def remove_user_tags_from_images(self, items, tags_to_remove):
        try:
            config = self._load_config()
            if not config:
                return
            
            from db_manager_new import DatabaseManager
            db_manager = DatabaseManager(config['paths']['database'])
            
            for item in items:
                # Ottieni tag esistenti unificati
                existing_tags = []
                if 'tags' in item.image_data and item.image_data['tags']:
                    try:
                        existing_tags = json.loads(item.image_data['tags'])
                    except:
                        existing_tags = []
                
                filtered = [t for t in existing_tags if t not in tags_to_remove]
                tags_json = json.dumps(filtered, ensure_ascii=False) if filtered else None
                
                db_manager.cursor.execute(
                    "UPDATE images SET tags = ? WHERE id = ?",
                    (tags_json, item.image_id)
                )
                item.image_data['tags'] = tags_json
            
            db_manager.conn.commit()
            db_manager.close()

            # Invalida cache tooltip prima del refresh
            for item in items:
                if hasattr(item, '_invalidate_tooltip_cache'):
                    item._invalidate_tooltip_cache()

            self._refresh_cards(items)
            self._update_selection_ui()

            if self.parent_window:
                self.parent_window.update_status(t("gallery.status.tags_removed", n=len(items)))

        except Exception as e:
            QMessageBox.critical(self, t("gallery.msg.remove_tags_error_title"), t("gallery.msg.remove_tags_error", error=e))

    def clear_ai_descriptions(self, items):
        """Rimuove descrizioni AI da immagini"""
        try:
            config = self._load_config()
            if not config:
                return

            from db_manager_new import DatabaseManager
            db_manager = DatabaseManager(config['paths']['database'])

            for item in items:
                db_manager.cursor.execute(
                    "UPDATE images SET description = NULL WHERE id = ?",
                    (item.image_id,)
                )
                item.image_data['description'] = None

            db_manager.conn.commit()
            db_manager.close()

            # Invalida cache tooltip prima del refresh
            for item in items:
                if hasattr(item, '_invalidate_tooltip_cache'):
                    item._invalidate_tooltip_cache()

            self._refresh_cards(items)

            if self.parent_window:
                self.parent_window.update_status(t("gallery.status.descs_removed", n=len(items)))

        except Exception as e:
            QMessageBox.critical(self, t("gallery.msg.clear_desc_error_title"), t("gallery.msg.clear_desc_error", error=e))

    def _refresh_cards(self, items):
        """Ricrea le card aggiornate - Fix: mantiene posizione nel layout"""
        updates = []
        for item in items:
            for i, card in enumerate(self.cards):
                if card.image_id == item.image_id:
                    # Trova posizione nel layout (può differire da self.cards)
                    layout_pos = -1
                    for li in range(self.flow_layout.count()):
                        layout_item = self.flow_layout.itemAt(li)
                        if layout_item and layout_item.widget() == card:
                            layout_pos = li
                            break
                    updates.append((i, layout_pos, item.image_data, card.is_selected()))
                    break

        # Ordina per layout_pos decrescente per evitare shift degli indici
        updates.sort(key=lambda x: x[1], reverse=True)

        # Approccio sicuro: aggiorna le card interessate
        for idx, layout_pos, image_data, was_selected in updates:
            old_card = self.cards[idx]
            if old_card in self.selected_items:
                self.selected_items.remove(old_card)

            # Rimuovi widget dal layout usando API corrette
            self.flow_layout.removeWidget(old_card)
            old_card.setParent(None)
            old_card.deleteLater()

            # Crea nuova card con parent=self per mantenere riferimento _gallery
            new_card = ImageCard(image_data, parent=self)
            new_card.selection_changed.connect(self._on_item_selection_changed)
            new_card.find_similar_requested.connect(self.find_similar)
            new_card.bioclip_requested.connect(self.run_bioclip_batch)
            new_card.llm_tagging_requested.connect(self.run_llm_tagging_batch)
            # Connetti segnali XMP Sync

            # Aggiorna riferimenti
            self.cards[idx] = new_card

            # FIXED: Inserisci alla stessa posizione nel layout invece di appendere
            if layout_pos >= 0:
                self.flow_layout.insertWidget(layout_pos, new_card)
            else:
                self.flow_layout.addWidget(new_card)

            if was_selected:
                new_card.set_selected(True)
                # NON aggiungere manualmente - set_selected emette segnale che lo fa

        self._do_relayout()
    
    def _load_config(self):
        try:
            # Forziamo il controllo: se config_path non è un path o stringa, resetta al default
            if not isinstance(self.config_path, (str, Path)):
                 self.config_path = Path('config_new.yaml')
             
            with open(self.config_path, 'r', encoding='utf-8') as f:
                return yaml.safe_load(f)
        except Exception as e:
            # Il problema è qui: se 'self' è in uno stato inconsistente, QMessageBox fallisce
            import logging
            logging.getLogger(__name__).error(f"Errore caricamento config da {self.config_path}: {e}")
            return None


    def on_activated(self):
        pass


    
    def add_unified_tags_to_images(self, items, new_tags):
        """Aggiunge tag alla lista unificata delle immagini"""
        if not items or not new_tags:
            return
            
        try:
            config = self._load_config()
            if not config:
                return
            
            from db_manager_new import DatabaseManager
            db_manager = DatabaseManager(config['paths']['database'])
            
            for item in items:
                # Ottieni tag esistenti unificati
                current_tags = item.get_unified_tags() if hasattr(item, 'get_unified_tags') else []
                
                # Aggiungi nuovi tag evitando duplicati (case-insensitive)
                _seen = {t.lower() for t in current_tags}
                updated_tags = list(current_tags)
                for t in new_tags:
                    if t.lower() not in _seen:
                        updated_tags.append(t)
                        _seen.add(t.lower())
                
                # Aggiorna database
                tags_json = json.dumps(updated_tags, ensure_ascii=False)
                db_manager.cursor.execute(
                    "UPDATE images SET tags = ? WHERE id = ?",
                    (tags_json, item.image_id)
                )
                
                # Aggiorna dati item
                item.image_data['tags'] = tags_json
                
            db_manager.conn.commit()
            db_manager.close()

            # Invalida cache tooltip prima del refresh
            for item in items:
                if hasattr(item, '_invalidate_tooltip_cache'):
                    item._invalidate_tooltip_cache()

            self._refresh_cards(items)

            if self.parent_window:
                self.parent_window.update_status(t("gallery.status.tags_added_batch", n_tags=len(new_tags), n_imgs=len(items)))

        except Exception as e:
            print(f"Errore aggiunta tag unificati: {e}")

    def remove_unified_tags_from_images(self, items, tags_to_remove):
        """Rimuove tag specifici dalla lista unificata delle immagini"""
        if not items or not tags_to_remove:
            return
            
        try:
            config = self._load_config()
            if not config:
                return
            
            from db_manager_new import DatabaseManager
            db_manager = DatabaseManager(config['paths']['database'])
            
            for item in items:
                # Ottieni tag esistenti unificati
                current_tags = item.get_unified_tags() if hasattr(item, 'get_unified_tags') else []
                
                # Rimuovi tag specificati
                updated_tags = [tag for tag in current_tags if tag not in tags_to_remove]
                
                # Aggiorna database
                tags_json = json.dumps(updated_tags, ensure_ascii=False) if updated_tags else None
                db_manager.cursor.execute(
                    "UPDATE images SET tags = ? WHERE id = ?",
                    (tags_json, item.image_id)
                )
                
                # Aggiorna dati item
                item.image_data['tags'] = tags_json
                
            db_manager.conn.commit()
            db_manager.close()

            # Invalida cache tooltip prima del refresh
            for item in items:
                if hasattr(item, '_invalidate_tooltip_cache'):
                    item._invalidate_tooltip_cache()

            self._refresh_cards(items)

            if self.parent_window:
                self.parent_window.update_status(t("gallery.status.tags_removed_batch", n_tags=len(tags_to_remove), n_imgs=len(items)))

        except Exception as e:
            print(f"Errore rimozione tag unificati: {e}")

    def reimport_image_metadata(self, image_id, filepath):
        """Reimporta metadati di un'immagine dopo modifica esterna usando sistema XMP esistente"""
        try:
            # Trova la card corrispondente 
            target_card = None
            for card in self.cards:
                if hasattr(card, 'image_id') and card.image_id == image_id:
                    target_card = card
                    break
            
            if not target_card:
                print(f"Card per immagine ID {image_id} non trovata")
                return
            
            # Usa il sistema XMP esistente per rilevare e sincronizzare le modifiche
            
            # Refresh stato XMP (rilegge da disco)
            target_card.refresh_xmp_state()
            
            # Se ci sono differenze, usa il sync automatico esistente
            if hasattr(target_card, 'xmp_state') and target_card.xmp_state:
                if 'OUT' in str(target_card.xmp_state) or 'DIRTY' in str(target_card.xmp_state):
                    # Attiva sincronizzazione automatica da XMP
                    target_card._import_from_xmp_with_refresh([target_card])
                    
                    if self.parent_window:
                        self.parent_window.update_status(t("gallery.status.xmp_synced", name=filepath.name))
                        self.parent_window.log_info(f"Reimportazione XMP completata: {filepath.name}")
                else:
                    if self.parent_window:
                        self.parent_window.log_info(f"Nessuna modifica XMP per {filepath.name}")
            
        except Exception as e:
            print(f"Errore reimport_image_metadata: {e}")
            if self.parent_window:
                self.parent_window.log_error(f"Errore reimport {filepath.name}: {e}")

    def _refresh_single_card(self, image_id):
        """Refresh di una singola card dopo reimport"""
        try:
            # Trova la card e refresh completo
            for card in self.cards:
                if hasattr(card, 'image_id') and card.image_id == image_id:
                    card.refresh_xmp_state()  # Aggiorna stato XMP
                    card.refresh_display()   # Aggiorna display
                    break
                        
        except Exception as e:
            print(f"Errore refresh single card: {e}")

