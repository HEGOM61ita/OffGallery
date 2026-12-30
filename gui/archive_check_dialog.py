"""
Verifica archivio — thread di controllo e finestra di riepilogo.

Il pulsante sta nella scheda Ricerca, i risultati si vedono in Gallery.
"""

import logging
import time

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
)

from gui.gallery_widgets import COLORS, POPUP_STYLE
from i18n import current_language, t

logger = logging.getLogger(__name__)

# Quante foto mostrare insieme: ogni scheda della Gallery è un widget, e con un disco
# scollegato le foto non trovate possono essere decine di migliaia
MAX_IN_GALLERY = 1000


def _numero(n: int) -> str:
    """Migliaia separate come nella lingua dell'interfaccia: 22.581 / 22,581."""
    testo = f"{n:,}"
    return testo.replace(",", ".") if current_language() == 'it' else testo


class ArchiveCheckWorker(QThread):
    """Interroga i dischi fuori dal thread grafico: quelli di rete o in standby
    possono far aspettare parecchi secondi."""
    avanzamento = pyqtSignal(int)

    def __init__(self, schede, parent=None):
        super().__init__(parent)
        self._schede = schede
        self._annullata = False
        self._ultimo = 0.0
        self.esito = None
        self.errore = None

    def annulla(self):
        self._annullata = True

    def _avanza(self, fatte):
        # Un segnale per cartella sarebbe troppo: bastano dieci al secondo
        ora = time.monotonic()
        if ora - self._ultimo >= 0.1:
            self._ultimo = ora
            self.avanzamento.emit(fatte)

    def run(self):
        try:
            from utils.archive_check import verifica
            self.esito = verifica(self._schede, lambda: self._annullata, self._avanza)
        except Exception as e:
            logger.error("Verifica archivio fallita: %s", e, exc_info=True)
            self.errore = e


class ArchiveCheckDialog(QDialog):
    """Riepilogo delle foto non trovate: l'utente sceglie quali aprire in Gallery."""

    def __init__(self, esito, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("search.archive.title"))
        self.setModal(True)
        self.setMinimumWidth(500)
        self.setStyleSheet(POPUP_STYLE + f"""
            QCheckBox {{
                color: {COLORS['popup_text']};
                font-size: 12px;
                font-weight: bold;
                spacing: 8px;
            }}
            QCheckBox:disabled, QLabel:disabled {{
                color: #707070;
            }}
            QPushButton {{
                font-size: 12px;
            }}
            QPushButton:disabled {{
                background-color: {COLORS['grafite_light']};
                color: #808080;
            }}
            QPushButton#secondario {{
                background-color: {COLORS['grafite_light']};
                color: {COLORS['popup_text']};
            }}
            QPushButton#secondario:hover {{
                background-color: #4A4A4A;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        titolo = QLabel(t("search.archive.summary",
                          total=_numero(esito.totale), missing=_numero(esito.mancanti)))
        titolo.setStyleSheet("font-size: 14px; font-weight: bold;")
        layout.addWidget(titolo)
        layout.addWidget(self._linea())

        # Una riga per caso: casella, significato, numero di foto
        griglia = QGridLayout()
        griglia.setHorizontalSpacing(16)
        griglia.setVerticalSpacing(10)
        griglia.setColumnStretch(1, 1)
        self._caselle = []      # (casella, id delle foto)
        for riga, (nome, spiegazione, ids) in enumerate((
            (t("widgets.status.no_file"), t("search.archive.no_file"), esito.no_file),
            (t("widgets.status.no_path"), t("search.archive.no_path"), esito.no_path),
            (t("widgets.status.no_disk"), t("search.archive.no_disk"), esito.no_disk),
        )):
            casella = QCheckBox(nome)
            testo = QLabel(spiegazione)
            # Anche il clic sulla spiegazione spunta la casella
            testo.mousePressEvent = lambda _e, c=casella: c.toggle()
            numero = QLabel(_numero(len(ids)))
            numero.setStyleSheet("font-weight: bold;")
            numero.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            for colonna, w in enumerate((casella, testo, numero)):
                w.setEnabled(bool(ids))
                griglia.addWidget(w, riga, colonna)
            casella.toggled.connect(self._aggiorna)
            self._caselle.append((casella, ids))
        layout.addLayout(griglia)
        layout.addWidget(self._linea())

        note = []
        if esito.no_path or esito.no_disk:
            note.append(t("search.archive.hint_relink"))
        if esito.mancanti > MAX_IN_GALLERY:
            note.append(t("search.archive.hint_max", max=_numero(MAX_IN_GALLERY)))
        if esito.non_verificabili:
            note.append(t("search.archive.unreadable", n=_numero(esito.non_verificabili)))
        for nota in note:
            etichetta = QLabel(nota)
            etichetta.setWordWrap(True)
            etichetta.setStyleSheet(f"color: {COLORS['grigio_medio']};")
            layout.addWidget(etichetta)

        pulsanti = QHBoxLayout()
        pulsanti.setSpacing(10)
        pulsanti.addStretch()
        chiudi = QPushButton(t("search.archive.btn_close"))
        chiudi.setObjectName("secondario")
        chiudi.setAutoDefault(False)
        chiudi.clicked.connect(self.reject)
        self._mostra = QPushButton()
        self._mostra.setDefault(True)
        self._mostra.clicked.connect(self.accept)
        pulsanti.addWidget(chiudi)
        pulsanti.addWidget(self._mostra)
        layout.addSpacing(2)
        layout.addLayout(pulsanti)

        # Solo NO FILE all'inizio: NO PATH e NO DISK di solito sono foto che esistono
        # ancora, e mescolate alle altre si rischierebbe di eliminarle insieme
        self._caselle[0][0].setChecked(bool(esito.no_file))
        self._aggiorna()

    @staticmethod
    def _linea():
        linea = QFrame()
        linea.setFixedHeight(1)
        linea.setStyleSheet(f"background-color: {COLORS['popup_border']};")
        return linea

    def _scelte(self) -> list:
        return [id_ for casella, ids in self._caselle if casella.isChecked() for id_ in ids]

    def _aggiorna(self):
        n = len(self._scelte())
        self._mostra.setEnabled(n > 0)
        if n > MAX_IN_GALLERY:
            testo = t("search.archive.btn_show_max", max=_numero(MAX_IN_GALLERY), n=_numero(n))
        elif n:
            testo = t("search.archive.btn_show_n", n=_numero(n))
        else:
            testo = t("search.archive.btn_show")
        self._mostra.setText(testo)

    def ids_da_mostrare(self) -> list:
        return self._scelte()[:MAX_IN_GALLERY]
