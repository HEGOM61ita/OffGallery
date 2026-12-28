"""Rami di parole chiave dell'utente (es. Luoghi|Italia|Verona) — passo 1: le prove.

Descrivono il comportamento voluto, PRIMA della correzione: oggi diversi test
falliscono. Ogni passo successivo deve farne passare una parte, senza rompere gli altri.

Regole:
- Nell'archivio un ramo dell'utente si salva com'è nel file: "Luoghi|Italia|Verona"
  (stessa convenzione di AI|Taxonomy|… e GeOFF|…, già usate da OffGallery).
- Le parole semplici che Lightroom scrive per ogni livello del ramo ("Luoghi",
  "Italia", "Verona") fanno parte del ramo: non diventano tag separati.
- I rami di OffGallery (AI|…, GeOFF|…) non rientrano mai come tag dell'utente.
- In scrittura: ramo intero in lr:hierarchicalSubject, ogni livello in dc:subject
  (come fa Lightroom), mai una parola con le barre in dc:subject.
- Se un ramo viene cancellato in OffGallery non deve ricomparire dal file.
- A schermo il ramo si mostra con " > ", come i rami BIOCLIP e GEO del tooltip.
"""
import json
import os
import shutil
import subprocess
import types
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
_EXIFTOOL = (str(ROOT / "exiftool.exe") if (ROOT / "exiftool.exe").exists()
             else shutil.which("exiftool"))
richiede_exiftool = pytest.mark.skipif(_EXIFTOOL is None, reason="ExifTool non disponibile")


def da_correggere(passo):
    """Difetto noto, corretto al passo indicato: a quel passo si toglie il marcatore.
    strict=True: se il test passa prima del previsto, la suite lo segnala."""
    return pytest.mark.xfail(strict=True, reason=f"rami utente: da correggere al passo {passo}")

TAXONOMY = 'AI|Taxonomy|Animalia|Chordata|Aves|Coraciiformes|Alcedinidae|Alcedo|atthis'
GEO = 'GeOFF|Europe|Italy|Veneto|Verona'

# Come lo scrive Lightroom Classic: ogni livello del ramo anche in dc:subject
# (opzione "Includi all'esportazione" dei genitori, attiva di default).
# Contiene anche i rami scritti in passato da OffGallery, che vanno ignorati.
XMP_LIGHTROOM = f"""<?xml version="1.0" encoding="UTF-8"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about=""
    xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/"
    xmlns:dc="http://purl.org/dc/elements/1.1/"
    xmlns:lr="http://ns.adobe.com/lightroom/1.0/"
    crs:Exposure2012="+0.35">
   <dc:subject><rdf:Bag>
    <rdf:li>Clienti</rdf:li><rdf:li>Italia</rdf:li><rdf:li>Luoghi</rdf:li>
    <rdf:li>Rossi</rdf:li><rdf:li>Verona</rdf:li><rdf:li>fiume</rdf:li>
   </rdf:Bag></dc:subject>
   <lr:hierarchicalSubject><rdf:Bag>
    <rdf:li>Clienti|Rossi</rdf:li>
    <rdf:li>Luoghi|Italia|Verona</rdf:li>
    <rdf:li>fiume</rdf:li>
    <rdf:li>{TAXONOMY}</rdf:li>
    <rdf:li>{GEO}</rdf:li>
    <rdf:li>AI|Tags|uccello</rdf:li>
   </rdf:Bag></lr:hierarchicalSubject>
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>
"""

# Come lo scrive darktable: in dc:subject solo l'ultima parola del ramo
XMP_DARKTABLE = """<?xml version="1.0" encoding="UTF-8"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about=""
    xmlns:dc="http://purl.org/dc/elements/1.1/"
    xmlns:lr="http://ns.adobe.com/lightroom/1.0/">
   <dc:subject><rdf:Bag><rdf:li>Verona</rdf:li><rdf:li>fiume</rdf:li></rdf:Bag></dc:subject>
   <lr:hierarchicalSubject><rdf:Bag>
    <rdf:li>Luoghi|Italia|Verona</rdf:li><rdf:li>fiume</rdf:li>
   </rdf:Bag></lr:hierarchicalSubject>
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>
"""

ATTESI_LIGHTROOM = {"Clienti|Rossi", "Luoghi|Italia|Verona", "fiume"}


def _dati_xmp(subject, hierarchical):
    """Dizionario come lo producono le letture XMP di OffGallery (chiavi ExifTool)."""
    return {'Subject': subject, 'HierarchicalSubject': hierarchical}


LR_SUBJECT = ["Clienti", "Italia", "Luoghi", "Rossi", "Verona", "fiume"]
LR_HIER = ["Clienti|Rossi", "Luoghi|Italia|Verona", "fiume", TAXONOMY, GEO, "AI|Tags|uccello"]


# ---------------------------------------------------------------------------
# Funzioni comuni sui rami (utils/tag_hierarchy.py, da creare al passo 2)
# ---------------------------------------------------------------------------

def test_tag_dal_file_lightroom():
    from utils.tag_hierarchy import tags_from_xmp
    tags = tags_from_xmp(_dati_xmp(LR_SUBJECT, LR_HIER))
    assert set(tags) == ATTESI_LIGHTROOM
    assert len(tags) == len(set(t.lower() for t in tags))


def test_tag_dal_file_darktable():
    from utils.tag_hierarchy import tags_from_xmp
    tags = tags_from_xmp(_dati_xmp(["Verona", "fiume"], ["Luoghi|Italia|Verona", "fiume"]))
    assert set(tags) == {"Luoghi|Italia|Verona", "fiume"}


def test_tag_dal_file_senza_rami_resta_come_oggi():
    from utils.tag_hierarchy import tags_from_xmp
    assert tags_from_xmp(_dati_xmp(["person", "Erin Smith"], None)) == ["person", "Erin Smith"]


def test_rami_offgallery_mai_tra_i_tag_utente():
    from utils.tag_hierarchy import tags_from_xmp
    tags = tags_from_xmp(_dati_xmp([], [TAXONOMY, GEO, "AI|Tags|uccello"]))
    assert tags == []


def test_tag_dal_file_ramo_singolo_come_testo():
    """ExifTool -j restituisce un testo, non una lista, quando c'è un solo valore."""
    from utils.tag_hierarchy import tags_from_xmp
    assert tags_from_xmp({'XMP-dc:Subject': 'Verona',
                          'XMP-lr:HierarchicalSubject': 'Luoghi|Italia|Verona'}) == ["Luoghi|Italia|Verona"]


def test_tag_dal_file_ramo_scritto_tra_le_parole_semplici():
    """Versioni precedenti dell'Export scrivevano il ramo in dc:subject: va riconosciuto."""
    from utils.tag_hierarchy import tags_from_xmp
    assert tags_from_xmp(_dati_xmp(["Luoghi|Italia|Verona", "fiume"], None)) == \
        ["Luoghi|Italia|Verona", "fiume"]


def test_parole_semplici_per_il_file():
    from utils.tag_hierarchy import flat_keywords
    assert flat_keywords(["Luoghi|Italia|Verona", "fiume", "Luoghi|Italia|Roma"]) == \
        ["Luoghi", "Italia", "Verona", "fiume", "Roma"]


def test_rami_utente_per_il_file():
    from utils.tag_hierarchy import user_branches
    assert user_branches(["Luoghi|Italia|Verona", "fiume", "Clienti|Rossi"]) == \
        ["Luoghi|Italia|Verona", "Clienti|Rossi"]


def test_ramo_a_schermo():
    from utils.tag_hierarchy import format_branch
    assert format_branch("Luoghi|Italia|Verona") == "Luoghi > Italia > Verona"
    assert format_branch("fiume") == "fiume"


# ---------------------------------------------------------------------------
# Unione dei tag (rielaborazione, tag dell'AI): niente doppioni con i rami
# ---------------------------------------------------------------------------

def test_unione_non_duplica_parole_del_ramo():
    from utils.tag_utils import merge_tags_json
    unito = json.loads(merge_tags_json('["Luoghi|Italia|Verona"]', '["verona", "Italia", "uccello"]'))
    assert unito == ["Luoghi|Italia|Verona", "uccello"]


def test_unione_vecchie_parole_semplici_con_il_ramo():
    """DB scritto prima della correzione (parole sciolte) + file riletto (ramo)."""
    from utils.tag_utils import merge_tags_json
    unito = json.loads(merge_tags_json('["Luoghi", "Italia", "Verona", "fiume"]',
                                       '["Luoghi|Italia|Verona", "fiume"]'))
    assert set(unito) == {"Luoghi|Italia|Verona", "fiume"}


def test_unione_senza_rami_resta_come_oggi():
    from utils.tag_utils import merge_tags_json
    unito = merge_tags_json('["Erin Smith", "mare"]', '["MARE", "person"]', None)
    assert json.loads(unito) == ["Erin Smith", "mare", "person"]


# ---------------------------------------------------------------------------
# Importazione dai file
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def rp():
    from raw_processor import RAWProcessor, get_exiftool
    yield RAWProcessor({})
    get_exiftool().close()


def _jpg_con_sidecar(cartella: Path, xmp: str) -> Path:
    cartella.mkdir(parents=True, exist_ok=True)
    foto = cartella / "IMG_0001.JPG"
    Image.new("RGB", (32, 32), (120, 120, 120)).save(foto)
    (cartella / "IMG_0001.xmp").write_text(xmp, encoding="utf-8")
    return foto


@richiede_exiftool
def test_elaborazione_importa_i_rami(rp, tmp_path):
    foto = _jpg_con_sidecar(tmp_path, XMP_LIGHTROOM)
    tags = json.loads(rp.extract_raw_metadata(foto).get('tags') or '[]')
    assert set(tags) == ATTESI_LIGHTROOM


@pytest.fixture
def exiftool_nel_path(monkeypatch):
    """Gallery ed Export chiamano "exiftool" per nome: serve la cartella dell'app nel PATH."""
    if _EXIFTOOL is None:
        pytest.skip("ExifTool non disponibile")
    monkeypatch.setenv("PATH", os.pathsep.join(
        [str(ROOT), str(Path(_EXIFTOOL).parent), os.environ.get("PATH", "")]))
    monkeypatch.chdir(ROOT)


def test_gallery_importa_i_rami(exiftool_nel_path, tmp_path):
    """'Importa da XMP' della Gallery: lettura vera del file, stessa regola dell'elaborazione."""
    from gui.gallery_widgets import ImageCard
    foto = _jpg_con_sidecar(tmp_path, XMP_LIGHTROOM)
    lettore = types.SimpleNamespace(
        _read_xmp_with_exiftool=lambda p: ImageCard._read_xmp_with_exiftool(None, p))
    dati = ImageCard._read_and_merge_xmp_for_import(lettore, tmp_path / "IMG_0001.xmp", foto)
    tags = ImageCard._import_tags_from_xmp(None, dati)
    assert set(tags) == ATTESI_LIGHTROOM


def test_gallery_confronto_db_file_vede_i_rami():
    """Analisi DB/XMP della Gallery: tag utente (rami interi) più tag AI, senza AI|Taxonomy e GeOFF."""
    from gui.gallery_widgets import ImageCard
    dati = _dati_xmp(LR_SUBJECT, LR_HIER)
    tags, _desc, _title = ImageCard._extract_xmp_fields(None, dati)
    assert tags == ATTESI_LIGHTROOM | {"uccello"}
    utente, ai = ImageCard._extract_xmp_tags_by_origin(None, dati)
    assert utente == ATTESI_LIGHTROOM and ai == {"uccello"}


def test_stato_sincronizzazione_con_rami(xmp_manager, tmp_path):
    """Badge XMP: foto appena importata da Lightroom, DB con i rami → in sincronia col file."""
    from utils.tag_hierarchy import tags_from_xmp
    from xmp_manager_extended import XMPSyncState
    raw = _raw_con_sidecar(tmp_path, XMP_LIGHTROOM)
    db = {'tags': json.dumps(tags_from_xmp(_dati_xmp(LR_SUBJECT, LR_HIER)))}
    stato, _info = xmp_manager.analyze_xmp_sync_state(raw, db)
    assert stato == XMPSyncState.PERFECT_SYNC


@richiede_exiftool
def test_stato_sincronizzazione_jpeg_con_rami(xmp_manager, tmp_path):
    """Badge XMP su JPEG con XMP interno: nel file i rami sono livelli sciolti in dc:subject."""
    from utils.tag_hierarchy import tags_from_xmp
    from xmp_manager_extended import XMPSyncState
    foto = tmp_path / "IMG_0002.JPG"
    Image.new("RGB", (32, 32), (120, 120, 120)).save(foto)
    src = tmp_path / "src.xmp"
    src.write_text(XMP_LIGHTROOM, encoding="utf-8")
    subprocess.run([_EXIFTOOL, "-q", "-overwrite_original", "-tagsfromfile", str(src),
                    "-xmp:all", str(foto)], check=True, capture_output=True)
    src.unlink()
    db = {'tags': json.dumps(tags_from_xmp(_dati_xmp(LR_SUBJECT, LR_HIER)))}
    stato, _info = xmp_manager.analyze_xmp_sync_state(foto, db)
    assert stato == XMPSyncState.PERFECT_SYNC


# ---------------------------------------------------------------------------
# Scrittura dalla Gallery (write_full_xmp_gallery)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def xmp_manager():
    from xmp_manager_extended import XMPManagerExtended
    m = XMPManagerExtended()
    if not m.exiftool_available:
        pytest.skip("ExifTool non disponibile")
    return m


def _leggi(path: Path) -> dict:
    from xmp_manager_extended import XMPManagerExtended
    r = subprocess.run([*XMPManagerExtended._exiftool_cmd, '-j', '-G1', '-struct', str(path)],
                       capture_output=True, text=True, encoding='utf-8')
    return json.loads(r.stdout)[0]


def _lista(dati, chiave):
    v = dati.get(chiave) or []
    return v if isinstance(v, list) else [v]


def _raw_con_sidecar(cartella: Path, xmp: str = None) -> Path:
    raw = cartella / "_A170343.ORF"
    raw.write_bytes(b"RAWDATA")
    if xmp:
        (cartella / "_A170343.xmp").write_text(xmp, encoding="utf-8")
    return raw


def test_gallery_scrive_rami_e_parole(xmp_manager, tmp_path):
    raw = _raw_con_sidecar(tmp_path)
    assert xmp_manager.write_full_xmp_gallery(
        raw, {}, user_tags=["Luoghi|Italia|Verona", "fiume"], llm_tags=["uccello"],
        bioclip_path=TAXONOMY, geo_hierarchy=GEO)
    dati = _leggi(tmp_path / "_A170343.xmp")
    subject = _lista(dati, 'XMP-dc:Subject')
    hier = _lista(dati, 'XMP-lr:HierarchicalSubject')
    # Prima le parole dell'utente, poi tutti i livelli dei rami di OffGallery (MWG)
    assert subject == ["Luoghi", "Italia", "Verona", "fiume",
                       "Animalia", "Chordata", "Aves", "Coraciiformes", "Alcedinidae",
                       "Alcedo", "Alcedo atthis", "Europe", "Italy", "Veneto", "uccello"]
    assert hier == ["Luoghi|Italia|Verona", "fiume",
                    TAXONOMY.replace("|atthis", "|Alcedo atthis"), GEO, "AI|Tags|uccello"]


@richiede_exiftool
def test_giro_completo_lightroom_offgallery_lightroom(rp, xmp_manager, tmp_path):
    """File di Lightroom → importazione → scrittura dalla Gallery: i rami restano."""
    foto = _jpg_con_sidecar(tmp_path / "import", XMP_LIGHTROOM)
    tags = json.loads(rp.extract_raw_metadata(foto).get('tags') or '[]')

    raw = _raw_con_sidecar(tmp_path, XMP_LIGHTROOM)
    assert xmp_manager.write_full_xmp_gallery(raw, {}, user_tags=tags, llm_tags=[])
    dati = _leggi(tmp_path / "_A170343.xmp")
    hier = set(_lista(dati, 'XMP-lr:HierarchicalSubject'))
    subject = set(_lista(dati, 'XMP-dc:Subject'))
    assert {"Clienti|Rossi", "Luoghi|Italia|Verona"} <= hier
    assert {"Clienti", "Rossi", "Luoghi", "Italia", "Verona", "fiume"} == subject
    assert dati.get('XMP-crs:Exposure2012') == '+0.35'


def test_ramo_cancellato_non_ricompare(xmp_manager, tmp_path):
    """In OffGallery è stato tolto Clienti|Rossi: deve sparire dal file, parole comprese."""
    raw = _raw_con_sidecar(tmp_path, XMP_LIGHTROOM)
    assert xmp_manager.write_full_xmp_gallery(
        raw, {}, user_tags=["Luoghi|Italia|Verona", "fiume"], llm_tags=[])
    dati = _leggi(tmp_path / "_A170343.xmp")
    hier = _lista(dati, 'XMP-lr:HierarchicalSubject')
    subject = _lista(dati, 'XMP-dc:Subject')
    assert "Clienti|Rossi" not in hier
    assert "Rossi" not in subject and "Clienti" not in subject
    assert "Luoghi|Italia|Verona" in hier and "Verona" in subject


# ---------------------------------------------------------------------------
# Export (scheda Export, sidecar)
# ---------------------------------------------------------------------------

@pytest.fixture
def export_tab(exiftool_nel_path):
    from gui.export_tab import ExportTab
    return ExportTab.__new__(ExportTab)


def _esporta(export_tab, raw, tags, unisci=True):
    item = types.SimpleNamespace(image_data={
        'tags': json.dumps(tags), 'title': 'Martin pescatore', 'filename': raw.name,
        'bioclip_taxonomy': '', 'geo_hierarchy': GEO, 'llm_tags': json.dumps(["uccello"])})
    opts = {'path': {'original': True}, 'format': {'sidecar_naming': 'lightroom'},
            'advanced': {'xmp_merge_keywords': unisci}}
    assert export_tab._write_xmp_sidecar(raw, item, opts)


def test_export_non_scrive_barre_nelle_parole_semplici(export_tab, tmp_path):
    raw = _raw_con_sidecar(tmp_path)
    _esporta(export_tab, raw, ["Luoghi|Italia|Verona", "fiume"])
    dati = _leggi(tmp_path / "_A170343.xmp")
    subject = _lista(dati, 'XMP-dc:Subject')
    assert not any('|' in s for s in subject)
    assert {"Luoghi", "Italia", "Verona", "fiume"} <= set(subject)
    assert "Luoghi|Italia|Verona" in _lista(dati, 'XMP-lr:HierarchicalSubject')


def test_export_unisci_conserva_i_rami_del_file(export_tab, tmp_path):
    """Modo predefinito "unisci": i rami già nel file restano (oggi passa già)."""
    raw = _raw_con_sidecar(tmp_path, XMP_LIGHTROOM)
    _esporta(export_tab, raw, ["fiume"], unisci=True)
    hier = _lista(_leggi(tmp_path / "_A170343.xmp"), 'XMP-lr:HierarchicalSubject')
    assert {"Clienti|Rossi", "Luoghi|Italia|Verona"} <= set(hier)


def test_export_sostituisci_toglie_i_rami_cancellati(export_tab, tmp_path):
    """Modo "sostituisci": un ramo che non è più in OffGallery non resta nel file."""
    raw = _raw_con_sidecar(tmp_path, XMP_LIGHTROOM)
    _esporta(export_tab, raw, ["Luoghi|Italia|Verona", "fiume"], unisci=False)
    dati = _leggi(tmp_path / "_A170343.xmp")
    hier = _lista(dati, 'XMP-lr:HierarchicalSubject')
    assert "Clienti|Rossi" not in hier
    assert "Rossi" not in _lista(dati, 'XMP-dc:Subject')
    assert "Luoghi|Italia|Verona" in hier


# ---------------------------------------------------------------------------
# Ricerca per tag: cercando un livello del ramo si trova la foto (oggi passa già)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("fuzzy", [True, False])
@pytest.mark.parametrize("query", ["Italia", "Verona", "Luoghi"])
def test_ricerca_trova_ogni_livello_del_ramo(query, fuzzy):
    from retrieval import ImageRetrieval
    r = ImageRetrieval.__new__(ImageRetrieval)
    r.stems_cache = {}
    foto = {'id': 1, 'tags': json.dumps(["Luoghi|Italia|Verona"]), 'llm_tags': '[]',
            'title': '', 'description': ''}
    assert r._tag_pipeline(query, [foto], fuzzy=fuzzy)


# ---------------------------------------------------------------------------
# A schermo (passo 5)
# ---------------------------------------------------------------------------

def test_tooltip_mostra_i_rami_con_le_frecce():
    from gui.gallery_widgets import ImageCard
    card = types.SimpleNamespace(
        image_data={'filename': 'IMG_0001.JPG', 'title': 'Martin pescatore'},
        get_unified_tags=lambda: ["fiume", "Luoghi|Italia|Verona", "uccello"])
    testo = ImageCard._build_semantic_tooltip(card)
    righe = testo.splitlines()
    assert "Luoghi > Italia > Verona" in righe
    assert "fiume, uccello" in righe
    assert "|" not in testo


def test_editor_tag_assorbe_le_parole_del_ramo():
    from gui.gallery_widgets import UserTagDialog
    dialog = types.SimpleNamespace(tag_input=types.SimpleNamespace(
        text=lambda: "Luoghi|Italia|Verona, verona, fiume"))
    assert UserTagDialog.get_tags(dialog) == ["Luoghi|Italia|Verona", "fiume"]


def test_tag_unificati_senza_ripetere_i_livelli_del_ramo():
    """Tag dell'AI o di GeoNames uguali a un livello di un ramo utente non si ripetono."""
    from gui.gallery_widgets import ImageCard
    card = types.SimpleNamespace(image_data={
        'tags': json.dumps(["fiume", "Luoghi|Italia|Verona"]),
        'llm_tags': json.dumps(["uccello", "Verona", "FIUME"])})
    assert ImageCard.get_unified_tags(card) == ["Luoghi|Italia|Verona", "fiume", "uccello"]
