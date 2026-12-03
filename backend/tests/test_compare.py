# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Comparer les offres : prix convenus de plusieurs fournisseurs pour un même article (agglos = parpaings),
devis côte à côte (articles rapprochés, meilleur prix par article, total au moins cher), droits du compte."""

import importlib
import io
import os

import pytest
from openpyxl import load_workbook

from tests.helpers import login_admin

PW = "un-bon-mot-de-passe"

TARIFS = {
    "Négoce Est": [
        ("AG20", "Agglo creux 20x50x20", "U", 1.45),
        ("BA13", "Plaque de plâtre BA13 2500x1200", "U", 6.90),
        ("CIM35", "Ciment CEM II 32,5 sac 35 kg", "SAC", 7.80),
    ],
    "Matériaux Moselle": [
        ("P2050", "Parpaing creux 20x50x20 B40", "U", 1.32),
        ("PL13", "Placo BA13 2500 x 1200 mm", "U", 7.40),
        ("CIM35", "Ciment 32,5 sac de 35 kg", "SAC", 8.10),
        ("SAB", "Sable 0/4 lavé", "T", 38.0),
    ],
    "Bois et Bâti": [
        ("PARP20", "Bloc béton creux 20x50x20", "U", 1.55),
        ("PARP20P", "Parpaing 20 x 50 x 20 vendu à la palette (60 u)", "PAL", 81.0),
    ],
}


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    os.environ["VDF_DATA_DIR"] = str(tmp_path_factory.mktemp("data-comparer"))
    os.environ["VDF_NO_AUTO"] = "1"
    from vdf import config
    importlib.reload(config)
    from vdf import db, main
    importlib.reload(db)
    importlib.reload(main)
    from fastapi.testclient import TestClient

    with TestClient(main.app) as c:
        login_admin(c, activity="batiment")
        sids = {}
        for name, items in TARIFS.items():
            sid = c.post("/api/suppliers", json={"name": name}).json()["id"]
            sids[name] = sid
            for ref, des, unit, price in items:
                r = c.post(f"/api/suppliers/{sid}/prices", json={"reference": ref, "designation": des, "unit": unit,
                                                                   "price": price})
                assert r.status_code == 200, r.text
        # deux devis pour le même chantier, rédigés différemment par chaque fournisseur
        devis = {}
        with db.session() as con:
            for name, number, lines in (
                ("Négoce Est", "DE-101", [("AG20", "Agglo creux 20x50x20", 300, "U", 1.45),
                                          ("BA13", "Plaque de plâtre BA13 2500x1200", 40, "U", 6.90),
                                          ("CIM35", "Ciment CEM II 32,5 sac 35 kg", 20, "SAC", 7.80)]),
                ("Matériaux Moselle", "MM-7", [("P2050", "Parpaing creux 20x50x20 B40", 300, "U", 1.32),
                                               ("PL13", "Placo BA13 2500 x 1200 mm", 40, "U", 7.40),
                                               ("CIM35", "Ciment 32,5 sac de 35 kg", 20, "SAC", 8.10),
                                               ("SAB", "Sable 0/4 lavé", 2, "T", 38.0)]),
            ):
                t = db.now()
                did = con.execute(
                    """INSERT INTO documents(supplier_id, doc_type, number, doc_date, chantier, chantier_norm, currency,
                       created_at, updated_at) VALUES (?, 'devis', ?, '2026-11-20', 'Maison Kieffer', 'MAISON KIEFFER',
                       'EUR', ?, ?)""", (sids[name], number, t, t)).lastrowid
                for i, (ref, des, qty, unit, price) in enumerate(lines, 1):
                    con.execute(
                        """INSERT INTO doc_lines(document_id, line_no, reference, designation, quantity, unit, unit_price,
                           amount) VALUES (?,?,?,?,?,?,?,?)""", (did, i, ref, des, qty, unit, price, round(qty * price, 2)))
                devis[name] = did
        yield {"c": c, "sids": sids, "devis": devis, "app": main.app}
    os.environ.pop("VDF_NO_AUTO", None)


def test_same_article_at_every_supplier(env):
    r = env["c"].get("/api/comparer/prix", params={"q": "agglo 20"}).json()
    unit_groups = {g["unit_norm"]: g for g in r["groups"]}
    # « agglo », « parpaing » et « bloc béton » : le même article chez les trois fournisseurs, à l'unité
    piece = next(g for g in r["groups"] if g["suppliers"] == 3)
    names = [o["supplier_name"] for o in piece["offers"]]
    assert names[0] == "Matériaux Moselle" and set(names) == set(TARIFS)
    assert piece["offers"][0]["best"] and piece["best_price"] == 1.32
    est = next(o for o in piece["offers"] if o["supplier_name"] == "Négoce Est")
    assert not est["best"] and est["diff"] == pytest.approx(0.13) and est["diff_pct"] == pytest.approx(9.85)
    # la palette ne se compare pas à la pièce : unité à part
    assert any(g["offers"][0]["unit"] == "PAL" for g in unit_groups.values() if g is not piece)
    # rien d'autre que des agglos
    assert all("20" in o["designation"] for o in r["offers"])


def test_search_by_code_and_no_result(env):
    c = env["c"]
    r = c.get("/api/comparer/prix", params={"q": "CIM35"}).json()
    assert {o["supplier_name"] for o in r["offers"]} == {"Négoce Est", "Matériaux Moselle"}
    assert all(o["match"] == "reference" for o in r["offers"])
    assert c.get("/api/comparer/prix", params={"q": "tuile canal"}).json()["offers"] == []
    assert c.get("/api/comparer/prix", params={"q": "  "}).json()["offers"] == []


def test_quotes_side_by_side(env):
    c, dv = env["c"], env["devis"]
    ids = f"{dv['Négoce Est']},{dv['Matériaux Moselle']}"
    r = c.get("/api/comparer/devis", params={"ids": ids}).json()
    est, mm = str(dv["Négoce Est"]), str(dv["Matériaux Moselle"])
    assert [d["number"] for d in r["documents"]] == ["DE-101", "MM-7"]
    both = [g for g in r["groups"] if len(g["cells"]) == 2]
    assert len(both) == 3  # agglos/parpaings, BA13/Placo, ciment rapprochés malgré des mots différents
    agglo = next(g for g in both if "Agglo" in g["designation"])
    assert agglo["cells"][mm]["best"] and not agglo["cells"][est]["best"]
    ba13 = next(g for g in both if "BA13" in g["designation"])
    assert ba13["cells"][est]["best"] and ba13["cells"][est]["diff"] == 0
    assert ba13["cells"][mm]["diff"] == pytest.approx(0.5)
    sable = next(g for g in r["groups"] if len(g["cells"]) == 1)
    assert mm in sable["cells"] and not sable["comparable"]
    totals = {d["number"]: d for d in r["documents"]}
    assert totals["DE-101"]["missing"] == 1 and totals["MM-7"]["missing"] == 0
    assert totals["MM-7"]["total"] == pytest.approx(300 * 1.32 + 40 * 7.40 + 20 * 8.10 + 76)
    # chaque article au moins cher : agglos chez MM, BA13 et ciment chez Négoce Est, sable chez MM
    assert r["basket_total"] == pytest.approx(300 * 1.32 + 40 * 6.90 + 20 * 7.80 + 2 * 38)
    assert r["best_single"] == dv["Matériaux Moselle"] and r["saving"] == pytest.approx(20 + 6)
    assert not r["currencies_differ"] and not r["quantities_differ"]


def test_short_designation_joins_its_article(env):
    from vdf import compare, db

    with db.session() as con:
        t = db.now()
        did = con.execute("""INSERT INTO documents(supplier_id, doc_type, number, currency, created_at, updated_at)
                             VALUES (?, 'devis', 'BB-1', 'EUR', ?, ?)""", (env["sids"]["Bois et Bâti"], t, t)).lastrowid
        con.execute("""INSERT INTO doc_lines(document_id, line_no, designation, quantity, unit, unit_price, amount)
                       VALUES (?, 1, 'Ciment 35kg', 20, 'sac', 7.95, 159)""", (did,))
        con.execute("""INSERT INTO doc_lines(document_id, line_no, designation, quantity, unit, unit_price, amount)
                       VALUES (?, 2, 'Agglo 20', 300, 'U', 1.50, 450)""", (did,))
        r = compare.compare_documents(con, [env["devis"]["Matériaux Moselle"], did])
        con.execute("DELETE FROM documents WHERE id = ?", (did,))
    ciment = next(g for g in r["groups"] if g["designation"].startswith("Ciment"))
    assert len(ciment["cells"]) == 2
    # « Agglo 20 » n'est pas rapproché d'office d'un article aux dimensions précises : il reste à part
    assert any(len(g["cells"]) == 1 and g["designation"] == "Agglo 20" for g in r["groups"])


def test_quotes_export_and_checks(env):
    c, dv = env["c"], env["devis"]
    ids = f"{dv['Négoce Est']},{dv['Matériaux Moselle']}"
    x = c.get("/api/comparer/devis.xlsx", params={"ids": ids})
    assert x.status_code == 200
    ws = load_workbook(io.BytesIO(x.content)).active
    values = [str(v) for row in ws.iter_rows(values_only=True) for v in row if v is not None]
    assert any("DE-101" in v for v in values) and any("MM-7" in v for v in values)
    assert c.get("/api/comparer/devis", params={"ids": str(dv["Négoce Est"])}).status_code == 400
    assert c.get("/api/comparer/devis", params={"ids": "a,b"}).status_code == 400
    assert c.get("/api/comparer/devis", params={"ids": f"{dv['Négoce Est']},99999"}).status_code == 404


def test_compare_respects_account_rights(env):
    from fastapi.testclient import TestClient

    c, sids, dv = env["c"], env["sids"], env["devis"]
    # acheteur limité à un fournisseur : il ne voit que ses prix, et pas le devis de l'autre
    r = c.post("/api/users", json={"username": "achat-est", "password": PW, "role": "acheteur",
                                   "rights": ["docs.view", "amounts.view", "prices.view"],
                                   "all_suppliers": False, "suppliers": [sids["Négoce Est"]],
                                   "temporary_password": False})
    assert r.status_code == 200, r.text
    # conducteur de travaux sans les prix : ni comparateur de prix, ni devis côte à côte
    r = c.post("/api/users", json={"username": "chantier-1", "password": PW, "rights": ["docs.view"],
                                   "temporary_password": False})
    assert r.status_code == 200, r.text
    with TestClient(env["app"]) as a:
        assert a.post("/api/login", json={"username": "achat-est", "password": PW}).status_code == 200
        offers = a.get("/api/comparer/prix", params={"q": "agglo"}).json()["offers"]
        assert offers and {o["supplier_name"] for o in offers} == {"Négoce Est"}
        assert a.get("/api/comparer/devis", params={"ids": f"{dv['Négoce Est']},{dv['Matériaux Moselle']}"}).status_code == 404
    with TestClient(env["app"]) as b:
        assert b.post("/api/login", json={"username": "chantier-1", "password": PW}).status_code == 200
        assert b.get("/api/comparer/prix", params={"q": "agglo"}).status_code == 403
        assert b.get("/api/comparer/devis", params={"ids": f"{dv['Négoce Est']},{dv['Matériaux Moselle']}"}).status_code == 403
