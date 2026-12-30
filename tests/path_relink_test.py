"""Riassegnazione del percorso di foto spostate: file e database veri in tmp_path."""
import shutil
from pathlib import Path

import pytest

from db_manager_new import DatabaseManager
from utils import path_relink
from utils.path_relink import applica, leggi_schede, prepara
from utils.paths import canonical_filepath


@pytest.fixture
def db(tmp_path):
    d = DatabaseManager(str(tmp_path / "prova.sqlite"))
    yield d
    d.conn.close()


def _foto(db, cartella, nomi, contenuto=b"foto"):
    cartella.mkdir(parents=True, exist_ok=True)
    for nome in nomi:
        f = cartella / nome
        f.write_bytes(contenuto + str(f).encode())
        db.insert_image({'filename': nome, 'filepath': canonical_filepath(f),
                         'file_hash': str(f), 'file_size': f.stat().st_size,
                         'title': f"titolo {nome}"})


def _percorsi(db):
    return [Path(p) for (p,) in db.conn.execute("SELECT filepath FROM images ORDER BY id")]


def _esiste(db):
    return [p.exists() for p in _percorsi(db)]


def test_cartella_rinominata_con_sottocartelle(db, tmp_path):
    base = tmp_path / "Foto"
    _foto(db, base / "Islanda", ["a.jpg", "b.jpg"])
    _foto(db, base / "Islanda" / "RAW", ["a.nef"])
    _foto(db, base / "Norvegia", ["a.jpg"])
    foto = _percorsi(db)[2]     # quella nella sottocartella
    (base / "Islanda").rename(base / "Islanda 2024")
    (base / "Norvegia").rename(base / "Norvegia 2023")

    esito = prepara(leggi_schede(db.conn), foto, base / "Islanda 2024")
    assert (len(esito.trovate), len(esito.diverse), esito.non_trovate) == (3, 0, 0)
    assert _esiste(db) == [False] * 4       # prepara() non scrive
    assert applica(db.conn, esito.trovate) == 3
    assert _esiste(db) == [True, True, True, False]     # Norvegia resta com'era
    assert db.conn.execute("SELECT title FROM images WHERE id=1").fetchone()[0] == "titolo a.jpg"


@pytest.mark.parametrize("scelta", ["", "Foto", "Foto/2024/Islanda"])
def test_disco_cambiato_a_qualsiasi_livello(db, tmp_path, scelta):
    """Indicare il disco nuovo o una sua cartella dà lo stesso risultato: tutto il disco."""
    disco = tmp_path / "nuovo"
    _foto(db, disco / "Foto" / "2024" / "Islanda", ["a.jpg"])
    _foto(db, disco / "Altro", ["b.jpg"])
    # Le schede puntano a un disco che non esiste
    vecchio = Path("Q:/") if Path(tmp_path).drive else Path("/")
    for id_, p, _ in leggi_schede(db.conn):
        rel = Path(p).relative_to(canonical_filepath(disco))
        db.conn.execute("UPDATE images SET filepath=? WHERE id=?", (str(vecchio / rel), id_))
    if not Path(tmp_path).drive:
        pytest.skip("i dischi con lettera esistono solo su Windows")
    if vecchio.exists():
        pytest.skip("Q: esiste davvero")

    esito = prepara(leggi_schede(db.conn), _percorsi(db)[0], disco / scelta)
    assert esito.vecchia == vecchio
    applica(db.conn, esito.trovate)
    assert _esiste(db) == [True, True]


def test_solo_alcune_foto_spostate(db, tmp_path):
    _foto(db, tmp_path / "A", ["1.jpg", "2.jpg", "3.jpg"])
    (tmp_path / "B").mkdir()
    for n in ("1.jpg", "2.jpg"):
        shutil.move(tmp_path / "A" / n, tmp_path / "B" / n)
    # Una copia della terza è anche in B: l'originale è al suo posto, non si tocca
    shutil.copy2(tmp_path / "A" / "3.jpg", tmp_path / "B" / "3.jpg")
    esito = prepara(leggi_schede(db.conn), _percorsi(db)[0], tmp_path / "B")
    applica(db.conn, esito.trovate)
    assert [p.parent.name for p in _percorsi(db)] == ["B", "B", "A"]


def test_cartella_sbagliata(db, tmp_path):
    _foto(db, tmp_path / "A", ["1.jpg"])
    foto = _percorsi(db)[0]
    (tmp_path / "A").rename(tmp_path / "A2")
    (tmp_path / "vuota").mkdir()
    assert prepara(leggi_schede(db.conn), foto, tmp_path / "vuota") is None
    # Stesso nome, altra foto: non finisce fra le trovate
    (tmp_path / "altra").mkdir()
    (tmp_path / "altra" / "1.jpg").write_bytes(b"x")
    esito = prepara(leggi_schede(db.conn), foto, tmp_path / "altra")
    assert not esito.trovate and len(esito.diverse) == 1


def test_foto_cliccata_cancellata_si_usano_le_vicine(db, tmp_path):
    _foto(db, tmp_path / "A", ["1.jpg", "2.jpg"])
    foto = _percorsi(db)[0]
    foto.unlink()
    (tmp_path / "A").rename(tmp_path / "A2")
    esito = prepara(leggi_schede(db.conn), foto, tmp_path / "A2")
    assert len(esito.trovate) == 1 and esito.non_trovate == 1


def test_nuovo_percorso_gia_in_archivio(db, tmp_path):
    _foto(db, tmp_path / "A", ["1.jpg", "2.jpg"])
    foto = _percorsi(db)[0]
    (tmp_path / "A").rename(tmp_path / "A2")
    db.insert_image({'filename': "1.jpg", 'file_hash': "altro",
                     'filepath': canonical_filepath(tmp_path / "A2" / "1.jpg")})
    esito = prepara(leggi_schede(db.conn), foto, tmp_path / "A2")
    assert len(esito.trovate) == 1 and esito.gia_in_archivio == 1


def test_cartella_illeggibile_non_vale_come_mancante(db, tmp_path, monkeypatch):
    _foto(db, tmp_path / "A", ["1.jpg", "2.jpg"])
    shutil.copytree(tmp_path / "A", tmp_path / "B")
    foto = _percorsi(db)[0]
    foto.unlink()
    vero = path_relink.os.scandir

    def _scandir(c):
        if Path(c) == foto.parent:
            raise PermissionError(c)
        return vero(c)
    monkeypatch.setattr(path_relink.os, "scandir", _scandir)
    assert not prepara(leggi_schede(db.conn), foto, tmp_path / "B").trovate


def test_scrittura_tutto_o_niente(db, tmp_path):
    _foto(db, tmp_path / "A", ["1.jpg", "2.jpg"])
    prima = _percorsi(db)
    with pytest.raises(Exception):
        applica(db.conn, [(1, "c:/x/1.jpg"), (2, None)])    # filepath è NOT NULL
    assert _percorsi(db) == prima
