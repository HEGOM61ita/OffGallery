"""
BioNomen UI — Interfaccia grafica standalone Qt per il plugin BioNomen.

Argomenti CLI:
  --db /path/to/offgallery.db       (obbligatorio)
  --config /path/to/config_new.yaml (opzionale)

Comunicazione con OffGallery tramite stdout: righe PROGRESS:n:total
"""
# Copyright (C) 2026  OffGallery / HEGOM — All rights reserved.
# Distributed under the OffGallery Plugins License v1.0.
# Proprietary — do NOT redistribute. See LICENSE in this directory.

import sys
import argparse
import json
import logging
from pathlib import Path
from typing import Optional

# Configura logging base (senza accedere a OffGallery)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QProgressBar, QDialog,
    QButtonGroup, QFrame, QDialogButtonBox,
    QMessageBox, QCheckBox, QLineEdit, QFileDialog, QComboBox, QScrollArea,
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QObject
from PyQt6.QtGui import QFont

# ── Vocabolario del plugin (italiano / inglese) ──────────────────────────────
# I testi stanno nel plugin stesso: lo zip funziona con qualsiasi versione di
# OffGallery, anche dove l'aggiornamento non tocca plugins/plugin_i18n.py.
_TXT = {
    "bn.cfg.already": {"it": "già scaricati: {list}", "en": "already downloaded: {list}"},
    "bn.cfg.bad_codes": {"it": "Codici paese non validi per {taxon}: {codes}.\n\nUsare i codici ISO a due lettere (es. IT, FR, ES) o il bottone «Scegli…».", "en": "Invalid country codes for {taxon}: {codes}.\n\nUse two-letter ISO codes (e.g. IT, FR, ES) or the «Choose…» button."},
    "bn.cfg.choose": {"it": "Scegli…", "en": "Choose…"},
    "bn.cfg.dir": {"it": "Directory database", "en": "Database folder"},
    "bn.cfg.geo": {"it": "Copertura geografica", "en": "Geographic coverage"},
    "bn.cfg.geo_hint": {"it": "Insetti e piante contano milioni di specie in tutto il mondo. Limitandoli ad alcuni paesi il download passa da giorni a minuti. I paesi si possono aggiungere in seguito: i nuovi nomi si sommano a quelli già scaricati.", "en": "Insects and plants count millions of species worldwide. Limiting them to a few countries cuts the download from days to minutes. You can add countries later: new names are added to the ones already downloaded."},
    "bn.cfg.geo_ph": {"it": "vuoto = tutto il mondo (lento)", "en": "empty = whole world (slow)"},
    "bn.cfg.geo_tip": {"it": "Codici paese ISO separati da virgola, es: IT, FR, ES.\nVuoto = scarica tutte le specie del mondo.", "en": "ISO country codes separated by commas, e.g. IT, FR, ES.\nEmpty = download every species in the world."},
    "bn.cfg.lang": {"it": "Lingua nome comune:", "en": "Common name language:"},
    "bn.cfg.lang_auto": {"it": "Auto (segue interfaccia)", "en": "Auto (follows interface)"},
    "bn.cfg.mode_dir": {"it": "Scegli directory…", "en": "Choose folder…"},
    "bn.cfg.n_photos": {"it": "({n} foto)", "en": "({n} photos)"},
    "bn.cfg.n_selected": {"it": "({n} selezionate)", "en": "({n} selected)"},
    "bn.cfg.n_species": {"it": "{n} specie", "en": "{n} species"},
    "bn.cfg.need_taxon": {"it": "Seleziona almeno un taxon.", "en": "Select at least one taxon."},
    "bn.cfg.not_downloaded": {"it": "— non scaricato", "en": "— not downloaded"},
    "bn.cfg.online": {"it": "Ricerca online (GBIF, Wikipedia, iNaturalist, Wikidata)", "en": "Online lookup (GBIF, Wikipedia, iNaturalist, Wikidata)"},
    "bn.cfg.options": {"it": "Opzioni", "en": "Options"},
    "bn.cfg.pick_dir": {"it": "Seleziona directory database", "en": "Choose the database folder"},
    "bn.cfg.taxa": {"it": "Taxa da scaricare", "en": "Taxa to download"},
    "bn.cfg.title": {"it": "BioNomen — Configurazione", "en": "BioNomen — Configuration"},
    "bn.countries.hint": {"it": "I paesi selezionati si sommano a quelli già scaricati.", "en": "The selected countries are added to the ones already downloaded."},
    "bn.countries.search": {"it": "Cerca paese…", "en": "Search country…"},
    "bn.countries.title": {"it": "BioNomen — scegli i paesi", "en": "BioNomen — choose countries"},
    "bn.run.done": {"it": "Elaborazione completata.", "en": "Processing complete."},
    "bn.run.error": {"it": "Errore: {e}", "en": "Error: {e}"},
    "bn.run.header": {"it": "🔤 BioNomen — elaborazione in corso", "en": "🔤 BioNomen — processing"},
    "bn.run.running": {"it": "Elaborazione in corso...", "en": "Processing..."},
    "bn.run.stop": {"it": "⏹ Interrompi", "en": "⏹ Stop"},
    "bn.run.stopping": {"it": "Interruzione in corso...", "en": "Stopping..."},
    "bn.run.summary": {"it": "Completate {total}  ✓ {matched} con nome  ✗ {not_matched} senza", "en": "Done {total}  ✓ {matched} with a name  ✗ {not_matched} without"},
    "bn.run.title": {"it": "BioNomen — elaborazione", "en": "BioNomen — processing"},
    "bn.taxon.amphibia": {"it": "Amphibia (Anfibi)", "en": "Amphibia (Amphibians)"},
    "bn.taxon.aves": {"it": "Aves (Uccelli)", "en": "Aves (Birds)"},
    "bn.taxon.insecta": {"it": "Insecta (Insetti)", "en": "Insecta (Insects)"},
    "bn.taxon.mammalia": {"it": "Mammalia (Mammiferi)", "en": "Mammalia (Mammals)"},
    "bn.taxon.plantae": {"it": "Plantae (Piante)", "en": "Plantae (Plants)"},
    "bn.taxon.reptilia": {"it": "Reptilia (Rettili)", "en": "Reptilia (Reptiles)"},
    "bn.time.days": {"it": "{n} giorni", "en": "{n} days"},
    "bn.time.hours": {"it": "{n} ore", "en": "{n} hours"},
    "bn.time.many_hours": {"it": "molte ore", "en": "many hours"},
    "bn.time.minutes": {"it": "{n} minuti", "en": "{n} minutes"},
    "bn.world.back": {"it": "Torna indietro", "en": "Go back"},
    "bn.world.text": {"it": "Stai per scaricare tutte le specie del mondo per:\n\n{names}\n\nÈ un'operazione molto lunga, e la maggior parte di queste specie non ha un nome comune in nessuna lingua.\n\nIndicando uno o più paesi in «Copertura geografica» il download richiede una frazione del tempo (es. Insecta in Italia: 24.698 specie invece di 1.105.104), e i paesi si possono aggiungere in seguito.\n\nProcedere comunque con il download mondiale?", "en": "You are about to download every species in the world for:\n\n{names}\n\nIt takes a very long time, and most of these species have no common name in any language.\n\nIf you enter one or more countries in «Geographic coverage» the download takes a fraction of the time (e.g. Insecta in Italy: 24,698 species instead of 1,105,104), and you can add countries later.\n\nGo ahead with the worldwide download anyway?"},
    "bn.world.title": {"it": "BioNomen — download mondiale", "en": "BioNomen — worldwide download"},
    "bn.world.yes": {"it": "Scarica tutto il mondo", "en": "Download the whole world"},
    "btn.browse": {"it": "Sfoglia…", "en": "Browse…"},
    "btn.cancel": {"it": "Annulla", "en": "Cancel"},
    "btn.save": {"it": "Salva", "en": "Save"},
    "mode.all": {"it": "Tutto il database  (rielabora anche le foto già processate)", "en": "Entire database  (reprocesses already processed photos)"},
    "mode.ids": {"it": "Foto selezionate in Gallery", "en": "Photos selected in Gallery"},
    "mode.title": {"it": "Modalità elaborazione", "en": "Processing mode"},
    "mode.unprocessed": {"it": "Solo foto non ancora processate  (consigliato)", "en": "Unprocessed photos only  (recommended)"},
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


def _taxon_label(taxon_id: str, fallback: str) -> str:
    """Nome del gruppo nella lingua dell'interfaccia (es. "Aves (Uccelli)" / "Aves (Birds)")."""
    txt = pt(f"bn.taxon.{taxon_id}")
    return fallback if txt == f"bn.taxon.{taxon_id}" else txt


def _num(n: int) -> str:
    """Numero con il separatore delle migliaia della lingua dell'interfaccia."""
    s = f"{n:,}"
    return s if _read_lang() == "en" else s.replace(",", ".")



# Lingue selezionabili per il nome comune (ISO 639-1 → etichetta).
# "auto" = eredita dalla lingua interfaccia OffGallery (llm_output_language).
# Coerente con _LANG_MAP in bionomen.py.
# Paesi di riserva se GBIF non è raggiungibile e non c'è ancora la cache: il
# dialogo di configurazione deve restare usabile offline. Sono i più probabili
# per l'utenza del plugin; per gli altri resta la digitazione del codice ISO.
_COUNTRY_FALLBACK = [
    {"iso2": "IT", "title": "Italia"},
    {"iso2": "FR", "title": "Francia"},
    {"iso2": "ES", "title": "Spagna"},
    {"iso2": "DE", "title": "Germania"},
    {"iso2": "CH", "title": "Svizzera"},
    {"iso2": "AT", "title": "Austria"},
    {"iso2": "GB", "title": "Regno Unito"},
    {"iso2": "PT", "title": "Portogallo"},
    {"iso2": "GR", "title": "Grecia"},
    {"iso2": "SI", "title": "Slovenia"},
    {"iso2": "HR", "title": "Croazia"},
    {"iso2": "US", "title": "Stati Uniti"},
]

# GBIF restituisce i nomi dei paesi in inglese ("Italy", "Germany"): in un
# dialogo italiano l'utente cerca "Italia" o "Germania" e non troverebbe nulla.
# Si traducono i più probabili; per gli altri resta il nome inglese, che è
# comunque cercabile insieme al codice ISO.
_COUNTRY_IT = {
    "IT": "Italia", "FR": "Francia", "ES": "Spagna", "DE": "Germania",
    "CH": "Svizzera", "AT": "Austria", "GB": "Regno Unito", "PT": "Portogallo",
    "GR": "Grecia", "SI": "Slovenia", "HR": "Croazia", "US": "Stati Uniti",
    "NL": "Paesi Bassi", "BE": "Belgio", "IE": "Irlanda", "DK": "Danimarca",
    "SE": "Svezia", "NO": "Norvegia", "FI": "Finlandia", "IS": "Islanda",
    "PL": "Polonia", "CZ": "Rep. Ceca", "SK": "Slovacchia", "HU": "Ungheria",
    "RO": "Romania", "BG": "Bulgaria", "RS": "Serbia", "AL": "Albania",
    "TR": "Turchia", "RU": "Russia", "UA": "Ucraina", "MT": "Malta",
    "CY": "Cipro", "MA": "Marocco", "TN": "Tunisia", "EG": "Egitto",
    "ZA": "Sudafrica", "KE": "Kenya", "TZ": "Tanzania", "MG": "Madagascar",
    "BR": "Brasile", "AR": "Argentina", "CL": "Cile", "PE": "Perù",
    "MX": "Messico", "CR": "Costa Rica", "CA": "Canada", "AU": "Australia",
    "NZ": "Nuova Zelanda", "JP": "Giappone", "CN": "Cina", "IN": "India",
    "ID": "Indonesia", "TH": "Thailandia", "VN": "Vietnam", "PH": "Filippine",
}


# Ritmo osservato del download (3 worker verso GBIF, 2 chiamate per specie nel
# ramo per paese, 1 nel mondiale). Misurato: 238 Crocodylia in ~40 s.
_SPECIES_PER_SEC = 6.0


def _hours_estimate(taxon: str) -> str:
    """Durata indicativa di un download mondiale, in parole povere."""
    try:
        import bionomen
        n = bionomen._SPECIES_TOTAL_GBIF.get(taxon, 0)
    except Exception:
        logger.warning("BioNomen: stima durata non disponibile per %s",
                       taxon, exc_info=True)
        return pt("bn.time.many_hours")
    if not n:
        return pt("bn.time.many_hours")
    hours = n / _SPECIES_PER_SEC / 3600
    if hours >= 24:
        return pt("bn.time.days", n=f"{hours / 24:.0f}")
    if hours >= 1:
        return pt("bn.time.hours", n=f"{hours:.0f}")
    return pt("bn.time.minutes", n=f"{hours * 60:.0f}")


def _country_label(iso2: str, title: str) -> str:
    """Nome del paese in italiano se noto (interfaccia italiana), altrimenti quello inglese di GBIF."""
    if _read_lang() == "en":
        return _COUNTRY_EN_FALLBACK.get(iso2, title) if title == _COUNTRY_IT.get(iso2) else title
    return _COUNTRY_IT.get(iso2, title)


# Nomi inglesi dei paesi di riserva (usati solo se GBIF non risponde e non c'è cache)
_COUNTRY_EN_FALLBACK = {
    "IT": "Italy", "FR": "France", "ES": "Spain", "DE": "Germany", "CH": "Switzerland",
    "AT": "Austria", "GB": "United Kingdom", "PT": "Portugal", "GR": "Greece",
    "SI": "Slovenia", "HR": "Croatia", "US": "United States",
}

_country_cache = None


def _country_list():
    """Elenco paesi {iso2, title} da GBIF, con cache su disco e fallback offline.

    La cache evita di dipendere dalla rete ogni volta che si apre Configura;
    il fallback evita che il dialogo diventi inutilizzabile senza rete.
    """
    global _country_cache
    if _country_cache is not None:
        return _country_cache

    cache_file = Path(__file__).parent / "data" / "countries.json"
    try:
        import bionomen
        cache_file = Path(bionomen.load_config().get("data_dir") or cache_file.parent) / "countries.json"
    except Exception:
        logger.warning("BioNomen: data_dir non risolvibile per la cache paesi",
                       exc_info=True)

    try:
        import requests
        data = requests.get("https://api.gbif.org/v1/enumeration/country",
                            timeout=8, headers={"User-Agent": "BioNomen/2.0"}).json()
        out = [{"iso2": c["iso2"], "title": c["title"]}
               for c in data if c.get("iso2") and c.get("title")]
        if out:
            try:
                cache_file.parent.mkdir(parents=True, exist_ok=True)
                cache_file.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
            except Exception:
                logger.warning("BioNomen: scrittura cache paesi fallita", exc_info=True)
            _country_cache = out
            return out
    except Exception:
        logger.warning("BioNomen: elenco paesi da GBIF non disponibile, uso la cache",
                       exc_info=True)

    try:
        if cache_file.exists():
            _country_cache = json.loads(cache_file.read_text(encoding="utf-8"))
            return _country_cache
    except Exception:
        logger.warning("BioNomen: cache paesi illeggibile", exc_info=True)

    _country_cache = _COUNTRY_FALLBACK
    return _country_cache


_LANGUAGE_CHOICES = [
    ("auto", None),   # etichetta dal vocabolario: dipende dalla lingua
    ("it",   "Italiano"),
    ("en",   "English"),
    ("de",   "Deutsch"),
    ("fr",   "Français"),
    ("es",   "Español"),
    ("pt",   "Português"),
]


# Stile progress bar dark-gold (coerente con OffGallery processing_tab)
_PB_STYLE = """
    QProgressBar {
        border: 1px solid #555;
        background: #2a2a2a;
        border-radius: 3px;
        max-height: 8px;
    }
    QProgressBar::chunk {
        background: qlineargradient(
            x1:0, y1:0, x2:1, y2:0,
            stop:0 #C88B2E, stop:1 #E0A84A
        );
        border-radius: 2px;
    }
"""

_DARK_STYLE = """
    QMainWindow, QDialog, QWidget {
        background-color: #2A2A2A;
        color: #E3E3E3;
    }
    QLabel {
        color: #E3E3E3;
    }
    QPushButton {
        background-color: #1C4F63;
        color: #E3E3E3;
        border: none;
        border-radius: 4px;
        padding: 5px 12px;
        font-size: 12px;
    }
    QPushButton:hover {
        background-color: #2A6A82;
    }
    QPushButton:disabled {
        background-color: #3A3A3A;
        color: #808080;
    }
    QComboBox {
        background-color: #1E1E1E;
        color: #E3E3E3;
        border: 1px solid #3A3A3A;
        border-radius: 4px;
        padding: 3px 6px;
    }
    QComboBox QAbstractItemView {
        background-color: #1E1E1E;
        color: #E3E3E3;
        selection-background-color: #1C4F63;
    }
    QFrame[frameShape="4"], QFrame[frameShape="5"] {
        color: #3A3A3A;
    }
"""

# Lingue supportate: (codice, etichetta)
_LANGUAGES = [
    ("it", "Italiano"),
    ("en", "English"),
    ("de", "Deutsch"),
    ("fr", "Français"),
    ("es", "Español"),
    ("pt", "Português"),
]


class WorkerSignals(QObject):
    """Segnali emessi dal thread worker."""
    progress = pyqtSignal(int, int)      # (current, total)
    summary  = pyqtSignal(int, int, int) # (total, matched, not_matched)
    status   = pyqtSignal(str)           # testo descrittivo per lbl_status
    finished = pyqtSignal()
    error = pyqtSignal(str)


class ProcessWorker(QThread):
    """Thread worker per l'elaborazione delle immagini."""

    def __init__(self, db_path: str, mode: str, language: str,
                 ids_file: str = None, directory_filter: str = None, parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self.mode = mode
        self.language = language
        self.ids_file = ids_file
        self.directory_filter = directory_filter
        self.signals = WorkerSignals()
        import threading
        self._stop_event = threading.Event()

    def stop(self):
        """Richiede l'interruzione del worker — il loop si ferma alla prossima specie."""
        self._stop_event.set()

    def run(self):
        """Esegue l'elaborazione in background."""
        try:
            sys.path.insert(0, str(Path(__file__).parent))
            import bionomen

            def _progress_cb(current: int, total: int):
                self.signals.progress.emit(current, total)
                print(f"PROGRESS:{current}:{total}", flush=True)

            # Risolve lista ID se modalità ids
            image_ids = None
            if self.mode == "ids" and self.ids_file:
                try:
                    with open(self.ids_file, "r", encoding="utf-8") as f:
                        image_ids = json.load(f)
                    Path(self.ids_file).unlink(missing_ok=True)  # Cancella file temp
                except Exception as e:
                    logger.warning(f"Impossibile leggere ids_file: {e}")

            total, matched, not_matched = bionomen.process_images(
                offgallery_db_path=self.db_path,
                mode=self.mode,
                language=self.language,
                progress_callback=_progress_cb,
                stop_event=self._stop_event,
                image_ids=image_ids,
                directory_filter=self.directory_filter,
            )
            self.signals.summary.emit(total, matched, not_matched)
            self.signals.finished.emit()

        except Exception as e:
            logger.error(f"Errore elaborazione: {e}", exc_info=True)
            self.signals.error.emit(str(e))


class DownloadWorker(QThread):
    """Thread worker per il download bulk GBIF dei taxa configurati."""

    def __init__(self, language: str = None, parent=None):
        super().__init__(parent)
        self.language = language
        self.signals = WorkerSignals()
        import threading
        self._stop_event = threading.Event()

    def stop(self):
        self._stop_event.set()

    def run(self):
        """Esegue il download bulk in background."""
        try:
            sys.path.insert(0, str(Path(__file__).parent))
            import bionomen

            def _progress_cb(current: int, total: int):
                self.signals.progress.emit(current, total)

            def _status_cb(text: str):
                self.signals.status.emit(text)

            bionomen.download_and_build_database(
                language=getattr(self, "language", None),
                progress_callback=_progress_cb,
                status_callback=_status_cb,
                stop_event=self._stop_event,
            )
            self.signals.finished.emit()

        except Exception as e:
            logger.error(f"Errore download database: {e}", exc_info=True)
            self.signals.error.emit(str(e))


class _CountryPickerDialog(QDialog):
    """Selezione multipla di paesi con filtro di ricerca.

    Stile e struttura allineati a ConfigDialog: stesso tema scuro, stessi
    QCheckBox, stesso QDialogButtonBox Salva/Annulla.
    """

    def __init__(self, selected, parent=None):
        super().__init__(parent)
        self.setWindowTitle(pt("bn.countries.title"))
        self.setStyleSheet(_DARK_STYLE)
        self.setMinimumSize(360, 460)
        self._checks = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        hint = QLabel(pt("bn.countries.hint"))
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #8A8A8A; font-size: 11px;")
        layout.addWidget(hint)

        self._search = QLineEdit()
        self._search.setPlaceholderText(pt("bn.countries.search"))
        self._search.setStyleSheet(
            "background: #1E1E1E; color: #E3E3E3; border: 1px solid #3A3A3A; "
            "border-radius: 3px; padding: 3px 6px;"
        )
        self._search.textChanged.connect(self._filter)
        layout.addWidget(self._search)

        # Lista scrollabile: 250 paesi non stanno in un dialogo.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("border: 1px solid #3A3A3A; border-radius: 3px;")
        inner = QWidget()
        self._list_layout = QVBoxLayout(inner)
        self._list_layout.setContentsMargins(8, 8, 8, 8)
        self._list_layout.setSpacing(2)

        # Etichetta italiana quando c'è, ma la ricerca guarda anche il nome
        # inglese di GBIF: chi digita "Germany" trova comunque la Germania.
        self._haystack = {}
        # I già selezionati vanno in cima: in una lista alfabetica di 250 voci
        # l'utente non vedrebbe le proprie scelte senza scorrere.
        items = [(c["iso2"], _country_label(c["iso2"], c["title"]), c["title"])
                 for c in _country_list()]
        items.sort(key=lambda x: (x[0] not in selected, x[1]))
        self._sep_line = None
        for i, (iso2, label, en_title) in enumerate(items):
            # Riga di stacco tra i selezionati (in cima) e tutti gli altri
            if selected and i == len(selected) and self._sep_line is None:
                self._sep_line = QFrame()
                self._sep_line.setFrameShape(QFrame.Shape.HLine)
                self._sep_line.setFrameShadow(QFrame.Shadow.Sunken)
                self._list_layout.addWidget(self._sep_line)
            cb = QCheckBox(f"{label}  ({iso2})")
            cb.setChecked(iso2 in selected)
            self._checks[iso2] = cb
            self._haystack[iso2] = f"{label} {en_title} {iso2}".lower()
            self._list_layout.addWidget(cb)
        self._list_layout.addStretch()
        scroll.setWidget(inner)
        layout.addWidget(scroll, stretch=1)

        btn_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Save
        )
        btn_box.button(QDialogButtonBox.StandardButton.Save).setText(pt("btn.save"))
        btn_box.button(QDialogButtonBox.StandardButton.Cancel).setText(pt("btn.cancel"))
        btn_box.accepted.connect(self.accept)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)

    def _filter(self, text: str):
        needle = text.strip().lower()
        for iso2, cb in self._checks.items():
            cb.setVisible(not needle or needle in self._haystack.get(iso2, ""))
        # Durante la ricerca lo stacco "selezionati / altri" non ha più senso
        if self._sep_line is not None:
            self._sep_line.setVisible(not needle)

    def selected(self):
        return [iso2 for iso2, cb in self._checks.items() if cb.isChecked()]


class ConfigDialog(QDialog):
    """
    Dialog configurazione BioNomen.

    Sezioni:
    - Taxa da scaricare (checkbox per Aves, Mammalia, ...)
    - Directory dati (dove salvare i DB per taxon)
    - Modalità elaborazione (4 opzioni)
    """

    def __init__(self, current_mode: str,
                 count_unprocessed: int = -1, count_total: int = -1,
                 count_gallery: int = -1,
                 parent=None):
        super().__init__(parent)
        self.setWindowTitle(pt("bn.cfg.title"))
        self.setModal(True)
        self.setMinimumWidth(420)
        self.setStyleSheet(_DARK_STYLE)

        # L'avviso sul download mondiale si mostra una volta sola per dialogo:
        # chi ha già detto "sì, procedi" non va richiesto a ogni Salva.
        self._confirmed_worldwide = False

        self._mode = current_mode
        self._count_unprocessed = count_unprocessed
        self._count_total = count_total
        self._count_gallery = count_gallery

        # Carica config corrente
        sys.path.insert(0, str(Path(__file__).parent))
        import bionomen
        self._cfg = bionomen.load_config()

        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        _sep = lambda: self._make_sep()

        # --- Sezione Taxa ---
        taxa_label = QLabel(pt("bn.cfg.taxa"))
        taxa_label.setStyleSheet("font-weight: bold; font-size: 12px;")
        layout.addWidget(taxa_label)

        import bionomen
        self._taxa_checks = {}
        enabled = set(self._cfg.get("taxa_enabled", ["aves"]))
        taxa_items = list(bionomen.TAXA.items())

        # Stato dei DB già scaricati, per taxon: mostrato accanto alla checkbox.
        # La dimensione in KB non dice se un DB è completo (è solo testo), il
        # numero di nomi sì → lo esponiamo qui invece di richiedere un terminale.
        try:
            report = {r["taxon"]: r for r in bionomen.get_database_report()}
        except Exception:
            report = {}

        grid = QHBoxLayout()
        col_left  = QVBoxLayout()
        col_right = QVBoxLayout()
        mid = (len(taxa_items) + 1) // 2
        for i, (taxon_id, info) in enumerate(taxa_items):
            cb = QCheckBox(_taxon_label(taxon_id, info["label"]))
            cb.setChecked(taxon_id in enabled)
            self._taxa_checks[taxon_id] = cb

            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.addWidget(cb)

            rep = report.get(taxon_id)
            if rep:
                detail = rep.get("detail_en") if _read_lang() == "en" and rep.get("detail_en") else rep["detail"]
                if rep["status"] == "ok":
                    txt, color = f"✓ {detail}", "#5FAF5F"
                elif rep["status"] == "incomplete":
                    txt, color = f"⚠ {detail}", "#E0A84A"
                else:
                    txt, color = pt("bn.cfg.not_downloaded"), "#8A8A8A"
                state = QLabel(txt)
                state.setStyleSheet(f"color: {color}; font-size: 11px;")
                row.addWidget(state)
            row.addStretch()
            (col_left if i < mid else col_right).addLayout(row)
        grid.addLayout(col_left)
        grid.addLayout(col_right)
        layout.addLayout(grid)

        layout.addWidget(_sep())

        # --- Sezione Copertura geografica (solo insecta/plantae) ---
        # Solo questi due taxa superano il tetto GBIF: insecta ha 1.105.104 specie
        # nel mondo ma 24.698 osservate in Italia, plantae 446.842 contro 16.020.
        # Per gli altri (9.815-21.100) il mondiale si scarica in pochi minuti e un
        # filtro qui sarebbe solo un bottone in più senza guadagno.
        geo_label = QLabel(pt("bn.cfg.geo"))
        geo_label.setStyleSheet("font-weight: bold; font-size: 12px;")
        layout.addWidget(geo_label)

        geo_hint = QLabel(pt("bn.cfg.geo_hint"))
        geo_hint.setWordWrap(True)
        geo_hint.setStyleSheet("color: #8A8A8A; font-size: 11px;")
        layout.addWidget(geo_hint)

        self._country_rows = {}
        cfg_countries = self._cfg.get("taxa_countries") or {}
        for taxon_id in bionomen.COUNTRY_FILTERABLE:
            info = bionomen.TAXA.get(taxon_id)
            if not info:
                continue
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)

            name = QLabel(_taxon_label(taxon_id, info["label"]))
            name.setFixedWidth(150)
            row.addWidget(name)

            edit = QLineEdit(", ".join(cfg_countries.get(taxon_id, []) or []))
            edit.setPlaceholderText(pt("bn.cfg.geo_ph"))
            edit.setStyleSheet(
                "background: #1E1E1E; color: #E3E3E3; border: 1px solid #3A3A3A; "
                "border-radius: 3px; padding: 3px 6px;"
            )
            edit.setToolTip(pt("bn.cfg.geo_tip"))
            row.addWidget(edit, stretch=1)

            btn = QPushButton(pt("bn.cfg.choose"))
            btn.setFixedWidth(80)
            btn.clicked.connect(lambda _, t=taxon_id: self._pick_countries(t))
            row.addWidget(btn)

            # Cosa c'è già nel DB: rende evidente che aggiungere è un append.
            try:
                lang = bionomen.resolve_language(plugin_cfg=self._cfg)
                done = bionomen.get_downloaded_countries(taxon_id, lang)
            except Exception:
                logger.warning("BioNomen: lettura paesi DB fallita per %s",
                               taxon_id, exc_info=True)
                done = []
            state = QLabel(pt("bn.cfg.already", list=(", ".join(done) if done else "—")))
            state.setStyleSheet("color: #5FAF5F; font-size: 11px;" if done
                                else "color: #8A8A8A; font-size: 11px;")
            row.addWidget(state)

            self._country_rows[taxon_id] = edit
            layout.addLayout(row)

        layout.addWidget(_sep())

        # --- Sezione Directory dati ---
        dir_label = QLabel(pt("bn.cfg.dir"))
        dir_label.setStyleSheet("font-weight: bold; font-size: 12px;")
        layout.addWidget(dir_label)

        dir_row = QHBoxLayout()
        self._dir_edit = QLineEdit(self._cfg.get("data_dir", ""))
        self._dir_edit.setStyleSheet(
            "background: #1E1E1E; color: #E3E3E3; border: 1px solid #3A3A3A; "
            "border-radius: 3px; padding: 3px 6px;"
        )
        dir_row.addWidget(self._dir_edit)

        btn_browse = QPushButton(pt("btn.browse"))
        btn_browse.setFixedWidth(80)
        btn_browse.clicked.connect(self._browse_dir)
        dir_row.addWidget(btn_browse)
        layout.addLayout(dir_row)

        layout.addWidget(_sep())

        # --- Sezione Modalità elaborazione ---
        mode_label = QLabel(pt("mode.title"))
        mode_label.setStyleSheet("font-weight: bold; font-size: 12px;")
        layout.addWidget(mode_label)

        # Gruppo esclusivo di checkbox (mutua esclusione come radiobutton, stile nativo)
        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)

        lbl_unprocessed = pt("mode.unprocessed")
        lbl_all = pt("mode.all")
        lbl_gallery = pt("mode.ids")
        lbl_directory = pt("bn.cfg.mode_dir")

        if self._count_unprocessed >= 0:
            lbl_unprocessed += "  " + pt("bn.cfg.n_photos", n=_num(self._count_unprocessed))
        if self._count_total >= 0:
            lbl_all += "  " + pt("bn.cfg.n_photos", n=_num(self._count_total))
        if self._count_gallery >= 0:
            lbl_gallery += "  " + pt("bn.cfg.n_selected", n=_num(self._count_gallery))

        self.cb_unprocessed = QCheckBox(lbl_unprocessed)
        self.cb_all         = QCheckBox(lbl_all)
        self.cb_gallery     = QCheckBox(lbl_gallery)
        self.cb_directory   = QCheckBox(lbl_directory)

        self._mode_group.addButton(self.cb_unprocessed, 0)
        self._mode_group.addButton(self.cb_all,         1)
        self._mode_group.addButton(self.cb_gallery,     2)
        self._mode_group.addButton(self.cb_directory,   3)

        for cb in (self.cb_unprocessed, self.cb_all, self.cb_gallery, self.cb_directory):
            layout.addWidget(cb)

        # Seleziona modalità corrente
        _map = {"unprocessed": self.cb_unprocessed, "all": self.cb_all,
                "ids": self.cb_gallery, "directory": self.cb_directory}
        _map.get(self._mode, self.cb_unprocessed).setChecked(True)

        layout.addWidget(_sep())

        # --- Sezione Opzioni ---
        opt_label = QLabel(pt("bn.cfg.options"))
        opt_label.setStyleSheet("font-weight: bold; font-size: 12px;")
        layout.addWidget(opt_label)

        self.cb_online = QCheckBox(pt("bn.cfg.online"))
        self.cb_online.setChecked(self._cfg.get("online_lookup", True))
        layout.addWidget(self.cb_online)

        # Selettore lingua nome comune — indipendente dalla lingua dei testi LLM.
        # Permette es. "descrizioni in italiano + nome comune in inglese".
        lang_row = QHBoxLayout()
        lang_row.addWidget(QLabel(pt("bn.cfg.lang")))
        self.combo_language = QComboBox()
        for code, label in _LANGUAGE_CHOICES:
            self.combo_language.addItem(label or pt("bn.cfg.lang_auto"), code)
        _cur_mode = self._cfg.get("language_mode", "auto")
        _idx = self.combo_language.findData(_cur_mode)
        self.combo_language.setCurrentIndex(_idx if _idx >= 0 else 0)
        lang_row.addWidget(self.combo_language, stretch=1)
        layout.addLayout(lang_row)

        layout.addWidget(_sep())

        # --- Bottoni OK/Annulla ---
        btn_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Save
        )
        btn_box.button(QDialogButtonBox.StandardButton.Save).setText(pt("btn.save"))
        btn_box.button(QDialogButtonBox.StandardButton.Cancel).setText(pt("btn.cancel"))
        btn_box.accepted.connect(self._on_accept)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)

    def _make_sep(self) -> QFrame:
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setFrameShadow(QFrame.Shadow.Sunken)
        return sep

    def _pick_countries(self, taxon: str):
        """Dialogo di selezione paesi per un taxon (lista con ricerca, multi-scelta)."""
        edit = self._country_rows.get(taxon)
        if edit is None:
            return
        current = {c.strip().upper() for c in edit.text().split(",") if c.strip()}
        dlg = _CountryPickerDialog(current, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            edit.setText(", ".join(dlg.selected()))

    def _browse_dir(self):
        current = self._dir_edit.text() or str(Path(__file__).parent / "data")
        chosen = QFileDialog.getExistingDirectory(self, pt("bn.cfg.pick_dir"), current)
        if chosen:
            self._dir_edit.setText(chosen)

    def _on_accept(self):
        # Salva config
        import bionomen
        taxa_enabled = [tid for tid, cb in self._taxa_checks.items() if cb.isChecked()]
        if not taxa_enabled:
            QMessageBox.warning(self, "BioNomen", pt("bn.cfg.need_taxon"))
            return
        self._cfg["taxa_enabled"] = taxa_enabled
        self._cfg["data_dir"] = self._dir_edit.text().strip()
        self._cfg["mode"] = self.get_mode()
        self._cfg["online_lookup"] = self.cb_online.isChecked()
        self._cfg["language_mode"] = self.combo_language.currentData() or "auto"

        # Paesi per taxon. Si validano qui: un codice sbagliato non darebbe errore
        # da GBIF, darebbe zero specie — cioè un DB vuoto senza spiegazione.
        valid = {c["iso2"] for c in _country_list()}
        taxa_countries = {}
        for taxon_id, edit in self._country_rows.items():
            codes = [c.strip().upper() for c in edit.text().split(",") if c.strip()]
            bad = [c for c in codes if c not in valid]
            if bad:
                QMessageBox.warning(
                    self, "BioNomen",
                    pt("bn.cfg.bad_codes",
                       taxon=_taxon_label(taxon_id, bionomen.TAXA[taxon_id]['label']),
                       codes=", ".join(bad))
                )
                return
            if codes:
                taxa_countries[taxon_id] = codes
        self._cfg["taxa_countries"] = taxa_countries

        # Avviso (non blocco) se si sta per scaricare il mondo intero su un taxon
        # enorme: 1.105.104 specie a ~6 specie/s sono ~51 ore, e quasi nessuna ha
        # un nome comune. Chi lo vuole davvero può procedere.
        heavy = [t for t in bionomen.COUNTRY_FILTERABLE
                 if t in taxa_enabled and not taxa_countries.get(t)]
        if heavy and not self._confirmed_worldwide:
            names = "\n".join(
                f"  • {_taxon_label(t, bionomen.TAXA[t]['label'])}: "
                + pt("bn.cfg.n_species", n=_num(bionomen._SPECIES_TOTAL_GBIF.get(t, 0)))
                + f" (~{_hours_estimate(t)})"
                for t in heavy
            )
            box = QMessageBox(self)
            box.setWindowTitle(pt("bn.world.title"))
            box.setIcon(QMessageBox.Icon.Question)
            box.setText(pt("bn.world.text", names=names))
            # Bottoni con testo esplicito (i "Yes"/"No" standard di Qt non dicono cosa succede)
            btn_yes = box.addButton(pt("bn.world.yes"),
                                    QMessageBox.ButtonRole.AcceptRole)
            box.addButton(pt("bn.world.back"), QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(box.buttons()[-1])
            box.exec()
            if box.clickedButton() is not btn_yes:
                return
            self._confirmed_worldwide = True

        bionomen.save_config(self._cfg)
        self.accept()

    def get_mode(self) -> str:
        if self.cb_all.isChecked():
            return "all"
        if self.cb_gallery.isChecked():
            return "ids"
        if self.cb_directory.isChecked():
            return "directory"
        return "unprocessed"


class BioNomenWindow(QMainWindow):
    """
    Finestra di elaborazione BioNomen — aperta come subprocess da OffGallery.
    Mostra solo: progress bar, counter foto, label stato, bottone Interrompi.
    Configura/DB/Avvia sono nella PluginCard di OffGallery.
    """

    def __init__(self, db_path: str, config_path: Optional[str] = None,
                 offgallery_config: Optional[str] = None):
        super().__init__()
        self.db_path = db_path
        self.config_path = config_path
        self.offgallery_config = offgallery_config

        self._language = self._load_language_from_config()
        self._mode = "unprocessed"
        self._ids_file = None         # Path file JSON con lista ID (modalità ids)
        self._directory_filter = None # Path directory da filtrare (modalità directory)
        self._worker = None
        self._total = 0

        self.setWindowTitle(pt("bn.run.title"))
        self.setMinimumSize(520, 160)
        self.resize(580, 180)
        self.setStyleSheet(_DARK_STYLE)

        self._build_ui()

    def _load_language_from_config(self) -> str:
        """Risolve la lingua nome comune: language_mode del plugin, o interfaccia se 'auto'."""
        try:
            import bionomen
            return bionomen.resolve_language(self.offgallery_config)
        except Exception:
            return "it"

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(16, 16, 16, 16)
        main_layout.setSpacing(10)

        # === Intestazione minimale ===
        header_layout = QHBoxLayout()
        title_label = QLabel(pt("bn.run.header"))
        title_label.setStyleSheet("font-size: 13px; font-weight: bold; color: #E0A84A;")
        header_layout.addWidget(title_label)

        self.btn_start = QPushButton(pt("bn.run.stop"))
        self.btn_start.setFixedWidth(110)
        self.btn_start.clicked.connect(self._on_start_stop)
        header_layout.addWidget(self.btn_start)

        main_layout.addLayout(header_layout)

        # === Progress bar + counter ===
        self.progress_bar = QProgressBar()
        self.progress_bar.setStyleSheet(_PB_STYLE)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.hide()

        progress_row = QHBoxLayout()
        progress_row.addWidget(self.progress_bar)

        self.lbl_counter = QLabel("0 / 0")
        self.lbl_counter.setStyleSheet("font-size: 11px; color: #B0B0B0; min-width: 200px;")
        self.lbl_counter.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.lbl_counter.hide()
        progress_row.addWidget(self.lbl_counter)

        main_layout.addLayout(progress_row)

        # === Label stato elaborazione ===
        self.lbl_status = QLabel("")
        self.lbl_status.setStyleSheet("font-size: 11px; color: #B0B0B0;")
        self.lbl_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        main_layout.addWidget(self.lbl_status)

        main_layout.addStretch()

    def _on_start_stop(self):
        """Interrompe l'elaborazione se in corso."""
        if self._worker and self._worker.isRunning():
            self._worker.stop()
            self.btn_start.setEnabled(False)
            self.lbl_status.setText(pt("bn.run.stopping"))

    def _start_processing(self):
        """Avvia l'elaborazione delle immagini in background."""
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.show()
        self.lbl_counter.setText("0 / 0")
        self.lbl_counter.show()
        self.lbl_status.setText(pt("bn.run.running"))
        self._total = 0

        self._worker = ProcessWorker(
            db_path=self.db_path,
            mode=self._mode,
            language=self._language,
            ids_file=self._ids_file,
            directory_filter=self._directory_filter,
            parent=self,
        )
        self._worker.signals.progress.connect(self._on_process_progress)
        self._worker.signals.summary.connect(self._on_summary)
        self._worker.signals.finished.connect(self._on_process_finished)
        self._worker.signals.error.connect(self._on_worker_error)
        self._worker.start()

    def _on_process_progress(self, current: int, total: int):
        """Aggiorna progress bar e counter durante l'elaborazione."""
        if total > 0:
            self.progress_bar.setValue(int(current * 100 / total))
        cur_fmt = f"{current:,}".replace(",", ".")
        tot_fmt = f"{total:,}".replace(",", ".")
        self.lbl_counter.setText(f"{cur_fmt} / {tot_fmt}")
        self._total = total

    def _on_summary(self, total: int, matched: int, not_matched: int):
        """Riceve il riepilogo finale."""
        self.lbl_status.setText(
            pt("bn.run.summary", total=total, matched=matched, not_matched=not_matched)
        )

    def _on_process_finished(self):
        """Chiamato al completamento dell'elaborazione."""
        self.btn_start.setEnabled(False)  # non serve più — la finestra può essere chiusa
        self.progress_bar.setValue(100)
        if self.lbl_status.text() == pt("bn.run.running"):
            self.lbl_status.setText(pt("bn.run.done"))
        self._worker = None

    def _on_worker_error(self, error_msg: str):
        """Gestisce errori dal worker."""
        self.progress_bar.hide()
        self.lbl_counter.hide()
        self.lbl_status.setText(pt("bn.run.error", e=error_msg))
        self._worker = None
        logger.error(f"Worker error: {error_msg}")

    def closeEvent(self, event):
        """Interrompe il worker se attivo prima di chiudere."""
        if self._worker and self._worker.isRunning():
            self._worker.stop()
            self._worker.wait(3000)
        event.accept()


def _run_headless(db_path: str, mode: str, directory: str = None,
                  ids_file: str = None, config_path: str = None,
                  offgallery_config: str = None):
    """Esegue l'elaborazione senza finestra Qt — emette PROGRESS su stdout."""
    import threading

    stop_event = threading.Event()

    def _progress_cb(current: int, total: int):
        print(f"PROGRESS:{current}:{total}", flush=True)

    sys.path.insert(0, str(Path(__file__).parent))
    import bionomen

    # Risolve la lingua nome comune: language_mode del plugin, o interfaccia se "auto".
    lang = bionomen.resolve_language(offgallery_config)

    image_ids = None
    if mode == "ids" and ids_file:
        try:
            with open(ids_file, "r", encoding="utf-8") as f:
                image_ids = json.load(f)
            Path(ids_file).unlink(missing_ok=True)
        except Exception as e:
            logger.warning(f"Impossibile leggere ids_file: {e}")

    try:
        total, matched, not_matched = bionomen.process_images(
            offgallery_db_path=db_path,
            mode=mode,
            language=lang,
            progress_callback=_progress_cb,
            stop_event=stop_event,
            image_ids=image_ids,
            directory_filter=directory,
        )
        print(f"PROGRESS:{total}:{total}", flush=True)
        print(f"DONE:{total}:{matched}:{not_matched}", flush=True)
    except Exception as e:
        print(f"ERROR:{e}", flush=True)
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="BioNomen — Nomi comuni biologici GBIF")
    parser.add_argument("--db", required=True,
                        help="Path al database OffGallery")
    parser.add_argument("--config", default=None,
                        help="Path al config.json del plugin BioNomen (opzionale)")
    parser.add_argument("--offgallery-config", default=None,
                        help="Path al config_new.yaml di OffGallery — usato per ereditare "
                             "la lingua interfaccia quando language_mode='auto'")
    parser.add_argument("--mode", default=None,
                        choices=["unprocessed", "all", "ids", "directory"],
                        help="Modalita' elaborazione. Se fornito, avvia automaticamente.")
    parser.add_argument("--ids-file", default=None,
                        help="Path a file JSON con lista ID immagini (modalita' ids)")
    parser.add_argument("--directory", default=None,
                        help="Path directory da filtrare nel DB (modalita' directory)")
    parser.add_argument("--headless", action="store_true",
                        help="Esegui senza finestra Qt (solo stdout PROGRESS)")
    parser.add_argument("--filter-bioclip", action="store_true",
                        help="Elabora solo immagini con bioclip_taxonomy (già default in bionomen)")
    # parse_known_args come gli altri plugin: un'opzione in piu' passata da
    # una versione futura di OffGallery non deve impedire l'avvio.
    args, _ignorati = parser.parse_known_args()

    if not Path(args.db).exists():
        print(f"ERRORE: Database non trovato: {args.db}", file=sys.stderr)
        sys.exit(1)

    # Modalità headless: niente Qt, niente finestra
    if args.headless:
        mode = args.mode or "unprocessed"
        _run_headless(
            db_path=args.db,
            mode=mode,
            directory=args.directory,
            ids_file=args.ids_file,
            config_path=args.config,
            offgallery_config=args.offgallery_config,
        )
        return

    app = QApplication(sys.argv)
    app.setApplicationName("BioNomen")

    window = BioNomenWindow(db_path=args.db, config_path=args.config,
                            offgallery_config=args.offgallery_config)

    # Se modalita' e' passata da OffGallery, avvia elaborazione automaticamente
    if args.mode:
        window._mode = args.mode
        if args.ids_file:
            window._ids_file = args.ids_file
        if args.directory:
            window._directory_filter = args.directory
        window.show()
        from PyQt6.QtCore import QTimer
        QTimer.singleShot(100, window._start_processing)
    else:
        window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
