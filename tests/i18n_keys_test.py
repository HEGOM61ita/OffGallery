"""Ogni chiave usata con t("...") nel codice esiste in italiano e in inglese,
con gli stessi segnaposto {nome}: una chiave mancante mostrerebbe la chiave
stessa nell'interfaccia, un segnaposto diverso solleverebbe KeyError.
"""
import ast
import json
import re
import string
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_FILES = sorted(list((ROOT / "gui").glob("*.py")) + list(ROOT.glob("*.py")))


def _chiavi_usate():
    usate = {}
    for f in _FILES:
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for n in ast.walk(tree):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "t"
                    and n.args and isinstance(n.args[0], ast.Constant)
                    and isinstance(n.args[0].value, str)):
                usate.setdefault(n.args[0].value, f"{f.name}:{n.lineno}")
    return usate


def _segnaposto(testo):
    return {campo for _, campo, _, _ in string.Formatter().parse(testo) if campo}


def _carica(lingua):
    return json.loads((ROOT / "i18n" / f"{lingua}.json").read_text(encoding="utf-8"))


def test_chiavi_presenti_in_entrambe_le_lingue():
    it, en = _carica("it"), _carica("en")
    mancanti = [(k, dove) for k, dove in _chiavi_usate().items()
                if k not in it or k not in en]
    assert mancanti == []


def test_stesse_chiavi_e_segnaposto_it_en():
    it, en = _carica("it"), _carica("en")
    assert set(it) == set(en)
    diversi = [k for k in it if isinstance(it[k], str)
               and _segnaposto(it[k]) != _segnaposto(en[k])]
    assert diversi == []


def test_segnaposto_passati_nelle_chiamate():
    """t("chiave", n=...) deve passare tutti i segnaposto del testo: altrimenti
    il testo resta con {n} visibile o, peggio, la formattazione fallisce."""
    it = _carica("it")
    mancanti = []
    for f in _FILES:
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for n in ast.walk(tree):
            if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "t"
                    and n.args and isinstance(n.args[0], ast.Constant)):
                continue
            if any(kw.arg is None for kw in n.keywords):     # **kwargs: non verificabile
                continue
            testo = it.get(n.args[0].value)
            if not isinstance(testo, str):
                continue
            passati = {kw.arg for kw in n.keywords}
            if _segnaposto(testo) - passati:
                mancanti.append(f"{f.name}:{n.lineno} {n.args[0].value} manca {_segnaposto(testo) - passati}")
    assert mancanti == []
