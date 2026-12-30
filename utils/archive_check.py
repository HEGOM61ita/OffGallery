"""
archive_check — Trova le foto in archivio che non sono più raggiungibili sul disco.

Distingue gli stessi tre casi dei cartelli della Gallery: NO DISK (disco assente),
NO PATH (cartella assente), NO FILE (cartella presente, foto assente).

Solo lettura: non modifica né l'archivio né i file. Cosa fare delle foto trovate
lo decide l'utente dalla Gallery.
"""

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional

from utils.path_relink import _chiave, _elenco

logger = logging.getLogger(__name__)


@dataclass
class EsitoVerifica:
    """Id delle foto non trovate, divisi per caso e in ordine di percorso."""
    totale: int = 0
    no_file: List[int] = field(default_factory=list)
    no_path: List[int] = field(default_factory=list)
    no_disk: List[int] = field(default_factory=list)
    # Cartella o disco presenti ma non leggibili (permessi, disco bloccato): non si
    # può dire che le foto manchino, quindi non finiscono fra quelle da mostrare
    non_verificabili: int = 0

    @property
    def mancanti(self) -> int:
        return len(self.no_file) + len(self.no_path) + len(self.no_disk)


def verifica(schede: list,
             annullata: Callable[[], bool] = lambda: False,
             avanzamento: Callable[[int], None] = lambda n: None) -> Optional[EsitoVerifica]:
    """Controlla dove sono le foto dell'archivio.

    Legge l'elenco di ogni cartella una volta sola invece di interrogare il disco
    foto per foto: su archivi grandi e dischi di rete la differenza è di minuti.

    Args:
        schede: risultato di path_relink.leggi_schede()
        annullata: controllata a ogni cartella; se True la verifica si interrompe
        avanzamento: riceve quante foto sono state controllate finora

    Returns:
        EsitoVerifica, oppure None se annullata
    """
    per_cartella = defaultdict(list)
    for id_, percorso, _ in schede:
        p = Path(percorso)
        per_cartella[p.parent].append((p, id_))

    esito = EsitoVerifica(totale=len(schede))
    dischi = {}     # disco → presente? (un disco di rete assente risponde lentamente)
    fatte = 0
    for cartella in sorted(per_cartella):
        if annullata():
            return None
        righe = sorted(per_cartella[cartella])
        try:
            disco = cartella.anchor
            if disco not in dischi:
                dischi[disco] = not disco or Path(disco).exists()
            if not dischi[disco]:
                esito.no_disk += [id_ for _, id_ in righe]
            else:
                presenti = _elenco(cartella)
                if presenti is None:
                    esito.non_verificabili += len(righe)
                else:
                    assenti = [r for r in righe if _chiave(r[0].name) not in presenti]
                    if assenti and not cartella.exists():
                        # Il disco può essere stato scollegato proprio adesso
                        dischi[disco] = not disco or Path(disco).exists()
                        caso = esito.no_path if dischi[disco] else esito.no_disk
                        caso += [id_ for _, id_ in assenti]
                    else:
                        # Controprova sul singolo file, prima di darlo per mancante
                        esito.no_file += [id_ for p, id_ in assenti if not p.exists()]
        except OSError as e:
            logger.warning("Verifica non possibile per %s: %s", cartella, e)
            esito.non_verificabili += len(righe)
        fatte += len(righe)
        avanzamento(fatte)

    logger.info("Verifica archivio: %d foto, NO FILE %d, NO PATH %d, NO DISK %d, non verificabili %d",
                esito.totale, len(esito.no_file), len(esito.no_path), len(esito.no_disk),
                esito.non_verificabili)
    return esito
