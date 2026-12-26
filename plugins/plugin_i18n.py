"""
Micro-sistema i18n per i plugin standalone di OffGallery.

Uso:
    from plugins.plugin_i18n import pt   # "plugin translate"
    pt("mode.unprocessed")               # → "Solo foto non ancora processate" / "Unprocessed photos only"

La lingua viene letta da config_new.yaml (ui.language).
Se non trovata, default: 'it'.
"""

from pathlib import Path
import json

_STRINGS = {
    # ── Modalità elaborazione (comuni a tutti i plugin) ──────────────────────
    "mode.title":        {"it": "Modalità elaborazione",         "en": "Processing mode"},
    "mode.unprocessed":  {"it": "Solo foto non ancora processate  (consigliato)",
                          "en": "Unprocessed photos only  (recommended)"},
    "mode.all":          {"it": "Tutto il database  (rielabora anche le foto già processate)",
                          "en": "Entire database  (reprocesses already processed photos)"},
    "mode.ids":          {"it": "Foto selezionate in Gallery",   "en": "Photos selected in Gallery"},
    "mode.ids_count":    {"it": "Foto selezionate in Gallery  ({n} foto)",
                          "en": "Photos selected in Gallery  ({n} photos)"},

    # ── Bottoni e azioni comuni ───────────────────────────────────────────────
    "btn.browse":        {"it": "Sfoglia…",   "en": "Browse…"},
    "btn.build_db":      {"it": "⚙  Costruisci database ora",
                          "en": "⚙  Build database now"},
    "btn.build_db_wdpa": {"it": "⚙  Costruisci database WDPA ora",
                          "en": "⚙  Build WDPA database now"},

    # ── Messaggi di stato ─────────────────────────────────────────────────────
    "status.building":   {"it": "Costruzione in corso...",  "en": "Building…"},
    "status.build_ok":   {"it": "✅ Database costruito con successo",
                          "en": "✅ Database built successfully"},
    "status.build_err":  {"it": "❌ Errore: {e}",           "en": "❌ Error: {e}"},

    # ── NaturArea ─────────────────────────────────────────────────────────────
    "na.title":       {"it": "NaturArea — Configurazione",
                       "en": "NaturArea — Configuration"},
    "na.info":        {
        "it": (
            "Identifica l'area protetta e il tipo di habitat per ogni foto con coordinate GPS.<br><br>"
            "I dati sulle aree protette vengono recuperati in tempo reale dall'API pubblica "
            "<b>UNEP-WCMC</b> (protectedplanet.net) — <b>non serve scaricare nulla</b>.<br>"
            "I risultati vengono salvati in cache locale: le rielaborazioni successive "
            "non richiedono connessione internet.<br><br>"
            "Il tipo di habitat (bosco, prato, acqua…) viene ricavato dalle mappe satellitari "
            "<b>ESA WorldCover</b>, scaricate automaticamente per zona geografica."
        ),
        "en": (
            "Identifies the protected area and habitat type for each photo with GPS coordinates.<br><br>"
            "Protected area data is fetched in real time from the public <b>UNEP-WCMC</b> API "
            "(protectedplanet.net) — <b>no download required</b>.<br>"
            "Results are cached locally: subsequent runs require no internet connection.<br><br>"
            "Habitat type (forest, grassland, water…) is derived from <b>ESA WorldCover</b> "
            "satellite maps, downloaded automatically per geographic zone."
        ),
    },
    "na.esa.title":   {"it": "<b>Cache tile habitat (ESA WorldCover)</b>",
                       "en": "<b>Habitat tile cache (ESA WorldCover)</b>"},
    "na.esa.note":    {
        "it": (
            "Le mappe satellitari vengono scaricate automaticamente la prima volta che elabori\n"
            "foto per una certa area geografica (~50–100 MB per zona).\n"
            "Scegli qui dove tenerle in cache."
        ),
        "en": (
            "Satellite maps are downloaded automatically the first time you process\n"
            "photos in a given area (~50–100 MB per zone).\n"
            "Choose where to cache them here."
        ),
    },
    "na.gps.title":   {"it": "<b>Tolleranza GPS</b>",    "en": "<b>GPS tolerance</b>"},
    "na.gps.unit":    {"it": "metri",                     "en": "metres"},
    "na.timeout.title": {"it": "<b>Timeout API</b>",     "en": "<b>API timeout</b>"},
    "na.timeout.unit":  {"it": "secondi",                 "en": "seconds"},

    # ── Weather Context ───────────────────────────────────────────────────────
    "wc.title":          {"it": "Meteo — Configurazione",       "en": "Weather — Configuration"},
    "wc.cache.title":    {"it": "<b>Cache meteo (SQLite)</b>",  "en": "<b>Weather cache (SQLite)</b>"},
    "wc.cache.note":     {
        "it": "La cache evita query duplicate all'API Open-Meteo per le stesse coordinate e data.",
        "en": "The cache avoids duplicate queries to the Open-Meteo API for the same coordinates and date.",
    },
    "wc.timeout.title":  {"it": "<b>Timeout richieste (secondi)</b>",
                          "en": "<b>Request timeout (seconds)</b>"},
    "wc.timeout.hint":   {"it": "(default: 10 s)",  "en": "(default: 10 s)"},
    "wc.dlg.browse":     {"it": "Percorso cache meteo",         "en": "Weather cache path"},

    # ── Bottoni comuni aggiuntivi ─────────────────────────────────────────────
    "btn.close":         {"it": "Chiudi",  "en": "Close"},

    # ── GeoNames gallery ─────────────────────────────────────────────────────
    "gn.clear.title": {"it": "Cancella dati localizzazione",
                       "en": "Clear location data"},
    "gn.clear.body": {
        "it": (
            "Cancellare i dati di localizzazione per {n} foto?\n\n"
            "Verranno rimossi: gerarchia geografica, meteo, area protetta, habitat.\n"
            "Le coordinate GPS non vengono toccate.\n\n"
            "Nota: eventuali descrizioni o titoli generati dall'AI in base alla posizione "
            "non vengono aggiornati automaticamente."
        ),
        "en": (
            "Clear location data for {n} photo{suffix}?\n\n"
            "The following will be removed: geographic hierarchy, weather, protected area, habitat.\n"
            "GPS coordinates are not affected.\n\n"
            "Note: any AI-generated descriptions or titles based on location "
            "are not automatically updated."
        ),
    },

    # ── GeoSpecies ────────────────────────────────────────────────────────────
    "gs.config_title":   {"it": "GeoSpecies — Configurazione",
                          "en": "GeoSpecies — Configuration"},

    # Tab etichette
    "gs.tab_taxon":      {"it": "Taxon",      "en": "Taxa"},
    "gs.tab_cache":      {"it": "Cache",      "en": "Cache"},
    "gs.tab_params":     {"it": "Parametri",  "en": "Parameters"},

    # Tab Taxon
    "gs.taxon_info": {
        "it": "Seleziona i gruppi di specie da usare per affinare BioCLIP.",
        "en": "Select the species groups to use to refine BioCLIP.",
    },
    "gs.taxon_group_all": {
        "it": "Specie per paese (GBIF)",
        "en": "Species by country (GBIF)",
    },

    # Tab Taxon — GBIF info
    "gs.gbif_info": {
        "it": (
            "GBIF (Global Biodiversity Information Facility) è la fonte per tutte le checklist. "
            "Richiede connessione internet solo durante il download della cache; "
            "l'elaborazione delle foto avviene offline."
        ),
        "en": (
            "GBIF (Global Biodiversity Information Facility) is the source for all checklists. "
            "Internet connection is required only during cache download; "
            "photo processing runs offline."
        ),
    },

    # Tab Cache
    "gs.cache_dir_title":         {"it": "Directory cache", "en": "Cache directory"},
    "gs.cache_dir_browse":        {"it": "Seleziona directory cache GeoSpecies",
                                   "en": "Select GeoSpecies cache directory"},
    "gs.cache_days":              {"it": "Durata cache:", "en": "Cache duration:"},
    "gs.days_unit":               {"it": "giorni",        "en": "days"},
    "gs.cache_list_title":        {"it": "Checklist in cache", "en": "Cached checklists"},
    "gs.cache_col_taxon":         {"it": "Taxon",    "en": "Taxon"},
    "gs.cache_col_area":          {"it": "Area",     "en": "Area"},
    "gs.cache_col_species":       {"it": "Specie",   "en": "Species"},
    "gs.cache_col_date":          {"it": "Data",     "en": "Date"},
    "gs.cache_refresh":           {"it": "Aggiorna", "en": "Refresh"},
    "gs.cache_delete_selected":   {"it": "Elimina selezionati", "en": "Delete selected"},
    "gs.cache_clear_all":         {"it": "Svuota tutto", "en": "Clear all"},
    "gs.cache_clear_confirm_title": {"it": "Conferma svuotamento",
                                     "en": "Confirm clear"},
    "gs.cache_clear_confirm_body":  {
        "it": "Eliminare tutte le checklist in cache? Dovranno essere riscaricate.",
        "en": "Delete all cached checklists? They will need to be re-downloaded.",
    },
    "gs.cache_cleared":           {"it": "{n} file rimossi.", "en": "{n} files removed."},

    # Tab Parametri
    "gs.max_species_label": {"it": "Max specie per taxon:",
                              "en": "Max species per taxon:"},
    "gs.timeout_label":     {"it": "Timeout richieste GBIF:", "en": "GBIF request timeout:"},
    "gs.timeout_unit":      {"it": "secondi", "en": "seconds"},

    # Pulsante download
    "gs.btn_download":      {"it": "⬇  Scarica checklist...",
                             "en": "⬇  Download checklists..."},

    # DownloadDialog
    "gs.download_title":    {"it": "GeoSpecies — Scarica checklist",
                             "en": "GeoSpecies — Download checklists"},
    "gs.download_info": {
        "it": (
            "Scarica in anticipo le checklist di specie per i paesi di tuo interesse.<br>"
            "Questo consente di classificare le foto offline, senza connessione internet.<br>"
            "Le checklist vengono recuperate da <b>GBIF</b> e salvate in cache locale."
        ),
        "en": (
            "Pre-download species checklists for countries of interest.<br>"
            "This allows classifying photos offline, without internet connection.<br>"
            "Checklists are fetched from <b>GBIF</b> and saved in local cache."
        ),
    },
    "gs.download_countries":  {"it": "Paesi",    "en": "Countries"},
    "gs.download_taxa":       {"it": "Taxon da scaricare", "en": "Taxa to download"},
    "gs.btn_load_countries":  {"it": "Carica",   "en": "Load"},
    "gs.btn_select_all":      {"it": "Tutti",     "en": "All"},
    "gs.btn_select_none":     {"it": "Nessuno",   "en": "None"},
    "gs.btn_start_download":  {"it": "Scarica",   "en": "Download"},
    "gs.loading_countries":   {"it": "Caricamento lista paesi...", "en": "Loading country list..."},
    "gs.countries_loaded":    {"it": "{n} paesi disponibili.", "en": "{n} countries available."},
    "gs.countries_load_error": {"it": "Errore: impossibile caricare i paesi (verifica la connessione).",
                                "en": "Error: could not load countries (check your connection)."},
    "gs.download_no_countries": {"it": "Seleziona almeno un paese.", "en": "Select at least one country."},
    "gs.download_no_taxa":    {"it": "Seleziona almeno un taxon.", "en": "Select at least one taxon."},
    "gs.download_complete":   {"it": "✅ Download completato.", "en": "✅ Download complete."},

    # Continenti
    "gs.continent_europe":    {"it": "Europa",          "en": "Europe"},
    "gs.continent_africa":    {"it": "Africa",           "en": "Africa"},
    "gs.continent_asia":      {"it": "Asia",             "en": "Asia"},
    "gs.continent_namerica":  {"it": "Nord America",     "en": "North America"},
    "gs.continent_samerica":  {"it": "Sud America",      "en": "South America"},
    "gs.continent_oceania":   {"it": "Oceania",          "en": "Oceania"},
    "gs.continent_antarctica": {"it": "Antartide",       "en": "Antarctica"},

    # DownloadDialog — strategia celle 1°×1°
    "gs.taxon_group_all": {
        "it": "Specie per cella geografica 1°×1° (GBIF)",
        "en": "Species by 1°×1° geographic cell (GBIF)",
    },
    "gs.download_info": {
        "it": (
            "Scarica in anticipo le checklist di specie per le aree di tuo interesse.<br>"
            "Le aree sono suddivise in <b>celle geografiche 1°×1°</b> (~110×80 km): "
            "solo le specie effettivamente osservate in quella cella vengono usate "
            "per affinare BioCLIP, riducendo i falsi positivi rispetto alla ricerca per paese.<br>"
            "Le checklist vengono recuperate da <b>GBIF</b> e salvate in cache locale."
        ),
        "en": (
            "Pre-download species checklists for areas of interest.<br>"
            "Areas are divided into <b>1°×1° geographic cells</b> (~110×80 km): "
            "only species actually observed in that cell are used to refine BioCLIP, "
            "reducing false positives compared to country-level search.<br>"
            "Checklists are fetched from <b>GBIF</b> and saved in local cache."
        ),
    },
    "gs.download_preset_label":   {"it": "Preset area:",        "en": "Area preset:"},
    "gs.download_preset_hint":    {"it": "— oppure seleziona manualmente —",
                                   "en": "— or select manually —"},
    "gs.download_custom_label":   {"it": "Oppure inserisci coordinate:",
                                   "en": "Or enter coordinates:"},
    "gs.download_lat_label":      {"it": "Lat centro:",         "en": "Center lat:"},
    "gs.download_lon_label":      {"it": "Lon centro:",         "en": "Center lon:"},
    "gs.download_radius_label":   {"it": "Raggio (gradi):",     "en": "Radius (degrees):"},
    "gs.download_calc_btn":       {"it": "Calcola celle",       "en": "Calculate cells"},
    "gs.download_cells_label":    {"it": "Celle selezionate:",  "en": "Selected cells:"},
    "gs.download_cells_count":    {"it": "{n} celle × {t} taxon = {tot} download",
                                   "en": "{n} cells × {t} taxa = {tot} downloads"},
    "gs.download_no_cells":       {"it": "Seleziona almeno una cella.", "en": "Select at least one cell."},
    "gs.download_no_taxa":        {"it": "Seleziona almeno un taxon.", "en": "Select at least one taxon."},
    "gs.cell_col_cell":           {"it": "Cella",               "en": "Cell"},
    "gs.cell_col_taxon":          {"it": "Taxon",               "en": "Taxon"},
    "gs.cell_col_species":        {"it": "Specie",              "en": "Species"},
    "gs.cell_col_date":           {"it": "Data",                "en": "Date"},
}


def _read_lang() -> str:
    """Legge la lingua corrente da config_new.yaml. Fallback: 'it'."""
    for candidate in (
        Path(__file__).parent.parent / 'config_new.yaml',
        Path(__file__).parent.parent.parent / 'config_new.yaml',
    ):
        if candidate.exists():
            try:
                import yaml  # type: ignore
                cfg = yaml.safe_load(candidate.read_text(encoding='utf-8')) or {}
                # La chiave scritta dall'app e' user_language: 'language' non esiste e dava
                # sempre l'italiano anche con l'interfaccia in inglese
                lang = cfg.get('ui', {}).get('user_language', 'it')
                return lang if lang in ('it', 'en') else 'it'
            except Exception:
                pass
    return 'it'


def pt(key: str, **kwargs) -> str:
    """Plugin Translate: ritorna la stringa nella lingua corrente.
    kwargs vengono interpolati con str.format(**kwargs)."""
    lang = _read_lang()
    entry = _STRINGS.get(key, {})
    text = entry.get(lang) or entry.get('it') or key
    if kwargs:
        try:
            text = text.format(**kwargs)
        except (KeyError, ValueError):
            pass
    return text
