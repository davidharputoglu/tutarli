# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Double authentification (code à 6 chiffres du téléphone).

- Codes conformes à la norme (vecteurs de la RFC 6238) ; un code déjà utilisé est refusé.
- Après le mot de passe, aucune session n'est ouverte tant que le bon code n'est pas tapé.
- Les erreurs de code bloquent le compte ; les codes de secours ne servent qu'une fois.
- Désactiver demande le mot de passe et un code ; un administrateur peut l'enlever à quelqu'un d'autre.
- Le secret n'est jamais renvoyé par l'API et il est chiffré dans la base.
"""

import base64
import importlib
import json
import sqlite3

import pytest

from tests.helpers import ADMIN, login_admin


# ---------------------------------------------------------------------------------------------- codes

def test_rfc6238_vectors():
    from vdf import twofa
    secret = base64.b32encode(b"12345678901234567890").decode()
    assert twofa.code_at(secret, 59 // 30) == "287082"
    assert twofa.code_at(secret, 1111111109 // 30) == "081804"
    assert twofa.code_at(secret, 2000000000 // 30) == "279037"


def test_verify_window_and_replay():
    from vdf import twofa
    s = twofa.new_secret()
    now = 1_800_000_000
    step = now // 30
    assert twofa.verify(s, twofa.code_at(s, step), now=now) == step
    assert twofa.verify(s, twofa.code_at(s, step - 1), now=now) == step - 1       # horloge en retard
    assert twofa.verify(s, twofa.code_at(s, step + 1), now=now) == step + 1       # horloge en avance
    assert twofa.verify(s, twofa.code_at(s, step + 3), now=now) is None
    assert twofa.verify(s, twofa.code_at(s, step), last_step=step, now=now) is None  # déjà utilisé
    c = twofa.code_at(s, step)
    assert twofa.verify(s, f" {c[:3]} {c[3:]} ", now=now) == step                  # espaces tolérés
    assert twofa.verify(s, "abcdef", now=now) is None and twofa.verify(s, "", now=now) is None


def test_recovery_codes_once():
    from vdf import twofa
    codes = twofa.new_recovery_codes()
    assert len(codes) == 10 and len(set(codes)) == 10
    stored = twofa.hash_recovery(codes)
    assert codes[0] not in stored
    left = twofa.use_recovery(stored, codes[3].upper())
    assert twofa.recovery_left(left) == 9
    assert twofa.use_recovery(left, codes[3]) is None
    assert twofa.use_recovery(left, "zzzzz-zzzzz") is None


def test_seal_needs_the_installation_key():
    from vdf import twofa
    v = twofa.seal("SECRETSECRET", secret="cle-a")
    assert "SECRETSECRET" not in v
    assert twofa.unseal(v, secret="cle-a") == "SECRETSECRET"
    assert twofa.unseal(v, secret="cle-b") is None


def test_qr_code():
    from vdf import twofa
    s = twofa.new_secret()
    u = twofa.uri(s, "admin")
    assert u.startswith("otpauth://totp/") and f"secret={s}" in u and "digits=6" in u
    assert twofa.qr_svg(u).startswith("<svg")


# ---------------------------------------------------------------------------------------------- avec l'application

@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("VDF_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("VDF_NO_AUTO", "1")
    from vdf import config
    importlib.reload(config)
    from vdf import db, main, twofa
    importlib.reload(db)
    importlib.reload(main)
    from fastapi.testclient import TestClient

    clock = {"step": 60_000_000}
    monkeypatch.setattr(twofa, "current_step", lambda now=None: clock["step"])
    with TestClient(main.app) as c:
        login_admin(c)
        yield {"c": c, "clock": clock, "twofa": twofa, "db": db, "main": main}
    importlib.reload(config)


def _enable(c, password, clock, twofa):
    r = c.post("/api/me/2fa/debut", json={"password": password})
    assert r.status_code == 200, r.text
    secret = r.json()["secret"].replace(" ", "")
    r = c.post("/api/me/2fa/activer", json={"code": twofa.code_at(secret, clock["step"])})
    assert r.status_code == 200, r.text
    return secret, r.json()["recovery_codes"]


def _login(c, username, password):
    r = c.post("/api/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def test_full_flow(env):
    c, clock, twofa = env["c"], env["clock"], env["twofa"]
    assert c.get("/api/me/2fa").json()["enabled"] is False
    assert c.post("/api/me/2fa/debut", json={"password": "faux"}).json()["detail"]["k"] == "err.password_current"

    r = c.post("/api/me/2fa/debut", json={"password": ADMIN[1]})
    start = r.json()
    assert start["qr"].startswith("<svg") and start["uri"].startswith("otpauth://")
    secret = start["secret"].replace(" ", "")
    assert c.post("/api/me/2fa/activer", json={"code": "000000"}).json()["detail"]["k"] == "err.bad_code"
    r = c.post("/api/me/2fa/activer", json={"code": twofa.code_at(secret, clock["step"])})
    codes = r.json()["recovery_codes"]
    assert len(codes) == 10 and r.json()["enabled"] is True
    me = c.get("/api/me").json()
    assert me["twofa"] is True and "totp_secret" not in me
    assert secret not in c.get("/api/users").text and secret not in c.get("/api/me/2fa").text
    row = sqlite3.connect(env["db"].config.DB_PATH).execute("SELECT totp_secret, totp_recovery FROM users").fetchone()
    assert secret not in row[0] and codes[0] not in row[1]

    # connexion : mot de passe, puis code ; rien d'ouvert entre les deux
    c.post("/api/logout")
    assert _login(c, *ADMIN) == {"ok": True, "need_code": True}
    assert c.get("/api/me").status_code == 401
    r = c.post("/api/login/code", json={"code": "123456"})
    assert r.status_code == 401 and r.json()["detail"]["k"] == "err.bad_code"
    used = twofa.code_at(secret, clock["step"])  # celui de l'activation : déjà utilisé
    assert c.post("/api/login/code", json={"code": used}).status_code == 401
    clock["step"] += 1
    r = c.post("/api/login/code", json={"code": twofa.code_at(secret, clock["step"])})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["username"] == ADMIN[0] and c.get("/api/me").status_code == 200
    journal = c.get("/api/audit").json()["items"]
    assert any(a["action"] == "login" and a["detail"].get("via") == "2fa-code" for a in journal)

    # code de secours : une seule fois
    c.post("/api/logout")
    _login(c, *ADMIN)
    r = c.post("/api/login/code", json={"code": codes[0]})
    assert r.status_code == 200 and r.json()["recovery_left"] == 9
    c.post("/api/logout")
    _login(c, *ADMIN)
    assert c.post("/api/login/code", json={"code": codes[0]}).status_code == 401
    clock["step"] += 1
    assert c.post("/api/login/code", json={"code": twofa.code_at(secret, clock["step"])}).status_code == 200

    # nouveaux codes de secours : les anciens ne marchent plus
    r = c.post("/api/me/2fa/secours", json={"password": ADMIN[1]})
    new_codes = r.json()["recovery_codes"]
    assert set(new_codes).isdisjoint(codes) and r.json()["recovery_left"] == 10

    # désactiver : mot de passe + code
    r = c.post("/api/me/2fa/desactiver", json={"password": ADMIN[1], "code": "000000"})
    assert r.json()["detail"]["k"] == "err.bad_code"
    r = c.post("/api/me/2fa/desactiver", json={"password": ADMIN[1], "code": new_codes[1]})
    assert r.status_code == 200 and r.json()["enabled"] is False
    c.post("/api/logout")
    assert "user" in _login(c, *ADMIN)
    actions = [a["action"] for a in c.get("/api/audit").json()["items"]]
    assert {"twofa.on", "twofa.off", "twofa.recovery"} <= set(actions)


def test_wrong_codes_lock_the_account(env):
    c, clock, twofa = env["c"], env["clock"], env["twofa"]
    secret, _ = _enable(c, ADMIN[1], clock, twofa)
    c.post("/api/logout")
    _login(c, *ADMIN)
    for _ in range(4):
        assert c.post("/api/login/code", json={"code": "111111"}).json()["detail"]["k"] == "err.bad_code"
    assert c.post("/api/login/code", json={"code": "111111"}).status_code == 401
    # bloqué : même le bon code et le mot de passe sont refusés pendant un moment
    clock["step"] += 1
    r = c.post("/api/login/code", json={"code": twofa.code_at(secret, clock["step"])})
    assert r.status_code == 429 and r.json()["detail"]["k"] == "err.locked"
    assert c.post("/api/login", json={"username": ADMIN[0], "password": ADMIN[1]}).status_code == 429
    with env["db"].session() as con:
        rows = con.execute("SELECT detail FROM audit WHERE action = 'login.failed'").fetchall()
    assert sum('"step": "2fa"' in r[0] for r in rows) >= 5


def test_code_step_expires(env, monkeypatch):
    c, clock, twofa = env["c"], env["clock"], env["twofa"]
    secret, _ = _enable(c, ADMIN[1], clock, twofa)
    c.post("/api/logout")
    _login(c, *ADMIN)
    monkeypatch.setattr(env["main"], "TWOFA_DELAY", -1)
    clock["step"] += 1
    r = c.post("/api/login/code", json={"code": twofa.code_at(secret, clock["step"])})
    assert r.status_code == 401 and r.json()["detail"]["k"] == "err.twofa_expired"
    assert c.post("/api/login/code", json={"code": "000000"}).json()["detail"]["k"] == "err.twofa_expired"


def test_admin_reset_and_command_line(env):
    c, clock, twofa = env["c"], env["clock"], env["twofa"]
    r = c.post("/api/users", json={"username": "compta", "password": "mot-de-passe-compta", "role": "comptable",
                                   "temporary_password": False})
    uid = r.json()["id"]
    c.post("/api/logout")
    _login(c, "compta", "mot-de-passe-compta")
    _enable(c, "mot-de-passe-compta", clock, twofa)
    assert c.post(f"/api/users/{uid}/2fa/reset").status_code == 403   # pas le droit de gérer les comptes
    c.post("/api/logout")
    _login(c, *ADMIN)
    users = {u["username"]: u for u in c.get("/api/users").json()}
    assert users["compta"]["twofa"] is True
    me = c.get("/api/me").json()
    assert c.post(f"/api/users/{me['id']}/2fa/reset").json()["detail"]["k"] == "err.twofa_self"
    r = c.post(f"/api/users/{uid}/2fa/reset")
    assert r.status_code == 200 and r.json()["twofa"] is False
    assert "user.twofa_reset" in [a["action"] for a in c.get("/api/audit").json()["items"]]
    c.post("/api/logout")
    assert "user" in _login(c, "compta", "mot-de-passe-compta")

    # en ligne de commande, sur l'ordinateur qui héberge l'application
    _enable(c, "mot-de-passe-compta", clock, twofa)
    from vdf.__main__ import _twofa_off
    assert _twofa_off("inconnu") == 1
    assert _twofa_off("compta") == 0
    c.post("/api/logout")
    assert "user" in _login(c, "compta", "mot-de-passe-compta")


def test_restore_rekeys_phone_secrets(tmp_path):
    from vdf import backup, config, twofa
    p = tmp_path / "b.sqlite3"
    con = sqlite3.connect(p)
    con.execute("CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT)")
    con.execute("CREATE TABLE users(id INTEGER PRIMARY KEY, totp_secret TEXT, totp_pending TEXT)")
    con.execute("INSERT INTO users VALUES (1, ?, NULL)", (twofa.seal("JBSWY3DPEHPK3PXP", secret="autre-ordinateur"),))
    con.commit()
    con.close()
    backup._rekey_mail_passwords(p, "autre-ordinateur")
    sec, pend = sqlite3.connect(p).execute("SELECT totp_secret, totp_pending FROM users").fetchone()
    assert twofa.unseal(sec) == "JBSWY3DPEHPK3PXP" and pend is None and config.secret_key() != "autre-ordinateur"
    assert json.dumps(sec)  # texte simple
