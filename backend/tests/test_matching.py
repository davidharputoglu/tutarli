# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Ne jamais confondre deux articles ni deux fournisseurs.

- Deux désignations dont les valeurs chiffrées diffèrent (dimensions, poids, diamètre, section, longueur) sont deux
  articles différents : jamais « trop cher » ni « conforme » l'un par rapport à l'autre.
- Une simple ressemblance n'est jamais « écart » ni « conforme » : « à vérifier », jusqu'à confirmation.
- Un article confirmé à la main est retenu pour les factures suivantes du même fournisseur.
- Sans SIRET, si plusieurs fournisseurs sont cités dans un document, l'application demande lequel.
- Comparer les offres : un bloc de 15 n'est jamais « moins cher » qu'un bloc de 20.
"""

import importlib
import json
import os

import pytest

from tests.helpers import login_admin

SETTINGS = {"fuzzy_threshold": 0.86, "tolerance_abs": 0.01, "tolerance_pct": 0, "ocr_min_conf": 75}

# (article de la liste de prix, désignation de la facture) : jamais le même article
DIFFERENT = [
    ("Bloc béton creux 20x20x50", "Bloc béton creux 15x20x50"),
    ("Ciment gris CEM II 32,5 sac 35 kg", "Ciment gris CEM II 32,5 sac 25 kg"),
    ("Tube PVC évacuation Ø100 longueur 4 m", "Tube PVC évacuation Ø110 longueur 4 m"),
    ("Fer à béton HA 10 barre 6 m", "Fer à béton HA 12 barre 6 m"),
    ("Montant M48-35 3 m", "Montant M70-35 3 m"),
    ("Treillis soudé ST25C panneau", "Treillis soudé ST15C panneau"),
    ("Laine de verre 100 mm R2,5", "Laine de verre 200 mm R5"),
    ("Plaque de plâtre BA13 2500x1200", "Plaque de plâtre BA18 2500x1200"),
    ("Fer à béton HA 10 barre 6 m", "Fer à béton HA 10 barre 12 m"),
]

# même article, écrit autrement : reconnu avec certitude
SAME = [
    ("Bloc béton creux B40 20x20x50 NF", "Agglos creux 20x20x50 B40"),
    ("Parpaing creux 20x20x50", "Agglo creux 20x50x20"),               # dimensions dans un autre ordre
    ("Plaque de plâtre BA13 2500 x 1200 mm", "Placo BA13 1200x2500"),
]


@pytest.fixture(autouse=True)
def building():
    """Ces essais parlent d'agglos et de placo : activité « Bâtiment »."""
    from vdf import normalize
    normalize.configure("batiment", "")
    yield


def _item(i, designation, price=10.0, unit="U", ref=None):
    from vdf.normalize import norm_ref, norm_text
    return {"id": i, "reference": ref, "ref_norm": norm_ref(ref) if ref else None, "designation": designation,
            "desig_norm": norm_text(designation), "valid_from": None, "price": price, "unit": unit, "to_confirm": 0}


def _check(listed, invoiced, price_listed=10.0, price_invoiced=10.0):
    from vdf.engine import PriceIndex, check_line
    idx = PriceIndex([_item(1, listed, price_listed)], None)
    line = {"designation": invoiced, "quantity": 10, "unit": "U", "unit_price": price_invoiced,
            "amount": 10 * price_invoiced}
    res = check_line(line, idx, SETTINGS, "facture")
    res["notes"] = [n["k"] for n in json.loads(res["note"] or "[]")]
    return res


@pytest.mark.parametrize("listed, invoiced", DIFFERENT)
@pytest.mark.parametrize("price_invoiced", [10.0, 14.0])
def test_different_figures_are_different_articles(listed, invoiced, price_invoiced):
    r = _check(listed, invoiced, 10.0, price_invoiced)
    # ni « trop cher », ni « conforme » : le prix de cet article n'est pas dans la liste
    assert r["status"] == "manquant" and r["match_item_id"] is None and r["diff_amount"] is None
    assert "note.other_numbers" in r["notes"]  # l'article proche est indiqué, sans être confondu


@pytest.mark.parametrize("listed, invoiced", SAME)
def test_same_article_written_differently(listed, invoiced):
    assert _check(listed, invoiced, 1.42, 1.42)["status"] == "ok"
    r = _check(listed, invoiced, 1.42, 1.60)
    assert r["status"] == "ecart" and r["diff_amount"] == pytest.approx(1.8)


def test_resemblance_is_never_conform_nor_overpriced():
    listed, invoiced = "Ciment CEM II 32,5 sac 35 kg", "Ciment gris CEM II 32,5 R sac 35 kg"
    assert _check(listed, invoiced, 7.85, 7.85)["status"] == "a_verifier"   # même prix : pas « conforme » pour autant
    r = _check(listed, invoiced, 7.85, 8.09)
    assert r["status"] == "a_verifier" and "note.fuzzy" in r["notes"]      # plus cher : pas « trop cher » non plus


def test_qualifier_words_keep_articles_apart():
    assert _check("Plaque de plâtre BA13 hydrofuge 2500x1200", "Plaque de plâtre BA13 standard 2500x1200")["status"] \
        == "manquant"
    assert _check("Vis placo TTPC 25 mm boîte 1000", "Vis bois TTPC 25 mm boîte 1000")["status"] == "manquant"


# ---------------------------------------------------------------------------------------------- avec l'application

@pytest.fixture(scope="module")
def env(tmp_path_factory):
    os.environ["VDF_DATA_DIR"] = str(tmp_path_factory.mktemp("data-matching"))
    os.environ["VDF_NO_AUTO"] = "1"
    from vdf import config
    importlib.reload(config)
    from vdf import db, main
    importlib.reload(db)
    importlib.reload(main)
    from fastapi.testclient import TestClient

    with TestClient(main.app) as c:
        login_admin(c, activity="batiment")
        yield {"c": c, "app": main.app}
    os.environ.pop("VDF_NO_AUTO", None)


def _invoice(supplier_id, number, lines):
    from vdf import db, engine
    with db.session() as con:
        t = db.now()
        did = con.execute("""INSERT INTO documents(supplier_id, doc_type, number, doc_date, currency, created_at,
                             updated_at) VALUES (?, 'facture', ?, '2026-11-20', 'EUR', ?, ?)""",
                          (supplier_id, number, t, t)).lastrowid
        for i, (des, qty, pu) in enumerate(lines, 1):
            con.execute("""INSERT INTO doc_lines(document_id, line_no, designation, quantity, unit, unit_price, amount)
                           VALUES (?,?,?,?,?,?,?)""", (did, i, des, qty, "U", pu, round(qty * pu, 2)))
        engine.verify_document(con, did)
    return did


def test_confirmed_article_is_remembered_for_next_invoices(env):
    c = env["c"]
    sid = c.post("/api/suppliers", json={"name": "Matériaux de l'Est"}).json()["id"]
    item = c.post(f"/api/suppliers/{sid}/prices", json={"reference": "CIM35", "designation": "Ciment CEM II 32,5 sac 35 kg",
                                                         "unit": "U", "price": 7.85}).json()
    item_id = item["id"] if "id" in item else item["item"]["id"]
    d1 = _invoice(sid, "F-1", [("Ciment gris CEM II 32,5 R sac 35 kg", 20, 8.09)])
    d2 = _invoice(sid, "F-2", [("Ciment gris CEM II 32,5 R sac 35 kg", 10, 8.09)])
    ln1 = c.get(f"/api/documents/{d1}").json()["lines"][0]
    assert ln1["status"] == "a_verifier" and ln1["match_type"] == "designation"
    # confirmé une fois : ce document devient « trop cher », et le suivant aussi, sans rien refaire
    doc = c.put(f"/api/lines/{ln1['id']}", json={"forced_item_id": ln1["match_item_id"]}).json()
    assert doc["lines"][0]["status"] == "ecart" and doc["lines"][0]["match_item_id"] == item_id
    ln2 = c.get(f"/api/documents/{d2}").json()["lines"][0]
    assert ln2["status"] == "ecart" and ln2["match_type"] == "appris" and ln2["diff_amount"] == pytest.approx(2.4)
    # nouvelle facture plus tard : rapprochée d'office
    d3 = _invoice(sid, "F-3", [("Ciment gris CEM II 32,5 R sac 35 kg", 5, 7.85)])
    assert c.get(f"/api/documents/{d3}").json()["lines"][0]["status"] == "ok"
    # retiré : on oublie, les autres factures redeviennent « à vérifier »
    c.put(f"/api/lines/{ln2['id']}", json={"forced_item_id": 0})
    assert c.get(f"/api/documents/{d3}").json()["lines"][0]["status"] == "a_verifier"
    # le souvenir ne vaut que pour ce fournisseur
    other = c.post("/api/suppliers", json={"name": "Autre Dépôt"}).json()["id"]
    c.put(f"/api/lines/{ln1['id']}", json={"forced_item_id": ln1["match_item_id"]})
    d4 = _invoice(other, "A-1", [("Ciment gris CEM II 32,5 R sac 35 kg", 5, 9.0)])
    assert c.get(f"/api/documents/{d4}").json()["lines"][0]["status"] == "manquant"


def test_supplier_never_picked_at_random():
    from vdf import db, main
    with db.session() as con:
        con.execute("DELETE FROM suppliers WHERE name IN ('Point.P', 'Lafarge')")
        for name, siret in (("Point.P", "38515514300016"), ("Lafarge", None)):
            con.execute("INSERT INTO suppliers(name, name_norm, siret, created_at) VALUES (?, ?, ?, ?)",
                        (name, main.norm_text(name), siret, db.now()))
        pp = con.execute("SELECT id FROM suppliers WHERE name = 'Point.P'").fetchone()[0]
        text = "POINT.P Matériaux de construction\nFacture 123\nCiment Lafarge CEM II 35 kg  10  7,85"
        # SIRET lu : aucun doute
        assert main.detect_supplier(con, {"supplier_siret": "385 155 143 00016", "text": text}) == (pp, [])
        # nom lu dans l'en-tête : c'est lui, même si une marque d'un autre fournisseur est dans les lignes
        assert main.detect_supplier(con, {"supplier_name": "POINT.P", "text": text}) == (pp, [])
        # rien pour départager : on demande, on ne choisit pas
        sid, names = main.detect_supplier(con, {"text": text})
        assert sid is None and names == ["Lafarge", "Point.P"]


def test_compare_keeps_different_sizes_apart(env):
    from vdf import compare, db
    c = env["c"]
    a = c.post("/api/suppliers", json={"name": "Dépôt A"}).json()["id"]
    b = c.post("/api/suppliers", json={"name": "Dépôt B"}).json()["id"]
    c.post(f"/api/suppliers/{a}/prices", json={"designation": "Agglo creux 20x20x50", "unit": "U", "price": 1.45})
    c.post(f"/api/suppliers/{b}/prices", json={"designation": "Bloc béton creux 15x20x50", "unit": "U", "price": 1.10})
    c.post(f"/api/suppliers/{b}/prices", json={"designation": "Parpaing creux 20x50x20", "unit": "U", "price": 1.39})
    r = c.get("/api/comparer/prix", params={"q": "agglo 20"}).json()
    for g in r["groups"]:
        sizes = {o["designation"].split()[-1] for o in g["offers"]}
        assert not ({"15x20x50"} & sizes and len(g["offers"]) > 1)   # le bloc de 15 reste seul
    g20 = next(g for g in r["groups"] if g["suppliers"] == 2)
    assert g20["best_price"] == 1.39 and g20["spec"] == "20 · 20 · 50"
    assert all("15x20x50" not in o["designation"] for o in g20["offers"])
    # « agglo 25 » : aucun article de 25 dans les listes
    assert c.get("/api/comparer/prix", params={"q": "agglo 25"}).json()["offers"] == []
    # devis côte à côte : un bloc de 15 n'est pas aligné avec un bloc de 20
    d1 = _invoice(a, "DA-1", [("Agglo creux 20x20x50", 100, 1.45)])
    d2 = _invoice(b, "DB-1", [("Bloc béton creux 15x20x50", 100, 1.10)])
    with db.session() as con:
        cmp = compare.compare_documents(con, [d1, d2])
    assert all(len(g["cells"]) == 1 for g in cmp["groups"])
