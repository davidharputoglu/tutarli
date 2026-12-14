# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Sauvegarde chiffrée par mot de passe.

- Sans le mot de passe, rien n'est lisible (ni les données, ni la liste des fichiers).
- Un fichier modifié, coupé ou rallongé est refusé.
- La restauration remet tout : bases de toutes les entreprises, documents d'origine, mots de passe des boîtes mail
  (même venant d'un autre ordinateur) ; avec un mauvais mot de passe, rien n'est touché.
"""

import importlib
import io
import os
import zipfile

import pytest

from tests import samples
from tests.helpers import login_admin

PW = "cheval-batterie-agrafe"


# ---------------------------------------------------------------------------------------------- chiffrement

@pytest.fixture
def plain(tmp_path):
    p = tmp_path / "clair.bin"
    p.write_bytes(os.urandom(300_000) + b"FACTURE POINT.P 1,42" * 1000)
    return p


def _enc(plain, tmp_path, chunk=64 * 1024):
    from vdf import backup
    out = tmp_path / "s.vdfbak"
    backup.encrypt_file(plain, out, PW, {"app": "tutarli"}, chunk=chunk)
    return out


def test_round_trip_in_several_blocks(plain, tmp_path):
    from vdf import backup
    enc = _enc(plain, tmp_path)
    data = enc.read_bytes()
    assert data.startswith(backup.MAGIC) and b"FACTURE" not in data and b"POINT.P" not in data
    back = tmp_path / "retour.bin"
    header = backup.decrypt_file(enc, back, PW)
    assert back.read_bytes() == plain.read_bytes() and header["app"] == "tutarli"


def test_wrong_password_is_refused(plain, tmp_path):
    from vdf import backup
    enc = _enc(plain, tmp_path)
    with pytest.raises(backup.BackupError) as e:
        backup.decrypt_file(enc, tmp_path / "x", PW + "!")
    assert e.value.key == "err.backup_password"


@pytest.mark.parametrize("damage", ["flip", "cut_block", "cut_end", "append", "header", "swap"])
def test_modified_file_is_refused(plain, tmp_path, damage):
    from vdf import backup
    enc = _enc(plain, tmp_path)
    data = bytearray(enc.read_bytes())
    _h, _hb, offset = backup.read_header(enc)
    block = 4 + 64 * 1024 + 16
    if damage == "flip":
        data[-100] ^= 1
    elif damage == "cut_block":      # dernier bloc retiré : le fichier paraît complet, mais il ne l'est pas
        data = data[: offset + 2 * block]
    elif damage == "cut_end":
        data = data[:-10]
    elif damage == "append":
        data += data[offset: offset + block]
    elif damage == "header":         # en-tête en clair, mais authentifié
        i = data.index(b'"app": "tutarli"')
        data[i + 9: i + 16] = b"TUTARLI"
    elif damage == "swap":           # deux blocs échangés
        a = data[offset: offset + block]
        b = data[offset + block: offset + 2 * block]
        data[offset: offset + 2 * block] = b + a
    enc.write_bytes(bytes(data))
    with pytest.raises(backup.BackupError) as e:
        backup.decrypt_file(enc, tmp_path / "x", PW)
    assert e.value.key in ("err.backup_damaged", "err.backup_password")


def test_not_a_backup(tmp_path):
    from vdf import backup
    p = tmp_path / "facture.pdf"
    p.write_bytes(b"%PDF-1.4 ...")
    with pytest.raises(backup.BackupError) as e:
        backup.decrypt_file(p, tmp_path / "x", PW)
    assert e.value.key == "err.backup_not_ours"


def test_short_password_is_refused():
    from vdf import backup
    with pytest.raises(backup.BackupError) as e:
        backup.check_password("court")
    assert e.value.key == "err.backup_password_short" and e.value.params == {"n": backup.MIN_PASSWORD}


# ---------------------------------------------------------------------------------------------- avec l'application

@pytest.fixture(scope="module")
def env(tmp_path_factory):
    os.environ["VDF_DATA_DIR"] = str(tmp_path_factory.mktemp("data-sauvegarde"))
    os.environ["VDF_NO_AUTO"] = "1"
    from vdf import config
    importlib.reload(config)
    from vdf import db, main
    importlib.reload(db)
    importlib.reload(main)
    from fastapi.testclient import TestClient

    files = samples.make_all(tmp_path_factory.mktemp("fichiers-sauvegarde"))
    with TestClient(main.app) as c:
        login_admin(c, activity="batiment")
        yield {"c": c, "files": files, "db": db, "config": config}
    os.environ.pop("VDF_NO_AUTO", None)


def _import(c, path, headers=None):
    with open(path, "rb") as f:
        r = c.post("/api/documents/import", files={"file": (os.path.basename(path), f)}, headers=headers or {})
    assert r.status_code == 200, r.text
    return r.json()["documents"][0]


def test_encrypted_backup_and_restore(env):
    c, config = env["c"], env["config"]
    from tests.helpers import ADMIN
    sid = c.post("/api/suppliers", json={"name": samples.SUPPLIER, "siret": samples.SIRET}).json()["id"]
    c.post(f"/api/suppliers/{sid}/prices", json={"reference": "PAR20", "designation": "Parpaing creux 20x20x50",
                                                 "unit": "U", "price": 1.25})
    doc = _import(c, env["files"]["invoice_pdf"])
    assert c.put("/api/envoi", json={"smtp_host": "smtp.exemple.fr", "smtp_password": "secret-smtp-123"}).status_code == 200
    b = c.post("/api/entreprises", json={"name": "Épicerie du Coin", "activity": "commerce"}).json()["id"]
    c.post("/api/suppliers", json={"name": "Metro"}, headers={"X-Entreprise": str(b)})

    # mot de passe trop court : refusé, rien n'est produit
    r = c.post("/api/backup/chiffree", data={"password": "court"})
    assert r.status_code == 400 and r.json()["detail"]["k"] == "err.backup_password_short"
    r = c.post("/api/backup/chiffree", data={"password": PW})
    assert r.status_code == 200, r.text
    assert "sauvegarde-" in r.headers["content-disposition"] and ".vdfbak" in r.headers["content-disposition"]
    saved = r.content
    assert saved.startswith(b"VDFBAK1\n") and b"Parpaing" not in saved and b"Metro" not in saved
    assert not list((config.DATA_DIR / ".travail-sauvegarde").glob("*/*"))   # rien ne traîne en clair

    # on abîme les données après la sauvegarde
    c.delete(f"/api/documents/{doc['id']}")
    c.delete(f"/api/suppliers/{sid}")
    later = c.post("/api/entreprises", json={"name": "Créée après"}).json()["id"]
    # une autre installation : autre clé pour les mots de passe des boîtes mail
    (config.DATA_DIR / ".secret").write_text("cle-d-un-autre-ordinateur", encoding="utf-8")

    # mauvais mot de passe : rien n'est touché
    r = c.post("/api/backup/restaurer", files={"file": ("s.vdfbak", io.BytesIO(saved))}, data={"password": PW + "x"})
    assert r.status_code == 400 and r.json()["detail"]["k"] == "err.backup_password"
    assert c.get("/api/suppliers").json() == []
    r = c.post("/api/backup/restaurer", files={"file": ("s.vdfbak", io.BytesIO(saved))}, data={"password": PW})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["documents"] >= 1 and [x["name"] for x in out["companies"]][1] == "Épicerie du Coin"
    assert (config.DATA_DIR / "avant-restauration").exists()

    # reconnecté avec les comptes de la sauvegarde
    assert c.get("/api/suppliers").status_code == 401
    assert c.post("/api/login", json={"username": ADMIN[0], "password": ADMIN[1]}).status_code == 200
    sups = c.get("/api/suppliers").json()
    assert [s["name"] for s in sups] == [samples.SUPPLIER]
    docs = c.get("/api/documents").json()
    assert len(docs) == 1
    assert c.get(f"/api/documents/{docs[0]['id']}/fichier").status_code == 200   # le PDF d'origine est revenu
    assert [s["name"] for s in c.get("/api/suppliers", headers={"X-Entreprise": str(b)}).json()] == ["Metro"]
    ids = [x["id"] for x in c.get("/api/info").json()["companies"]]
    assert later not in ids and b in ids
    # mot de passe d'envoi des mails relu avec la clé de cet ordinateur
    from vdf import db, mailer
    with db.session(db.MAIN) as con:
        assert mailer.reveal(mailer.settings(con)["smtp_password"]) == "secret-smtp-123"
    # la restauration est dans le journal
    acts = [i["action"] for i in c.get("/api/audit", params={"action": "backup"}).json()["items"]]
    assert "backup.restore" in acts


def test_restore_refuses_a_backup_without_administrator(env, tmp_path):
    """Une sauvegarde sans aucun administrateur actif fermerait l'application : refusée."""
    from vdf import backup, config, db
    work = tmp_path / "w"
    work.mkdir()
    zpath, _m = backup.build_archive(work)
    z = zipfile.ZipFile(zpath)
    stage = tmp_path / "s"
    z.extractall(stage)
    import sqlite3
    con = sqlite3.connect(stage / "base" / config.DB_PATH.name)
    con.execute("UPDATE users SET active = 0")
    con.commit()
    con.close()
    import hashlib
    import json
    m = json.loads((stage / "manifeste.json").read_text())
    for rel in m["databases"]:
        m["databases"][rel] = hashlib.sha256((stage / rel).read_bytes()).hexdigest()
    (stage / "manifeste.json").write_text(json.dumps(m))
    z2 = tmp_path / "modifie.zip"
    with zipfile.ZipFile(z2, "w") as out:
        for p in stage.rglob("*"):
            if p.is_file():
                out.write(p, p.relative_to(stage).as_posix())
    enc = tmp_path / "s.vdfbak"
    backup.encrypt_file(z2, enc, PW)
    with pytest.raises(backup.BackupError) as e:
        backup.restore(enc, PW, tmp_path / "w2")
    assert e.value.key == "err.backup_no_admin"
    with db.session(db.MAIN) as con:   # rien n'a changé
        assert con.execute("SELECT COUNT(*) FROM users WHERE is_admin = 1 AND active = 1").fetchone()[0] >= 1


def test_command_line_decrypts(env, tmp_path, monkeypatch, capsys):
    from vdf import backup
    work = tmp_path / "w"
    work.mkdir()
    out, _m = backup.create(PW, work)
    monkeypatch.setenv("VDF_BACKUP_PASSWORD", PW)
    assert backup._cli(["dechiffrer", str(out), str(tmp_path / "a.zip")]) == 0
    names = zipfile.ZipFile(tmp_path / "a.zip").namelist()
    assert "manifeste.json" in names and "base/vdf.sqlite3" in names
    monkeypatch.setenv("VDF_BACKUP_PASSWORD", "faux-mot-de-passe")
    assert backup._cli(["dechiffrer", str(out), str(tmp_path / "b.zip")]) == 1
    assert not (tmp_path / "b.zip").exists()
