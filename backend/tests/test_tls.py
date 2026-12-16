# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Connexion sécurisée (HTTPS).

- Le certificat créé par l'application est accepté par un vrai client TLS qui fait confiance à l'autorité locale.
- L'autorité locale ne peut signer que pour le réseau local : même volée, sa clé ne sert pas pour un site internet.
- Le certificat est renouvelé avant d'expirer et quand une adresse s'ajoute ; l'autorité, elle, reste la même
  (on ne la réinstalle pas sur les appareils), sauf si l'adresse ajoutée sort du réseau local.
- Le réglage de config.env l'emporte sur celui de Paramètres ; tout changement est noté dans le journal.
"""

import datetime as dt
import importlib
import json
import os
import socket
import ssl
import threading
import time
import urllib.request

import pytest

from tests.helpers import login_admin


@pytest.fixture
def tls_env(tmp_path, monkeypatch):
    monkeypatch.setenv("VDF_DATA_DIR", str(tmp_path))
    for k in ("VDF_HTTPS", "VDF_HTTPS_NOMS", "VDF_HTTPS_CERT", "VDF_HTTPS_KEY"):
        monkeypatch.delenv(k, raising=False)
    from vdf import config, tls
    importlib.reload(config)
    yield tls
    importlib.reload(config)


def _cert(path):
    from cryptography import x509
    return x509.load_pem_x509_certificate(path.read_bytes())


def _sans(cert):
    from cryptography import x509
    san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    return {str(v) for v in san.get_values_for_type(x509.DNSName) + san.get_values_for_type(x509.IPAddress)}


def test_setting_priorities(tls_env, monkeypatch, tmp_path):
    tls = tls_env
    assert tls.setting() == ("off", "app") and tls.scheme() == "http"
    tls.choose(True)
    assert tls.setting() == ("auto", "app") and tls.scheme() == "https"
    tls.choose(False)
    assert tls.setting() == ("off", "app")
    monkeypatch.setenv("VDF_HTTPS", "oui")
    assert tls.setting() == ("auto", "env")
    with pytest.raises(tls.TLSError) as e:
        tls.choose(False)
    assert e.value.key == "err.https_env"
    monkeypatch.setenv("VDF_HTTPS", "non")
    assert tls.setting() == ("off", "env")
    monkeypatch.setenv("VDF_HTTPS", "")
    monkeypatch.setenv("VDF_HTTPS_CERT", str(tmp_path / "c.pem"))
    monkeypatch.setenv("VDF_HTTPS_KEY", str(tmp_path / "k.pem"))
    assert tls.setting() == ("files", "env")
    with pytest.raises(tls.TLSError) as e:
        tls.prepare()
    assert e.value.key == "err.https_file"


def test_clean_name():
    from vdf import tls
    assert tls.clean_name("Serveur.Local:8470") == "serveur.local"
    assert tls.clean_name("192.168.1.20:8470") == "192.168.1.20"
    assert tls.clean_name("[fe80::1]:8470") == "fe80::1"
    assert tls.clean_name("::1") == "::1"
    for bad in ("", "a b", "x" * 300, "evil.com/path", "<script>", "-bad.local"):
        assert tls.clean_name(bad) is None


def test_auto_certificate_and_local_authority(tls_env, monkeypatch):
    tls = tls_env
    from cryptography import x509
    from cryptography.hazmat.primitives.asymmetric import ec

    monkeypatch.setenv("VDF_HTTPS_NOMS", "192.168.1.20, nas.local")
    r = tls.ensure_auto()
    assert r == {"ca_changed": False, "cert_changed": True}  # première fois : rien à réinstaller
    d = tls.folder()
    ca, srv = _cert(d / "autorite.crt"), _cert(d / "serveur.crt")
    # signé par l'autorité, pour un serveur, avec toutes les adresses
    ca.public_key().verify(srv.signature, srv.tbs_certificate_bytes, ec.ECDSA(srv.signature_hash_algorithm))
    assert srv.issuer == ca.subject
    names = _sans(srv)
    assert {"localhost", "127.0.0.1", "::1", "192.168.1.20", "nas.local", socket.gethostname().lower()} <= names
    assert x509.oid.ExtendedKeyUsageOID.SERVER_AUTH in srv.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    assert srv.not_valid_after_utc - srv.not_valid_before_utc <= dt.timedelta(days=398)
    # autorité limitée au réseau local
    bc = ca.extensions.get_extension_for_class(x509.BasicConstraints)
    assert bc.value.ca and bc.value.path_length == 0 and bc.critical
    nc = ca.extensions.get_extension_for_class(x509.NameConstraints)
    assert nc.critical
    dns = {g.value for g in nc.value.permitted_subtrees if isinstance(g, x509.DNSName)}
    assert {"localhost", "local", "lan"} <= dns and "com" not in dns and "fr" not in dns
    if os.name == "posix":
        for f in ("autorite.key", "serveur.key"):
            assert (d / f).stat().st_mode & 0o077 == 0
    # rien ne change si on relance
    fp = ca.fingerprint(ca.signature_hash_algorithm)
    assert tls.ensure_auto() == {"ca_changed": False, "cert_changed": False}
    # une adresse du réseau local en plus : nouveau certificat, même autorité
    tls.add_name("10.0.0.7:8470")
    assert tls.ensure_auto() == {"ca_changed": False, "cert_changed": True}
    assert "10.0.0.7" in _sans(_cert(d / "serveur.crt"))
    assert _cert(d / "autorite.crt").fingerprint(ca.signature_hash_algorithm) == fp
    # une adresse hors réseau local : l'autorité doit être refaite (et réinstallée)
    tls.add_name("factures.exemple.fr")
    assert tls.ensure_auto()["ca_changed"] is True
    assert "factures.exemple.fr" in _sans(_cert(d / "serveur.crt"))


def test_renewed_before_expiry(tls_env, monkeypatch):
    tls = tls_env
    monkeypatch.setattr(tls, "CERT_DAYS", 20)
    tls.ensure_auto()
    first = _cert(tls.folder() / "serveur.crt").serial_number
    assert tls.ensure_auto()["cert_changed"] is True  # expire dans moins de 30 jours
    assert _cert(tls.folder() / "serveur.crt").serial_number != first


def test_real_tls_handshake(tls_env):
    """Un vrai serveur web en https:// ; le client ne fait confiance qu'à l'autorité locale (vérification complète :
    chaîne, adresse, contrainte de noms)."""
    tls = tls_env
    tls.choose(True)
    cert, key = tls.prepare()
    import uvicorn
    from fastapi import FastAPI

    app = FastAPI()

    @app.get("/api/info")
    def info():
        return {"edition": "essai"}

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning",
                                           ssl_certfile=cert, ssl_keyfile=key))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        ctx = ssl.create_default_context(cafile=str(tls.folder() / "autorite.crt"))
        for host in ("127.0.0.1", "localhost"):
            with urllib.request.urlopen(f"https://{host}:{port}/api/info", context=ctx, timeout=5) as r:
                assert json.loads(r.read()) == {"edition": "essai"}
        # sans l'autorité : refusé (c'est l'avertissement du navigateur)
        with pytest.raises(urllib.error.URLError):
            urllib.request.urlopen(f"https://127.0.0.1:{port}/api/info", context=ssl.create_default_context(),
                                   timeout=5)
        # contrôle de santé de Docker
        from vdf import sante
        assert sante.ok(port) is True
    finally:
        server.should_exit = True
        th.join(5)


# ---------------------------------------------------------------------------------------------- avec l'application

@pytest.fixture
def app_env(tmp_path, monkeypatch):
    monkeypatch.setenv("VDF_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("VDF_NO_AUTO", "1")
    for k in ("VDF_HTTPS", "VDF_HTTPS_NOMS", "VDF_HTTPS_CERT", "VDF_HTTPS_KEY"):
        monkeypatch.delenv(k, raising=False)
    from vdf import config
    importlib.reload(config)
    from vdf import db, main, tls
    importlib.reload(db)
    importlib.reload(main)
    from fastapi.testclient import TestClient

    with TestClient(main.app, base_url="http://192.168.1.50:8470") as c:
        login_admin(c)
        yield {"c": c, "tls": tls, "main": main}
    importlib.reload(config)


def test_api(app_env, monkeypatch):
    c, tls = app_env["c"], app_env["tls"]
    r = c.get("/api/https")
    assert r.status_code == 200, r.text
    i = r.json()
    assert i["mode"] == "off" and i["source"] == "app" and i["restart"] is False and i["secure"] is False
    assert c.get("/api/https/certificat").status_code == 404

    r = c.put("/api/https", json={"active": True})
    assert r.status_code == 200, r.text
    i = r.json()
    # l'adresse utilisée pour activer est dans le certificat, préparé tout de suite
    assert i["mode"] == "auto" and i["restart"] is True and i["host"] == "192.168.1.50" and i["host_covered"]
    assert "192.168.1.50" in i["names"] and i["ca"]["fingerprint"] and i["expires"]

    # le certificat à installer se télécharge sans être connecté (il ne contient aucun secret)
    c.post("/api/logout")
    r = c.get("/api/https/certificat")
    assert r.status_code == 200 and r.content.startswith(b"-----BEGIN CERTIFICATE-----")
    assert b"PRIVATE" not in r.content
    assert c.get("/api/https").status_code == 401
    c.post("/api/login", json={"username": "admin", "password": "mot-de-passe-admin"})

    # adresse absente du certificat → proposée, puis ajoutée
    i = c.get("/api/https", headers={"host": "serveur.local:8470"}).json()
    assert i["host"] == "serveur.local" and i["host_covered"] is False
    i = c.put("/api/https", json={"add_host": True}, headers={"host": "serveur.local:8470"}).json()
    assert i["host_covered"] is True and i["ca_changed"] is False

    journal = [a["action"] for a in c.get("/api/audit").json()["items"]]
    assert "https.on" in journal and "https.host" in journal

    # fixé dans config.env : Paramètres ne peut pas le changer
    monkeypatch.setenv("VDF_HTTPS", "non")
    r = c.put("/api/https", json={"active": True})
    assert r.status_code == 409 and r.json()["detail"]["k"] == "err.https_env"
    monkeypatch.delenv("VDF_HTTPS")

    c.put("/api/https", json={"active": False})
    assert tls.setting() == ("off", "app")


def test_api_admin_only(app_env):
    c = app_env["c"]
    r = c.post("/api/users", json={"username": "compta", "password": "mot-de-passe-compta", "role": "comptable",
                                        "temporary_password": False})
    assert r.status_code == 200, r.text
    c.post("/api/logout")
    c.post("/api/login", json={"username": "compta", "password": "mot-de-passe-compta"})
    assert c.get("/api/https").status_code == 403
    assert c.put("/api/https", json={"active": True}).status_code == 403


def test_mail_links_follow_https(tls_env):
    tls = tls_env
    from vdf import mailer
    assert mailer.guess_app_url().startswith("http://")
    tls.choose(True)
    assert mailer.guess_app_url().startswith("https://")
