# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Test de bout en bout sur les fichiers d'exemple fictifs : import liste de prix, factures dans tous
les formats, écarts, prix manquants, complément de la liste, récap chantier, exports."""

import importlib
import os
from pathlib import Path

import pytest

from tests.helpers import login_admin


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    data = tmp_path_factory.mktemp("data")
    os.environ["VDF_DATA_DIR"] = str(data)
    from vdf import config
    importlib.reload(config)
    from vdf import db, main
    importlib.reload(db)
    importlib.reload(main)
    from fastapi.testclient import TestClient

    from tests import samples
    files = samples.make_all(tmp_path_factory.mktemp("samples"))
    with TestClient(main.app) as c:
        login_admin(c)
        c.files = files
        yield c


def _up(c, url, path, **form):
    with open(path, "rb") as f:
        r = c.post(url, files={"file": (Path(path).name, f)}, data=form)
    assert r.status_code == 200, r.text
    return r.json()


def test_full_flow(client):
    c = client
    sup = c.post("/api/suppliers", json={"name": "Negoce Demo Matériaux", "siret": "123 456 789 00011"}).json()
    r = _up(c, f"/api/suppliers/{sup['id']}/prices/import", c.files["price_list"])
    assert r["ajoutes"] == 9 and r["colonnes"]["price_net"] == "Prix net HT"

    # facture PDF texte
    r = _up(c, "/api/documents/import", c.files["invoice_pdf"])
    d = r["documents"][0]
    s = d["summary"]
    assert d["supplier_name"] == "Negoce Demo Matériaux"          # reconnu par le SIRET
    assert d["chantier"] == "MAISON DUPONT - WOIPPY"
    assert s["n_lines"] == 7 and s["ok"] == 2 and s["ecart"] == 3 and s["manquant"] == 2
    assert s["a_reclamer"] == pytest.approx(10.00 + 15.20)        # ciment +0,25×40, montants +0,19×80
    assert s["en_votre_faveur"] == pytest.approx(5.00)            # fer HA10 4,80 au lieu de 4,90
    assert s["total_coherent"] is True
    doc = c.get(f"/api/documents/{d['id']}").json()

    # doublon refusé
    assert _up(c, "/api/documents/import", c.files["invoice_pdf"])["documents"][0]["doublon"] is True

    # compléter la liste avec le mortier colle (prix manquant)
    mortier = next(ln for ln in doc["lines"] if ln["reference"] == "106789")
    assert mortier["status"] == "manquant"
    r = c.post(f"/api/lines/{mortier['id']}/add-price", json={"price": 14.50, "confirmed": True}).json()
    ln = next(x for x in r["document"]["lines"] if x["reference"] == "106789")
    assert ln["status"] == "ecart" and ln["diff_amount"] == pytest.approx(0.40 * 12)

    # Factur-X (chantier 2) + avoir UBL + scan OCR + CSV multi-factures
    fx = _up(c, "/api/documents/import", c.files["facturx"])["documents"][0]
    assert fx["chantier"] == "RENOVATION RUE DES JARDINS METZ" and fx["summary"]["ecart"] == 1
    assert fx["summary"]["a_reclamer"] == pytest.approx(0.25 * 120)
    av = _up(c, "/api/documents/import", c.files["ubl"])["documents"][0]
    assert av["summary"]["ok"] == 1
    scan = _up(c, "/api/documents/import", c.files["scan"])["documents"][0]
    assert scan["summary"]["n_lines"] == 3 and scan["summary"]["a_reclamer"] == pytest.approx(0.07 * 120)
    csv_docs = _up(c, "/api/documents/import", c.files["csv"], supplier_id=str(sup["id"]))["documents"]
    assert len(csv_docs) == 2

    # récap par chantier
    chs = {ch["chantier"]: ch for ch in c.get("/api/chantiers").json()}
    dupont = chs["MAISON DUPONT - WOIPPY"]
    # facture 1 (1809,60) − avoir (69,50) + facture CSV (79,90)
    assert dupont["total_achats_ht"] == pytest.approx(1809.60 - 69.50 + 79.90)
    rec = c.get("/api/chantiers/recap", params={"norm": dupont["chantier_norm"]}).json()
    plaque = next(a for a in rec["articles"] if a["reference"] == "102340")
    assert plaque["quantite"] == pytest.approx(60 - 10)

    # prix manquants restants (livraison) + exports Excel
    miss = c.get("/api/missing").json()
    assert [m["reference"] for m in miss] == ["LIVR01"]
    for url in [f"/api/documents/{d['id']}/rapport.xlsx", "/api/ecarts.xlsx", "/api/missing.xlsx",
                f"/api/chantiers/recap.xlsx?norm={dupont['chantier_norm']}", f"/api/suppliers/{sup['id']}/prices.xlsx"]:
        r = c.get(url)
        assert r.status_code == 200 and r.content[:2] == b"PK", url

    dash = c.get("/api/dashboard").json()
    assert dash["a_reclamer"] > 0 and dash["lignes_sans_prix"] == 1
    assert [x["devise"] for x in dash["par_devise"]] == ["EUR"]


def test_translations(client):
    """Messages, erreurs et exports Excel dans la langue demandée."""
    import io

    from openpyxl import load_workbook

    c = client
    r = c.get("/api/documents/999999", headers={"Accept-Language": "tr"})
    assert r.status_code == 404 and r.json()["detail"] == {"k": "err.doc_not_found"}
    d = next(x for x in c.get("/api/documents").json() if x["number"] == "FA2026-10452")
    for lang, word in (("fr", "Contrôle"), ("en", "Check"), ("tr", "Kontrol")):
        wb = load_workbook(io.BytesIO(c.get(f"/api/documents/{d['id']}/rapport.xlsx?lang={lang}").content))
        assert wb.active.title == word
    info = c.get("/api/info").json()
    assert {"fr", "en", "tr"} <= set(info["ui_languages"])


def test_tolerance_setting(client):
    c = client
    r = c.put("/api/settings", json={"tolerance_pct": "5"}).json()
    assert r["tolerance_pct"] == "5"
    docs = c.get("/api/documents").json()
    fx = next(d for d in docs if d["number"] == "FA2026-10777")
    assert fx["summary"]["ecart"] == 1          # 4,45 vs 4,20 = +6 % > 5 %
    c.put("/api/settings", json={"tolerance_pct": "0"})
