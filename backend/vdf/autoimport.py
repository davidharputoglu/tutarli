# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Import automatique : boîte mail (IMAP) et dossier surveillé.

Boîte mail : les pièces jointes des messages reçus (PDF, Factur-X, Excel, CSV, photos) sont importées comme
si on les avait déposées à la main ; le message est ensuite marqué comme lu ou rangé dans un autre dossier
de la boîte. Un message déjà traité (même Message-ID) ne l'est jamais deux fois.

Dossier surveillé : chaque fichier déposé dans le dossier est importé puis rangé dans « importes » (ou dans
« erreurs », avec un petit fichier texte qui explique pourquoi). Un fichier posé dans un sous-dossier est
rattaché au chantier qui porte le nom de ce sous-dossier (ex. surveillance/Maison Dupont/facture.pdf).

Tout se fait dans un fil d'exécution en arrière-plan ; les réglages sont dans la table « settings ».
"""

from __future__ import annotations

import base64
import email
import email.policy
import hashlib
import imaplib
import json
import logging
import os
import re
import shutil
import socket
import ssl
import threading
import time
import uuid
from datetime import datetime
from email.utils import parseaddr
from pathlib import Path

from . import config, db
from .i18n import MsgError

log = logging.getLogger("vdf.auto")

MAX_ATTACHMENT = 30 * 1024 * 1024
DONE_DIR, ERROR_DIR = "importes", "erreurs"
STABLE_SECONDS = 4          # un fichier encore en cours de copie n'est pas pris
TICK = 20                   # le fil se réveille toutes les 20 secondes

DEFAULTS = {
    "mail_enabled": "0",
    "mail_host": "",
    "mail_port": "993",
    "mail_security": "ssl",        # ssl | starttls | none
    "mail_user": "",
    "mail_password": "",
    "mail_folder": "INBOX",
    "mail_after": "seen",          # seen (marquer comme lu) | move (ranger dans mail_move_to)
    "mail_move_to": "Factures importées",
    "mail_senders": "",            # adresses ou @domaines acceptés, séparés par des virgules (vide = tous)
    "mail_interval": "10",         # minutes
    "watch_enabled": "1" if os.environ.get("VDF_WATCH_DIR") else "0",
    "watch_dir": os.environ.get("VDF_WATCH_DIR", ""),
    "watch_interval": "2",         # minutes
}
SECRET = {"mail_password"}
_lock = threading.Lock()
_stop = threading.Event()
_thread: threading.Thread | None = None


# ---------------------------------------------------------------------------------------------- réglages

def _key(secret: str | None = None) -> bytes:
    return hashlib.sha256(("vdf-mail:" + (secret or config.secret_key())).encode()).digest()


def _xor(data: bytes, secret: str | None = None) -> bytes:
    k = _key(secret)
    return bytes(b ^ k[i % len(k)] for i, b in enumerate(data))


def hide(pw: str, secret: str | None = None) -> str:
    """Le mot de passe de la boîte n'est pas écrit en clair dans la base (ni dans ses sauvegardes).
    `secret` : clé d'une autre installation (restauration d'une sauvegarde)."""
    return "enc:" + base64.b64encode(_xor(pw.encode("utf-8"), secret)).decode("ascii") if pw else ""


def reveal(v: str, secret: str | None = None) -> str:
    if v.startswith("enc:"):
        try:
            return _xor(base64.b64decode(v[4:]), secret).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            return ""
    return v


def settings(con) -> dict:
    s = dict(DEFAULTS)
    s.update({r[0]: r[1] for r in con.execute("SELECT key, value FROM settings WHERE key LIKE 'mail\\_%' ESCAPE '\\' "
                                               "OR key LIKE 'watch\\_%' ESCAPE '\\'") if r[0] in DEFAULTS})
    return s


def public_settings(con) -> dict:
    s = settings(con)
    s["mail_password_set"] = bool(s.pop("mail_password"))
    s["watch_dir_env"] = os.environ.get("VDF_WATCH_DIR") or None
    return s


def save_settings(con, data: dict) -> dict:
    """Enregistre les réglages fournis ; renvoie ce qui a changé (mot de passe masqué)."""
    current = settings(con)
    changed = {}
    for k, v in data.items():
        if k not in DEFAULTS:
            continue
        v = "" if v is None else str(v).strip() if k != "mail_password" else str(v)
        if k == "mail_password":
            if v == "":
                continue  # champ laissé vide : on garde le mot de passe enregistré
            v = hide(v)
        if k in ("mail_enabled", "watch_enabled"):
            v = "1" if v in ("1", "true", "True", "on") else "0"
        if k in ("mail_port", "mail_interval", "watch_interval"):
            if not v.isdigit() or int(v) < (1 if k != "mail_port" else 1) or int(v) > 65535:
                raise MsgError("err.setting", key=k)
        if k == "mail_security" and v not in ("ssl", "starttls", "none"):
            raise MsgError("err.setting", key=k)
        if k == "mail_after" and v not in ("seen", "move"):
            raise MsgError("err.setting", key=k)
        if v != current.get(k):
            con.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)", (k, v))
            changed[k] = "***" if k in SECRET else v
    return changed


def _state(con, kind: str) -> dict:
    r = con.execute("SELECT value FROM settings WHERE key = ?", (f"auto_state_{kind}",)).fetchone()
    return json.loads(r[0]) if r and r[0] else {}


def _set_state(kind: str, **st) -> None:
    with db.session() as con:
        cur = _state(con, kind)
        cur.update(st)
        con.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)",
                    (f"auto_state_{kind}", json.dumps(cur, ensure_ascii=False)))


def status(con) -> dict:
    return {"mail": _state(con, "mail"), "watch": _state(con, "watch")}


# ---------------------------------------------------------------------------------------------- import

def _supported(name: str) -> bool:
    from .parsers import SUPPORTED

    return Path(name).suffix.lower() in SUPPORTED


def _store(data: bytes | None, name: str, src: Path | None = None) -> tuple[Path, str]:
    config.ensure_dirs()
    safe = re.sub(r"[^\w.\-]+", "_", Path(name).name)[-120:] or "fichier"
    stored = f"{uuid.uuid4().hex[:12]}_{safe}"
    dest = config.FILES_DIR / stored
    if src is not None:
        shutil.copyfile(src, dest)
    else:
        dest.write_bytes(data or b"")
    return dest, stored


def _import(path: Path, stored: str, name: str, via: str, chantier: str = "") -> dict:
    from .main import ApiError, import_saved

    try:
        r = import_saved(path, stored, name, chantier=chantier, via=via)
        docs = r.get("documents", [])
        return {"file": name, "ok": True, "documents": len([d for d in docs if not d.get("doublon")]),
                "duplicates": len([d for d in docs if d.get("doublon")])}
    except ApiError as e:
        path.unlink(missing_ok=True)
        return {"file": name, "ok": False, "error": e.detail}
    except Exception as e:  # noqa: BLE001
        path.unlink(missing_ok=True)
        return {"file": name, "ok": False, "error": {"k": "err.read_failed", "detail": str(e)}}


def _audit_error(via: str, res: dict) -> None:
    from . import auth

    with db.session() as con:
        auth.audit(con, None, "auto.error", via=via, file=res["file"], reason=(res.get("error") or {}).get("k"))


# ---------------------------------------------------------------------------------------------- boîte mail

class MailError(Exception):
    def __init__(self, key: str, /, **params):
        super().__init__(key)
        self.key, self.params = key, params


def _connect(s: dict) -> imaplib.IMAP4:
    host = s["mail_host"].strip()
    if not host or not s["mail_user"]:
        raise MailError("err.mail_incomplete")
    port = int(s["mail_port"] or 993)
    try:
        if s["mail_security"] == "ssl":
            m = imaplib.IMAP4_SSL(host, port, ssl_context=ssl.create_default_context(), timeout=30)
        else:
            m = imaplib.IMAP4(host, port, timeout=30)
            if s["mail_security"] == "starttls":
                m.starttls(ssl_context=ssl.create_default_context())
    except (OSError, socket.timeout, ssl.SSLError) as e:
        raise MailError("err.mail_connect", host=host, detail=str(e)) from e
    try:
        m.login(s["mail_user"], reveal(s["mail_password"]))
    except imaplib.IMAP4.error as e:
        raise MailError("err.mail_login", detail=str(e)) from e
    return m


def _quote(folder: str) -> str:
    """Nom de dossier IMAP : UTF-7 modifié (RFC 3501) et guillemets."""
    out, buf = [], ""

    def flush():
        nonlocal buf
        if buf:
            b = base64.b64encode(buf.encode("utf-16-be")).decode("ascii").rstrip("=").replace("/", ",")
            out.append("&" + b + "-")
            buf = ""

    for ch in folder:
        if 0x20 <= ord(ch) <= 0x7E:
            flush()
            out.append("&-" if ch == "&" else ch)
        else:
            buf += ch
    flush()
    return '"' + "".join(out).replace("\\", "\\\\").replace('"', '\\"') + '"'


def test_mail(con) -> dict:
    s = settings(con)
    m = _connect(s)
    try:
        typ, data = m.select(_quote(s["mail_folder"] or "INBOX"), readonly=True)
        if typ != "OK":
            raise MailError("err.mail_folder", folder=s["mail_folder"])
        total = int(data[0] or 0)
        typ, data = m.search(None, "UNSEEN")
        unseen = len(data[0].split()) if typ == "OK" and data and data[0] else 0
        return {"ok": True, "messages": total, "unseen": unseen}
    finally:
        try:
            m.logout()
        except Exception:  # noqa: BLE001
            pass


def _sender_ok(msg, senders: str) -> bool:
    allowed = [x.strip().lower() for x in senders.split(",") if x.strip()]
    if not allowed:
        return True
    addr = parseaddr(msg.get("From", ""))[1].lower()
    return any(addr == a or (a.startswith("@") and addr.endswith(a)) or addr.endswith("@" + a.lstrip("@"))
               for a in allowed)


def _seen_before(key: str, source: str = "mail") -> bool:
    with db.session() as con:
        return con.execute("SELECT 1 FROM auto_seen WHERE source = ? AND key = ?", (source, key)).fetchone() is not None


def _remember(key: str, source: str = "mail") -> None:
    with db.session() as con:
        con.execute("INSERT OR IGNORE INTO auto_seen(source, key, at) VALUES (?, ?, ?)", (source, key, db.now()))


def run_mail(force: bool = False) -> dict:
    """Relève la boîte : importe les pièces jointes des messages non lus."""
    with db.session() as con:
        s = settings(con)
    if not force and s["mail_enabled"] != "1":
        return {"skipped": True}
    if not _lock.acquire(timeout=1):
        return {"busy": True}
    result = {"at": db.now(), "messages": 0, "files": 0, "documents": 0, "duplicates": 0, "errors": [], "ignored": 0}
    try:
        m = _connect(s)
        try:
            typ, _ = m.select(_quote(s["mail_folder"] or "INBOX"))
            if typ != "OK":
                raise MailError("err.mail_folder", folder=s["mail_folder"])
            typ, data = m.search(None, "UNSEEN")
            ids = data[0].split() if typ == "OK" and data and data[0] else []
            for mid in ids:
                typ, parts = m.fetch(mid, "(BODY.PEEK[])")
                raw = next((p[1] for p in parts or [] if isinstance(p, tuple)), None)
                if typ != "OK" or raw is None:
                    continue
                msg = email.message_from_bytes(raw, policy=email.policy.default)
                key = (msg.get("Message-ID") or "").strip() or hashlib.sha256(raw).hexdigest()
                if _seen_before(key):
                    _after(m, mid, s)
                    continue
                if _seen_before(key, "mail-ignored"):
                    continue
                if not _sender_ok(msg, s["mail_senders"]):
                    result["ignored"] += 1
                    _remember(key, "mail-ignored")  # pas d'un expéditeur accepté : le message reste non lu
                    continue
                result["messages"] += 1
                for part in msg.iter_attachments():
                    name = part.get_filename() or ""
                    if not name or not _supported(name):
                        continue
                    data_b = part.get_payload(decode=True) or b""
                    if not data_b or len(data_b) > MAX_ATTACHMENT:
                        continue
                    path, stored = _store(data_b, name)
                    res = _import(path, stored, name, "mail")
                    result["files"] += 1
                    if res["ok"]:
                        result["documents"] += res["documents"]
                        result["duplicates"] += res["duplicates"]
                    else:
                        result["errors"].append({"file": name, "error": res["error"]})
                        _audit_error("mail", res)
                _remember(key)
                _after(m, mid, s)
            if s["mail_after"] == "move":
                m.expunge()
        finally:
            try:
                m.logout()
            except Exception:  # noqa: BLE001
                pass
        result["ok"] = True
    except MailError as e:
        result.update(ok=False, error={"k": e.key, **e.params})
        log.warning("Boîte mail : %s %s", e.key, e.params)
    except (imaplib.IMAP4.error, OSError) as e:
        result.update(ok=False, error={"k": "err.mail_connect", "host": s["mail_host"], "detail": str(e)})
    finally:
        _lock.release()
    _set_state("mail", last=result)
    return result


def _after(m, mid, s: dict) -> None:
    if s["mail_after"] == "move" and s["mail_move_to"].strip():
        target = _quote(s["mail_move_to"].strip())
        m.create(target)  # sans effet s'il existe déjà
        if m.copy(mid, target)[0] == "OK":
            m.store(mid, "+FLAGS", "(\\Seen \\Deleted)")
            return
    m.store(mid, "+FLAGS", "(\\Seen)")


# ---------------------------------------------------------------------------------------------- dossier surveillé

def _unique(dest: Path) -> Path:
    if not dest.exists():
        return dest
    stem, suf = dest.stem, dest.suffix
    for i in range(2, 10000):
        p = dest.with_name(f"{stem} ({i}){suf}")
        if not p.exists():
            return p
    return dest.with_name(f"{stem}-{uuid.uuid4().hex[:6]}{suf}")


def _explain(err: dict | None) -> str:
    from .i18n import t

    if not err:
        return ""
    params = {k: v for k, v in err.items() if k != "k"}
    out = []
    for lang in dict.fromkeys([config.DEFAULT_LANG or "fr", "fr", "en"]):
        out.append(t(lang, err.get("k", "err.read_failed"), **params))
    return "\n".join(dict.fromkeys(out)) + "\n"


def run_watch(force: bool = False) -> dict:
    """Importe les fichiers déposés dans le dossier surveillé."""
    with db.session() as con:
        s = settings(con)
    if not force and s["watch_enabled"] != "1":
        return {"skipped": True}
    root = Path(s["watch_dir"]).expanduser() if s["watch_dir"].strip() else None
    result = {"at": db.now(), "files": 0, "documents": 0, "duplicates": 0, "errors": []}
    if not root or not root.is_dir():
        result.update(ok=False, error={"k": "err.watch_dir", "path": str(root or "")})
        _set_state("watch", last=result)
        return result
    if not _lock.acquire(timeout=1):
        return {"busy": True}
    try:
        now = time.time()
        found: list[tuple[Path, str]] = []
        for p in sorted(root.iterdir()):
            if p.is_file():
                found.append((p, ""))
            elif p.is_dir() and p.name not in (DONE_DIR, ERROR_DIR) and not p.name.startswith("."):
                found += [(f, p.name) for f in sorted(p.iterdir()) if f.is_file()]
        for f, chantier in found:
            if f.name.startswith((".", "~$")) or not _supported(f.name):
                continue
            try:
                st = f.stat()
            except OSError:
                continue
            if now - st.st_mtime < STABLE_SECONDS:
                continue  # encore en cours de copie
            path, stored = _store(None, f.name, src=f)
            res = _import(path, stored, f.name, "dossier", chantier=chantier)
            result["files"] += 1
            base = f.parent
            if res["ok"]:
                result["documents"] += res["documents"]
                result["duplicates"] += res["duplicates"]
                target = base / DONE_DIR
            else:
                result["errors"].append({"file": f.name, "error": res["error"]})
                _audit_error("dossier", res)
                target = base / ERROR_DIR
            try:
                target.mkdir(exist_ok=True)
                dest = _unique(target / f.name)
                shutil.move(str(f), dest)
                if not res["ok"]:
                    dest.with_name(dest.name + ".txt").write_text(_explain(res["error"]), encoding="utf-8")
            except OSError as e:
                log.warning("Dossier surveillé : impossible de ranger %s (%s)", f, e)
        result["ok"] = True
    finally:
        _lock.release()
    _set_state("watch", last=result)
    return result


# ---------------------------------------------------------------------------------------------- fil d'arrière-plan

def _due(kind: str, minutes: str) -> bool:
    with db.session() as con:
        last = (_state(con, kind).get("last") or {}).get("at")
    if not last:
        return True
    try:
        return (datetime.now() - datetime.fromisoformat(last)).total_seconds() >= max(1, int(minutes)) * 60
    except ValueError:
        return True


def tick() -> None:
    """Un tour : chaque entreprise relève sa boîte mail et son dossier surveillé, dans sa propre base."""
    from .main import _apply_activity

    for cid in db.company_ids():
        with db.use(cid):
            try:
                with db.session() as con:
                    s = settings(con)
                    _apply_activity(con)  # vocabulaire et mots équivalents de cette entreprise
                if s["watch_enabled"] == "1" and _due("watch", s["watch_interval"]):
                    run_watch()
                if s["mail_enabled"] == "1" and _due("mail", s["mail_interval"]):
                    run_mail()
            except Exception:  # noqa: BLE001
                log.exception("Import automatique (entreprise %s)", cid)


def _loop() -> None:
    while not _stop.wait(TICK):
        tick()


def start() -> None:
    global _thread
    if os.environ.get("VDF_NO_AUTO") or (_thread and _thread.is_alive()):
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="vdf-import-auto", daemon=True)
    _thread.start()


def stop() -> None:
    _stop.set()
