"""Export in una directory unica di foto con lo stesso nome (issue #22, export).

Usa la vera ExportTab (Qt offscreen) e l'ExifTool incluso nell'app. Le parti che
toccherebbero config e database reali sono disattivate. Senza ExifTool il test
sui sidecar viene saltato.
"""
import json
import os
import shutil
import subprocess
import types
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PyQt6.QtWidgets import QApplication, QMessageBox

ROOT = Path(__file__).resolve().parent.parent
_EXIFTOOL = shutil.which("exiftool") or (
    str(ROOT / "exiftool.exe") if (ROOT / "exiftool.exe").exists() else None)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def tab(qapp, monkeypatch):
    from gui import export_tab as et
    from i18n import load_language
    load_language("it")
    # Niente scritture su config_new.yaml e sul database dell'utente
    monkeypatch.setattr(et.ExportTab, "_save_state_to_config", lambda self, *a, **k: None)
    monkeypatch.setattr(et.ExportTab, "_update_database_sync_state", lambda self, *a, **k: None)
    # Dialoghi: conferma automatica, report finale catturato
    report = []
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    monkeypatch.setattr(QMessageBox, "information",
                        staticmethod(lambda *a, **k: report.append(a[2] if len(a) > 2 else "")))
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: report.append(a)))
    monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a, **k: report.append(a)))
    # L'app chiama "exiftool": con la root nel PATH trova l'eseguibile incluso
    monkeypatch.setenv("PATH", str(ROOT) + os.pathsep + os.environ.get("PATH", ""))
    w = et.ExportTab()
    w._report = report
    return w


def _foto(tmp_path):
    foto = []
    for cartella, colore, titolo, tag in (
            ("2004_08_05", (255, 0, 0), "Titolo 2004", "tag2004"),
            ("2006_06_17", (0, 0, 255), "Titolo 2006", "tag2006")):
        d = tmp_path / "archivio" / cartella
        d.mkdir(parents=True)
        p = d / "IMG_0015.JPG"
        Image.new("RGB", (64, 64), colore).save(p)
        foto.append(types.SimpleNamespace(image_data={
            "filepath": str(p), "filename": p.name, "title": titolo,
            "description": f"Descrizione {titolo}", "tags": json.dumps([tag]),
            "llm_tags": "[]", "bioclip_taxonomy": "", "geo_hierarchy": ""}))
    return foto


def _imposta(tab, items, out_dir, sidecar, copia, struttura, sovrascrivi=False):
    tab.images_to_export = items
    tab.src_dir_radio.setChecked(False)
    for cb, val in ((tab.format_sidecar, sidecar), (tab.format_embedded, False),
                    (tab.format_csv, False), (tab.format_copy, copia)):
        cb.setChecked(val)
    tab.path_single.setChecked(True)
    tab.output_dir_input.setText(str(out_dir))
    tab.copy_preserve_structure.setChecked(struttura)
    tab.copy_overwrite.setChecked(sovrascrivi)
    tab.copy_exclude_gps.setChecked(False)
    tab.copy_exclude_exif.setChecked(False)
    tab.xmp_merge_keywords.setChecked(True)
    tab.xmp_preserve_title.setChecked(True)
    tab.xmp_preserve_description.setChecked(True)


def _leggi_xmp(path):
    out = subprocess.run([_EXIFTOOL, "-j", "-XMP-dc:Title", "-XMP-dc:Subject", str(path)],
                         capture_output=True, text=True, check=True)
    d = json.loads(out.stdout)[0]
    subj = d.get("Subject", [])
    return d.get("Title"), subj if isinstance(subj, list) else [subj]


@pytest.mark.skipif(_EXIFTOOL is None, reason="ExifTool non disponibile")
def test_xmp_omonimi_senza_struttura_non_si_mescolano(tab, tmp_path):
    items = _foto(tmp_path)
    out = tmp_path / "export"
    _imposta(tab, items, out, sidecar=True, copia=False, struttura=False)
    tab._do_export()

    xmp = list(out.rglob("*.xmp"))
    assert len(xmp) == 1
    titolo, soggetti = _leggi_xmp(xmp[0])
    assert titolo == "Titolo 2004"
    assert soggetti == ["tag2004"]          # nessuna keyword dell'altra foto
    assert any("XMP" in r and ": 1" in r for r in tab._report[-1].splitlines()), tab._report


@pytest.mark.skipif(_EXIFTOOL is None, reason="ExifTool non disponibile")
def test_xmp_omonimi_con_struttura_uno_per_cartella(tab, tmp_path):
    items = _foto(tmp_path)
    out = tmp_path / "export"
    _imposta(tab, items, out, sidecar=True, copia=False, struttura=True)
    tab._do_export()

    a = out / "2004_08_05" / "IMG_0015.xmp"
    b = out / "2006_06_17" / "IMG_0015.xmp"
    assert a.exists() and b.exists()
    assert _leggi_xmp(a) == ("Titolo 2004", ["tag2004"])
    assert _leggi_xmp(b) == ("Titolo 2006", ["tag2006"])


def test_copia_piatta_non_sovrascrive_omonima(tab, tmp_path):
    items = _foto(tmp_path)
    out = tmp_path / "export"
    _imposta(tab, items, out, sidecar=False, copia=True, struttura=False, sovrascrivi=True)
    tab._do_export()

    copie = list(out.rglob("*.JPG"))
    assert len(copie) == 1
    r, _g, b = Image.open(copie[0]).convert("RGB").getpixel((32, 32))
    assert r > b                            # resta la foto del 2004
    assert "1" in [riga.split(":")[-1].split("—")[0].strip()
                   for riga in tab._report[-1].splitlines() if "⚠️" in riga]


def test_struttura_attivabile_anche_solo_con_xmp(tab):
    tab.format_copy.setChecked(False)
    tab.format_sidecar.setChecked(True)
    tab.path_single.setChecked(True)
    assert tab.copy_preserve_structure.isEnabled()
    tab.path_original.setChecked(True)
    assert not tab.copy_preserve_structure.isEnabled()


@pytest.mark.skipif(_EXIFTOOL is None, reason="ExifTool non disponibile")
@pytest.mark.parametrize("unisci", [True, False])
def test_riesportare_non_duplica_keyword_e_tag_ai(tab, tmp_path, unisci):
    """Riesportare lo stesso XMP non deve raddoppiare dc:subject né i rami AI|Tags.

    '-TAG=' seguito da '-TAG+=v' non svuota la lista in ExifTool: aggiunge ai valori
    esistenti, quindi ogni export duplicava le keyword (anche con "unisci" spento).
    """
    items = _foto(tmp_path)[:1]
    items[0].image_data["llm_tags"] = json.dumps(["mare", "barca"])
    _imposta(tab, items, tmp_path, sidecar=True, copia=False, struttura=False)
    tab.path_original.setChecked(True)
    tab.xmp_merge_keywords.setChecked(unisci)
    tab.xmp_overwrite_ai_tags.setChecked(True)
    for _ in range(3):
        tab._do_export()
    xmp = Path(items[0].image_data["filepath"]).with_suffix(".xmp")
    out = subprocess.run([_EXIFTOOL, "-j", "-XMP-dc:Subject", "-XMP-lr:HierarchicalSubject", str(xmp)],
                         capture_output=True, text=True, check=True)
    d = json.loads(out.stdout)[0]
    soggetti = d.get("Subject")
    soggetti = soggetti if isinstance(soggetti, list) else [soggetti]
    gerarchia = d.get("HierarchicalSubject")
    gerarchia = gerarchia if isinstance(gerarchia, list) else [gerarchia]
    # Prima le parole dell'utente, poi i tag AI; nell'albero anche la parola dell'utente
    assert soggetti == ["tag2004", "mare", "barca"]
    assert sorted(gerarchia) == ["AI|Tags|barca", "AI|Tags|mare", "tag2004"]


@pytest.mark.skipif(_EXIFTOOL is None, reason="ExifTool non disponibile")
def test_rimedio_issue_22_sovrascrive_tag_ai_e_testi_sbagliati(tab, tmp_path):
    """Il rimedio consigliato: rigenerare e riesportare con "Sovrascrivi tag AI" attivo
    e titolo/descrizione non preservati. I tag AI sbagliati spariscono, quelli scritti
    a mano (dc:subject) restano."""
    items = _foto(tmp_path)[:1]
    d = items[0].image_data
    d.update(llm_tags=json.dumps(["sbagliato"]), title="Titolo sbagliato",
             description="Descrizione sbagliata")
    _imposta(tab, items, tmp_path, sidecar=True, copia=False, struttura=False)
    tab.path_original.setChecked(True)
    tab._do_export()                                   # XMP "contaminato"

    d.update(llm_tags=json.dumps(["giusto"]), title="Titolo giusto",
             description="Descrizione giusta")
    tab.xmp_overwrite_ai_tags.setChecked(True)
    tab.xmp_preserve_title.setChecked(False)
    tab.xmp_preserve_description.setChecked(False)
    tab._do_export()

    xmp = Path(d["filepath"]).with_suffix(".xmp")
    out = subprocess.run([_EXIFTOOL, "-j", "-XMP-dc:Title", "-XMP-dc:Description", "-XMP-dc:Subject",
                          "-XMP-lr:HierarchicalSubject", str(xmp)], capture_output=True, text=True, check=True)
    r = json.loads(out.stdout)[0]
    assert r["Title"] == "Titolo giusto"
    assert r["Description"] == "Descrizione giusta"
    assert r["HierarchicalSubject"] == ["tag2004", "AI|Tags|giusto"]
    # tag manuale conservato, "sbagliato" sparito anche dalle parole semplici
    assert r["Subject"] == ["tag2004", "giusto"]
