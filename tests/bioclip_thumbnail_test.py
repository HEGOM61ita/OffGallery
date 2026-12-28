"""BioCLIP più veloce degli altri modelli non deve togliere loro la miniatura.

Il thread BioCLIP azzerava prep['thumbnail'] appena finito: i modelli ancora in
coda trovavano None e saltavano la foto senza avvisi, lasciandola senza embedding.
"""
import os
import queue
import threading
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt6")
from gui.processing_tab import PhotoBarrier, ProcessingWorker

FOTO = Path("prova.jpg")


def _esegui_bioclip(modelli):
    miniatura = object()
    cache = {str(FOTO): {"thumbnail": miniatura, "is_new": True,
                         "image_data": {"file_hash": "h"}, "ai_fields": {}}}
    coda, coda_llm = queue.Queue(), queue.Queue()
    barriera = PhotoBarrier(modelli, coda_llm, FOTO, cache)
    coda.put((FOTO, barriera))
    coda.put(None)
    emb = SimpleNamespace(geospecies_skipped_no_gps=0,
                          generate_bioclip_tags=lambda *a, **k: ([], ["Animalia"]))
    db = SimpleNamespace(update_image=lambda *a: True, conn=SimpleNamespace(commit=lambda: None))
    w = ProcessingWorker("config.yaml", None)
    w._thread_bioclip_worker(coda, cache, emb, db, {}, {"bioclip": 0, "model_timeouts": {}},
                             1, "new_only", {}, threading.Lock())
    w._shutdown_infer_pools()
    return cache[str(FOTO)], miniatura, barriera, coda_llm


def test_la_miniatura_resta_finche_un_modello_la_aspetta():
    prep, miniatura, barriera, coda_llm = _esegui_bioclip(["bioclip", "clip"])
    assert prep["thumbnail"] is miniatura and coda_llm.empty()
    barriera.done("clip")
    assert prep["thumbnail"] is None and coda_llm.get_nowait() == FOTO


def test_ultimo_modello_libera_la_miniatura():
    prep, _, _, coda_llm = _esegui_bioclip(["bioclip"])
    assert prep["thumbnail"] is None and not coda_llm.empty()
