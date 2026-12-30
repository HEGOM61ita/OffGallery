"""
Search Tab - Ricerca semplificata
Campo unico con switch semantica/tag + filtri EXIF
CORRECTED: Fix ricerca semantica con embedding_generator corretto
"""

import os
import yaml
import sys
import logging
from pathlib import Path
import json
from i18n import t

logger = logging.getLogger(__name__)
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGroupBox,
    QLabel, QLineEdit, QPushButton, QCheckBox,
    QDoubleSpinBox, QSpinBox, QComboBox, QDateEdit,
    QRadioButton, QButtonGroup, QFrame, QSlider, QScrollArea,
    QMessageBox, QInputDialog, QDialog, QListWidget, QDialogButtonBox,
    QListWidgetItem, QProgressDialog
)
from PyQt6.QtCore import Qt, pyqtSignal, QDate, QCoreApplication, QThread

from utils.paths import get_app_dir, get_database_dir

# Importa la black box
from retrieval import ImageRetrieval
from gui.directory_dialog import DirectoryTreeWidget

import unicodedata
import re


class SearchWorker(QThread):
    """Esegue la ricerca in un thread separato per non bloccare la UI."""
    finished = pyqtSignal(list, int)   # (risultati, totale_candidati)
    error    = pyqtSignal(str)

    def __init__(self, config_path, embedding_gen, query_text, query_emb, mode,
                 filters_sql, filter_params, deep_search, min_threshold,
                 fuzzy, strictness, include_description, include_title, max_results):
        super().__init__()
        self.config_path      = config_path
        self.embedding_gen    = embedding_gen
        self.query_text       = query_text
        self.query_emb        = query_emb  # embedding testuale pre-calcolato sul thread UI
        self.mode             = mode
        self.filters_sql      = filters_sql
        self.filter_params    = filter_params
        self.deep_search      = deep_search
        self.min_threshold    = min_threshold
        self.fuzzy            = fuzzy
        self.strictness       = strictness
        self.include_description = include_description
        self.include_title    = include_title
        self.max_results      = max_results
        self._cancelled       = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        try:
            import yaml
            from db_manager_new import DatabaseManager
            from retrieval import ImageRetrieval

            with open(self.config_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)

            db_manager = DatabaseManager(config['paths']['database'])
            retriever = ImageRetrieval(db_manager, self.embedding_gen, config)

            results, total = retriever.search(
                query_text=self.query_text,
                query_emb=self.query_emb,
                mode=self.mode,
                filters_sql=self.filters_sql,
                filter_params=self.filter_params,
                deep_search=self.deep_search,
                min_threshold=self.min_threshold,
                fuzzy=self.fuzzy,
                strictness=self.strictness,
                include_description=self.include_description,
                include_title=self.include_title,
                max_results=self.max_results,
                cancel_flag=lambda: self._cancelled,
            )
            # Motivo di un eventuale risultato vuoto (es. SigLIP non installato):
            # serve alla UI per spiegare il perché invece di dire solo "0 risultati"
            self.empty_reason = getattr(retriever, 'last_empty_reason', None)
            if not self._cancelled:
                self.finished.emit(results, total)
        except Exception as e:
            import traceback
            self.error.emit(traceback.format_exc())

def normalize_it(text: str) -> str:
    """Normalizza il testo rimuovendo accenti e convertendo in minuscolo"""
    if not text:
        return ""
    return "".join(c for c in unicodedata.normalize('NFD', str(text).lower()) if unicodedata.category(c) != 'Mn')


def trigrams(word: str) -> set:
    if len(word) < 3:
        return {word}
    return {word[i:i+3] for i in range(len(word) - 2)}


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def fuzzy_score_word(term: str, token: str) -> float:
    if term == token:
        return 1.0

    t_norm = normalize_it(term)
    tok_norm = normalize_it(token)

    if t_norm == tok_norm:
        return 0.90

    if tok_norm.startswith(t_norm) or t_norm.startswith(tok_norm):
        return 0.80

    sim = jaccard(trigrams(t_norm), trigrams(tok_norm))

    if sim >= 0.75:
        return 0.75
    if sim >= 0.65:
        return 0.65
    if sim >= 0.55:
        return 0.55

    return 0.0



def fuzzy_score_term(term: str, tokens: list[str]) -> float:
    best = 0.0
    for token in tokens:
        score = fuzzy_score_word(term, token)
        if score > best:
            best = score
            if best >= 0.90:
                break
    return best



def partial_text_match_score(search_terms, tags, description):
    """Match parziale graduato 0.0 → 1.0"""
    matched = 0
    for term in search_terms:
        if (tags and any(term in tag for tag in tags)) or \
           (description and term in description):
            matched += 1
    return matched / len(search_terms) if search_terms else 0.0


class SearchTab(QWidget):
    """Tab ricerca semplificata"""
    
    search_executed = pyqtSignal(list)
    
    def __init__(self, parent=None, ai_models=None):
        super().__init__(parent)
        self.parent_window = parent
        self.ai_models = ai_models  # Modelli centralizzati
        self.config_path = self._get_config_path()
        self.config = {}
        
        # Controllo ricerca dinamica
        self.search_active = False
        self.search_cancelled = False
        self._search_worker = None

        # Filtri plugin dinamici: field_name → widget (QLineEdit o QComboBox)
        self._plugin_filter_widgets: dict = {}
        # Metadati filtro: field_name → dict con db_column, json_extract, enum_fields
        self._plugin_filter_meta: dict = {}
        # Manifest plugin con search_filters (ordinati per priority)
        self._plugin_filter_manifests: list = self._discover_plugin_filters()
        self._dir_widget = None

        self.init_ui()
        self.load_config_defaults()
        
        # Popola le combo box camera e lens dal database
        self.on_activated()
    
    def _get_config_path(self):
        """Trova config path come processing_tab"""
        app_dir = get_app_dir()
        possible_configs = [
            app_dir / 'config_new.yaml',
            Path.cwd() / 'config_new.yaml',
            Path.home() / '.offgallery' / 'config_new.yaml',
        ]

        for config_path in possible_configs:
            if config_path.exists():
                return str(config_path)

        return str(app_dir / 'config_new.yaml')

    def _discover_plugin_filters(self) -> list:
        """Scansiona manifest plugin e ritorna quelli con search_filters, ordinati per priority."""
        plugins_dir = get_app_dir() / 'plugins'
        found = []
        if not plugins_dir.is_dir():
            return found
        for manifest_path in sorted(plugins_dir.rglob('manifest.json')):
            try:
                with open(manifest_path, 'r', encoding='utf-8') as f:
                    manifest = json.load(f)
                if manifest.get('type') == 'standalone' and manifest.get('search_filters'):
                    found.append(manifest)
            except Exception:
                pass
        found.sort(key=lambda m: m.get('priority', 100))
        return found

    def _show_loading_popup(self, text):
        """Crea un pop-up di caricamento al centro con pulsante Stop."""
        from PyQt6.QtWidgets import QVBoxLayout, QHBoxLayout
        popup = QWidget(self)
        popup.setStyleSheet("""
            QWidget {
                background-color: #2c3e50;
                border: 2px solid #3498db;
                border-radius: 12px;
            }
        """)
        layout = QVBoxLayout(popup)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)

        lbl = QLabel(text)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet("color: #ecf0f1; font-weight: bold; font-size: 13px; background: transparent; border: none;")
        layout.addWidget(lbl)

        btn_stop = QPushButton("⛔ Stop")
        btn_stop.setStyleSheet("""
            QPushButton {
                background-color: #e74c3c;
                color: white;
                border: none;
                border-radius: 6px;
                padding: 4px 18px;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #c0392b; }
        """)
        btn_stop.clicked.connect(self.stop_search)
        btn_stop.clicked.connect(popup.deleteLater)
        layout.addWidget(btn_stop, alignment=Qt.AlignmentFlag.AlignCenter)

        popup.setFixedSize(240, 90)
        popup._label = lbl  # per aggiornare il testo dopo
        x = (self.width()  - popup.width())  // 2
        y = (self.height() - popup.height()) // 2
        popup.move(x, y)
        popup.raise_()
        popup.show()
        QCoreApplication.processEvents()
        return popup

    def _build_sql_filters(self):
        """
        Trasforma i widget della GUI in clausole SQL e parametri.
        Questa funzione è il ponte tra l'interfaccia e retrieval.py.
        """
        conditions = []
        params = []

        # --- DIRECTORY FILTER (ambito ricerca) ---
        # Il gruppo è spuntabile: se l'utente lo disattiva si aspetta di cercare
        # su tutto l'archivio, anche se dentro erano rimaste directory spuntate.
        if self._dir_widget is not None and self._dir_group.isChecked():
            selected_dirs = self._dir_widget.get_selected_dirs()
            if selected_dirs:
                dir_clauses = " OR ".join(["filepath LIKE ?" for _ in selected_dirs])
                conditions.append(f"({dir_clauses})")
                params.extend([d.rstrip(os.sep) + os.sep + "%" for d in selected_dirs])

        # --- CAMERA (Make + Model combinato) ---
        camera = self.camera_combo.currentText()
        if self.camera_combo.currentIndex() > 0 and camera:
            camera_parts = camera.split()
            if len(camera_parts) >= 2:
                possible_make = camera_parts[0]
                possible_model = " ".join(camera_parts[1:])
                conditions.append("(camera_model = ? OR (camera_make = ? AND camera_model = ?) OR (camera_make || ' ' || camera_model) = ?)")
                params.extend([camera, possible_make, possible_model, camera])
            else:
                conditions.append("camera_model = ?")
                params.append(camera)
        
        # --- LENS ---
        lens = self.lens_combo.currentText()
        if self.lens_combo.currentIndex() > 0 and lens:
            conditions.append("lens_model = ?")
            params.append(lens)
        
        # --- FILE TYPE ---
        filetype_idx = self.filetype_combo.currentIndex()
        if filetype_idx == 1:  # RAW only
            conditions.append("is_raw = 1")
        elif filetype_idx == 2:  # JPEG/PNG only
            conditions.append("(is_raw = 0 OR is_raw IS NULL)")
        
        # --- RAW FORMAT SPECIFICO ---
        raw_format_text = self.raw_format_combo.currentText()
        if self.raw_format_combo.currentIndex() > 0 and raw_format_text:
            current_index = self.raw_format_combo.currentIndex()
            raw_format_value = self.raw_format_combo.itemData(current_index)
            if raw_format_value:
                conditions.append("raw_format = ?")
                params.append(raw_format_value)
        
        # --- FOCAL LENGTH ---
        if self.focal_min.value() > 0:
            conditions.append("focal_length >= ?")
            params.append(self.focal_min.value())
        if self.focal_max.value() < 2000:
            conditions.append("focal_length <= ?")
            params.append(self.focal_max.value())
            
        # --- ISO ---
        if self.iso_min.value() > 0:
            conditions.append("iso >= ?")
            params.append(self.iso_min.value())
        if self.iso_max.value() < 204800:
            conditions.append("iso <= ?")
            params.append(self.iso_max.value())
            
        # --- APERTURA ---
        if self.aperture_min.value() > 0.0:
            conditions.append("aperture >= ?")
            params.append(self.aperture_min.value())
        if self.aperture_max.value() < 64.0:
            conditions.append("aperture <= ?")
            params.append(self.aperture_max.value())
            
        # --- FLASH ---
        flash_idx = self.flash_combo.currentIndex()
        if flash_idx == 1:  # Yes / Sì
            conditions.append("flash_used = 1")
        elif flash_idx == 2:  # No
            conditions.append("flash_used = 0")
            
        # --- EXPOSURE MODE ---
        exposure = self.exposure_combo.currentData()
        exposure_map = {"Auto": 0, "Manual": 1, "Aperture Priority": 2, "Shutter Priority": 3}
        if exposure in exposure_map:
            conditions.append("exposure_mode = ?")
            params.append(exposure_map[exposure])
            
        # --- FOCAL LENGTH 35mm ---
        if self.focal35_min.value() > 0:
            conditions.append("focal_length_35mm >= ?")
            params.append(self.focal35_min.value())
        if self.focal35_max.value() < 2000:
            conditions.append("focal_length_35mm <= ?")
            params.append(self.focal35_max.value())
            
        # --- EXPOSURE BIAS (EV) ---
        if self.ev_min.value() > -5.0:
            conditions.append("exposure_bias >= ?")
            params.append(self.ev_min.value())
        if self.ev_max.value() < 5.0:
            conditions.append("exposure_bias <= ?")
            params.append(self.ev_max.value())
            
        # --- ORIENTATION ---
        orientation = self.orientation_combo.currentData()
        if orientation == "Portrait":
            conditions.append("(orientation = 6 OR orientation = 8)")
        elif orientation == "Landscape":
            conditions.append("(orientation = 1 OR orientation IS NULL)")
        elif orientation == "Rotated":
            conditions.append("orientation = 3")
            
        # --- QUALITÀ (Aesthetic & Technical) ---
        if self.aesthetic_min.value() > 0.0:
            conditions.append("aesthetic_score >= ?")
            params.append(self.aesthetic_min.value())
        if self.aesthetic_max.value() < 10.0:
            conditions.append("aesthetic_score <= ?")
            params.append(self.aesthetic_max.value())
            
        if self.technical_min.value() > 0.0:
            conditions.append("technical_score >= ?")
            params.append(self.technical_min.value())
        if self.technical_max.value() < 100.0:
            conditions.append("technical_score <= ?")
            params.append(self.technical_max.value())

        # --- RATING (stelle) ---
        rating_min_value = self.rating_min.currentData()
        if rating_min_value and rating_min_value > 0:
            if rating_min_value == 5:
                # Esattamente 5 stelle
                conditions.append("lr_rating = ?")
                params.append(5)
            else:
                # Rating minimo
                conditions.append("lr_rating >= ?")
                params.append(rating_min_value)

        # --- COLOR LABEL ---
        color_label_value = self.color_label_filter.currentData()
        if color_label_value is not None:  # None = "Tutti", stringa vuota = "Senza colore"
            if color_label_value == "":
                # Senza colore
                conditions.append("(color_label IS NULL OR color_label = '')")
            else:
                # Colore specifico
                conditions.append("color_label = ?")
                params.append(color_label_value)

        # --- GPS ---
        gps_idx = self.gps_filter_combo.currentIndex()
        if gps_idx == 1:
            # Solo GPS: immagini con GPS nativo negli EXIF originali
            conditions.append("exif_json LIKE '%EXIF:GPSLatitude%'")
        elif gps_idx == 2:
            # No GPS: immagini senza GPS negli EXIF originali
            conditions.append("exif_json NOT LIKE '%EXIF:GPSLatitude%'")
        elif gps_idx == 3:
            # GPS modificato manualmente in gallery
            conditions.append("COALESCE(gps_modified, 0) = 1")

        # --- POSIZIONE (geo_hierarchy testo libero) ---
        loc_text = self.location_text_filter.currentText().strip()
        if loc_text:
            conditions.append("geo_hierarchy LIKE ?")
            params.append(f"%{loc_text}%")

        # --- COORDINATE APPROSSIMATE (raggio ~0.5°) ---
        try:
            lat_str = self.location_lat_filter.text().strip()
            lon_str = self.location_lon_filter.text().strip()
            if lat_str and lon_str:
                lat_v = float(lat_str)
                lon_v = float(lon_str)
                radius = 0.5
                conditions.append("gps_latitude BETWEEN ? AND ?")
                params.extend([lat_v - radius, lat_v + radius])
                conditions.append("gps_longitude BETWEEN ? AND ?")
                params.extend([lon_v - radius, lon_v + radius])
        except (ValueError, AttributeError):
            pass
            
        # --- BIANCO E NERO ---
        mono_idx = self.monochrome_combo.currentIndex()
        if mono_idx == 1:    # Colori
            conditions.append("is_monochrome = 0")
        elif mono_idx == 2:  # B/N
            conditions.append("is_monochrome = 1")

        # --- METERING MODE ---
        metering_val = self.metering_combo.currentData()
        if metering_val is not None:
            metering_patterns = {
                "multi":    ["Multi", "Pattern", "Evaluative", "Matrix", "Segment", "Zona"],
                "center":   ["Center", "Centro"],
                "spot":     ["Spot", "Puntuale"],
                "partial":  ["Partial", "Parziale"],
                "average":  ["Average", "Media"],
            }
            patterns = metering_patterns.get(metering_val, [])
            if patterns:
                like_clauses = " OR ".join("metering_mode LIKE ?" for _ in patterns)
                conditions.append(f"({like_clauses})")
                params.extend(f"%{p}%" for p in patterns)

        # --- FOCUS DISTANCE ---
        # NULL = dato non disponibile: escluso solo se entrambi i limiti sono attivi
        fd_min = self.focus_dist_min.value()
        fd_max = self.focus_dist_max.value()
        fd_min_active = fd_min > -1.0
        fd_max_active = fd_max < 9999.0
        if fd_min_active and fd_max_active:
            # Entrambi i limiti: escludi NULL (ricerca precisa)
            conditions.append("(focus_distance >= ? AND focus_distance <= ?)")
            params.extend([fd_min, fd_max])
        elif fd_min_active:
            conditions.append("(focus_distance >= ? OR focus_distance IS NULL)")
            params.append(fd_min)
        elif fd_max_active:
            conditions.append("(focus_distance <= ? OR focus_distance IS NULL)")
            params.append(fd_max)

        # --- DRIVE MODE ---
        drive_val = self.drive_mode_combo.currentData()
        if drive_val is not None:
            conditions.append("drive_mode = ?")
            params.append(drive_val)

        # --- SYNC STATE (XMP out of sync) ---
        if self.sync_filter.isChecked():
            conditions.append("(last_xmp_mtime IS NULL OR strftime('%s', datetime_modified) > last_xmp_mtime)")
            
        # --- DATE RANGE ---
        if self.date_filter_enabled.isChecked():
            date_from = self.date_from.date().toString("yyyy-MM-dd")
            date_to = self.date_to.date().toString("yyyy-MM-dd")
            conditions.append("datetime_original >= ?")
            conditions.append("datetime_original <= ?")
            params.append(date_from)
            params.append(date_to + " 23:59:59")

        # --- FILTRI PLUGIN DINAMICI ---
        for field, widget in self._plugin_filter_widgets.items():
            meta = self._plugin_filter_meta.get(field, {})
            db_col      = meta.get('db_column', field)
            json_path   = meta.get('json_extract')  # es. "$.condition"
            if isinstance(widget, QComboBox):
                value = widget.currentData()
                if value is not None:
                    if json_path:
                        conditions.append(f"json_extract({db_col}, ?) = ?")
                        params.extend([json_path, value])
                    else:
                        conditions.append(f"{db_col} = ?")
                        params.append(value)
            else:
                # QLineEdit: filtro LIKE case-insensitive
                text = widget.text().strip()
                if text:
                    if json_path:
                        conditions.append(f"json_extract({db_col}, ?) LIKE ?")
                        params.extend([json_path, f"%{text}%"])
                    else:
                        conditions.append(f"{db_col} LIKE ?")
                        params.append(f"%{text}%")

        # Uniamo tutto
        sql_string = " AND ".join(conditions) if conditions else None
        return sql_string, params

    def execute_search(self):
        query = self.search_input.text().strip()

        # Annulla ricerca precedente ancora in corso
        if self._search_worker and self._search_worker.isRunning():
            self._search_worker.cancel()
            self._search_worker.wait(500)

        self.search_active = True
        self.search_cancelled = False
        self.results_label.setText("")

        # Raccoglie tutti i parametri dai widget (deve stare sul thread UI)
        filters_sql, params = self._build_sql_filters()
        mode          = "semantic" if self.semantic_radio.isChecked() else "tags"
        deep_search   = self.deep_search_check.isChecked()
        threshold_val = self.threshold_spin.value()
        fuzzy         = self.fuzzy_check.isChecked()
        strictness    = self.strict_slider.value() / 100.0
        inc_desc      = self.description_check.isChecked()
        inc_title     = self.title_search_check.isChecked()
        max_results   = self.max_results_spin.value()

        # Popup overlay centrato con pulsante Stop — visibile indipendentemente dallo scroll
        if query:
            txt = t("search.msg.status_clip") if mode == "semantic" else t("search.msg.status_tag")
        else:
            txt = t("search.msg.status_filters")
        self._loading_popup = self._show_loading_popup(f"🔍 {txt}")

        # Genera l'embedding testuale sul thread UI (modello SigLIP non thread-safe su CUDA)
        query_emb = None
        if mode == "semantic" and query:
            emb_gen = self.ai_models.get('embedding_generator')
            if emb_gen:
                try:
                    res = emb_gen.generate_embeddings(query)
                    if res and isinstance(res, dict):
                        query_emb = res.get('text_embedding')
                except Exception as e:
                    logger.error(f"Errore generazione embedding query: {e}")
                    self._close_loading_popup()
                    QMessageBox.critical(self, t("search.msg.search_error_title"), str(e))
                    self.search_active = False
                    return

        self._search_worker = SearchWorker(
            config_path=self.config_path,
            embedding_gen=self.ai_models['embedding_generator'],
            query_text=query,
            query_emb=query_emb,
            mode=mode,
            filters_sql=filters_sql,
            filter_params=params,
            deep_search=deep_search,
            min_threshold=threshold_val,
            fuzzy=fuzzy,
            strictness=strictness,
            include_description=inc_desc,
            include_title=inc_title,
            max_results=max_results,
        )
        self._search_worker.finished.connect(self._on_search_finished)
        self._search_worker.error.connect(self._on_search_error)
        self._search_worker.start()

    def _close_loading_popup(self):
        """Chiude il popup di caricamento se presente."""
        popup = getattr(self, '_loading_popup', None)
        if popup is not None:
            try:
                popup.deleteLater()
            except Exception:
                pass
            self._loading_popup = None

    def _on_search_finished(self, results, total_candidates):
        """Chiamato dal SearchWorker quando la ricerca è completata."""
        self._close_loading_popup()
        self.search_active = False
        if self.search_cancelled:
            return
        n = len(results)
        if self.semantic_radio.isChecked() and self.deep_search_check.isChecked():
            filtered_out = total_candidates - n
            self.results_label.setText(t("search.label.results_smart", n=n, total=total_candidates, out=filtered_out))
        else:
            self.results_label.setText(f"✅ {n}/{total_candidates}")

        _motivo = getattr(self._search_worker, 'empty_reason', None)

        # Zero risultati perché i filtri non lasciano passare nessuna foto.
        # Va detto subito e senza tirare in ballo i modelli: il colpevole più
        # probabile è l'ambito directory rimasto attivo senza che si veda.
        if n == 0 and _motivo == 'no_candidates':
            self.results_label.setText(t("search.label.zero_filters"))
            QMessageBox.information(
                self,
                t("search.msg.zero_filters_title"),
                t("search.msg.zero_filters")
            )
            self.search_executed.emit(results)
            return

        # Impronte presenti, ma di un modello precedente: SigLIP funziona e
        # riscaricarlo non serve a niente. Senza questo caso a parte l'utente
        # riceveva il messaggio "scarica SigLIP", perdendo tempo e gigabyte.
        if (n == 0
                and _motivo == 'old_embeddings'
                and not getattr(self, '_avviso_embedding_vecchi_mostrato', False)):
            self._avviso_embedding_vecchi_mostrato = True
            self.results_label.setText(t("search.label.old_embeddings"))
            QMessageBox.information(
                self,
                t("search.title.old_embeddings"),
                t("search.msg.old_embeddings")
            )
            self.search_executed.emit(results)
            return

        # Zero risultati perché nessuna foto ha l'impronta visiva: senza
        # spiegazione sembra un catalogo vuoto, mentre le foto ci sono e sono
        # anche etichettate. Mostrato una volta sola per sessione.
        if (n == 0
                and _motivo == 'no_embeddings'
                and not getattr(self, '_avviso_embedding_mostrato', False)):
            self._avviso_embedding_mostrato = True
            self.results_label.setText(t("search.label.zero_embeddings"))

            # Il rimedio dipende dalla causa: se i file di SigLIP sono già sul
            # disco, il modello non c'entra e dire "scaricalo" fa perdere ore e
            # gigabyte (è successo). In quel caso il guasto è nelle librerie.
            _rimedio = t("search.msg.remedy_download")
            if self._siglip_presente_su_disco():
                _rimedio = (
                    "<b>Attenzione: il modello SigLIP è già installato</b>, "
                    "quindi <b>non serve riscaricarlo</b>. Non si carica per "
                    "un conflitto tra librerie Python.<br><br>"
                    "<b>Come risolvere:</b> apri il terminale e lancia<br>"
                    "<code>conda activate OffGallery</code><br>"
                    '<code>pip install "protobuf==6.33.1" "sentencepiece==0.2.1"</code>'
                    "<br><br>Poi riavvia OffGallery e rielabora le foto. "
                    "Il dettaglio dell'errore è nella scheda <b>Log</b>."
                )

            QMessageBox.information(
                self,
                t("search.msg.no_embeddings_title"),
                t("search.msg.no_embeddings") + "<br><br>" + _rimedio
            )

        self.search_executed.emit(results)

    def _siglip_presente_su_disco(self) -> bool:
        """True se i file di SigLIP sono già installati.

        Serve a distinguere "modello mancante" da "modello presente ma non
        caricabile": nel secondo caso il rimedio è l'ambiente Python, non un
        nuovo download da 3 GB.
        """
        try:
            cfg = self.config or {}
            repo = cfg.get('models_repository', {}) or {}
            models_dir = repo.get('models_dir') or 'Models'
            base = Path(models_dir)
            if not base.is_absolute():
                # Relativo = rispetto alla root dell'app (parent di gui/)
                base = Path(__file__).resolve().parent.parent / base
            cartella = base / ((repo.get('models', {}) or {}).get('clip') or 'clip')
            return all((cartella / f).exists()
                       for f in ('config.json', 'model.safetensors', 'spiece.model'))
        except Exception:
            logger.warning("Verifica presenza SigLIP non riuscita", exc_info=True)
            return False

    def _on_search_error(self, traceback_str):
        """Chiamato dal SearchWorker in caso di errore."""
        self._close_loading_popup()
        self.search_active = False
        logger.error(f"Errore ricerca: {traceback_str}")
        QMessageBox.critical(self, t("search.msg.search_error_title"), traceback_str[:300])

    def log_message(self, message, level):
        """Log messaggi (compatibilità con processing_tab)"""
        if hasattr(self.parent_window, 'log_info'):
            if level == 'error':
                self.parent_window.log_error(message)
            elif level == 'warning':
                self.parent_window.log_warning(message)
            else:
                self.parent_window.log_info(message)
        else:
            print(f"[{level.upper()}] {message}")
    def stop_search(self):
        """Interrompe la ricerca in corso"""
        self.search_cancelled = True
        self.search_active = False
        if self._search_worker and self._search_worker.isRunning():
            self._search_worker.cancel()
        self._close_loading_popup()
        self.progress_box.setVisible(False)
        self.log_message(t("search.msg.stopped"), "warning")
        
        # Se ci sono già risultati parziali, li mostra
        if hasattr(self, 'partial_results') and self.partial_results:
            self.search_executed.emit(self.partial_results)
            self.results_label.setText(t("search.label.results_partial", n=len(self.partial_results)))
        else:
            self.results_label.setText(t("search.label.results"))

    def init_ui(self):
        """Inizializza interfaccia con scroll verticale"""
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)

        # Scroll area per tutto il contenuto
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        scroll_content = QWidget()
        layout = QVBoxLayout(scroll_content)
        layout.setSpacing(8)

        # Filtro per directory (ambito ricerca) — prima della ricerca semantica
        layout.addWidget(self._create_directory_section())

        # Ricerca principale
        layout.addWidget(self.create_search_section())

        # Layout principale a due colonne
        main_row = QHBoxLayout()
        main_row.setSpacing(8)

        # --- Colonna sinistra: Camera EXIF / Data + Posizione + Tassonomia ---
        left_col = QVBoxLayout()
        left_col.setSpacing(6)
        left_col.addWidget(self.create_photo_filters_section())

        left_bottom = QHBoxLayout()
        left_bottom.setSpacing(6)
        # Stretch factor invece di addStretch(): senza di essi QHBoxLayout
        # ripartiva lo spazio a favore di Posizione/Tassonomia (combo larghe)
        # e comprimeva "Data" sotto il suo minimo, troncandone il titolo e i
        # due QDateEdit ("Filtra pe", "2:" — segnalazione utente).
        _date_section = self.create_date_section()
        left_bottom.addWidget(_date_section, 2)
        left_bottom.addWidget(self.create_location_section(), 3)
        _taxonomy_section = self.create_taxonomy_section()
        if _taxonomy_section:
            left_bottom.addWidget(_taxonomy_section, 3)
        left_col.addLayout(left_bottom)
        left_col.addStretch()

        # --- Colonna destra: Qualità → Sync → Azioni ---
        right_col = QVBoxLayout()
        right_col.setSpacing(6)
        right_col.addWidget(self.create_quality_section())
        right_col.addWidget(self.create_sync_section())
        right_col.addWidget(self.create_action_buttons())
        right_col.addStretch()

        main_row.addLayout(left_col)
        main_row.addLayout(right_col)
        layout.addLayout(main_row)

        # Risultati con conteggio dinamico e pulsante stop
        results_layout = QHBoxLayout()

        self.results_label = QLabel(t("search.label.results"))
        self.results_label.setStyleSheet("font-weight: bold; color: #666;")

        # Box conteggio dinamico - Layout pulito senza QGroupBox
        self.progress_box = QWidget()
        self.progress_box.setVisible(False)
        self.progress_box.setStyleSheet("""
            QWidget {
                background-color: #f5f5f5;
                border: 2px solid #999;
                border-radius: 8px;
                padding: 8px;
            }
        """)

        progress_layout = QVBoxLayout()
        progress_layout.setContentsMargins(8, 8, 8, 8)
        progress_layout.setSpacing(5)

        progress_title = QLabel(t("search.label.searching"))
        progress_title.setStyleSheet("color: #666; font-weight: bold; font-size: 14px;")
        progress_title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        count_layout = QHBoxLayout()

        self.count_label = QLabel(t("search.label.count_init"))
        self.count_label.setStyleSheet("color: #666; font-size: 14px; font-weight: bold;")

        self.stop_button = QPushButton(t("search.btn.stop"))
        self.stop_button.setStyleSheet("""
            QPushButton {
                background-color: #ff8800;
                color: white;
                border: none;
                border-radius: 4px;
                padding: 5px 15px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #ff6600;
            }
            QPushButton:pressed {
                background-color: #cc5500;
            }
        """)
        self.stop_button.clicked.connect(self.stop_search)

        progress_layout.addWidget(progress_title)
        count_layout.addWidget(self.count_label)
        count_layout.addStretch()
        count_layout.addWidget(self.stop_button)
        progress_layout.addLayout(count_layout)
        self.progress_box.setLayout(progress_layout)

        results_layout.addWidget(self.results_label)
        results_layout.addWidget(self.progress_box)
        results_layout.addStretch()

        layout.addLayout(results_layout)
        layout.addStretch()

        scroll.setWidget(scroll_content)
        main_layout.addWidget(scroll)
        #------------------------------------------------
    # ------------------------------------------------------------------
    # Pannello filtro directory
    # ------------------------------------------------------------------

    def _create_directory_section(self):
        """Pannello collassabile per limitare la ricerca a specifiche directory del DB."""
        self._dir_group = QGroupBox(t("search.group.dir_scope"))
        self._dir_group.setCheckable(True)
        self._dir_group.setChecked(False)
        # QGroupBox::indicator e' un selettore diverso da QCheckBox::indicator:
        # non lo raggiunge lo stile globale impostato in splash_screen, quindi
        # va allineato qui a mano. Prima era grigio chiaro da spento (colore da
        # tema chiaro, fuori posto sul fondo scuro) e blu pieno senza spunta da
        # acceso. Stessi colori e stesso SVG delle checkbox.
        _assets = (get_app_dir() / 'assets').as_posix()
        self._dir_group.setStyleSheet(f"""
            QGroupBox {{
                font-weight: bold;
                font-size: 12px;
                border: 1px solid #ccc;
                border-radius: 5px;
                margin-top: 6px;
                padding-top: 4px;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                subcontrol-position: top left;
                padding: 0 6px;
                color: #ffffff;
            }}
            QGroupBox::indicator {{
                width: 14px;
                height: 14px;
            }}
            QGroupBox::indicator:unchecked {{
                image: none;
                background-color: #2A2A2A;
                border: 1px solid #FFFFFF;
                border-radius: 3px;
            }}
            QGroupBox::indicator:hover {{
                border: 1px solid #E0A84A;
            }}
            QGroupBox::indicator:checked {{
                image: url({_assets}/check.svg);
                background-color: #C88B2E;
                border: 1px solid #FFFFFF;
                border-radius: 3px;
            }}
        """)

        outer_layout = QVBoxLayout(self._dir_group)
        outer_layout.setContentsMargins(6, 6, 6, 6)
        outer_layout.setSpacing(4)

        # Contenitore interno — unico figlio diretto da mostrare/nascondere
        self._dir_inner = QWidget()
        inner_layout = QVBoxLayout(self._dir_inner)
        inner_layout.setContentsMargins(0, 0, 0, 0)
        inner_layout.setSpacing(4)

        # Badge directory selezionate
        self._dir_status_label = QLabel("")
        self._dir_status_label.setStyleSheet("color: #C88B2E; font-size: 11px; font-weight: bold;")
        inner_layout.addWidget(self._dir_status_label)

        # Widget albero directory (dark, stile proprio)
        self._dir_widget = DirectoryTreeWidget(self._dir_inner)
        self._dir_widget.tree.setMinimumHeight(160)
        self._dir_widget.setMaximumHeight(500)
        self._dir_widget.selection_changed.connect(self._on_dir_selection_changed)
        inner_layout.addWidget(self._dir_widget)

        self._dir_inner.setVisible(False)
        outer_layout.addWidget(self._dir_inner)

        # Toggle collassa/espande il contenitore interno
        self._dir_group.toggled.connect(self._on_dir_group_toggled)

        return self._dir_group

    def _on_dir_group_toggled(self, checked: bool):
        """Mostra/nasconde il contenuto del GroupBox directory."""
        self._dir_inner.setVisible(checked)
        if not checked:
            self._dir_status_label.setText("")

    def _on_dir_selection_changed(self, selected_dirs: list):
        """Aggiorna il badge nell'header quando cambia la selezione."""
        if selected_dirs:
            self._dir_status_label.setText(t("search.label.dirs_selected", n=len(selected_dirs)))
        else:
            self._dir_status_label.setText("")

    def _load_dir_filter(self, db_manager):
        """Popola l'albero directory con le directory presenti nel DB."""
        if self._dir_widget is None:
            return
        try:
            db_manager.cursor.execute(
                "SELECT id, filepath FROM images WHERE filepath IS NOT NULL"
            )
            rows = db_manager.cursor.fetchall()

            # Normalizza path relativi → assoluti (migrazione one-shot per import precedenti)
            to_update = []
            dir_counts: dict = {}
            for (img_id, fp) in rows:
                p = Path(fp)
                if not p.is_absolute():
                    resolved = p.resolve()
                    if resolved.exists():
                        fp = str(resolved)
                        to_update.append((fp, img_id))
                d = str(Path(fp).parent)
                dir_counts[d] = dir_counts.get(d, 0) + 1

            if to_update:
                db_manager.conn.executemany(
                    "UPDATE images SET filepath=? WHERE id=?", to_update
                )
                db_manager.conn.commit()

            # on_activated() scatta a ogni ritorno sulla scheda Ricerca (anche
            # subito dopo una ricerca, che passa dalla Gallery): ricostruire
            # l'albero azzerando le spunte faceva sparire il filtro appena
            # impostato sotto gli occhi dell'utente.
            self._dir_widget.refresh(dir_counts, keep_selection=True)
        except Exception as e:
            self.log_message(f"⚠️ Caricamento albero directory: {e}", "warning")

    # ------------------------------------------------------------------

    def create_search_section(self):
        """Sezione ricerca principale: campo unico + switch + opzioni divise per modalità"""
        group = QGroupBox()  # Rimosso titolo ridondante
        layout = QVBoxLayout()
    
        # --- 1. SWITCH MODALITÀ ---
        mode_layout = QHBoxLayout()
        self.mode_group = QButtonGroup(self)
    
        self.semantic_radio = QRadioButton(t("search.radio.semantic"))
        self.semantic_radio.setChecked(True)
        self.mode_group.addButton(self.semantic_radio)
    
        self.tags_radio = QRadioButton(t("search.radio.tag_text"))
        self.mode_group.addButton(self.tags_radio)
    
        mode_layout.addWidget(self.semantic_radio)
        mode_layout.addWidget(self.tags_radio)
        mode_layout.addStretch()
        layout.addLayout(mode_layout)
    
        # --- 2. INPUT RICERCA E HELP ---
        self.help_label = QLabel(t("search.placeholder.semantic_help"))
        self.help_label.setStyleSheet("color: #666; font-style: italic;")
        layout.addWidget(self.help_label)
    
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(t("search.placeholder.semantic"))
        self.search_input.setFixedHeight(30)
        self.search_input.returnPressed.connect(self.execute_search)
        layout.addWidget(self.search_input)

        # --- 3. OPZIONI DIVISE PER MODALITÀ ---
        options_container = QHBoxLayout()
        
        # GRUPPO SEMANTICA
        self.semantic_group = QGroupBox(t("search.group.semantic"))
        semantic_layout = QVBoxLayout()
        
        # Soglia semantica
        threshold_layout = QHBoxLayout()
        threshold_label = QLabel(t("search.label.threshold_short"))
        self.threshold_spin = QDoubleSpinBox()
        self.threshold_spin.setRange(0.01, 0.99)
        self.threshold_spin.setValue(0.15)
        self.threshold_spin.setSingleStep(0.01)
        self.threshold_spin.setDecimals(2)
        threshold_layout.addWidget(threshold_label)
        threshold_layout.addWidget(self.threshold_spin)
        threshold_layout.addStretch()
        semantic_layout.addLayout(threshold_layout)
        
        # Deep Search
        self.deep_search_check = QCheckBox(t("search.check.deep_search"))
        semantic_layout.addWidget(self.deep_search_check)
        
        # Match Text slider (solo per deep search)
        self.match_text_container = QWidget()
        match_layout = QHBoxLayout(self.match_text_container)
        match_layout.setContentsMargins(20, 0, 0, 0)  # Indent per mostrare dipendenza
        
        self.strict_label = QLabel(t("search.label.match_text"))
        self.strict_slider = QSlider(Qt.Orientation.Horizontal)
        self.strict_slider.setRange(0, 100)
        self.strict_slider.setValue(40)
        self.strict_slider.setFixedWidth(150)
        
        self.strict_val_label = QLabel("40%")
        self.strict_slider.valueChanged.connect(lambda v: self.strict_val_label.setText(f"{v}%"))
        
        match_layout.addWidget(self.strict_label)
        match_layout.addWidget(self.strict_slider)
        match_layout.addWidget(self.strict_val_label)
        match_layout.addStretch()
        semantic_layout.addWidget(self.match_text_container)
        
        self.semantic_group.setLayout(semantic_layout)
        
        # GRUPPO TAG/TESTO
        self.tags_group = QGroupBox(t("search.group.tag_text"))
        tags_layout = QVBoxLayout()
        
        # Includi descrizione
        self.description_check = QCheckBox(t("search.check.include_desc"))
        self.description_check.setChecked(True)  # Default abilitato
        tags_layout.addWidget(self.description_check)
        
        # Fuzzy matching
        self.fuzzy_check = QCheckBox(t("search.check.fuzzy_matching"))
        self.fuzzy_check.setChecked(True)  # Default abilitato
        tags_layout.addWidget(self.fuzzy_check)

        # Includi titolo nella ricerca
        self.title_search_check = QCheckBox(t("search.check.include_title"))
        self.title_search_check.setChecked(True)  # Default abilitato
        tags_layout.addWidget(self.title_search_check)

        self.tags_group.setLayout(tags_layout)
        
        # CONTROLLI CONDIVISI
        shared_group = QGroupBox(t("search.group.common"))
        shared_layout = QVBoxLayout()
        
        max_layout = QHBoxLayout()
        max_results_label = QLabel(t("search.label.max_results_short"))
        self.max_results_spin = QSpinBox()
        self.max_results_spin.setRange(1, 10000)
        self.max_results_spin.setValue(100)
        self.max_results_spin.setKeyboardTracking(False) 
        max_layout.addWidget(max_results_label)
        max_layout.addWidget(self.max_results_spin)
        max_layout.addStretch()
        shared_layout.addLayout(max_layout)
        
        shared_group.setLayout(shared_layout)
        
        # Assembla i gruppi
        options_container.addWidget(self.semantic_group)
        options_container.addWidget(self.tags_group)
        options_container.addWidget(shared_group)
        
        layout.addLayout(options_container)
    
        # Connessioni toggle
        self.semantic_radio.toggled.connect(self.update_search_mode)
        self.tags_radio.toggled.connect(self.update_search_mode)
        self.description_check.toggled.connect(self.update_search_mode)
        self.deep_search_check.toggled.connect(self.update_deep_search_mode)
    
        group.setLayout(layout)
        return group
        #------------------------------------------------
   

    def update_search_mode(self):
        """Aggiorna UI in base a modalità selezionata"""
        is_semantic = self.semantic_radio.isChecked()
        
        # Abilita/disabilita gruppi
        self.semantic_group.setEnabled(is_semantic)
        self.tags_group.setEnabled(not is_semantic)
        
        # Aggiorna help e placeholder
        if is_semantic:
            self.help_label.setText(t("search.placeholder.semantic_help"))
            self.search_input.setPlaceholderText(t("search.placeholder.semantic"))
        else:
            # Modalità tag - help dipende da includi descrizione
            include_desc = self.description_check.isChecked()
            if include_desc:
                self.help_label.setText(t("search.label.help_tags_desc"))
                self.search_input.setPlaceholderText(t("search.placeholder.tags"))
            else:
                self.help_label.setText(t("search.label.help_tags"))
                self.search_input.setPlaceholderText(t("search.placeholder.tags_only"))
        
        # Aggiorna abilitazione Match Text slider
        self.update_deep_search_mode()
    
    def update_deep_search_mode(self):
        """Abilita/disabilita Match Text slider in base a Deep Search"""
        deep_enabled = self.deep_search_check.isChecked()
        self.match_text_container.setEnabled(deep_enabled)
    
    def create_photo_filters_section(self):
        """Filtri fotografici EXIF - GroupBox con titolo e icona"""
        group = QGroupBox(t("search.group.camera_exif"))
        layout = QVBoxLayout(group)
        layout.setSpacing(6)
        layout.setContentsMargins(8, 12, 8, 8)

        # --- Riga 1: Camera e Lens ---
        row1 = QHBoxLayout()
        row1.setSpacing(12)
        row1.addWidget(QLabel(t("search.label.camera")))
        self.camera_combo = QComboBox()
        self.camera_combo.addItem(t("search.combo.all_f"))
        self.camera_combo.setMinimumWidth(150)
        row1.addWidget(self.camera_combo)
        row1.addWidget(QLabel(t("search.label.lens")))
        self.lens_combo = QComboBox()
        self.lens_combo.addItem(t("search.combo.all_f"))
        self.lens_combo.setMinimumWidth(150)
        row1.addWidget(self.lens_combo)
        row1.addStretch()
        layout.addLayout(row1)

        # --- Riga 2: Tipo File e Formato RAW ---
        row2 = QHBoxLayout()
        row2.setSpacing(12)
        row2.addWidget(QLabel(t("search.label.type")))
        self.filetype_combo = QComboBox()
        self.filetype_combo.addItems([t("search.combo.all_m"), t("search.combo.raw_only"), t("search.combo.jpeg_only")])
        self.filetype_combo.setMinimumWidth(110)
        row2.addWidget(self.filetype_combo)
        row2.addWidget(QLabel("RAW:"))
        self.raw_format_combo = QComboBox()
        self.raw_format_combo.addItem(t("search.combo.all_m"))
        self.raw_format_combo.setMinimumWidth(100)
        row2.addWidget(self.raw_format_combo)
        row2.addStretch()
        layout.addLayout(row2)

        # --- Riga 3: Focale e ISO ---
        row3 = QHBoxLayout()
        row3.setSpacing(12)
        row3.addWidget(QLabel(t("search.label.focal")))
        self.focal_min = QSpinBox()
        self.focal_min.setRange(0, 2000)
        self.focal_min.setPrefix("≥")
        self.focal_min.setSuffix("mm")
        self.focal_min.setFixedWidth(85)
        row3.addWidget(self.focal_min)
        self.focal_max = QSpinBox()
        self.focal_max.setRange(0, 2000)
        self.focal_max.setValue(2000)
        self.focal_max.setPrefix("≤")
        self.focal_max.setSuffix("mm")
        self.focal_max.setFixedWidth(85)
        row3.addWidget(self.focal_max)
        row3.addWidget(QLabel("ISO:"))
        self.iso_min = QSpinBox()
        self.iso_min.setRange(0, 204800)
        self.iso_min.setPrefix("≥")
        self.iso_min.setFixedWidth(90)
        row3.addWidget(self.iso_min)
        self.iso_max = QSpinBox()
        self.iso_max.setRange(0, 204800)
        self.iso_max.setValue(204800)
        self.iso_max.setPrefix("≤")
        self.iso_max.setFixedWidth(90)
        row3.addWidget(self.iso_max)
        row3.addStretch()
        layout.addLayout(row3)

        # --- Riga 4: Apertura e Flash ---
        row4 = QHBoxLayout()
        row4.setSpacing(12)
        row4.addWidget(QLabel(t("search.label.aperture")))
        self.aperture_min = QDoubleSpinBox()
        self.aperture_min.setRange(0.0, 64.0)
        self.aperture_min.setPrefix("f/≥")
        self.aperture_min.setDecimals(1)
        self.aperture_min.setFixedWidth(75)
        row4.addWidget(self.aperture_min)
        self.aperture_max = QDoubleSpinBox()
        self.aperture_max.setRange(0.0, 64.0)
        self.aperture_max.setValue(64.0)
        self.aperture_max.setPrefix("f/≤")
        self.aperture_max.setDecimals(1)
        self.aperture_max.setFixedWidth(75)
        row4.addWidget(self.aperture_max)
        row4.addWidget(QLabel("Flash:"))
        self.flash_combo = QComboBox()
        self.flash_combo.addItems([t("search.combo.all_m"), t("search.combo.flash_yes"), t("search.combo.flash_no")])
        self.flash_combo.setFixedWidth(70)
        row4.addWidget(self.flash_combo)
        row4.addStretch()
        layout.addLayout(row4)

        # --- Riga 5: Exposure e Orientation ---
        row5 = QHBoxLayout()
        row5.setSpacing(12)
        row5.addWidget(QLabel(t("search.label.exposure")))
        self.exposure_combo = QComboBox()
        self.exposure_combo.addItem(t("search.combo.all_m"), None)
        for _key, _val in (("auto", "Auto"), ("manual", "Manual"), ("aperture", "Aperture Priority"), ("shutter", "Shutter Priority")):
            self.exposure_combo.addItem(t(f"search.combo.exposure_{_key}"), _val)
        self.exposure_combo.setMinimumWidth(130)
        row5.addWidget(self.exposure_combo)
        row5.addWidget(QLabel(t("search.label.orientation")))
        self.orientation_combo = QComboBox()
        self.orientation_combo.addItem(t("search.combo.all_f"), None)
        for _key, _val in (("portrait", "Portrait"), ("landscape", "Landscape"), ("rotated", "Rotated")):
            self.orientation_combo.addItem(t(f"search.combo.orient_{_key}"), _val)
        self.orientation_combo.setMinimumWidth(100)
        row5.addWidget(self.orientation_combo)
        row5.addStretch()
        layout.addLayout(row5)

        # --- Riga 6: 35mm e EV ---
        row6 = QHBoxLayout()
        row6.setSpacing(12)
        row6.addWidget(QLabel(t("search.label.focal35")))
        self.focal35_min = QSpinBox()
        self.focal35_min.setRange(0, 2000)
        self.focal35_min.setPrefix("≥")
        self.focal35_min.setSuffix("mm")
        self.focal35_min.setFixedWidth(85)
        row6.addWidget(self.focal35_min)
        self.focal35_max = QSpinBox()
        self.focal35_max.setRange(0, 2000)
        self.focal35_max.setValue(2000)
        self.focal35_max.setPrefix("≤")
        self.focal35_max.setSuffix("mm")
        self.focal35_max.setFixedWidth(85)
        row6.addWidget(self.focal35_max)
        row6.addWidget(QLabel("EV:"))
        self.ev_min = QDoubleSpinBox()
        self.ev_min.setRange(-5.0, 5.0)
        self.ev_min.setValue(-5.0)
        self.ev_min.setPrefix("≥")
        self.ev_min.setDecimals(1)
        self.ev_min.setFixedWidth(70)
        row6.addWidget(self.ev_min)
        self.ev_max = QDoubleSpinBox()
        self.ev_max.setRange(-5.0, 5.0)
        self.ev_max.setValue(5.0)
        self.ev_max.setPrefix("≤")
        self.ev_max.setDecimals(1)
        self.ev_max.setFixedWidth(70)
        row6.addWidget(self.ev_max)
        row6.addStretch()
        layout.addLayout(row6)

        # --- Riga 7: Bianco/Nero e Colore etichetta ---
        row7 = QHBoxLayout()
        row7.setSpacing(12)
        row7.addWidget(QLabel(t("search.label.photos")))
        self.monochrome_combo = QComboBox()
        self.monochrome_combo.addItems([t("search.combo.all_f"), t("search.combo.color_photos"), t("search.combo.bw_photos")])
        self.monochrome_combo.setToolTip(t("search.tooltip.monochrome"))
        self.monochrome_combo.setFixedWidth(80)
        row7.addWidget(self.monochrome_combo)
        row7.addWidget(QLabel(t("search.label.color_colon")))
        self.color_label_filter = QComboBox()
        self.color_label_filter.addItem(t("search.combo.all_m"), None)
        self.color_label_filter.addItem(t("search.color.red"), "Red")
        self.color_label_filter.addItem(t("search.color.yellow"), "Yellow")
        self.color_label_filter.addItem(t("search.color.green"), "Green")
        self.color_label_filter.addItem(t("search.color.blue"), "Blue")
        self.color_label_filter.addItem(t("search.color.purple"), "Purple")
        self.color_label_filter.addItem(t("search.combo.no_color"), "")
        self.color_label_filter.setToolTip(t("search.tooltip.color_label"))
        self.color_label_filter.setMinimumWidth(110)
        row7.addWidget(self.color_label_filter)
        row7.addWidget(QLabel(t("search.label.metering")))
        self.metering_combo = QComboBox()
        self.metering_combo.addItem(t("search.combo.metering_all"), None)
        self.metering_combo.addItem(t("search.combo.metering_multi"), "multi")
        self.metering_combo.addItem(t("search.combo.metering_center"), "center")
        self.metering_combo.addItem(t("search.combo.metering_spot"), "spot")
        self.metering_combo.addItem(t("search.combo.metering_partial"), "partial")
        self.metering_combo.addItem(t("search.combo.metering_average"), "average")
        self.metering_combo.setMaxVisibleItems(6)
        self.metering_combo.setToolTip(t("search.tooltip.metering"))
        self.metering_combo.setMinimumWidth(120)
        row7.addWidget(self.metering_combo)
        row7.addStretch()
        layout.addLayout(row7)

        row8 = QHBoxLayout()
        row8.setSpacing(12)
        row8.addWidget(QLabel(t("search.label.focus_dist")))
        self.focus_dist_min = QDoubleSpinBox()
        self.focus_dist_min.setRange(-1.0, 9999.0)
        self.focus_dist_min.setValue(-1.0)
        self.focus_dist_min.setSingleStep(0.1)
        self.focus_dist_min.setDecimals(1)
        self.focus_dist_min.setPrefix("≥")
        self.focus_dist_min.setSuffix(" m")
        self.focus_dist_min.setFixedWidth(90)
        self.focus_dist_min.setSpecialValueText("–")
        self.focus_dist_min.setToolTip(t("search.tooltip.focus_dist"))
        row8.addWidget(self.focus_dist_min)
        self.focus_dist_max = QDoubleSpinBox()
        self.focus_dist_max.setRange(-1.0, 9999.0)
        self.focus_dist_max.setValue(9999.0)
        self.focus_dist_max.setSingleStep(0.1)
        self.focus_dist_max.setDecimals(1)
        self.focus_dist_max.setPrefix("≤")
        self.focus_dist_max.setSuffix(" m")
        self.focus_dist_max.setFixedWidth(100)
        self.focus_dist_max.setToolTip(t("search.tooltip.focus_dist"))
        row8.addWidget(self.focus_dist_max)
        row8.addWidget(QLabel(t("search.label.drive_mode")))
        self.drive_mode_combo = QComboBox()
        self.drive_mode_combo.addItem(t("search.combo.drive_all"), None)
        self.drive_mode_combo.addItem(t("search.combo.drive_single"), "single")
        self.drive_mode_combo.addItem(t("search.combo.drive_continuous"), "continuous")
        self.drive_mode_combo.addItem(t("search.combo.drive_bracketing"), "bracketing")
        self.drive_mode_combo.addItem(t("search.combo.drive_timer"), "timer")
        self.drive_mode_combo.addItem(t("search.combo.drive_silent"), "silent")
        self.drive_mode_combo.setMaxVisibleItems(6)
        self.drive_mode_combo.setToolTip(t("search.tooltip.drive_mode"))
        self.drive_mode_combo.setMinimumWidth(130)
        row8.addWidget(self.drive_mode_combo)
        row8.addStretch()
        layout.addLayout(row8)

        return group

    def create_quality_section(self):
        """Filtri qualità"""
        group = QGroupBox(t("search.group.quality_rating"))
        layout = QVBoxLayout()
        layout.setSpacing(6)
        layout.setContentsMargins(8, 12, 8, 8)

        # Rating (stelle LR) - riga dedicata
        rating_layout = QHBoxLayout()
        rating_layout.addWidget(QLabel(t("search.label.rating")))
        self.rating_min = QComboBox()
        self.rating_min.addItem(t("search.combo.rating_any"), 0)
        self.rating_min.addItem("≥ ★", 1)
        self.rating_min.addItem("≥ ★★", 2)
        self.rating_min.addItem("≥ ★★★", 3)
        self.rating_min.addItem("≥ ★★★★", 4)
        self.rating_min.addItem("= ★★★★★", 5)
        self.rating_min.setToolTip(t("search.tooltip.rating_min"))
        self.rating_min.setMinimumWidth(110)
        rating_layout.addWidget(self.rating_min)
        rating_layout.addStretch()
        layout.addLayout(rating_layout)

        # Aesthetic score
        aes_layout = QHBoxLayout()
        aes_layout.addWidget(QLabel(t("search.label.aesthetic")))
        self.aesthetic_min = QDoubleSpinBox()
        self.aesthetic_min.setRange(0.0, 10.0)
        self.aesthetic_min.setValue(0.0)
        self.aesthetic_min.setDecimals(1)
        self.aesthetic_min.setPrefix("≥")
        self.aesthetic_min.setMaximumWidth(70)
        aes_layout.addWidget(self.aesthetic_min)
        self.aesthetic_max = QDoubleSpinBox()
        self.aesthetic_max.setRange(0.0, 10.0)
        self.aesthetic_max.setValue(10.0)
        self.aesthetic_max.setDecimals(1)
        self.aesthetic_max.setPrefix("≤")
        self.aesthetic_max.setMaximumWidth(70)
        aes_layout.addWidget(self.aesthetic_max)
        aes_layout.addStretch()
        layout.addLayout(aes_layout)

        # Technical score
        tech_layout = QHBoxLayout()
        tech_layout.addWidget(QLabel(t("search.label.technical")))
        self.technical_min = QDoubleSpinBox()
        self.technical_min.setRange(0.0, 100.0)
        self.technical_min.setValue(0.0)
        self.technical_min.setDecimals(1)
        self.technical_min.setPrefix("≥")
        self.technical_min.setMaximumWidth(70)
        tech_layout.addWidget(self.technical_min)
        self.technical_max = QDoubleSpinBox()
        self.technical_max.setRange(0.0, 100.0)
        self.technical_max.setValue(100.0)
        self.technical_max.setDecimals(1)
        self.technical_max.setPrefix("≤")
        self.technical_max.setMaximumWidth(70)
        tech_layout.addWidget(self.technical_max)
        tech_layout.addStretch()
        layout.addLayout(tech_layout)

        group.setLayout(layout)
        return group
    
    def create_location_section(self):
        """Filtri geografici: GPS + testo geo_hierarchy + coordinate + filtri plugin NaturArea/Meteo."""
        group = QGroupBox(t("search.group.location"))
        layout = QVBoxLayout()
        layout.setSpacing(4)
        layout.setContentsMargins(8, 12, 8, 8)

        # --- Filtro GPS ---
        row_gps = QHBoxLayout()
        row_gps.addWidget(QLabel(t("search.label.gps")))
        self.gps_filter_combo = QComboBox()
        self.gps_filter_combo.addItems([
            t("search.combo.gps_filter_none"),
            t("search.combo.gps_only"),
            t("search.combo.no_gps"),
            t("search.combo.gps_modified"),
        ])
        self.gps_filter_combo.setFixedWidth(100)
        row_gps.addWidget(self.gps_filter_combo)
        row_gps.addStretch()
        layout.addLayout(row_gps)

        # --- Ricerca testo/selezione in geo_hierarchy ---
        row_text = QHBoxLayout()
        row_text.addWidget(QLabel(t("search.label.location_text") + ":"))
        self.location_text_filter = QComboBox()
        self.location_text_filter.setEditable(True)
        self.location_text_filter.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.location_text_filter.lineEdit().setPlaceholderText(t("search.placeholder.location_text"))
        self.location_text_filter.setToolTip(t("search.tooltip.location_text"))
        self.location_text_filter.setMinimumWidth(130)
        self.location_text_filter.lineEdit().returnPressed.connect(self.execute_search)
        row_text.addWidget(self.location_text_filter)
        row_text.addStretch()
        layout.addLayout(row_text)

        # --- Filtro per coordinate approssimate (lat/lon come testo, vuoto = ignora) ---
        row_coords = QHBoxLayout()
        row_coords.addWidget(QLabel(t("search.label.coords") + ":"))
        self.location_lat_filter = QLineEdit()
        self.location_lat_filter.setPlaceholderText(t("search.placeholder.lat"))
        self.location_lat_filter.setToolTip(t("search.tooltip.coords"))
        self.location_lat_filter.setFixedWidth(72)
        self.location_lat_filter.returnPressed.connect(self.execute_search)
        row_coords.addWidget(self.location_lat_filter)
        self.location_lon_filter = QLineEdit()
        self.location_lon_filter.setPlaceholderText(t("search.placeholder.lon"))
        self.location_lon_filter.setToolTip(t("search.tooltip.coords"))
        self.location_lon_filter.setFixedWidth(72)
        self.location_lon_filter.returnPressed.connect(self.execute_search)
        row_coords.addWidget(self.location_lon_filter)
        row_coords.addStretch()
        layout.addLayout(row_coords)

        # --- Filtri plugin NaturArea (protected_area, habitat) e Meteo (weather_condition) ---
        # Vengono aggiunti solo se il rispettivo plugin è installato
        _location_plugin_ids = {"naturarea", "weather_context"}
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                _cfg = yaml.safe_load(f) or {}
            _lang = _cfg.get('ui', {}).get('user_language', 'it')  # chiave reale (era 'language': sempre 'it')
        except Exception:
            _lang = 'it'

        for manifest in self._plugin_filter_manifests:
            if manifest.get('id') not in _location_plugin_ids:
                continue
            _labels = manifest.get('labels', {}).get(_lang, manifest.get('labels', {}).get('it', {}))
            _enums  = manifest.get('enum_fields', {})
            for flt in manifest.get('search_filters', []):
                field       = flt['field']
                widget_type = flt.get('widget', 'lineedit')
                label_key   = flt.get('label_key', field)
                label_text  = _labels.get(label_key, label_key)

                self._plugin_filter_meta[field] = {
                    'db_column':    flt.get('db_column', field),
                    'json_extract': flt.get('json_extract'),
                    'enum_fields':  _enums.get(field, {}),
                    'lang':         _lang,
                }

                row = QHBoxLayout()
                row.setSpacing(4)
                row.addWidget(QLabel(label_text + ':'))
                if widget_type == 'combobox':
                    combo = QComboBox()
                    combo.setMinimumWidth(110)
                    combo.addItem(t("search.combo.all_m"), None)
                    row.addWidget(combo)
                    row.addStretch()
                    self._plugin_filter_widgets[field] = combo
                else:
                    le = QLineEdit()
                    le.setPlaceholderText(label_text)
                    le.setMinimumWidth(110)
                    row.addWidget(le)
                    row.addStretch()
                    self._plugin_filter_widgets[field] = le
                layout.addLayout(row)

        group.setLayout(layout)
        return group

    def create_taxonomy_section(self):
        """Riquadro Tassonomia con filtri BioNomen. Ritorna None se BioNomen non è installato."""
        bionomen_manifest = next(
            (m for m in self._plugin_filter_manifests if m.get('id') == 'bionomen'),
            None
        )
        if not bionomen_manifest or not bionomen_manifest.get('search_filters'):
            return None

        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                _cfg = yaml.safe_load(f) or {}
            _lang = _cfg.get('ui', {}).get('user_language', 'it')  # chiave reale (era 'language': sempre 'it')
        except Exception:
            _lang = 'it'

        group = QGroupBox(t("search.group.taxonomy"))
        layout = QVBoxLayout()
        layout.setSpacing(4)
        layout.setContentsMargins(8, 12, 8, 8)

        _labels = bionomen_manifest.get('labels', {}).get(_lang, bionomen_manifest.get('labels', {}).get('it', {}))
        _enums  = bionomen_manifest.get('enum_fields', {})

        for flt in bionomen_manifest.get('search_filters', []):
            field       = flt['field']
            widget_type = flt.get('widget', 'lineedit')
            label_key   = flt.get('label_key', field)
            label_text  = _labels.get(label_key, label_key)

            self._plugin_filter_meta[field] = {
                'db_column':    flt.get('db_column', field),
                'json_extract': flt.get('json_extract'),
                'enum_fields':  _enums.get(field, {}),
                'lang':         _lang,
            }

            row = QHBoxLayout()
            row.setSpacing(4)
            row.addWidget(QLabel(label_text + ':'))
            if widget_type == 'combobox':
                combo = QComboBox()
                combo.setEditable(True)
                combo.setMinimumWidth(110)
                combo.addItem(t("search.combo.all_m"), None)
                row.addWidget(combo)
                row.addStretch()
                self._plugin_filter_widgets[field] = combo
            else:
                le = QLineEdit()
                le.setPlaceholderText(label_text)
                le.setMinimumWidth(110)
                row.addWidget(le)
                row.addStretch()
                self._plugin_filter_widgets[field] = le
            layout.addLayout(row)

        group.setLayout(layout)
        return group

    def create_sync_section(self):
        """Filtri sync"""
        group = QGroupBox(t("search.group.sync_metadata"))
        layout = QVBoxLayout()
        layout.setSpacing(3)
        
        self.sync_filter = QCheckBox(t("search.check.out_of_sync"))
        self.sync_filter.setToolTip(t("search.tooltip.sync_filter"))
        layout.addWidget(self.sync_filter)
        
        group.setLayout(layout)
        return group
    
    def create_date_section(self):
        """Filtri data"""
        group = QGroupBox(t("search.group.date_filter"))
        # Larghezza minima esplicita: lo stretch factor ripartisce solo lo
        # spazio in eccesso, non impedisce a QHBoxLayout di comprimere il
        # riquadro sotto il suo minimo quando lo spazio scarseggia. Senza
        # questo il titolo e i due QDateEdit restavano troncati.
        group.setMinimumWidth(250)
        layout = QVBoxLayout()
        layout.setSpacing(3)
        
        self.date_filter_enabled = QCheckBox(t("search.check.filter_by_date"))
        layout.addWidget(self.date_filter_enabled)
        
        date_layout = QHBoxLayout()
        
        self.date_from = QDateEdit()
        self.date_from.setDate(QDate.currentDate().addMonths(-1))
        self.date_from.setCalendarPopup(True)
        self.date_from.setEnabled(False)
        date_layout.addWidget(self.date_from)
        
        date_layout.addWidget(QLabel("→"))
        
        self.date_to = QDateEdit()
        self.date_to.setDate(QDate.currentDate())
        self.date_to.setCalendarPopup(True)
        self.date_to.setEnabled(False)
        date_layout.addWidget(self.date_to)
        
        layout.addLayout(date_layout)
        # Compatta i controlli in alto: il riquadro si allunga per pareggiare
        # l'altezza di "Posizione", e senza stretch i due controlli restavano
        # distanziati da vuoti verticali.
        layout.addStretch()
        
        self.date_filter_enabled.toggled.connect(self.date_from.setEnabled)
        self.date_filter_enabled.toggled.connect(self.date_to.setEnabled)
        
        group.setLayout(layout)
        return group
    
    # ------------------------------------------------------------------
    # Ricerche salvate
    # ------------------------------------------------------------------

    def _searches_path(self):
        """Percorso del file JSON delle ricerche salvate"""
        return get_database_dir() / 'saved_searches.json'

    def _load_saved_searches(self):
        """Carica la lista di ricerche salvate dal JSON ([] se assente o errore)"""
        path = self._searches_path()
        try:
            if path.exists():
                with open(path, 'r', encoding='utf-8') as f:
                    return json.load(f)
        except Exception:
            pass
        return []

    def _save_saved_searches(self, searches):
        """Scrive la lista di ricerche salvate nel JSON"""
        path = self._searches_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(searches, f, ensure_ascii=False, indent=2)

    def _get_search_params(self):
        """Legge tutti i widget e ritorna un dict con i valori correnti"""
        return {
            'query': self.search_input.text(),
            'mode': 'semantic' if self.semantic_radio.isChecked() else 'tags',
            'threshold': self.threshold_spin.value(),
            'deep_search': self.deep_search_check.isChecked(),
            'strictness': self.strict_slider.value(),
            'include_description': self.description_check.isChecked(),
            'include_title': self.title_search_check.isChecked(),
            'fuzzy': self.fuzzy_check.isChecked(),
            'max_results': self.max_results_spin.value(),
            'camera': self.camera_combo.currentText(),
            'lens': self.lens_combo.currentText(),
            'filetype_index': self.filetype_combo.currentIndex(),
            'raw_format_index': self.raw_format_combo.currentIndex(),
            'focal_min': self.focal_min.value(),
            'focal_max': self.focal_max.value(),
            'iso_min': self.iso_min.value(),
            'iso_max': self.iso_max.value(),
            'aperture_min': self.aperture_min.value(),
            'aperture_max': self.aperture_max.value(),
            'focal35_min': self.focal35_min.value(),
            'focal35_max': self.focal35_max.value(),
            'ev_min': self.ev_min.value(),
            'ev_max': self.ev_max.value(),
            'flash_index': self.flash_combo.currentIndex(),
            'exposure_index': self.exposure_combo.currentIndex(),
            'orientation_index': self.orientation_combo.currentIndex(),
            'rating_index': self.rating_min.currentIndex(),
            'color_label_index': self.color_label_filter.currentIndex(),
            'aesthetic_min': self.aesthetic_min.value(),
            'aesthetic_max': self.aesthetic_max.value(),
            'technical_min': self.technical_min.value(),
            'technical_max': self.technical_max.value(),
            'gps_filter_index': self.gps_filter_combo.currentIndex(),
            'location_text': self.location_text_filter.currentText(),
            'location_lat': self.location_lat_filter.text(),
            'location_lon': self.location_lon_filter.text(),
            'monochrome_index': self.monochrome_combo.currentIndex(),
            'metering_index': self.metering_combo.currentIndex(),
            'focus_dist_min': self.focus_dist_min.value(),
            'focus_dist_max': self.focus_dist_max.value(),
            'drive_mode_index': self.drive_mode_combo.currentIndex(),
            'sync_filter': self.sync_filter.isChecked(),
            'date_filter_enabled': self.date_filter_enabled.isChecked(),
            'date_from': self.date_from.date().toString("yyyy-MM-dd"),
            'date_to': self.date_to.date().toString("yyyy-MM-dd"),
            # Filtri plugin dinamici: field → valore corrente
            'plugin_filters': {
                field: (w.currentData() if isinstance(w, QComboBox) else w.text())
                for field, w in self._plugin_filter_widgets.items()
            },
            # Ambito: vuoto = tutto l'archivio (il gruppo spento non filtra)
            'directories': (
                self._dir_widget.get_selected_dirs()
                if self._dir_widget is not None and self._dir_group.isChecked() else []
            ),
        }

    def _set_search_params(self, params):
        """Applica un dict di parametri a tutti i widget"""
        # Raccogli tutti i widget da bloccare
        widget_names = [
            'search_input', 'semantic_radio', 'tags_radio',
            'threshold_spin', 'deep_search_check', 'strict_slider',
            'description_check', 'title_search_check', 'fuzzy_check',
            'max_results_spin', 'camera_combo', 'lens_combo',
            'filetype_combo', 'raw_format_combo',
            'focal_min', 'focal_max', 'iso_min', 'iso_max',
            'aperture_min', 'aperture_max', 'focal35_min', 'focal35_max',
            'ev_min', 'ev_max', 'flash_combo', 'exposure_combo',
            'orientation_combo', 'rating_min', 'color_label_filter',
            'aesthetic_min', 'aesthetic_max', 'technical_min', 'technical_max',
            'gps_filter_combo', 'location_text_filter', 'location_lat_filter', 'location_lon_filter',
            'monochrome_combo', 'metering_combo',
            'focus_dist_min', 'focus_dist_max', 'drive_mode_combo', 'sync_filter',
            'date_filter_enabled', 'date_from', 'date_to',
        ]
        widgets = [getattr(self, n, None) for n in widget_names if getattr(self, n, None)]

        for w in widgets:
            w.blockSignals(True)

        try:
            self.search_input.setText(params.get('query', ''))

            mode = params.get('mode', 'semantic')
            self.semantic_radio.setChecked(mode == 'semantic')
            self.tags_radio.setChecked(mode == 'tags')

            self.threshold_spin.setValue(params.get('threshold', 0.2))
            self.deep_search_check.setChecked(params.get('deep_search', False))
            self.strict_slider.setValue(params.get('strictness', 40))
            if hasattr(self, 'strict_val_label'):
                self.strict_val_label.setText(f"{params.get('strictness', 40)}%")
            self.description_check.setChecked(params.get('include_description', True))
            self.title_search_check.setChecked(params.get('include_title', True))
            self.fuzzy_check.setChecked(params.get('fuzzy', True))
            self.max_results_spin.setValue(params.get('max_results', 100))

            # Camera e lens: testo (dinamico dal DB)
            self.camera_combo.setCurrentText(params.get('camera', ''))
            self.lens_combo.setCurrentText(params.get('lens', ''))

            # Combo statici: indice
            self.filetype_combo.setCurrentIndex(params.get('filetype_index', 0))
            self.raw_format_combo.setCurrentIndex(params.get('raw_format_index', 0))
            self.flash_combo.setCurrentIndex(params.get('flash_index', 0))
            self.exposure_combo.setCurrentIndex(params.get('exposure_index', 0))
            self.orientation_combo.setCurrentIndex(params.get('orientation_index', 0))
            self.rating_min.setCurrentIndex(params.get('rating_index', 0))
            self.color_label_filter.setCurrentIndex(params.get('color_label_index', 0))
            self.monochrome_combo.setCurrentIndex(params.get('monochrome_index', 0))
            self.metering_combo.setCurrentIndex(params.get('metering_index', 0))
            self.focus_dist_min.setValue(params.get('focus_dist_min', -1.0))
            self.focus_dist_max.setValue(params.get('focus_dist_max', 9999.0))
            self.drive_mode_combo.setCurrentIndex(params.get('drive_mode_index', 0))

            # Spinbox numerici
            self.focal_min.setValue(params.get('focal_min', 0))
            self.focal_max.setValue(params.get('focal_max', 2000))
            self.iso_min.setValue(params.get('iso_min', 0))
            self.iso_max.setValue(params.get('iso_max', 204800))
            self.aperture_min.setValue(params.get('aperture_min', 0.0))
            self.aperture_max.setValue(params.get('aperture_max', 64.0))
            self.focal35_min.setValue(params.get('focal35_min', 0))
            self.focal35_max.setValue(params.get('focal35_max', 2000))
            self.ev_min.setValue(params.get('ev_min', -5.0))
            self.ev_max.setValue(params.get('ev_max', 5.0))
            self.aesthetic_min.setValue(params.get('aesthetic_min', 0.0))
            self.aesthetic_max.setValue(params.get('aesthetic_max', 10.0))
            self.technical_min.setValue(params.get('technical_min', 0.0))
            self.technical_max.setValue(params.get('technical_max', 100.0))

            # Checkbox
            self.gps_filter_combo.setCurrentIndex(params.get('gps_filter_index', 0))
            self.location_text_filter.setCurrentText(params.get('location_text', ''))
            self.location_lat_filter.setText(params.get('location_lat', ''))
            self.location_lon_filter.setText(params.get('location_lon', ''))
            self.sync_filter.setChecked(params.get('sync_filter', False))
            self.date_filter_enabled.setChecked(params.get('date_filter_enabled', False))
            # Segnali bloccati: i due campi data vanno accesi o spenti a mano
            self.date_from.setEnabled(self.date_filter_enabled.isChecked())
            self.date_to.setEnabled(self.date_filter_enabled.isChecked())

            # Date
            date_from = QDate.fromString(params.get('date_from', '2000-01-01'), "yyyy-MM-dd")
            if date_from.isValid():
                self.date_from.setDate(date_from)
            date_to = QDate.fromString(params.get('date_to', '2099-12-31'), "yyyy-MM-dd")
            if date_to.isValid():
                self.date_to.setDate(date_to)

            # Filtri plugin dinamici
            plugin_vals = params.get('plugin_filters', {})
            for field, widget in self._plugin_filter_widgets.items():
                val = plugin_vals.get(field)
                if val is None:
                    # Filtro non impostato nella ricerca salvata: va azzerato,
                    # altrimenti resta attivo quello della ricerca precedente
                    if isinstance(widget, QComboBox):
                        widget.setCurrentIndex(0)
                    else:
                        widget.clear()
                    continue
                if isinstance(widget, QComboBox):
                    idx = widget.findData(val)
                    if idx >= 0:
                        widget.setCurrentIndex(idx)
                else:
                    widget.setText(str(val))

        finally:
            for w in widgets:
                w.blockSignals(False)
            self.update_search_mode()
            self.update_deep_search_mode()

        # Ambito directory. Le ricerche salvate da versioni precedenti non lo
        # registravano: in quel caso si lascia com'è.
        if self._dir_widget is not None and 'directories' in params:
            self._apply_directory_scope(params.get('directories') or [])

    def _apply_directory_scope(self, dirs):
        """Imposta l'ambito directory; lista vuota = tutto l'archivio."""
        self._dir_group.setChecked(bool(dirs))
        mancanti = self._dir_widget.set_selected_dirs(dirs)
        if mancanti:
            # Senza avviso la ricerca girerebbe su un ambito diverso da quello salvato
            QMessageBox.warning(
                self, t("search.dialog.saved_title"),
                t("search.msg.dirs_missing", dirs="\n".join(mancanti))
            )

    def save_search_dialog(self):
        """Dialog per salvare la ricerca corrente con un nome"""
        params = self._get_search_params()

        name, ok = QInputDialog.getText(self, t("search.dialog.save_title"), t("search.dialog.save_name_label"))
        if not ok or not name.strip():
            return
        name = name.strip()

        searches = self._load_saved_searches()

        # Controlla duplicati
        existing_names = [s['name'] for s in searches]
        while name in existing_names:
            choice = QMessageBox.question(
                self,
                t("search.msg.duplicate_name_title"),
                t("search.msg.duplicate_name_overwrite", name=name),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if choice == QMessageBox.StandardButton.Yes:
                searches = [s for s in searches if s['name'] != name]
                break
            else:
                new_name, ok2 = QInputDialog.getText(
                    self, t("search.dialog.save_title"), t("search.msg.duplicate_name_input"), text=name
                )
                if not ok2 or not new_name.strip():
                    return
                name = new_name.strip()

        searches.append({
            'name': name,
            'created': QDate.currentDate().toString("yyyy-MM-dd"),
            'params': params,
        })
        self._save_saved_searches(searches)
        QMessageBox.information(self, t("search.msg.saved_title"), t("search.msg.saved_msg", name=name))

    def load_search_dialog(self):
        """Dialog per caricare una ricerca salvata"""
        searches = self._load_saved_searches()
        if not searches:
            QMessageBox.information(self, t("search.dialog.saved_title"), t("search.msg.no_saved"))
            return

        dialog = QDialog(self)
        dialog.setWindowTitle(t("search.dialog.saved_title"))
        dialog.setMinimumWidth(360)
        layout = QVBoxLayout(dialog)

        list_widget = QListWidget()
        for s in searches:
            item = QListWidgetItem(f"{s['name']}  ({s.get('created', '')})")
            item.setData(Qt.ItemDataRole.UserRole, s)
            list_widget.addItem(item)
        layout.addWidget(list_widget)

        btn_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        btn_box.button(QDialogButtonBox.StandardButton.Ok).setText(t("search.dialog.btn_load"))
        btn_box.button(QDialogButtonBox.StandardButton.Cancel).setText(t("search.dialog.btn_cancel"))
        btn_box.accepted.connect(dialog.accept)
        btn_box.rejected.connect(dialog.reject)
        layout.addWidget(btn_box)

        # Doppio click = carica direttamente
        list_widget.itemDoubleClicked.connect(lambda _: dialog.accept())

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        selected_items = list_widget.selectedItems()
        if not selected_items:
            return

        entry = selected_items[0].data(Qt.ItemDataRole.UserRole)
        self._set_search_params(entry['params'])

    # ------------------------------------------------------------------
    # Fine ricerche salvate
    # ------------------------------------------------------------------

    def check_archive(self):
        """Cerca in tutto l'archivio le foto che non sono più sul disco.

        Parte solo su richiesta e non modifica nulla: mostra quante sono e perché
        mancano, poi porta in Gallery quelle scelte dall'utente, che da lì può
        riassegnarle o eliminarle dal database.
        """
        from gui.archive_check_dialog import ArchiveCheckDialog, ArchiveCheckWorker, _numero
        from gui.gallery_widgets import apply_popup_style
        from utils.path_relink import leggi_schede

        titolo = t("search.archive.title")
        try:
            db_manager = getattr(self.window(), 'db_manager', None)
            if not db_manager:
                logger.warning("Verifica archivio non possibile: archivio non disponibile")
                return
            schede = leggi_schede(db_manager.conn)
            if not schede:
                QMessageBox.information(self, titolo, t("search.archive.empty"))
                return

            attesa = QProgressDialog(
                t("search.archive.running"), t("search.archive.btn_cancel"), 0, len(schede), self)
            apply_popup_style(attesa)
            attesa.setWindowTitle(titolo)
            attesa.setMinimumWidth(380)
            attesa.setWindowModality(Qt.WindowModality.ApplicationModal)
            attesa.setMinimumDuration(0)
            # La chiude la fine del controllo, non la barra arrivata in fondo
            attesa.setAutoClose(False)
            attesa.setAutoReset(False)
            attesa.setValue(0)
            verifica = ArchiveCheckWorker(schede, self)
            verifica.avanzamento.connect(attesa.setValue)
            verifica.finished.connect(attesa.accept)
            attesa.canceled.connect(verifica.annulla)
            # Se si annulla mentre un disco di rete non risponde, il thread finisce
            # più tardi: fino ad allora non se ne avvia un altro
            self.check_archive_btn.setEnabled(False)
            verifica.finished.connect(lambda: self.check_archive_btn.setEnabled(True))
            verifica.start()
            attesa.exec()
            if attesa.wasCanceled():
                return
            verifica.wait()
            if verifica.errore:
                raise verifica.errore
            esito = verifica.esito

            if not esito.mancanti and not esito.non_verificabili:
                QMessageBox.information(
                    self, titolo, t("search.archive.all_present", total=_numero(esito.totale)))
                return
            finestra = ArchiveCheckDialog(esito, self)
            if finestra.exec() != QDialog.DialogCode.Accepted:
                return

            ids = finestra.ids_da_mostrare()
            risultati, _ = ImageRetrieval(db_manager, None, self.config).search(
                "", filters_sql=f"id IN ({','.join(str(int(i)) for i in ids)})", max_results=len(ids))
            # Nell'ordine della verifica (caso, poi cartella) e senza punteggio di
            # ricerca, che qui non c'è
            posizione = {id_: n for n, id_ in enumerate(ids)}
            risultati.sort(key=lambda r: posizione[r['id']])
            for r in risultati:
                r.pop('final_score', None)
            self.results_label.setText("")
            self.search_executed.emit(risultati)
        except Exception as e:
            logger.error("Errore verifica archivio: %s", e, exc_info=True)
            QMessageBox.critical(self, titolo, t("search.archive.error", error=str(e)))

    def create_action_buttons(self):
        """Bottoni azione"""
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setSpacing(5)

        self.search_btn = QPushButton(t("search.btn.search"))
        self.search_btn.clicked.connect(self.execute_search)
        self.search_btn.setStyleSheet("font-weight: bold; padding: 8px; background-color: #2e7d32;")

        # Accanto a Cerca: anche questo porta i risultati in Gallery
        self.check_archive_btn = QPushButton(t("search.btn.check_archive"))
        self.check_archive_btn.setToolTip(t("search.tooltip.check_archive"))
        self.check_archive_btn.setStyleSheet("padding: 8px;")
        self.check_archive_btn.clicked.connect(self.check_archive)

        riga_cerca = QHBoxLayout()
        riga_cerca.setSpacing(5)
        riga_cerca.addWidget(self.search_btn, 1)
        riga_cerca.addWidget(self.check_archive_btn)
        layout.addLayout(riga_cerca)

        self.clear_btn = QPushButton(t("search.btn.reset"))
        self.clear_btn.clicked.connect(self.clear_filters)
        layout.addWidget(self.clear_btn)

        # Separatore visivo
        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        layout.addWidget(separator)

        self.save_search_btn = QPushButton(t("search.btn.save_search"))
        self.save_search_btn.clicked.connect(self.save_search_dialog)
        layout.addWidget(self.save_search_btn)

        self.load_search_btn = QPushButton(t("search.btn.saved_searches"))
        self.load_search_btn.clicked.connect(self.load_search_dialog)
        layout.addWidget(self.load_search_btn)

        return widget
    
    def load_config_defaults(self):
        """Carica defaults dal config"""
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                self.config = yaml.safe_load(f)
            
            search_config = self.config.get('search', {})
            self.threshold_spin.setValue(search_config.get('semantic_threshold', 0.15))
            self.max_results_spin.setValue(search_config.get('max_results', 100))
            self.fuzzy_check.setChecked(search_config.get('fuzzy_enabled', True))
        except Exception as e:
            logger.debug(f"Caricamento config ricerca fallito: {e}")
    
    def clear_filters(self):
        """
        Reset con auto-discovery dei parametri config.
        Se esiste config.search.widget_name → usa quel valore
        Altrimenti → usa default hardcoded
        MANTIENE il valore max_results corrente dell'utente
        """
    
        # Salva il valore corrente di max_results prima del reset
        current_max_results = self.max_results_spin.value()
    
        # Carica config
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)
                logger.debug("Config caricato correttamente")
        except Exception as e:
            config = {}
            logger.warning(f"Errore caricamento config: {e}")
    
        search_config = config.get('search', {})
    
        # DEFAULT HARDCODED (fallback) - usa current_max_results invece di 100
        defaults = {
            'semantic_radio': True,
            'tags_radio': False,
            'description_check': True,
            'title_search_check': True,
            # Stesse chiavi di load_config_defaults: i nomi in config non
            # coincidono con quelli dei widget, l'auto-discovery non li trova
            'fuzzy_check': search_config.get('fuzzy_enabled', True),
            'deep_search_check': False,
            'threshold_spin': search_config.get('semantic_threshold', 0.15),
            'max_results_spin': current_max_results,  # MANTIENE valore utente
            'strict_slider': 40,
            'search_input': '',
            'camera_combo': 0, 'lens_combo': 0, 'filetype_combo': 0, 'raw_format_combo': 0,
            'flash_combo': 0, 'exposure_combo': 0, 'orientation_combo': 0,
            'rating_min': 0, 'color_label_filter': 0, 'monochrome_combo': 0, 'metering_combo': 0,
            'focus_dist_min': -1.0, 'focus_dist_max': 9999.0, 'drive_mode_combo': 0,
            'focal_min': 0, 'focal_max': 2000, 'iso_min': 0, 'iso_max': 204800,
            'aperture_min': 0.0, 'aperture_max': 64.0, 'focal35_min': 0, 'focal35_max': 2000,
            'ev_min': -5.0, 'ev_max': 5.0, 'aesthetic_min': 0.0, 'aesthetic_max': 10.0,
            'technical_min': 0.0, 'technical_max': 100.0,
            'gps_filter_combo': 0, 'location_text_filter': 0,
            'location_lat_filter': '', 'location_lon_filter': '',
            'sync_filter': False, 'date_filter_enabled': False
        }
        
        # Raccogli widget esistenti
        all_widgets = []
        missing_widgets = []
        for widget_name in defaults.keys():
            widget = getattr(self, widget_name, None)
            if widget:
                all_widgets.append(widget)
            else:
                missing_widgets.append(widget_name)
                
        logger.debug(f"Widget esistenti: {len(all_widgets)}")
        if missing_widgets:
            logger.debug(f"Widget mancanti: {missing_widgets}")
    
        # Blocca segnali
        for w in all_widgets:
            try:
                w.blockSignals(True)
            except Exception as e:
                logger.debug(f"Errore blocco segnali: {e}")
                pass
    
        reset_success = 0
        reset_errors = 0
        
        try:
            # AUTO-RESET CON CONFIG DISCOVERY
            for widget_name, default_value in defaults.items():
                widget = getattr(self, widget_name, None)
                if widget is None:
                    continue
                
                try:
                    # CERCA IN CONFIG (prova diverse convenzioni di naming)
                    config_keys = [
                        widget_name,                           # nome_widget
                        widget_name.replace('_', ''),          # nomewidget  
                        widget_name.replace('_spin', ''),      # threshold
                        widget_name.replace('_check', ''),     # fuzzy
                        widget_name.replace('_combo', ''),     # camera
                    ]
                
                    # Cerca il primo match nel config
                    final_value = default_value
                    for key in config_keys:
                        # max_results resta quello scelto dall'utente (vedi docstring)
                        if key in search_config and widget_name != 'max_results_spin':
                            final_value = search_config[key]
                            break
                
                    # Applica il valore in modo sicuro
                    if hasattr(widget, 'setChecked'):
                        widget.setChecked(bool(final_value))
                    elif hasattr(widget, 'setValue'):
                        widget.setValue(final_value)
                        # Caso speciale: se è lo strict_slider, aggiorna anche il label
                        if widget_name == 'strict_slider' and hasattr(self, 'strict_val_label'):
                            self.strict_val_label.setText(f"{final_value}%")
                    elif hasattr(widget, 'setCurrentIndex'):
                        widget.setCurrentIndex(int(final_value))
                    elif hasattr(widget, 'clear') and final_value == '':
                        widget.clear()
                    elif hasattr(widget, 'setText') and isinstance(final_value, str):
                        widget.setText(final_value)
                        
                    reset_success += 1
                except Exception as e:
                    reset_errors += 1
                    logger.debug(f"Errore reset widget {widget_name}: {e}")
                    continue
        
            logger.debug(f"Reset completato: {reset_success} successi, {reset_errors} errori")

            # Reset filtri plugin dinamici
            for field, widget in self._plugin_filter_widgets.items():
                try:
                    if isinstance(widget, QComboBox):
                        widget.setCurrentIndex(0)
                    elif hasattr(widget, 'clear'):
                        widget.clear()
                except Exception as e:
                    logger.debug(f"Errore reset filtro plugin {field}: {e}")

            # Campo luogo editabile: un testo scritto a mano resta anche dopo
            # il ritorno alla prima voce, va svuotato a parte
            self.location_text_filter.setEditText('')

            # Ambito directory: torna a tutto l'archivio
            if self._dir_widget is not None:
                self._apply_directory_scope([])

            # Date speciali con controllo sicurezza
            try:
                if hasattr(self, "date_from") and self.date_from:
                    self.date_from.setDate(self.date_from.minimumDate())
                    self.date_from.setEnabled(False)
                    logger.debug("date_from reset")
            except Exception as e:
                logger.debug(f"Errore reset date_from: {e}")
                pass
                
            try:
                if hasattr(self, "date_to") and self.date_to:
                    self.date_to.setDate(self.date_to.maximumDate())
                    self.date_to.setEnabled(False)
                    logger.debug("date_to reset")
            except Exception as e:
                logger.debug(f"Errore reset date_to: {e}")
                pass
        
        finally:
            for w in all_widgets:
                try:
                    w.blockSignals(False)
                except Exception as e:
                    logger.debug(f"Errore sblocco segnali: {e}")
                    pass
        
            try:
                self.update_search_mode()
                self.update_deep_search_mode()
                logger.debug("Modi di ricerca aggiornati")
            except Exception as e:
                import logging
                logging.getLogger(__name__).error(f"Errore aggiornamento modi: {e}")
                

    def update_search_progress(self, count):
        """Aggiorna il conteggio dinamico durante la ricerca"""
        if self.search_active and not self.search_cancelled:
            self.count_label.setText(t("search.label.found_count", n=count))
            # Forza l'aggiornamento della UI
            from PyQt6.QtCore import QCoreApplication
            QCoreApplication.processEvents()

    
   
    
    def on_activated(self):
        """Carica opzioni dinamiche dal DB"""
        self.log_message("🔧 Avvio caricamento filtri dinamici...", "info")
        
        try:
            # Verifica che esista il file config
            if not Path(self.config_path).exists():
                self.log_message(f"❌ Config non trovato: {self.config_path}", "error")
                return
                
            self.log_message(f"✓ Config trovato: {self.config_path}", "info")
                
            with open(self.config_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)
            
            # Verifica path database
            if 'paths' not in config or 'database' not in config['paths']:
                self.log_message("❌ Path database non configurato nel config", "error")
                return
                
            db_path = config['paths']['database']
            self.log_message(f"📄 Database path dal config: {db_path}", "info")
            
            if not Path(db_path).exists():
                self.log_message(f"❌ Database non trovato: {db_path}", "error")
                return
            
            self.log_message(f"✓ Database trovato: {db_path}", "info")
            
            # Import qui per evitare problemi di percorso
            import sys
            app_dir_str = str(get_app_dir())
            if app_dir_str not in sys.path:
                sys.path.insert(0, app_dir_str)
            
            from db_manager_new import DatabaseManager
            db_manager = DatabaseManager(db_path)
            
            self.log_message("✓ DatabaseManager inizializzato", "info")
            
            # Camera - usa colonne database (consistente con ricerca)
            try:
                query = """
                    SELECT DISTINCT camera_make, camera_model
                    FROM images 
                    WHERE camera_model IS NOT NULL AND camera_model != '' AND camera_model != 'Unknown'
                    ORDER BY camera_make, camera_model
                """
                self.log_message("🔍 Eseguo query camera dalle colonne DB...", "info")
                
                db_manager.cursor.execute(query)
                camera_data = db_manager.cursor.fetchall()
                
                # Combina Make + Model per le camera
                cameras = []
                for make, model in camera_data:
                    if make and model:
                        camera_full = f"{make} {model}"
                        if camera_full not in cameras:
                            cameras.append(camera_full)
                    elif model:
                        if model not in cameras:
                            cameras.append(model)
                
                cameras.sort()
                
                self.log_message(f"📷 Trovate {len(cameras)} camera nel database", "info")
                if cameras:
                    self.log_message(f"Prime 3 camera: {cameras[:3]}", "info")
                
                current_camera = self.camera_combo.currentText()
                current_camera_idx = self.camera_combo.currentIndex()
                self.camera_combo.clear()
                self.camera_combo.addItem(t("search.combo.all_f"))
                
                if cameras:
                    self.camera_combo.addItems(cameras)
                    self.log_message(f"✓ Caricate {len(cameras)} camera nella combo", "info")
                else:
                    self.log_message("⚠️ Nessuna camera trovata nel database", "warning")
                
                # Ripristina selezione precedente se esisteva
                if current_camera_idx > 0 and current_camera:
                    idx = self.camera_combo.findText(current_camera)
                    if idx >= 0:
                        self.camera_combo.setCurrentIndex(idx)
                        self.log_message(f"✓ Ripristinata selezione camera: {current_camera}", "info")
                    
            except Exception as e:
                self.log_message(f"❌ Errore caricamento camera: {e}", "error")
                import traceback
                self.log_message(f"Traceback: {traceback.format_exc()}", "error")
            
            # Lens
            try:
                query = """
                    SELECT DISTINCT lens_model 
                    FROM images 
                    WHERE lens_model IS NOT NULL AND lens_model != '' AND lens_model != 'Unknown'
                    ORDER BY lens_model
                """
                self.log_message("🔍 Eseguo query lens...", "info")
                
                db_manager.cursor.execute(query)
                lenses = [row[0] for row in db_manager.cursor.fetchall()]
                
                self.log_message(f"🔭 Trovate {len(lenses)} lens nel database", "info")
                if lenses:
                    self.log_message(f"Prime 3 lens: {lenses[:3]}", "info")
                
                current_lens = self.lens_combo.currentText()
                current_lens_idx = self.lens_combo.currentIndex()
                self.lens_combo.clear()
                self.lens_combo.addItem(t("search.combo.all_f"))
                
                if lenses:
                    self.lens_combo.addItems(lenses)
                    self.log_message(f"✓ Caricate {len(lenses)} lens nella combo", "info")
                else:
                    self.log_message("⚠️ Nessuna lens trovata nel database", "warning")
                
                # Ripristina selezione precedente se esisteva
                if current_lens_idx > 0 and current_lens:
                    idx = self.lens_combo.findText(current_lens)
                    if idx >= 0:
                        self.lens_combo.setCurrentIndex(idx)
                        self.log_message(f"✓ Ripristinata selezione lens: {current_lens}", "info")
                    
            except Exception as e:
                self.log_message(f"❌ Errore caricamento lens: {e}", "error")
                import traceback
                self.log_message(f"Traceback: {traceback.format_exc()}", "error")
            
            # Formati RAW
            try:
                query = """
                    SELECT DISTINCT raw_format, COUNT(*) as count
                    FROM images 
                    WHERE is_raw = 1 AND raw_format IS NOT NULL AND raw_format != ''
                                GROUP BY raw_format
                               ORDER BY count DESC, raw_format
                """
                self.log_message("🔍 Eseguo query formati RAW...", "info")
                
                db_manager.cursor.execute(query)
                formats_data = db_manager.cursor.fetchall()
                
                # Formatta con conteggio
                formats = []
                for fmt, count in formats_data:
                    display_name = f"{fmt.upper()} ({count})" if count > 1 else fmt.upper()
                    formats.append((fmt, display_name))
                
                self.log_message(f"📁 Trovati {len(formats)} formati RAW nel database", "info")
                
                current_format = self.raw_format_combo.currentText()
                current_format_idx = self.raw_format_combo.currentIndex()
                self.raw_format_combo.clear()
                self.raw_format_combo.addItem(t("search.combo.all_m"))
                
                if formats:
                    for fmt_value, fmt_display in formats:
                        self.raw_format_combo.addItem(fmt_display)
                        # Salva il valore reale come user data
                        self.raw_format_combo.setItemData(self.raw_format_combo.count()-1, fmt_value)
                    
                    self.log_message(f"✓ Caricati {len(formats)} formati RAW nella combo", "info")
                else:
                    self.log_message("⚠️ Nessun formato RAW trovato nel database", "warning")
                    
            except Exception as e:
                self.log_message(f"❌ Errore caricamento formati RAW: {e}", "error")
                import traceback
                self.log_message(f"Traceback: {traceback.format_exc()}", "error")
            
            # Filtri plugin dinamici: popola combobox con valori presenti nel DB
            # Usa connessione separata per evitare conflitti col cursore db_manager
            import sqlite3 as _sqlite3
            try:
                _plugin_conn = _sqlite3.connect(db_path)
                _plugin_cur  = _plugin_conn.cursor()
                _plugin_cur.execute("PRAGMA table_info(images)")
                existing_cols = {row[1] for row in _plugin_cur.fetchall()}
            except Exception as e:
                self.log_message(f"⚠️ Impossibile leggere schema DB per filtri plugin: {e}", "warning")
                existing_cols = set()
                _plugin_conn = None
                _plugin_cur  = None

            if _plugin_cur:
                for field, widget in self._plugin_filter_widgets.items():
                    if not isinstance(widget, QComboBox):
                        continue
                    meta      = self._plugin_filter_meta.get(field, {})
                    db_col    = meta.get('db_column', field)
                    json_path = meta.get('json_extract')
                    enum_all  = meta.get('enum_fields', {})
                    lang      = meta.get('lang', 'it')
                    enum_map  = enum_all.get(lang, enum_all.get('en', {}))
                    try:
                        if db_col not in existing_cols:
                            self.log_message(f"⚠️ Colonna '{db_col}' non nel DB — plugin non ancora eseguito?", "info")
                            continue
                        if json_path:
                            _plugin_cur.execute(
                                f"SELECT DISTINCT json_extract({db_col}, ?) "
                                f"FROM images WHERE {db_col} IS NOT NULL",
                                (json_path,)
                            )
                        else:
                            _plugin_cur.execute(
                                f"SELECT DISTINCT {db_col} FROM images "
                                f"WHERE {db_col} IS NOT NULL AND {db_col} != '' ORDER BY {db_col}"
                            )
                        codes = [row[0] for row in _plugin_cur.fetchall() if row[0]]
                        codes.sort()
                        current_val = widget.currentData()
                        current_text = widget.currentText() if widget.isEditable() else None
                        widget.clear()
                        widget.addItem(t("search.combo.all_m"), None)
                        labels = []
                        for code in codes:
                            label = enum_map.get(code, code) if enum_map else code
                            widget.addItem(label, code)
                            labels.append(label)
                        self.log_message(f"✓ Filtro plugin '{field}': {len(codes)} valori", "info")
                        # Applica QCompleter con MatchContains per ricerca mentre si digita
                        if widget.isEditable():
                            from PyQt6.QtWidgets import QCompleter
                            from PyQt6.QtCore import Qt as _Qt2
                            _completer = QCompleter(labels, widget)
                            _completer.setCaseSensitivity(_Qt2.CaseSensitivity.CaseInsensitive)
                            _completer.setFilterMode(_Qt2.MatchFlag.MatchContains)
                            widget.setCompleter(_completer)
                        # Ripristina selezione precedente
                        if current_val is not None:
                            idx = widget.findData(current_val)
                            if idx >= 0:
                                widget.setCurrentIndex(idx)
                        elif current_text:
                            widget.setCurrentText(current_text)
                    except Exception as e:
                        self.log_message(f"⚠️ Filtro plugin {field}: {e}", "warning")
                _plugin_conn.close()

            # Popola location_text_filter con le foglie distinte di geo_hierarchy
            try:
                import sqlite3 as _sq3
                from PyQt6.QtCore import Qt as _Qt
                _loc_conn = _sq3.connect(db_path)
                rows = _loc_conn.execute(
                    "SELECT DISTINCT geo_hierarchy FROM images "
                    "WHERE geo_hierarchy IS NOT NULL AND geo_hierarchy != ''"
                ).fetchall()
                _loc_conn.close()
                # Estrae solo la foglia (ultimo elemento dopo |) da ogni gerarchia
                _leaves = set()
                for (hier,) in rows:
                    parts = [p.strip() for p in hier.split("|") if p.strip() and p.strip() != "GeOFF"]
                    if parts:
                        _leaves.add(parts[-1])
                current_loc = self.location_text_filter.currentText()
                self.location_text_filter.blockSignals(True)
                self.location_text_filter.clear()
                self.location_text_filter.addItem("")  # voce vuota = nessun filtro
                for leaf in sorted(_leaves):
                    self.location_text_filter.addItem(leaf)
                self.location_text_filter.setCurrentText(current_loc)
                self.location_text_filter.blockSignals(False)
                # Completer case-insensitive per ricerca libera (es. "Sardegna")
                from PyQt6.QtWidgets import QCompleter
                _completer = QCompleter(sorted(_leaves), self.location_text_filter)
                _completer.setCaseSensitivity(_Qt.CaseSensitivity.CaseInsensitive)
                _completer.setFilterMode(_Qt.MatchFlag.MatchContains)
                self.location_text_filter.setCompleter(_completer)
            except Exception as _e:
                self.log_message(f"⚠️ Popolamento posizione: {_e}", "warning")

            self._load_dir_filter(db_manager)
            db_manager.close()
            self.log_message("✓ Caricamento filtri completato", "info")
            
        except Exception as e:
            self.log_message(f"❌ Errore generale caricamento filtri: {e}", "error")
            import traceback
            self.log_message(f"Traceback: {traceback.format_exc()}", "error")
    
    def _has_filters(self):
        """Controlla se almeno un filtro è stato impostato"""
        # Camera/Lens/File Type
        if self.camera_combo.currentIndex() > 0:
            return True
        if self.lens_combo.currentIndex() > 0:
            return True
        if self.filetype_combo.currentIndex() > 0:
            return True
        if self.raw_format_combo.currentIndex() > 0:
            return True
            
        # Focale
        if self.focal_min.value() > 0:
            return True
        if self.focal_max.value() < 2000:
            return True
            
        # ISO
        if self.iso_min.value() > 0:
            return True
        if self.iso_max.value() < 204800:
            return True
            
        # Apertura
        if self.aperture_min.value() > 0.0:
            return True
        if self.aperture_max.value() < 64.0:
            return True
            
        # Flash
        if self.flash_combo.currentIndex() > 0:
            return True

        # Exposure mode
        if self.exposure_combo.currentIndex() > 0:
            return True
            
        # Focale 35mm
        if self.focal35_min.value() > 0:
            return True
        if self.focal35_max.value() < 2000:
            return True
            
        # EV
        if self.ev_min.value() > -5.0:
            return True
        if self.ev_max.value() < 5.0:
            return True
            
        # Orientamento
        if self.orientation_combo.currentIndex() > 0:
            return True
            
        # Data originale
        if self.date_filter_enabled.isChecked():
            return True

        # Qualità
        if self.aesthetic_min.value() > 0.0:
            return True
        if self.aesthetic_max.value() < 10.0:
            return True
        if self.technical_min.value() > 0.0:
            return True
        if self.technical_max.value() < 100.0:
            return True

        # Rating e Color Label
        if self.rating_min.currentIndex() > 0:
            return True
        if self.color_label_filter.currentIndex() > 0:
            return True

        # GPS
        if self.gps_filter_combo.currentIndex() != 0:
            return True
        
        # Filtro B/N
        if self.monochrome_combo.currentIndex() != 0:
            return True

        # Misurazione
        if self.metering_combo.currentIndex() != 0:
            return True

        # Distanza fuoco
        if self.focus_dist_min.value() > -1.0:
            return True
        if self.focus_dist_max.value() < 9999.0:
            return True

        # Modalità scatto
        if self.drive_mode_combo.currentIndex() != 0:
            return True

        # Sync
        if self.sync_filter.isChecked():
            return True
            
        # Data
        if self.date_filter_enabled.isChecked():
            return True

        # Filtri plugin dinamici
        for field, widget in self._plugin_filter_widgets.items():
            if isinstance(widget, QComboBox):
                if widget.currentData() is not None:
                    return True
            else:
                if widget.text().strip():
                    return True

        # Posizione
        if self.location_text_filter.currentText().strip():
            return True
        if self.location_lat_filter.text().strip() and self.location_lon_filter.text().strip():
            return True

        # Directory filter — conta solo se il gruppo è attivo, come in _build_sql_filters
        if (self._dir_widget is not None and self._dir_group.isChecked()
                and self._dir_widget.get_selected_dirs()):
            return True

        return False
