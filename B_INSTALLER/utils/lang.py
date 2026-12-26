"""
Lingua dell'installer e di OffGallery Manager (italiano / inglese).

La lingua la sceglie l'utente nella prima schermata (nessun rilevamento
automatico). La scelta viene ricordata nelle preferenze del Manager, fuori
dalla cartella di installazione, e si può cambiare dalla dashboard.

Vocabolario: il testo italiano è la chiave; la traduzione inglese sta in
utils/lang_en.py. Uso:
    T("Avanti →")                                   # testo semplice
    T("Spazio libero: {0}").format(spazio)          # testo con valori
Se manca una traduzione si mostra il testo italiano (mai una chiave vuota).
"""

import json
import logging
import os

from utils.lang_en import EN

logger = logging.getLogger(__name__)

LANGUAGES = ("it", "en")
_FILENAME = "manager_language.json"
_lang = "it"


def set_language(code: str) -> None:
    """Imposta la lingua dell'interfaccia ('it' o 'en')."""
    global _lang
    _lang = code if code in LANGUAGES else "it"


def get_language() -> str:
    return _lang


def T(text: str) -> str:
    """Testo nella lingua scelta. Con l'italiano restituisce il testo così com'è."""
    if _lang == "en":
        tradotto = EN.get(text)
        if tradotto:
            return tradotto
        logger.debug("Traduzione mancante: %r", text)
    return text


def _prefs_file() -> str:
    from state.last_path import _prefs_dir
    return os.path.join(_prefs_dir(), _FILENAME)


def load_language_pref() -> str:
    """Lingua scelta in precedenza, o stringa vuota se l'utente non ha ancora scelto."""
    try:
        with open(_prefs_file(), encoding="utf-8") as f:
            code = json.load(f).get("language", "")
        return code if code in LANGUAGES else ""
    except (OSError, json.JSONDecodeError, AttributeError) as e:
        logger.debug("Nessuna lingua salvata: %s", e)
        return ""


def save_language_pref(code: str) -> None:
    """Ricorda la lingua scelta per i prossimi avvii del Manager."""
    try:
        path = _prefs_file()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"language": code}, f)
        os.replace(tmp, path)
    except OSError:
        logger.warning("Impossibile salvare la lingua scelta", exc_info=True)


def switch_language(root) -> None:
    """Passa all'altra lingua: la ricorda e riapre il Manager (i testi si leggono all'avvio)."""
    import subprocess
    import sys
    nuova = "en" if _lang == "it" else "it"
    save_language_pref(nuova)
    args = [sys.executable] + ([] if getattr(sys, "frozen", False) else [os.path.abspath(sys.argv[0])]) + sys.argv[1:]
    env = os.environ.copy()
    # Il nuovo processo deve estrarre il proprio bundle, non usare quello di questo processo
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    env.pop("_MEIPASS2", None)
    try:
        subprocess.Popen(args, env=env, close_fds=True)
    except OSError:
        logger.warning("Riavvio nella nuova lingua non riuscito", exc_info=True)
        return
    root.destroy()


def ask_language(root) -> str:
    """Prima schermata: l'utente sceglie la lingua (nessun rilevamento automatico)."""
    import tkinter as tk
    from tkinter import ttk
    scelta = tk.StringVar(value="")
    frame = tk.Frame(root, bg="#ffffff")
    frame.place(relwidth=1, relheight=1)
    box = tk.Frame(frame, bg="#ffffff")
    box.place(relx=0.5, rely=0.45, anchor="center")
    tk.Label(box, text="OffGallery", font=("TkDefaultFont", 22, "bold"),
             bg="#ffffff", fg="#1C4F63").pack(pady=(0, 6))
    tk.Label(box, text="Scegli la lingua  ·  Choose your language",
             font=("TkDefaultFont", 12), bg="#ffffff").pack(pady=(0, 22))
    riga = tk.Frame(box, bg="#ffffff")
    riga.pack()
    for code, label in (("it", "Italiano"), ("en", "English")):
        ttk.Button(riga, text=label, width=16,
                   command=lambda c=code: scelta.set(c)).pack(side="left", padx=12, ipady=8)
    try:
        root.wait_variable(scelta)
    except tk.TclError:
        # finestra chiusa senza scegliere: si esce come da qualsiasi altra schermata
        raise SystemExit(0)
    if not scelta.get():
        raise SystemExit(0)
    frame.destroy()
    set_language(scelta.get())
    save_language_pref(scelta.get())
    return scelta.get()
