# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Courrier de réclamation et résumé périodique par mail (avec un faux serveur d'envoi) : réglages, lettre à
imprimer, mail au fournisseur avec les rapports Excel, factures passées à « Réclamé », résumé dans les droits de
chaque compte, calendrier d'envoi."""

import importlib
import os
import smtplib
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests import samples_negoce as S
from tests.helpers import login_admin

PW = "un-bon-mot-de-passe"
SMTP_PW = "mot-de-passe-smtp"


class FakeSMTP:
    """Serveur d'envoi factice : garde les messages au lieu de les envoyer."""
    sent: list = []

    def __init__(self, host, port, timeout=30, **kw):
        self.host, self.port = host, port

    def starttls(self, context=None):
        return None

    def login(self, user, password):
        if password != SMTP_PW:
            raise smtplib.SMTPAuthenticationError(535, b"5.7.8 Authentication failed")

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)
        return {}

    def quit(self):
        return None


def _up(c, url, path, **form):
    with open(path, "rb") as f:
        r = c.post(url, files={"file": (Path(path).name, f)}, data=form)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    os.environ["VDF_DATA_DIR"] = str(tmp_path_factory.mktemp("data-mail"))
    os.environ["VDF_NO_AUTO"] = "1"
    from vdf import config
    importlib.reload(config)
    from vdf import db, mailer, main
    importlib.reload(db)
    importlib.reload(main)
    from fastapi.testclient import TestClient

    mp = pytest.MonkeyPatch()
    mp.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    files = S.make_all(tmp_path_factory.mktemp("negoce-mail"))
    with TestClient(main.app) as c:
        login_admin(c)
        sid = c.post("/api/suppliers", json={"name": "Négoce Exemple BTP", "siret": S.SIRET}).json()["id"]
        _up(c, f"/api/suppliers/{sid}/prices/import", files["tarif_xlsx"])
        other = c.post("/api/suppliers", json={"name": "Autre Négoce"}).json()["id"]
        yield {"c": c, "files": files, "sid": sid, "other": other, "app": main.app}
    mp.undo()
    os.environ.pop("VDF_NO_AUTO", None)


SETTINGS = {
    "smtp_host": "smtp.example.fr", "smtp_port": "587", "smtp_security": "starttls", "smtp_user": "factures@noble.fr",
    "smtp_password": SMTP_PW, "company_name": "Noble Habitat", "company_address": "11 rue des Lanterniers\n57070 Metz",
    "company_city": "Metz", "company_phone": "03 87 00 00 00", "company_email": "compta@noble.fr",
    "company_signatory": "Service comptabilité",
}


def test_mail_settings_and_test_message(env):
    c = env["c"]
    assert c.get("/api/envoi").json()["smtp_ready"] is False
    assert c.put("/api/envoi", json={"smtp_port": "abc"}).status_code == 400
    assert c.put("/api/envoi", json={"company_email": "pas-une-adresse"}).status_code == 400
    r = c.put("/api/envoi", json=SETTINGS).json()
    assert r["smtp_ready"] is True and r["smtp_password_set"] is True and "smtp_password" not in r
    assert "mail_password" not in c.get("/api/settings").json() and "smtp_password" not in c.get("/api/settings").json()
    from vdf import db
    with db.session() as con:  # mot de passe pas écrit en clair
        raw = con.execute("SELECT value FROM settings WHERE key = 'smtp_password'").fetchone()[0]
    assert SMTP_PW not in raw
    FakeSMTP.sent.clear()
    assert c.post("/api/envoi/test", json={"to": "moi@noble.fr"}).status_code == 200
    m = FakeSMTP.sent[-1]
    assert m["To"] == "moi@noble.fr" and "Tutarlı" in m["Subject"] and "Noble Habitat" in m["From"]
    # mauvais mot de passe : message clair
    c.put("/api/envoi", json={"smtp_password": "faux"})
    r = c.post("/api/envoi/test", json={"to": "moi@noble.fr"})
    assert r.status_code == 400 and r.json()["detail"]["k"] == "err.smtp_login"
    c.put("/api/envoi", json={"smtp_password": SMTP_PW})


@pytest.fixture(scope="module")
def invoice(env):
    c = env["c"]
    d = _up(c, "/api/documents/import", env["files"]["facture_pdf"])["documents"][0]
    assert d["summary"]["a_reclamer"] == pytest.approx(S.EXPECTED["a_reclamer"])
    return d


def test_claim_draft_and_printable_letter(env, invoice):
    c = env["c"]
    r = c.get("/api/reclamations", params={"documents": invoice["id"], "lang": "fr"}).json()
    assert r["supplier"]["name"] == "Négoce Exemple BTP" and r["company_ready"] and r["smtp_ready"]
    assert S.INVOICE_NUMBER in r["subject"]
    assert len(r["documents"][0]["lines"]) == S.EXPECTED["ecart"]
    assert "39,00 €" in r["text"] and "Madame, Monsieur," in r["text"] and "Service comptabilité" in r["text"]
    tr = c.get("/api/reclamations", params={"documents": invoice["id"], "lang": "tr"}).json()
    assert tr["lang"] == "tr" and tr["subject"] != r["subject"] and "39,00" in tr["text"]
    html = c.get("/api/reclamations/lettre", params={"documents": invoice["id"], "lang": "fr"})
    assert html.status_code == 200 and html.headers["content-type"].startswith("text/html")
    page = html.text
    assert "Noble Habitat" in page and "11 rue des Lanterniers" in page and "Négoce Exemple BTP" in page
    assert "Metz, le " in page and "Objet :" in page and "window.print()" in page
    ar = c.get("/api/reclamations/lettre", params={"documents": invoice["id"], "lang": "ar"}).text
    assert 'dir="rtl"' in ar


def test_claim_sent_by_mail(env, invoice):
    c = env["c"]
    FakeSMTP.sent.clear()
    r = c.post("/api/reclamations/envoyer", json={
        "documents": [invoice["id"]], "lang": "fr", "to": "compta@negoce-exemple.fr", "save_email": True})
    assert r.status_code == 200, r.text
    assert r.json()["marked"] == 1
    m = FakeSMTP.sent[-1]
    assert m["To"] == "compta@negoce-exemple.fr" and m["Reply-To"] == "compta@noble.fr"
    parts = list(m.walk())
    assert any(p.get_content_type() == "text/html" for p in parts)
    files = [p.get_filename() for p in parts if p.get_filename()]
    assert files == [f"controle-{S.INVOICE_NUMBER.lower()}.xlsx"]
    doc = c.get(f"/api/documents/{invoice['id']}").json()
    assert doc["claim_status"] == "reclame" and doc["claim_date"]
    sup = next(s for s in c.get("/api/suppliers").json() if s["id"] == env["sid"])
    assert sup["email"] == "compta@negoce-exemple.fr"
    # texte modifié à la main : il part tel quel, sans version HTML
    FakeSMTP.sent.clear()
    c.post("/api/reclamations/envoyer", json={"documents": [invoice["id"]], "to": "compta@negoce-exemple.fr",
                                              "text": "Bonjour,\nmerci pour l'avoir.", "attach_reports": False})
    m = FakeSMTP.sent[-1]
    assert not any(p.get_content_type() == "text/html" for p in m.walk())
    assert "merci pour l'avoir" in m.get_content()
    journal = c.get("/api/audit").json()
    items = journal["items"] if isinstance(journal, dict) else journal
    assert any(it["action"] == "claim.sent" for it in items)


def test_claim_errors_and_rights(env, invoice):
    from fastapi.testclient import TestClient

    from vdf import db, engine

    c = env["c"]
    with db.session() as con:  # facture d'un autre fournisseur, et facture sans écart
        t = db.now()
        other = con.execute("""INSERT INTO documents(supplier_id, doc_type, number, currency, created_at, updated_at)
                               VALUES (?, 'facture', 'AN-1', 'EUR', ?, ?)""", (env["other"], t, t)).lastrowid
        con.execute("""INSERT INTO doc_lines(document_id, line_no, designation, quantity, unit, unit_price, amount)
                       VALUES (?, 1, 'Sable', 1, 'T', 40, 40)""", (other,))
        engine.verify_document(con, other)
    assert c.get("/api/reclamations", params={"documents": f"{invoice['id']},{other}"}).status_code == 400
    r = c.get("/api/reclamations", params={"documents": other})
    assert r.status_code == 400 and r.json()["detail"]["k"] == "err.claim_nothing"
    assert c.get("/api/reclamations", params={"documents": "999999"}).status_code == 404
    assert c.post("/api/reclamations/envoyer", json={"documents": [invoice["id"]], "to": "pas-une-adresse"}).status_code == 400
    # conducteur de travaux : voit les documents, ne réclame pas
    c.post("/api/users", json={"username": "conducteur", "password": PW, "rights": ["docs.view"],
                               "temporary_password": False})
    with TestClient(env["app"]) as b:
        assert b.post("/api/login", json={"username": "conducteur", "password": PW}).status_code == 200
        assert b.get("/api/reclamations", params={"documents": invoice["id"]}).status_code == 403
        assert b.get("/api/envoi").status_code == 403


def test_digest_calendar():
    from vdf import digest

    tue = datetime(2026, 12, 1, 8, 40)          # mardi
    assert digest.last_slot(tue, "weekly", 1, 7) == datetime(2026, 11, 30, 7)   # lundi 7 h
    assert digest.last_slot(tue, "daily", 1, 7) == datetime(2026, 12, 1, 7)
    assert digest.last_slot(tue, "daily", 1, 9) == datetime(2026, 11, 30, 9)    # pas encore 9 h aujourd'hui
    assert digest.last_slot(tue, "weekly", 2, 9) == datetime(2026, 11, 24, 9)   # mardi 9 h : la semaine d'avant
    u = {"digest": "weekly", "email": "a@b.fr", "active": True, "expires_at": None,
         "digest_last": "2026-11-30T07:00:05"}
    s = {"digest_weekday": "1", "digest_hour": "7"}
    assert digest.due(u, tue, s) is None                                        # déjà parti lundi
    assert digest.due({**u, "digest_last": "2026-11-23T07:00:00"}, tue, s) == datetime(2026, 11, 30, 7)  # rattrapage
    assert digest.due({**u, "email": None, "digest_last": None}, tue, s) is None
    assert not digest.worth_sending({"docs": {"facture": 0, "avoir": 0, "devis": 0}, "claims": {"to_send": 0, "waiting": 0},
                                     "missing": 0, "to_confirm": 0})


def test_digest_in_each_account_rights(env, invoice):
    from fastapi.testclient import TestClient

    from vdf import db, digest

    c = env["c"]
    assert c.put("/api/me", json={"digest": "weekly"}).status_code == 400     # pas encore d'adresse
    me = c.put("/api/me", json={"email": "patron@noble.fr", "digest": "weekly"}).json()
    assert me["email"] == "patron@noble.fr" and me["digest"] == "weekly"
    r = c.post("/api/users", json={"username": "chef-chantier", "password": PW, "rights": ["docs.view"],
                                   "temporary_password": False, "email": "chef@noble.fr", "digest": "daily"})
    assert r.status_code == 200, r.text
    with db.session() as con:  # abonnés depuis une semaine
        con.execute("UPDATE users SET digest_last = ? WHERE digest IS NOT NULL",
                    ((datetime.now() - timedelta(days=8)).isoformat(timespec="seconds"),))
    # un nouveau document arrive (avoir), puis l'heure du résumé passe
    _up(c, "/api/documents/import", env["files"]["avoir_pdf"] if "avoir_pdf" in env["files"] else env["files"]["facture_fmt2_pdf"])
    FakeSMTP.sent.clear()
    done = digest.run(datetime.now() + timedelta(minutes=1))
    sent = {m["To"]: m for m in FakeSMTP.sent}
    assert {"patron@noble.fr", "chef@noble.fr"} <= set(sent), done
    boss = sent["patron@noble.fr"].get_body(("plain",)).get_content()
    assert "Documents reçus" in boss and "€" in boss and "Réclamations envoyées" in boss
    chef = sent["chef@noble.fr"].get_body(("plain",)).get_content()
    assert "Documents reçus" in chef and "€" not in chef                       # pas le droit de voir les montants
    assert "résumé de la semaine" in sent["patron@noble.fr"]["Subject"]
    assert "résumé du jour" in sent["chef@noble.fr"]["Subject"]
    # déjà envoyés : rien de plus à la minute suivante
    FakeSMTP.sent.clear()
    digest.run(datetime.now() + timedelta(minutes=2))
    assert FakeSMTP.sent == []
    # « Recevoir maintenant » et aperçu
    with TestClient(env["app"]) as b:
        assert b.post("/api/login", json={"username": "chef-chantier", "password": PW}).status_code == 200
        assert b.post("/api/me/resume/envoyer").json()["sent"] is True
        prev = b.get("/api/me/resume")
        assert prev.status_code == 200 and "<html" in prev.text and "€" not in prev.text
