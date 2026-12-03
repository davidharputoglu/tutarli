# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Base SQLite : schéma et accès."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS suppliers (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    name_norm   TEXT NOT NULL,
    siret       TEXT,
    aliases     TEXT,              -- mots-clés de reconnaissance, séparés par des virgules
    currency    TEXT,              -- devise des factures de ce fournisseur (EUR, TRY…)
    notes       TEXT,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS price_items (
    id          INTEGER PRIMARY KEY,
    supplier_id INTEGER NOT NULL REFERENCES suppliers(id) ON DELETE CASCADE,
    reference   TEXT,
    ref_norm    TEXT,
    designation TEXT,
    desig_norm  TEXT,
    unit        TEXT,
    unit_norm   TEXT,
    price       REAL NOT NULL,     -- prix net HT convenu, par unité
    valid_from  TEXT,              -- date ISO à partir de laquelle ce prix s'applique (NULL = toujours)
    source      TEXT,
    to_confirm  INTEGER NOT NULL DEFAULT 0,   -- ajouté depuis une facture, à confirmer
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_price_ref ON price_items(supplier_id, ref_norm);

CREATE TABLE IF NOT EXISTS documents (
    id            INTEGER PRIMARY KEY,
    supplier_id   INTEGER REFERENCES suppliers(id) ON DELETE SET NULL,
    doc_type      TEXT NOT NULL DEFAULT 'facture',   -- facture | avoir | devis
    number        TEXT,
    doc_date      TEXT,
    chantier      TEXT,
    chantier_norm TEXT,
    total_ht_doc  REAL,            -- total HT lu sur le document
    currency      TEXT,            -- devise du document (lue sur le document ou celle du fournisseur)
    file_name     TEXT,
    stored_name   TEXT,
    source_format TEXT,
    warnings      TEXT,            -- JSON
    raw_text      TEXT,            -- texte lu (PDF ou OCR), pour contrôle
    ocr_conf      REAL,            -- confiance moyenne de l'OCR (0-100)
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_doc_chantier ON documents(chantier_norm);

CREATE TABLE IF NOT EXISTS doc_lines (
    id             INTEGER PRIMARY KEY,
    document_id    INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    line_no        INTEGER NOT NULL,
    reference      TEXT,
    designation    TEXT,
    quantity       REAL,
    unit           TEXT,
    unit_price     REAL,           -- prix unitaire net HT facturé
    amount         REAL,           -- montant HT de la ligne
    ignored        INTEGER NOT NULL DEFAULT 0,
    forced_item_id INTEGER,        -- rapprochement choisi à la main
    match_item_id  INTEGER,
    match_type     TEXT,           -- reference | designation | manuel
    expected_price REAL,
    expected_unit  TEXT,
    status         TEXT,           -- ok | ecart | manquant | a_verifier | ignore
    diff_unit      REAL,
    diff_amount    REAL,
    ocr_conf       REAL,           -- confiance OCR des chiffres de la ligne (0-100)
    note           TEXT
);
CREATE INDEX IF NOT EXISTS ix_lines_doc ON doc_lines(document_id);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);

-- comptes de l'application (voir auth.py)
CREATE TABLE IF NOT EXISTS users (
    id              INTEGER PRIMARY KEY,
    username        TEXT NOT NULL,             -- identifiant de connexion
    username_norm   TEXT NOT NULL UNIQUE,
    display_name    TEXT,
    password_hash   TEXT NOT NULL,
    is_admin        INTEGER NOT NULL DEFAULT 0,
    role            TEXT,                      -- modèle de départ : gestionnaire, chantier, comptable…
    rights          TEXT NOT NULL DEFAULT '[]',  -- JSON : droits cochés
    chantiers       TEXT,                      -- JSON : chantiers autorisés (NULL = tous)
    suppliers       TEXT,                      -- JSON : fournisseurs autorisés (NULL = tous)
    active          INTEGER NOT NULL DEFAULT 1,
    expires_at      TEXT,                      -- compte temporaire : dernier jour d'accès
    must_change_pw  INTEGER NOT NULL DEFAULT 0,  -- mot de passe provisoire
    session_version INTEGER NOT NULL DEFAULT 1,  -- augmenté pour fermer les sessions ouvertes
    failed_logins   INTEGER NOT NULL DEFAULT 0,
    locked_until    TEXT,
    lang            TEXT,
    created_by      INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL,
    last_login      TEXT
);

-- documents confidentiels : personnes autorisées en plus de l'auteur et des administrateurs
CREATE TABLE IF NOT EXISTS doc_access (
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    PRIMARY KEY (document_id, user_id)
);

-- journal des actions
CREATE TABLE IF NOT EXISTS audit (
    id          INTEGER PRIMARY KEY,
    at          TEXT NOT NULL,
    user_id     INTEGER,
    username    TEXT,
    action      TEXT NOT NULL,
    target_type TEXT,
    target_id   INTEGER,
    detail      TEXT,              -- JSON
    ip          TEXT
);
CREATE INDEX IF NOT EXISTS ix_audit_at ON audit(at);

-- rapprochements confirmés à la main : telle désignation de ce fournisseur = tel article de sa liste de prix
CREATE TABLE IF NOT EXISTS match_memory (
    supplier_id INTEGER NOT NULL REFERENCES suppliers(id) ON DELETE CASCADE,
    desig_norm  TEXT NOT NULL,
    item_key    TEXT NOT NULL,          -- R:<code article> ou D:<désignation> de l'article de la liste
    created_at  TEXT NOT NULL,
    PRIMARY KEY (supplier_id, desig_norm)
);

-- import automatique : messages déjà relevés (Message-ID), pour ne jamais les importer deux fois
CREATE TABLE IF NOT EXISTS auto_seen (
    source TEXT NOT NULL,
    key    TEXT NOT NULL,
    at     TEXT NOT NULL,
    PRIMARY KEY (source, key)
);
"""

DEFAULT_SETTINGS = {
    "tolerance_abs": "0.01",   # écart toléré par unité, en euros
    "tolerance_pct": "0",      # écart toléré en % du prix convenu
    "fuzzy_threshold": "0.86", # ressemblance minimale des désignations (0-1)
    "currency": "EUR",
    # langues de lecture des factures (indépendantes de la langue de l'interface) ; l'installeur peut les choisir
    "ocr_langs": (os.environ.get("VDF_OCR_LANGS") or "fra,tur,eng").replace(" ", ""),
    "ocr_psm": "6",              # mode de découpage Tesseract (6 = bloc de texte, adapté aux tableaux)
    "ocr_min_conf": "75",        # en dessous, les chiffres lus par l'OCR sont signalés « à vérifier »
    "ocr_quality": "rapide",     # modèles « rapide » (légers, Raspberry Pi) ou « precis »
    # activité : vocabulaire de l'interface (« chantier », « magasin », « projet », « dossier ») et mots équivalents
    "activity": "",              # batiment | commerce | particulier | autre ; vide = pas encore choisie
    "group_one": "",             # nom choisi à la main pour les regroupements (singulier), sinon celui de l'activité
    "group_other": "",           # … et au pluriel
    "equivalences": "",          # mots équivalents, une ligne par groupe : « pdt = pomme de terre »
}
ACTIVITIES = ("batiment", "commerce", "particulier", "autre")
TEXT_SETTINGS = {"currency", "ocr_langs", "ocr_quality", "activity", "group_one", "group_other", "equivalences"}
SECRET_SETTINGS = {"mail_password"}  # jamais renvoyés à l'interface (mots de passe)
NORM_VERSION = "2"  # à augmenter quand la normalisation des textes change


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    config.ensure_dirs()
    con = sqlite3.connect(config.DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    return con


@contextmanager
def session():
    con = connect()
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


MIGRATIONS = {  # colonnes ajoutées après la première version
    "documents": {"raw_text": "TEXT", "ocr_conf": "REAL", "currency": "TEXT",
                  "confidential": "INTEGER NOT NULL DEFAULT 0",  # visible seulement des personnes choisies
                  "created_by": "INTEGER",                       # compte qui a importé le document
                  "claim_status": "TEXT",   # suivi : a_reclamer | reclame | obtenu | abandonne
                  "claim_date": "TEXT", "claim_note": "TEXT",
                  "paid": "INTEGER NOT NULL DEFAULT 0", "paid_date": "TEXT",
                  "extra_files": "TEXT"},   # JSON : pages ajoutées [{"stored": …, "name": …}]
    "suppliers": {"currency": "TEXT",
                  "email": "TEXT",         # adresse pour les réclamations
                  "address": "TEXT"},      # adresse postale (courrier de réclamation)
    "users": {"email": "TEXT",             # adresse du résumé périodique
              "digest": "TEXT",            # résumé par mail : '' | daily | weekly
              "digest_last": "TEXT"},      # dernier résumé envoyé (ou date d'abonnement)
    "doc_lines": {"ocr_conf": "REAL"},
}


def init_db() -> None:
    with session() as con:
        con.executescript(SCHEMA)
        for table, cols in MIGRATIONS.items():
            have = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
            for col, typ in cols.items():
                if col not in have:
                    con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
        # base d'avant le réglage « Activité » qui a déjà des chantiers : c'est le bâtiment
        if not con.execute("SELECT 1 FROM settings WHERE key = 'activity'").fetchone() and con.execute(
                "SELECT 1 FROM documents WHERE chantier_norm IS NOT NULL AND chantier_norm != '' LIMIT 1").fetchone():
            con.execute("INSERT INTO settings(key, value) VALUES ('activity', 'batiment')")
        for k, v in DEFAULT_SETTINGS.items():
            con.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (k, v))
        cur = con.execute("SELECT value FROM settings WHERE key = 'norm_version'").fetchone()
        if not cur or cur[0] != NORM_VERSION:
            _renormalize(con)
            con.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('norm_version', ?)", (NORM_VERSION,))


def _renormalize(con: sqlite3.Connection) -> None:
    """Recalcule les formes normalisées (après une évolution de la normalisation)."""
    from .normalize import norm_ref, norm_text, norm_unit

    for r in con.execute("SELECT id, reference, designation, unit FROM price_items").fetchall():
        con.execute("UPDATE price_items SET ref_norm=?, desig_norm=?, unit_norm=? WHERE id=?",
                    (norm_ref(r[1]), norm_text(r[2]), norm_unit(r[3]), r[0]))
    for r in con.execute("SELECT id, name FROM suppliers").fetchall():
        con.execute("UPDATE suppliers SET name_norm=? WHERE id=?", (norm_text(r[1]), r[0]))
    for r in con.execute("SELECT id, chantier FROM documents").fetchall():
        con.execute("UPDATE documents SET chantier_norm=? WHERE id=?", (norm_text(r[1]) or None, r[0]))


def get_settings(con: sqlite3.Connection) -> dict:
    s = dict(DEFAULT_SETTINGS)
    s.update({r["key"]: r["value"] for r in con.execute("SELECT key, value FROM settings")})
    return s


def rows(cur) -> list[dict]:
    return [dict(r) for r in cur]


def row(cur) -> dict | None:
    r = cur.fetchone()
    return dict(r) if r else None
