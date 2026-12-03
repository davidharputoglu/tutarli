# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Import automatique (dossier surveillé, boîte mail avec un faux serveur IMAP) et photo de la page suivante."""

import imaplib
import importlib
import os
import time
from email.message import EmailMessage
from pathlib import Path

import pytest

from tests import samples_negoce as S
from tests.helpers import login_admin

MAIL_PW = "mot-de-passe-boite"


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    data = tmp_path_factory.mktemp("data-auto")
    os.environ["VDF_DATA_DIR"] = str(data)
    os.environ["VDF_NO_AUTO"] = "1"          # pas de fil d'arrière-plan pendant les essais : on lance à la main
    from vdf import config
    importlib.reload(config)
    from vdf import db, main
    importlib.reload(db)
    importlib.reload(main)
    from fastapi.testclient import TestClient

    files = S.make_all(tmp_path_factory.mktemp("negoce-auto"))
    with TestClient(main.app) as c:
        login_admin(c)
        sid = c.post("/api/suppliers", json={"name": "Négoce Exemple BTP", "siret": S.SIRET}).json()["id"]
        with open(files["tarif_xlsx"], "rb") as f:
            assert c.post(f"/api/suppliers/{sid}/prices/import", files={"file": ("tarif.xlsx", f)}).status_code == 200
        yield {"c": c, "files": files, "tmp": tmp_path_factory}
    os.environ.pop("VDF_NO_AUTO", None)


def _old(p: Path) -> None:
    t = time.time() - 60
    os.utime(p, (t, t))


def test_dossier_surveille(env):
    c, files = env["c"], env["files"]
    watch = env["tmp"].mktemp("surveillance")
    (watch / "Maison Test").mkdir()
    a = watch / "facture.pdf"
    a.write_bytes(files["facture_pdf"].read_bytes())
    b = watch / "Maison Test" / "devis.pdf"
    b.write_bytes(files["devis_pdf"].read_bytes())
    bad = watch / "abime.pdf"
    bad.write_bytes(b"%PDF-1.4 ceci n'est pas un vrai PDF")
    other = watch / "notes.docx"
    other.write_bytes(b"x")
    for p in (a, b, bad, other):
        _old(p)
    fresh = watch / "en-cours-de-copie.pdf"
    fresh.write_bytes(files["avoir_pdf"].read_bytes())          # date de modification : maintenant

    r = c.put("/api/auto", json={"watch_enabled": True, "watch_dir": str(watch), "watch_interval": 1})
    assert r.status_code == 200 and r.json()["settings"]["watch_enabled"] == "1"
    res = c.post("/api/auto/dossier/run").json()["result"]
    assert res["ok"] and res["files"] == 3 and res["documents"] == 2 and len(res["errors"]) == 1
    assert (watch / "importes" / "facture.pdf").exists()
    assert (watch / "Maison Test" / "importes" / "devis.pdf").exists()
    assert (watch / "erreurs" / "abime.pdf").exists() and (watch / "erreurs" / "abime.pdf.txt").read_text().strip()
    assert other.exists() and fresh.exists()                    # format non lu, fichier pas fini : laissés
    docs = {d["number"]: d for d in c.get("/api/documents").json()}
    assert docs[S.INVOICE_NUMBER]["chantier"] == S.CHANTIER
    assert docs["D2026-0456"]["chantier"] == "Maison Test"      # sous-dossier = chantier
    # second passage : le fichier fini est pris, les autres ne sont pas réimportés
    _old(fresh)
    res = c.post("/api/auto/dossier/run").json()["result"]
    assert res["files"] == 1 and res["documents"] == 1
    j = c.get("/api/audit", params={"action": "doc.import"}).json()["items"]
    assert any(it["detail"].get("via") == "dossier" and it["username"] is None for it in j)
    assert c.get("/api/auto").json()["status"]["watch"]["last"]["documents"] == 1


class FakeIMAP:
    """Faux serveur IMAP : juste ce que l'application utilise."""

    boxes: dict = {}
    flags: dict = {}
    moved: list = []

    def __init__(self, host, port, ssl_context=None, timeout=None):
        self.host = host
        self.sel = None

    def login(self, user, pw):
        if pw != MAIL_PW:
            raise imaplib.IMAP4.error("AUTHENTICATIONFAILED")
        return "OK", [b"ok"]

    def select(self, folder, readonly=False):
        self.sel = folder.strip('"')
        return "OK", [str(len(self.boxes.get(self.sel, []))).encode()]

    def search(self, charset, crit):
        ids = [str(i + 1).encode() for i, _ in enumerate(self.boxes.get(self.sel, []))
               if "\\Seen" not in self.flags.get((self.sel, i + 1), set())]
        return "OK", [b" ".join(ids)]

    def fetch(self, mid, spec):
        raw = self.boxes[self.sel][int(mid) - 1]
        return "OK", [(b"1 (BODY[] {%d}" % len(raw), raw), b")"]

    def store(self, mid, op, fl):
        s = self.flags.setdefault((self.sel, int(mid)), set())
        s.update(f for f in fl.strip("()").split())
        return "OK", [b""]

    def create(self, folder):
        return "NO", [b"exists"]

    def copy(self, mid, folder):
        self.moved.append((int(mid), folder))
        return "OK", [b""]

    def expunge(self):
        return "OK", [b""]

    def logout(self):
        return "BYE", [b""]


def _mail(sender, subject, attachments):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = sender, "factures@entreprise.example", subject
    m["Message-ID"] = f"<{subject.replace(' ', '-')}@test>"
    m.set_content("Veuillez trouver ci-joint notre document.")
    for name, data in attachments:
        m.add_attachment(data, maintype="application", subtype="octet-stream", filename=name)
    return m.as_bytes()


def test_boite_mail(env, monkeypatch):
    from vdf import autoimport

    c, files = env["c"], env["files"]
    monkeypatch.setattr(autoimport.imaplib, "IMAP4_SSL", FakeIMAP)
    FakeIMAP.boxes = {"INBOX": [
        _mail("Négoce Exemple <factures@negoce-exemple.fr>", "Facture avoir", [("avoir.pdf", files["avoir_pdf"].read_bytes()),
                                                                             ("conditions.docx", b"x")]),
        _mail("Inconnu <pub@ailleurs.example>", "Promotion", [("promo.pdf", files["devis_pdf"].read_bytes())]),
        _mail("Négoce Exemple <factures@negoce-exemple.fr>", "Export", [("export.csv", files["export_csv"].read_bytes())]),
    ]}
    FakeIMAP.flags, FakeIMAP.moved = {}, []
    r = c.put("/api/auto", json={"mail_enabled": True, "mail_host": "imap.example.fr", "mail_user": "factures",
                                 "mail_password": "faux", "mail_senders": "@negoce-exemple.fr"})
    assert r.json()["settings"]["mail_password_set"] is True and "mail_password" not in r.json()["settings"]
    t = c.post("/api/auto/mail/test")
    assert t.status_code == 400 and t.json()["detail"]["k"] == "err.mail_login"
    c.put("/api/auto", json={"mail_password": MAIL_PW})
    c.put("/api/auto", json={"mail_password": ""})               # champ laissé vide : mot de passe gardé
    assert c.post("/api/auto/mail/test").json() == {"ok": True, "messages": 3, "unseen": 3}
    # le mot de passe n'est pas en clair dans la base
    from vdf import db
    with db.session() as con:
        stored = con.execute("SELECT value FROM settings WHERE key = 'mail_password'").fetchone()[0]
    assert stored.startswith("enc:") and MAIL_PW not in stored
    assert "mail_password" not in c.get("/api/settings").json()

    res = c.post("/api/auto/mail/run").json()["result"]
    assert res["ok"] and res["messages"] == 2 and res["ignored"] == 1
    # l'avoir était déjà arrivé par le dossier surveillé : doublon ; l'export CSV donne 2 factures
    assert res["files"] == 2 and res["documents"] == 2 and res["duplicates"] == 1
    assert "\\Seen" in FakeIMAP.flags[("INBOX", 1)] and ("INBOX", 2) not in FakeIMAP.flags   # la pub reste non lue
    numbers = {d["number"] for d in c.get("/api/documents").json()}
    assert {"26AV000123", "26F0012401", "26F0012402"} <= numbers
    # même message remis en « non lu » : pas importé deux fois
    FakeIMAP.flags = {}
    res = c.post("/api/auto/mail/run").json()["result"]
    assert res["documents"] == 0 and res["messages"] == 0
    # ranger dans un dossier au lieu de marquer comme lu
    FakeIMAP.boxes["INBOX"].append(_mail("factures@negoce-exemple.fr", "Facture F-2026-11-0098", [("F-2026-11-0098.pdf", files["facture_fmt2_pdf"].read_bytes())]))
    FakeIMAP.flags = {("INBOX", i): {"\\Seen"} for i in (1, 2, 3)}
    c.put("/api/auto", json={"mail_after": "move", "mail_move_to": "Factures importées"})
    res = c.post("/api/auto/mail/run").json()["result"]
    assert res["documents"] == 1 and FakeIMAP.moved == [(4, '"Factures import&AOk-es"')]
    audit = c.get("/api/audit", params={"action": "settings.auto"}).json()["items"]
    assert any(it["detail"].get("mail_password") == "***" for it in audit)


def test_photo_page_suivante(env):
    from vdf.parsers import ocr

    if not ocr.tesseract_exe():
        pytest.skip("Tesseract absent")
    c, files = env["c"], env["files"]
    for d in c.get("/api/documents").json():
        if d["number"] == S.INVOICE_NUMBER:
            c.delete(f"/api/documents/{d['id']}")
    with open(files["facture_scan"], "rb") as f:
        p1 = c.post("/api/documents/import", files={"file": ("IMG_0001.jpg", f)}).json()["documents"][0]
    with open(files["facture_scan_p2"], "rb") as f:
        r = c.post("/api/documents/import", files={"file": ("IMG_0002.jpg", f)}, data={"page_of": str(p1["id"])})
    assert r.status_code == 200, r.text
    d = r.json()["documents"][0]
    assert d["id"] == p1["id"] and d["page_ajoutee"] is True
    assert d["summary"]["n_lines"] == len(S.INVOICE_P1) + len(S.INVOICE_P2)
    doc = c.get(f"/api/documents/{p1['id']}").json()
    assert doc["pages"] == 2 and doc["page_names"] == ["IMG_0001.jpg", "IMG_0002.jpg"]
    assert c.get(f"/api/documents/{p1['id']}/fichier", params={"page": 2}).status_code == 200
    assert c.get(f"/api/documents/{p1['id']}/fichier", params={"page": 3}).status_code == 404
    assert c.post("/api/documents/import", files={"file": ("x.jpg", b"x")}, data={"page_of": "99999"}).status_code == 404
