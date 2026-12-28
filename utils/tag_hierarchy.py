"""
tag_hierarchy.py — Rami di parole chiave (keyword gerarchiche) in OffGallery.

Convenzione unica, la stessa di Lightroom e di lr:hierarchicalSubject, già usata
da OffGallery per i suoi rami:
  - tassonomia:  AI|Taxonomy|Animalia|Aves|…   (campo bioclip_taxonomy)
  - luoghi:      GeOFF|Europe|Italy|…          (campo geo_hierarchy)
  - tag AI:      AI|Tags|uccello               (solo nel file XMP)
  - rami utente: Luoghi|Italia|Verona          (nella lista 'tags', come testo)

Regole per i rami dell'utente:
  - nell'archivio il ramo si salva intero ("Luoghi|Italia|Verona");
  - le parole semplici uguali a un livello di un ramo presente ("Luoghi",
    "Italia", "Verona") fanno parte del ramo e non si tengono come tag a sé:
    Lightroom le scrive in dc:subject per ogni livello, e altrimenti ogni
    parola comparirebbe due volte. Nel file vengono comunque riscritte
    (flat_keywords), quindi ricerca e programmi senza alberi le trovano;
  - i rami di OffGallery (AI|Taxonomy|…, AI|Tags|…, GeOFF|…) non sono mai tag
    dell'utente. Un ramo dell'utente che comincia per "AI" (es. AI|Robot) resta suo.

Come si scrive nel file (compose_keywords), secondo l'uso comune e le linee guida MWG:
  - lr:hierarchicalSubject: tutto. Rami interi e, come fa Lightroom, anche le parole
    semplici dell'utente: darktable e digiKam, se il campo c'è, leggono solo quello;
  - dc:subject: ogni livello di ogni ramo come parola a sé (MWG: "path elements MUST be
    flattened"). Senza, "Leggi metadati da file" di Lightroom scarta il ramo e lo toglie
    anche dal catalogo. Le etichette di servizio (AI, Taxonomy, Tags, GeOFF) servono solo
    a raggruppare e stanno solo nell'albero, come le "categorie" di darktable.
In lettura vale il percorso inverso: una parola di dc:subject che è solo un livello di
un ramo di OffGallery non è un tag dell'utente; se lo è, nel campo degli alberi c'è
anche come voce a sé.
"""

import ast
import json
from typing import Any, Dict, Iterable, List

SEP = '|'

# Prefissi dei rami gestiti da OffGallery nei campi dedicati: mai tag dell'utente
OFFGALLERY_PREFIXES = ('AI|Taxonomy|', 'AI|Tags|', 'GeOFF|')

# Rami automatici di altri programmi (darktable|exported, darktable|format|nef): non sono
# tag dell'utente, ma nel file si conservano sempre
APP_PREFIXES = ('darktable|',)

# Campi XMP con parole chiave (nome dopo l'eventuale gruppo ExifTool, es. "XMP-dc:Subject")
_FLAT_FIELDS = ('Subject', 'Keywords')
_HIER_FIELD = 'HierarchicalSubject'


def split_branch(tag: str) -> List[str]:
    """Livelli non vuoti di un ramo: "Luoghi| Italia |Verona" → ["Luoghi", "Italia", "Verona"]."""
    if not isinstance(tag, str):
        return []
    return [p.strip() for p in tag.split(SEP) if p.strip()]


def is_branch(tag: Any) -> bool:
    """True se il tag è un ramo con almeno due livelli."""
    return isinstance(tag, str) and len(split_branch(tag)) > 1


def is_offgallery_branch(tag: Any) -> bool:
    """True per i rami di OffGallery (AI|Taxonomy|…, AI|Tags|…, GeOFF|…)."""
    return isinstance(tag, str) and (tag.strip() + SEP).startswith(OFFGALLERY_PREFIXES)


def is_app_branch(tag: Any) -> bool:
    """True per i rami automatici di altri programmi (darktable|…)."""
    return isinstance(tag, str) and tag.strip().startswith(APP_PREFIXES)


def is_user_branch(tag: Any) -> bool:
    """True per un ramo dell'utente: ramo vero, non di OffGallery né automatico."""
    return is_branch(tag) and not is_offgallery_branch(tag) and not is_app_branch(tag)


def normalize_branch(tag: str) -> str:
    """Ramo ricomposto senza spazi ai bordi dei livelli né livelli vuoti."""
    return SEP.join(split_branch(tag))


def format_branch(tag: str, sep: str = ' > ') -> str:
    """Ramo per lo schermo, come i rami BIOCLIP e GEO del tooltip: "Luoghi > Italia > Verona"."""
    if is_branch(tag):
        return sep.join(split_branch(tag))
    return tag.strip() if isinstance(tag, str) else ''


def _dedup(tags: Iterable[str]) -> List[str]:
    """Toglie vuoti e doppioni ignorando le maiuscole; vince la prima forma, ordine mantenuto."""
    visti = set()
    risultato = []
    for tag in tags:
        if not isinstance(tag, str) or not tag.strip():
            continue
        tag = tag.strip()
        if tag.lower() not in visti:
            visti.add(tag.lower())
            risultato.append(tag)
    return risultato


def user_branches(tags: Iterable[str]) -> List[str]:
    """Rami dell'utente da scrivere in lr:hierarchicalSubject (senza doppioni)."""
    return _dedup(normalize_branch(t) for t in (tags or []) if is_user_branch(t))


def flat_keywords(tags: Iterable[str]) -> List[str]:
    """Parole semplici da scrivere in dc:subject: ogni livello dei rami utente
    (come fa Lightroom) più i tag semplici. Mai una parola con le barre.
    I rami di OffGallery non contribuiscono: hanno i loro campi."""
    parole = []
    for tag in (tags or []):
        if not isinstance(tag, str):
            continue
        if is_offgallery_branch(tag) or is_app_branch(tag):
            continue
        if is_branch(tag):
            parole.extend(split_branch(tag))
        elif SEP not in tag:
            parole.append(tag)
        else:
            # Testo con barre ma un solo livello (es. "Verona|"): tiene il livello
            parole.extend(split_branch(tag))
    return _dedup(parole)


def absorb_branch_levels(tags: Iterable[str]) -> List[str]:
    """Normalizza i rami utente e toglie i tag semplici uguali a un loro livello.

    ["Luoghi", "Italia", "Verona", "fiume", "Luoghi|Italia|Verona"]
      → ["fiume", "Luoghi|Italia|Verona"]
    Senza rami utente la lista resta com'è (solo vuoti e doppioni tolti).
    """
    tags = [normalize_branch(t) if is_user_branch(t) else t for t in (tags or [])
            if isinstance(t, str)]
    livelli = {liv.lower() for t in tags if is_user_branch(t) for liv in split_branch(t)}
    if not livelli:
        return _dedup(tags)
    return _dedup(t for t in tags if is_user_branch(t) or t.strip().lower() not in livelli)


def file_entries_to_keep(file_hier: Iterable[str], db_tags: Iterable[str]) -> List[str]:
    """Voci dell'utente già nel campo degli alberi del file (lr:hierarchicalSubject) da
    conservare quando OffGallery riscrive seguendo il proprio archivio.

    Si conserva una voce se la sua ultima parola è ancora nell'archivio, come tag
    semplice o come ultima parola di un ramo. Così gli alberi importati prima che
    OffGallery li salvasse interi (archivio con le sole parole sciolte) non si perdono,
    e una parola cancellata in OffGallery porta via anche il suo ramo.
    """
    db_tags = [t for t in (db_tags or []) if isinstance(t, str) and t.strip()]
    foglie = {split_branch(t)[-1].lower() for t in db_tags if is_user_branch(t)}
    foglie |= {t.strip().lower() for t in db_tags if SEP not in t}
    da_tenere = []
    for voce in (file_hier or []):
        if not isinstance(voce, str) or is_offgallery_branch(voce) or is_app_branch(voce):
            continue
        livelli = split_branch(voce)
        if livelli and livelli[-1].lower() in foglie:
            da_tenere.append(SEP.join(livelli))
    return _dedup(da_tenere)


def keywords_for_file(db_tags: Iterable[str], file_subject: Iterable[str] = None,
                      file_hier: Iterable[str] = None, merge: bool = False):
    """Parole chiave dell'utente da scrivere in un file XMP.

    Ritorna (subject, hier_utente):
      - subject: lista per dc:subject, un livello per parola, mai barre;
      - hier_utente: voci dell'utente per lr:hierarchicalSubject (i rami di
        OffGallery AI|…/GeOFF| li aggiunge chi scrive, come prima).
    merge=True  ("unisci" dell'Export): resta tutto ciò che il file ha già.
    merge=False (Gallery, "sostituisci"): segue l'archivio; del file restano solo
                le voci la cui ultima parola è ancora nell'archivio.
    """
    db_tags = [t for t in (db_tags or []) if isinstance(t, str)]
    if merge:
        esistenti = [SEP.join(split_branch(v)) for v in (file_hier or [])
                     if isinstance(v, str) and not is_offgallery_branch(v)
                     and not is_app_branch(v) and split_branch(v)]
        subject = flat_keywords(list(file_subject or []) + db_tags)
        hier = _dedup(esistenti + user_branches(db_tags))
    else:
        tenuti = file_entries_to_keep(file_hier, db_tags)
        subject = flat_keywords(db_tags + tenuti)
        hier = _dedup(tenuti + user_branches(db_tags))
    return subject, hier


def normalize_offgallery_branch(branch: str) -> str:
    """Ramo di OffGallery ricomposto. Nella tassonomia l'ultimo livello è il nome della
    specie intero ("Ardea|Ardea cinerea"): il solo epiteto ("cinerea"), scritto dalle
    versioni fino alla 1.0.64, come parola chiave non significa nulla."""
    livelli = split_branch(branch)
    if (len(livelli) >= 4 and livelli[:2] == ['AI', 'Taxonomy']
            and livelli[-1][:1].islower() and ' ' not in livelli[-2]):
        livelli[-1] = f"{livelli[-2]} {livelli[-1]}"
    return SEP.join(livelli)


def offgallery_words(branch: str) -> List[str]:
    """Livelli di un ramo di OffGallery senza le etichette di servizio iniziali:
    "GeOFF|Europe|Italy|Verona" → ["Europe", "Italy", "Verona"]."""
    testo = SEP.join(split_branch(branch)) + SEP
    for prefisso in OFFGALLERY_PREFIXES:
        if testo.startswith(prefisso):
            return split_branch(testo[len(prefisso):])
    return []


def user_words_from_file(words: Iterable[str], file_hier: Iterable[str]) -> List[str]:
    """Parole semplici di un file (dc:subject, IPTC Keywords) che sono dell'utente.

    Esclude i livelli dei rami di OffGallery e di quelli automatici di altri programmi,
    salvo le parole che l'utente ha anche per conto suo (voce a sé nel campo degli
    alberi, o livello di un suo ramo).

    I file scritti da OffGallery fino alla 1.0.64 non hanno i livelli tra le parole
    semplici: lì una parola uguale a un tag AI era proprio dell'utente. Si riconoscono
    perché le ultime parole dei rami non ci sono, o sono una minoranza.
    """
    words = [w for w in (words or []) if isinstance(w, str) and w.strip()]
    hier = [h for h in (file_hier or []) if isinstance(h, str) and split_branch(h)]
    rami_og = [h for h in hier if is_offgallery_branch(h) and offgallery_words(h)]
    rami_app = [h for h in hier if is_app_branch(h)]
    if not rami_og and not rami_app:
        return words
    dell_utente = {liv.lower() for h in hier
                   if not is_offgallery_branch(h) and not is_app_branch(h)
                   for liv in split_branch(h)}
    da_togliere = {liv.lower() for h in rami_app for liv in split_branch(h)}
    presenti = {w.strip().lower() for w in words}
    foglie = {split_branch(h)[-1].lower() for h in rami_og}
    if len(foglie & presenti) * 2 > len(foglie):
        da_togliere |= {liv.lower() for h in rami_og for liv in split_branch(h)}
    da_togliere -= dell_utente
    return [w for w in words if w.strip().lower() not in da_togliere]


def compose_keywords(db_tags: Iterable[str], offgallery_branches: Iterable[str],
                     file_subject: Iterable[str] = None, file_hier: Iterable[str] = None,
                     merge: bool = False, flat_offgallery: bool = True):
    """Le due liste complete da scrivere nel file: (dc:subject, lr:hierarchicalSubject).

    - db_tags: tag dell'utente nell'archivio (parole semplici e rami);
    - offgallery_branches: rami AI|Taxonomy, AI|Tags e GeOFF da scrivere (completi);
    - file_subject / file_hier: ciò che il file contiene già;
    - merge: vedi keywords_for_file;
    - flat_offgallery: livelli dei rami di OffGallery anche in dc:subject.
    """
    file_subject = [w for w in (file_subject or []) if isinstance(w, str)]
    file_hier = [h for h in (file_hier or []) if isinstance(h, str)]
    subject, hier = keywords_for_file(
        db_tags, file_subject=user_words_from_file(file_subject, file_hier),
        file_hier=file_hier, merge=merge)

    # Parole semplici dell'utente anche nel campo degli alberi, come fa Lightroom
    livelli = {liv.lower() for h in hier for liv in split_branch(h)}
    hier = hier + [w for w in subject if w.lower() not in livelli]

    # Rami automatici degli altri programmi: come sono, con le parole che avevano
    rami_app = [h for h in file_hier if is_app_branch(h)]
    livelli_app = {liv.lower() for h in rami_app for liv in split_branch(h)}
    subject = subject + [w for w in file_subject if w.strip().lower() in livelli_app]

    rami_og = _dedup(normalize_offgallery_branch(b) for b in (offgallery_branches or [])
                     if is_offgallery_branch(b) and offgallery_words(b))
    if flat_offgallery:
        subject = subject + [w for b in rami_og for w in offgallery_words(b)]
    return _dedup(subject), _dedup(hier + rami_app + rami_og)


def _valori(valore: Any, dividi_virgole: bool) -> List[str]:
    """Valore di un campo XMP (lista, testo JSON o testo semplice) → lista di testi.
    Le barre non dividono mai: separano i livelli di un ramo."""
    if valore is None:
        return []
    if isinstance(valore, (list, tuple)):
        return [str(v).strip() for v in valore if v is not None and str(v).strip()]
    testo = str(valore).strip()
    if not testo:
        return []
    if testo.startswith('[') and testo.endswith(']'):
        # Lista salvata come testo: JSON o forma Python con apici singoli
        for decodifica in (json.loads, ast.literal_eval):
            try:
                lista = decodifica(testo)
            except (ValueError, TypeError, SyntaxError):
                continue
            if isinstance(lista, list):
                return [str(v).strip() for v in lista if v is not None and str(v).strip()]
    if dividi_virgole:
        # Parole semplici in un solo testo: separate da virgola, punto e virgola o a capo
        parti = [testo]
        for sep in (',', ';', '\n'):
            parti = [p for parte in parti for p in parte.split(sep)]
        return [p.strip() for p in parti if p.strip()]
    return [testo]


def tags_from_xmp(xmp_data: Dict[str, Any]) -> List[str]:
    """Tag dell'utente da salvare nell'archivio, letti dai dati XMP di un file.

    Accetta le chiavi ExifTool con o senza gruppo ("Subject", "XMP-dc:Subject",
    "IPTC:Keywords", "HierarchicalSubject", …).
    - parole semplici da Subject/Keywords (e dai valori senza barre di HierarchicalSubject);
    - rami utente da HierarchicalSubject (e da eventuali parole con barre in
      Subject, scritte così da versioni precedenti di OffGallery);
    - rami di OffGallery e rami automatici di altri programmi (darktable|…) esclusi,
      insieme alle parole semplici che ne ripetono i livelli (user_words_from_file);
    - parole IPTC tagliate a 64 byte escluse se c'è quella intera;
    - parole semplici uguali a un livello di un ramo assorbite dal ramo.
    """
    if not xmp_data:
        return []
    # Ordine dei campi: Subject, poi Keywords (come l'importazione precedente), poi i rami
    per_campo = {}
    for campo, dividi in ((_FLAT_FIELDS[0], True), (_FLAT_FIELDS[1], True), (_HIER_FIELD, False)):
        per_campo[campo] = [
            v for chiave, valore in xmp_data.items()
            if isinstance(chiave, str) and chiave.split(':')[-1] == campo
            for v in _valori(valore, dividi_virgole=dividi)]
    subject, rami = per_campo[_FLAT_FIELDS[0]], per_campo[_HIER_FIELD]
    parole = subject + [k for k in per_campo[_FLAT_FIELDS[1]] if not is_truncated_iptc(k, subject)]
    raccolti = [v for v in user_words_from_file(parole, rami) + rami
                if not is_offgallery_branch(v) and not is_app_branch(v)]
    return absorb_branch_levels(raccolti)


def is_truncated_iptc(keyword: str, words: Iterable[str]) -> bool:
    """True se keyword è una delle words tagliata al limite IPTC (64 byte)."""
    if len(keyword.encode('utf-8')) < 61:
        return False
    inizio = keyword.rstrip('\ufffd? ')
    return any(len(w) > len(inizio) and w != keyword and w.startswith(inizio) for w in words)


def ai_tags_from_xmp(xmp_data: Dict[str, Any]) -> List[str]:
    """Tag dell'AI scritti da OffGallery come AI|Tags|<tag> in HierarchicalSubject."""
    if not xmp_data:
        return []
    prefisso = 'AI|Tags|'
    trovati = []
    for chiave, valore in xmp_data.items():
        nome = chiave.split(':')[-1] if isinstance(chiave, str) else ''
        if nome != _HIER_FIELD:
            continue
        for v in _valori(valore, dividi_virgole=False):
            if v.startswith(prefisso) and v[len(prefisso):].strip():
                trovati.append(v[len(prefisso):].strip())
    return _dedup(trovati)
