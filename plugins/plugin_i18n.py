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
    # ── GeoNames: configurazione e assegnazione dalla Gallery ─────────────────
    "gn.cfg.title": {"it": "GeoNames — Configurazione", "en": "GeoNames — Configuration"},
    "gn.cfg.counts": {"it": "Immagini senza GPS: {no_gps}    •    Immagini con GPS: {gps}", "en": "Images without GPS: {no_gps}    •    Images with GPS: {gps}"},
    "gn.cfg.only_no_gps": {"it": "Solo immagini senza GPS — assegna la località configurata durante il processing", "en": "Only images without GPS — assign the configured place during processing"},
    "gn.cfg.only_no_gps_tip": {"it": "Se attivo: durante il processing, le immagini prive di GPS ricevono automaticamente\nla località selezionata qui sotto.\nSe disattivo: il plugin effettua solo il reverse geocoding sulle immagini con GPS.", "en": "When on: during processing, images without GPS automatically get\nthe place selected below.\nWhen off: the plugin only reverse-geocodes images that have GPS."},
    "gn.cfg.coords_group": {"it": "Coordinate dirette", "en": "Direct coordinates"},
    "gn.cfg.coords_note": {"it": "Inserisci le coordinate della località da assegnare alle immagini senza GPS. Questa località verrà usata automaticamente durante l'import.", "en": "Enter the coordinates of the place to assign to images without GPS. This place will be used automatically during import."},
    "gn.cfg.lat": {"it": "Latitudine", "en": "Latitude"},
    "gn.cfg.lon": {"it": "Longitudine", "en": "Longitude"},
    "gn.cfg.alt": {"it": "Altitudine (m)", "en": "Altitude (m)"},
    "gn.cfg.verify": {"it": "Verifica gerarchia", "en": "Check hierarchy"},
    "gn.cfg.search_group": {"it": "Ricerca per nome", "en": "Search by name"},
    "gn.cfg.search_note": {"it": "Digita il nome di una località per cercarla nel database scaricato. Seleziona un risultato per impostarlo come coordinata predefinita.", "en": "Type a place name to find it in the downloaded database. Select a result to set it as the default coordinates."},
    "gn.cfg.search_ph": {"it": "Es.: Barumini, Firenze, Stintino...", "en": "E.g.: Barumini, Florence, Stintino..."},
    "gn.cfg.use_selected": {"it": "Usa selezionato", "en": "Use selected"},
    "gn.cfg.nations_group": {"it": "Database per nazione", "en": "Database by country"},
    "gn.cfg.nations_note": {"it": "Seleziona una nazione e scarica i dati GeoNames (borghi, frazioni, città). Il primo download include anche i dati base di paesi e regioni.", "en": "Pick a country and download its GeoNames data (villages, hamlets, towns). The first download also includes the base data for countries and regions."},
    "gn.cfg.download": {"it": "Scarica nazione", "en": "Download country"},
    "gn.cfg.dir_group": {"it": "Directory dati", "en": "Data folder"},
    "gn.cfg.dir_note": {"it": "Cartella dove vengono salvati i file GeoNames scaricati. Default: cartella del plugin.", "en": "Folder where the downloaded GeoNames files are saved. Default: the plugin folder."},
    "gn.cfg.no_hierarchy": {"it": "Nessuna gerarchia trovata (nazione non scaricata?)", "en": "No hierarchy found (country not downloaded?)"},
    "gn.cfg.error": {"it": "Errore: {e}", "en": "Error: {e}"},
    "gn.cfg.no_results": {"it": "Nessun risultato (nazione scaricata?)", "en": "No results (is the country downloaded?)"},
    "gn.cfg.n_results": {"it": "{n} risultati", "en": "{n} results"},
    "gn.cfg.search_error": {"it": "Errore ricerca: {e}", "en": "Search error: {e}"},
    "gn.cfg.selected": {"it": "Selezionato: {name}", "en": "Selected: {name}"},
    "gn.cfg.downloading": {"it": "Download {code} in corso...", "en": "Downloading {code}..."},
    "gn.cfg.downloaded": {"it": "{code} scaricato con successo", "en": "{code} downloaded successfully"},
    "gn.cfg.pick_dir": {"it": "Seleziona directory dati GeoNames", "en": "Choose the GeoNames data folder"},
    "gn.cfg.last_download": {"it": "Ultimo download: {date}", "en": "Last download: {date}"},
    "gn.cfg.not_downloaded": {"it": "Non ancora scaricata", "en": "Not downloaded yet"},
    "gn.gal.title": {"it": "GeoNames — Assegna posizione", "en": "GeoNames — Assign location"},
    "gn.gal.summary": {"it": "Selezione: {n} foto  •  Senza GPS: {no_gps}  •  Con GPS: {gps}", "en": "Selection: {n} photos  •  Without GPS: {no_gps}  •  With GPS: {gps}"},
    "gn.gal.overwrite": {"it": "Sovrascrivi immagini con GPS esistente", "en": "Overwrite images that already have GPS"},
    "gn.gal.coords_group": {"it": "Coordinate", "en": "Coordinates"},
    "gn.gal.not_found": {"it": "Gerarchia non trovata", "en": "Hierarchy not found"},
    "gn.gal.search_ph": {"it": "Digita nome località...", "en": "Type a place name..."},
    "gn.gal.verify_tip": {"it": "Seleziona un risultato dalla lista e clicca per vedere la gerarchia che sarà scritta", "en": "Select a result from the list and click to see the hierarchy that will be written"},
    "gn.gal.assign": {"it": "Assegna", "en": "Assign"},
    "gn.gal.no_results": {"it": "Nessun risultato", "en": "No results"},
    "gn.gal.nothing": {"it": "Nessuna immagine da aggiornare con le opzioni selezionate.", "en": "No images to update with the selected options."},
    "gn.gal.writing": {"it": "Scrittura coordinate in corso...", "en": "Writing coordinates..."},
    "gn.gal.done": {"it": "Completato: {n} foto aggiornate", "en": "Done: {n} photos updated"},
    "gn.gal.no_selection": {"it": "Nessuna immagine selezionata.", "en": "No images selected."},
    "gn.gal.reprocessing": {"it": "Rielaborazione localizzazione per {n} foto...", "en": "Reprocessing location for {n} photos..."},
    "btn.cancel": {"it": "Annulla", "en": "Cancel"},
    "btn.save": {"it": "Salva", "en": "Save"},
    "gn.gal.recalc_done": {"it": "GeoNames: gerarchia ricalcolata per {n} foto", "en": "GeoNames: hierarchy recalculated for {n} photos"},
    "gn.gal.skipped": {"it": "{n} saltate", "en": "{n} skipped"},
    "gn.gal.weather_for": {"it": "Meteo per {n} foto...", "en": "Weather for {n} photos..."},
    "gn.gal.naturarea_for": {"it": "NaturArea per {n} foto...", "en": "NaturArea for {n} photos..."},
    "gn.gal.reproc_done": {"it": "GeoNames: localizzazione rielaborata per {n} foto", "en": "GeoNames: location reprocessed for {n} photos"},
    "gn.gal.skipped_no_gps": {"it": "{n} saltate (no GPS)", "en": "{n} skipped (no GPS)"},
    "gn.gal.cleared": {"it": "GeoNames: dati localizzazione cancellati da {n} foto", "en": "GeoNames: location data cleared from {n} photos"},
    "gn.gal.clear_error": {"it": "Errore durante la cancellazione:\n{e}", "en": "Error while clearing:\n{e}"},
    # ── BioNomen: configurazione, scelta paesi, elaborazione ──────────────────
    "bn.countries.title": {"it": "BioNomen — scegli i paesi", "en": "BioNomen — choose countries"},
    "bn.countries.hint": {"it": "I paesi selezionati si sommano a quelli già scaricati.", "en": "The selected countries are added to the ones already downloaded."},
    "bn.countries.search": {"it": "Cerca paese…", "en": "Search country…"},
    "bn.cfg.title": {"it": "BioNomen — Configurazione", "en": "BioNomen — Configuration"},
    "bn.cfg.taxa": {"it": "Taxa da scaricare", "en": "Taxa to download"},
    "bn.cfg.not_downloaded": {"it": "— non scaricato", "en": "— not downloaded"},
    "bn.cfg.geo": {"it": "Copertura geografica", "en": "Geographic coverage"},
    "bn.cfg.geo_hint": {"it": "Insetti e piante contano milioni di specie in tutto il mondo. Limitandoli ad alcuni paesi il download passa da giorni a minuti. I paesi si possono aggiungere in seguito: i nuovi nomi si sommano a quelli già scaricati.", "en": "Insects and plants count millions of species worldwide. Limiting them to a few countries cuts the download from days to minutes. You can add countries later: new names are added to the ones already downloaded."},
    "bn.cfg.geo_ph": {"it": "vuoto = tutto il mondo (lento)", "en": "empty = whole world (slow)"},
    "bn.cfg.geo_tip": {"it": "Codici paese ISO separati da virgola, es: IT, FR, ES.\nVuoto = scarica tutte le specie del mondo.", "en": "ISO country codes separated by commas, e.g. IT, FR, ES.\nEmpty = download every species in the world."},
    "bn.cfg.choose": {"it": "Scegli…", "en": "Choose…"},
    "bn.cfg.already": {"it": "già scaricati: {list}", "en": "already downloaded: {list}"},
    "bn.cfg.dir": {"it": "Directory database", "en": "Database folder"},
    "bn.cfg.mode_dir": {"it": "Scegli directory…", "en": "Choose folder…"},
    "bn.cfg.n_photos": {"it": "({n} foto)", "en": "({n} photos)"},
    "bn.cfg.n_selected": {"it": "({n} selezionate)", "en": "({n} selected)"},
    "bn.cfg.options": {"it": "Opzioni", "en": "Options"},
    "bn.cfg.online": {"it": "Ricerca online (GBIF, Wikipedia, iNaturalist, Wikidata)", "en": "Online lookup (GBIF, Wikipedia, iNaturalist, Wikidata)"},
    "bn.cfg.lang": {"it": "Lingua nome comune:", "en": "Common name language:"},
    "bn.cfg.lang_auto": {"it": "Auto (segue interfaccia)", "en": "Auto (follows interface)"},
    "bn.cfg.pick_dir": {"it": "Seleziona directory database", "en": "Choose the database folder"},
    "bn.cfg.need_taxon": {"it": "Seleziona almeno un taxon.", "en": "Select at least one taxon."},
    "bn.cfg.bad_codes": {"it": "Codici paese non validi per {taxon}: {codes}.\n\nUsare i codici ISO a due lettere (es. IT, FR, ES) o il bottone «Scegli…».", "en": "Invalid country codes for {taxon}: {codes}.\n\nUse two-letter ISO codes (e.g. IT, FR, ES) or the «Choose…» button."},
    "bn.cfg.n_species": {"it": "{n} specie", "en": "{n} species"},
    "bn.world.title": {"it": "BioNomen — download mondiale", "en": "BioNomen — worldwide download"},
    "bn.world.text": {"it": "Stai per scaricare tutte le specie del mondo per:\n\n{names}\n\nÈ un'operazione molto lunga, e la maggior parte di queste specie non ha un nome comune in nessuna lingua.\n\nIndicando uno o più paesi in «Copertura geografica» il download richiede una frazione del tempo (es. Insecta in Italia: 24.698 specie invece di 1.105.104), e i paesi si possono aggiungere in seguito.\n\nProcedere comunque con il download mondiale?", "en": "You are about to download every species in the world for:\n\n{names}\n\nIt takes a very long time, and most of these species have no common name in any language.\n\nIf you enter one or more countries in «Geographic coverage» the download takes a fraction of the time (e.g. Insecta in Italy: 24,698 species instead of 1,105,104), and you can add countries later.\n\nGo ahead with the worldwide download anyway?"},
    "bn.world.yes": {"it": "Scarica tutto il mondo", "en": "Download the whole world"},
    "bn.world.back": {"it": "Torna indietro", "en": "Go back"},
    "bn.time.many_hours": {"it": "molte ore", "en": "many hours"},
    "bn.time.days": {"it": "{n} giorni", "en": "{n} days"},
    "bn.time.hours": {"it": "{n} ore", "en": "{n} hours"},
    "bn.time.minutes": {"it": "{n} minuti", "en": "{n} minutes"},
    "bn.run.title": {"it": "BioNomen — elaborazione", "en": "BioNomen — processing"},
    "bn.run.header": {"it": "🔤 BioNomen — elaborazione in corso", "en": "🔤 BioNomen — processing"},
    "bn.run.stop": {"it": "⏹ Interrompi", "en": "⏹ Stop"},
    "bn.run.stopping": {"it": "Interruzione in corso...", "en": "Stopping..."},
    "bn.run.running": {"it": "Elaborazione in corso...", "en": "Processing..."},
    "bn.run.summary": {"it": "Completate {total}  ✓ {matched} con nome  ✗ {not_matched} senza", "en": "Done {total}  ✓ {matched} with a name  ✗ {not_matched} without"},
    "bn.run.done": {"it": "Elaborazione completata.", "en": "Processing complete."},
    "bn.run.error": {"it": "Errore: {e}", "en": "Error: {e}"},
    "bn.taxon.aves": {"it": "Aves (Uccelli)", "en": "Aves (Birds)"},
    "bn.taxon.mammalia": {"it": "Mammalia (Mammiferi)", "en": "Mammalia (Mammals)"},
    "bn.taxon.reptilia": {"it": "Reptilia (Rettili)", "en": "Reptilia (Reptiles)"},
    "bn.taxon.amphibia": {"it": "Amphibia (Anfibi)", "en": "Amphibia (Amphibians)"},
    "bn.taxon.insecta": {"it": "Insecta (Insetti)", "en": "Insecta (Insects)"},
    "bn.taxon.plantae": {"it": "Plantae (Piante)", "en": "Plantae (Plants)"},
    # ── GeoSpecies: voci mancanti ─────────────────────────────────────────────
    "gs.n_cells": {"it": "{name}  ({n} celle)", "en": "{name}  ({n} cells)"},
    "gs.download_aborted": {"it": "⚠ Download interrotto.", "en": "⚠ Download stopped."},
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
