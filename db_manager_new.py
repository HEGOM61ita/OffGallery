# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2024-2026 Michele Mulè <hegomm@gmail.com>
"""
Database Manager - Schema definitivo con campi separati
Versione pulita senza migrazioni - richiede database ricreato da zero
SPLIT: tags = solo tag umani, llm_tags = solo tag generati da LLM, bioclip_taxonomy separato per tassonomia BioCLIP
"""

import os
import sqlite3
import threading
import logging
import json
import pickle
import numpy as np
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any

logger = logging.getLogger(__name__)

# Impronte visive: di queste conta anche la DIMENSIONE, perche' una generata
# da un modello precedente non e' confrontabile e va rigenerata.
# In byte: 4 per ogni valore float32.
#   clip_embedding   1152 valori (SigLIP so400m)  -> 4608 byte
#                    768 valori era il vecchio CLIP ViT-L/14, non piu' in uso
#   dinov2_embedding  768 valori (DINOv2 base)    -> 3072 byte
# ⚠️ Cambiando modello questi numeri vanno aggiornati a mano: un valore
# sbagliato farebbe risultare TUTTE le foto da rielaborare.
_CAMPI_EMBEDDING = {
    'clip_embedding':   1152 * 4,
    'dinov2_embedding':  768 * 4,
}

class DatabaseManager:
    """Gestore database con schema completo XMP Lightroom e tags unificati"""
    
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.conn = None
        self._local = threading.local()  # cursore per-thread: ogni thread ottiene il suo
        self.init_database()
    
    def init_database(self):
        """Inizializza database con schema completo"""
        try:
            # check_same_thread=False: la connessione è condivisa tra thread.
            # Il cursore è thread-local (property 'cursor'): ogni thread che accede
            # a self.cursor ottiene il proprio cursore, evitando ProgrammingError.
            self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA synchronous=NORMAL")
            self.conn.execute("PRAGMA wal_autocheckpoint=0")  # disabilita checkpoint automatico
            self.create_tables()
            
        except Exception as e:
            logger.error(f"Errore inizializzazione database: {e}")
            raise

    @property
    def cursor(self):
        """Cursore SQLite thread-local: ogni thread ottiene il proprio cursore
        sulla connessione condivisa. Evita ProgrammingError 'object created in
        thread X used in thread Y' senza richiedere una connessione per thread."""
        if not hasattr(self._local, '_cursor') or self._local._cursor is None:
            self._local._cursor = self.conn.cursor()
        return self._local._cursor

    def create_tables(self):
        """Crea schema tabelle con supporto completo XMP Lightroom"""
        
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS images (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                filename TEXT NOT NULL,
                filepath TEXT NOT NULL,
                file_size INTEGER,
                file_format TEXT,
                file_hash TEXT UNIQUE,
                
                -- ===== RAW INFO =====
                is_raw BOOLEAN,                -- True se file RAW
                raw_format TEXT,               -- Estensione RAW: orf, cr2, nef, arw
                raw_info TEXT,                 -- JSON con info RAW processing
                
                -- ===== DIMENSIONI =====
                width INTEGER,
                height INTEGER,
                aspect_ratio REAL,
                megapixels REAL,
                
                -- ===== EXIF FOTOGRAFICI BASE =====
                camera_make TEXT,
                camera_model TEXT,
                lens_model TEXT,
                focal_length REAL,
                focal_length_35mm REAL,
                aperture REAL,
                shutter_speed TEXT,
                shutter_speed_decimal REAL,
                iso INTEGER,
                
                -- ===== EXIF AVANZATI =====
                exposure_mode TEXT,
                exposure_bias REAL,
                metering_mode TEXT,
                white_balance TEXT,
                flash_used BOOLEAN,
                flash_mode TEXT,
                color_space TEXT,
                orientation INTEGER,
                focus_distance REAL,           -- Distanza di messa a fuoco in metri (NULL = non disponibile, -1 = Infinity)
                drive_mode TEXT,               -- Modalità scatto normalizzata: single|continuous|bracketing|timer|silent

                -- ===== DATE =====
                datetime_original TEXT,
                datetime_digitized TEXT,
                datetime_modified TEXT,
                
                -- ===== GPS BASE =====
                gps_latitude REAL,
                gps_longitude REAL,
                gps_altitude REAL,
                gps_direction REAL,
                
                -- ===== METADATA AUTORE =====
                artist TEXT,
                copyright TEXT,
                software TEXT,
                
                -- ===== XMP LIGHTROOM COMPLETI =====
                title TEXT,                    -- Lightroom Title
                description TEXT,              -- Unified description field
                lr_rating INTEGER,             -- Rating stelle (1-5) 
                color_label TEXT,              -- Color Label Lightroom
                lr_instructions TEXT,          -- Instructions speciali
                
                -- ===== GPS ESTESO =====
                gps_city TEXT,                 -- Città GPS
                gps_state TEXT,                -- Stato/Provincia GPS  
                gps_country TEXT,              -- Paese GPS
                gps_location TEXT,             -- Location/SubLocation GPS
                
                -- ===== EXIF COMPLETO GREZZO =====
                exif_json TEXT,
                
                -- ===== EMBEDDING =====
                clip_embedding BLOB,
                dinov2_embedding BLOB,
                aesthetic_score REAL,
                technical_score REAL,
                is_monochrome BOOLEAN DEFAULT 0,  -- Rilevamento automatico B/N
                
                -- ===== TAGGING =====
                tags TEXT,                     -- Tag umani (da XMP preesistente, JSON array)
                llm_tags TEXT,                 -- Tag generati da LLM (JSON array, mai scritto dall'utente)
                bioclip_taxonomy TEXT,          -- Tassonomia BioCLIP completa JSON [kingdom,phylum,class,order,family,genus,species]
                geo_hierarchy TEXT,             -- Gerarchia geografica 'GeOFF|Continent|Country|Region|City'
                
                -- ===== LLM VISION =====
                ai_description_hash TEXT,
                model_used TEXT,
                
                -- ===== PROCESSING INFO =====
                processed_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                processing_time REAL,
                embedding_generated BOOLEAN DEFAULT 0,
                llm_generated BOOLEAN DEFAULT 0,
                success BOOLEAN DEFAULT 1,
                error_message TEXT,
                app_version TEXT,
                
                -- ===== SYNC STATE =====
                sync_state TEXT DEFAULT 'pending',
                last_xmp_mtime DATETIME,
                last_sync_at DATETIME,
                last_sync_check_at DATETIME,
                last_import_mtime DATETIME
            )
        """)
        
        # Indici per performance
        indices = [
            "CREATE INDEX IF NOT EXISTS idx_filename ON images(filename)",
            # Indice case-insensitive: serve a filepath_exists, che cerca per
            # nome con COLLATE NOCASE (l'indice binario sopra non è usabile)
            "CREATE INDEX IF NOT EXISTS idx_filename_nocase ON images(filename COLLATE NOCASE)",
            "CREATE INDEX IF NOT EXISTS idx_file_hash ON images(file_hash)",
            "CREATE INDEX IF NOT EXISTS idx_camera_model ON images(camera_model)",
            "CREATE INDEX IF NOT EXISTS idx_datetime_original ON images(datetime_original)",
            "CREATE INDEX IF NOT EXISTS idx_focal_length ON images(focal_length)",
            "CREATE INDEX IF NOT EXISTS idx_iso ON images(iso)",
            "CREATE INDEX IF NOT EXISTS idx_gps_lat ON images(gps_latitude)",
            "CREATE INDEX IF NOT EXISTS idx_gps_lon ON images(gps_longitude)",
            "CREATE INDEX IF NOT EXISTS idx_aesthetic_score ON images(aesthetic_score)",
            "CREATE INDEX IF NOT EXISTS idx_technical_score ON images(technical_score)",
            "CREATE INDEX IF NOT EXISTS idx_is_monochrome ON images(is_monochrome)",
            "CREATE INDEX IF NOT EXISTS idx_embedding_generated ON images(embedding_generated)",
            "CREATE INDEX IF NOT EXISTS idx_processed_date ON images(processed_date)",
            "CREATE INDEX IF NOT EXISTS idx_tags ON images(tags)",
            "CREATE INDEX IF NOT EXISTS idx_lr_rating ON images(lr_rating)",
        ]
        
        for index_sql in indices:
            self.cursor.execute(index_sql)

        # Migrazione: aggiunge colonna gps_modified se non presente (plugin geonames)
        # 0/NULL = GPS nativo EXIF, 1 = coordinate modificate manualmente da gallery
        try:
            self.cursor.execute("ALTER TABLE images ADD COLUMN gps_modified INTEGER DEFAULT 0")
        except Exception:
            pass  # colonna già presente

        # Migrazione: aggiunge colonna llm_tags se non presente (separazione tag umani/AI)
        try:
            self.cursor.execute("ALTER TABLE images ADD COLUMN llm_tags TEXT")
        except Exception:
            pass  # colonna già presente

        # Migrazione: aggiunge colonna focus_distance se non presente
        try:
            self.cursor.execute("ALTER TABLE images ADD COLUMN focus_distance REAL")
        except Exception:
            pass  # colonna già presente

        # Migrazione: aggiunge colonna drive_mode se non presente
        try:
            self.cursor.execute("ALTER TABLE images ADD COLUMN drive_mode TEXT")
        except Exception:
            pass  # colonna già presente

        # Migrazione: rimuove UNIQUE constraint da filename (file_hash è la chiave univoca)
        # SQLite non supporta DROP CONSTRAINT → ricrea la tabella senza il vincolo
        row = self.conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='images'"
        ).fetchone()
        if row and 'filename TEXT UNIQUE' in row[0]:
            logger.info("Migrazione DB: rimozione UNIQUE su filename (file_hash è la chiave)")
            self.conn.execute("PRAGMA foreign_keys=OFF")
            self.conn.execute("ALTER TABLE images RENAME TO _images_old")
            self.conn.execute("""
                CREATE TABLE images (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    filename TEXT NOT NULL,
                    filepath TEXT NOT NULL,
                    file_size INTEGER,
                    file_format TEXT,
                    file_hash TEXT UNIQUE,
                    is_raw BOOLEAN,
                    raw_format TEXT,
                    raw_info TEXT,
                    width INTEGER,
                    height INTEGER,
                    aspect_ratio REAL,
                    megapixels REAL,
                    camera_make TEXT,
                    camera_model TEXT,
                    lens_model TEXT,
                    focal_length REAL,
                    focal_length_35mm REAL,
                    aperture REAL,
                    shutter_speed TEXT,
                    shutter_speed_decimal REAL,
                    iso INTEGER,
                    exposure_mode TEXT,
                    exposure_bias REAL,
                    metering_mode TEXT,
                    white_balance TEXT,
                    flash_used BOOLEAN,
                    flash_mode TEXT,
                    color_space TEXT,
                    orientation INTEGER,
                    focus_distance REAL,
                    drive_mode TEXT,
                    datetime_original TEXT,
                    datetime_digitized TEXT,
                    datetime_modified TEXT,
                    gps_latitude REAL,
                    gps_longitude REAL,
                    gps_altitude REAL,
                    gps_direction REAL,
                    artist TEXT,
                    copyright TEXT,
                    software TEXT,
                    title TEXT,
                    description TEXT,
                    lr_rating INTEGER,
                    color_label TEXT,
                    lr_instructions TEXT,
                    gps_city TEXT,
                    gps_state TEXT,
                    gps_country TEXT,
                    gps_location TEXT,
                    exif_json TEXT,
                    clip_embedding BLOB,
                    dinov2_embedding BLOB,
                    aesthetic_score REAL,
                    technical_score REAL,
                    is_monochrome BOOLEAN DEFAULT 0,
                    tags TEXT,
                    llm_tags TEXT,
                    bioclip_taxonomy TEXT,
                    geo_hierarchy TEXT,
                    ai_description_hash TEXT,
                    model_used TEXT,
                    processed_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    processing_time REAL,
                    embedding_generated BOOLEAN DEFAULT 0,
                    llm_generated BOOLEAN DEFAULT 0,
                    success BOOLEAN DEFAULT 1,
                    error_message TEXT,
                    app_version TEXT,
                    sync_state TEXT DEFAULT 'pending',
                    last_xmp_mtime DATETIME,
                    last_sync_at DATETIME,
                    last_sync_check_at DATETIME,
                    last_import_mtime DATETIME,
                    gps_modified INTEGER DEFAULT 0
                )
            """)
            # Copia per nome colonna: evita disallineamenti dovuti all'ordine delle ALTER TABLE
            old_cols = {r[1] for r in self.conn.execute("PRAGMA table_info(_images_old)").fetchall()}
            new_cols = [r[1] for r in self.conn.execute("PRAGMA table_info(images)").fetchall()]
            shared = [c for c in new_cols if c in old_cols]
            col_list = ", ".join(shared)
            self.conn.execute(f"INSERT INTO images ({col_list}) SELECT {col_list} FROM _images_old")
            self.conn.execute("DROP TABLE _images_old")
            self.conn.execute("PRAGMA foreign_keys=ON")
            for idx_sql in [
                "CREATE INDEX IF NOT EXISTS idx_filename ON images(filename)",
                "CREATE INDEX IF NOT EXISTS idx_filename_nocase ON images(filename COLLATE NOCASE)",
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_file_hash ON images(file_hash)",
                "CREATE INDEX IF NOT EXISTS idx_camera_model ON images(camera_model)",
                "CREATE INDEX IF NOT EXISTS idx_datetime_original ON images(datetime_original)",
                "CREATE INDEX IF NOT EXISTS idx_focal_length ON images(focal_length)",
                "CREATE INDEX IF NOT EXISTS idx_iso ON images(iso)",
                "CREATE INDEX IF NOT EXISTS idx_gps_lat ON images(gps_latitude)",
                "CREATE INDEX IF NOT EXISTS idx_gps_lon ON images(gps_longitude)",
                "CREATE INDEX IF NOT EXISTS idx_aesthetic_score ON images(aesthetic_score)",
                "CREATE INDEX IF NOT EXISTS idx_technical_score ON images(technical_score)",
                "CREATE INDEX IF NOT EXISTS idx_is_monochrome ON images(is_monochrome)",
                "CREATE INDEX IF NOT EXISTS idx_embedding_generated ON images(embedding_generated)",
                "CREATE INDEX IF NOT EXISTS idx_processed_date ON images(processed_date)",
                "CREATE INDEX IF NOT EXISTS idx_tags ON images(tags)",
                "CREATE INDEX IF NOT EXISTS idx_lr_rating ON images(lr_rating)",
            ]:
                self.conn.execute(idx_sql)
            logger.info("Migrazione DB completata: filename non è più UNIQUE")

        self.conn.commit()
        # NOTA: la migrazione dei percorsi (utils/path_migration) NON viene
        # eseguita qui. Richiede una scelta dell'utente sul backup, e questa
        # classe è usata anche da thread e script senza interfaccia: la
        # chiama main_window all'avvio, dove si può aprire una finestra.
        logger.info(f"Database schema completo inizializzato: {self.db_path}")
    
    def insert_image(self, image_data: Dict[str, Any]) -> Optional[int]:
        """
        Inserisci nuova immagine con supporto completo XMP Lightroom
        
        Returns:
            int: ID del record inserito o None se errore
        """
        try:
            # Prepara embedding per storage
            clip_blob = self._serialize_embedding(image_data.get('clip_embedding'))
            dinov2_blob = self._serialize_embedding(image_data.get('dinov2_embedding'))
            
            self.cursor.execute("""
                INSERT INTO images (
                    filename, filepath, file_size, file_format, file_hash,
                    is_raw, raw_format, raw_info,
                    width, height, aspect_ratio, megapixels,
                    camera_make, camera_model, lens_model,
                    focal_length, focal_length_35mm, aperture,
                    shutter_speed, shutter_speed_decimal, iso,
                    exposure_mode, exposure_bias, metering_mode,
                    white_balance, flash_used, flash_mode,
                    color_space, orientation, focus_distance, drive_mode,
                    datetime_original, datetime_digitized, datetime_modified,
                    gps_latitude, gps_longitude, gps_altitude, gps_direction,
                    artist, copyright, software,
                    title, description, lr_rating, color_label, lr_instructions,
                    gps_city, gps_state, gps_country, gps_location,
                    exif_json,
                    clip_embedding, dinov2_embedding, aesthetic_score, technical_score, is_monochrome,
                    tags, llm_tags, bioclip_taxonomy, geo_hierarchy,
                    ai_description_hash, model_used,
                    processing_time, embedding_generated, llm_generated, success, error_message, app_version,
                    sync_state, last_xmp_mtime, last_sync_at, last_sync_check_at, last_import_mtime, processed_date
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                # File base
                image_data.get('filename'),
                image_data.get('filepath'),
                image_data.get('file_size'),
                image_data.get('file_format'),
                image_data.get('file_hash'),
                
                
                image_data.get('is_raw', False),
                image_data.get('raw_format'),
                image_data.get('raw_info'),
                
                # Dimensioni
                image_data.get('width'),
                image_data.get('height'),
                image_data.get('aspect_ratio'),
                image_data.get('megapixels'),
                
                # EXIF base - CORRETTO: prende i dati dal dizionario principale
                image_data.get('camera_make'),
                image_data.get('camera_model'),
                image_data.get('lens_model'),
                image_data.get('focal_length'),
                image_data.get('focal_length_35mm'),
                image_data.get('aperture'),
                image_data.get('shutter_speed'),
                image_data.get('shutter_speed_decimal'),
                image_data.get('iso'),
                
                # EXIF avanzati - CORRETTO
                image_data.get('exposure_mode'),
                image_data.get('exposure_bias'),
                image_data.get('metering_mode'),
                image_data.get('white_balance'),
                image_data.get('flash_used'),
                image_data.get('flash_mode'),
                image_data.get('color_space'),
                image_data.get('orientation'),
                image_data.get('focus_distance'),
                image_data.get('drive_mode'),

                # Date - CORRETTO
                image_data.get('datetime_original'),
                image_data.get('datetime_digitized'),
                image_data.get('datetime_modified'),
                
                # GPS base - CORRETTO  
                image_data.get('gps_latitude'),
                image_data.get('gps_longitude'),
                image_data.get('gps_altitude'),
                image_data.get('gps_direction'),
                
                # Metadata autore - CORRETTO
                image_data.get('artist'),
                image_data.get('copyright'),
                image_data.get('software'),
                
                # ===== XMP LIGHTROOM COMPLETI =====
                image_data.get('title'),                    # Lightroom Title
                image_data.get('description'),              # Unified description
                image_data.get('lr_rating'),                # Rating stelle
                image_data.get('color_label'),              # Color Label
                image_data.get('lr_instructions'),          # Instructions
                
                # GPS esteso
                image_data.get('gps_city'),
                image_data.get('gps_state'),
                image_data.get('gps_country'),
                image_data.get('gps_location'),
                
                # EXIF completo
                image_data.get('exif_json'),
                
                # Embedding
                clip_blob,
                dinov2_blob,
                image_data.get('aesthetic_score'),
                image_data.get('technical_score'),
                image_data.get('is_monochrome', 0),  # Campo aggiunto
                
                # Tag umani (JSON)
                image_data.get('tags'),
                # Tag LLM (JSON)
                image_data.get('llm_tags'),
                # Tassonomia BioCLIP completa (JSON)
                image_data.get('bioclip_taxonomy'),
                # Gerarchia geografica
                image_data.get('geo_hierarchy'),

                # LLM
                image_data.get('ai_description_hash'),
                image_data.get('model_used'),
                image_data.get('processing_time'),
                
                # Processing info
                image_data.get('embedding_generated', False),
                image_data.get('llm_generated', False),
                image_data.get('success', True),
                image_data.get('error_message'),
                image_data.get('app_version', '1.0'),
                
                # Sync state  
                'pending',
                None,  # last_xmp_mtime
                None,  # last_sync_at
                None,  # last_sync_check_at
                None,  # last_import_mtime
                datetime.now().isoformat()
            ))
            
            image_id = self.cursor.lastrowid
            self.conn.commit()
            
            logger.debug(f"Immagine inserita: {image_data.get('filename')} (ID: {image_id})")
            return image_id
            
        except Exception as e:
            logger.error(f"Errore insert_image: {e}", exc_info=True)
            raise  # Propaga l'eccezione al chiamante per diagnostica dettagliata

    def _serialize_embedding(self, embedding) -> Optional[bytes]:
        """Serializza embedding numpy come raw float32 bytes per storage database"""
        if embedding is None:
            return None
        if isinstance(embedding, np.ndarray):
            return embedding.astype(np.float32).tobytes()
        return None
    
    def _deserialize_embedding(self, embedding_blob) -> Optional[np.ndarray]:
        """Deserializza embedding dal database (raw float32 bytes o pickle legacy)"""
        if embedding_blob is None:
            return None
        try:
            if isinstance(embedding_blob, bytes):
                # Pickle protocol 2-5: header \x80 + byte protocollo (0x02-0x05)
                if len(embedding_blob) >= 2 and embedding_blob[0] == 0x80 and embedding_blob[1] in (2, 3, 4, 5):
                    return pickle.loads(embedding_blob)
                # Raw float32 bytes: qualsiasi dimensione multipla di 4
                if len(embedding_blob) >= 4 and len(embedding_blob) % 4 == 0:
                    return np.frombuffer(embedding_blob, dtype=np.float32).copy()
            return None
        except Exception as e:
            logger.debug(f"Errore deserializzazione embedding: {e}")
            return None
    
    def get_image_by_filepath(self, filepath):
        """Recupera record immagine per filepath completo.

        Come filepath_exists, ripiega sulla forma risolta del percorso: senza,
        su unità di rete mappate il record esiste ma non viene trovato.
        """
        try:
            self.cursor.execute("SELECT * FROM images WHERE filepath = ?", (str(filepath),))
            result = self.cursor.fetchone()

            if result is None:
                try:
                    risolto = str(Path(str(filepath)).resolve())
                except Exception:
                    risolto = str(filepath)
                if risolto != str(filepath):
                    self.cursor.execute(
                        "SELECT * FROM images WHERE filepath = ?", (risolto,))
                    result = self.cursor.fetchone()

            if result:
                columns = [description[0] for description in self.cursor.description]
                return dict(zip(columns, result))
            return None

        except Exception as e:
            logger.error(f"Errore get_image_by_filepath: {e}")
            return None
    
    def image_exists(self, file_hash):
        """Verifica se immagine è già presente tramite hash. Se hash è None restituisce False."""
        if not file_hash:
            return False
        try:
            self.cursor.execute("SELECT id FROM images WHERE file_hash = ?", (file_hash,))
            return self.cursor.fetchone() is not None
        except Exception as e:
            logger.error(f"Errore image_exists: {e}")
            return False

    @staticmethod
    def _norm_path(filepath) -> str:
        """Forma canonica di un percorso per confronti fra DB e disco.

        Serve perché la stessa immagine può presentarsi con scritture diverse:
        separatori '\\' o '/', maiuscole/minuscole (su Windows il filesystem non
        le distingue), e soprattutto unità di rete mappate — 'Z:\\Foto\\x.jpg' e
        '\\\\NAS\\Foto\\x.jpg' sono lo stesso file. Un confronto testuale grezzo
        le vede diverse e fa risultare "nuove" immagini già catalogate.
        """
        s = str(filepath).replace('\\', '/').rstrip('/')
        return s.lower()

    def filepath_exists(self, filepath: str) -> bool:
        """Verifica se un'immagine con questo filepath è già presente nel DB.

        Confronta prima per uguaglianza esatta (indicizzata, il caso normale) e
        solo in caso di esito negativo ripiega su un confronto normalizzato.
        Il ripiego serve ai percorsi di rete: la scrittura usa
        image_path.resolve(), che su un'unità mappata restituisce la forma UNC
        del server, mentre la ricerca riceve il percorso come l'utente l'ha
        scelto (Z:\\...). Le due stringhe non coincidono e la modalità
        "Solo nuove immagini" rielaborava l'intera cartella — segnalato da Raul
        il 13/08/2026 su Z:\\ben_Foto\\Farfalle\\edit: 31 immagini rielaborate
        invece di 5, mentre i plugin ne vedevano correttamente 5.
        """
        if not filepath:
            return False
        try:
            self.cursor.execute("SELECT id FROM images WHERE filepath = ?", (str(filepath),))
            if self.cursor.fetchone() is not None:
                return True

            # Secondo tentativo: stessa trasformazione usata in scrittura.
            # È questa a coprire le unità di rete mappate, dove resolve()
            # converte 'Z:\\...' nella forma UNC '\\\\NAS\\...' che sta nel DB.
            try:
                risolto = str(Path(str(filepath)).resolve())
            except Exception:
                risolto = str(filepath)
            if risolto != str(filepath):
                self.cursor.execute(
                    "SELECT id FROM images WHERE filepath = ?", (risolto,))
                if self.cursor.fetchone() is not None:
                    return True

            # Terzo tentativo: confronto sulla forma canonica, ristretto alle
            # righe con lo stesso nome file — così si copre anche il caso
            # inverso (DB scritto con la lettera di unità, ricerca in UNC) e le
            # differenze di separatori o maiuscole, senza scandire la tabella.
            nome = Path(str(filepath)).name
            if not nome:
                return False
            # COLLATE NOCASE: su Windows il filesystem non distingue le
            # maiuscole, quindi 'P5070221.JPG' e 'p5070221.jpg' sono lo stesso
            # file e devono entrambi entrare fra i candidati.
            self.cursor.execute(
                "SELECT filepath FROM images WHERE filename = ? COLLATE NOCASE",
                (nome,))
            righe = self.cursor.fetchall()
            if not righe:
                return False
            attesi = {self._norm_path(filepath), self._norm_path(risolto)}
            for (fp_db,) in righe:
                if fp_db and self._norm_path(fp_db) in attesi:
                    return True
            return False
        except Exception as e:
            logger.error(f"Errore filepath_exists: {e}")
            return False

    def is_at_other_path(self, file_hash, filepath) -> bool:
        """True se la foto con questa impronta è in archivio con un ALTRO percorso.

        È una copia oppure una foto spostata: da qui non si può sapere quale delle due.
        Lo stesso posto scritto in modo diverso (unità mappata e percorso di rete,
        maiuscole su Windows e Mac, percorso relativo) non conta come altro percorso.
        """
        try:
            self.cursor.execute("SELECT filepath FROM images WHERE file_hash = ?", (file_hash,))
            riga = self.cursor.fetchone()
            if not riga or not riga[0]:
                return False
            in_archivio, qui = str(Path(riga[0]).resolve()), str(Path(filepath).resolve())
            if os.path.normcase(in_archivio) == os.path.normcase(qui):
                return False
            # Mac: il disco di solito ignora le maiuscole, ma normcase() no
            if in_archivio.lower() == qui.lower() and os.path.exists(in_archivio):
                return not os.path.samefile(in_archivio, qui)
            return True
        except Exception as e:
            logger.error(f"Errore is_at_other_path: {e}", exc_info=True)
            return True     # nel dubbio la scheda non si tocca

    def adopt_changed_file(self, filepath, new_hash) -> bool:
        """Il file di una foto già in archivio è cambiato: aggiorna l'impronta della sua riga.

        Un JPEG in cui vengono scritti i metadati cambia impronta. Cercandolo solo
        per impronta risultava nuovo e finiva in archivio una seconda volta, con lo
        stesso percorso. La foto è il suo percorso: la riga resta una, con i suoi dati.

        Returns:
            bool: True se la foto c'era già e ora ha la nuova impronta
        """
        if not filepath or not new_hash:
            return False
        try:
            # normcase, non _norm_path: su Linux 'Foto.jpg' e 'foto.jpg' sono due file diversi
            atteso = os.path.normcase(str(filepath))
            self.cursor.execute(
                "SELECT id, filepath FROM images WHERE filename = ? COLLATE NOCASE ORDER BY id",
                (Path(str(filepath)).name,))
            for image_id, fp_db in self.cursor.fetchall():
                if fp_db and os.path.normcase(fp_db) == atteso:
                    self.cursor.execute(
                        "UPDATE images SET file_hash = ? WHERE id = ?", (new_hash, image_id))
                    self.conn.commit()
                    return True
            return False
        except Exception as e:
            logger.error(f"Errore adopt_changed_file: {e}", exc_info=True)
            return False

    def get_ai_fields_status(self, file_hash):
        """Ritorna dict con True/False per ogni campo AI già popolato.
        Usato dai thread modello per decidere se sovrascrivere."""
        try:
            self.cursor.execute(
                "SELECT clip_embedding, dinov2_embedding, bioclip_taxonomy, "
                "aesthetic_score, technical_score, tags, llm_tags, description, title "
                "FROM images WHERE file_hash = ?", (file_hash,))
            row = self.cursor.fetchone()
            if not row:
                return {}
            return {
                'clip_embedding': row[0] is not None,
                'dinov2_embedding': row[1] is not None,
                'bioclip_taxonomy': row[2] is not None and row[2] != '',
                'aesthetic_score': row[3] is not None,
                'technical_score': row[4] is not None,
                'tags': row[5] is not None and row[5] not in ('', '[]'),
                'llm_tags': row[6] is not None and row[6] not in ('', '[]'),
                'description': row[7] is not None and row[7] != '',
                'title': row[8] is not None and row[8] != '',
            }
        except Exception as e:
            logger.error(f"Errore get_ai_fields_status: {e}")
            return {}

    def get_fields_presence_bulk(self, filepaths, fields):
        """Bulk check: per ogni filepath già in DB ritorna {filepath: {field: bool}}.
        Solo i filepath presenti in DB compaiono nel risultato.
        I field non presenti nello schema vengono ignorati silenziosamente.
        Esegue query in batch da 500 per rispettare il limite variabili SQLite.
        """
        if not filepaths or not fields:
            return {}
        try:
            schema_rows = self.cursor.execute("PRAGMA table_info(images)").fetchall()
            existing_cols = {row[1] for row in schema_rows}
        except Exception:
            existing_cols = set()

        valid_fields = [f for f in fields if f in existing_cols]
        fpaths_list = list(filepaths)
        result = {}

        _attesi = _CAMPI_EMBEDDING

        # Su unità di rete mappate il DB contiene la forma risolta (UNC) mentre
        # qui arrivano i percorsi come li vede l'utente (Z:\...): si interroga
        # con entrambe le scritture e si riporta il risultato sulla chiave
        # originale, che è quella con cui il chiamante farà il confronto.
        _orig_per_risolto = {}
        for _p in fpaths_list:
            try:
                _r = str(Path(str(_p)).resolve())
            except Exception:
                _r = str(_p)
            if _r != str(_p):
                _orig_per_risolto[_r] = str(_p)

        # Il percorso che torna dal DB puo' differire per maiuscole da quello
        # richiesto: il chiamante confronta sulla propria forma, quindi il
        # risultato va riportato su quella.
        _per_confronto = {str(_p).lower(): str(_p) for _p in fpaths_list}
        for _r, _o in _orig_per_risolto.items():
            _per_confronto.setdefault(str(_r).lower(), _o)

        def _risolvi_chiave(dal_db):
            """Riporta il percorso letto dal DB alla forma usata dal chiamante."""
            if dal_db in _orig_per_risolto:
                return _orig_per_risolto[dal_db]
            return _per_confronto.get(str(dal_db).lower(), dal_db)

        try:
            _da_cercare = fpaths_list + list(_orig_per_risolto.keys())
            for i in range(0, len(_da_cercare), 500):
                batch = _da_cercare[i:i + 500]
                placeholders = ','.join('?' * len(batch))
                if valid_fields:
                    cols = ', '.join(valid_fields)
                    # COLLATE NOCASE: su Windows 'D:\\foto' e 'd:\\foto' sono lo
                    # stesso file, ma un IN normale li considera diversi e
                    # l'immagine risulta nuova. E' cosi' che il 29/05/2026 sono
                    # nate 36 righe doppie nella cartella INPUT: la scansione
                    # produce 'D:' maiuscolo, il DB conteneva 'd:' minuscolo.
                    # filepath_exists (modalita' "solo nuove") lo gestiva gia';
                    # questa strada, usata da "rielabora tutte", no.
                    # Degli embedding si legge la LUNGHEZZA, non il contenuto:
                    # serve a riconoscere le impronte generate da un modello
                    # precedente (768 valori del vecchio CLIP contro i 1152 di
                    # SigLIP), che vanno rifatte. Costa anche meno: 43 ms invece
                    # di 48 su 500 righe, senza trasferire i blob.
                    _sel = ', '.join(
                        f"LENGTH({f})" if f in _CAMPI_EMBEDDING else f
                        for f in valid_fields
                    )
                    rows = self.cursor.execute(
                        f"SELECT filepath, {_sel} FROM images "
                        f"WHERE filepath COLLATE NOCASE IN ({placeholders})",
                        batch
                    ).fetchall()
                    for row in rows:
                        fpath = _risolvi_chiave(row[0])
                        presence = {}
                        for j, field in enumerate(valid_fields):
                            val = row[j + 1]
                            if field in _CAMPI_EMBEDDING:
                                # Un'impronta di dimensione diversa da quella
                                # attesa non e' utilizzabile: va rigenerata,
                                # quindi conta come assente.
                                atteso = _attesi.get(field)
                                presence[field] = bool(val) and (
                                    atteso is None or val == atteso
                                )
                            else:
                                presence[field] = val is not None and val not in ('', '[]')
                        result[fpath] = presence
                else:
                    rows = self.cursor.execute(
                        f"SELECT filepath FROM images "
                        f"WHERE filepath COLLATE NOCASE IN ({placeholders})",
                        batch
                    ).fetchall()
                    for row in rows:
                        result[_risolvi_chiave(row[0])] = {}
        except Exception as e:
            logger.error(f"Errore get_fields_presence_bulk: {e}")
            return {}
        return result

    def had_processing_errors(self, filepath: str) -> bool:
        """Restituisce True se l'immagine è nel DB ma ha avuto errori di processing."""
        if not filepath:
            return False
        try:
            # Passa da get_image_by_filepath per avere lo stesso ripiego sui
            # percorsi di rete: con la query diretta, su unità mappate il record
            # non veniva trovato e gli errori precedenti risultavano assenti.
            row = self.get_image_by_filepath(filepath)
            if row is None:
                return False
            return (row.get('success') == 0) or bool(row.get('error_message'))
        except Exception as e:
            logger.error(f"Errore had_processing_errors: {e}")
            return False

    def hash_exists(self, file_hash):
        """Verifica se hash file già presente (deduplicazione)"""
        if not file_hash:
            return False
        try:
            self.cursor.execute("SELECT id, filename FROM images WHERE file_hash = ?", (file_hash,))
            result = self.cursor.fetchone()
            if result:
                logger.info(f"File duplicato rilevato: hash={file_hash[:8]}... (originale: {result[1]})")
            return result is not None
        except Exception as e:
            logger.error(f"Errore hash_exists: {e}")
            return False
    
    def get_all_images(self):
        """Recupera tutte le immagini dal database"""
        try:
            self.cursor.execute("SELECT * FROM images ORDER BY processed_date DESC")
            results = self.cursor.fetchall()
            
            if results:
                columns = [description[0] for description in self.cursor.description]
                return [dict(zip(columns, row)) for row in results]
            return []
            
        except Exception as e:
            logger.error(f"Errore get_all_images: {e}")
            return []
    
    def get_stats(self):
        """Recupera statistiche database"""
        try:
            stats = {}
            
            # Conteggi base
            self.cursor.execute("SELECT COUNT(*) FROM images")
            stats['total_images'] = self.cursor.fetchone()[0]
            
            self.cursor.execute("SELECT COUNT(*) FROM images WHERE embedding_generated = 1")
            stats['with_embeddings'] = self.cursor.fetchone()[0]
            
            self.cursor.execute("SELECT COUNT(*) FROM images WHERE tags IS NOT NULL")
            stats['with_tags'] = self.cursor.fetchone()[0]
            
            return stats
            
        except Exception as e:
            logger.error(f"Errore get_stats: {e}")
            return {}
    
    
    def get_model_coverage(self) -> dict:
        """Conteggio per-modello in una sola query — veloce anche su 100k foto."""
        try:
            self.cursor.execute("""
                SELECT
                    COUNT(*)                                                    AS total,
                    COUNT(clip_embedding)                                       AS clip,
                    COUNT(dinov2_embedding)                                     AS dinov2,
                    COUNT(aesthetic_score)                                      AS aesthetic,
                    COUNT(technical_score)                                      AS technical,
                    COUNT(bioclip_taxonomy)                                     AS bioclip,
                    COUNT(CASE WHEN tags IS NOT NULL AND tags != '[]' THEN 1 END) AS tags,
                    COUNT(CASE WHEN llm_tags IS NOT NULL AND llm_tags != '[]' THEN 1 END) AS llm_tags,
                    COUNT(description)                                          AS description,
                    COUNT(title)                                                AS title
                FROM images
            """)
            row = self.cursor.fetchone()
            if row:
                cols = [d[0] for d in self.cursor.description]
                return dict(zip(cols, row))
            return {}
        except Exception as e:
            logger.error(f"Errore get_model_coverage: {e}")
            return {}

    def update_image_tags(self, image_id: int, tags: List[str]) -> bool:
        """Aggiorna tags per un'immagine specifica"""
        try:
            tags_json = json.dumps(tags) if tags else None
            self.cursor.execute(
                "UPDATE images SET tags = ? WHERE id = ?",
                (tags_json, image_id)
            )
            self.conn.commit()
            
            rows_affected = self.cursor.rowcount
            if rows_affected > 0:
                logger.info(f"Tags aggiornati per image_id {image_id}: {tags}")
                return True
            else:
                logger.warning(f"Nessuna immagine trovata con id {image_id}")
                return False
                
        except Exception as e:
            logger.error(f"Errore update_image_tags: {e}")
            self.conn.rollback()
            return False
    
    def update_llm_tags(self, image_id: int, tags: List[str]) -> bool:
        """Aggiorna tag LLM per un'immagine specifica"""
        try:
            tags_json = json.dumps(tags, ensure_ascii=False) if tags else None
            self.cursor.execute(
                "UPDATE images SET llm_tags = ? WHERE id = ?",
                (tags_json, image_id)
            )
            self.conn.commit()
            if self.cursor.rowcount > 0:
                logger.info(f"LLM tags aggiornati per image_id {image_id}: {tags}")
                return True
            else:
                logger.warning(f"Nessuna immagine trovata con id {image_id}")
                return False
        except Exception as e:
            logger.error(f"Errore update_llm_tags: {e}")
            self.conn.rollback()
            return False

    def update_bioclip_taxonomy(self, image_id: int, taxonomy: List[str]) -> bool:
        """Aggiorna tassonomia BioCLIP per un'immagine"""
        try:
            taxonomy_json = json.dumps(taxonomy) if taxonomy else None
            self.cursor.execute(
                "UPDATE images SET bioclip_taxonomy = ? WHERE id = ?",
                (taxonomy_json, image_id)
            )
            self.conn.commit()
            if self.cursor.rowcount > 0:
                logger.info(f"BioCLIP taxonomy aggiornata per image_id {image_id}")
                return True
            else:
                logger.warning(f"Nessuna immagine trovata con id {image_id}")
                return False
        except Exception as e:
            logger.error(f"Errore update_bioclip_taxonomy: {e}")
            self.conn.rollback()
            return False

    def get_bioclip_taxonomy(self, image_id: int) -> Optional[List[str]]:
        """Ottieni tassonomia BioCLIP per un'immagine"""
        try:
            self.cursor.execute(
                "SELECT bioclip_taxonomy FROM images WHERE id = ?",
                (image_id,)
            )
            result = self.cursor.fetchone()
            if result and result[0]:
                return json.loads(result[0])
            return None
        except Exception as e:
            logger.error(f"Errore get_bioclip_taxonomy: {e}")
            return None

    def update_geo_hierarchy(self, image_id: int, geo_hierarchy: str) -> bool:
        """Aggiorna gerarchia geografica per un'immagine"""
        try:
            self.cursor.execute(
                "UPDATE images SET geo_hierarchy = ? WHERE id = ?",
                (geo_hierarchy, image_id)
            )
            self.conn.commit()
            if self.cursor.rowcount > 0:
                logger.info(f"Geo hierarchy aggiornata per image_id {image_id}: {geo_hierarchy}")
                return True
            else:
                logger.warning(f"Nessuna immagine trovata con id {image_id}")
                return False
        except Exception as e:
            logger.error(f"Errore update_geo_hierarchy: {e}")
            self.conn.rollback()
            return False

    def get_geo_hierarchy(self, image_id: int) -> Optional[str]:
        """Ottieni gerarchia geografica per un'immagine"""
        try:
            self.cursor.execute(
                "SELECT geo_hierarchy FROM images WHERE id = ?",
                (image_id,)
            )
            result = self.cursor.fetchone()
            return result[0] if result and result[0] else None
        except Exception as e:
            logger.error(f"Errore get_geo_hierarchy: {e}")
            return None

    def update_image_description(self, image_id: int, description: str) -> bool:
        """Aggiorna descrizione per un'immagine specifica"""
        try:
            self.cursor.execute(
                "UPDATE images SET description = ? WHERE id = ?",
                (description, image_id)
            )
            self.conn.commit()
            
            rows_affected = self.cursor.rowcount
            if rows_affected > 0:
                logger.info(f"Descrizione aggiornata per image_id {image_id}: {description[:50]}...")
                return True
            else:
                logger.warning(f"Nessuna immagine trovata con id {image_id}")
                return False
                
        except Exception as e:
            logger.error(f"Errore update_image_description: {e}")
            self.conn.rollback()
            return False
    
    def update_image_title(self, image_id: int, title: str) -> bool:
        """Aggiorna title per un'immagine specifica"""
        try:
            self.cursor.execute(
                "UPDATE images SET title = ? WHERE id = ?",
                (title, image_id)
            )
            if self.cursor.rowcount > 0:
                self.conn.commit()
                logger.info(f"Title aggiornato per image_id {image_id}: {title}")
                return True
            else:
                logger.warning(f"Nessuna immagine trovata con id {image_id}")
                return False
        except Exception as e:
            logger.error(f"Errore update_image_title: {e}")
            self.conn.rollback()
            return False

    def update_title(self, image_id: int, title: str) -> bool:
        """Alias per update_image_title"""
        return self.update_image_title(image_id, title)
    
    def ensure_plugin_columns(self, manifest: dict) -> None:
        """Aggiunge le colonne richieste da un plugin se non esistono già."""
        for col in manifest.get('db_columns', []):
            try:
                self.cursor.execute(
                    f"ALTER TABLE images ADD COLUMN {col['name']} {col['type']}"
                )
                self.conn.commit()
                logger.info(f"Colonna plugin aggiunta: {col['name']} ({col['type']})")
            except sqlite3.OperationalError:
                pass  # colonna già presente

    def update_image_metadata(self, image_id: int, **kwargs) -> bool:
        """Aggiorna metadata multipli per un'immagine specifica"""
        try:
            if not kwargs:
                logger.warning("Nessun campo da aggiornare specificato")
                return False
            
            # Costruisci query dinamicamente
            fields = []
            values = []
            
            for field, value in kwargs.items():
                if field in ('tags', 'llm_tags') and isinstance(value, list):
                    fields.append(f"{field} = ?")
                    values.append(json.dumps(value))
                elif field in ('clip_embedding', 'dinov2_embedding'):
                    fields.append(f"{field} = ?")
                    values.append(self._serialize_embedding(value))
                else:
                    fields.append(f"{field} = ?")
                    values.append(value)
            
            values.append(image_id)  # Per la WHERE clause
            
            query = f"UPDATE images SET {', '.join(fields)} WHERE id = ?"
            self.cursor.execute(query, values)
            self.conn.commit()
            
            rows_affected = self.cursor.rowcount
            if rows_affected > 0:
                logger.info(f"Metadata aggiornati per image_id {image_id}: {list(kwargs.keys())}")
                return True
            else:
                logger.warning(f"Nessuna immagine trovata con id {image_id}")
                return False
                
        except Exception as e:
            logger.error(f"Errore update_image_metadata: {e}")
            self.conn.rollback()
            return False

    def delete_image(self, image_id: int) -> bool:
        """
        Elimina un'immagine dal database.
        NON elimina il file fisico, solo il record nel DB.

        Args:
            image_id: ID dell'immagine da eliminare

        Returns:
            True se eliminata con successo, False altrimenti
        """
        try:
            # Verifica che l'immagine esista
            self.cursor.execute("SELECT filename FROM images WHERE id = ?", (image_id,))
            result = self.cursor.fetchone()

            if not result:
                logger.warning(f"Nessuna immagine trovata con id {image_id}")
                return False

            filename = result[0]

            # Elimina il record
            self.cursor.execute("DELETE FROM images WHERE id = ?", (image_id,))
            self.conn.commit()

            rows_affected = self.cursor.rowcount
            if rows_affected > 0:
                logger.info(f"🗑️ Immagine eliminata dal DB: {filename} (id={image_id})")
                return True
            else:
                logger.warning(f"Eliminazione fallita per id {image_id}")
                return False

        except Exception as e:
            logger.error(f"Errore delete_image: {e}")
            self.conn.rollback()
            return False

    def delete_images(self, image_ids: List[int]) -> int:
        """
        Elimina multiple immagini dal database.

        Args:
            image_ids: Lista di ID delle immagini da eliminare

        Returns:
            Numero di immagini eliminate con successo
        """
        deleted_count = 0
        try:
            for image_id in image_ids:
                if self.delete_image(image_id):
                    deleted_count += 1
            return deleted_count
        except Exception as e:
            logger.error(f"Errore delete_images: {e}")
            return deleted_count
    
    # ═══════════════════════════════════════════════════════════════
    #                       ALIAS PER COMPATIBILITÀ
    # ═══════════════════════════════════════════════════════════════
    
    def update_image(self, file_hash: str, image_data: Dict[str, Any]) -> bool:
        """
        Aggiorna un'immagine esistente con tutti i nuovi dati.
        Usa file_hash come chiave di lookup.
        """
        try:
            self.cursor.execute("SELECT id FROM images WHERE file_hash = ?", (file_hash,))
            result = self.cursor.fetchone()

            if not result:
                logger.warning(f"Immagine non trovata per update (hash={file_hash[:8] if file_hash else '?'}...)")
                return False
            
            image_id = result[0]
            
            # Lista delle colonne valide nel database (dalla create_tables)
            valid_columns = {
                'filename', 'filepath', 'file_size', 'file_format', 'file_hash',
                'is_raw', 'raw_format', 'raw_info',  # RAW INFO
                'width', 'height', 'aspect_ratio', 'megapixels',
                'camera_make', 'camera_model', 'lens_model',
                'focal_length', 'focal_length_35mm', 'aperture',
                'shutter_speed', 'shutter_speed_decimal', 'iso',
                'exposure_mode', 'exposure_bias', 'metering_mode',
                'white_balance', 'flash_used', 'flash_mode',
                'color_space', 'orientation', 'focus_distance', 'drive_mode',
                'datetime_original', 'datetime_digitized', 'datetime_modified',
                'gps_latitude', 'gps_longitude', 'gps_altitude', 'gps_direction',
                'artist', 'copyright', 'software',
                'title', 'description', 'lr_rating', 'color_label', 'lr_instructions',
                'gps_city', 'gps_state', 'gps_country', 'gps_location',
                'exif_json',
                'clip_embedding', 'dinov2_embedding', 'aesthetic_score', 'technical_score', 'is_monochrome',
                'tags', 'llm_tags', 'bioclip_taxonomy', 'geo_hierarchy',
                'ai_description_hash', 'model_used',
                'processing_time', 'embedding_generated', 'llm_generated', 'success', 'error_message', 'app_version',
                'sync_state', 'last_xmp_mtime', 'last_sync_at', 'last_sync_check_at', 'last_import_mtime', 'processed_date'
            }
            
            # Filtra solo i campi validi dal database
            update_data = {}
            for key, value in image_data.items():
                if key in valid_columns and key not in {'id', 'filename', 'file_hash'}:
                    update_data[key] = value

            # Data di elaborazione: senza questo restava quella del primo
            # inserimento, e una foto rielaborata oggi risultava ferma a mesi
            # fa. Il campo diventa inservibile per filtrare o capire cosa e'
            # stato rifatto di recente (osservato il 01/09/2026: 9 foto
            # rielaborate, processed_date ancora ad aprile e maggio).
            if update_data and 'processed_date' not in update_data:
                from datetime import datetime as _dt
                update_data['processed_date'] = _dt.now().isoformat()

            if not update_data:
                logger.warning(f"Nessun campo valido da aggiornare per hash={file_hash[:8] if file_hash else '?'}...")
                return False

            # filepath aggiornato direttamente (non passa per update_image_metadata)
            new_filepath = update_data.pop('filepath', None)
            if new_filepath:
                self.cursor.execute(
                    "UPDATE images SET filepath=? WHERE id=?", (new_filepath, image_id)
                )

            # Usa update_image_metadata esistente per gli altri campi
            success = True
            if update_data:
                success = self.update_image_metadata(image_id, **update_data)

            if success:
                logger.info(f"✅ Aggiornata immagine: hash={file_hash[:8] if file_hash else '?'}... ({len(update_data)} campi)")
            else:
                logger.error(f"❌ Fallito aggiornamento per hash={file_hash[:8] if file_hash else '?'}...")

            return success

        except Exception as e:
            logger.error(f"Errore update_image: {e}")
            return False

    def update_tags(self, image_id: int, tags: List[str]) -> bool:
        """Alias per update_image_tags"""
        return self.update_image_tags(image_id, tags)
    
    def update_description(self, image_id: int, description: str) -> bool:
        """Alias per update_image_description"""
        return self.update_image_description(image_id, description)
    
    def set_tags(self, image_id: int, tags: List[str]) -> bool:
        """Alias per update_image_tags"""
        return self.update_image_tags(image_id, tags)
    
    def set_description(self, image_id: int, description: str) -> bool:
        """Alias per update_image_description"""
        return self.update_image_description(image_id, description)
    
    def update_metadata(self, image_id: int, **kwargs) -> bool:
        """Alias per update_image_metadata"""
        return self.update_image_metadata(image_id, **kwargs)
    
    def close(self):
        """Chiudi connessione database thread-safe"""
        try:
            if hasattr(self, 'conn') and self.conn:
                self.conn.close()
        except sqlite3.ProgrammingError:
            # Ignora errori thread se oggetto creato in thread diverso
            pass
        except Exception as e:
            logger.debug(f"Database close error: {e}")

    def __del__(self):
        """Destructor thread-safe"""
        try:
            self.close()
        except Exception:
            pass
