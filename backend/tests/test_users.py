# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Comptes et droits : premier administrateur, mot de passe provisoire, rôles, chantiers et fournisseurs
autorisés, montants masqués, document confidentiel, délégation, journal, administrateur oublié."""

import importlib
import os
from datetime import date, timedelta
from pathlib import Path

import pytest

from tests import samples_negoce as S
from tests.helpers import ADMIN

PW = "un-bon-mot-de-passe"


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    data = tmp_path_factory.mktemp("data-comptes")
    os.environ["VDF_DATA_DIR"] = str(data)
    from vdf import config
    importlib.reload(config)
    from vdf import db, main
    importlib.reload(db)
    importlib.reload(main)
    from fastapi.testclient import TestClient

    files = S.make_all(tmp_path_factory.mktemp("negoce-comptes"))
    clients = []

    def new_client():
        c = TestClient(main.app)
        c.__enter__()
        clients.append(c)
        return c

    yield {"new": new_client, "files": files, "data": Path(data)}
    for c in clients:
        c.__exit__(None, None, None)


def _login(env, username, password=PW):
    c = env["new"]()
    r = c.post("/api/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return c


def _up(c, url, path, **form):
    with open(path, "rb") as f:
        return c.post(url, files={"file": (Path(path).name, f)}, data=form)


@pytest.fixture(scope="module")
def admin(env):
    from vdf import auth

    c = env["new"]()
    info = c.get("/api/info").json()
    assert info["setup_required"] is True and info["setup_needs_code"] is True and info["logged_in"] is False
    assert c.get("/api/documents").status_code == 401
    code = auth.setup_code()
    assert (env["data"] / auth.SETUP_CODE_FILE).exists()
    # depuis un autre appareil, sans le bon code : refusé
    assert c.post("/api/setup", json={"username": "intrus", "password": PW}).status_code == 403
    assert c.post("/api/setup", json={"username": "intrus", "password": PW, "setup_code": "0000-0000"}).status_code == 403
    assert c.post("/api/setup", json={"username": ADMIN[0], "password": "court", "setup_code": code}).status_code == 400
    r = c.post("/api/setup", json={"username": ADMIN[0], "password": ADMIN[1], "display_name": "Patron",
                                   "setup_code": code})
    assert r.status_code == 200 and r.json()["logged_in"] is True
    assert not (env["data"] / auth.SETUP_CODE_FILE).exists()
    assert c.post("/api/setup", json={"username": "autre", "password": PW, "setup_code": code}).status_code == 409
    me = c.get("/api/me").json()
    assert me["is_admin"] is True and me["display_name"] == "Patron"
    # données : fournisseur + tarif, une facture du chantier LES TILLEULS, un devis d'un autre chantier
    c.sid = c.post("/api/suppliers", json={"name": "Négoce Exemple BTP", "siret": S.SIRET}).json()["id"]
    c.sid2 = c.post("/api/suppliers", json={"name": "Quincaillerie Exemple Pro"}).json()["id"]
    assert _up(c, f"/api/suppliers/{c.sid}/prices/import", env["files"]["tarif_xlsx"]).status_code == 200
    c.facture = _up(c, "/api/documents/import", env["files"]["facture_pdf"]).json()["documents"][0]["id"]
    c.devis = _up(c, "/api/documents/import", env["files"]["devis_pdf"]).json()["documents"][0]["id"]
    return c


def _create(admin_or_manager, **body):
    body.setdefault("password", PW)
    body.setdefault("temporary_password", False)
    r = admin_or_manager.post("/api/users", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_mot_de_passe_provisoire(env, admin):
    u = _create(admin, username="Marie", display_name="Marie Gestion", role="gestionnaire", temporary_password=True)
    assert u["must_change_pw"] is True and "settings.edit" in u["rights"]
    c = env["new"]()
    assert c.post("/api/login", json={"username": "marie", "password": "faux-mot-de-passe"}).status_code == 401
    assert c.post("/api/login", json={"username": "MARIE", "password": PW}).status_code == 200  # casse indifférente
    r = c.get("/api/documents")
    assert r.status_code == 403 and r.json()["detail"]["k"] == "err.password_change_required"
    assert c.post("/api/me/password", json={"current": PW, "new": PW}).status_code == 400
    assert c.post("/api/me/password", json={"current": PW, "new": PW + "-2"}).status_code == 200
    assert c.get("/api/documents").status_code == 200
    # le mot de passe définitif sert pour la suite
    admin.put(f"/api/users/{u['id']}", json={"password": PW, "temporary_password": False})


def test_chef_de_chantier_ne_voit_que_son_chantier(env, admin):
    _create(admin, username="paul", role="chantier", all_chantiers=False, chantiers=[S.CHANTIER])
    c = _login(env, "paul")
    docs = c.get("/api/documents").json()
    assert [d["id"] for d in docs] == [admin.facture]
    assert c.get(f"/api/documents/{admin.devis}").status_code == 404
    assert c.get(f"/api/documents/{admin.facture}").status_code == 200
    assert c.get(f"/api/suppliers/{admin.sid}/prices").status_code == 403        # pas les prix convenus
    assert c.put(f"/api/documents/{admin.facture}", json={"number": "X"}).status_code == 403
    assert c.delete(f"/api/documents/{admin.facture}").status_code == 403
    assert c.get("/api/users").status_code == 403
    assert c.get("/api/backup").status_code == 403
    chantiers = {x["chantier_norm"] for x in c.get("/api/chantiers").json()}
    assert chantiers == {S.CHANTIER}
    assert c.get("/api/chantiers/recap", params={"norm": "MAISON MARTIN MARLY"}).json()["documents"] == []
    # il importe une facture d'avoir : il la voit (c'est la sienne)
    r = _up(c, "/api/documents/import", env["files"]["avoir_pdf"])
    assert r.status_code == 200, r.text
    mine = r.json()["documents"][0]["id"]
    assert mine in [d["id"] for d in c.get("/api/documents").json()]
    dash = c.get("/api/dashboard").json()
    assert dash["documents"] == 2


def test_montants_masques(env, admin):
    _create(admin, username="visiteur", rights=["docs.view"])
    c = _login(env, "visiteur")
    d = c.get(f"/api/documents/{admin.facture}").json()
    assert d["lines"] and all(ln["amount"] is None and ln["unit_price"] is None for ln in d["lines"])
    assert d["summary"]["a_reclamer"] is None and "raw_text" not in d
    assert d["lines"][0]["quantity"] is not None and d["lines"][0]["status"]
    assert c.get(f"/api/documents/{admin.facture}/fichier").status_code == 403
    assert c.get("/api/chantiers").json()[0]["total_achats_ht"] is None
    assert c.get(f"/api/documents/{admin.facture}/rapport.xlsx").status_code == 403


def test_document_confidentiel(env, admin):
    compta = _create(admin, username="compta", role="comptable")
    r = admin.put(f"/api/documents/{admin.devis}/acces", json={"confidential": True, "user_ids": [compta["id"]]})
    assert r.status_code == 200 and r.json()["confidential"] == 1
    assert [a["username"] for a in r.json()["access"]] == ["compta"]
    marie = _login(env, "marie")
    assert c_ids(marie) == {admin.facture} | _avoirs(admin)
    assert marie.get(f"/api/documents/{admin.devis}").status_code == 404
    c = _login(env, "compta")
    assert admin.devis in c_ids(c)
    # suivi comptable
    r = c.put(f"/api/documents/{admin.facture}/suivi", json={"claim_status": "reclame", "claim_note": "mail du 12"})
    assert r.status_code == 200 and r.json()["claim_status"] == "reclame" and r.json()["claim_date"]
    assert [d["id"] for d in c.get("/api/documents", params={"suivi": "en_cours"}).json()] == [admin.facture]
    assert c.put(f"/api/documents/{admin.facture}/suivi", json={"claim_status": "n_importe"}).status_code == 400
    assert marie.put(f"/api/documents/{admin.facture}/suivi", json={"paid": True}).status_code == 200
    assert _login(env, "paul").put(f"/api/documents/{admin.facture}/suivi", json={"paid": True}).status_code == 403
    admin.put(f"/api/documents/{admin.devis}/acces", json={"confidential": False})


def c_ids(c):
    return {d["id"] for d in c.get("/api/documents").json()}


def _avoirs(admin):
    return {d["id"] for d in admin.get("/api/documents", params={"doc_type": "avoir"}).json()}


def test_delegation(env, admin):
    marie = _login(env, "marie")
    mid = marie.get("/api/me").json()["id"]
    # l'administrateur retire un droit à Marie
    admin.put(f"/api/users/{mid}", json={"rights": [r for r in marie.get("/api/me").json()["rights"] if r != "settings.edit"]})
    assert marie.put("/api/settings", json={"tolerance_abs": 0.02}).status_code == 403
    # Marie crée un compte : impossible de le faire administrateur ou de donner plus qu'elle
    assert marie.post("/api/users", json={"username": "x", "password": PW, "is_admin": True}).status_code == 403
    luc = _create(marie, username="luc", rights=["docs.view", "settings.edit", "exports"],
                  all_suppliers=False, suppliers=[admin.sid])
    assert "settings.edit" not in luc["rights"] and "exports" in luc["rights"]
    assert "amounts.view" in luc["rights"]                                   # « exports » suppose de voir les montants
    # Marie ne voit et ne gère que ses comptes ; pas l'administrateur, ni Paul
    names = {u["username"] for u in marie.get("/api/users").json()}
    assert names == {"Marie", "luc"}
    paul = next(u for u in admin.get("/api/users").json() if u["username"] == "paul")
    assert marie.put(f"/api/users/{paul['id']}", json={"active": False}).status_code == 403
    assert marie.put(f"/api/users/{mid}", json={"rights": ["docs.view"]}).status_code == 403   # pas soi-même
    # réduction en cascade : l'administrateur retire « exports » à Marie, Luc le perd aussi
    admin.put(f"/api/users/{mid}", json={"rights": [r for r in marie.get("/api/me").json()["rights"] if r != "exports"]})
    luc_now = next(u for u in admin.get("/api/users").json() if u["username"] == "luc")
    assert "exports" not in luc_now["rights"]
    # Luc : un seul fournisseur
    c = _login(env, "luc")
    assert [s["id"] for s in c.get("/api/suppliers").json()] == [admin.sid]
    assert c.get(f"/api/suppliers/{admin.sid2}/prices").status_code in (403, 404)


def test_compte_temporaire_et_desactive(env, admin):
    hier = (date.today() - timedelta(days=1)).isoformat()
    u = _create(admin, username="interim", role="lecture", expires_at=hier)
    c = env["new"]()
    r = c.post("/api/login", json={"username": "interim", "password": PW})
    assert r.status_code == 403 and r.json()["detail"]["k"] == "err.account_expired"
    admin.put(f"/api/users/{u['id']}", json={"expires_at": (date.today() + timedelta(days=30)).isoformat()})
    c = _login(env, "interim")
    assert c.get("/api/documents").status_code == 200
    # désactivé : la session ouverte est fermée aussitôt
    admin.put(f"/api/users/{u['id']}", json={"active": False})
    assert c.get("/api/documents").status_code == 401
    # on ne se désactive pas soi-même (et l'application garde toujours un administrateur)
    me = admin.get("/api/me").json()
    assert admin.put(f"/api/users/{me['id']}", json={"active": False}).status_code == 403


def test_blocage_apres_essais(env, admin):
    _create(admin, username="essai", role="lecture")
    c = env["new"]()
    for _ in range(5):
        assert c.post("/api/login", json={"username": "essai", "password": "mauvais-mot"}).status_code == 401
    r = c.post("/api/login", json={"username": "essai", "password": PW})
    assert r.status_code == 429 and r.json()["detail"]["k"] == "err.locked"


def test_journal(env, admin):
    j = admin.get("/api/audit", params={"limit": 500}).json()
    actions = {it["action"] for it in j["items"]}
    assert {"setup.admin", "login", "login.failed", "user.create", "user.update", "doc.import", "doc.access",
            "doc.follow_up", "price.import", "setup.bad_code"} <= actions
    failed = [it for it in j["items"] if it["action"] == "login.failed"]
    assert any(it["username"] == "essai" for it in failed)
    marie = _login(env, "marie")
    seen = {it["username"] for it in marie.get("/api/audit", params={"limit": 500}).json()["items"]}
    assert seen <= {"Marie", "luc"}
    assert _login(env, "paul").get("/api/audit").status_code == 403


def test_administrateur_oublie(env, admin):
    (env["data"] / "reinitialiser-admin.txt").write_text("", encoding="utf-8")
    c = env["new"]()
    info = c.get("/api/info").json()
    assert info["setup_required"] is True and info["setup_reset"] is True
    from vdf import auth

    r = c.post("/api/setup", json={"username": "nouveau-chef", "password": PW, "setup_code": auth.setup_code()})
    assert r.status_code == 200
    assert not (env["data"] / "reinitialiser-admin.txt").exists()
    assert c.get("/api/me").json()["is_admin"] is True
    assert admin.get("/api/me").status_code == 200          # l'ancien administrateur existe toujours
    assert c.get("/api/info").json()["setup_required"] is False


def test_reglages_reserves(env, admin):
    """Import automatique (dossier du serveur, boîte mail) : administrateurs seulement ; page suivante d'un document
    d'un autre : il faut le droit de corriger."""
    marie = _login(env, "marie")                     # gestionnaire, pas administratrice
    assert marie.get("/api/auto").status_code == 403
    assert marie.put("/api/auto", json={"watch_dir": "/etc"}).status_code == 403
    _create(admin, username="chef2", role="chantier")
    c = _login(env, "chef2")
    with open(env["files"]["facture_scan_p2"], "rb") as f:
        r = c.post("/api/documents/import", files={"file": ("p2.jpg", f)}, data={"page_of": str(admin.facture)})
    assert r.status_code == 403
