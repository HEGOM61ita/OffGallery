"""Sincronizzazione Gallery → XMP: OffGallery tocca solo i suoi sei campi.

Prima il sidecar veniva svuotato con '-XMP=' e ricostruito: ExifTool non sa
riscrivere i namespace sconosciuti né la history annidata di darktable, che
andavano persi. Le prove usano l'ExifTool incluso nell'app: senza, vengono saltate.
"""
import json
import subprocess
from pathlib import Path

import pytest

from xmp_manager_extended import XMPManagerExtended

SIDECAR = """<?xml version="1.0" encoding="UTF-8"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about=""
    xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/"
    xmlns:darktable="http://darktable.sf.net/"
    xmlns:xmpMM="http://ns.adobe.com/xap/1.0/mm/"
    xmlns:dc="http://purl.org/dc/elements/1.1/"
    xmlns:xmp="http://ns.adobe.com/xap/1.0/"
    xmlns:foo="http://example.com/foo/1.0/"
    crs:Exposure2012="+0.35"
    darktable:history_end="2"
    xmpMM:DocumentID="xmp.did:1234"
    xmp:Rating="2"
    foo:Bar="baz">
   <darktable:history>
    <rdf:Seq>
     <rdf:li darktable:operation="exposure" darktable:enabled="1" darktable:num="0"/>
     <rdf:li darktable:operation="filmicrgb" darktable:enabled="1" darktable:num="1"/>
    </rdf:Seq>
   </darktable:history>
   <dc:subject><rdf:Bag><rdf:li>vecchio</rdf:li></rdf:Bag></dc:subject>
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>
"""


@pytest.fixture(scope="module")
def manager():
    m = XMPManagerExtended()
    if not m.exiftool_available:
        pytest.skip("ExifTool non disponibile")
    return m


def _leggi(m, path: Path) -> dict:
    r = subprocess.run([*XMPManagerExtended._exiftool_cmd, '-j', '-G1', '-struct', '-n', str(path)],
                       capture_output=True, text=True, encoding='utf-8')
    return json.loads(r.stdout)[0]


def _sidecar(tmp_path: Path) -> Path:
    raw = tmp_path / "_A170343.ORF"
    raw.write_bytes(b"RAWDATA")
    (tmp_path / "_A170343.xmp").write_text(SIDECAR, encoding="utf-8")
    return raw


def test_altri_namespace_intatti(manager, tmp_path):
    raw = _sidecar(tmp_path)
    prima = _leggi(manager, tmp_path / "_A170343.xmp")
    assert manager.write_full_xmp_gallery(
        raw, {'title': 'Martin pescatore', 'rating': 4},
        user_tags=['fiume'], llm_tags=['uccello'],
        bioclip_path='AI|Taxonomy|Animalia|Aves|Alcedinidae|Alcedo|atthis',
        geo_hierarchy="GeOFF|Europe|Italy|Sardegna|Trinità d'Agultu")
    dopo = _leggi(manager, tmp_path / "_A170343.xmp")

    for chiave in ('XMP-crs:Exposure2012', 'XMP-darktable:History', 'XMP-darktable:History_end',
                   'XMP-xmpMM:DocumentID', 'XMP-foo:Bar'):
        assert dopo.get(chiave) == prima.get(chiave), chiave
    assert raw.read_bytes() == b"RAWDATA"


def test_sei_campi_seguono_il_db(manager, tmp_path):
    raw = _sidecar(tmp_path)
    assert manager.write_full_xmp_gallery(
        raw, {'title': 'Martin pescatore'},
        user_tags=['fiume', 'airone cenerino'], llm_tags=['uccello', 'acqua'],
        bioclip_path=None, geo_hierarchy="GeOFF|Europe|Italy|Veneto|Verona")
    dopo = _leggi(manager, tmp_path / "_A170343.xmp")

    assert dopo['XMP-dc:Title'] == 'Martin pescatore'
    # Lista sostituita, non accodata al valore già presente
    assert dopo['XMP-dc:Subject'] == [
        'fiume', 'airone cenerino', 'Europe', 'Italy', 'Veneto', 'Verona', 'uccello', 'acqua']
    assert dopo['XMP-lr:HierarchicalSubject'] == [
        'fiume', 'airone cenerino', 'GeOFF|Europe|Italy|Veneto|Verona', 'AI|Tags|uccello', 'AI|Tags|acqua']
    # Rating presente nel file ma assente nel DB: rimosso (DB fonte di verità)
    assert 'XMP-xmp:Rating' not in dopo


def test_db_vuoto_svuota_solo_i_campi_offgallery(manager, tmp_path):
    raw = _sidecar(tmp_path)
    assert manager.write_full_xmp_gallery(raw, {}, user_tags=[], llm_tags=[])
    dopo = _leggi(manager, tmp_path / "_A170343.xmp")

    assert 'XMP-dc:Subject' not in dopo
    assert 'XMP-xmp:Rating' not in dopo
    assert dopo.get('XMP-foo:Bar') == 'baz'
    assert dopo.get('XMP-crs:Exposure2012') == '+0.35'
