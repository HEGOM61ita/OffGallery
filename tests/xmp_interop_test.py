"""Scambio di parole chiave con gli altri programmi: ciò che OffGallery scrive e rilegge.

Regole (utils/tag_hierarchy.compose_keywords, utils/xmp_fields.py), verificate anche con
Lightroom Classic 14.3 il 2026-12-28:
- ogni livello dei rami di OffGallery anche in dc:subject, etichette di servizio escluse
  (senza, "Leggi metadati da file" di Lightroom scarta i rami);
- parole semplici dell'utente anche in lr:hierarchicalSubject (come fa Lightroom);
- rientrando, le parole di OffGallery non diventano mai tag dell'utente;
- nei JPEG il blocco IPTC, se c'è, segue XMP; se non c'è, non si crea.
"""
import json
import os
import shutil
import subprocess
import types
from pathlib import Path

import pytest
from PIL import Image

from utils.tag_hierarchy import (compose_keywords, is_offgallery_branch, is_user_branch,
                                 tags_from_xmp, user_words_from_file)

ROOT = Path(__file__).resolve().parent.parent
_EXIFTOOL = (str(ROOT / "exiftool.exe") if (ROOT / "exiftool.exe").exists()
             else shutil.which("exiftool"))
pytestmark = pytest.mark.skipif(_EXIFTOOL is None, reason="ExifTool non disponibile")

SPECIE = "AI|Taxonomy|Animalia|Chordata|Aves|Pelecaniformes|Ardeidae|Ardea|Ardea cinerea"
SPECIE_VECCHIA = SPECIE.replace("|Ardea cinerea", "|cinerea")
LUOGO = "GeOFF|Europe|Italy|Veneto|Verona"
RAMI_OG = [SPECIE, LUOGO, "AI|Tags|porta", "AI|Tags|muro"]
UTENTE = ["Luoghi|Italia|Verona", "Clienti|Rossi", "fiume"]


# ---------------------------------------------------------------------------
# Regole pure
# ---------------------------------------------------------------------------

def test_etichette_di_servizio_mai_tra_le_parole():
    subject, _hier = compose_keywords(UTENTE, RAMI_OG)
    assert not {"AI", "Tags", "Taxonomy", "GeOFF"} & set(subject)
    assert not any("|" in s for s in subject)
    assert subject[:6] == ["Luoghi", "Italia", "Verona", "Clienti", "Rossi", "fiume"]
    # l'ultima parola di ogni ramo c'è: è ciò che serve a Lightroom per tenere il ramo
    for ramo in UTENTE + RAMI_OG:
        assert ramo.split("|")[-1] in subject


def test_giro_completo_e_ripetibile():
    subject, hier = compose_keywords(UTENTE, RAMI_OG)
    tags = tags_from_xmp({"Subject": subject, "HierarchicalSubject": hier})
    assert sorted(tags) == sorted(UTENTE)
    for unisci in (True, False):
        assert compose_keywords(UTENTE, RAMI_OG, subject, hier, merge=unisci) == (subject, hier)


def test_dopo_un_salvataggio_di_lightroom():
    """Lightroom riscrive in dc:subject ogni livello, etichette di servizio comprese."""
    _s, hier = compose_keywords(UTENTE, RAMI_OG)
    subject = sorted({liv for h in hier for liv in h.split("|")})
    assert "GeOFF" in subject
    assert set(tags_from_xmp({"Subject": subject, "HierarchicalSubject": hier})) == set(UTENTE)
    # anche con i rami scritti dalla 1.0.64 (solo epiteto) e le parole IPTC
    hier = [SPECIE_VECCHIA if h == SPECIE else h for h in hier]
    subject = sorted({liv for h in hier for liv in h.split("|")})
    assert set(tags_from_xmp({"Subject": subject, "Keywords": subject,
                              "HierarchicalSubject": hier})) == set(UTENTE)


def test_parola_dell_utente_uguale_a_un_tag_ai():
    subject, hier = compose_keywords(["porta"], ["AI|Tags|Porta"])
    assert subject == ["porta"] and hier == ["porta", "AI|Tags|Porta"]
    assert tags_from_xmp({"Subject": subject, "HierarchicalSubject": hier}) == ["porta"]


def test_file_scritto_fino_alla_1_0_64():
    """Lì dc:subject conteneva solo parole dell'utente: "porta" era sua."""
    assert user_words_from_file(["fiume", "porta"], RAMI_OG) == ["fiume", "porta"]


def test_specie_nel_ramo_col_nome_intero():
    from embedding_generator import EmbeddingGenerator
    f = EmbeddingGenerator.build_hierarchical_taxonomy
    base = ["Animalia", "Chordata", "Aves", "Pelecaniformes", "Ardeidae", "Ardea"]
    assert f(base + ["cinerea"]) == SPECIE
    assert f(base + ["Ardea cinerea"]) == SPECIE
    assert f(base + [""]) == SPECIE.rsplit("|", 1)[0]
    # la vecchia forma già nel file si sostituisce, non si affianca
    subject, hier = compose_keywords([], [SPECIE_VECCHIA, SPECIE])
    assert hier == [SPECIE] and "cinerea" not in subject


def test_albero_dell_utente_che_comincia_per_ai():
    assert is_user_branch("AI|Robot") and not is_offgallery_branch("AI|Robot")
    assert is_offgallery_branch("AI|Tags") and is_offgallery_branch("GeOFF|Europe")
    tags = tags_from_xmp({"Subject": ["AI", "Robot"], "HierarchicalSubject": ["AI|Robot"]})
    assert tags == ["AI|Robot"]
    subject, hier = compose_keywords(tags, RAMI_OG, ["AI", "Robot"], ["AI|Robot"])
    assert "AI|Robot" in hier and {"AI", "Robot"} <= set(subject)


def test_rami_automatici_di_darktable():
    """darktable|exported: mai tag dell'utente, sempre conservati nel file."""
    file_s, file_h = ["darktable", "exported", "fiume"], ["darktable|exported", "fiume"]
    assert tags_from_xmp({"Subject": file_s, "HierarchicalSubject": file_h}) == ["fiume"]
    for unisci in (True, False):
        subject, hier = compose_keywords(["fiume"], RAMI_OG, file_s, file_h, merge=unisci)
        assert "darktable|exported" in hier and {"darktable", "exported"} <= set(subject)


def test_opzione_spenta():
    subject, hier = compose_keywords(UTENTE, RAMI_OG, flat_offgallery=False)
    assert subject == ["Luoghi", "Italia", "Verona", "Clienti", "Rossi", "fiume"]
    assert set(RAMI_OG) <= set(hier)
    # spegnerla dopo averla usata toglie dal file le parole di OffGallery
    pieno = compose_keywords(UTENTE, RAMI_OG)
    assert compose_keywords(UTENTE, RAMI_OG, *pieno, merge=True, flat_offgallery=False) == (subject, hier)


# ---------------------------------------------------------------------------
# File veri
# ---------------------------------------------------------------------------

@pytest.fixture
def manager(monkeypatch):
    monkeypatch.setenv("PATH", os.pathsep.join(
        [str(ROOT), str(Path(_EXIFTOOL).parent), os.environ.get("PATH", "")]))
    from xmp_manager_extended import XMPManagerExtended
    return XMPManagerExtended()


@pytest.fixture
def export_tab(manager):
    from gui.export_tab import ExportTab
    tab = ExportTab.__new__(ExportTab)
    tab._update_database_sync_state = lambda *a, **k: None
    return tab


def _exiftool(manager, *args, file):
    from utils.xmp_fields import run_exiftool
    r = run_exiftool(manager._exiftool_cmd, list(args), file)
    assert r.returncode == 0, r.stderr
    return r


def _leggi(manager, file):
    r = _exiftool(manager, "-j", "-G1", "-XMP:all", "-IPTC:all", "-Photoshop:IPTCDigest",
                  "-File:CurrentIPTCDigest", "-IFD0:ImageDescription", file=file)
    return json.loads(r.stdout.decode("utf-8"), parse_int=str, parse_float=str)[0]


def _jpg(cartella, nome="a.jpg"):
    cartella.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (16, 16)).save(cartella / nome)
    return cartella / nome


def _item(file, **dati):
    base = {"tags": json.dumps(UTENTE), "llm_tags": json.dumps(["porta", "muro"]),
            "bioclip_taxonomy": json.dumps(SPECIE_VECCHIA.split("|")[2:]),
            "geo_hierarchy": LUOGO, "title": "Airone", "description": "", "filename": file.name}
    return types.SimpleNamespace(image_data={**base, **dati})


def _opzioni(**avanzate):
    return {"path": {"original": True}, "format": {"sidecar_naming": "lightroom"},
            "advanced": avanzate}


def test_gallery_ed_export_scrivono_le_stesse_parole(manager, export_tab, tmp_path):
    a, b = _jpg(tmp_path, "a.jpg"), _jpg(tmp_path, "b.jpg")
    c = tmp_path / "c.NEF"
    c.write_bytes(b"RAW")
    assert manager.write_full_xmp_gallery(a, {"title": "Airone"}, UTENTE, ["porta", "muro"],
                                          bioclip_path=SPECIE, geo_hierarchy=LUOGO)
    assert export_tab._write_xmp_embedded(b, _item(b), _opzioni())
    assert export_tab._write_xmp_sidecar(c, _item(c), _opzioni())
    attesi = compose_keywords(UTENTE, RAMI_OG)
    for f in (a, b, tmp_path / "c.xmp"):
        d = _leggi(manager, f)
        assert (d["XMP-dc:Subject"], d["XMP-lr:HierarchicalSubject"]) == attesi, f.name
        assert not any(k.startswith("IPTC:") for k in d)       # mai creato
    assert c.read_bytes() == b"RAW"


def test_badge_in_sincronia_dopo_la_scrittura(manager, tmp_path):
    from xmp_manager_extended import XMPSyncState
    foto = _jpg(tmp_path)
    assert manager.write_full_xmp_gallery(foto, {"title": "Airone"}, UTENTE, ["porta"],
                                          bioclip_path=SPECIE, geo_hierarchy=LUOGO)
    stato, _i = manager.analyze_xmp_sync_state(foto, {"tags": json.dumps(UTENTE), "title": "Airone"})
    assert stato == XMPSyncState.PERFECT_SYNC


@pytest.mark.parametrize("cartella", ["Città", "Łódź 東京"])
def test_cartelle_testi_e_parole_qualsiasi(manager, export_tab, tmp_path, cartella):
    """Descrizioni a più righe (facevano fallire la Gallery), alfabeti non latini, numeri,
    e titolo già nel file da preservare anche se la cartella ha caratteri non latini."""
    testo = 'Prima riga\nSeconda "riga" $5 @casa \\n fine\\'
    tags = ["Luoghi|Polonia|Łódź", "東京", "2024", "1.10"]
    a, b = _jpg(tmp_path / cartella, "a.jpg"), _jpg(tmp_path / cartella, "b.jpg")
    assert manager.write_full_xmp_gallery(a, {"description": testo}, tags, [])
    _exiftool(manager, "-overwrite_original", "-XMP-dc:Title=Già mio", file=b)
    assert export_tab._write_xmp_embedded(
        b, _item(b, tags=json.dumps(tags), description=testo), _opzioni())
    for f in (a, b):
        d = _leggi(manager, f)
        assert d["XMP-dc:Description"] == testo
        assert d["XMP-dc:Subject"][:5] == ["Luoghi", "Polonia", "Łódź", "東京", "2024"]
        assert d["XMP-dc:Subject"][5] == "1.10"
    assert _leggi(manager, b)["XMP-dc:Title"] == "Già mio"


@pytest.fixture
def jpg_iptc(manager, tmp_path):
    """Come lo salva Lightroom: parole, titolo e descrizione anche in IPTC, con checksum."""
    foto = _jpg(tmp_path)
    lunga = "parola lunghissima " * 5
    args = ["-overwrite_original", "-IPTC:CodedCharacterSet=UTF8"]
    for v in ("fiume", "Forlì", "vecchia", lunga.strip()):
        args += [f"-XMP-dc:Subject={v}", f"-IPTC:Keywords={v[:64]}"]
    args += ["-IPTC:Keywords=solo iptc", "-IPTC:By-line=Autore È", "-IPTC:City=Verona",
             "-IPTC:ObjectName=Vecchio", "-XMP-dc:Title=Vecchio",
             "-IPTC:Caption-Abstract=Testo", "-XMP-dc:Description=Testo",
             "-IFD0:ImageDescription=Testo", "-Photoshop:IPTCDigest=new"]
    _exiftool(manager, *args, file=foto)
    return foto, lunga.strip()


def test_iptc_segue_xmp(manager, jpg_iptc):
    foto, lunga = jpg_iptc
    assert manager.write_full_xmp_gallery(
        foto, {"title": "Nuovo è", "description": "Riga 1\nRiga 2"}, ["fiume", "Forlì", lunga], ["porta"])
    d = _leggi(manager, foto)
    # "vecchia", tolta in OffGallery, sparisce ovunque; la parola solo IPTC resta
    assert d["IPTC:Keywords"] == ["fiume", "Forlì", lunga[:64], "porta", "solo iptc"]
    assert d["IPTC:ObjectName"] == "Nuovo è"
    assert d["IPTC:Caption-Abstract"].splitlines() == ["Riga 1", "Riga 2"]
    assert d["IFD0:ImageDescription"].splitlines() == ["Riga 1", "Riga 2"]
    assert (d["IPTC:By-line"], d["IPTC:City"]) == ("Autore È", "Verona")
    assert d["Photoshop:IPTCDigest"] == d["File:CurrentIPTCDigest"]


def test_iptc_nei_tiff(manager, export_tab, tmp_path):
    for nome, scrivi in (
            ("a.tif", lambda f: manager.write_full_xmp_gallery(f, {}, ["fiume"], ["porta"])),
            ("b.tif", lambda f: export_tab._write_xmp_embedded(
                f, _item(f, tags='["fiume"]', llm_tags='["porta"]', bioclip_taxonomy="",
                         geo_hierarchy=""), _opzioni(xmp_merge_keywords=False)))):
        foto = _jpg(tmp_path, nome)
        _exiftool(manager, "-overwrite_original", "-IPTC:Keywords=mare", "-XMP-dc:Subject=mare", file=foto)
        assert scrivi(foto)
        d = _leggi(manager, foto)
        assert d["IPTC:Keywords"] == ["fiume", "porta"]
        assert d["Photoshop:IPTCDigest"] == d["File:CurrentIPTCDigest"]


def test_iptc_non_utf8_convertito(manager, tmp_path):
    foto = _jpg(tmp_path)
    _exiftool(manager, "-overwrite_original", "-charset", "iptc=latin", "-IPTC:By-line=Autore È",
              "-IPTC:Keywords=Forlì", "-IPTC:Keywords=mare", "-XMP-dc:Subject=mare", file=foto)
    assert manager.write_full_xmp_gallery(foto, {}, ["東京"], [])
    d = _leggi(manager, foto)
    assert d["IPTC:CodedCharacterSet"] == "UTF8"
    assert d["IPTC:By-line"] == "Autore È"
    assert d["IPTC:Keywords"] == ["東京", "Forlì"]


def test_descrizione_della_fotocamera_intatta(manager, tmp_path):
    foto = _jpg(tmp_path)
    _exiftool(manager, "-overwrite_original", "-IFD0:ImageDescription=OLYMPUS", file=foto)
    assert manager.write_full_xmp_gallery(foto, {"description": "Airone"}, [], [])
    assert _leggi(manager, foto)["IFD0:ImageDescription"] == "OLYMPUS"


def test_parola_tolta_non_torna_da_iptc(manager, jpg_iptc):
    """Il giro che la riportava: tolta in OffGallery, rimasta in IPTC, reimportata."""
    from raw_processor import RAWProcessor, get_exiftool
    foto, _lunga = jpg_iptc
    assert manager.write_full_xmp_gallery(foto, {}, ["fiume"], ["porta"], geo_hierarchy=LUOGO)
    tags = json.loads(RAWProcessor({}).extract_raw_metadata(foto).get("tags") or "[]")
    get_exiftool().close()
    assert tags == ["fiume", "solo iptc"]


def test_file_illeggibile_non_si_scrive(manager, export_tab, tmp_path):
    foto = tmp_path / "rotta.xmp"
    foto.write_text("<x:xmpmeta", encoding="utf-8")
    raw = tmp_path / "rotta.NEF"
    raw.write_bytes(b"RAW")
    prima = foto.read_bytes()
    assert not manager.write_full_xmp_gallery(raw, {"title": "x"}, ["fiume"], [])
    assert not export_tab._write_xmp_sidecar(raw, _item(raw), _opzioni())
    assert foto.read_bytes() == prima
