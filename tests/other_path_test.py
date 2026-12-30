"""Foto già in archivio trovate in un'altra cartella (rinominata, spostata o copiata).

In tutte le modalità si saltano senza toccare la scheda: "Solo nuove" le rianalizzava
da capo a ogni avvio, le altre due spostavano la scheda sulla copia senza dirlo. Vero ProcessingWorker.run() con database vero; finti solo i modelli.
"""
import os
import shutil
import sqlite3
from collections import Counter
from unittest.mock import MagicMock

import numpy as np
import pytest
import yaml
from PIL import Image
from PyQt6.QtCore import Qt

from gui.processing_tab import ProcessingTab, ProcessingWorker

_MODALITA = ('new_only', 'new_plus_errors', 'reprocess_all')
_MODELLI = ('clip', 'dinov2', 'bioclip', 'aesthetic', 'technical')


class _Modelli:
    """Conta le chiamate a ciascun modello."""
    config = {'embedding': {'models': {}}}
    geospecies_skipped_no_gps = 0
    _gpu_dead = False

    def __init__(self):
        self.chiamate = Counter()

    def test_models(self):
        return {k: True for k in ('clip', 'dinov2', 'bioclip', 'aesthetic', 'musiq')}

    def _device_for(self, _k):
        return 'cpu'

    def _conta(self, nome, valore):
        self.chiamate[nome] += 1
        return valore

    def _generate_clip_embedding_batch(self, _t):
        return self._conta('clip', [np.ones(1152, dtype=np.float32)])

    def _generate_dinov2_embedding_batch(self, _t):
        return self._conta('dinov2', [np.ones(768, dtype=np.float32)])

    def _generate_aesthetic_score_batch(self, _t):
        return self._conta('aesthetic', [5.0])

    def _generate_musiq_score_batch(self, _t):
        return self._conta('technical', [50.0])

    def generate_bioclip_tags(self, _t, **_k):
        return self._conta('bioclip', ([], ['Animalia', '', '', '', '', '', '']))

    def _cleanup_llm_image_cache(self, *_a, **_k):
        pass

    def generate_llm_combined(self, _t, modi, **_k):
        return self._conta('llm', {'tags': ['prato'], 'description': None, 'title': None})


@pytest.fixture
def archivio(tmp_path):
    """Restituisce (cartella foto, elabora(cartella), righe())."""
    db = tmp_path / "prova.sqlite"
    cfg = tmp_path / "config.yaml"
    cfg.write_text(yaml.safe_dump({
        'paths': {'database': str(db), 'temp_cache_dir': str(tmp_path / "tmp")},
        'image_processing': {'supported_formats': ['.jpg']},
        'embedding': {'enabled': True, 'models': {'llm_vision': {'auto_import': {
            'tags': {'enabled': True, 'overwrite': True}}}}},
    }), encoding='utf-8')
    foto = tmp_path / "Foto"
    foto.mkdir()
    for i in range(3):
        Image.effect_noise((80, 60), 40 + i).convert("RGB").save(foto / f"{i}.jpg")

    def elabora(cartella, modalita='new_only'):
        modelli, log, barre, fine, plugin = _Modelli(), [], {}, [], []
        w = ProcessingWorker(str(cfg), str(cartella), modelli, {
            'processing_mode': modalita,
            # "Sovrascrivi" acceso: nemmeno così si toccano
            'embedding_model_flags': {m: {'active': True, 'overwrite': True} for m in _MODELLI},
        }, include_subdirs=True, pre_llm_plugins=[{'id': 'finto'}])
        w._run_pre_llm_plugins_sync = lambda _p, _db, ids: plugin.append(ids)
        # Diretto: i thread dei modelli emettono i segnali, e qui non gira un ciclo eventi
        diretto = Qt.ConnectionType.DirectConnection
        w.log_message.connect(lambda testo, livello: log.append((livello, testo)), diretto)
        w.model_progress.connect(lambda m, fatte, tot: barre.update({m: (fatte, tot)}), diretto)
        w.finished.connect(fine.append, diretto)
        w.run()
        assert [x for x in log if x[0] == 'error'] == []
        avvisi = [x for lv, x in log if lv == 'warning' and ('Riassegna' in x or 'other_path' in x)]
        fine[0]['plugin'] = plugin
        return modelli.chiamate, barre, avvisi, fine[0]

    def righe():
        c = sqlite3.connect(db)
        try:
            return c.execute("SELECT * FROM images ORDER BY id").fetchall()
        finally:
            c.close()

    return foto, elabora, righe


@pytest.mark.parametrize("modalita", _MODALITA)
@pytest.mark.parametrize("originale_presente", [False, True], ids=["rinominata", "copiata"])
def test_saltate_senza_toccare_la_scheda(archivio, originale_presente, modalita):
    foto, elabora, righe = archivio
    chiamate, _, avvisi, stats = elabora(foto)
    assert set(chiamate.values()) == {3} and len(chiamate) == 6
    assert avvisi == [] and stats['processed'] == 3
    assert [len(ids) for ids in stats['plugin']] == [3]
    prima = righe()

    nuova = foto.parent / "Foto nuova"
    (shutil.copytree if originale_presente else shutil.move)(foto, nuova)
    chiamate, barre, avvisi, stats = elabora(nuova, modalita)

    assert not chiamate
    assert righe() == prima
    assert len(avvisi) == 1
    assert (stats['altro_percorso'], stats['processed'], stats['errors']) == (3, 0, 0)
    # Senza ID i plugin lavorerebbero su tutto l'archivio
    assert stats['plugin'] == []
    # Le barre arrivano in fondo anche se i modelli non hanno lavorato
    assert set(barre) == {'exiftool', 'llm', *_MODELLI}
    assert set(barre.values()) == {(3, 3)}


def test_le_foto_davvero_nuove_si_elaborano(archivio):
    foto, elabora, righe = archivio
    elabora(foto)
    nuova = foto.parent / "Foto nuova"
    foto.rename(nuova)
    Image.effect_noise((80, 60), 90).convert("RGB").save(nuova / "nuova.jpg")
    chiamate, _, avvisi, stats = elabora(nuova)
    assert set(chiamate.values()) == {1} and len(chiamate) == 6
    assert len(righe()) == 4 and len(avvisi) == 1
    assert (stats['altro_percorso'], stats['processed']) == (3, 1)


def test_originali_e_copia_insieme_il_percorso_non_salta(archivio):
    foto, elabora, righe = archivio
    elabora(foto)
    percorsi = [r[2] for r in righe()]
    shutil.copytree(foto, foto.parent / "Copia")
    for _ in range(2):
        chiamate, _, avvisi, stats = elabora(foto.parent, 'reprocess_all')
        assert [r[2] for r in righe()] == percorsi
        # Gli originali si rielaborano (Sovrascrivi acceso), la copia no
        assert set(chiamate.values()) == {3}
        assert (stats['altro_percorso'], stats['processed']) == (3, 3) and len(avvisi) == 1


def test_stesso_posto_scritto_in_modo_diverso(archivio, monkeypatch):
    foto, elabora, righe = archivio
    elabora(foto)
    monkeypatch.chdir(foto.parent)
    diversi = ["Foto"] + (["FOTO"] if os.name == 'nt' else [])
    for cartella in diversi:
        chiamate, _, avvisi, stats = elabora(cartella, 'reprocess_all')
        assert set(chiamate.values()) == {3} and avvisi == []
        assert (stats['altro_percorso'], stats['processed'], len(righe())) == (0, 3, 3)


@pytest.mark.parametrize("stats, lanciati", [
    ({'processed_ids': [], 'altro_percorso': 3}, False),
    ({'processed_ids': [7], 'altro_percorso': 3}, True),
    ({'processed_ids': []}, True),      # come prima
])
def test_plugin_dopo_l_elaborazione(stats, lanciati):
    scheda = MagicMock()
    ProcessingTab.processing_finished(scheda, stats)
    assert scheda._launch_post_import_plugins.called is lanciati
