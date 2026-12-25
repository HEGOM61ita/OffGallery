from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QGroupBox,
    QLabel,
    QCheckBox,
    QRadioButton,
    QButtonGroup,
    QScrollArea,
    QFrame,
    QSizePolicy,
    QPushButton,
    QProgressDialog,
    QFileDialog,
    QMessageBox,
    QApplication,
    QLineEdit,
    QDialog,
    QDialogButtonBox,
    QListWidget,
    QListWidgetItem,
    QInputDialog,
)
from PyQt6.QtCore import Qt, pyqtSignal
from pathlib import Path
import os
import yaml
import shutil
import json
from datetime import datetime
import logging
from gui.gallery_widgets import apply_popup_style
from gui.directory_dialog import DirectoryTreeWidget
from xmp_badge_manager import refresh_xmp_badges
from utils.copy_helpers import compute_common_roots, compute_dest_path
from utils.subprocess_utils import subprocess_creation_kwargs
from utils.paths import get_app_dir, get_database_dir
from i18n import t

logger = logging.getLogger(__name__)


def _csv_single_line(value):
    """Riduce un valore a una riga sola per l'export CSV.

    Descrizioni e titoli generati dal LLM possono contenere a capo. Il modulo
    csv li quota correttamente — Excel/LibreOffice rileggono il file senza
    errori — ma aperto in un editor di testo il CSV sembra avere righe spezzate
    a metà. Sostituiamo gli a capo con uno spazio: un record = una riga.
    """
    if value is None:
        return ''
    if not isinstance(value, str):
        return value  # numeri e booleani già formattati a monte
    # \r\n prima di \r e \n isolati, altrimenti CRLF diventa due spazi
    cleaned = value.replace('\r\n', ' ').replace('\r', ' ').replace('\n', ' ')
    # Collassa gli spazi multipli nati dalla sostituzione
    return ' '.join(cleaned.split())


class ExportTab(QWidget):
    """
    Export Tab - Modalità IBRIDA
    Base: opzioni essenziali
    Avanzate: opzioni tecniche e specialistiche
    """
    export_completed = pyqtSignal(int, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.main_window = None
        self.db_manager = None
        self.images_to_export = []
        self.config_path = self._get_config_path()
        self._selected_dirs: list = []
        self._dir_widget = None
        self._dir_status_label = None
        # Colonne CSV aggiuntive dai plugin: lista di (field_name, header_label)
        self._plugin_csv_columns: list = self._discover_plugin_csv_columns()
        self._build_ui()
        self._load_state_from_config()

    def set_main_window(self, main_window):
        self.main_window = main_window

    def set_database_manager(self, db_manager):
        self.db_manager = db_manager
        self._load_dir_filter()

    # ------------------------------------------------------------------
    # UI ROOT
    # ------------------------------------------------------------------

    def _build_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)

        container = QWidget()
        scroll_layout = QVBoxLayout(container)
        scroll_layout.setSpacing(14)
        scroll_layout.setContentsMargins(12, 12, 12, 12)

        # === SEZIONI ===
        scroll_layout.addWidget(self._selection_group())
        scroll_layout.addWidget(self._export_format_group())
        scroll_layout.addWidget(self._export_path_group())
        scroll_layout.addWidget(self._advanced_group())
        scroll_layout.addWidget(self._export_group())

        scroll_layout.addStretch(1)

        # Connetti format_sidecar alla sezione destinazione
        # (embedded e copy sono già collegati nei rispettivi toggle)
        self.format_sidecar.toggled.connect(self._update_destination_ui)
        self.format_sidecar.toggled.connect(self.sidecar_naming_widget.setEnabled)
        # Salva la preferenza naming in config ogni volta che cambia
        self.sidecar_lr.toggled.connect(self._save_state_to_config)
        self.sidecar_dt.toggled.connect(self._save_state_to_config)

        # Stato iniziale della sezione destinazione
        self._update_destination_ui()

        scroll.setWidget(container)
        root_layout.addWidget(scroll)

    def set_images(self, images):
        """Imposta immagini da esportare (chiamato da Gallery)."""
        self.images_to_export = images
        count = len(images)
        if count == 0:
            self.selection_info.setText(t("export.label.no_selection"))
        else:
            self.selection_info.setText(t("export.label.selection_count", count=count))
        self._update_export_btn()



    # ------------------------------------------------------------------
    # EXPORT FORMAT
    # ------------------------------------------------------------------
    
    def _export_format_group(self) -> QGroupBox:
        box = QGroupBox(t("export.group.what_to_export"))
        layout = QVBoxLayout(box)
        layout.setSpacing(8)
        layout.setContentsMargins(12, 10, 12, 10)

        # --- Preset bar ---
        preset_bar = QWidget()
        preset_layout = QHBoxLayout(preset_bar)
        preset_layout.setContentsMargins(0, 0, 0, 0)
        preset_layout.setSpacing(8)

        preset_label = QLabel(t("export.label.presets"))
        preset_label.setStyleSheet("font-size: 11px; color: #555;")
        preset_layout.addWidget(preset_label)

        save_preset_btn = QPushButton(t("export.btn.save_preset"))
        save_preset_btn.setFixedHeight(26)
        save_preset_btn.clicked.connect(self.save_export_preset_dialog)
        preset_layout.addWidget(save_preset_btn)

        load_preset_btn = QPushButton(t("export.btn.load_preset"))
        load_preset_btn.setFixedHeight(26)
        load_preset_btn.clicked.connect(self.load_export_preset_dialog)
        preset_layout.addWidget(load_preset_btn)

        preset_layout.addStretch()
        layout.addWidget(preset_bar)

        # Separatore sottile sotto la preset bar
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setFrameShadow(QFrame.Shadow.Sunken)
        sep.setStyleSheet("color: #d0d8e0; margin: 2px 0px 6px 0px;")
        layout.addWidget(sep)

        # --- XMP sidecar ---
        self.format_sidecar = QCheckBox(t("export.check.xmp_sidecar"))
        self.format_sidecar.setToolTip(t("export.tooltip.xmp_sidecar"))

        # Radio naming sidecar — barra blu sotto il checkbox XMP sidecar
        self.sidecar_lr = QRadioButton(t("export.radio.sidecar_lr"))
        self.sidecar_lr.setToolTip(t("export.tooltip.sidecar_lr"))
        self.sidecar_lr.setChecked(True)
        self.sidecar_lr.setStyleSheet("color: #87CEEB; font-size: 11px; background: transparent;")
        self.sidecar_dt = QRadioButton(t("export.radio.sidecar_dt"))
        self.sidecar_dt.setToolTip(t("export.tooltip.sidecar_dt"))
        self.sidecar_dt.setStyleSheet("color: #87CEEB; font-size: 11px; background: transparent;")
        self.sidecar_naming_group = QButtonGroup(self)
        self.sidecar_naming_group.addButton(self.sidecar_lr)
        self.sidecar_naming_group.addButton(self.sidecar_dt)
        naming_bar = QWidget()
        naming_bar.setStyleSheet("background-color: #1a3a50; border-radius: 4px;")
        naming_row = QHBoxLayout(naming_bar)
        naming_row.setContentsMargins(10, 4, 10, 4)
        naming_row.setSpacing(10)
        lbl_naming = QLabel(t("sidecar.mode.label"))
        lbl_naming.setStyleSheet("color: #87CEEB; font-size: 11px; font-weight: bold; background: transparent;")
        naming_row.addWidget(lbl_naming)
        naming_row.addWidget(self.sidecar_lr)
        naming_row.addWidget(self.sidecar_dt)
        naming_row.addStretch()
        self.sidecar_naming_widget = naming_bar

        # --- XMP embedded + opzione DNG indentata ---
        self.format_embedded = QCheckBox(t("export.check.xmp_embedded"))
        self.format_embedded.setToolTip(t("export.tooltip.xmp_embedded"))

        self.dng_allow_embedded = QCheckBox(t("export.check.dng_embedded"))
        self.dng_allow_embedded.setChecked(False)
        self.dng_allow_embedded.setEnabled(False)
        self.dng_allow_embedded.setToolTip(t("export.tooltip.dng_embedded"))
        dng_widget = QWidget()
        dng_layout = QVBoxLayout(dng_widget)
        dng_layout.setContentsMargins(24, 2, 0, 2)
        dng_layout.setSpacing(0)
        dng_layout.addWidget(self.dng_allow_embedded)
        self.dng_options_widget = dng_widget

        self.format_embedded.toggled.connect(self._on_embedded_toggled)

        # --- CSV ---
        self.format_csv = QCheckBox(t("export.check.csv"))
        self.format_csv.setToolTip(t("export.tooltip.csv"))

        self.csv_exclude_gps = QCheckBox(t("export.check.exclude_gps"))
        self.csv_exclude_gps.setChecked(False)
        self.csv_exclude_gps.setToolTip(t("export.tooltip.exclude_gps"))
        self.csv_exclude_gps.setEnabled(False)

        self.csv_exclude_exif = QCheckBox(t("export.check.exclude_exif"))
        self.csv_exclude_exif.setChecked(False)
        self.csv_exclude_exif.setToolTip(t("export.tooltip.exclude_exif"))
        self.csv_exclude_exif.setEnabled(False)

        # --- Directory CSV (indentata sotto la spunta CSV) ---
        self.csv_dir_label = QLabel(t("export.label.csv_dir"))
        self.csv_dir_label.setEnabled(False)
        self.csv_dir_input = QLineEdit()
        self.csv_dir_input.setPlaceholderText(t("export.placeholder.csv_dir"))
        self.csv_dir_input.setEnabled(False)
        self.csv_browse_btn = QPushButton("📂")
        self.csv_browse_btn.setMaximumWidth(40)
        self.csv_browse_btn.setEnabled(False)
        self.csv_browse_btn.clicked.connect(self._browse_csv_dir)

        csv_dir_row = QWidget()
        csv_dir_layout = QHBoxLayout(csv_dir_row)
        csv_dir_layout.setContentsMargins(0, 0, 0, 0)
        csv_dir_layout.setSpacing(6)
        csv_dir_layout.addWidget(self.csv_dir_label)
        csv_dir_layout.addWidget(self.csv_dir_input)
        csv_dir_layout.addWidget(self.csv_browse_btn)

        csv_sub_widget = QWidget()
        csv_sub_layout = QVBoxLayout(csv_sub_widget)
        csv_sub_layout.setContentsMargins(24, 2, 0, 2)
        csv_sub_layout.setSpacing(0)
        csv_sub_layout.addWidget(csv_dir_row)
        self.csv_dir_widget = csv_sub_widget

        # --- Copia file + opzioni indentate ---
        self.format_copy = QCheckBox(t("export.check.copy_originals"))
        self.format_copy.setToolTip(t("export.tooltip.copy_originals"))

        self.copy_exclude_gps = QCheckBox(t("export.check.exclude_gps"))
        self.copy_exclude_gps.setChecked(False)
        self.copy_exclude_gps.setToolTip(t("export.tooltip.exclude_gps"))
        self.copy_exclude_gps.setEnabled(False)

        self.copy_exclude_exif = QCheckBox(t("export.check.exclude_exif"))
        self.copy_exclude_exif.setChecked(False)
        self.copy_exclude_exif.setToolTip(t("export.tooltip.exclude_exif"))
        self.copy_exclude_exif.setEnabled(False)

        self.copy_preserve_structure = QCheckBox(t("export.check.preserve_structure"))
        self.copy_preserve_structure.setToolTip(t("export.tooltip.preserve_structure"))
        self.copy_preserve_structure.setEnabled(False)

        self.copy_overwrite = QCheckBox(t("export.check.copy_overwrite"))
        self.copy_overwrite.setToolTip(t("export.tooltip.copy_overwrite"))
        self.copy_overwrite.setEnabled(False)

        copy_options_widget = QWidget()
        copy_options_layout = QVBoxLayout(copy_options_widget)
        copy_options_layout.setContentsMargins(24, 2, 0, 2)
        copy_options_layout.setSpacing(4)
        copy_options_layout.addWidget(self.copy_preserve_structure)
        copy_options_layout.addWidget(self.copy_overwrite)
        self.copy_options_widget = copy_options_widget

        # --- Default e segnali ---
        self.format_sidecar.setChecked(True)
        self.csv_dir_widget.setVisible(False)
        self.format_copy.toggled.connect(self._on_copy_toggled)
        self.format_csv.toggled.connect(self._on_csv_toggled)

        def _section_label(icon, text):
            """Etichetta di sezione con icona e testo in grassetto — colore ambra tab attivo"""
            lbl = QLabel(f"{icon}  {text}")
            lbl.setStyleSheet(
                "font-weight: bold; font-size: 11px; color: #C88B2E; padding: 2px 0px;"
            )
            return lbl

        def _separator():
            """Linea divisoria orizzontale — Plain + background per colore uniforme"""
            line = QFrame()
            line.setFixedHeight(1)
            line.setStyleSheet("background-color: #d0d8e0; margin: 4px 0px;")
            return line

        # --- Layout: sezione XMP ---
        layout.addWidget(_section_label("📋", t("export.section.xmp")))
        layout.addWidget(self.format_sidecar)
        layout.addWidget(self.sidecar_naming_widget)
        layout.addWidget(self.format_embedded)
        layout.addWidget(self.dng_options_widget)

        # --- Separatore ---
        layout.addWidget(_separator())

        # --- Sezione CSV ---
        layout.addWidget(_section_label("📊", t("export.section.csv")))
        csv_row_widget = QWidget()
        csv_row = QHBoxLayout(csv_row_widget)
        csv_row.setContentsMargins(0, 0, 0, 0)
        csv_row.setSpacing(16)
        csv_row.addWidget(self.format_csv)
        csv_row.addWidget(self.csv_exclude_gps)
        csv_row.addWidget(self.csv_exclude_exif)
        csv_row.addStretch()
        layout.addWidget(csv_row_widget)
        layout.addWidget(self.csv_dir_widget)

        # --- Separatore ---
        layout.addWidget(_separator())

        # --- Sezione file immagini ---
        layout.addWidget(_section_label("🖼", t("export.section.files")))
        copy_row_widget = QWidget()
        copy_row = QHBoxLayout(copy_row_widget)
        copy_row.setContentsMargins(0, 0, 0, 0)
        copy_row.setSpacing(16)
        copy_row.addWidget(self.format_copy)
        copy_row.addWidget(self.copy_exclude_gps)
        copy_row.addWidget(self.copy_exclude_exif)
        copy_row.addStretch()
        layout.addWidget(copy_row_widget)
        layout.addWidget(self.copy_options_widget)

        return box

    def _on_embedded_toggled(self, checked):
        """Abilita/disabilita opzione DNG embedded e aggiorna sezione destinazione"""
        self.dng_allow_embedded.setEnabled(checked)
        if not checked:
            self.dng_allow_embedded.setChecked(False)
        self._update_destination_ui()

    def _on_copy_toggled(self, checked):
        """Abilita opzioni copia e aggiorna sezione destinazione"""
        self.copy_preserve_structure.setEnabled(checked)
        self.copy_overwrite.setEnabled(checked)
        self.copy_exclude_gps.setEnabled(checked)
        self.copy_exclude_exif.setEnabled(checked)
        self._update_destination_ui()
    
    # ------------------------------------------------------------------
    # EXPORT PATH
    # ------------------------------------------------------------------
    
    def _export_path_group(self) -> QGroupBox:
        box = QGroupBox(t("export.group.destination"))
        layout = QVBoxLayout(box)
        layout.setSpacing(8)
        layout.setContentsMargins(12, 10, 12, 10)

        # --- Blocco XMP: visibile solo quando XMP sidecar/embedded è attivo ---
        xmp_dest_widget = QWidget()
        xmp_dest_layout = QVBoxLayout(xmp_dest_widget)
        xmp_dest_layout.setContentsMargins(0, 0, 0, 4)
        xmp_dest_layout.setSpacing(4)

        xmp_dest_header = QLabel(t("export.label.xmp_dest"))
        xmp_dest_header.setStyleSheet("font-weight: bold;")

        self.path_original = QRadioButton(t("export.radio.xmp_original"))
        self.path_original.setToolTip(t("export.tooltip.xmp_original"))
        self.path_single = QRadioButton(t("export.radio.xmp_single"))
        self.path_single.setToolTip(t("export.tooltip.xmp_single"))

        self.path_original.setChecked(True)
        self.path_group = QButtonGroup(self)
        self.path_group.addButton(self.path_original, 0)
        self.path_group.addButton(self.path_single, 1)

        xmp_dest_layout.addWidget(xmp_dest_header)
        xmp_dest_layout.addWidget(self.path_original)
        xmp_dest_layout.addWidget(self.path_single)
        self.xmp_dest_widget = xmp_dest_widget

        # --- Picker directory di output: label e visibilità dinamiche ---
        dir_row_widget = QWidget()
        dir_row_layout = QHBoxLayout(dir_row_widget)
        dir_row_layout.setContentsMargins(0, 0, 0, 0)

        self.output_dir_label = QLabel(t("export.label.dir_output"))
        self.output_dir_input = QLineEdit()
        self.output_dir_input.setPlaceholderText(t("export.placeholder.output_dir"))

        self.browse_btn = QPushButton("📂")
        self.browse_btn.setMaximumWidth(40)
        self.browse_btn.clicked.connect(self._browse_output_dir)

        dir_row_layout.addWidget(self.output_dir_label)
        dir_row_layout.addWidget(self.output_dir_input)
        dir_row_layout.addWidget(self.browse_btn)
        self.dir_row_widget = dir_row_widget

        # --- Info contestuale (testo dinamico) ---
        self.path_info = QLabel()
        self.path_info.setWordWrap(True)
        self.path_info.setStyleSheet("color: gray; font-size: 10px;")

        # Segnali radio XMP
        self.path_original.toggled.connect(self._on_path_mode_changed)
        self.path_single.toggled.connect(self._on_path_mode_changed)

        # Layout finale
        layout.addWidget(self.xmp_dest_widget)
        layout.addWidget(self.dir_row_widget)
        layout.addWidget(self.path_info)

        return box

    def _browse_output_dir(self):
        """Seleziona directory output"""
        directory = QFileDialog.getExistingDirectory(
            self,
            t("export.dialog.select_output_dir"),
            self.output_dir_input.text() or ""
        )
        if directory:
            self.output_dir_input.setText(directory)

    def _browse_csv_dir(self):
        """Seleziona directory output CSV"""
        directory = QFileDialog.getExistingDirectory(
            self,
            t("export.dialog.select_csv_dir"),
            self.csv_dir_input.text() or ""
        )
        if directory:
            self.csv_dir_input.setText(directory)

    def _on_csv_toggled(self, checked):
        """Abilita/disabilita campo directory CSV e opzioni esclusione"""
        self.csv_dir_label.setEnabled(checked)
        self.csv_dir_input.setEnabled(checked)
        self.csv_browse_btn.setEnabled(checked)
        self.csv_dir_widget.setVisible(checked)
        self.csv_exclude_gps.setEnabled(checked)
        self.csv_exclude_exif.setEnabled(checked)
        self._update_destination_ui()

    def _on_path_mode_changed(self):
        """Aggiorna UI destinazione al cambio radio XMP"""
        self._update_destination_ui()

    def _update_destination_ui(self):
        """
        Aggiorna la sezione Destinazione in base a cosa è selezionato:
        - Blocco radio XMP visibile solo se XMP (sidecar/embedded) è attivo
        - Picker directory visibile e con label contestuale
        - Info text esplicativo della combinazione attiva
        """
        has_xmp  = self.format_sidecar.isChecked() or self.format_embedded.isChecked()
        has_copy = self.format_copy.isChecked()
        xmp_to_output = has_xmp and self.path_single.isChecked()

        # Radio XMP: compare solo se c'è qualcosa da scrivere come XMP
        self.xmp_dest_widget.setVisible(has_xmp)

        # "Mantieni struttura" vale per la copia e anche per i sidecar XMP scritti in
        # una directory unica: senza struttura due foto omonime avrebbero lo stesso .xmp
        self.copy_preserve_structure.setEnabled(
            has_copy or (self.format_sidecar.isChecked() and self.path_single.isChecked()))

        # Picker directory: serve per copia (sempre) e per XMP→directory
        need_dir = has_copy or xmp_to_output
        self.dir_row_widget.setVisible(need_dir)

        # Label e info contestuali
        has_csv = self.format_csv.isChecked()
        if has_copy and has_xmp:
            self.output_dir_label.setText(t("export.label.dir_output"))
            if self.path_original.isChecked():
                self.path_info.setText(t("export.label.dir_info_xmp_copy"))
            else:
                self.path_info.setText(t("export.label.dir_info_both_output"))
        elif has_copy:
            self.output_dir_label.setText(t("export.label.dir_copy"))
            self.path_info.setText("")
        elif xmp_to_output:
            self.output_dir_label.setText(t("export.label.dir_xmp"))
            self.path_info.setText("")
        else:
            self.path_info.setText("")

    # ------------------------------------------------------------------
    # ADVANCED
    # ------------------------------------------------------------------

    def _advanced_group(self) -> QGroupBox:
        box = QGroupBox(t("export.group.xmp_behavior"))
        layout = QVBoxLayout(box)
        layout.setSpacing(8)
        layout.setContentsMargins(12, 10, 12, 10)

        # Sezione: Opzioni XMP — controllo indipendente per campo
        xmp_section = QGroupBox(t("export.group.xmp_section"))
        xmp_layout = QVBoxLayout(xmp_section)
        xmp_layout.setSpacing(5)

        self.xmp_merge_keywords = QCheckBox(t("export.check.merge_keywords"))
        self.xmp_merge_keywords.setChecked(True)
        self.xmp_merge_keywords.setToolTip(t("export.tooltip.merge_keywords"))

        self.xmp_overwrite_ai_tags = QCheckBox(t("export.check.overwrite_ai_tags"))
        self.xmp_overwrite_ai_tags.setChecked(False)
        self.xmp_overwrite_ai_tags.setToolTip(t("export.tooltip.overwrite_ai_tags"))

        self.xmp_preserve_title = QCheckBox(t("export.check.preserve_title"))
        self.xmp_preserve_title.setChecked(True)
        self.xmp_preserve_title.setToolTip(t("export.tooltip.preserve_title"))

        self.xmp_preserve_description = QCheckBox(t("export.check.preserve_description"))
        self.xmp_preserve_description.setChecked(True)
        self.xmp_preserve_description.setToolTip(t("export.tooltip.preserve_description"))

        self.xmp_preserve_rating = QCheckBox(t("export.check.preserve_rating"))
        self.xmp_preserve_rating.setChecked(True)
        self.xmp_preserve_rating.setToolTip(t("export.tooltip.preserve_rating"))

        self.xmp_preserve_color_label = QCheckBox(t("export.check.preserve_color_label"))
        self.xmp_preserve_color_label.setChecked(True)
        self.xmp_preserve_color_label.setToolTip(t("export.tooltip.preserve_color_label"))

        # Nota: namespace Lightroom sempre preservati
        note = QLabel(t("export.label.lr_namespace_note"))
        note.setStyleSheet("color: gray; font-style: italic; font-size: 10px;")

        for cb in [self.xmp_merge_keywords, self.xmp_overwrite_ai_tags,
                   self.xmp_preserve_title, self.xmp_preserve_description,
                   self.xmp_preserve_rating, self.xmp_preserve_color_label]:
            xmp_layout.addWidget(cb)
        xmp_layout.addWidget(note)

        layout.addWidget(xmp_section)

        return box

    # ------------------------------------------------------------------
    # SELECTION (Esistente)
    # ------------------------------------------------------------------

    def _selection_group(self) -> QGroupBox:
        box = QGroupBox(t("export.group.selection"))
        layout = QVBoxLayout(box)
        layout.setSpacing(8)
        layout.setContentsMargins(12, 10, 12, 10)

        # --- Radio: sorgente ---
        self.src_gallery_radio = QRadioButton(t("export.radio.src_gallery"))
        self.src_gallery_radio.setChecked(True)
        self.src_dir_radio = QRadioButton(t("export.radio.src_directory"))
        self._src_group = QButtonGroup(self)
        self._src_group.addButton(self.src_gallery_radio, 0)
        self._src_group.addButton(self.src_dir_radio, 1)

        radio_row = QHBoxLayout()
        radio_row.setSpacing(16)
        radio_row.addWidget(self.src_gallery_radio)
        radio_row.addWidget(self.src_dir_radio)
        radio_row.addStretch()
        layout.addLayout(radio_row)

        # --- Label info selezione gallery ---
        self.selection_info = QLabel(t("export.label.no_selection"))
        self.selection_info.setStyleSheet("color: #888; font-style: italic; font-size: 11px;")
        layout.addWidget(self.selection_info)

        # --- Albero directory (visibile solo con src_dir_radio) ---
        self._dir_group_widget = QWidget()
        dir_layout = QVBoxLayout(self._dir_group_widget)
        dir_layout.setContentsMargins(0, 4, 0, 0)
        dir_layout.setSpacing(4)

        self._dir_status_label = QLabel(t("export.label.dir_all_db"))
        self._dir_status_label.setStyleSheet("color: #C88B2E; font-size: 11px; font-weight: bold;")
        dir_layout.addWidget(self._dir_status_label)

        self._dir_widget = DirectoryTreeWidget(self._dir_group_widget)
        self._dir_widget.tree.setMinimumHeight(160)
        self._dir_widget.setMaximumHeight(380)
        self._dir_widget.selection_changed.connect(self._on_dir_selection_changed)
        dir_layout.addWidget(self._dir_widget)

        self._dir_group_widget.setVisible(False)
        layout.addWidget(self._dir_group_widget)

        # --- Segnali radio ---
        self.src_gallery_radio.toggled.connect(self._on_source_mode_changed)
        self.src_dir_radio.toggled.connect(self._on_source_mode_changed)

        return box

    def _on_source_mode_changed(self):
        """Mostra/nasconde il pannello directory e aggiorna il pulsante export."""
        use_dir = self.src_dir_radio.isChecked()
        self._dir_group_widget.setVisible(use_dir)
        self.selection_info.setVisible(not use_dir)
        self._update_export_btn()

    def _on_dir_selection_changed(self, selected_dirs: list):
        self._selected_dirs = selected_dirs
        if selected_dirs:
            n = len(selected_dirs)
            self._dir_status_label.setText(t("export.label.dir_selected", n=n))
        else:
            self._dir_status_label.setText(t("export.label.dir_all_db"))
        self._update_export_btn()

    def _update_export_btn(self):
        """Abilita il pulsante export se c'è una sorgente valida."""
        if not hasattr(self, 'export_btn'):
            return
        if self.src_gallery_radio.isChecked():
            self.export_btn.setEnabled(len(self.images_to_export) > 0)
        else:
            self.export_btn.setEnabled(self.db_manager is not None)

    def _load_dir_filter(self):
        """Carica l'albero directory dal DB."""
        if not self._dir_widget or not self.db_manager:
            return
        try:
            self.db_manager.cursor.execute(
                "SELECT filepath FROM images WHERE filepath IS NOT NULL"
            )
            dir_counts = {}
            for (fp,) in self.db_manager.cursor.fetchall():
                d = str(Path(fp).parent)
                dir_counts[d] = dir_counts.get(d, 0) + 1
            # refresh() ricostruisce l'albero da zero (tree.clear()): senza
            # rimetterle, le cartelle spuntate dall'utente si perderebbero a
            # ogni ritorno sulla scheda.
            self._dir_widget.refresh(dir_counts, pre_selected=list(self._selected_dirs or []))
        except Exception as e:
            logger.warning(f"Caricamento albero directory export: {e}", exc_info=True)

    def _get_images_from_db(self) -> list:
        """Carica le immagini dal DB filtrate per directory selezionate."""
        if not self.db_manager:
            return []
        try:
            if self._selected_dirs:
                clauses = " OR ".join(["filepath LIKE ?" for _ in self._selected_dirs])
                params = [str(d) + "%" for d in self._selected_dirs]
                where = f"WHERE ({clauses})"
            else:
                where = ""
                params = []
            self.db_manager.cursor.execute(
                f"SELECT * FROM images {where} ORDER BY filepath", params
            )
            rows = self.db_manager.cursor.fetchall()
            cols = [desc[0] for desc in self.db_manager.cursor.description]

            # Costruisce oggetti compatibili con image_item usato nell'export
            class _FakeItem:
                def __init__(self, data):
                    self.image_data = data
                    self.filepath = data.get('filepath', '')

            return [_FakeItem(dict(zip(cols, row))) for row in rows]
        except Exception as e:
            logger.error(f"Errore caricamento immagini da DB per export: {e}", exc_info=True)
            return []

    # ------------------------------------------------------------------
    # EXPORT ACTION
    # ------------------------------------------------------------------

    def _export_group(self) -> QGroupBox:
        box = QGroupBox(t("export.group.action"))
        layout = QVBoxLayout(box)
        layout.setSpacing(8)
        layout.setContentsMargins(12, 10, 12, 10)

        info_label = QLabel(t("export.label.action_info"))
        info_label.setWordWrap(True)
        info_label.setStyleSheet("color: #888; font-style: italic; margin-bottom: 10px;")
        layout.addWidget(info_label)

        # Pulsante export
        self.export_btn = QPushButton(t("export.btn.start_export"))
        self.export_btn.setEnabled(False)
        self.export_btn.clicked.connect(self._do_export)
        self.export_btn.setStyleSheet("""
            QPushButton {
                font-size: 14px;
                font-weight: bold;
                padding: 12px;
                background-color: #2E8B57;
                color: white;
                border-radius: 5px;
            }
            QPushButton:hover {
                background-color: #3CB371;
            }
            QPushButton:disabled {
                background-color: #555;
                color: #999;
            }
        """)
        layout.addWidget(self.export_btn)

        return box
    # ------------------------------------------------------------------
    # CONFIG PATH
    # ------------------------------------------------------------------

    def _get_config_path(self) -> str:
        """Trova il percorso di config_new.yaml"""
        app_dir = get_app_dir()
        for p in [app_dir / 'config_new.yaml', Path.cwd() / 'config_new.yaml']:
            if p.exists():
                return str(p)
        return str(app_dir / 'config_new.yaml')

    def _discover_plugin_csv_columns(self) -> list:
        """Ritorna lista di (field_name, header_label) dai plugin con output_fields."""
        plugins_dir = get_app_dir() / 'plugins'
        columns = []
        if not plugins_dir.is_dir():
            return columns
        # Determina lingua corrente
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                _cfg = yaml.safe_load(f) or {}
            _lang = _cfg.get('ui', {}).get('language', 'it')
        except Exception:
            _lang = 'it'
        manifests = []
        for manifest_path in sorted(plugins_dir.rglob('manifest.json')):
            try:
                with open(manifest_path, 'r', encoding='utf-8') as f:
                    manifest = json.load(f)
                if manifest.get('type') == 'standalone' and manifest.get('output_fields'):
                    manifests.append(manifest)
            except Exception:
                pass
        manifests.sort(key=lambda m: m.get('priority', 100))
        for manifest in manifests:
            _labels = manifest.get('labels', {}).get(_lang, manifest.get('labels', {}).get('it', {}))
            for field in manifest.get('output_fields', []):
                label = _labels.get(field, field)
                columns.append((field, label))
        return columns

    # ------------------------------------------------------------------
    # PERSISTENZA STATO (config_new.yaml)
    # ------------------------------------------------------------------

    def _get_export_params(self) -> dict:
        """Raccoglie lo stato corrente di tutti i widget export"""
        return {
            'format': {
                'sidecar':                 self.format_sidecar.isChecked(),
                'sidecar_naming':          'extended' if self.sidecar_dt.isChecked() else 'standard',
                'embedded':                self.format_embedded.isChecked(),
                'dng_allow_embedded':      self.dng_allow_embedded.isChecked(),
                'csv':                     self.format_csv.isChecked(),
                'csv_dir':                 self.csv_dir_input.text().strip(),
                'copy':                    self.format_copy.isChecked(),
                'copy_preserve_structure': self.copy_preserve_structure.isChecked(),
                'copy_overwrite':          self.copy_overwrite.isChecked(),
                'copy_exclude_gps':        self.copy_exclude_gps.isChecked(),
                'copy_exclude_exif':       self.copy_exclude_exif.isChecked(),
                'csv_exclude_gps':         self.csv_exclude_gps.isChecked(),
                'csv_exclude_exif':        self.csv_exclude_exif.isChecked(),
            },
            'advanced': {
                'xmp_merge_keywords':        self.xmp_merge_keywords.isChecked(),
                'xmp_overwrite_ai_tags':     self.xmp_overwrite_ai_tags.isChecked(),
                'xmp_preserve_title':        self.xmp_preserve_title.isChecked(),
                'xmp_preserve_description':  self.xmp_preserve_description.isChecked(),
                'xmp_preserve_rating':       self.xmp_preserve_rating.isChecked(),
                'xmp_preserve_color_label':  self.xmp_preserve_color_label.isChecked(),
            },
        }

    def _set_export_params(self, params: dict):
        """Ripristina lo stato di tutti i widget dai parametri salvati"""
        fmt = params.get('format', {})
        adv = params.get('advanced', {})

        def _set(widget, key, default):
            val = fmt.get(key, default)
            widget.blockSignals(True)
            widget.setChecked(val)
            widget.blockSignals(False)

        _set(self.format_sidecar,              'sidecar',                 True)
        naming = fmt.get('sidecar_naming', 'standard')
        # retrocompatibilità con vecchi valori 'lightroom'/'darktable'
        if naming == 'darktable':
            naming = 'extended'
        elif naming == 'lightroom':
            naming = 'standard'
        self.sidecar_lr.setChecked(naming != 'extended')
        self.sidecar_dt.setChecked(naming == 'extended')
        self.sidecar_naming_widget.setEnabled(fmt.get('sidecar', True))
        _set(self.format_embedded,             'embedded',                False)
        _set(self.dng_allow_embedded,          'dng_allow_embedded',      False)
        _set(self.format_csv,                  'csv',                     False)
        self.csv_dir_input.setText(fmt.get('csv_dir', ''))
        _set(self.format_copy,                 'copy',                    False)
        _set(self.copy_preserve_structure,     'copy_preserve_structure', False)
        _set(self.copy_overwrite,              'copy_overwrite',          False)
        _set(self.copy_exclude_gps,            'copy_exclude_gps',        False)
        _set(self.copy_exclude_exif,           'copy_exclude_exif',       False)
        _set(self.csv_exclude_gps,             'csv_exclude_gps',         False)
        _set(self.csv_exclude_exif,            'csv_exclude_exif',        False)

        def _set_adv(widget, key, default):
            val = adv.get(key, default)
            widget.blockSignals(True)
            widget.setChecked(val)
            widget.blockSignals(False)

        _set_adv(self.xmp_merge_keywords,       'xmp_merge_keywords',       True)
        _set_adv(self.xmp_overwrite_ai_tags,    'xmp_overwrite_ai_tags',    False)
        _set_adv(self.xmp_preserve_title,       'xmp_preserve_title',       True)
        _set_adv(self.xmp_preserve_description, 'xmp_preserve_description', True)
        _set_adv(self.xmp_preserve_rating,      'xmp_preserve_rating',      True)
        _set_adv(self.xmp_preserve_color_label, 'xmp_preserve_color_label', True)

        # Aggiorna enabled/disabled dei controlli dipendenti
        self._on_copy_toggled(self.format_copy.isChecked())
        self._on_csv_toggled(self.format_csv.isChecked())
        self._on_embedded_toggled(self.format_embedded.isChecked())
        self._update_destination_ui()

    def _load_state_from_config(self):
        """Carica stato export da config_new.yaml (chiamato all'avvio)"""
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)
            export_cfg = config.get('export', {})
            if export_cfg:
                self._set_export_params(export_cfg)
        except Exception as e:
            logger.warning(f"Impossibile caricare stato export dal config: {e}")

    def _save_state_to_config(self):
        """Salva stato export corrente in config_new.yaml"""
        try:
            config_path = Path(self.config_path)
            with open(config_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f) or {}

            # Backup prima di scrivere
            import shutil as _shutil
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup = config_path.with_name(f"{config_path.name}_BACKUP_{timestamp}.yaml")
            _shutil.copy2(config_path, backup)

            config['export'] = self._get_export_params()

            with open(config_path, 'w', encoding='utf-8') as f:
                yaml.dump(config, f, allow_unicode=True, default_flow_style=False)
        except Exception as e:
            logger.warning(f"Impossibile salvare stato export nel config: {e}")

    # ------------------------------------------------------------------
    # PRESET SALVATI (database/saved_exports.json)
    # ------------------------------------------------------------------

    def _saved_exports_path(self) -> Path:
        return get_database_dir() / 'saved_exports.json'

    def _load_saved_exports(self) -> list:
        path = self._saved_exports_path()
        try:
            if path.exists():
                with open(path, 'r', encoding='utf-8') as f:
                    return json.load(f)
        except Exception:
            pass
        return []

    def _save_saved_exports(self, exports: list):
        path = self._saved_exports_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(exports, f, ensure_ascii=False, indent=2)

    def save_export_preset_dialog(self):
        """Dialogo per salvare la configurazione export corrente con un nome"""
        params = self._get_export_params()
        exports = self._load_saved_exports()
        existing_names = [e['name'] for e in exports]

        name, ok = QInputDialog.getText(
            self, t("export.dialog.save_title"), t("export.dialog.save_name_label")
        )
        if not ok or not name.strip():
            return
        name = name.strip()

        # Gestione duplicati
        while name in existing_names:
            answer = QMessageBox.question(
                self,
                t("export.msg.duplicate_name_title"),
                t("export.msg.duplicate_name_overwrite", name=name),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if answer == QMessageBox.StandardButton.Yes:
                exports = [e for e in exports if e['name'] != name]
                break
            name, ok = QInputDialog.getText(
                self, t("export.dialog.save_title"), t("export.msg.duplicate_name_input")
            )
            if not ok or not name.strip():
                return
            name = name.strip()

        exports.append({
            'name': name,
            'created': datetime.now().strftime("%Y-%m-%d"),
            'params': params,
        })
        self._save_saved_exports(exports)
        QMessageBox.information(
            self,
            t("export.msg.saved_title"),
            t("export.msg.saved_msg", name=name),
        )

    def load_export_preset_dialog(self):
        """Dialogo per caricare o eliminare un preset export salvato"""
        exports = self._load_saved_exports()
        if not exports:
            QMessageBox.information(self, t("export.msg.no_saved_title"), t("export.msg.no_saved"))
            return

        dialog = QDialog(self)
        dialog.setWindowTitle(t("export.dialog.load_title"))
        dialog.resize(400, 280)
        apply_popup_style(dialog)

        dlg_layout = QVBoxLayout(dialog)

        list_widget = QListWidget()
        for e in exports:
            item = QListWidgetItem(f"{e['name']}  ({e.get('created', '')})")
            item.setData(Qt.ItemDataRole.UserRole, e)
            list_widget.addItem(item)
        list_widget.setCurrentRow(0)
        list_widget.itemDoubleClicked.connect(lambda: dialog.accept())
        dlg_layout.addWidget(list_widget)

        btn_box = QDialogButtonBox()
        load_btn  = btn_box.addButton(t("export.dialog.btn_load"),   QDialogButtonBox.ButtonRole.AcceptRole)
        del_btn   = btn_box.addButton(t("export.dialog.btn_delete"),  QDialogButtonBox.ButtonRole.DestructiveRole)
        cancel_btn = btn_box.addButton(t("export.dialog.btn_cancel"), QDialogButtonBox.ButtonRole.RejectRole)
        load_btn.clicked.connect(dialog.accept)
        cancel_btn.clicked.connect(dialog.reject)

        def _delete():
            item = list_widget.currentItem()
            if not item:
                return
            entry = item.setData(Qt.ItemDataRole.UserRole, None) or item.data(Qt.ItemDataRole.UserRole)
            # Rileggi il dato prima di None-arlo
            entry = list_widget.currentItem().data(Qt.ItemDataRole.UserRole)
            updated = [e for e in exports if e['name'] != entry['name']]
            self._save_saved_exports(updated)
            list_widget.takeItem(list_widget.currentRow())
            exports[:] = updated

        del_btn.clicked.connect(_delete)
        dlg_layout.addWidget(btn_box)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        selected = list_widget.currentItem()
        if selected:
            entry = selected.data(Qt.ItemDataRole.UserRole)
            if entry:
                self._set_export_params(entry['params'])

    # ------------------------------------------------------------------
    # EXPORT LOGIC
    # ------------------------------------------------------------------

    def _collect_source_dirs(self) -> set:
        """Raccoglie le directory uniche delle foto selezionate."""
        dirs = set()
        for item in self.images_to_export:
            fp = item.image_data.get('filepath', '')
            if fp:
                try:
                    dirs.add(Path(fp).resolve().parent)
                except Exception:
                    pass
        return dirs

    def _paths_overlap(self, p1: Path, p2: Path) -> bool:
        """True se p1 e p2 sono la stessa directory o una contiene l'altra."""
        try:
            p1 = p1.resolve()
            p2 = p2.resolve()
            return p1 == p2 or p2 in p1.parents or p1 in p2.parents
        except Exception:
            return False

    def _check_directory_safety(self, options: dict) -> bool:
        """
        Verifica sicurezza directory prima dell'export.
        BLOCCA se la destinazione copia sovrappone le sorgenti (rischio sovrascrittura foto).
        AVVISA con conferma se XMP directory unica sovrappone le sorgenti (sidecar aggiornati, foto intatte).
        Restituisce True se sicuro procedere, False se annullare.
        """
        source_dirs = self._collect_source_dirs()
        if not source_dirs:
            return True

        single_dir = options['path'].get('single_dir', '').strip()

        # --- Copia file: BLOCCO totale se destinazione sovrappone sorgenti ---
        if options['format']['copy'] and single_dir:
            copy_dest = Path(single_dir)
            for src in source_dirs:
                if self._paths_overlap(src, copy_dest):
                    QMessageBox.critical(
                        self,
                        "Destinazione non sicura",
                        f"La directory di destinazione:\n"
                        f"  {copy_dest}\n\n"
                        f"coincide o si sovrappone con la directory delle foto originali:\n"
                        f"  {src}\n\n"
                        f"OffGallery non può copiare i file nella stessa cartella "
                        f"da cui provengono — le foto originali potrebbero essere sovrascritte.\n\n"
                        f"Scegli una directory di destinazione diversa."
                    )
                    return False

        # --- XMP directory unica: AVVISO con conferma se sovrappone sorgenti ---
        if options['format']['sidecar'] and options['path']['single'] and single_dir:
            xmp_dest = Path(single_dir)
            for src in source_dirs:
                if self._paths_overlap(src, xmp_dest):
                    reply = QMessageBox.question(
                        self,
                        "Directory XMP coincide con la sorgente",
                        f"La directory XMP di output:\n"
                        f"  {xmp_dest}\n\n"
                        f"coincide con la directory delle foto originali.\n\n"
                        f"I file sidecar .xmp esistenti verranno aggiornati con i dati "
                        f"di OffGallery. Le foto originali non vengono mai toccate.\n\n"
                        f"Vuoi continuare?",
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.No
                    )
                    if reply != QMessageBox.StandardButton.Yes:
                        return False
                    break

        return True

    def _do_export(self):
        """Export principale: gestisce XMP sidecar, XMP embedded, CSV, copia foto"""
        # Scegli sorgente: gallery o DB/directory
        if self.src_dir_radio.isChecked():
            images_to_use = self._get_images_from_db()
            if not images_to_use:
                QMessageBox.warning(self, t("export.msg.error_title"), t("export.label.no_selection"))
                return
        else:
            images_to_use = self.images_to_export
            if not images_to_use:
                QMessageBox.warning(self, t("export.msg.error_title"), t("export.label.no_selection"))
                return

        self._save_state_to_config()
        options = self.get_export_options()

        # Validazione: almeno un formato selezionato
        if not any([options['format']['sidecar'], options['format']['embedded'],
                    options['format']['csv'], options['format']['copy']]):
            QMessageBox.warning(self, t("export.msg.error_title"), t("export.msg.no_operation"))
            return

        # Validazione: directory output richiesta per copia e/o XMP in directory unica
        need_output_dir = options['path']['single'] or options['format']['copy']
        if need_output_dir and not options['path']['single_dir']:
            motivi = []
            if options['format']['copy']:
                motivi.append("copia file")
            if options['path']['single']:
                motivi.append("XMP in directory di output")
            QMessageBox.warning(self, t("export.msg.missing_dir_title"),
                t("export.msg.missing_dir", reasons=', '.join(motivi)))
            return

        # Validazione: directory CSV obbligatoria se CSV attivo e nessuna directory disponibile
        if options['format']['csv'] and not options['path']['csv_dir'] and not options['path']['single_dir']:
            QMessageBox.warning(self, t("export.msg.missing_dir_title"),
                t("export.msg.missing_csv_dir"))
            return

        # Controllo sicurezza directory (blocca sovrascritture pericolose)
        if not self._check_directory_safety(options):
            return

        try:
            export_xmp = options['format']['sidecar'] or options['format']['embedded']
            export_csv = options['format']['csv']
            export_copy = options['format']['copy']

            # Messaggio conferma
            export_types = []
            if options['format']['sidecar']:
                export_types.append("XMP sidecar")
            if options['format']['embedded']:
                export_types.append("XMP embedded")
            if export_csv:
                export_types.append("CSV")
            if export_copy:
                export_types.append(t("export.confirm.copy_photos"))

            xmp_location = (
                t("export.confirm.xmp_original_loc") if options['path']['original']
                else options['path']['single_dir']
            )
            copy_location = options['path']['single_dir'] or t("export.confirm.no_dir")
            if export_xmp and export_copy:
                location_msg = f"XMP → {xmp_location}  |  Copia → {copy_location}"
            elif export_xmp:
                location_msg = f"XMP → {xmp_location}"
            elif export_copy:
                location_msg = f"Copia → {copy_location}"
            else:
                location_msg = options['path']['single_dir'] or t("export.confirm.orig_dir")

            # Riepilogo comportamento per campo
            xmp_mode_note = ""
            if export_xmp:
                adv = options['advanced']

                def _mode(preserve_flag, preserve_label=None, overwrite_label=None):
                    if preserve_label is None:
                        preserve_label = t("export.confirm.field_preserve")
                    if overwrite_label is None:
                        overwrite_label = t("export.confirm.field_overwrite")
                    return preserve_label if adv.get(preserve_flag, True) else overwrite_label

                kw_mode = t("export.confirm.kw_merge") if adv.get('xmp_merge_keywords', True) else t("export.confirm.kw_replace")
                xmp_mode_note = (
                    f"\n\n📋 Comportamento per campo:\n"
                    f"  • Keywords:     {kw_mode}\n"
                    f"  • Title:        {_mode('xmp_preserve_title')}\n"
                    f"  • Descrizione:  {_mode('xmp_preserve_description')}\n"
                    f"  • Rating:       {_mode('xmp_preserve_rating')}\n"
                    f"  • Color Label:  {_mode('xmp_preserve_color_label')}\n"
                    f"  • Namespace Lightroom (crs:, lr:, xmpMM:): sempre preservati"
                )

            reply = QMessageBox.question(
                self,
                t("export.msg.confirm_title"),
                t("export.confirm.question",
                  types=' + '.join(export_types),
                  count=len(images_to_use),
                  location=location_msg,
                  xmp_note=xmp_mode_note),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )

            if reply != QMessageBox.StandardButton.Yes:
                return

            # --- CSV ---
            csv_success = True
            if export_csv:
                csv_success = self._write_csv_export(images_to_use, options)

            # --- XMP (sidecar e/o embedded) ---
            success_count = 0
            failed_count = 0
            skipped_count = 0

            # Sidecar in directory unica: con "Mantieni struttura" seguono le cartelle
            # originali (come le copie); senza, due foto omonime finirebbero sullo
            # stesso .xmp e la seconda viene saltata invece di mescolarsi alla prima
            options['_xmp_common_roots'] = None
            if (options['format']['sidecar'] and options['path']['single']
                    and options['format'].get('copy_preserve_structure', False)):
                options['_xmp_common_roots'] = compute_common_roots(images_to_use)
            xmp_scritti = {}      # sidecar (normalizzato) → (sorgente normalizzata, sorgente)
            xmp_omonimi = []      # foto saltate perché il loro .xmp era già di un'altra

            if export_xmp:
                progress = QProgressDialog(
                    t("export.progress.xmp_running"),
                    t("export.progress.cancel"),
                    0,
                    len(images_to_use),
                    self
                )
                progress.setWindowTitle(t("export.progress.xmp_window"))
                progress.setModal(True)
                apply_popup_style(progress)
                progress.show()
                QApplication.processEvents()

                for i, image_item in enumerate(images_to_use):
                    if progress.wasCanceled():
                        break

                    progress.setValue(i)
                    filename = image_item.image_data.get('filename', 'unknown')
                    progress.setLabelText(t("export.progress.xmp_label", filename=filename))
                    QApplication.processEvents()

                    try:
                        source_path = Path(image_item.image_data.get('filepath', ''))
                        if not source_path.exists():
                            logger.warning(f"File non esiste: {source_path}")
                            failed_count += 1
                            continue

                        # XMP sidecar
                        if options['format']['sidecar']:
                            _dest = self._sidecar_path_for(source_path, options)
                            _dkey = os.path.normcase(str(_dest)) if _dest else None
                            _skey = os.path.normcase(str(source_path))
                            if (_dkey and options['path']['single']
                                    and xmp_scritti.get(_dkey, (_skey,))[0] != _skey):
                                xmp_omonimi.append(str(source_path))
                                logger.warning(
                                    "XMP non esportato: %s ha lo stesso nome di %s, "
                                    "già esportata in %s", source_path,
                                    xmp_scritti[_dkey][1], _dest)
                            elif self._write_xmp_sidecar(source_path, image_item, options):
                                success_count += 1
                                if _dkey:
                                    xmp_scritti[_dkey] = (_skey, str(source_path))
                            else:
                                failed_count += 1

                        # XMP embedded (con validazione compatibilità)
                        if options['format']['embedded']:
                            caps = self._get_file_capabilities(str(source_path))
                            should_skip = False
                            if caps['is_raw'] and not caps['is_dng']:
                                should_skip = True
                            elif caps['is_dng'] and not options['format']['dng_allow_embedded']:
                                should_skip = True
                            elif not caps['can_embedded']:
                                should_skip = True

                            if should_skip:
                                skipped_count += 1
                            else:
                                if self._write_xmp_embedded(source_path, image_item, options):
                                    success_count += 1
                                else:
                                    failed_count += 1

                    except Exception as e:
                        failed_count += 1
                        logger.error(f"Errore export XMP per {filename}: {e}", exc_info=True)

                progress.setValue(len(images_to_use))
                progress.close()

            # --- Copia foto ---
            copy_count = 0
            copy_failed = 0
            copy_skipped = 0
            copy_omonimi = 0
            if export_copy:
                copy_count, copy_failed, copy_skipped, copy_omonimi = \
                    self._copy_photos(images_to_use, options)

            # --- Report finale ---
            try:
                report_parts = []
                if export_xmp and success_count > 0:
                    report_parts.append(t("export.report.xmp_created", n=success_count))
                if export_xmp and failed_count > 0:
                    report_parts.append(t("export.report.xmp_errors", n=failed_count))
                if export_xmp and skipped_count > 0:
                    report_parts.append(t("export.report.xmp_skipped", n=skipped_count))
                if export_xmp and xmp_omonimi:
                    report_parts.append(t("export.report.xmp_homonyms", n=len(xmp_omonimi)))
                if export_csv and csv_success:
                    report_parts.append(t("export.report.csv_ok"))
                elif export_csv and not csv_success:
                    report_parts.append(t("export.report.csv_error"))
                if export_copy and copy_count > 0:
                    report_parts.append(t("export.report.photos_copied", n=copy_count))
                if export_copy and copy_skipped > 0:
                    report_parts.append(t("export.report.photos_skipped", n=copy_skipped))
                if export_copy and copy_omonimi > 0:
                    report_parts.append(t("export.report.photos_homonyms", n=copy_omonimi))
                if export_copy and copy_failed > 0:
                    report_parts.append(t("export.report.photos_failed", n=copy_failed))

                if not report_parts:
                    report_parts.append(t("export.report.no_export"))

                message = t("export.report.done",
                            results=chr(10).join(report_parts),
                            location=location_msg)

                try:
                    QMessageBox.information(self, t("export.msg.done_title"), message)
                except Exception as dialog_error:
                    logger.error(f"Errore dialog finale export: {dialog_error}", exc_info=True)

            except Exception as report_error:
                logger.error(f"Errore report finale export: {report_error}", exc_info=True)
                try:
                    QMessageBox.information(self, t("export.msg.done_title"), t("export.msg.done_fallback"))
                except Exception:
                    pass

            # Segnale completamento
            try:
                export_type = []
                if export_xmp: export_type.append("XMP")
                if export_csv: export_type.append("CSV")
                if export_copy: export_type.append("FOTO")

                total_success = success_count + copy_count + (1 if csv_success and export_csv else 0)
                format_string = "+".join(export_type) if export_type else "NONE"
                self.export_completed.emit(total_success, format_string)

            except Exception as signal_error:
                logger.error(f"Errore emissione signal export: {signal_error}", exc_info=True)

        except Exception as e:
            logger.error(f"Errore globale in _do_export: {e}", exc_info=True)
            QMessageBox.critical(self, t("export.msg.error_export_title"), t("export.msg.error_export", error=e))
    
    def _write_csv_export(self, image_items, options):
        """Esporta metadati completi in formato CSV per workflow fotografico professionale"""
        try:
            import csv

            # Determina path CSV: csv_dir dedicata → single_dir (se XMP/copia in dir unica)
            csv_filename = f"metadata_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
            csv_dir = options['path'].get('csv_dir', '').strip()

            if csv_dir:
                output_dir = Path(csv_dir)
                output_dir.mkdir(parents=True, exist_ok=True)
                csv_path = output_dir / csv_filename
            elif options['path']['single'] and options['path']['single_dir']:
                output_dir = Path(options['path']['single_dir'])
                output_dir.mkdir(parents=True, exist_ok=True)
                csv_path = output_dir / csv_filename
            else:
                raise ValueError("Nessuna directory CSV specificata")
            
            # Scrivi CSV completo
            with open(csv_path, 'w', newline='', encoding='utf-8') as csvfile:
                writer = csv.writer(csvfile)
                
                # Header completo per workflow professionale
                headers = [
                    # File base
                    'Filename', 'Filepath', 'File_Size_MB', 'Format', 'Is_RAW', 'RAW_Format',
                    # Dimensioni
                    'Width', 'Height', 'Aspect_Ratio', 'Megapixels',
                    # Camera/Lens
                    'Camera_Make', 'Camera_Model', 'Lens_Model',
                    # Settings fotografici
                    'Focal_Length', 'Focal_Length_35mm', 'Aperture', 'Shutter_Speed', 'ISO',
                    # EXIF avanzato
                    'Exposure_Mode', 'Exposure_Bias', 'Metering_Mode', 'White_Balance',
                    'Flash_Used', 'Flash_Mode', 'Color_Space', 'Orientation',
                    # Date
                    'Date_Original', 'Date_Digitized', 'Date_Modified',
                    # GPS
                    'GPS_Latitude', 'GPS_Longitude', 'GPS_Altitude', 'GPS_Direction',
                    'GPS_City', 'GPS_State', 'GPS_Country', 'GPS_Location',
                    # Metadata autore
                    'Artist', 'Copyright', 'Software',
                    # XMP Lightroom
                    'Title', 'Description', 'Rating', 'Color_Label', 'Instructions',
                    # Tags e AI
                    'Tags', 'AI_Tags', 'Aesthetic_Score', 'Technical_Score', 'Is_Monochrome',
                    'AI_Description', 'Model_Used',
                    # Processing
                    'Processed_Date', 'Processing_Time', 'Embedding_Generated', 'LLM_Generated'
                ]
                # Colonne aggiuntive dai plugin
                for _field, _label in self._plugin_csv_columns:
                    headers.append(_label)
                writer.writerow(headers)
                
                exclude_gps = options.get('advanced', {}).get('csv_exclude_gps', False)
                exclude_exif = options.get('advanced', {}).get('csv_exclude_exif', False)

                # Dati per ogni immagine
                for item in image_items:
                    data = item.image_data
                    
                    # Parse tags separati: umani e LLM
                    human_tags = self._parse_tags(data.get('tags', ''))
                    ai_tags    = self._parse_tags(data.get('llm_tags', ''))
                    
                    # File size in MB
                    file_size = data.get('file_size', 0)
                    file_size_mb = file_size / (1024 * 1024) if file_size else 0
                    
                    # Helper per valori booleani leggibili
                    def bool_to_text(val):
                        if val is None or val == '':
                            return ''
                        return 'Sì' if val else 'No'
                    
                    # Helper per valori numerici
                    def safe_float(val, decimals=2):
                        try:
                            return f"{float(val):.{decimals}f}" if val else ''
                        except:
                            return str(val) if val else ''
                    
                    row = [
                        # File base
                        data.get('filename', ''),
                        data.get('filepath', ''),
                        f"{file_size_mb:.2f}" if file_size_mb else '',
                        data.get('file_format', ''),
                        bool_to_text(data.get('is_raw')),
                        data.get('raw_format', ''),
                        # Dimensioni
                        data.get('width', ''),
                        data.get('height', ''),
                        safe_float(data.get('aspect_ratio')),
                        safe_float(data.get('megapixels'), 1),
                        # Camera/Lens
                        '' if exclude_exif else data.get('camera_make', ''),
                        '' if exclude_exif else data.get('camera_model', ''),
                        '' if exclude_exif else data.get('lens_model', ''),
                        # Settings fotografici
                        '' if exclude_exif else safe_float(data.get('focal_length'), 0),
                        '' if exclude_exif else safe_float(data.get('focal_length_35mm'), 0),
                        '' if exclude_exif else safe_float(data.get('aperture'), 1),
                        '' if exclude_exif else data.get('shutter_speed', ''),
                        '' if exclude_exif else data.get('iso', ''),
                        # EXIF avanzato
                        '' if exclude_exif else data.get('exposure_mode', ''),
                        '' if exclude_exif else safe_float(data.get('exposure_bias'), 1),
                        '' if exclude_exif else data.get('metering_mode', ''),
                        '' if exclude_exif else data.get('white_balance', ''),
                        '' if exclude_exif else bool_to_text(data.get('flash_used')),
                        '' if exclude_exif else data.get('flash_mode', ''),
                        '' if exclude_exif else data.get('color_space', ''),
                        '' if exclude_exif else data.get('orientation', ''),
                        # Date
                        data.get('datetime_original', ''),
                        data.get('datetime_digitized', ''),
                        data.get('datetime_modified', ''),
                        # GPS
                        '' if exclude_gps else safe_float(data.get('gps_latitude'), 6),
                        '' if exclude_gps else safe_float(data.get('gps_longitude'), 6),
                        '' if exclude_gps else safe_float(data.get('gps_altitude'), 1),
                        '' if exclude_gps else safe_float(data.get('gps_direction'), 1),
                        '' if exclude_gps else data.get('gps_city', ''),
                        '' if exclude_gps else data.get('gps_state', ''),
                        '' if exclude_gps else data.get('gps_country', ''),
                        '' if exclude_gps else data.get('gps_location', ''),
                        # Metadata autore
                        '' if exclude_exif else data.get('artist', ''),
                        '' if exclude_exif else data.get('copyright', ''),
                        '' if exclude_exif else data.get('software', ''),
                        # XMP Lightroom
                        data.get('title', ''),
                        data.get('description', ''),
                        data.get('lr_rating', '') or data.get('rating', ''),
                        data.get('color_label', ''),
                        data.get('lr_instructions', ''),
                        # Tags e AI
                        '; '.join(human_tags),
                        '; '.join(ai_tags),
                        safe_float(data.get('aesthetic_score')),
                        safe_float(data.get('technical_score')),
                        bool_to_text(data.get('is_monochrome')),
                        data.get('ai_description_hash', ''),
                        data.get('model_used', ''),
                        # Processing
                        data.get('processed_date', ''),
                        safe_float(data.get('processing_time'), 3),
                        bool_to_text(data.get('embedding_generated')),
                        bool_to_text(data.get('llm_generated'))
                    ]
                    # Valori colonne plugin
                    for _field, _label in self._plugin_csv_columns:
                        row.append(data.get(_field, ''))
                    writer.writerow([_csv_single_line(v) for v in row])
            
            return True

        except Exception as e:
            logger.error("Errore export CSV: %s", e, exc_info=True)
            return False
    
    def _parse_tags(self, tags_data):
        """Parse tags unificati JSON to list con gestione robusta"""
        if not tags_data:
            return []
        try:
            import json
            if isinstance(tags_data, str):
                # BUGFIX: Gestisci stringhe mal formattate da versioni precedenti
                if tags_data.startswith('[') and not tags_data.startswith('["'):
                    # Stringa tipo "[tag1, tag2]" invece di JSON corretto
                    clean_str = tags_data.strip('[]')
                    return [tag.strip(' "\'') for tag in clean_str.split(',') if tag.strip()]
                else:
                    return json.loads(tags_data)
            elif isinstance(tags_data, list):
                return tags_data
            else:
                return []
        except Exception as e:
            logger.debug(f"Parsing tags CSV fallito ({e!r}), uso fallback stringa")
            if isinstance(tags_data, str):
                clean_str = tags_data.strip('[]')
                return [tag.strip(' "\'') for tag in clean_str.split(',') if tag.strip()]
            return []

    def _write_xmp_embedded(self, image_file: Path, image_item, options):
        """Scrivi metadati XMP embedded nel file (JPG, TIFF, DNG)"""
        try:

            # Costruisci lista keywords unificata
            tags_data = image_item.image_data.get('tags', '')
            if not tags_data:
                keywords = []
            else:
                try:
                    if isinstance(tags_data, str) and tags_data.startswith('['):
                        keywords = json.loads(tags_data)
                    elif isinstance(tags_data, str):
                        keywords = [tag.strip() for tag in tags_data.split(',') if tag.strip()]
                    elif isinstance(tags_data, list):
                        keywords = tags_data
                    else:
                        keywords = []
                except Exception as e:
                    logger.debug(f"Parsing keywords export XMP: {e}")
                    keywords = []

            if keywords:
                keywords = list(dict.fromkeys(keywords))

            import subprocess

            # Flag preserve — stessi del sidecar, applicati al file embedded
            do_merge_kw          = options['advanced'].get('xmp_merge_keywords', True)
            do_overwrite_ai_tags = options['advanced'].get('xmp_overwrite_ai_tags', False)
            do_pres_title        = options['advanced'].get('xmp_preserve_title', True)
            do_pres_desc         = options['advanced'].get('xmp_preserve_description', True)
            do_pres_rate         = options['advanced'].get('xmp_preserve_rating', True)
            do_pres_color        = options['advanced'].get('xmp_preserve_color_label', True)

            # Leggi campi esistenti dal file embedded se almeno un flag preserve è attivo
            existing_emb = {}
            any_preserve = do_pres_title or do_pres_desc or do_pres_rate or do_pres_color
            if any_preserve:
                existing_emb = self._read_existing_scalar_fields_from_xmp(image_file)

            cmd = ["exiftool", "-overwrite_original"]

            # KEYWORDS — merge=ON: legge keywords già nel file e unisce con quelli DB
            # (stesso approccio del sidecar); merge=OFF: sostituisce completamente.
            # In entrambi i casi: azzera e riscrive in un'unica chiamata ExifTool.
            if do_merge_kw:
                existing_emb_kws = self._read_existing_keywords_from_xmp(image_file)
                seen_kw = {k.lower() for k in existing_emb_kws}
                merged_kws = list(existing_emb_kws)
                for kw in keywords:
                    if kw.lower() not in seen_kw:
                        merged_kws.append(kw)
                        seen_kw.add(kw.lower())
                keywords = merged_kws

            # Azzera e riscrivi in un colpo solo (evita duplicati da += su valori preesistenti)
            cmd.append("-XMP-dc:Subject=")
            if keywords:
                for kw in keywords:
                    cmd.append(f"-XMP-dc:Subject+={kw}")

            # TITLE
            title = image_item.image_data.get('title', '') or ''
            if not title:
                title = image_item.image_data.get('filename', '').split('.')[0]
            if title:
                if not do_pres_title or not existing_emb.get('title'):
                    cmd.append(f"-XMP-dc:Title={title}")

            # DESCRIPTION
            description = image_item.image_data.get('description', '')
            if description:
                description = description.replace("x-default ", "").strip()
                if not do_pres_desc or not existing_emb.get('description'):
                    cmd.append(f"-XMP-dc:Description={description}")

            # RATING (XMP-xmp:Rating)
            rating = image_item.image_data.get('lr_rating') or image_item.image_data.get('rating')
            if rating is not None:
                try:
                    rating_int = int(rating)
                    if 1 <= rating_int <= 5:
                        if not do_pres_rate or existing_emb.get('rating') is None:
                            cmd.append(f"-XMP-xmp:Rating={rating_int}")
                except (ValueError, TypeError):
                    pass

            # COLOR LABEL (XMP-xmp:Label — standard Adobe/Lightroom)
            color_label = image_item.image_data.get('color_label', '') or ''
            if color_label:
                if not do_pres_color or not existing_emb.get('color_label'):
                    cmd.append(f"-XMP-xmp:Label={color_label}")

            # HIERARCHICALSUBJECT embedded: lettura unica, filtro combinato, scrittura unica
            # Evita il doppio "-HS=" nella stessa cmd che azzererebbe il ramo precedente
            bioclip_taxonomy_raw = image_item.image_data.get('bioclip_taxonomy', '')
            geo_hierarchy = image_item.image_data.get('geo_hierarchy', '')
            llm_tags_raw_emb = image_item.image_data.get('llm_tags', '')

            bioclip_hier_path_emb = None
            if bioclip_taxonomy_raw:
                try:
                    from embedding_generator import EmbeddingGenerator
                    taxonomy = json.loads(bioclip_taxonomy_raw) if isinstance(bioclip_taxonomy_raw, str) else bioclip_taxonomy_raw
                    if taxonomy and isinstance(taxonomy, list):
                        bioclip_hier_path_emb = EmbeddingGenerator.build_hierarchical_taxonomy(taxonomy, prefix="AI|Taxonomy")
                except Exception as e:
                    logger.warning(f"Errore build tassonomia BioCLIP embedded: {e}")

            llm_hier_paths_emb = []
            if llm_tags_raw_emb:
                try:
                    llm_list = json.loads(llm_tags_raw_emb) if isinstance(llm_tags_raw_emb, str) else llm_tags_raw_emb
                    if isinstance(llm_list, list):
                        llm_hier_paths_emb = [f"AI|Tags|{t}" for t in llm_list if t and str(t).strip()]
                except Exception:
                    pass

            if bioclip_hier_path_emb or geo_hierarchy or llm_hier_paths_emb:
                existing_hier_emb = []
                try:
                    hier_result = subprocess.run(
                        ['exiftool', '-j', '-XMP-lr:HierarchicalSubject', str(image_file)],
                        capture_output=True, text=True, timeout=10,
                        **subprocess_creation_kwargs()
                    )
                    if hier_result.returncode == 0 and hier_result.stdout.strip():
                        hier_data = json.loads(hier_result.stdout)
                        if hier_data:
                            hs = hier_data[0].get('HierarchicalSubject', [])
                            if isinstance(hs, str):
                                hs = [hs]
                            existing_hier_emb = [
                                s for s in hs
                                if not (bioclip_hier_path_emb and s.startswith('AI|Taxonomy'))
                                and not (geo_hierarchy and s.startswith('GeOFF|'))
                                and not (do_overwrite_ai_tags and llm_hier_paths_emb and s.startswith('AI|Tags|'))
                            ]
                except Exception:
                    pass

                cmd.append("-XMP-lr:HierarchicalSubject=")
                for subject in existing_hier_emb:
                    cmd.append(f"-XMP-lr:HierarchicalSubject+={subject}")
                if bioclip_hier_path_emb:
                    cmd.append(f"-XMP-lr:HierarchicalSubject+={bioclip_hier_path_emb}")
                if geo_hierarchy:
                    cmd.append(f"-XMP-lr:HierarchicalSubject+={geo_hierarchy}")
                for llm_path in llm_hier_paths_emb:
                    cmd.append(f"-XMP-lr:HierarchicalSubject+={llm_path}")

            cmd.append(str(image_file))
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30,
                                    **subprocess_creation_kwargs())

            if result.returncode == 0:
                return True
            else:
                logger.error("ExifTool embedded errore: %s", result.stderr)
                return False

        except Exception as e:
            logger.error("Errore scrittura XMP embedded: %s", e, exc_info=True)
            return False

    def _sidecar_path_for(self, image_file: Path, options: dict):
        """Percorso del sidecar XMP di image_file secondo le opzioni di export.

        Accanto all'originale oppure nella directory unica; in questa, se è stata
        calcolata la struttura (options['_xmp_common_roots']), nelle stesse
        sottocartelle usate per le copie. None se la directory unica manca.
        """
        naming = options['format'].get('sidecar_naming', 'lightroom')
        if options['path']['original']:
            base = image_file
        else:
            single_dir = options['path']['single_dir']
            if not single_dir:
                return None
            output_dir = Path(single_dir)
            common_roots = options.get('_xmp_common_roots')
            if common_roots:
                base = compute_dest_path(image_file, output_dir, common_roots)
            else:
                base = output_dir / image_file.name
        if naming == 'darktable':
            return Path(str(base) + '.xmp')
        return base.with_suffix('.xmp')

    def _write_xmp_sidecar(self, image_file: Path, image_item, options: dict):
        """Scrive XMP sidecar compatibile con Lightroom"""
        try:

            import subprocess

            # Raccogli keywords
            keywords = []
            unified_tags_data = image_item.image_data.get('tags', '')
            if unified_tags_data:
                unified_tags = self._parse_tags(unified_tags_data)
                keywords.extend(unified_tags)
            _seen = set()
            _kw_dedup = []
            for k in keywords:
                if k.lower() not in _seen:
                    _seen.add(k.lower())
                    _kw_dedup.append(k)
            keywords = _kw_dedup

            # Determina path XMP
            sidecar_path = self._sidecar_path_for(image_file, options)
            if sidecar_path is None:
                logger.error("Directory unica non specificata per %s", image_file.name)
                return False
            if not options['path']['original']:
                sidecar_path.parent.mkdir(parents=True, exist_ok=True)

            # Comportamento per campo — controllo indipendente
            do_merge_keywords    = options['advanced'].get('xmp_merge_keywords', True)
            do_overwrite_ai_tags = options['advanced'].get('xmp_overwrite_ai_tags', False)
            do_preserve_title = options['advanced'].get('xmp_preserve_title', True)
            do_preserve_description = options['advanced'].get('xmp_preserve_description', True)

            # Merge keywords o sostituzione
            final_keywords = []
            if do_merge_keywords and sidecar_path.exists():
                existing_keywords = self._read_existing_keywords_from_xmp(sidecar_path)
                existing_keywords = list(dict.fromkeys(existing_keywords))
                all_keywords = existing_keywords[:]
                all_keywords_lower = {k.lower() for k in all_keywords}
                for kw in keywords:
                    if kw.lower() not in all_keywords_lower:
                        all_keywords.append(kw)
                        all_keywords_lower.add(kw.lower())
                final_keywords = all_keywords
            else:
                final_keywords = list(dict.fromkeys(keywords))

            cmd = ["exiftool", "-overwrite_original", "-api", "Compact=OneDesc"]

            # Azzera dc:Subject nella stessa cmd e riscrive: evita incoerenze tra due chiamate ExifTool separate
            cmd.append("-XMP-dc:Subject=")
            for kw in final_keywords:
                cmd.append(f"-XMP-dc:Subject+={kw}")

            # Comportamento per campo — tutti i flag
            do_preserve_rating = options['advanced'].get('xmp_preserve_rating', True)
            do_preserve_color_label = options['advanced'].get('xmp_preserve_color_label', True)

            # Leggi campi scalari esistenti nel sidecar se almeno un campo è in modalità preserva
            existing_scalar = {}
            any_preserve = (do_preserve_title or do_preserve_description
                            or do_preserve_rating or do_preserve_color_label)
            if any_preserve and sidecar_path.exists():
                existing_scalar = self._read_existing_scalar_fields_from_xmp(sidecar_path)

            # TITLE
            title = image_item.image_data.get('title', '') or ''
            if not title:
                title = image_item.image_data.get('filename', '').split('.')[0]
            if title:
                if not do_preserve_title or not existing_scalar.get('title'):
                    cmd.append(f"-XMP-dc:Title={title}")

            # DESCRIPTION
            description = image_item.image_data.get('description', '')
            if description:
                description = description.replace("x-default ", "").strip()
                if not do_preserve_description or not existing_scalar.get('description'):
                    cmd.append(f"-XMP-dc:Description={description}")

            # RATING (XMP-xmp:Rating)
            rating = image_item.image_data.get('lr_rating') or image_item.image_data.get('rating')
            if rating is not None:
                try:
                    rating_int = int(rating)
                    if 1 <= rating_int <= 5:
                        if not do_preserve_rating or existing_scalar.get('rating') is None:
                            cmd.append(f"-XMP-xmp:Rating={rating_int}")
                except (ValueError, TypeError):
                    pass

            # COLOR LABEL (XMP-xmp:Label — standard Adobe/Lightroom)
            color_label = image_item.image_data.get('color_label', '') or ''
            if color_label:
                if not do_preserve_color_label or not existing_scalar.get('color_label'):
                    cmd.append(f"-XMP-xmp:Label={color_label}")

            # HIERARCHICALSUBJECT: lettura unica, filtro combinato, scrittura unica
            # Gestisce tre rami: AI|Taxonomy (BioCLIP), GeOFF| (geo), AI|Tags| (LLM tags)
            bioclip_taxonomy_raw = image_item.image_data.get('bioclip_taxonomy', '')
            geo_hierarchy = image_item.image_data.get('geo_hierarchy', '')
            llm_tags_raw = image_item.image_data.get('llm_tags', '')

            bioclip_hier_path = None
            if bioclip_taxonomy_raw:
                try:
                    from embedding_generator import EmbeddingGenerator
                    taxonomy = json.loads(bioclip_taxonomy_raw) if isinstance(bioclip_taxonomy_raw, str) else bioclip_taxonomy_raw
                    if taxonomy and isinstance(taxonomy, list):
                        bioclip_hier_path = EmbeddingGenerator.build_hierarchical_taxonomy(taxonomy, prefix="AI|Taxonomy")
                except Exception as e:
                    logger.warning(f"Errore build tassonomia BioCLIP sidecar: {e}")

            llm_hier_paths = []
            if llm_tags_raw:
                try:
                    llm_list = json.loads(llm_tags_raw) if isinstance(llm_tags_raw, str) else llm_tags_raw
                    if isinstance(llm_list, list):
                        llm_hier_paths = [f"AI|Tags|{t}" for t in llm_list if t and str(t).strip()]
                except Exception:
                    pass

            if bioclip_hier_path or geo_hierarchy or llm_hier_paths:
                # Lettura unica degli HS esistenti: rimuove solo i rami che verranno riscritti.
                existing_hier_base = []
                if sidecar_path.exists():
                    try:
                        hier_result = subprocess.run(
                            ['exiftool', '-j', '-XMP-lr:HierarchicalSubject', str(sidecar_path)],
                            capture_output=True, text=True, timeout=10,
                            **subprocess_creation_kwargs()
                        )
                        if hier_result.returncode == 0 and hier_result.stdout.strip():
                            hier_data = json.loads(hier_result.stdout)
                            if hier_data:
                                hs = hier_data[0].get('HierarchicalSubject', [])
                                if isinstance(hs, str):
                                    hs = [hs]
                                existing_hier_base = [
                                    s for s in hs
                                    if not (bioclip_hier_path and s.startswith('AI|Taxonomy'))
                                    and not (geo_hierarchy and s.startswith('GeOFF|'))
                                    and not (do_overwrite_ai_tags and llm_hier_paths and s.startswith('AI|Tags|'))
                                ]
                    except Exception:
                        pass

                # Scrittura unica: un solo "=" seguito da tutti i +=
                cmd.append("-XMP-lr:HierarchicalSubject=")
                for subject in existing_hier_base:
                    cmd.append(f"-XMP-lr:HierarchicalSubject+={subject}")
                if bioclip_hier_path:
                    cmd.append(f"-XMP-lr:HierarchicalSubject+={bioclip_hier_path}")
                if geo_hierarchy:
                    cmd.append(f"-XMP-lr:HierarchicalSubject+={geo_hierarchy}")
                for llm_path in llm_hier_paths:
                    cmd.append(f"-XMP-lr:HierarchicalSubject+={llm_path}")

            cmd.append(str(sidecar_path))
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30,
                                    **subprocess_creation_kwargs())

            if result.returncode == 0:
                self._update_database_sync_state(image_file, 'PERFECT_SYNC')
                return True
            else:
                logger.error("ExifTool errore: %s", result.stderr)
                return False

        except Exception as e:
            logger.error("Errore scrittura XMP Lightroom: %s", e, exc_info=True)
            return False

    def _update_database_sync_state(self, image_file: Path, new_state: str):
        """Aggiorna sync_state nel database dopo export XMP"""
        try:
            config = self._load_config()
            if not config:
                return
            
            from db_manager_new import DatabaseManager
            db_manager = DatabaseManager(config['paths']['database'])
        
            db_manager.cursor.execute(
               "UPDATE images SET sync_state = ? WHERE filepath = ?",
                (new_state, str(image_file))
            )
            db_manager.conn.commit()
            db_manager.close()

        except Exception as e:
            logger.error("Errore aggiornamento sync_state: %s", e, exc_info=True)

    def _read_existing_scalar_fields_from_xmp(self, xmp_path: Path) -> dict:
        """Legge Title, Description, Rating e Color Label dal sidecar per evitare sovrascritture."""
        result = {}
        if not xmp_path.exists():
            return result
        try:
            import subprocess, json
            cmd = [
                "exiftool", "-j",
                "-XMP-dc:Title", "-XMP-dc:Description",
                "-XMP-xmp:Rating", "-XMP-xmp:Label",
                str(xmp_path)
            ]
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=10,
                              **subprocess_creation_kwargs())
            if r.returncode == 0 and r.stdout.strip():
                data = json.loads(r.stdout)
                if data:
                    title_raw = data[0].get('Title', '')
                    if isinstance(title_raw, dict):
                        title_raw = title_raw.get('x-default', '') or next(iter(title_raw.values()), '')
                    result['title'] = str(title_raw).strip() if title_raw else ''

                    desc_raw = data[0].get('Description', '')
                    if isinstance(desc_raw, dict):
                        desc_raw = desc_raw.get('x-default', '') or next(iter(desc_raw.values()), '')
                    result['description'] = str(desc_raw).strip() if desc_raw else ''

                    rating_raw = data[0].get('Rating', None)
                    if rating_raw is not None:
                        try:
                            result['rating'] = int(rating_raw)
                        except (ValueError, TypeError):
                            pass

                    label_raw = data[0].get('Label', '')
                    result['color_label'] = str(label_raw).strip() if label_raw else ''

        except Exception as e:
            logger.warning("Errore lettura campi scalari da sidecar esistente: %s", e, exc_info=True)
        return result

    def _read_existing_keywords_from_xmp(self, xmp_path: Path) -> list:
        """Legge keywords esistenti da file XMP per merge intelligente"""
        try:
            if not xmp_path.exists():
                return []
            
            import subprocess
            
            # Usa ExifTool per leggere keywords esistenti
            cmd = ["exiftool", "-XMP-dc:Subject", "-j", str(xmp_path)]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=10,
                                    **subprocess_creation_kwargs())
            
            if result.returncode != 0:
                logger.warning("Errore lettura XMP esistente: %s", result.stderr)
                return []
            
            # Parse JSON output di ExifTool
            import json
            data = json.loads(result.stdout)
            
            if not data or not isinstance(data, list) or len(data) == 0:
                return []
            
            # Estrai Subject (keywords)
            subjects = data[0].get('Subject', [])
            
            # Normalizza in lista se è stringa singola
            if isinstance(subjects, str):
                subjects = [subjects]
            elif not isinstance(subjects, list):
                subjects = []
            
            # FILTRA KEYWORDS MALFORMATI (con pipe o altri separatori)
            clean_keywords = []
            for keyword in subjects:
                if '|' in keyword:
                    logger.warning("Scartato keyword malformato: %s", keyword)
                    continue
                elif keyword.strip():  # Aggiungi solo se non vuoto
                    clean_keywords.append(keyword.strip())
            
            return clean_keywords
            
        except Exception as e:
            logger.error("Errore lettura keywords XMP esistenti: %s", e, exc_info=True)
            return []

    def _copy_photos(self, image_items, options):
        """
        Copia foto originali nella directory di destinazione.

        Se copy_preserve_structure=True usa compute_common_roots/compute_dest_path
        per ricreare la struttura originale, gestendo foto da dischi diversi
        (Windows: C_drive/D_drive, macOS: /Volumes/<Nome>, Linux: /mnt/<nome>).

        Returns:
            tuple: (copy_count, copy_failed, copy_skipped, copy_omonimi)
        """
        single_dir = options['path']['single_dir']
        if not single_dir:
            return 0, 0, 0, 0

        output_dir = Path(single_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        preserve_structure = options['format'].get('copy_preserve_structure', False)
        overwrite = options['format'].get('copy_overwrite', False)
        exclude_gps = options['format'].get('copy_exclude_gps', False)
        exclude_exif = options['format'].get('copy_exclude_exif', False)

        copy_count = 0
        copy_failed = 0
        copy_skipped = 0
        # Copia piatta: due foto omonime hanno la stessa destinazione. Quella già
        # copiata in questo export non va mai sovrascritta, neanche con "sovrascrivi"
        copy_omonimi = 0
        copiate = {}   # destinazione (normalizzata) → (sorgente normalizzata, sorgente)

        # Pre-calcola radici comuni per device se struttura attiva
        common_roots = {}
        if preserve_structure:
            common_roots = compute_common_roots(image_items)
            logger.debug(
                f"Struttura attiva: {len(common_roots)} device rilevati, "
                f"multi-disco={'Sì' if len(common_roots) > 1 else 'No'}"
            )

        progress = QProgressDialog(
            t("export.progress.copy_running"),
            t("export.progress.cancel"),
            0,
            len(image_items),
            self
        )
        progress.setWindowTitle(t("export.group.copy_photos"))
        progress.setModal(True)
        apply_popup_style(progress)
        progress.show()
        QApplication.processEvents()

        for i, image_item in enumerate(image_items):
            if progress.wasCanceled():
                break

            progress.setValue(i)
            filename = image_item.image_data.get('filename', 'unknown')
            progress.setLabelText(t("export.progress.copy_label", filename=filename))
            QApplication.processEvents()

            try:
                source_path = Path(image_item.image_data.get('filepath', ''))
                if not source_path.exists():
                    logger.warning(f"File non trovato per copia: {source_path}")
                    copy_failed += 1
                    continue

                if preserve_structure:
                    # Calcola destinazione mantenendo la struttura originale
                    dest_path = compute_dest_path(source_path, output_dir, common_roots)
                    dest_path.parent.mkdir(parents=True, exist_ok=True)
                else:
                    # Copia piatta: nome file invariato nella directory di output
                    dest_path = output_dir / source_path.name

                _dkey = os.path.normcase(str(dest_path))
                _skey = os.path.normcase(str(source_path))
                if copiate.get(_dkey, (_skey,))[0] != _skey:
                    logger.warning(
                        "Foto non copiata: %s ha lo stesso nome di %s, già copiata in %s",
                        source_path, copiate[_dkey][1], dest_path)
                    copy_omonimi += 1
                    continue

                # Gestione conflitti coerente in entrambe le modalità
                if dest_path.exists():
                    if not overwrite:
                        logger.debug(f"File già presente, saltato: {dest_path.name}")
                        copy_skipped += 1
                        continue
                    # overwrite=True: shutil.copy2 sovrascrive silenziosamente

                shutil.copy2(source_path, dest_path)

                # Strip GPS e/o EXIF dalla copia (mai dall'originale)
                if exclude_gps or exclude_exif:
                    strip_cmd = ["exiftool", "-overwrite_original"]
                    if exclude_gps:
                        strip_cmd.append("-GPS:All=")
                    if exclude_exif:
                        strip_cmd.append("-EXIF:All=")
                    strip_cmd.append(str(dest_path))
                    import subprocess as _sp
                    _sp.run(strip_cmd, capture_output=True)

                copiate[_dkey] = (_skey, str(source_path))
                copy_count += 1

            except Exception as e:
                logger.error(f"Errore copia {filename}: {e}")
                copy_failed += 1

        progress.setValue(len(image_items))
        progress.close()

        return copy_count, copy_failed, copy_skipped, copy_omonimi

    def _get_file_capabilities(self, filepath):
        """Analizza le capacità di scrittura metadata per tipo file"""
        ext = Path(filepath).suffix.lower()
        return {
            'can_embedded': ext in ['.jpg', '.jpeg', '.tif', '.tiff', '.dng'],
            'is_raw': ext in ['.cr2', '.nef', '.arw', '.raf', '.orf', '.rw2', '.cr3', '.rwl', '.srw', '.pef', '.3fr', '.fff', '.iiq', '.mos', '.mrw', '.x3f'],
            'is_dng': ext == '.dng',
            'extension': ext
        }

    def _load_config(self):
        """Carica configurazione"""
        try:
            config_path = Path('config_new.yaml')
            with open(config_path, 'r', encoding='utf-8') as f:
                return yaml.safe_load(f)
        except Exception as e:
            logger.error("Errore caricamento config: %s", e, exc_info=True)
            return None

    # ------------------------------------------------------------------
    # PUBLIC API (usata dal controller)
    # ------------------------------------------------------------------

    def on_activated(self):
        # I conteggi dell'albero directory venivano letti una sola volta, quando
        # il database veniva collegato all'avvio. Dopo un processing la scheda
        # mostrava ancora i numeri vecchi (37 invece di 125), mentre l'export
        # rileggeva il DB ed esportava il totale corretto: incoerenza segnalata
        # da un utente il 2026-08-15. Si ricarica a ogni apertura della scheda,
        # come già fanno Ricerca e Statistiche.
        self._load_dir_filter()

        if not self.main_window:
            return

        selected_items = self.main_window.get_selected_gallery_items()
        self.set_images(selected_items)

    def get_export_options(self) -> dict:
        """Restituisce opzioni export complete"""
        return {
            "format": {
                "sidecar": self.format_sidecar.isChecked(),
                "sidecar_naming": 'darktable' if self.sidecar_dt.isChecked() else 'lightroom',
                "embedded": self.format_embedded.isChecked(),
                "dng_allow_embedded": self.dng_allow_embedded.isChecked(),
                "csv": self.format_csv.isChecked(),
                "copy": self.format_copy.isChecked(),
                "copy_preserve_structure": self.copy_preserve_structure.isChecked(),
                "copy_overwrite": self.copy_overwrite.isChecked(),
                "copy_exclude_gps": self.copy_exclude_gps.isChecked(),
                "copy_exclude_exif": self.copy_exclude_exif.isChecked(),
            },
            "path": {
                "original": self.path_original.isChecked(),
                "single": self.path_single.isChecked(),
                "single_dir": self.output_dir_input.text().strip(),
                "csv_dir": self.csv_dir_input.text().strip(),
            },
            "advanced": {
                "csv_exclude_gps": self.csv_exclude_gps.isChecked(),
                "csv_exclude_exif": self.csv_exclude_exif.isChecked(),
                "xmp_merge_keywords": self.xmp_merge_keywords.isChecked(),
                "xmp_preserve_title": self.xmp_preserve_title.isChecked(),
                "xmp_preserve_description": self.xmp_preserve_description.isChecked(),
                "xmp_preserve_rating": self.xmp_preserve_rating.isChecked(),
                "xmp_preserve_color_label": self.xmp_preserve_color_label.isChecked(),
                "xmp_lr_compatibility": True,
            }
        }

    def _import_xmp_to_unified_tags(self, xmp_data, image_item):
        """Importa keywords XMP nel campo tag unificato"""
        try:
            # Keywords da XMP
            xmp_keywords = xmp_data.get('Keywords', [])
            if isinstance(xmp_keywords, str):
                xmp_keywords = [k.strip() for k in xmp_keywords.split(',') if k.strip()]
            elif not isinstance(xmp_keywords, list):
                xmp_keywords = []
            
            # Tag esistenti dal DB
            existing_tags = self._parse_tags(image_item.image_data.get('tags', ''))
            
            # Merge intelligente: mantieni tutti i tag unici (case-insensitive)
            _seen = {t.lower() for t in existing_tags}
            combined_tags = list(existing_tags)
            for t in xmp_keywords:
                if t.lower() not in _seen:
                    combined_tags.append(t)
                    _seen.add(t.lower())
            
            # Aggiorna nel database
            if combined_tags:
                tags_json = json.dumps(combined_tags, ensure_ascii=False)
                return tags_json
            else:
                return None
                
        except Exception as e:
            logger.error("Errore import XMP tag unificati: %s", e, exc_info=True)
            return None
