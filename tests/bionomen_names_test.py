"""Nomi comuni BioNomen: elenco GBIF completo e recupero dei DB scaricati prima.

Rete simulata: nessuna chiamata a GBIF.
"""
import sqlite3
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "bionomen"))
import bionomen as b  # noqa: E402

SPECIE = {1: "Vulpes vulpes", 2: "Alcedo atthis", 3: "Species sine", 4: "Mus musculus"}


def _nomi(key):
    """Elenco in ordine alfabetico, con i nomi giusti oltre la cinquantesima riga."""
    if key == 3:
        return []
    righe = [{"vernacularName": "Cross Fox", "language": "eng", "source": "x"}]
    righe += [{"vernacularName": f"n{i}", "language": "deu", "source": f"d{i}"} for i in range(60)]
    righe += [{"vernacularName": "Red Fox", "language": "eng", "source": f"s{i}"} for i in range(3)]
    return righe + [{"vernacularName": "Volpe", "language": "ita", "source": "i"}]


@pytest.fixture
def rete(monkeypatch, tmp_path):
    """GBIF simulato; registra quali specie vengono chieste."""
    chieste = []

    class Risposta:
        def __init__(self, dati):
            self.dati = dati

        def raise_for_status(self):
            pass

        def json(self):
            return self.dati

    def get(url, **kw):
        key = int(url.split("/species/")[1].split("/")[0])
        chieste.append(key)
        limite = int(url.split("limit=")[1])
        return Risposta({"results": _nomi(key)[:limite]})

    import requests
    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(b, "get_db_path", lambda t, l: tmp_path / f"bionomen_{t}_{l}.db")
    monkeypatch.setattr(b, "get_taxon_countries", lambda t: [])
    monkeypatch.setattr(b, "_load_shard_cache", lambda t: [(99, t, len(SPECIE))])
    monkeypatch.setattr(b, "_gbif_get_json", lambda url: {
        "count": len(SPECIE), "endOfRecords": True,
        "results": [{"key": k, "canonicalName": n} for k, n in SPECIE.items()]})
    return chieste


def _db_vecchio(tmp_path, taxon, lang="en"):
    """DB completo come lo lasciava la versione precedente."""
    conn = b._init_taxon_db(taxon, lang)
    iso = b._LANG_MAP.get(lang, lang)
    conn.executemany("INSERT INTO vernacular_names VALUES (?,?,?,?,?)", [
        ("Vulpes vulpes", "Cross Fox", iso, "gbif_bulk", 1),
        ("Species sine", "Nome buono", iso, "gbif_bulk", 1),
        ("Mus musculus", "Dal web", iso, "wikidata", 3)])
    conn.executemany("INSERT INTO vernacular_keys VALUES (?,?)", [(k, iso) for k in SPECIE])
    conn.commit()
    conn.close()


def _leggi(tmp_path, taxon, lang="en"):
    conn = sqlite3.connect(tmp_path / f"bionomen_{taxon}_{lang}.db")
    try:
        return dict(conn.execute("SELECT scientific_name, vernacular_name FROM vernacular_names"))
    finally:
        conn.close()


@pytest.mark.parametrize("lang,atteso", [("en", "Red Fox"), ("it", "Volpe")])
def test_download_nuovo_legge_tutto_l_elenco(rete, tmp_path, lang, atteso):
    b.download_taxon_database("mammalia", lang)
    assert _leggi(tmp_path, "mammalia", lang)["Vulpes vulpes"] == atteso
    assert "Species sine" not in _leggi(tmp_path, "mammalia", lang)


def test_db_vecchio_corretto_una_volta_sola(rete, tmp_path):
    _db_vecchio(tmp_path, "mammalia")
    b.download_taxon_database("mammalia", "en")
    nomi = _leggi(tmp_path, "mammalia")
    assert nomi["Vulpes vulpes"] == "Red Fox"      # nome sbagliato sostituito
    assert nomi["Alcedo atthis"] == "Red Fox"      # prima mancava
    assert nomi["Species sine"] == "Nome buono"    # nessuna risposta: non si perde
    assert nomi["Mus musculus"] == "Dal web"       # trovato online: non si tocca
    rete.clear()
    b.download_taxon_database("mammalia", "en")
    assert rete == []                              # secondo giro: niente da rifare


def test_interruzione_non_perde_i_nomi_vecchi(rete, tmp_path):
    _db_vecchio(tmp_path, "aves")
    stop = threading.Event()
    stop.set()
    b.download_taxon_database("aves", "en", stop_event=stop)
    assert _leggi(tmp_path, "aves")["Vulpes vulpes"] == "Cross Fox"
    b.download_taxon_database("aves", "en")
    assert _leggi(tmp_path, "aves")["Vulpes vulpes"] == "Red Fox"


@pytest.mark.parametrize("taxon", ["insecta", "plantae"])
def test_taxa_enormi_mondiali_non_si_riscaricano(rete, tmp_path, taxon):
    _db_vecchio(tmp_path, taxon)
    b.download_taxon_database(taxon, "en")
    assert rete == []


def test_taxa_enormi_per_paese_si_correggono(rete, tmp_path, monkeypatch):
    _db_vecchio(tmp_path, "plantae")
    conn = sqlite3.connect(tmp_path / "bionomen_plantae_en.db")
    conn.execute("INSERT INTO metadata VALUES ('countries', 'IT')")
    conn.commit()
    conn.close()
    monkeypatch.setattr(b, "get_taxon_countries", lambda t: ["IT"])
    monkeypatch.setattr(b, "get_downloaded_countries", lambda t, l: ["IT"])
    monkeypatch.setattr(b, "_gbif_species_keys_by_country", lambda ck, cc, stop_event=None: [1, 3])
    monkeypatch.setattr(b, "_fetch_single_vernacular_by_key", lambda a: b._fetch_single_vernacular(
        (a[0], SPECIE[a[0]], a[1], a[2])))
    b.download_taxon_database("plantae", "en")
    nomi = _leggi(tmp_path, "plantae")
    assert nomi["Vulpes vulpes"] == "Red Fox" and nomi["Species sine"] == "Nome buono"
    rete.clear()
    b.download_taxon_database("plantae", "en")
    assert rete == []


def test_foto_rielaborata_non_tiene_il_nome_vecchio(tmp_path, monkeypatch):
    db = tmp_path / "foto.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE images (id INTEGER PRIMARY KEY, tags TEXT, llm_tags TEXT, "
                 "bioclip_taxonomy TEXT, vernacular_name TEXT)")
    tax = '["Animalia","Chordata","Mammalia","Carnivora","Canidae","Vulpes","vulpes"]'
    conn.executemany("INSERT INTO images VALUES (?,?,?,?,?)", [
        (1, '["Vulpes vulpes", "Cross Fox", "neve", "cross fox bianca"]',
         '["cross fox", "bosco"]', tax, "Cross Fox"),
        (2, '["Red Fox", "neve"]', '["bosco"]', tax, "Red Fox"),
        (3, '["neve"]', None, tax, None)])
    conn.commit()
    conn.close()
    monkeypatch.setattr(b, "lookup_vernacular_name", lambda *a, **k: "Red Fox")
    monkeypatch.setattr(b, "load_config", lambda: {})
    b.process_images(str(db), mode="all", language="en")
    conn = sqlite3.connect(db)
    r = conn.execute("SELECT tags, llm_tags, vernacular_name FROM images ORDER BY id").fetchall()
    conn.close()
    assert r[0] == ('["Vulpes vulpes", "Red Fox", "neve", "cross fox bianca"]', '["bosco"]', "Red Fox")
    assert r[1] == ('["Vulpes vulpes", "Red Fox", "neve"]', '["bosco"]', "Red Fox")
    assert r[2] == ('["Vulpes vulpes", "Red Fox", "neve"]', None, "Red Fox")
