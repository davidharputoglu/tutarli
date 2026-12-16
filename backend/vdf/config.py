# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Configuration : dossier de données, édition (publique / privée), paramètres réseau.

Variables d'environnement :
  VDF_DATA_DIR   dossier des données (base SQLite + fichiers importés)
  VDF_EDITION    'public' (Tutarlı, logiciel libre) ou 'prive' (édition privée) ; par défaut celle du paquet installé
  VDF_HOST       adresse d'écoute (défaut 127.0.0.1 ; 0.0.0.0 dans Docker)
  VDF_PORT       port d'écoute (défaut 8470)
  VDF_SECRET     clé de signature des sessions (générée et gardée dans le dossier de données sinon)
  VDF_LANG       langue d'interface par défaut (fr, en, tr…) — chaque personne peut la changer
  VDF_OCR_LANGS  langues de lecture OCR au premier lancement (ex. fra,tur,eng,ara)
  VDF_WATCH_DIR  dossier surveillé : les factures déposées dedans sont importées toutes seules
  VDF_NO_AUTO    si défini : pas d'import automatique (boîte mail, dossier surveillé)
  VDF_HTTPS      connexion sécurisée : auto (certificat créé par l'application) ou non ; sinon choix fait dans
                 Paramètres. VDF_HTTPS_NOMS : adresses à ajouter au certificat ; VDF_HTTPS_CERT et VDF_HTTPS_KEY :
                 votre propre certificat (voir tls.py)

Ces réglages peuvent aussi être écrits dans un fichier « config.env » (lignes NOM=valeur), cherché :
  1. dans le chemin donné par VDF_CONFIG ;
  2. à côté du programme (installation Windows ou Linux) ;
  3. dans /etc/<nom technique de l'édition>/ (paquet Linux, ex. /etc/tutarli/) ;
  4. dans le dossier des données.
Une variable d'environnement déjà définie l'emporte toujours sur le fichier.
"""

from __future__ import annotations

import json
import os
import secrets
import sys
from functools import lru_cache
from pathlib import Path

from . import __version__

PKG_DIR = Path(__file__).resolve().parent


EDITIONS_DIR = PKG_DIR / "editions"


def edition_id() -> str:
    """Édition : variable VDF_EDITION, sinon celle choisie à la fabrication du paquet (editions/default.txt),
    sinon l'édition libre. Une valeur inconnue est ignorée (une faute de frappe ne change pas d'édition)."""
    try:
        packaged = (EDITIONS_DIR / "default.txt").read_text(encoding="utf-8")
    except OSError:
        packaged = ""
    for v in (os.environ.get("VDF_EDITION") or "", packaged):
        v = v.strip().lower()
        if v and (EDITIONS_DIR / f"{v}.json").is_file():
            return v
    return "public"


def _edition_file(ed: str | None = None) -> dict:
    return json.loads((EDITIONS_DIR / f"{ed or edition_id()}.json").read_text(encoding="utf-8"))


def slug() -> str:
    """Nom technique de l'édition (tutarli pour l'édition libre) : paquets, dossiers, service."""
    return _edition_file().get("slug", "tutarli")


def _load_config_files() -> None:
    candidates = []
    if os.environ.get("VDF_CONFIG"):
        candidates.append(Path(os.environ["VDF_CONFIG"]))
    exe_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else PKG_DIR.parent.parent
    candidates += [exe_dir / "config.env"]
    for path in candidates + [None]:
        if path is None:  # le fichier du paquet Linux dépend de l'édition, connue après les fichiers ci-dessus
            path = Path("/etc") / slug() / "config.env"
        try:
            if not path.is_file():
                continue
            for raw in path.read_text(encoding="utf-8-sig").splitlines():
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k, v = k.strip(), v.strip().strip('"').strip("'")
                if k.startswith("VDF_") and v and k not in os.environ:
                    os.environ[k] = v
        except OSError:
            continue


_load_config_files()
STATIC_DIR = PKG_DIR / "static"


def default_data_dir() -> Path:
    if os.environ.get("VDF_DATA_DIR"):
        return Path(os.environ["VDF_DATA_DIR"]).expanduser()
    ed = _edition_file()
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        new, old = base / ed.get("win_name", "Tutarli"), base / "VerificateurDevisFacture"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
        new, old = base / ed.get("slug", "tutarli"), base / "verificateur-devis-facture"
    # données d'une version d'essai, avant que l'application ait son nom : reprises telles quelles
    if not new.exists() and old.exists() and edition_id() == "public":
        return old
    return new


DATA_DIR = default_data_dir()
if (DATA_DIR / "config.env").is_file() and "VDF_CONFIG" not in os.environ:
    os.environ["VDF_CONFIG"] = str(DATA_DIR / "config.env")
    _load_config_files()
FILES_DIR = DATA_DIR / "fichiers"
DB_PATH = DATA_DIR / "vdf.sqlite3"

HOST = os.environ.get("VDF_HOST", "127.0.0.1")
PORT = int(os.environ.get("VDF_PORT", "8470"))
DEFAULT_LANG = (os.environ.get("VDF_LANG") or "").strip().lower() or None


def ensure_dirs() -> None:
    FILES_DIR.mkdir(parents=True, exist_ok=True)


def secret_key() -> str:
    if os.environ.get("VDF_SECRET"):
        return os.environ["VDF_SECRET"]
    ensure_dirs()
    p = DATA_DIR / ".secret"
    if not p.exists():
        p.write_text(secrets.token_hex(32), encoding="utf-8")
    return p.read_text(encoding="utf-8").strip()


@lru_cache
def edition() -> dict:
    name = edition_id()
    data = _edition_file(name)
    data.setdefault("id", name)
    data["version"] = __version__
    return data
