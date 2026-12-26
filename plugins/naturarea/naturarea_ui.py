"""
NaturArea UI — entry point per modalità headless (subprocess da OffGallery).
Emette su stdout:
  PROGRESS:n:total
  DONE:total:matched:not_matched
  ERROR:messaggio

Espone anche ConfigDialog per la configurazione da PluginCard.
"""

import sys
import json
import argparse
import logging
from pathlib import Path

logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger(__name__)

# ── Vocabolario del plugin (italiano / inglese) ──────────────────────────────
# I testi stanno nel plugin stesso: lo zip funziona con qualsiasi versione di
# OffGallery, anche dove l'aggiornamento non tocca plugins/plugin_i18n.py.
_TXT = {
    "btn.browse": {"it": "Sfoglia…", "en": "Browse…"},
    "mode.all": {"it": "Tutto il database  (rielabora anche le foto già processate)", "en": "Entire database  (reprocesses already processed photos)"},
    "mode.ids": {"it": "Foto selezionate in Gallery", "en": "Photos selected in Gallery"},
    "mode.ids_count": {"it": "Foto selezionate in Gallery  ({n} foto)", "en": "Photos selected in Gallery  ({n} photos)"},
    "mode.title": {"it": "Modalità elaborazione", "en": "Processing mode"},
    "mode.unprocessed": {"it": "Solo foto non ancora processate  (consigliato)", "en": "Unprocessed photos only  (recommended)"},
    "na.esa.note": {"it": "Le mappe satellitari vengono scaricate automaticamente la prima volta che elabori\nfoto per una certa area geografica (~50–100 MB per zona).\nScegli qui dove tenerle in cache.", "en": "Satellite maps are downloaded automatically the first time you process\nphotos in a given area (~50–100 MB per zone).\nChoose where to cache them here."},
    "na.esa.title": {"it": "<b>Cache tile habitat (ESA WorldCover)</b>", "en": "<b>Habitat tile cache (ESA WorldCover)</b>"},
    "na.gps.title": {"it": "<b>Tolleranza GPS</b>", "en": "<b>GPS tolerance</b>"},
    "na.gps.unit": {"it": "metri", "en": "metres"},
    "na.info": {"it": "Identifica l'area protetta e il tipo di habitat per ogni foto con coordinate GPS.<br><br>I dati sulle aree protette vengono recuperati in tempo reale dall'API pubblica <b>UNEP-WCMC</b> (protectedplanet.net) — <b>non serve scaricare nulla</b>.<br>I risultati vengono salvati in cache locale: le rielaborazioni successive non richiedono connessione internet.<br><br>Il tipo di habitat (bosco, prato, acqua…) viene ricavato dalle mappe satellitari <b>ESA WorldCover</b>, scaricate automaticamente per zona geografica.", "en": "Identifies the protected area and habitat type for each photo with GPS coordinates.<br><br>Protected area data is fetched in real time from the public <b>UNEP-WCMC</b> API (protectedplanet.net) — <b>no download required</b>.<br>Results are cached locally: subsequent runs require no internet connection.<br><br>Habitat type (forest, grassland, water…) is derived from <b>ESA WorldCover</b> satellite maps, downloaded automatically per geographic zone."},
    "na.timeout.title": {"it": "<b>Timeout API</b>", "en": "<b>API timeout</b>"},
    "na.timeout.unit": {"it": "secondi", "en": "seconds"},
    "na.title": {"it": "NaturArea — Configurazione", "en": "NaturArea — Configuration"},
}
_UI_LANG = None


def _read_lang() -> str:
    """Lingua dell'interfaccia di OffGallery (ui.user_language in config_new.yaml), 'it' di riserva."""
    global _UI_LANG
    if _UI_LANG is None:
        _UI_LANG = "it"
        try:
            import yaml
            cfg_path = Path(__file__).resolve().parents[2] / "config_new.yaml"
            if cfg_path.exists():
                cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
                lang = (cfg.get("ui") or {}).get("user_language", "it")
                _UI_LANG = lang if lang in ("it", "en") else "it"
        except Exception:
            logging.getLogger(__name__).warning(
                "Lingua dell'interfaccia non leggibile: uso l'italiano", exc_info=True)
    return _UI_LANG


def pt(key: str, **kwargs) -> str:
    """Testo nella lingua dell'interfaccia; kwargs interpolati con str.format()."""
    entry = _TXT.get(key)
    if not entry:
        return key
    text = entry.get(_read_lang()) or entry.get("it") or key
    if kwargs:
        try:
            text = text.format(**kwargs)
        except (KeyError, ValueError, IndexError):
            logging.getLogger(__name__).warning("Testo %s: interpolazione fallita", key, exc_info=True)
    return text

# ── Stile dark condiviso con plugins_tab ─────────────────────────────────────
_DARK_STYLE = """
    QDialog, QWidget {
        background-color: #2A2A2A;
        color: #E3E3E3;
    }
    QLabel { color: #E3E3E3; }
    QPushButton {
        background-color: #1C4F63;
        color: #E3E3E3;
        border: none;
        border-radius: 4px;
        padding: 5px 12px;
        font-size: 12px;
    }
    QPushButton:hover { background-color: #2A6A82; }
    QPushButton:disabled { background-color: #3A3A3A; color: #808080; }
    QLineEdit {
        background-color: #1E1E1E;
        color: #E3E3E3;
        border: 1px solid #3A3A3A;
        border-radius: 3px;
        padding: 3px 6px;
    }
    QRadioButton { color: #E3E3E3; }
    QComboBox {
        background-color: #1E1E1E;
        color: #E3E3E3;
        border: 1px solid #3A3A3A;
        border-radius: 3px;
        padding: 2px 6px;
    }
"""


class ConfigDialog:
    """
    Dialog di configurazione NaturArea.

    Sezioni:
    - Spiegazione: aree protette dall'API online UNEP-WCMC, habitat da ESA WorldCover
    - Directory cache tile ESA WorldCover
    - Tolleranza GPS (metri) e timeout API (secondi)
    - Modalità elaborazione

    Richiede PyQt6 (importato lazy per non bloccare la modalità headless).
    """

    def __init__(self, current_mode: str,
                 count_unprocessed: int = -1, count_total: int = -1,
                 count_gallery: int = -1,
                 parent=None):
        from PyQt6.QtWidgets import (
            QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
            QLineEdit, QFileDialog, QButtonGroup, QRadioButton,
            QDialogButtonBox, QFrame, QSpinBox,
        )
        from PyQt6.QtCore import Qt

        # Aggiunge modulo corrente al path per import naturarea
        _plugin_dir = Path(__file__).parent
        if str(_plugin_dir.parent.parent) not in sys.path:
            sys.path.insert(0, str(_plugin_dir.parent.parent))
        from plugins.naturarea.naturarea import load_config, save_config
        self._pt = pt

        self._load_config  = load_config
        self._save_config  = save_config
        self._current_mode = current_mode
        self._cfg          = load_config()
        self._parent       = parent

        # ── Costruisce il dialog Qt ──────────────────────────────────────────
        self._dlg = QDialog(parent)
        self._dlg.setWindowTitle(pt("na.title"))
        self._dlg.setModal(True)
        self._dlg.setMinimumWidth(480)
        self._dlg.setStyleSheet(_DARK_STYLE)

        layout = QVBoxLayout(self._dlg)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        def _sep():
            line = QFrame()
            line.setFrameShape(QFrame.Shape.HLine)
            line.setStyleSheet("color: #3A3A3A;")
            return line

        # --- Come funziona: aree protette dall'API online, habitat dalle mappe ESA ---
        info = QLabel(pt("na.info"))
        info.setWordWrap(True)
        info.setStyleSheet("font-size: 11px; color: #B0B0B0;")
        layout.addWidget(info)
        layout.addWidget(_sep())

        # --- Directory tile ESA ---
        layout.addWidget(QLabel(pt("na.esa.title")))
        esa_note = QLabel(pt("na.esa.note"))
        esa_note.setWordWrap(True)
        esa_note.setStyleSheet("font-size: 10px; color: #B0B0B0; font-style: italic;")
        layout.addWidget(esa_note)
        esa_row = QHBoxLayout()
        default_esa = str(Path(__file__).parent / "data" / "esa_tiles")
        self._esa_edit = QLineEdit(self._cfg.get("esa_tiles_dir", default_esa))
        esa_row.addWidget(self._esa_edit)
        btn_esa = QPushButton(pt("btn.browse"))
        btn_esa.setFixedWidth(80)
        btn_esa.clicked.connect(self._browse_esa)
        esa_row.addWidget(btn_esa)
        layout.addLayout(esa_row)
        layout.addWidget(_sep())

        # --- Tolleranza GPS e timeout API ---
        layout.addWidget(QLabel(pt("na.gps.title")))
        tol_row = QHBoxLayout()
        self._tol_spin = QSpinBox()
        self._tol_spin.setRange(0, 5000)
        self._tol_spin.setValue(int(float(self._cfg.get("gps_tolerance_m", 50))))
        self._tol_spin.setFixedWidth(80)
        tol_row.addWidget(self._tol_spin)
        tol_row.addWidget(QLabel(pt("na.gps.unit") + "  (default: 50)"))
        tol_row.addStretch()
        layout.addLayout(tol_row)

        layout.addWidget(QLabel(pt("na.timeout.title")))
        to_row = QHBoxLayout()
        self._timeout_spin = QSpinBox()
        self._timeout_spin.setRange(3, 120)
        self._timeout_spin.setValue(int(self._cfg.get("api_timeout", 10)))
        self._timeout_spin.setFixedWidth(80)
        to_row.addWidget(self._timeout_spin)
        to_row.addWidget(QLabel(pt("na.timeout.unit") + "  (default: 10)"))
        to_row.addStretch()
        layout.addLayout(to_row)
        layout.addWidget(_sep())

        # --- Modalità elaborazione ---
        layout.addWidget(QLabel("<b>" + pt("mode.title") + "</b>"))
        self._mode_group = QButtonGroup(self._dlg)
        self._mode_group.setExclusive(True)
        modes = [
            ("unprocessed", pt("mode.unprocessed")),
            ("all",         pt("mode.all")),
            ("ids",         pt("mode.ids_count", n=count_gallery) if count_gallery >= 0 else pt("mode.ids")),
        ]
        for mode_id, label in modes:
            rb = QRadioButton(label)
            rb.setChecked(self._current_mode == mode_id)
            rb.setProperty("mode_id", mode_id)
            self._mode_group.addButton(rb)
            layout.addWidget(rb)
        layout.addWidget(_sep())

        # --- Bottoni OK/Annulla ---
        bbox = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        bbox.accepted.connect(self._on_accept)
        bbox.rejected.connect(self._dlg.reject)
        layout.addWidget(bbox)

        # Salva riferimenti Qt necessari a metodi successivi
        self._QFileDialog    = QFileDialog

    # ── Slot interfaccia ──────────────────────────────────────────────────────

    def _browse_esa(self):
        from PyQt6.QtWidgets import QFileDialog as QFD
        path = QFD.getExistingDirectory(
            self._dlg, "ESA WorldCover", self._esa_edit.text()
        )
        if path:
            self._esa_edit.setText(path)

    def _save_current_config(self):
        cfg = self._load_config()
        cfg["esa_tiles_dir"]   = self._esa_edit.text().strip()
        cfg["gps_tolerance_m"] = float(self._tol_spin.value())
        cfg["api_timeout"]     = int(self._timeout_spin.value())
        self._save_config(cfg)

    def _on_accept(self):
        self._save_current_config()
        # Legge modalità selezionata
        for btn in self._mode_group.buttons():
            if btn.isChecked():
                self._current_mode = btn.property("mode_id")
                break
        self._dlg.accept()

    # ── API pubblica (compatibile con bionomen_ui.ConfigDialog) ──────────────

    def exec(self) -> int:
        """Esegue il dialog, ritorna 1 (Accepted) o 0 (Rejected)."""
        from PyQt6.QtWidgets import QDialog
        result = self._dlg.exec()
        return 1 if result == QDialog.DialogCode.Accepted else 0

    def get_mode(self) -> str:
        return self._current_mode


def _progress(current: int, total: int):
    print(f"PROGRESS:{current}:{total}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="NaturArea plugin headless")
    parser.add_argument('--db',        required=True,  help="Percorso database OffGallery")
    parser.add_argument('--config',    required=False, help="Percorso config.json plugin")
    parser.add_argument('--directory', required=False, help="Directory immagini (non usato, per compatibilità)")
    parser.add_argument('--mode',      required=False, default='unprocessed',
                        choices=['unprocessed', 'all', 'directory', 'selection', 'ids'],
                        help="Modalità: unprocessed=non processate, all=tutte, selection/ids=da --ids")
    parser.add_argument('--ids',       required=False, help="JSON array di image_id inline")
    parser.add_argument('--ids-file',  required=False, dest='ids_file', help="Path a file JSON con array di image_id")
    parser.add_argument('--filter-bioclip', action='store_true',
                        help="Processa solo foto con bioclip_taxonomy non NULL")
    parser.add_argument('--headless',  action='store_true', help="Modalità headless (nessuna UI Qt)")
    # parse_known_args e non parse_args: OffGallery passa a tutti i plugin
    # anche --offgallery-config, che serve solo a BioNomen. Con parse_args
    # questo plugin usciva subito con 'unrecognized arguments' e non veniva
    # mai eseguito (visto nei log del 01/09/2026). GeoNames usa gia' questa
    # forma, ed e' il motivo per cui era l'unico a funzionare.
    args, _ignorati = parser.parse_known_args()

    # Carica configurazione
    config = {}
    config_path = args.config or str(Path(__file__).parent / 'config.json')
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            config = json.load(f)
    except Exception:
        pass

    # Prepara image_ids se modalità selection o ids (da gallery)
    image_ids = None
    if args.mode in ('selection', 'ids'):
        try:
            if args.ids_file:
                with open(args.ids_file, 'r', encoding='utf-8') as f:
                    image_ids = json.load(f)
            elif args.ids:
                image_ids = json.loads(args.ids)
        except Exception:
            print("ERROR:ids non validi", flush=True)
            sys.exit(1)

    # Importa core
    try:
        from plugins.naturarea.naturarea import process_images
    except ImportError:
        try:
            sys.path.insert(0, str(Path(__file__).parent.parent.parent))
            from plugins.naturarea.naturarea import process_images
        except ImportError as e:
            print(f"ERROR:Import fallito: {e}", flush=True)
            sys.exit(1)

    # Esegui
    try:
        matched, not_matched = process_images(
            db_path=args.db,
            config=config,
            image_ids=image_ids,
            filter_bioclip=args.filter_bioclip,
            unprocessed_only=(args.mode == 'unprocessed'),
            progress_cb=_progress
        )
        total = matched + not_matched
        print(f"DONE:{total}:{matched}:{not_matched}", flush=True)
    except Exception as e:
        print(f"ERROR:{e}", flush=True)
        sys.exit(1)


if __name__ == '__main__':
    main()
