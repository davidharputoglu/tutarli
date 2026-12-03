# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Réglage « Activité » : l'application sert à tout le monde (bâtiment, grossiste, épicerie, particulier…).

- Le mot des regroupements de factures suit l'activité : chantier, magasin, projet, dossier — ou celui choisi.
- Les mots du bâtiment (agglo = parpaing = bloc béton, placo…) ne servent qu'à l'activité « Bâtiment ».
- Les mots équivalents réglés à la main valent pour toutes les activités.
- Poids et volumes dans une même unité : 500 g = 0,5 kg, 33 cl = 0,33 L ; 500 g n'est jamais 1 kg.
"""

import importlib
import json
import os
from pathlib import Path

import pytest

from tests.helpers import login_admin

SETTINGS = {"fuzzy_threshold": 0.86, "tolerance_abs": 0.01, "tolerance_pct": 0, "ocr_min_conf": 75}


def _check(listed, invoiced, price_listed=10.0, price_invoiced=10.0):
    from vdf.engine import PriceIndex, check_line
    from vdf.normalize import norm_text
    item = {"id": 1, "reference": None, "ref_norm": None, "designation": listed, "desig_norm": norm_text(listed),
            "valid_from": None, "price": price_listed, "unit": "U", "to_confirm": 0}
    line = {"designation": invoiced, "quantity": 10, "unit": "U", "unit_price": price_invoiced,
            "amount": 10 * price_invoiced}
    res = check_line(line, PriceIndex([item], None), SETTINGS, "facture")
    res["notes"] = [n["k"] for n in json.loads(res["note"] or "[]")]
    return res


@pytest.fixture
def activity():
    from vdf import i18n, normalize

    def set_(act, equivalences="", one="", other=""):
        normalize.configure(act, equivalences)
        i18n.set_terms(act, one, other)
    yield set_
    normalize.configure("autre", "")
    i18n.set_terms("autre")


# ------------------------------------------------------------------------------------------------- vocabulaire

@pytest.mark.parametrize("act, word, words", [
    ("batiment", "chantier", "Chantiers"), ("commerce", "magasin", "Magasins"),
    ("particulier", "projet", "Projets"), ("autre", "dossier", "Dossiers"),
])
def test_group_word_follows_activity(activity, act, word, words):
    from vdf.i18n import t
    activity(act)
    assert t("fr", "nav.chantiers") == words
    assert t("fr", "chantiers.none") == f"Aucun {word}"
    assert t("fr", "chantier.none") == f"(sans {word})"


def test_group_word_chosen_by_hand(activity):
    from vdf.i18n import t
    activity("commerce", one="rayon", other="rayons")
    assert t("fr", "nav.chantiers") == "Rayons" and t("fr", "chantiers.search") == "Rechercher un rayon"
    activity("autre", one="işyeri", other="işyerleri")
    assert t("tr", "nav.chantiers") == "İşyerleri"            # majuscule turque : i -> İ
    assert t("en", "nav.chantiers") == "Işyerleri"


def test_every_language_has_every_activity_word():
    from vdf.i18n import _load, available, t
    for lang in available():
        for act in ("batiment", "commerce", "particulier", "autre"):
            for form in ("one", "other", "ex"):
                assert _load(lang).get(f"grp.{act}.{form}"), (lang, act, form)
        assert "{" not in t(lang, "chantiers.none_help")


def test_example_search_follows_activity(activity):
    from vdf.i18n import t
    activity("commerce")
    assert "farine" in t("fr", "cmp.search_ph")
    activity("batiment")
    assert "agglo" in t("fr", "cmp.search_ph")


# --------------------------------------------------------------------------------------- mots équivalents

def test_building_words_only_for_building(activity):
    activity("batiment")
    assert _check("Parpaing creux 20x20x50", "Agglo creux 20x50x20")["status"] == "ok"
    activity("commerce")
    assert _check("Parpaing creux 20x20x50", "Agglo creux 20x50x20")["status"] != "ok"


def test_wood_chipboard_is_never_a_concrete_block(activity):
    from vdf.normalize import match_form, norm_text
    activity("batiment")
    for desig in ("Panneau aggloméré 19 mm 2800x2070", "Aggloméré bois brut 16 mm", "Panneau agglo mélaminé blanc"):
        assert "PARPAING" not in match_form(norm_text(desig)), desig
    assert _check("Parpaing creux 20x20x50", "Panneau aggloméré 20x20x50")["status"] != "ok"


def test_hand_set_equivalences(activity):
    listed, invoiced = "Pomme de terre Agata calibre 40/60 sac 10 kg", "PDT Agata calibre 40/60 sac 10 kg"
    activity("commerce")
    assert _check(listed, invoiced)["status"] != "ok"
    activity("commerce", "pomme de terre = pommes de terre = pdt\n\n  # ligne seule ignorée\nhuile = ")
    assert _check(listed, invoiced, 8.0, 8.0)["status"] == "ok"
    r = _check(listed, invoiced, 8.0, 8.9)
    assert r["status"] == "ecart" and r["diff_amount"] == pytest.approx(9.0)
    # un mot équivalent ne rapproche pas deux poids différents
    assert _check(listed, "PDT Agata calibre 40/60 sac 25 kg")["status"] == "manquant"


# ----------------------------------------------------------------------------------- poids et volumes

@pytest.mark.parametrize("listed, invoiced", [
    ("Riz basmati 500 g", "Riz basmati 0,5 kg"),
    ("Coca-Cola 33 cl", "Coca-Cola 0,33 L"),
    ("Coca-Cola 33 cl", "Coca-Cola 330 ml"),
    ("Eau minérale 1,5 L", "Eau minérale 150 cl"),
    ("Pack eau 6 x 1,5 L", "Pack eau 6x150cl"),
])
def test_same_quantity_in_another_unit(activity, listed, invoiced):
    activity("commerce")
    assert _check(listed, invoiced, 1.2, 1.2)["status"] == "ok"
    assert _check(listed, invoiced, 1.2, 1.5)["status"] == "ecart"


@pytest.mark.parametrize("listed, invoiced", [
    ("Riz basmati 1 kg", "Riz basmati 500 g"),
    ("Farine T55 sac 25 kg", "Farine T45 sac 25 kg"),
    ("Coca-Cola 33 cl", "Coca-Cola 50 cl"),
    ("Huile tournesol 5 L", "Huile tournesol 5 kg"),
    ("Huile tournesol 2,5 L", "Huile tournesol 2*5L"),
    ("Pack eau 6 x 1,5 L", "Pack eau 4 x 1,5 L"),
])
def test_different_quantity_is_another_article(activity, listed, invoiced):
    activity("commerce")
    for price in (10.0, 14.0):
        r = _check(listed, invoiced, 10.0, price)
        assert r["status"] == "manquant" and r["match_item_id"] is None, (listed, invoiced, r["status"])


# ------------------------------------------------------------------------------------------ avec l'application

@pytest.fixture(scope="module")
def env(tmp_path_factory):
    os.environ["VDF_DATA_DIR"] = str(tmp_path_factory.mktemp("data-activite"))
    os.environ["VDF_NO_AUTO"] = "1"
    from vdf import config
    importlib.reload(config)
    from vdf import db, main
    importlib.reload(db)
    importlib.reload(main)
    from fastapi.testclient import TestClient

    with TestClient(main.app) as c:
        info = c.get("/api/info").json()
        login_admin(c)
        yield {"c": c, "first_info": info}
    os.environ.pop("VDF_NO_AUTO", None)
    from vdf import i18n, normalize
    normalize.configure("autre", "")
    i18n.set_terms("autre")


def test_activity_setting(env):
    c = env["c"]
    # édition publique : « Autre activité » tant que rien n'est choisi, et l'application le demande
    assert env["first_info"]["activity"] == "autre" and env["first_info"]["activity_set"] is False
    info = c.get("/api/info").json()
    assert info["activity"] == "autre" and info["activity_set"] is False
    assert c.put("/api/settings", json={"activity": "chantier"}).status_code == 400
    sid = c.post("/api/suppliers", json={"name": "Grossiste Primeur"}).json()["id"]
    c.post(f"/api/suppliers/{sid}/prices", json={"designation": "Pomme de terre Agata sac 10 kg", "unit": "U",
                                                 "price": 8.0})
    from vdf import db, engine
    with db.session() as con:
        t = db.now()
        did = con.execute("""INSERT INTO documents(supplier_id, doc_type, number, doc_date, currency, created_at,
                             updated_at) VALUES (?, 'facture', 'P-1', '2026-11-20', 'EUR', ?, ?)""", (sid, t, t)).lastrowid
        con.execute("""INSERT INTO doc_lines(document_id, line_no, designation, quantity, unit, unit_price, amount)
                       VALUES (?, 1, 'PDT Agata sac 10 kg', 5, 'U', 8.9, 44.5)""", (did,))
        engine.verify_document(con, did)
    assert c.get(f"/api/documents/{did}").json()["lines"][0]["status"] != "ecart"
    r = c.put("/api/settings", json={"activity": "commerce", "group_one": "  rayon  ", "group_other": "rayons",
                                     "equivalences": "pomme de terre = pdt"})
    assert r.status_code == 200 and r.json()["reverifies"] >= 1 and r.json()["group_one"] == "rayon"
    info = c.get("/api/info").json()
    assert info["activity"] == "commerce" and info["activity_set"] is True and info["group_other"] == "rayons"
    # vérifié à nouveau avec les mots équivalents : 0,90 € de trop par sac
    ln = c.get(f"/api/documents/{did}").json()["lines"][0]
    assert ln["status"] == "ecart" and ln["diff_amount"] == pytest.approx(4.5)
    # le mot choisi est aussi celui des exports Excel
    assert "(sans rayon)" in _recap_title(c)
    c.put("/api/settings", json={"group_one": "", "group_other": ""})
    assert "(sans magasin)" in _recap_title(c)


def _recap_title(c) -> str:
    from io import BytesIO

    from openpyxl import load_workbook
    r = c.get("/api/chantiers/recap.xlsx", params={"norm": "", "lang": "fr"})
    assert r.status_code == 200, r.text
    ws = load_workbook(BytesIO(r.content)).active
    return " ".join(str(c.value) for row in ws.iter_rows(max_row=3) for c in row if c.value)


def test_activity_chosen_at_setup(tmp_path, monkeypatch):
    monkeypatch.setenv("VDF_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("VDF_NO_AUTO", "1")
    from vdf import config
    importlib.reload(config)
    from vdf import db, main
    importlib.reload(db)
    importlib.reload(main)
    from fastapi.testclient import TestClient

    with TestClient(main.app) as c:
        login_admin(c, activity="particulier")
        info = c.get("/api/info").json()
        assert info["activity"] == "particulier" and info["activity_set"] is True
    from vdf import i18n, normalize
    normalize.configure("autre", "")
    i18n.set_terms("autre")


def test_private_edition_starts_with_building(monkeypatch):
    from vdf import config, main
    if not (Path(config.__file__).parent / "editions" / "prive.json").exists():
        pytest.skip("édition privée absente (dépôt public)")
    monkeypatch.setenv("VDF_EDITION", "prive")
    config.edition.cache_clear()
    try:
        assert main._activity({}) == "batiment"
        assert main._activity({"activity": "commerce"}) == "commerce"
    finally:
        monkeypatch.delenv("VDF_EDITION")
        config.edition.cache_clear()
    assert main._activity({}) == "autre"


def test_existing_building_database_keeps_building_words(tmp_path, monkeypatch):
    """Base d'avant le réglage, qui a déjà des chantiers : elle reste en « Bâtiment »."""
    monkeypatch.setenv("VDF_DATA_DIR", str(tmp_path))
    from vdf import config
    importlib.reload(config)
    from vdf import db
    importlib.reload(db)
    db.init_db()
    with db.session() as con:
        con.execute("DELETE FROM settings WHERE key = 'activity'")
        t = db.now()
        con.execute("INSERT INTO suppliers(name, name_norm, created_at) VALUES ('X', 'X', ?)", (t,))
        con.execute("""INSERT INTO documents(supplier_id, doc_type, chantier, chantier_norm, currency, created_at,
                       updated_at) VALUES (1, 'facture', 'Villa Metz', 'VILLA METZ', 'EUR', ?, ?)""", (t, t))
    db.init_db()
    with db.session() as con:
        assert db.get_settings(con)["activity"] == "batiment"
    # base neuve : rien n'est choisi d'office
    other = tmp_path / "neuve"
    monkeypatch.setenv("VDF_DATA_DIR", str(other))
    importlib.reload(config)
    importlib.reload(db)
    db.init_db()
    with db.session() as con:
        assert db.get_settings(con)["activity"] == ""
