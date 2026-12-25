"""Import dei tag dai file XMP (issue #21) e rielaborazione senza perdere tag manuali.

Le prove sui file usano il vero RAWProcessor con l'ExifTool incluso nell'app:
senza ExifTool vengono saltate.
"""
import hashlib
import json
import shutil
import subprocess
import threading
import types
from pathlib import Path

import pytest
from PIL import Image

from utils.tag_utils import merge_tags_json

ROOT = Path(__file__).resolve().parent.parent
_EXIFTOOL = (str(ROOT / "exiftool.exe") if (ROOT / "exiftool.exe").exists()
             else shutil.which("exiftool"))

# XMP come quello della issue #21 (Windows Photo Gallery, ACDSee, digiKam)
XMP_ISSUE_21 = """<?xpacket begin='\ufeff' id='W5M0MpCehiHzreSzNTczkc9d'?>
<x:xmpmeta xmlns:x='adobe:ns:meta/'>
<rdf:RDF xmlns:rdf='http://www.w3.org/1999/02/22-rdf-syntax-ns#'>
 <rdf:Description rdf:about=''
  xmlns:MP='http://ns.microsoft.com/photo/1.2/'
  xmlns:MPRI='http://ns.microsoft.com/photo/1.2/t/RegionInfo#'
  xmlns:MPReg='http://ns.microsoft.com/photo/1.2/t/Region#'
  xmlns:MicrosoftPhoto='http://ns.microsoft.com/photo/1.0/'
  xmlns:dc='http://purl.org/dc/elements/1.1/'
  xmlns:digiKam='http://www.digikam.org/ns/1.0/'>
  <MP:RegionInfo rdf:parseType='Resource'>
   <MPRI:Regions><rdf:Bag><rdf:li rdf:parseType='Resource'>
      <MPReg:PersonDisplayName>Erin Smith</MPReg:PersonDisplayName>
      <MPReg:Rectangle>0.146701, 0.260417, 0.0533854, 0.0943287</MPReg:Rectangle>
   </rdf:li></rdf:Bag></MPRI:Regions>
  </MP:RegionInfo>
  <MicrosoftPhoto:LastKeywordXMP><rdf:Bag><rdf:li>People/Erin Smith</rdf:li></rdf:Bag></MicrosoftPhoto:LastKeywordXMP>
  <dc:subject><rdf:Bag><rdf:li>person</rdf:li><rdf:li>Erin Smith</rdf:li></rdf:Bag></dc:subject>
  <digiKam:TagsList><rdf:Seq><rdf:li>People/Erin Smith</rdf:li></rdf:Seq></digiKam:TagsList>
 </rdf:Description>
</rdf:RDF>
</x:xmpmeta>
<?xpacket end='w'?>"""

richiede_exiftool = pytest.mark.skipif(_EXIFTOOL is None, reason="ExifTool non disponibile")


@pytest.fixture(scope="module")
def rp():
    from raw_processor import RAWProcessor, get_exiftool
    yield RAWProcessor({})
    # Chiude l'ExifTool stay_open: senza, ogni esecuzione dei test lascia un
    # processo exiftool.exe orfano (l'app lo chiude alla chiusura della finestra)
    get_exiftool().close()


def _jpg(cartella, nome):
    cartella.mkdir(parents=True, exist_ok=True)
    p = cartella / nome
    Image.new("RGB", (32, 32), (120, 120, 120)).save(p)
    return p


def _tags(rp, p):
    return json.loads(rp.extract_raw_metadata(p).get('tags') or '[]')


@richiede_exiftool
@pytest.mark.parametrize("nome_sidecar", ["IMG_0001.xmp", "IMG_0001.JPG.xmp"])
def test_jpg_con_sidecar_importa_i_tag(rp, tmp_path, nome_sidecar):
    foto = _jpg(tmp_path, "IMG_0001.JPG")
    (tmp_path / nome_sidecar).write_text(XMP_ISSUE_21, encoding="utf-8")
    assert _tags(rp, foto) == ["person", "Erin Smith"]


@richiede_exiftool
def test_keyword_iptc_e_dc_subject_vengono_uniti(rp, tmp_path):
    foto = _jpg(tmp_path, "IMG_0002.JPG")
    src = tmp_path / "src.xmp"
    src.write_text(XMP_ISSUE_21, encoding="utf-8")
    subprocess.run([_EXIFTOOL, "-q", "-overwrite_original", "-tagsfromfile", str(src),
                    "-xmp:all", "-IPTC:Keywords=person", "-IPTC:Keywords=Famiglia",
                    str(foto)], check=True, capture_output=True)
    src.unlink()
    tags = _tags(rp, foto)
    assert "Erin Smith" in tags and "Famiglia" in tags
    assert [t.lower() for t in tags].count("person") == 1


@richiede_exiftool
def test_jpg_senza_xmp_resta_senza_tag(rp, tmp_path):
    foto = _jpg(tmp_path, "IMG_0003.JPG")
    assert _tags(rp, foto) == []


def test_merge_tags_json_senza_doppioni():
    unito = merge_tags_json('["Erin Smith", "mare"]', '["MARE", "person"]', None)
    assert json.loads(unito) == ["Erin Smith", "mare", "person"]


def test_rielaborazione_non_cancella_i_tag_manuali(tmp_path):
    """'Rielabora tutto' su una foto senza keyword nel file: i tag del DB restano."""
    from db_manager_new import DatabaseManager
    from gui.processing_tab import ProcessingWorker

    foto = _jpg(tmp_path / "foto", "IMG_0004.JPG")
    file_hash = hashlib.md5(foto.read_bytes()).hexdigest()
    db = DatabaseManager(str(tmp_path / "prova.db"))
    db.insert_image({'filename': foto.name, 'filepath': str(foto), 'file_hash': file_hash,
                     'tags': json.dumps(["tag manuale"])})

    class FakeRaw:
        def is_raw_file(self, p): return False
        def extract_raw_metadata(self, p, local_path=None): return {'tags': '["dal file"]'}
        def get_max_target_size(self, profili): return 512

    worker = types.SimpleNamespace(
        log_message=types.SimpleNamespace(emit=lambda *a, **k: None),
        _db_lock=threading.Lock(),
        _prepare_image_for_ai_corrected=lambda *a, **k: None)
    ProcessingWorker._prep_image(worker, foto, FakeRaw(), {}, db, 'reprocess_all', {},
                                 {}, temp_dir=tmp_path, disk_consumers=0)
    row = db.conn.execute("SELECT tags FROM images WHERE file_hash = ?", (file_hash,)).fetchone()
    db.close()
    assert json.loads(row[0]) == ["tag manuale", "dal file"]
