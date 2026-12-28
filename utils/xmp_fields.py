"""
xmp_fields.py — Lettura e scrittura con ExifTool dei campi condivisi con gli altri programmi.

Usato dalla sincronizzazione della Gallery (xmp_manager_extended.py) e dalla scheda
Export (gui/export_tab.py), così le due strade scrivono allo stesso modo.

IPTC: Lightroom, Bridge e Photo Mechanic nei JPEG/TIFF scrivono parole chiave, titolo e
descrizione anche nel vecchio blocco IPTC. Le linee guida MWG chiedono di aggiornarlo se
c'è già (e di non crearlo se manca), con il checksum: altrimenti una parola tolta resta
visibile negli altri programmi e torna alla prima importazione.
"""

import json
import logging
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, List

from utils.subprocess_utils import subprocess_creation_kwargs
from utils.tag_hierarchy import is_truncated_iptc

logger = logging.getLogger(__name__)

# Limiti in byte dei campi IPTC
_LIMITE_TITOLO, _LIMITE_DESCRIZIONE = 64, 2000
# Ricalcola il checksum del blocco IPTC
_DIGEST = '-Photoshop:IPTCDigest=new'


def list_replace_args(tag: str, values: Iterable[str]) -> List[str]:
    """Argomenti ExifTool che SOSTITUISCONO la lista `tag`.

    Il primo '-TAG=v' sostituisce, i successivi aggiungono; lista vuota → '-TAG=' la
    cancella. ('-TAG=' seguito da '-TAG+=v' invece NON svuota la lista.) I doppioni
    (maiuscole ignorate) si scrivono una volta sola.
    """
    visti, args = set(), []
    for v in values:
        if v and str(v).lower() not in visti:
            visti.add(str(v).lower())
            args.append(f'-{tag}={v}')
    return args or [f'-{tag}=']


def _righe_argfile(args: List[str]) -> List[str]:
    """Argomenti pronti per l'argfile, uno per riga.

    Con un testo a più righe, scritto così com'è, la seconda riga verrebbe letta come un
    altro argomento: in quel caso si passa tutto con le sequenze C (opzione -ec).
    (La forma #[CSTR] dell'argfile non va bene: altera i caratteri $ e @.)"""
    if not any('\n' in a or '\r' in a for a in args):
        return list(args)
    return ['-ec'] + [
        a.replace('\r\n', '\n').replace('\r', '\n').replace('\\', '\\\\').replace('\n', '\\n')
        for a in args]


def run_exiftool(exiftool_cmd: List[str], args: List[str], target: Path,
                 timeout: int = 30) -> subprocess.CompletedProcess:
    """Esegue ExifTool passando argomenti e file in un argfile UTF-8 temporaneo: nessuna
    perdita di caratteri (la riga di comando di Windows usa la codepage di sistema) e
    nessun limite di lunghezza."""
    tmp = None
    try:
        tmp = tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', suffix='.args',
                                          delete=False, newline='\n')
        for riga in _righe_argfile(args):
            tmp.write(riga + '\n')
        tmp.write(str(target) + '\n')
        tmp.close()
        return subprocess.run([*exiftool_cmd, '-charset', 'filename=utf8', '-@', tmp.name],
                              capture_output=True, timeout=timeout, **subprocess_creation_kwargs())
    finally:
        if tmp and os.path.exists(tmp.name):
            try:
                os.unlink(tmp.name)
            except OSError:
                logger.warning("File temporaneo non rimosso: %s", tmp.name, exc_info=True)


def write_fields(exiftool_cmd: List[str], args: List[str], target: Path,
                 timeout: int = 30) -> subprocess.CompletedProcess:
    """Scrittura di args in target. Nei TIFF/DNG il checksum IPTC va ricalcolato a file
    scritto: ExifTool lo calcola prima di allineare il blocco a 4 byte e resterebbe
    diverso da quello reale."""
    esito = run_exiftool(exiftool_cmd, args, target, timeout)
    if (esito.returncode == 0 and _DIGEST in args
            and Path(target).suffix.lower() in ('.tif', '.tiff', '.dng')):
        secondo = run_exiftool(exiftool_cmd, ['-overwrite_original', _DIGEST], target, timeout)
        if secondo.returncode != 0:
            logger.warning("Checksum IPTC non aggiornato: %s", Path(target).name)
    return esito


def read_shared_fields(exiftool_cmd: List[str], path: Path) -> Dict[str, Any]:
    """Campi condivisi già presenti nel file, con una sola lettura.

    Chiavi: subject, hier, iptc_keywords (liste), title, description, iptc_title,
    iptc_description, exif_description, color_label (testi), rating (int o None),
    has_iptc, iptc_utf8 (bool).
    Solleva RuntimeError se il file c'è ma non si riesce a leggerlo: scrivere senza
    sapere cosa contiene cancellerebbe il lavoro dell'utente.
    """
    vuoto = {'subject': [], 'hier': [], 'iptc_keywords': [], 'title': '', 'description': '',
             'iptc_title': '', 'iptc_description': '', 'exif_description': '',
             'color_label': '', 'rating': None, 'has_iptc': False, 'iptc_utf8': False}
    if not Path(path).exists():
        return vuoto
    res = run_exiftool(exiftool_cmd, [
        '-j', '-G1', '-XMP-dc:Subject', '-XMP-lr:HierarchicalSubject', '-XMP-dc:Title',
        '-XMP-dc:Description', '-XMP-xmp:Rating', '-XMP-xmp:Label',
        '-IPTC:all', '-IFD0:ImageDescription'], path, timeout=30)
    try:
        # parse_int/parse_float: una parola chiave "1.10" deve restare "1.10"
        dati = json.loads(res.stdout.decode('utf-8'), parse_int=str, parse_float=str)[0]
    except (ValueError, IndexError) as e:
        raise RuntimeError(f"Metadati non leggibili: {Path(path).name}: "
                           f"{res.stderr.decode('utf-8', 'replace').strip()}") from e

    def lista(chiave):
        v = dati.get(chiave)
        v = v if isinstance(v, list) else [v]
        return [str(x).strip() for x in v if x is not None and str(x).strip()]

    def testo(chiave):
        v = dati.get(chiave)
        return '' if v is None else str(v)

    try:
        rating = int(float(testo('XMP-xmp:Rating')))
    except ValueError:
        rating = None
    return {
        'subject': lista('XMP-dc:Subject'),
        'hier': lista('XMP-lr:HierarchicalSubject'),
        'iptc_keywords': lista('IPTC:Keywords'),
        'title': testo('XMP-dc:Title'),
        'description': testo('XMP-dc:Description'),
        'iptc_title': testo('IPTC:ObjectName'),
        'iptc_description': testo('IPTC:Caption-Abstract'),
        'exif_description': testo('IFD0:ImageDescription'),
        'color_label': testo('XMP-xmp:Label').strip(),
        'rating': rating,
        'has_iptc': any(k.startswith('IPTC:') for k in dati),
        'iptc_utf8': testo('IPTC:CodedCharacterSet').upper() == 'UTF8',
    }


def _stesso_testo(legacy: str, xmp: str, limite: int) -> bool:
    """True se il campo vecchio è la copia (eventualmente tagliata) di quello XMP."""
    a, b = legacy.strip(), xmp.strip()
    if a == b:
        return True
    return len(a.encode('utf-8')) >= limite - 3 and b.startswith(a.rstrip('\ufffd? '))


def legacy_sync_args(old: Dict[str, Any], subject: List[str], title: str = None,
                     description: str = None) -> List[str]:
    """Argomenti ExifTool che allineano IPTC ed EXIF a ciò che si scrive in XMP.

    title/description: testo nuovo, '' se XMP viene svuotato, None se non si tocca.
    - IPTC solo se nel file c'è già;
    - una parola solo IPTC (mai stata in XMP) è di un altro programma e resta;
    - un campo svuotato si toglie anche qui solo se era la copia di quello XMP;
    - EXIF ImageDescription segue la descrizione solo se ne era la copia: le fotocamere
      ci scrivono testi propri.
    """
    args = []
    if old['has_iptc']:
        vecchie = {w.lower() for w in old['subject']}
        solo_iptc = [k for k in old['iptc_keywords']
                     if k.lower() not in vecchie and not is_truncated_iptc(k, old['subject'])]
        if not old['iptc_utf8']:
            # Blocco non UTF-8: si riscrive tutto in UTF-8, come chiede MWG
            args += ['-tagsFromFile', '@', '-IPTC:all', '--IPTC:Keywords',
                     '-IPTC:CodedCharacterSet=UTF8']
        args += list_replace_args('IPTC:Keywords', list(subject) + solo_iptc)
        for campo, nuovo, iptc, xmp, limite in (
                ('ObjectName', title, old['iptc_title'], old['title'], _LIMITE_TITOLO),
                ('Caption-Abstract', description, old['iptc_description'],
                 old['description'], _LIMITE_DESCRIZIONE)):
            if nuovo:
                args.append(f'-IPTC:{campo}={nuovo}')
            elif nuovo == '' and iptc and _stesso_testo(iptc, xmp, limite):
                args.append(f'-IPTC:{campo}=')
        args.append(_DIGEST)
    exif = old['exif_description']
    if description is not None and exif and old['description'] and exif.strip() == old['description'].strip():
        args.append(f'-IFD0:ImageDescription={description}')
    return args
