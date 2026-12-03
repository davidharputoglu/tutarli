# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""OCR multilingue : factures fictives en turc, russe, arabe et facture française pivotée.
Ces tests nécessitent Tesseract avec les langues fra, tur, eng, rus, ara et osd ; ils sont ignorés sinon."""

import importlib
import os
from pathlib import Path

import pytest

from vdf.parsers import ocr
from tests.helpers import login_admin

pytestmark = pytest.mark.skipif(not ocr.tesseract_exe(), reason="Tesseract absent")


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    os.environ["VDF_DATA_DIR"] = str(tmp_path_factory.mktemp("data-intl"))
    from vdf import config
    importlib.reload(config)
    from vdf import db, main
    importlib.reload(db)
    importlib.reload(main)
    from fastapi.testclient import TestClient

    from tests import samples, samples_intl
    files = samples_intl.make_all(tmp_path_factory.mktemp("intl"))
    fr = samples.make_all(tmp_path_factory.mktemp("fr"))
    rot = tmp_path_factory.mktemp("rot") / "pivotee.png"
    samples_intl.french_rotated(rot, fr["scan"])
    files["rot"] = rot
    with TestClient(main.app) as c:
        login_admin(c)
        c.files = files
        yield c


def _import(c, path):
    with open(path, "rb") as f:
        r = c.post("/api/documents/import", files={"file": (Path(path).name, f)})
    assert r.status_code == 200, r.text
    return c.get(f"/api/documents/{r.json()['documents'][0]['id']}").json()


def test_settings_and_catalog(client):
    c = client
    r = c.put("/api/settings", json={"ocr_langs": "fra,tur,eng,rus,ara"})
    assert r.status_code == 200
    assert c.put("/api/settings", json={"ocr_langs": "xx"}).status_code == 400
    info = c.get("/api/ocr").json()
    codes = {l["code"]: l for l in info["langues"]}
    assert len(codes) > 120
    assert codes["tur"]["turcique"] and codes["tuk"]["sans_modele_propre"]
    assert codes["tuk"]["modeles"] == ["script/Latin", "tur"]
    assert info["actives"] == ["fra", "tur", "eng", "rus", "ara"]


def test_turkish_invoice(client):
    c = client
    sup = c.post("/api/suppliers", json={"name": "DEMO YAPI MARKET"}).json()
    for ref, des, unit, price in [("TR1001", "Gazbeton blok 60x25x20", "ADET", 38.50),
                                  ("TR2002", "Çimento CEM I 42,5 R", "TORBA", 179.00),
                                  ("TR3003", "Alçı levha 12,5 mm", "ADET", 142.75)]:
        c.post(f"/api/suppliers/{sup['id']}/prices", json={"reference": ref, "designation": des, "unit": unit, "price": price})
    d = _import(c, c.files["tr"])
    assert d["supplier_name"] == "DEMO YAPI MARKET"           # reconnu par le nom sur la facture
    assert d["number"] == "TRK2026000045" and d["chantier"] == "KONUT PROJESİ ÇAYYOLU"
    assert d["summary"]["total_coherent"] is True
    s = d["summary"]
    assert s["ok"] == 2 and s["ecart"] == 1 and s["a_reclamer"] == pytest.approx(6.0 * 40)
    assert d["raw_text"] and all(ln["ocr_conf"] for ln in d["lines"])
    assert d["currency"] == "TRY"                                # jamais additionné aux euros
    dash = c.get("/api/dashboard").json()
    assert {x["devise"] for x in dash["par_devise"]} == {"TRY"}


def test_russian_invoice(client):
    d = _import(client, client.files["ru"])
    assert d["number"] == "2026-145" and d["chantier"] == "Жилой дом Северный"
    assert d["summary"]["n_lines"] == 2 and d["summary"]["total_coherent"] is True
    assert {ln["unit"] for ln in d["lines"]} == {"шт", "мешок"}


# Tesseract ne lit pas exactement pareil selon le processeur (jeux d'instructions) : sur les machines de GitHub,
# les lignes de cette facture arabe fabriquée ne sont pas toujours reconnues. L'essai reste obligatoire ailleurs.
@pytest.mark.xfail(os.environ.get("GITHUB_ACTIONS") == "true", strict=False,
                   reason="lecture OCR arabe différente sur les machines de GitHub")
def test_arabic_invoice(client):
    d = _import(client, client.files["ar_latin"])
    assert d["number"] == "2026077" and d["chantier"] == "فيلا الربيع"
    assert d["summary"]["n_lines"] == 2 and d["total_ht_doc"] == pytest.approx(1910.0)


def test_rotated_photo_and_ocr_reader(client):
    c = client
    d = _import(c, c.files["rot"])
    assert d["number"] == "FA2026-10901" and d["summary"]["n_lines"] == 3
    assert any(isinstance(w, dict) and w["k"] == "w.rotated" for w in d["warnings"])
    with open(c.files["tr"], "rb") as f:
        r = c.post("/api/ocr/lire", files={"file": ("tr.png", f)}).json()
    assert r["langue_detectee"] == "tur" and len(r["lignes"]) == 3 and r["mots"]
