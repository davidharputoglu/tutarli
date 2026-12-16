# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Envoi des mails (SMTP) et réglages des courriers.

- Serveur d'envoi : celui de la boîte de l'entreprise (ex. smtp.orange.fr, smtp.office365.com, smtp.gmail.com
  avec un mot de passe d'application). Le mot de passe n'est pas écrit en clair dans la base.
- En-tête des courriers : nom, adresse, ville, téléphone, mail et signataire de l'entreprise qui réclame.
- Résumé périodique : jour et heure d'envoi, adresse de l'application pour les liens.
"""

from __future__ import annotations

import smtplib
import socket
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from . import config, db
from .autoimport import hide, reveal
from .i18n import MsgError

DEFAULTS = {
    # serveur d'envoi
    "smtp_host": "",
    "smtp_port": "587",
    "smtp_security": "starttls",   # starttls | ssl | none
    "smtp_user": "",
    "smtp_password": "",
    "smtp_from": "",               # adresse d'expédition (vide = identifiant)
    "smtp_from_name": "",          # nom affiché (vide = nom de l'entreprise, sinon celui de l'application)
    # en-tête des courriers de réclamation
    "company_name": "",
    "company_address": "",
    "company_city": "",
    "company_phone": "",
    "company_email": "",
    "company_signatory": "",
    # résumé périodique
    "digest_weekday": "1",         # 1 = lundi … 7 = dimanche (résumé de la semaine)
    "digest_hour": "7",            # heure d'envoi (résumés du jour et de la semaine)
    "app_url": "",                 # adresse de l'application dans les liens des mails (vide = devinée)
}
SECRET = {"smtp_password"}
COMPANY_KEYS = [k for k in DEFAULTS if k.startswith("company_")]
EMAIL_MAX = 254


class SendError(Exception):
    def __init__(self, key: str, /, **params):
        super().__init__(key)
        self.key, self.params = key, params


SMTP_KEYS = ("smtp_host", "smtp_port", "smtp_security", "smtp_user", "smtp_password", "smtp_from")


def settings(con) -> dict:
    """Réglages de l'entreprise ouverte. Sans serveur d'envoi à elle, une autre entreprise envoie avec celui de la
    première (smtp_inherited)."""
    s = dict(DEFAULTS)
    s.update({r[0]: r[1] for r in con.execute(
        f"SELECT key, value FROM main.settings WHERE key IN ({','.join('?' * len(DEFAULTS))})", list(DEFAULTS))})
    s["smtp_inherited"] = False
    if db.company_id() != db.MAIN and not (s["smtp_host"] or "").strip():
        main = {r[0]: r[1] for r in con.execute(
            f"SELECT key, value FROM compte.settings WHERE key IN ({','.join('?' * len(SMTP_KEYS))})", SMTP_KEYS)}
        if (main.get("smtp_host") or "").strip():
            s.update({k: main.get(k, DEFAULTS[k]) for k in SMTP_KEYS})
            s["smtp_inherited"] = True
    return s


def ready(s: dict) -> bool:
    """Envoi possible : serveur et adresse d'expédition connus."""
    return bool(s["smtp_host"].strip() and (s["smtp_from"].strip() or "@" in s["smtp_user"]))


def public_settings(con) -> dict:
    s = settings(con)
    s["smtp_password_set"] = bool(s.pop("smtp_password"))
    if s["smtp_inherited"]:
        row = con.execute("SELECT name FROM companies WHERE id = ?", (db.MAIN,)).fetchone()
        s["smtp_inherited_from"] = row[0] if row else ""
    s["smtp_ready"] = ready(settings(con))
    s["app_url_guess"] = guess_app_url()
    return s


def valid_email(v: str) -> bool:
    v = (v or "").strip()
    if not v or len(v) > EMAIL_MAX or " " in v or v.count("@") != 1:
        return False
    local, domain = v.split("@")
    return bool(local) and "." in domain and not domain.startswith(".") and not domain.endswith(".")


def save_settings(con, data: dict) -> dict:
    """Enregistre les réglages fournis ; renvoie ce qui a changé (mot de passe masqué)."""
    current = settings(con)
    changed = {}
    for k, v in data.items():
        if k not in DEFAULTS:
            continue
        v = "" if v is None else str(v) if k in SECRET else str(v).strip()
        if k == "smtp_password":
            if v == "":
                continue  # champ laissé vide : on garde le mot de passe enregistré
            v = hide(v)
        if k == "smtp_port" and not (v.isdigit() and 1 <= int(v) <= 65535):
            raise MsgError("err.setting", key=k)
        if k == "smtp_security" and v not in ("starttls", "ssl", "none"):
            raise MsgError("err.setting", key=k)
        if k == "digest_weekday" and v not in {str(i) for i in range(1, 8)}:
            raise MsgError("err.setting", key=k)
        if k == "digest_hour" and not (v.isdigit() and 0 <= int(v) <= 23):
            raise MsgError("err.setting", key=k)
        if k in ("smtp_from", "company_email") and v and not valid_email(v):
            raise MsgError("err.email_invalid", email=v)
        if k == "app_url" and v and not v.startswith(("http://", "https://")):
            raise MsgError("err.setting", key=k)
        if len(v) > 2000:
            raise MsgError("err.setting", key=k)
        if v != current.get(k):
            con.execute("INSERT OR REPLACE INTO main.settings(key, value) VALUES (?, ?)", (k, v))
            changed[k] = "***" if k in SECRET else v
    if current.get("smtp_inherited") and any(k in changed for k in SMTP_KEYS):
        # serveur de la première entreprise modifié ici : cette entreprise a désormais le sien, complet
        for k in SMTP_KEYS:
            if k not in changed:
                con.execute("INSERT OR REPLACE INTO main.settings(key, value) VALUES (?, ?)", (k, current[k]))
    return changed


def guess_app_url() -> str:
    host = config.HOST if config.HOST not in ("0.0.0.0", "::", "") else (socket.gethostname() or "127.0.0.1")
    from . import tls

    return f"{tls.scheme()}://{host}:{config.PORT}/"


def app_url(s: dict) -> str:
    u = (s.get("app_url") or "").strip() or guess_app_url()
    return u if u.endswith("/") else u + "/"


def sender(s: dict, app_name: str) -> tuple[str, str]:
    addr = (s["smtp_from"] or s["smtp_user"]).strip()
    name = s["smtp_from_name"].strip() or s["company_name"].strip() or app_name
    return name, addr


def send(con_or_settings, to: list[str], subject: str, text: str, html: str | None = None,
         attachments: list[tuple[str, bytes, str]] = (), reply_to: str | None = None) -> str:
    """Envoie un mail. `attachments` : (nom, contenu, type MIME). Renvoie le Message-ID."""
    s = con_or_settings if isinstance(con_or_settings, dict) else settings(con_or_settings)
    if not ready(s):
        raise SendError("err.smtp_incomplete")
    to = [a.strip() for a in to if a and a.strip()]
    bad = [a for a in to if not valid_email(a)]
    if not to or bad:
        raise SendError("err.email_invalid", email=", ".join(bad) or "—")
    name, addr = sender(s, config.edition()["name"])
    msg = EmailMessage()
    msg["From"] = formataddr((name, addr))
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    if reply_to and valid_email(reply_to):
        msg["Reply-To"] = reply_to
    msg["Message-ID"] = make_msgid(domain=addr.split("@")[-1] if "@" in addr else None)
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    for fname, data, mime in attachments:
        maintype, _, subtype = mime.partition("/")
        msg.add_attachment(data, maintype=maintype, subtype=subtype or "octet-stream", filename=fname)
    host, port = s["smtp_host"].strip(), int(s["smtp_port"] or 587)
    try:
        if s["smtp_security"] == "ssl":
            srv = smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=30)
        else:
            srv = smtplib.SMTP(host, port, timeout=30)
            if s["smtp_security"] == "starttls":
                srv.starttls(context=ssl.create_default_context())
    except (OSError, socket.timeout, ssl.SSLError, smtplib.SMTPException) as e:
        raise SendError("err.smtp_connect", host=host, detail=str(e)) from e
    try:
        if s["smtp_user"]:
            try:
                srv.login(s["smtp_user"], reveal(s["smtp_password"]))
            except smtplib.SMTPException as e:
                raise SendError("err.smtp_login", detail=str(e)) from e
        try:
            refused = srv.send_message(msg)
        except smtplib.SMTPException as e:
            raise SendError("err.smtp_send", detail=str(e)) from e
        if refused:
            raise SendError("err.smtp_send", detail=", ".join(refused))
    finally:
        try:
            srv.quit()
        except Exception:  # noqa: BLE001
            pass
    return msg["Message-ID"]
