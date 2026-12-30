"""
path_relink — Riassegna il percorso di foto già in archivio dopo uno spostamento.

Quando una cartella viene rinominata o spostata, o un disco cambia lettera, le foto
restano in archivio con il vecchio percorso e la Gallery mostra NO DISK, NO PATH o
NO FILE. L'utente indica dove si trova ora UNA di quelle foto: da lì si ricava la
corrispondenza fra vecchia e nuova posizione, valida per tutte le altre foto mancanti
della stessa cartella (o dello stesso disco).

Cambia solo la colonna `filepath`: tag, stelle, analisi e file su disco non vengono
toccati. Nessuna decisione automatica: `prepara()` si limita a guardare,
`applica()` scrive e va chiamata solo dopo la conferma dell'utente.
"""

import logging
import os
import sqlite3
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

from utils.paths import canonical_filepath

logger = logging.getLogger(__name__)

# Quante altre foto della stessa cartella provare se quella cliccata non si trova
_ALTRE_FOTO_DA_PROVARE = 20


@dataclass
class Riassegnazione:
    """Cosa succederebbe riassegnando: serve al riepilogo da mostrare all'utente."""
    vecchia: Path
    nuova: Path
    trovate: List[Tuple[int, str]] = field(default_factory=list)   # (id, nuovo percorso)
    # Stesso nome ma dimensione diversa: foto modificata dopo l'importazione,
    # oppure un'altra foto (IMG_0001.JPG esiste in tante cartelle)
    diverse: List[Tuple[int, str]] = field(default_factory=list)
    non_trovate: int = 0
    gia_in_archivio: int = 0    # il nuovo percorso ha già una sua scheda


def _chiave(testo) -> str:
    """Forma per i confronti: su Windows le maiuscole non contano, e passando da un
    Mac a un altro disco le lettere accentate possono cambiare codifica."""
    return unicodedata.normalize('NFC', os.path.normcase(str(testo)))


def _parti(percorso: Path) -> tuple:
    return tuple(_chiave(p) for p in percorso.parts)


def _ambito(foto: Path) -> Path:
    """La cartella più alta che manca: è il massimo che si può riassegnare insieme.

    Disco assente: il disco intero. Cartella assente: la prima che non esiste
    scendendo dal disco. Cartella presente (manca solo il file): quella cartella.
    """
    radice = Path(foto.anchor)
    if not radice.exists():
        return radice
    ambito = foto.parent
    if ambito.exists():
        return ambito
    while ambito.parent != ambito and not ambito.parent.exists():
        ambito = ambito.parent
    return ambito


def _corrispondenza(foto: Path, scelta: Path, ambito: Path) -> Optional[Tuple[Path, Path]]:
    """Ricava (vecchia cartella, nuova cartella) dalla posizione attuale di una foto.

    L'utente può indicare la cartella della foto, una più in alto o il disco: si
    cerca nella scelta la parte finale più lunga del vecchio percorso. Poi si risale
    finché i nomi coincidono, così I:\\Foto\\Islanda → J:\\Foto\\Islanda vale per
    tutto il disco, ma mai oltre `ambito`.
    """
    parti = foto.parts[1:] if foto.anchor else foto.parts
    for i in range(len(parti)):
        trovata = scelta.joinpath(*parti[i:])
        if trovata.is_file():
            break
    else:
        return None
    vecchia, nuova = foto.parent, trovata.parent
    while (_parti(vecchia) != _parti(ambito) and nuova.parent != nuova
           and _chiave(vecchia.name) == _chiave(nuova.name)):
        vecchia, nuova = vecchia.parent, nuova.parent
    return vecchia, nuova


def _elenco(cartella: Path) -> Optional[dict]:
    """{nome per confronto: voce} dei file della cartella; {} se la cartella non
    esiste, None se c'è ma non si riesce a leggerla."""
    try:
        with os.scandir(cartella) as voci:
            return {_chiave(v.name): v for v in voci if v.is_file()}
    except (FileNotFoundError, NotADirectoryError):
        return {}
    except OSError as e:
        logger.warning("Cartella non leggibile: %s (%s)", cartella, e)
        return None


def leggi_schede(conn: sqlite3.Connection) -> list:
    """(id, percorso, dimensione) di tutte le foto. Da chiamare nel thread principale."""
    return conn.execute(
        "SELECT id, filepath, file_size FROM images WHERE filepath IS NOT NULL").fetchall()


def prepara(schede: list, foto, scelta) -> Optional[Riassegnazione]:
    """Cerca nella nuova posizione le foto mancanti. Non scrive nulla.

    Args:
        schede: risultato di leggi_schede()
        foto: vecchio percorso della foto su cui l'utente ha cliccato
        scelta: cartella o disco indicato dall'utente

    Returns:
        Riassegnazione, oppure None se nella posizione scelta non c'è né la foto
        né un'altra della sua cartella
    """
    foto = Path(foto)
    # Stessa forma con cui l'elaborazione scrive i percorsi nel database
    scelta = Path(canonical_filepath(Path(scelta).resolve()))
    ambito = _ambito(foto)

    per_cartella = defaultdict(list)
    for id_, percorso, dimensione in schede:
        p = Path(percorso)
        per_cartella[p.parent].append((id_, p, dimensione))

    # Disco assente: mancano tutte, inutile interrogarlo cartella per cartella
    disco_assente = not Path(foto.anchor).exists()

    def mancanti(cartella):
        if disco_assente:
            return per_cartella[cartella]
        presenti = _elenco(cartella)
        if presenti is None:
            return []   # nel dubbio la foto si considera al suo posto
        return [r for r in per_cartella[cartella] if _chiave(r[1].name) not in presenti]

    # La foto cliccata può essere stata cancellata mentre le altre sono state
    # spostate: in quel caso si prova con le sue vicine.
    coppia = _corrispondenza(foto, scelta, ambito)
    if coppia is None:
        vicine = [c for c in per_cartella if _parti(c) == _parti(foto.parent)]
        prove = [r[1] for c in vicine for r in mancanti(c)][:_ALTRE_FOTO_DA_PROVARE]
        for altra in prove:
            coppia = _corrispondenza(altra, scelta, ambito)
            if coppia:
                break
    if coppia is None:
        return None

    vecchia, nuova = coppia
    esito = Riassegnazione(vecchia, nuova)
    parti_vecchia = _parti(vecchia)
    n = len(parti_vecchia)
    occupati = {_chiave(percorso) for _, percorso, _ in schede}

    for cartella in list(per_cartella):
        if _parti(cartella)[:n] != parti_vecchia:
            continue
        righe = mancanti(cartella)
        if not righe:
            continue
        destinazione = nuova.joinpath(*cartella.parts[n:])
        nuovi = _elenco(destinazione) or {}
        for id_, p, dimensione in righe:
            voce = nuovi.get(_chiave(p.name))
            if voce is None:
                esito.non_trovate += 1
                continue
            percorso = canonical_filepath(destinazione / voce.name)
            if _chiave(percorso) in occupati:
                esito.gia_in_archivio += 1
                continue
            occupati.add(_chiave(percorso))
            uguale = not dimensione or voce.stat().st_size == dimensione
            (esito.trovate if uguale else esito.diverse).append((id_, percorso))
    return esito


def applica(conn: sqlite3.Connection, coppie: List[Tuple[int, str]]) -> int:
    """Scrive i nuovi percorsi, tutti o nessuno. Restituisce quanti ne ha cambiati."""
    try:
        conn.executemany("UPDATE images SET filepath=? WHERE id=?",
                         [(percorso, id_) for id_, percorso in coppie])
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    logger.info("Percorsi riassegnati: %d", len(coppie))
    return len(coppie)
