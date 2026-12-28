"""Configurazione comune dei test: rende importabili i moduli dalla root del progetto.

I file di test si chiamano *_test.py perché .gitignore esclude test_*.py
(script sperimentali locali). Lancio: python -m pytest tests
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def _miniature_a_parte(tmp_path_factory, monkeypatch):
    """Le miniature delle foto di prova non vanno nella cache vera dell'utente."""
    from utils import thumb_cache
    cartella = tmp_path_factory.mktemp("thumbs")
    monkeypatch.setattr(thumb_cache, "get_thumb_cache_dir", lambda: cartella)
