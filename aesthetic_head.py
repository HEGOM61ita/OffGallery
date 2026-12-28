"""
Testa del punteggio estetico: pesi addestrati di LAION "improved-aesthetic-predictor" (Apache 2.0).

Legge il vettore di CLIP ViT-L/14 e restituisce un voto da 1 a 10. Il file (3,7 MB) si scarica
una volta sola, accanto al modello CLIP in Models/aesthetic, e si accetta solo se l'impronta
SHA-256 è quella attesa. Senza pesi validi non si danno voti: mai valori casuali.
"""
import hashlib
import logging
import os
import urllib.request
from pathlib import Path

logger = logging.getLogger(__name__)

HEAD_FILENAME = 'sac+logos+ava1-l14-linearMSE.pth'
HEAD_SHA256 = '21dd590f3ccdc646f0d53120778b296013b096a035a2718c9cb0d511bff0f1e0'
# Commit fissato: il contenuto non può cambiare nel tempo
HEAD_URL = (
    'https://raw.githubusercontent.com/christophschuhmann/improved-aesthetic-predictor/'
    '6934dd81792f086e613a121dbce43082cb8be85e/sac%2Blogos%2Bava1-l14-linearMSE.pth'
)
EMBED_DIM = 768  # vettore proiettato di CLIP ViT-L/14


def _is_valid(data: bytes) -> bool:
    """True se i dati sono esattamente il file atteso."""
    return hashlib.sha256(data).hexdigest() == HEAD_SHA256


def ensure_head_file(aesthetic_dir: Path) -> Path:
    """Restituisce il file dei pesi, scaricandolo se manca o è rovinato.

    Solleva un'eccezione se il file non c'è e non si può scaricare.
    """
    dest = Path(aesthetic_dir) / HEAD_FILENAME
    if dest.exists():
        if _is_valid(dest.read_bytes()):
            return dest
        logger.warning("Aesthetic: file dei pesi rovinato, lo riscarico")

    logger.info("Aesthetic: download dei pesi del punteggio (3,7 MB, solo la prima volta)...")
    with urllib.request.urlopen(HEAD_URL, timeout=30) as risposta:
        data = risposta.read()
    if not _is_valid(data):
        raise ValueError("i pesi scaricati non corrispondono all'impronta attesa")

    dest.parent.mkdir(parents=True, exist_ok=True)
    provvisorio = dest.with_name(dest.name + '.part')
    provvisorio.write_bytes(data)
    os.replace(provvisorio, dest)
    return dest


def load_head(path: Path):
    """Costruisce la rete e carica i pesi addestrati (strict: devono combaciare tutti)."""
    import torch
    import torch.nn as nn

    head = nn.Sequential(
        nn.Linear(EMBED_DIM, 1024), nn.Dropout(0.2),
        nn.Linear(1024, 128), nn.Dropout(0.2),
        nn.Linear(128, 64), nn.Dropout(0.1),
        nn.Linear(64, 16),
        nn.Linear(16, 1),
    )
    pesi = torch.load(str(path), map_location='cpu', weights_only=True)
    head.load_state_dict({k.replace('layers.', '', 1): v for k, v in pesi.items()})
    return head.eval()
