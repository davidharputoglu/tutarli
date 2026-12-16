# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Sauvegarde chiffrée par mot de passe, et sa restauration.

Contenu (une archive zip, chiffrée en entier) : la base principale (comptes, journal, première entreprise), la base de
chaque autre entreprise, les fichiers d'origine des documents (PDF, photos) et la clé qui protège les mots de passe des
boîtes mail. Sans le mot de passe, rien n'est lisible, pas même la liste des fichiers.

Chiffrement : AES-256-GCM par blocs d'1 Mo (chaque bloc est authentifié, le dernier est marqué : un fichier modifié,
coupé ou rallongé est refusé), clé tirée du mot de passe par scrypt (coûteux à deviner). Format :

    VDFBAK1\\n | longueur de l'en-tête (4 octets) | en-tête JSON (en clair, authentifié) | blocs (longueur + chiffré)

Restauration : tout est déchiffré et contrôlé avant de toucher aux données ; les données actuelles sont d'abord
copiées dans le dossier « avant-restauration » du dossier des données.

En ligne de commande (sans l'application) :  python -m vdf.backup dechiffrer sauvegarde.vdfbak archive.zip
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import struct
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from . import __version__, config, db

MAGIC = b"VDFBAK1\n"
FORMAT = 1
CHUNK = 1 << 20                       # 1 Mo de données par bloc
SCRYPT = {"n": 1 << 15, "r": 8, "p": 1}  # 32 Mo de mémoire : supportable par un Raspberry Pi 3
MIN_PASSWORD = 10
EXT = ".vdfbak"
_TAG = 16
_MAX_HEADER = 64 * 1024
_DB_NAME = re.compile(rf"{re.escape(config.DB_PATH.name)}|entreprises/[1-9][0-9]{{0,8}}\.sqlite3")


class BackupError(Exception):
    """Erreur traduisible : err.backup_* (mot de passe faux, fichier abîmé…)."""

    def __init__(self, key: str, /, **params):
        self.key, self.params = key, params
        super().__init__(key)


def _aesgcm(key: bytes):
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as e:  # pragma: no cover - paquet manquant
        raise BackupError("err.backup_unavailable") from e
    return AESGCM(key)


def _derive(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=256 * 1024 * 1024, dklen=32)


def _nonce(prefix: bytes, counter: int, last: bool) -> bytes:
    return prefix + struct.pack(">I", counter) + (b"\x01" if last else b"\x00")


def check_password(password: str | None) -> str:
    password = password or ""
    if len(password) < MIN_PASSWORD:
        raise BackupError("err.backup_password_short", n=MIN_PASSWORD)
    return password


# --------------------------------------------------------------------------------------------- chiffrement

def encrypt_file(src: Path, dst: Path, password: str, meta: dict | None = None, chunk: int = CHUNK) -> dict:
    """Chiffre `src` dans `dst`. L'en-tête (en clair) dit seulement ce qu'il faut pour déchiffrer, et `meta`."""
    salt, prefix = secrets.token_bytes(16), secrets.token_bytes(7)
    header = {"format": FORMAT, "kdf": "scrypt", **SCRYPT, "salt": base64.b64encode(salt).decode(),
              "nonce": base64.b64encode(prefix).decode(), "chunk": chunk, **(meta or {})}
    hbytes = json.dumps(header, ensure_ascii=False, sort_keys=True).encode("utf-8")
    aes = _aesgcm(_derive(password, salt, SCRYPT["n"], SCRYPT["r"], SCRYPT["p"]))
    aad = MAGIC + hbytes
    size = src.stat().st_size
    with src.open("rb") as fin, dst.open("wb") as fout:
        fout.write(MAGIC + struct.pack(">I", len(hbytes)) + hbytes)
        i, done = 0, 0
        while True:
            block = fin.read(chunk)
            done += len(block)
            last = done >= size
            ct = aes.encrypt(_nonce(prefix, i, last), block, aad)
            fout.write(struct.pack(">I", len(ct)) + ct)
            i += 1
            if last:
                break
    return header


def read_header(path: Path) -> tuple[dict, bytes, int]:
    with path.open("rb") as f:
        if f.read(len(MAGIC)) != MAGIC:
            raise BackupError("err.backup_not_ours")
        raw = f.read(4)
        if len(raw) != 4:
            raise BackupError("err.backup_damaged")
        n = struct.unpack(">I", raw)[0]
        if not 0 < n <= _MAX_HEADER:
            raise BackupError("err.backup_damaged")
        hbytes = f.read(n)
        try:
            header = json.loads(hbytes)
        except ValueError:
            raise BackupError("err.backup_damaged") from None
    if header.get("format") != FORMAT or header.get("kdf") != "scrypt":
        raise BackupError("err.backup_format")
    return header, hbytes, len(MAGIC) + 4 + n


def decrypt_file(src: Path, dst: Path, password: str) -> dict:
    """Déchiffre `src` dans `dst`. Mot de passe faux, fichier modifié, coupé ou rallongé : BackupError."""
    header, hbytes, offset = read_header(src)
    try:
        salt = base64.b64decode(header["salt"])
        prefix = base64.b64decode(header["nonce"])
        n, r, p, chunk = int(header["n"]), int(header["r"]), int(header["p"]), int(header["chunk"])
    except (KeyError, ValueError, TypeError):
        raise BackupError("err.backup_damaged") from None
    if len(prefix) != 7 or not (1 << 10) <= n <= (1 << 20) or r > 32 or p > 16 or not 0 < chunk <= (64 << 20):
        raise BackupError("err.backup_damaged")
    from cryptography.exceptions import InvalidTag

    aes = _aesgcm(_derive(password, salt, n, r, p))
    aad = MAGIC + hbytes
    size = src.stat().st_size
    with src.open("rb") as fin, dst.open("wb") as fout:
        fin.seek(offset)
        i = 0
        while True:
            raw = fin.read(4)
            if len(raw) != 4:
                raise BackupError("err.backup_damaged")
            ln = struct.unpack(">I", raw)[0]
            if not _TAG <= ln <= chunk + _TAG:
                raise BackupError("err.backup_damaged")
            ct = fin.read(ln)
            if len(ct) != ln:
                raise BackupError("err.backup_damaged")
            last = fin.tell() >= size
            try:
                fout.write(aes.decrypt(_nonce(prefix, i, last), ct, aad))
            except InvalidTag:
                # premier bloc : c'est le mot de passe ; ensuite, le fichier a été modifié
                raise BackupError("err.backup_password" if i == 0 else "err.backup_damaged") from None
            i += 1
            if last:
                break
    return header


# --------------------------------------------------------------------------------------------- contenu

def _copy_db(src: Path, dst: Path) -> None:
    """Copie cohérente d'une base SQLite en service."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    s = sqlite3.connect(src)
    d = sqlite3.connect(dst)
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _companies() -> list[dict]:
    with db.session(db.MAIN) as con:
        return [{"id": r[0], "name": r[1]} for r in con.execute(
            "SELECT id, name FROM companies WHERE deleted_at IS NULL ORDER BY position, id")]


def build_archive(work: Path) -> tuple[Path, dict]:
    """Archive zip de toutes les données (bases, documents, clé des mails) dans le dossier `work`."""
    stage = work / "contenu"
    comps = _companies()
    files: dict[str, str] = {}
    for c in comps:
        rel = "base/" + (config.DB_PATH.name if c["id"] == db.MAIN else f"entreprises/{c['id']}.sqlite3")
        _copy_db(db.company_db(c["id"]), stage / rel)
        files[rel] = _sha256(stage / rel)
    docs = sorted(p for p in config.FILES_DIR.glob("*") if p.is_file()) if config.FILES_DIR.exists() else []
    manifest = {"format": FORMAT, "app": config.slug(), "edition": config.edition_id(), "version": __version__,
                "created_at": datetime.now().isoformat(timespec="seconds"), "companies": comps,
                "documents": len(docs), "databases": files}
    zpath = work / "sauvegarde.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        z.writestr("manifeste.json", json.dumps(manifest, ensure_ascii=False, indent=1))
        # clé des mots de passe des boîtes mail : pour les relire sur un autre ordinateur
        z.writestr("cle-mails.txt", config.secret_key())
        for rel in files:
            z.write(stage / rel, rel)
        for p in docs:
            # PDF et photos sont déjà compressés : les recompresser ne gagne rien et prend du temps
            z.write(p, "documents/" + p.name, compress_type=zipfile.ZIP_STORED)
    shutil.rmtree(stage, ignore_errors=True)
    return zpath, manifest


def create(password: str, work: Path) -> tuple[Path, dict]:
    """Sauvegarde chiffrée complète, écrite dans le dossier `work` (à effacer après l'envoi)."""
    check_password(password)
    work.mkdir(parents=True, exist_ok=True)
    zpath, manifest = build_archive(work)
    out = work / filename()
    meta = {"app": manifest["app"], "version": __version__, "created_at": manifest["created_at"]}
    encrypt_file(zpath, out, password, meta)
    zpath.unlink(missing_ok=True)
    return out, manifest


def filename() -> str:
    return f"sauvegarde-{config.slug()}-{datetime.now():%Y-%m-%d-%H%M}{EXT}"


# --------------------------------------------------------------------------------------------- restauration

def _open_archive(zpath: Path) -> tuple[zipfile.ZipFile, dict]:
    try:
        z = zipfile.ZipFile(zpath)
        manifest = json.loads(z.read("manifeste.json"))
    except (zipfile.BadZipFile, KeyError, ValueError):
        raise BackupError("err.backup_damaged") from None
    if manifest.get("format") != FORMAT or "base/" + config.DB_PATH.name not in manifest.get("databases", {}):
        raise BackupError("err.backup_format")
    return z, manifest


def _check_db(path: Path, main: bool) -> None:
    con = sqlite3.connect(path)
    try:
        if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise BackupError("err.backup_damaged")
        if main and not con.execute("SELECT 1 FROM users WHERE is_admin = 1 AND active = 1 LIMIT 1").fetchone():
            raise BackupError("err.backup_no_admin")
    except sqlite3.DatabaseError:
        raise BackupError("err.backup_damaged") from None
    finally:
        con.close()


def _rekey_mail_passwords(path: Path, old_secret: str) -> None:
    """Mots de passe des boîtes mail : chiffrés avec la clé de l'installation sauvegardée, rechiffrés avec la clé
    d'ici (la sauvegarde peut venir d'un autre ordinateur)."""
    from .autoimport import hide, reveal

    if old_secret == config.secret_key():
        return
    con = sqlite3.connect(path)
    try:
        for k, v in con.execute("SELECT key, value FROM settings WHERE value LIKE 'enc:%'").fetchall():
            con.execute("UPDATE settings SET value = ? WHERE key = ?", (hide(reveal(v, old_secret)), k))
        # double authentification : les secrets des téléphones suivent aussi
        cols = {r[1] for r in con.execute("PRAGMA table_info(users)")}
        if "totp_secret" in cols:
            from .twofa import seal, unseal

            for uid, sec, pend in con.execute("SELECT id, totp_secret, totp_pending FROM users").fetchall():
                new = [seal(x) if x else None for x in (unseal(sec, old_secret), unseal(pend, old_secret))]
                con.execute("UPDATE users SET totp_secret = ?, totp_pending = ? WHERE id = ?", (*new, uid))
        con.commit()
    finally:
        con.close()


def _safety_copy() -> Path:
    """Copie des données actuelles avant de les remplacer (dossier « avant-restauration »)."""
    dest = config.DATA_DIR / "avant-restauration" / datetime.now().strftime("%Y-%m-%d-%H%M%S")
    for cid in db.company_ids():
        src = db.company_db(cid)
        if src.exists():
            _copy_db(src, dest / (config.DB_PATH.name if cid == db.MAIN else f"entreprises/{cid}.sqlite3"))
    return dest


def _put_db(src: Path, dst: Path) -> None:
    """Remplace le contenu d'une base, même ouverte par l'application (copie SQLite, pas un remplacement de fichier)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    s = sqlite3.connect(src)
    d = sqlite3.connect(dst, timeout=30)
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()


def restore(enc: Path, password: str, work: Path) -> dict:
    """Restaure une sauvegarde chiffrée. Rien n'est touché tant que tout n'a pas été déchiffré et contrôlé."""
    work.mkdir(parents=True, exist_ok=True)
    zpath = work / "sauvegarde.zip"
    header = decrypt_file(enc, zpath, password)
    z, manifest = _open_archive(zpath)
    with z:
        names = set(z.namelist())
        stage = work / "contenu"
        for rel, digest in manifest["databases"].items():
            if rel not in names or not _DB_NAME.fullmatch(rel[len("base/"):] if rel.startswith("base/") else ""):
                raise BackupError("err.backup_damaged")
            z.extract(rel, stage)
            if _sha256(stage / rel) != digest:
                raise BackupError("err.backup_damaged")
            _check_db(stage / rel, main=rel == "base/" + config.DB_PATH.name)
        old_secret = z.read("cle-mails.txt").decode("utf-8").strip() if "cle-mails.txt" in names else config.secret_key()
        # --- tout est lisible et complet : les données actuelles sont mises de côté, puis remplacées
        kept = _safety_copy()
        before = set(db.company_ids())
        restored_ids = set()
        for rel in manifest["databases"]:
            path = stage / rel
            _rekey_mail_passwords(path, old_secret)
            sub = rel[len("base/"):]
            cid = db.MAIN if sub == config.DB_PATH.name else int(Path(sub).stem)
            restored_ids.add(cid)
            _put_db(path, db.company_db(cid))
        # entreprises créées après la sauvegarde : leur base est rangée dans la corbeille (rien n'est effacé)
        bin_dir = config.DATA_DIR / "corbeille"
        for cid in sorted(before - restored_ids):
            p = db.company_db(cid)
            if p.exists():
                bin_dir.mkdir(parents=True, exist_ok=True)
                shutil.move(str(p), str(bin_dir / f"entreprise-{cid}-avant-restauration-{datetime.now():%Y%m%d-%H%M%S}.sqlite3"))
                for ext in ("-wal", "-shm"):
                    side = p.with_name(p.name + ext)
                    if side.exists():
                        side.unlink(missing_ok=True)
        config.FILES_DIR.mkdir(parents=True, exist_ok=True)
        n_docs = 0
        for name in names:
            if name.startswith("documents/") and not name.endswith("/"):
                base = Path(name).name
                if not base or base != name[len("documents/"):]:
                    continue  # chemin inattendu : ignoré
                with z.open(name) as fin, (config.FILES_DIR / base).open("wb") as fout:
                    shutil.copyfileobj(fin, fout)
                n_docs += 1
    db.init_db()  # sauvegarde d'une version plus ancienne : colonnes ajoutées depuis
    return {"created_at": manifest.get("created_at") or header.get("created_at"), "version": manifest.get("version"),
            "companies": manifest.get("companies", []), "documents": n_docs, "kept": str(kept)}


# --------------------------------------------------------------------------------------------- ligne de commande

def _cli(argv: list[str]) -> int:
    import getpass

    if len(argv) < 2 or argv[0] not in ("dechiffrer", "decrypt"):
        print("Usage : python -m vdf.backup dechiffrer SAUVEGARDE.vdfbak [ARCHIVE.zip]", file=sys.stderr)
        return 2
    src = Path(argv[1])
    dst = Path(argv[2]) if len(argv) > 2 else src.with_suffix(".zip")
    pw = os.environ.get("VDF_BACKUP_PASSWORD") or getpass.getpass("Mot de passe de la sauvegarde : ")
    try:
        header = decrypt_file(src, dst, pw)
    except BackupError as e:
        dst.unlink(missing_ok=True)
        print({"err.backup_password": "Mot de passe incorrect.",
               "err.backup_not_ours": "Ce fichier n'est pas une sauvegarde chiffrée de l'application."}
              .get(e.key, "Sauvegarde abîmée ou illisible."), file=sys.stderr)
        return 1
    print(f"Archive déchiffrée : {dst} (sauvegarde du {header.get('created_at', '?')}).")
    print("Elle contient base/ (à remettre dans le dossier des données), documents/ (dans « fichiers ») "
          "et manifeste.json.")
    return 0


if __name__ == "__main__":  # pragma: no cover
    tempfile.tempdir = None
    sys.exit(_cli(sys.argv[1:]))
