"""Verifica archivio: trova le foto non più sul disco senza modificare nulla."""
import json
from pathlib import Path

import pytest
from PyQt6.QtWidgets import QApplication, QDialog, QLabel, QMainWindow, QMessageBox

from db_manager_new import DatabaseManager
from gui import archive_check_dialog as acd
from gui.gallery_widgets import _diagnose_file_status
from utils import archive_check
from utils.archive_check import EsitoVerifica, verifica
from utils.path_relink import leggi_schede

_DISCO_ASSENTE = next(f"{c}:\\" for c in "QXYZWVUTSRPO" if not Path(f"{c}:\\").exists())


@pytest.fixture
def archivio(tmp_path):
    """Due foto presenti, due NO FILE, una NO PATH, tre NO DISK."""
    db = DatabaseManager(str(tmp_path / "prova.sqlite"))
    casi = {}
    for nome, cartella, c_e in [
        ("a.jpg", tmp_path / "Foto", True), ("È bella.JPG", tmp_path / "Foto", True),
        ("c.jpg", tmp_path / "Foto", False), ("b.jpg", tmp_path / "Foto", False),
        ("a.jpg", tmp_path / "Sparita", False),
        ("a.jpg", Path(_DISCO_ASSENTE) / "Foto", False), ("b.jpg", Path(_DISCO_ASSENTE) / "Foto", False),
        ("a.jpg", Path(_DISCO_ASSENTE), False),
    ]:
        f = cartella / nome
        if c_e:
            cartella.mkdir(exist_ok=True)
            f.write_bytes(b"foto")
        id_ = db.insert_image({'filename': nome, 'filepath': str(f), 'file_hash': str(f), 'file_size': 4})
        casi[id_] = f
    yield db, casi
    db.conn.close()


def test_stessi_casi_dei_cartelli_della_gallery(archivio):
    db, casi = archivio
    prima = db.conn.execute("SELECT * FROM images").fetchall()
    fatte = []
    esito = verifica(leggi_schede(db.conn), avanzamento=fatte.append)
    attesi = {'no_file': [], 'no_path': [], 'no_disk': [], 'ok': []}
    for id_, f in casi.items():
        attesi[_diagnose_file_status(f)].append(id_)
    assert (len(attesi['ok']), esito.totale, esito.mancanti, esito.non_verificabili) == (2, 8, 6, 0)
    for caso in ('no_file', 'no_path', 'no_disk'):
        assert sorted(getattr(esito, caso)) == attesi[caso]
    assert [casi[i].name for i in esito.no_file] == ["b.jpg", "c.jpg"]     # per percorso
    assert fatte[-1] == 8 and fatte == sorted(fatte)
    assert db.conn.execute("SELECT * FROM images").fetchall() == prima


def test_cartella_illeggibile_non_vale_come_mancante(archivio, monkeypatch):
    db, _ = archivio
    monkeypatch.setattr(archive_check, "_elenco", lambda c: None)
    esito = verifica(leggi_schede(db.conn))
    assert (esito.no_file, esito.no_path, len(esito.no_disk), esito.non_verificabili) == ([], [], 3, 5)


def test_annullata(archivio):
    db, _ = archivio
    assert verifica(leggi_schede(db.conn), annullata=lambda: True) is None


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def test_finestra_parte_da_no_file(app):
    f = acd.ArchiveCheckDialog(EsitoVerifica(100, [1, 2], [3], [4, 5, 6]))
    caselle = [c for c, _ in f._caselle]
    assert [c.isChecked() for c in caselle] == [True, False, False]
    assert f.ids_da_mostrare() == [1, 2] and f._mostra.isEnabled()
    caselle[2].setChecked(True)
    assert f.ids_da_mostrare() == [1, 2, 4, 5, 6]
    caselle[0].setChecked(False), caselle[2].setChecked(False)
    assert f.ids_da_mostrare() == [] and not f._mostra.isEnabled()


def test_finestra_senza_no_file_e_oltre_il_massimo(app, monkeypatch):
    monkeypatch.setattr(acd, "MAX_IN_GALLERY", 2)
    f = acd.ArchiveCheckDialog(EsitoVerifica(100, [], [], [4, 5, 6]))
    caselle = [c for c, _ in f._caselle]
    assert [c.isEnabled() for c in caselle] == [False, False, True]
    assert not any(c.isChecked() for c in caselle) and not f._mostra.isEnabled()
    caselle[2].setChecked(True)
    assert f.ids_da_mostrare() == [4, 5]


@pytest.fixture
def ricerca(app, archivio, monkeypatch, tmp_path):
    from gui.search_tab import SearchTab
    db, casi = archivio
    cfg = tmp_path / "config.yaml"
    cfg.write_text(json.dumps({'paths': {'database': str(tmp_path / 'prova.sqlite')}}), encoding="utf-8")
    monkeypatch.setattr(SearchTab, "_get_config_path", lambda self: str(cfg))
    avvisi = []
    for n in ("information", "critical"):
        monkeypatch.setattr(QMessageBox, n, staticmethod(lambda *a, _n=n: avvisi.append(_n)))
    w = QMainWindow()
    w.db_manager = db
    s = SearchTab(w, {'embedding_generator': None})
    w.setCentralWidget(s)
    in_gallery = []
    s.search_executed.connect(in_gallery.append)
    return s, casi, in_gallery, avvisi


def test_dal_pulsante_alla_gallery(ricerca, monkeypatch):
    s, casi, in_gallery, avvisi = ricerca

    def scegli(finestra):
        finestra._caselle[1][0].setChecked(True)     # NO FILE (già spuntata) + NO PATH
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(acd.ArchiveCheckDialog, "exec", scegli)
    s.check_archive_btn.click()
    assert avvisi == []
    assert [(Path(r['filepath']).parent.name, r['filename']) for r in in_gallery[0]] == [
        ("Foto", "b.jpg"), ("Foto", "c.jpg"), ("Sparita", "a.jpg")]
    assert 'final_score' not in in_gallery[0][0]
    QApplication.processEvents()
    assert s.check_archive_btn.isEnabled()


def test_chiudi_non_apre_la_gallery(ricerca, monkeypatch):
    s, _, in_gallery, avvisi = ricerca
    monkeypatch.setattr(acd.ArchiveCheckDialog, "exec", lambda f: QDialog.DialogCode.Rejected)
    s.check_archive_btn.click()
    assert in_gallery == [] and avvisi == []


def test_tutte_presenti(ricerca, monkeypatch):
    s, casi, in_gallery, avvisi = ricerca
    db = s.window().db_manager
    db.conn.execute(f"DELETE FROM images WHERE id NOT IN ({list(casi)[0]},{list(casi)[1]})")
    db.conn.commit()
    s.check_archive_btn.click()
    assert in_gallery == [] and avvisi == ["information"]
