"""Stima della VRAM del modello LLM: mai sotto il consumo reale misurato con nvidia-smi."""
import pytest

import device_allocator as da

GB = 1024 ** 3
CFG = {'embedding': {'models': {'llm_vision': {
    'enabled': True, 'backend': 'ollama', 'endpoint': 'http://x',
    'model': 'qwen3-vl:8b-instruct-q4_K_M'}}}}
HW8 = {'backend': 'cuda', 'vram_total_gb': 8.0}


def _ollama(monkeypatch, ps, tags):
    import requests

    class R:
        status_code = 200

        def __init__(self, d):
            self.d = d

        def json(self):
            return {'models': self.d}
    monkeypatch.setattr(requests, 'get', lambda url, **k: R(ps if url.endswith('/api/ps') else tags))


# file GB, size_vram GB dichiarata da Ollama, consumo reale di picco
MISURE = [(5.72, 5.30, 6.82), (3.10, 2.94, 3.72), (6.15, 5.15, 6.13)]


@pytest.mark.parametrize('file_gb,api_gb,reale', MISURE)
def test_mai_sotto_il_reale(monkeypatch, file_gb, api_gb, reale):
    nome = CFG['embedding']['models']['llm_vision']['model']
    tags = [{'name': nome, 'size': file_gb * GB}]
    _ollama(monkeypatch, [], tags)
    spento = da.detect_llm_vram(CFG)
    _ollama(monkeypatch, [{'name': nome, 'size_vram': api_gb * GB}], tags)
    caricato = da.detect_llm_vram(CFG)
    assert (spento['source'], caricato['source']) == ('estimate', 'ollama_api')
    for v in (spento['vram_gb'], caricato['vram_gb']):
        assert reale - 0.05 <= v <= reale + 1.3


def test_modello_in_ram_non_occupa_vram(monkeypatch):
    nome = CFG['embedding']['models']['llm_vision']['model']
    _ollama(monkeypatch, [{'name': nome, 'size_vram': 0}], [{'name': nome, 'size': 5.7 * GB}])
    info = da.detect_llm_vram(CFG)
    assert info['vram_gb'] == 0 and info['source'] == 'ollama_api'


def test_stima_dal_nome():
    stima = da._estimate_llm_vram_from_name
    assert 6.7 <= stima('qwen3-vl:8b-instruct-q4_K_M') <= 7.2
    assert stima('qwen/qwen3-vl-8b') == stima('qwen3-vl:8b-instruct-q4_K_M')
    assert stima('qwen2.5:4b') < stima('qwen2.5:8b') < stima('qwen2.5:8b-q8_0')
    assert stima('x-2.5b') < stima('x-4b')
    assert stima('senza-numeri') == 3.0


def test_auto_ottimizza_non_supera_la_scheda():
    for llm in (6.8, 3.9, 0.0):
        scelta = da.auto_allocate(HW8, llm_vram_gb=llm)
        usata = llm + sum(da.MODEL_VRAM_ESTIMATES[m] for m, d in scelta.items() if d == 'gpu')
        assert usata <= 8.0
    assert set(da.auto_allocate(HW8, llm_vram_gb=6.8).values()) == {'cpu'}
