"""Configurazione comune dei test: rende importabili i moduli dalla root del progetto.

I file di test si chiamano *_test.py perché .gitignore esclude test_*.py
(script sperimentali locali). Lancio: python -m pytest tests
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
