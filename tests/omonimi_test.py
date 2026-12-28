"""Foto con lo stesso nome in cartelle diverse (issue #22).

Nessun modello reale: lettura RAW, database e LLM sono sostituiti da oggetti finti.
Si usa il vero ProcessingWorker._prep_image, che scrive la miniatura su disco
per i modelli lenti, e il vero LLMWorkerThread._gather_context.
"""
import sqlite3
import threading
import types

from PIL import Image

from gui.llm_worker import LLMWorkerThread
from gui.processing_tab import ProcessingWorker


def _colore(path):
    """'rossa' o 'blu' in base al pixel centrale."""
    r, _g, b = Image.open(path).convert("RGB").getpixel((32, 32))
    return "rossa" if r > b else "blu"


def _foto_omonime(tmp_path):
    """Due JPG diversi con lo stesso nome: A rossa (2004), B blu (2006)."""
    dir_a = tmp_path / "2004_08_05"
    dir_b = tmp_path / "2006_06_17"
    dir_a.mkdir()
    dir_b.mkdir()
    foto_a = dir_a / "IMG_0015.JPG"
    foto_b = dir_b / "IMG_0015.JPG"
    Image.new("RGB", (64, 64), (255, 0, 0)).save(foto_a)
    Image.new("RGB", (64, 64), (0, 0, 255)).save(foto_b)
    return foto_a, foto_b


class _FakeRaw:
    def is_raw_file(self, p):
        return False

    def extract_raw_metadata(self, p, local_path=None):
        return {}

    def get_max_target_size(self, profili):
        return 512


class _FakeDB:
    def __init__(self):
        self.n = 0

    def image_exists(self, file_hash):
        return False

    def adopt_changed_file(self, filepath, new_hash):
        return False

    def insert_image(self, data):
        self.n += 1
        return self.n


def _worker_finto():
    return types.SimpleNamespace(
        log_message=types.SimpleNamespace(emit=lambda *a, **k: None),
        _db_lock=threading.Lock(),
        _prepare_image_for_ai_corrected=(
            lambda p, rp, raw, target_size=0, profile_name=None:
            Image.open(p).convert("RGB").copy()),
    )


def _prep(worker, db, foto, temp_dir, consumatori):
    return ProcessingWorker._prep_image(
        worker, foto, _FakeRaw(), {}, db, 'new_only', {},
        {'tags': {'enabled': True}, 'description': {'enabled': True}},
        temp_dir=temp_dir, disk_consumers=consumatori)


def _leggi_e_rilascia(prep):
    """Come il thread LLM: apre la miniatura su disco, poi release()."""
    ref = prep['thumbnail_disk']
    colore = _colore(ref.path)
    ref.release()
    return colore


def test_ogni_foto_omonima_riceve_la_propria_miniatura(tmp_path):
    foto_a, foto_b = _foto_omonime(tmp_path)
    temp_dir = tmp_path / "tmp_ssd"
    temp_dir.mkdir()
    worker, db = _worker_finto(), _FakeDB()

    # Come in elaborazione: tutte le prep avvengono prima che l'LLM legga
    prep_a = _prep(worker, db, foto_a, temp_dir, consumatori=1)
    prep_b = _prep(worker, db, foto_b, temp_dir, consumatori=1)

    assert prep_a['thumbnail_disk'].path != prep_b['thumbnail_disk'].path
    # La prima a finire non deve cancellare la miniatura dell'altra
    assert _leggi_e_rilascia(prep_a) == "rossa"
    assert prep_b['thumbnail_disk'].path.exists()
    assert _leggi_e_rilascia(prep_b) == "blu"
    # Alla fine non resta nessun file temporaneo
    assert list(temp_dir.glob("llmthumb_*")) == []


def test_miniatura_condivisa_da_piu_modelli_lenti(tmp_path):
    """Con due consumatori (es. MUSIQ su CPU + LLM) il file sparisce solo dopo entrambi."""
    foto_a, foto_b = _foto_omonime(tmp_path)
    temp_dir = tmp_path / "tmp_ssd"
    temp_dir.mkdir()
    worker, db = _worker_finto(), _FakeDB()

    prep_a = _prep(worker, db, foto_a, temp_dir, consumatori=2)
    prep_b = _prep(worker, db, foto_b, temp_dir, consumatori=2)

    for prep in (prep_a, prep_b):      # primo modello lento (MUSIQ)
        _leggi_e_rilascia(prep)
    assert prep_a['thumbnail_disk'].path.exists()
    assert prep_b['thumbnail_disk'].path.exists()
    assert _leggi_e_rilascia(prep_a) == "rossa"   # secondo modello (LLM)
    assert _leggi_e_rilascia(prep_b) == "blu"
    assert list(temp_dir.glob("llmthumb_*")) == []


def _db_nomi_comuni(foto_a, foto_b):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE images (id INTEGER PRIMARY KEY, filename TEXT, "
                 "filepath TEXT, vernacular_name TEXT)")
    conn.execute("INSERT INTO images VALUES (1, 'IMG_0015.JPG', ?, 'Pettirosso')", (str(foto_a),))
    conn.execute("INSERT INTO images VALUES (2, 'IMG_0015.JPG', ?, 'Cinciallegra')", (str(foto_b),))
    return conn


def _worker_llm_finto():
    w = types.SimpleNamespace(bio_found=0, bio_not_found=0, gen_options={},
                              _preset_nome_cache=None)
    w._nome_preset_attivo = lambda: ''
    return w


def test_nome_comune_letto_per_id(tmp_path):
    foto_a, foto_b = _foto_omonime(tmp_path)
    conn = _db_nomi_comuni(foto_a, foto_b)
    item_b = types.SimpleNamespace(image_data={
        'id': 2, 'filename': 'IMG_0015.JPG', 'filepath': str(foto_b)})
    ctx = LLMWorkerThread._gather_context(_worker_llm_finto(), item_b, conn)
    assert ctx['vernacular_name'] == 'Cinciallegra'


def test_nome_comune_letto_per_percorso_senza_id(tmp_path):
    foto_a, foto_b = _foto_omonime(tmp_path)
    conn = _db_nomi_comuni(foto_a, foto_b)
    item_b = types.SimpleNamespace(image_data={
        'filename': 'IMG_0015.JPG', 'filepath': str(foto_b)})
    ctx = LLMWorkerThread._gather_context(_worker_llm_finto(), item_b, conn)
    assert ctx['vernacular_name'] == 'Cinciallegra'
