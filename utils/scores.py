"""
Punteggio composito: estetica (scala 0-10) e tecnica MUSIQ (scala 0-100).

Le due scale vanno riportate alla stessa prima di pesarle: sommandole com'erano,
la tecnica contava circa quattro volte l'estetica invece di meno della metà.
La formula vive solo qui, in Python per la Gallery e in SQL per la Ricerca.
"""

AESTHETIC_WEIGHT = 0.7
TECHNICAL_WEIGHT = 0.3
TECHNICAL_SCALE = 10.0  # da 0-100 a 0-10

COMPOSITE_SQL = (
    f"(COALESCE(aesthetic_score, 0) * {AESTHETIC_WEIGHT}"
    f" + COALESCE(technical_score, 0) / {TECHNICAL_SCALE} * {TECHNICAL_WEIGHT})"
)


def composite_score(aesthetic, technical) -> float:
    """Punteggio composito 0-10. I valori mancanti contano zero."""
    return ((aesthetic or 0) * AESTHETIC_WEIGHT
            + (technical or 0) / TECHNICAL_SCALE * TECHNICAL_WEIGHT)
