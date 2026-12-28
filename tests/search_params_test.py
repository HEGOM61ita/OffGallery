"""Scheda Ricerca: Reset, salvataggio e caricamento delle ricerche.

Reset lasciava attivi luogo, coordinate e ambito directory (la ricerca dopo
poteva dare zero risultati senza motivo visibile) e una ricerca salvata non
registrava le cartelle scelte. Archivio e configurazione sono temporanei.
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
import yaml

pytest.importorskip("PyQt6")
from PyQt6.QtWidgets import QApplication, QComboBox, QMessageBox

from db_manager_new import DatabaseManager
from gui.search_tab import SearchTab
from i18n import load_language


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def cartelle(tmp_path):
    nomi = [tmp_path / "foto" / n for n in ("uccelli", "fiori")]
    for c in nomi:
        c.mkdir(parents=True)
    return [str(c) for c in nomi]


@pytest.fixture
def tab(app, tmp_path, cartelle, monkeypatch):
    load_language("en")
    db_path = tmp_path / "prova.sqlite"
    db = DatabaseManager(str(db_path))
    for i, c in enumerate(cartelle):
        db.cursor.execute(
            "INSERT INTO images (filename, filepath) VALUES (?, ?)",
            (f"{i}.jpg", os.path.join(c, f"{i}.jpg")))
    db.conn.commit()
    db.conn.close()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(yaml.safe_dump({
        "paths": {"database": str(db_path)},
        "search": {"semantic_threshold": 0.1, "max_results": 100, "fuzzy_enabled": False},
    }), encoding="utf-8")
    monkeypatch.setattr(SearchTab, "_get_config_path", lambda self: str(cfg))
    avvisi = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: avvisi.append(a[2]))
    scheda = SearchTab()
    scheda.avvisi = avvisi
    yield scheda
    scheda.deleteLater()


def _imposta(tab, cartelle):
    tab.search_input.setText("airone in volo")
    tab.threshold_spin.setValue(0.33)
    tab.deep_search_check.setChecked(True)
    tab.strict_slider.setValue(85)
    tab.title_search_check.setChecked(False)
    tab.location_text_filter.setEditText("Verona")
    tab.location_lat_filter.setText("45.4")
    tab.location_lon_filter.setText("10.9")
    tab.iso_max.setValue(800)
    tab.max_results_spin.setValue(37)
    tab.date_filter_enabled.setChecked(True)
    tab._dir_group.setChecked(True)
    tab._dir_widget.set_selected_dirs([cartelle[0]])


def _sql(tab):
    return tab._build_sql_filters()


def test_reset_azzera_ogni_filtro(tab, cartelle):
    neutro = _sql(tab)
    _imposta(tab, cartelle)
    assert _sql(tab) != neutro
    tab.clear_filters()
    assert _sql(tab) == neutro
    p = tab._get_search_params()
    assert (p["query"], p["location_text"], p["location_lat"], p["location_lon"]) == ("", "", "", "")
    assert p["include_title"] is True and p["deep_search"] is False and p["strictness"] == 40
    assert p["directories"] == [] and tab._dir_widget.get_selected_dirs() == []


def test_reset_usa_la_configurazione_e_conserva_max_risultati(tab, cartelle):
    _imposta(tab, cartelle)
    tab.fuzzy_check.setChecked(True)
    tab.clear_filters()
    assert tab.threshold_spin.value() == pytest.approx(0.1)
    assert tab.fuzzy_check.isChecked() is False
    assert tab.max_results_spin.value() == 37


def test_ricerca_salvata_ripristina_tutto(tab, cartelle):
    _imposta(tab, cartelle)
    salvata, filtri = tab._get_search_params(), _sql(tab)
    assert salvata["directories"] == [cartelle[0]]
    tab.clear_filters()
    tab._set_search_params(salvata)
    assert tab._get_search_params() == salvata
    assert _sql(tab) == filtri
    assert tab.date_from.isEnabled() and not tab.avvisi


def test_cartella_sparita_viene_segnalata(tab, cartelle):
    p = tab._get_search_params()
    p["directories"] = [cartelle[1], cartelle[1] + "_sparita"]
    tab._set_search_params(p)
    assert tab._dir_widget.get_selected_dirs() == [cartelle[1]]
    assert len(tab.avvisi) == 1 and "_sparita" in tab.avvisi[0]


def test_ricerca_vecchia_senza_cartelle_non_tocca_l_ambito(tab, cartelle):
    tab._dir_group.setChecked(True)
    tab._dir_widget.set_selected_dirs([cartelle[1]])
    p = tab._get_search_params()
    del p["directories"]
    tab._set_search_params(p)
    assert tab._dir_widget.get_selected_dirs() == [cartelle[1]]


def test_caricamento_azzera_i_filtri_plugin_non_salvati(tab):
    neutra = tab._get_search_params()
    if not tab._plugin_filter_widgets:
        pytest.skip("nessun plugin con filtri")
    for w in tab._plugin_filter_widgets.values():
        if isinstance(w, QComboBox):
            w.addItem("Prova", "prova")
            w.setCurrentIndex(w.count() - 1)
        else:
            w.setText("prova")
    assert tab._get_search_params()["plugin_filters"] != neutra["plugin_filters"]
    tab._set_search_params(neutra)
    assert tab._get_search_params()["plugin_filters"] == neutra["plugin_filters"]
