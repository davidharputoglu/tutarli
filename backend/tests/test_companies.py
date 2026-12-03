# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Plusieurs entreprises dans la même application.

- Chaque entreprise a tout à elle : fournisseurs, prix, factures, chantiers, réglages ; rien ne se mélange.
- Chaque compte ne voit que ses entreprises (l'administrateur les voit toutes), avec ses chantiers et
  fournisseurs autorisés entreprise par entreprise.
- Une facture adressée à une autre entreprise de l'application est signalée, et peut y être déplacée.
- « Toutes les entreprises » additionne les chiffres de chacune.
"""

import importlib
import io
import json
import os
import zipfile

import pytest

from tests import samples

A, B = {"X-Entreprise": "1"}, {}


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    os.environ["VDF_DATA_DIR"] = str(tmp_path_factory.mktemp("data-entreprises"))
    os.environ["VDF_NO_AUTO"] = "1"
    from vdf import config
    importlib.reload(config)
    from vdf import db, main
    importlib.reload(db)
    importlib.reload(main)
    from fastapi.testclient import TestClient

    files = samples.make_all(tmp_path_factory.mktemp("fichiers"))
    with TestClient(main.app) as c:
        from vdf import auth
        r = c.post("/api/setup", json={"username": "admin", "password": "motdepasse-admin", "activity": "batiment",
                                       "company_name": "Noble Demo Construction SAS", "setup_code": auth.setup_code()})
        assert r.status_code == 200, r.text
        yield {"c": c, "files": files, "main": main, "db": db}
    os.environ.pop("VDF_NO_AUTO", None)


def _import(c, path, headers):
    with open(path, "rb") as f:
        r = c.post("/api/documents/import", files={"file": (os.path.basename(path), f)}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["documents"]


def test_first_company_from_setup(env):
    info = env["c"].get("/api/info").json()
    assert info["company"] == 1 and info["companies"] == [{"id": 1, "name": "Noble Demo Construction SAS"}]
    assert info["activity"] == "batiment"


def test_second_company_has_everything_to_itself(env):
    c = env["c"]
    r = c.post("/api/entreprises", json={"name": "Épicerie du Coin", "activity": "commerce", "siret": "987 654 321 00012",
                                         "aliases": "Epicerie Coin, EDC Metz"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["id"] == 2 and b["activity"] == "commerce" and b["siret"] == "98765432100012"
    B["X-Entreprise"] = str(b["id"])
    assert c.post("/api/entreprises", json={"name": "  "}).status_code == 400
    # même fournisseur dans les deux entreprises, avec des prix négociés différents
    sa = c.post("/api/suppliers", json={"name": "Metro Cash"}, headers=A).json()["id"]
    sb = c.post("/api/suppliers", json={"name": "Metro Cash"}, headers=B).json()["id"]
    c.post(f"/api/suppliers/{sa}/prices", json={"designation": "Farine T55 sac 25 kg", "unit": "U", "price": 14.0}, headers=A)
    c.post(f"/api/suppliers/{sb}/prices", json={"designation": "Farine T55 sac 25 kg", "unit": "U", "price": 12.5}, headers=B)
    assert [p["price"] for p in c.get(f"/api/suppliers/{sa}/prices", headers=A).json()["items"]] == [14.0]
    assert [p["price"] for p in c.get(f"/api/suppliers/{sb}/prices", headers=B).json()["items"]] == [12.5]
    assert [s["name"] for s in c.get("/api/suppliers", headers=B).json()] == ["Metro Cash"]
    # chaque entreprise a son activité, son vocabulaire et ses réglages
    assert c.get("/api/info", headers=A).json()["activity"] == "batiment"
    info_b = c.get("/api/info", headers=B).json()
    assert info_b["activity"] == "commerce" and info_b["company"] == 2 and len(info_b["companies"]) == 2
    c.put("/api/settings", json={"tolerance_abs": "0.5"}, headers=B)
    assert c.get("/api/settings", headers=A).json()["tolerance_abs"] == "0.01"
    assert c.get("/api/settings", headers=B).json()["tolerance_abs"] == "0.5"


def test_invoice_for_another_company_is_flagged_and_moved(env):
    c = env["c"]
    # facture adressée à « NOBLE DEMO CONSTRUCTION », déposée alors que l'épicerie est ouverte
    docs = _import(c, env["files"]["invoice_pdf"], B)
    d = docs[0]
    assert d["autre_entreprise"] == {"id": 1, "name": "Noble Demo Construction SAS", "can_move": True}
    full = c.get(f"/api/documents/{d['id']}", headers=B).json()
    assert any(w["k"] == "w.other_company" for w in full["warnings"])
    n_lines = len(full["lines"])
    assert full["supplier_name"] is None   # fournisseur inconnu de l'épicerie
    # … mais connu de l'entreprise n° 1 (avec son SIRET)
    c.post("/api/suppliers", json={"name": samples.SUPPLIER, "siret": samples.SIRET}, headers=A)
    # même numéro chez l'autre entreprise : ce n'est pas le même document
    assert all(x["id"] != d["id"] or x["number"] != d["number"]
               for x in c.get("/api/documents", headers=A).json())
    r = c.post(f"/api/documents/{d['id']}/deplacer", json={"company_id": 1}, headers=B)
    assert r.status_code == 200, r.text
    moved = r.json()
    assert moved["company"]["id"] == 1
    assert c.get(f"/api/documents/{d['id']}", headers=B).status_code == 404
    got = c.get(f"/api/documents/{moved['id']}", headers=A).json()
    assert got["number"] == d["number"] and len(got["lines"]) == n_lines
    assert not any(w["k"] == "w.other_company" for w in got["warnings"])
    assert got["supplier_name"] == samples.SUPPLIER  # retrouvé là-bas
    assert not any(w["k"] == "w.supplier_unknown" for w in got["warnings"])
    # le fichier est toujours là
    assert c.get(f"/api/documents/{moved['id']}/fichier", headers=A).status_code == 200
    # déposée dans la bonne entreprise : rien à signaler
    again = _import(c, env["files"]["facturx"], A)[0]
    assert again["autre_entreprise"] is None


def test_electronic_invoice_buyer_decides():
    from vdf import companies
    # l'acheteur d'une facture électronique est l'entreprise n° 1, même si l'autre nom est cité dans le texte
    r = companies.check_owner(2, "Livraison Epicerie Coin", buyer_name="NOBLE DEMO CONSTRUCTION")
    assert r["others"] == [{"id": 1, "name": "Noble Demo Construction SAS"}] and not r["current_found"]
    # SIREN reconnu même écrit avec des espaces ou dans un numéro de TVA
    assert companies.check_owner(1, "Client : TVA FR 12 987654321")["others"][0]["id"] == 2
    # rien de reconnaissable : aucune alerte
    r = companies.check_owner(1, "Facture n° 12")
    assert r["others"] == [] and r["current_found"] is False


def test_accounts_see_only_their_companies(env):
    c, main = env["c"], env["main"]
    r = c.post("/api/users", json={"username": "caissier", "password": "motdepasse-caisse", "role": "acheteur",
                                   "temporary_password": False, "companies": [2]}, headers=B)
    assert r.status_code == 200, r.text
    uid = r.json()["id"]
    assert r.json()["companies"] == [2]
    from fastapi.testclient import TestClient
    with TestClient(main.app) as u:
        assert u.post("/api/login", json={"username": "caissier", "password": "motdepasse-caisse"}).status_code == 200
        info = u.get("/api/info").json()
        assert info["company"] == 2 and [x["id"] for x in info["companies"]] == [2]
        # l'entreprise n° 1 lui est fermée
        r = u.get("/api/documents", headers=A)
        assert r.status_code == 403 and r.json()["detail"]["k"] == "err.company_denied"
        assert u.get("/api/info", headers=A).json()["company"] == 2
        assert [s["name"] for s in u.get("/api/suppliers").json()] == ["Metro Cash"]
    # ouverte ensuite, avec un seul fournisseur autorisé dans l'entreprise n° 1 ; toujours tout dans la n° 2
    sid_a = next(s["id"] for s in c.get("/api/suppliers", headers=A).json() if s["name"] == samples.SUPPLIER)
    assert c.put(f"/api/users/{uid}", json={"companies": [1, 2]}, headers=A).status_code == 200
    assert c.put(f"/api/users/{uid}", json={"all_suppliers": False, "suppliers": [sid_a]}, headers=A).status_code == 200
    assert c.get("/api/users", headers=A).json()[-1]["suppliers"] == [sid_a]
    assert next(x for x in c.get("/api/users", headers=B).json() if x["id"] == uid)["suppliers"] is None
    with TestClient(main.app) as u:
        u.post("/api/login", json={"username": "caissier", "password": "motdepasse-caisse"})
        assert [s["id"] for s in u.get("/api/suppliers", headers=A).json()] == [sid_a]
        assert len(u.get("/api/suppliers", headers=B).json()) == 1


def test_all_companies_overview(env):
    c = env["c"]
    assert c.put("/api/me", json={"all_companies_view": True}).json()["all_companies_view"] is True
    r = c.get("/api/entreprises/ensemble").json()
    rows = {x["id"]: x for x in r["entreprises"]}
    assert set(rows) == {1, 2} and rows[2]["name"] == "Épicerie du Coin"
    assert r["total"]["documents"] == rows[1]["documents"] + rows[2]["documents"] >= 2
    assert r["total"]["fournisseurs"] == rows[1]["fournisseurs"] + rows[2]["fournisseurs"]


def test_backup_and_journal_cover_every_company(env):
    c = env["c"]
    r = c.get("/api/backup")
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert sorted(z.namelist()) == ["entreprises/2.sqlite3", "vdf.sqlite3"]
    items = c.get("/api/audit", params={"action": "doc.moved"}).json()["items"]
    assert {i["action"]: i["company_id"] for i in items} == {"doc.moved_in": 1, "doc.moved_out": 2}


def test_remove_company(env):
    c, db = env["c"], env["db"]
    assert c.delete("/api/entreprises/1").status_code == 400   # jamais la première
    path = db.company_db(2)
    assert path.exists()
    assert c.delete("/api/entreprises/2", headers=A).status_code == 200
    assert not path.exists()
    kept = list((db.config.DATA_DIR / "corbeille").glob("entreprise-2-*.sqlite3"))
    assert len(kept) == 1   # rien n'est effacé : la base est rangée dans la corbeille
    assert [x["id"] for x in c.get("/api/info").json()["companies"]] == [1]
    # l'interface demandait encore l'entreprise retirée : elle retombe sur la première
    assert c.get("/api/info", headers={"X-Entreprise": "2"}).json()["company"] == 1


def test_accounts_from_before_keep_their_scope(tmp_path, monkeypatch):
    """Base d'avant les entreprises : un compte limité à des chantiers les garde, dans l'entreprise n° 1."""
    monkeypatch.setenv("VDF_DATA_DIR", str(tmp_path))
    from vdf import auth, config
    importlib.reload(config)
    from vdf import db
    importlib.reload(db)
    db.init_db()
    with db.session() as con:
        con.execute("DELETE FROM user_companies")
        t = db.now()
        uid = con.execute("""INSERT INTO users(username, username_norm, password_hash, rights, chantiers, suppliers,
                             created_at, updated_at) VALUES ('ancien', 'ancien', 'x', '[]', ?, NULL, ?, ?)""",
                          (json.dumps(["VILLA METZ"]), t, t)).lastrowid
    db.init_db()
    with db.session() as con:
        u = auth.load_user(con, uid)
    assert u["companies"] == [1] and u["chantiers"] == ["VILLA METZ"] and u["suppliers"] is None
