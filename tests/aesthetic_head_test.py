"""Punteggio estetico: pesi addestrati e verificati, mai valori casuali.

Fino alla v1.0.65 la testa del modello partiva da pesi casuali: la stessa foto
prendeva un voto diverso a ogni avvio.
"""
import io
import sys
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import aesthetic_head
from embedding_generator import EmbeddingGenerator

MODELLO = ROOT / 'Models' / 'aesthetic'


def _rete(monkeypatch, dati):
    """Sostituisce la rete: restituisce i dati indicati, o solleva se è un'eccezione."""
    chiamate = []

    def finta(url, timeout=None):
        chiamate.append(url)
        if isinstance(dati, Exception):
            raise dati
        return io.BytesIO(dati)

    monkeypatch.setattr(aesthetic_head.urllib.request, 'urlopen', finta)
    return chiamate


def _generatore(cartella_modelli=None):
    config = {'embedding': {'models': {'aesthetic': {'enabled': True, 'device': 'cpu'}}},
              'models_repository': {'models_dir': str(cartella_modelli or ROOT / 'Models')}}
    gen = EmbeddingGenerator.__new__(EmbeddingGenerator)
    gen.config = config
    gen._gpu_dead = False
    gen._model_devices = {'aesthetic': 'cpu'}
    gen._hw_backend = 'cpu'
    gen.aesthetic_model = gen.aesthetic_head = gen.aesthetic_processor = None
    gen.optimization_profiles = gen._load_optimization_profiles()
    return gen


def test_file_diverso_da_quello_atteso_viene_rifiutato(tmp_path, monkeypatch):
    _rete(monkeypatch, b'altro contenuto')
    with pytest.raises(ValueError):
        aesthetic_head.ensure_head_file(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_file_valido_si_scarica_una_volta_e_quello_rovinato_si_rifa(tmp_path, monkeypatch):
    dati = b'pesi di prova'
    monkeypatch.setattr(aesthetic_head, 'HEAD_SHA256', aesthetic_head.hashlib.sha256(dati).hexdigest())
    chiamate = _rete(monkeypatch, dati)
    f = aesthetic_head.ensure_head_file(tmp_path)
    aesthetic_head.ensure_head_file(tmp_path)
    assert f.read_bytes() == dati and len(chiamate) == 1
    f.write_bytes(b'rovinato')
    assert aesthetic_head.ensure_head_file(tmp_path).read_bytes() == dati and len(chiamate) == 2


@pytest.mark.skipif(not (MODELLO / 'model.safetensors').exists(), reason='modello CLIP non presente')
def test_senza_pesi_il_modello_resta_spento(monkeypatch):
    def manca(cartella):
        raise OSError('offline')
    monkeypatch.setattr(aesthetic_head, 'ensure_head_file', manca)
    gen = _generatore()
    gen._init_aesthetic()
    assert gen.aesthetic_enabled is False and gen.aesthetic_model is None


@pytest.mark.skipif(not (MODELLO / aesthetic_head.HEAD_FILENAME).exists(), reason='pesi non scaricati')
def test_stesso_voto_a_ogni_avvio():
    foto = [Image.effect_noise((900, 600), 60).convert('RGB'), Image.linear_gradient('L').resize((600, 900)).convert('RGB')]
    voti = []
    for _ in range(2):
        gen = _generatore()
        gen._init_aesthetic()
        assert gen.aesthetic_enabled
        voti.append(gen._generate_aesthetic_score_batch(foto))
        singoli = [gen._generate_aesthetic_score(f, 'pil') for f in foto]
        assert singoli == pytest.approx(voti[-1], abs=0.02)
    assert voti[0] == voti[1] and all(0 <= v <= 10 for v in voti[0])
