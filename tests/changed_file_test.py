"""Un file cambiato dopo l'importazione resta una sola foto in archivio.

Scrivere i metadati dentro un JPEG ne cambia l'impronta: rielaborandolo finiva in
archivio una seconda volta. Database vero, vero ProcessingWorker._prep_image.
"""
import hashlib
import json
import os
import sqlite3

import numpy as np
import pytest
from PIL import Image

from db_manager_new import DatabaseManager
from gui.processing_tab import ProcessingWorker
from omonimi_test import _FakeRaw, _worker_finto
from utils.paths import canonical_filepath
from utils.scores import COMPOSITE_SQL, composite_score


@pytest.fixture
def db(tmp_path):
    d = DatabaseManager(str(tmp_path / "prova.sqlite"))
    yield d
    d.conn.close()


def _elabora(db, foto, modalita="reprocess_all"):
    return ProcessingWorker._prep_image(
        _worker_finto(), foto, _FakeRaw(), {}, db, modalita, {},
        {'tags': {'enabled': True}}, temp_dir=foto.parent, disk_consumers=1)


def _righe(db):
    return db.conn.execute(
        "SELECT id, file_hash, aesthetic_score, tags FROM images ORDER BY id").fetchall()


def test_jpeg_riscritto_non_si_raddoppia_e_conserva_i_dati(db, tmp_path):
    foto = tmp_path / "IMG_1.jpg"
    Image.new("RGB", (64, 64), (200, 0, 0)).save(foto)
    prima = _elabora(db, foto)
    assert prima['is_new']
    vecchio = _righe(db)[0][1]
    db.update_image(vecchio, {'aesthetic_score': 6.1, 'tags': json.dumps(["mio"]),
                              'clip_embedding': np.ones(4, dtype=np.float32)})

    foto.write_bytes(foto.read_bytes() + b"metadati")   # stessa foto, impronta diversa
    dopo = _elabora(db, foto)

    righe = _righe(db)
    assert len(righe) == 1
    assert righe[0][0] == prima['image_id'] == dopo['image_id']
    assert righe[0][1] == hashlib.md5(foto.read_bytes()).hexdigest() != vecchio
    assert righe[0][2] == 6.1 and json.loads(righe[0][3]) == ["mio"]
    # I modelli senza "Sovrascrivi" devono vedere che il dato c'è già
    assert not dopo['is_new'] and dopo['ai_fields']['clip_embedding']


def test_foto_omonime_restano_due(db, tmp_path):
    for i, cartella in enumerate(("a", "b")):
        (tmp_path / cartella).mkdir()
        foto = tmp_path / cartella / "IMG_1.jpg"
        Image.new("RGB", (64, 64), (i * 200, 0, 90)).save(foto)
        assert _elabora(db, foto)['is_new']
    assert len(_righe(db)) == 2


def test_maiuscole_distinte_solo_dove_il_sistema_le_distingue(db, tmp_path):
    percorso = canonical_filepath(tmp_path / "Foto.jpg")
    db.insert_image({'filename': "Foto.jpg", 'filepath': percorso, 'file_hash': "h1"})
    altro = canonical_filepath(tmp_path / "foto.jpg")
    assert db.adopt_changed_file(altro, "h2") is (os.name == "nt")
    assert db.adopt_changed_file(percorso, None) is False


def test_composito_stessa_scala_in_gallery_e_ricerca():
    # Bella ma poco nitida contro nitida ma banale: prima vinceva sempre la seconda
    assert composite_score(8, 50) > composite_score(4, 80)
    assert composite_score(10, 100) == pytest.approx(10)
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE images (aesthetic_score REAL, technical_score REAL)")
    casi = [(6.57, 77.29), (5.2, None), (None, 70), (None, None), (6, 70)]
    c.executemany("INSERT INTO images VALUES (?, ?)", casi)
    sql = [r[0] for r in c.execute(f"SELECT {COMPOSITE_SQL} FROM images ORDER BY rowid")]
    assert sql == pytest.approx([composite_score(a, b) for a, b in casi])
