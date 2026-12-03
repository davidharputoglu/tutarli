# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Essai « comme en vrai », sans vraie facture : documents fictifs imitant les mises en page des négoces de
matériaux (voir tests/samples_negoce.py). Tarif client Excel avec familles et EAN, facture PDF de deux pages,
la même facture photographiée page par page, devis sans codes (« agglos »), facture d'avoir, export CSV Windows,
tarif PDF d'un second fournisseur, récapitulatif du chantier."""

import importlib
import os
from pathlib import Path

import pytest

from tests.helpers import login_admin
from tests import samples_negoce as S


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    data = tmp_path_factory.mktemp("data-negoce")
    os.environ["VDF_DATA_DIR"] = str(data)
    from vdf import config
    importlib.reload(config)
    from vdf import db, main
    importlib.reload(db)
    importlib.reload(main)
    from fastapi.testclient import TestClient

    files = S.make_all(tmp_path_factory.mktemp("negoce"))
    with TestClient(main.app) as c:
        login_admin(c, activity="batiment")
        c.files = files
        sup = c.post("/api/suppliers", json={"name": "Négoce Exemple BTP", "siret": S.SIRET}).json()
        c.sid = sup["id"]
        r = _up(c, f"/api/suppliers/{c.sid}/prices/import", files["tarif_xlsx"])
        c.price_import = r
        yield c


def _up(c, url, path, **form):
    with open(path, "rb") as f:
        r = c.post(url, files={"file": (Path(path).name, f)}, data=form)
    assert r.status_code == 200, r.text
    return r.json()


def _lines(c, did):
    return {(ln["reference"] or ln["designation"]): ln for ln in c.get(f"/api/documents/{did}").json()["lines"]}


def test_tarif_excel(client):
    r = client.price_import
    # familles, lignes vides et onglet « conditions générales » ignorés ; colonne EAN non prise pour la référence
    assert r["ajoutes"] == S.PRICE_COUNT
    assert r["colonnes"]["reference"] == "Réf. article" and r["colonnes"]["price_net"] == "Prix net HT"
    prices = {p["reference"]: p for p in client.get(f"/api/suppliers/{client.sid}/prices").json()["items"]}
    assert prices["340905"]["price"] == pytest.approx(5.53)        # prix net absent : public − remise
    assert prices["220310"]["price"] == pytest.approx(7.85)
    assert prices["330507"]["unit"] == "M2"


def test_facture_pdf_deux_pages(client):
    c = client
    d = _up(c, "/api/documents/import", c.files["facture_pdf"])["documents"][0]
    s = d["summary"]
    assert d["number"] == S.INVOICE_NUMBER and d["chantier"] == S.CHANTIER
    assert d["supplier_name"] == "Négoce Exemple BTP"
    assert s["n_lines"] == len(S.INVOICE_P1) + len(S.INVOICE_P2)       # « À reporter » / « Report » ignorés
    assert s["total_coherent"] is True
    assert s["ecart"] == S.EXPECTED["ecart"]
    assert s["a_reclamer"] == pytest.approx(S.EXPECTED["a_reclamer"])
    lines = _lines(c, d["id"])
    assert {k for k, ln in lines.items() if ln["status"] == "manquant"} == S.EXPECTED["manquant"]
    assert lines["210047"]["status"] == "ok"                       # « AGGLO CREUX » : même code que « Bloc béton »
    assert lines["PALCONS"]["designation"] == "Consigne palette bois"
    # même fichier une seconde fois : doublon
    again = _up(c, "/api/documents/import", c.files["facture_pdf"])["documents"][0]
    assert again["doublon"] is True
    c.delete(f"/api/documents/{d['id']}")


def test_facture_photographiee_page_par_page(client):
    c = client
    p1 = _up(c, "/api/documents/import", c.files["facture_scan"])["documents"][0]
    assert p1["number"] == S.INVOICE_NUMBER and p1["summary"]["n_lines"] == len(S.INVOICE_P1)
    p2 = _up(c, "/api/documents/import", c.files["facture_scan_p2"])["documents"][0]
    assert p2.get("page_ajoutee") is True and p2["id"] == p1["id"]
    s = p2["summary"]
    assert s["n_lines"] == len(S.INVOICE_P1) + len(S.INVOICE_P2)
    assert s["total_coherent"] is True                               # total HT lu en bas de la page 2
    assert s["manquant"] == len(S.EXPECTED["manquant"])
    assert s["ecart"] + s["a_verifier"] >= S.EXPECTED["ecart"]
    # la même page une seconde fois : doublon, rien n'est ajouté
    again = _up(c, "/api/documents/import", c.files["facture_scan_p2"])["documents"][0]
    assert again["doublon"] is True
    assert c.get(f"/api/documents/{p1['id']}").json()["summary"]["n_lines"] == s["n_lines"]
    c.delete(f"/api/documents/{p1['id']}")


def test_devis_sans_codes_agglos(client):
    c = client
    d = _up(c, "/api/documents/import", c.files["devis_pdf"])["documents"][0]
    assert d["chantier"] == S.QUOTE_CHANTIER
    doc = c.get(f"/api/documents/{d['id']}").json()
    assert doc["doc_type"] == "devis"
    lines = _lines(c, d["id"])
    # « agglos » = parpaings = « bloc béton » du tarif
    assert lines["Agglos creux 20x20x50 B40"]["status"] == "ok"
    assert lines["Agglos creux 20x20x50 B40"]["expected_price"] == pytest.approx(1.42)
    assert lines["Agglos d'angle 20x20x50"]["status"] == "ok"
    ba13 = lines["Plaque de plâtre BA13 standard 2500x1200"]
    assert ba13["status"] == "ecart" and ba13["diff_amount"] == pytest.approx(18.40)
    assert lines["Sable 0/4 lavé big bag 1T"]["status"] == "ok"
    assert lines["Location bétonnière 1 journée"]["status"] == "manquant"


def test_facture_d_avoir(client):
    c = client
    d = _up(c, "/api/documents/import", c.files["avoir_pdf"])["documents"][0]
    doc = c.get(f"/api/documents/{d['id']}").json()
    assert doc["doc_type"] == "avoir" and doc["number"] == "26AV000123"
    lines = _lines(c, d["id"])
    assert lines["210045"]["status"] == "ok" and lines["PALCONS"]["status"] == "manquant"
    assert d["summary"]["total_coherent"] is True


def test_export_csv_windows(client):
    c = client
    docs = _up(c, "/api/documents/import", c.files["export_csv"], supplier_id=str(c.sid))["documents"]
    assert [d["number"] for d in docs] == ["26F0012401", "26F0012402"]
    assert docs[0]["chantier"] == "Les Tilleuls"
    l1 = _lines(c, docs[0]["id"])
    assert l1["320014"]["status"] == "ecart" and l1["320014"]["diff_amount"] == pytest.approx(5.60)
    assert l1["220310"]["designation"].startswith("Ciment gris")    # accents lus en cp1252
    assert _lines(c, docs[1]["id"])["520399"]["status"] == "manquant"


def test_recap_chantier(client):
    c = client
    ch = {x["chantier_norm"]: x for x in c.get("/api/chantiers").json()}
    assert "LES TILLEULS" in ch                                     # « CHANTIER LES TILLEULS » et « Les Tilleuls »
    r = c.get("/api/chantiers/recap", params={"norm": "LES TILLEULS"}).json()
    # avoir (−73,40) déduit, export CSV (257,80) ajouté
    assert r["total_achats_ht"] == pytest.approx(-73.40 + 257.80)
    assert {a["reference"] for a in r["articles"]} >= {"210045", "220310", "320014"}


def test_tarif_pdf_plusieurs_pages(client):
    c = client
    sup = c.post("/api/suppliers", json={"name": "Quincaillerie Exemple Pro"}).json()
    r = _up(c, f"/api/suppliers/{sup['id']}/prices/import", c.files["tarif_pdf"])
    unique = {code for code, *_ in S.TARIF_PDF}
    assert r["ajoutes"] == len(unique)
    items = {p["reference"]: p for p in c.get(f"/api/suppliers/{sup['id']}/prices").json()["items"]}
    assert items["QX1000"]["designation"] == "Vis bois tête fraisée 3x16 boîte de 200"
    assert items["QX1000"]["unit"] == "BTE" and items["QC2003"]["unit"] == "PAQ"
    assert items["QS3005"]["price"] == pytest.approx(7.90)


def test_facture_prix_au_mille_et_milliers(client):
    """Prix au cent et au mille, remise « -35 % » sans prix net, point des milliers, TVA % en fin de ligne."""
    from vdf.parsers import parse_document

    d = parse_document(client.files["facture_fmt2_pdf"])[0]
    assert d["number"] == "F-2026-11-0098" and d["chantier"].startswith("RÉSIDENCE DES ACACIAS")
    assert [ln["quantity"] for ln in d["lines"]] == S.FMT2_QTY
    assert [ln["amount"] for ln in d["lines"]] == [r[-1] for r in S.INVOICE_FMT2]
    assert d["total_ht"] == pytest.approx(sum(r[-1] for r in S.INVOICE_FMT2))
    assert d["warnings"] == []                                      # somme des lignes = total HT
    assert d["lines"][1]["unit_price"] == pytest.approx(0.0147)     # 21,00 le mille, −30 %



def test_lignes_ocr_difficiles():
    """Quantité collée à l'unité (« 3U ») ; quantité illisible : la ligne n'est pas devinée avec le « 1 » de « 1 T »."""
    from vdf.parsers.textinvoice import parse_item_line as P

    ln = P("230018   Sable 0/4 lavé big bag 1 T   3U   89,00   30,00   62,30   186,90 1")
    assert (ln["quantity"], ln["unit"], ln["amount"]) == (3, "U", 186.90)
    assert P("230018   Sable 0/4 lavé big bag 1 T      89,00   30,00   62,30   186,90 1") is None
    ln = P("Sable 0/4 lavé big bag 1T             4  U          62,30       249,20")
    assert ln["designation"] == "Sable 0/4 lavé big bag 1T" and ln["quantity"] == 4
    ln = P("TRANSP   Participation transport camion grue   1   FORFAIT   75,00   75,00   20,00   90,00")
    assert ln["amount"] == 75.00                                    # colonne TTC en fin de ligne
