# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Connexion sécurisée (HTTPS).

Trois possibilités :
  - désactivée (par défaut) : adresse en http:// — suffisant quand l'application ne sert que sur cet ordinateur ;
  - « auto » : l'application crée sa propre autorité de certification locale et un certificat pour ses adresses,
    renouvelé tout seul. On installe une fois le certificat de l'autorité sur chaque appareil pour ne plus avoir
    d'avertissement du navigateur. Cette autorité est limitée aux adresses du réseau local (contrainte de noms) :
    même si sa clé était volée, elle ne permettrait pas de se faire passer pour un site internet ;
  - certificat fourni : VDF_HTTPS_CERT et VDF_HTTPS_KEY (par exemple un certificat Let's Encrypt).

Réglage : VDF_HTTPS=auto|non (config.env ou variable d'environnement, prioritaire), sinon le choix fait par un
administrateur dans Paramètres (fichier « https/mode » du dossier des données). Il s'applique au redémarrage.
VDF_HTTPS_NOMS : adresses à ajouter au certificat, séparées par des virgules (ex. 192.168.1.20,serveur.local) ;
utile dans Docker, où l'application ne connaît pas l'adresse du serveur qui l'héberge.
"""

from __future__ import annotations

import datetime as dt
import ipaddress
import os
import re
import socket
from pathlib import Path

from . import config

ON = {"1", "oui", "yes", "on", "true", "vrai", "auto"}
OFF = {"0", "non", "no", "off", "false", "faux"}
CA_DAYS = 3650
CERT_DAYS = 397          # les navigateurs d'Apple refusent les certificats de serveur trop longs
RENEW_DAYS = 30          # renouvelé au lancement s'il expire dans moins de 30 jours

# noms et adresses du réseau local : les seuls pour lesquels l'autorité locale peut signer un certificat
LOCAL_DNS = ("localhost", "local", "lan", "home", "internal", "home.arpa", "intranet")
LOCAL_NETS = ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16",
              "::1/128", "fc00::/7", "fe80::/10")

_DNS = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$")

# état au lancement (rempli par python -m vdf) : sert à dire s'il faut redémarrer
STARTED: dict = {"mode": "off", "cert": None}


class TLSError(Exception):
    def __init__(self, key: str, **params):
        super().__init__(key)
        self.key, self.params = key, params


def folder() -> Path:
    return config.DATA_DIR / "https"


# ---------------------------------------------------------------------- réglage

def setting() -> tuple[str, str]:
    """(mode, source) — mode : off, auto ou files ; source : env (config.env / variable) ou app (Paramètres)."""
    v = (os.environ.get("VDF_HTTPS") or "").strip().lower()
    cert, key = os.environ.get("VDF_HTTPS_CERT"), os.environ.get("VDF_HTTPS_KEY")
    if cert and key and v not in OFF:
        return "files", "env"
    if v in ON:
        return "auto", "env"
    if v in OFF:
        return "off", "env"
    try:
        chosen = (folder() / "mode").read_text(encoding="utf-8").strip().lower()
    except OSError:
        chosen = ""
    return ("auto" if chosen == "auto" else "off"), "app"


def choose(on: bool) -> None:
    """Choix fait dans Paramètres (appliqué au prochain lancement)."""
    if setting()[1] == "env":
        raise TLSError("err.https_env")
    folder().mkdir(parents=True, exist_ok=True)
    (folder() / "mode").write_text("auto" if on else "non", encoding="utf-8")


def scheme() -> str:
    return "http" if setting()[0] == "off" else "https"


# ---------------------------------------------------------------------- noms

def clean_name(raw: str) -> str | None:
    """Nom d'hôte ou adresse IP valable, en minuscules, sans port ni crochets ; None sinon."""
    s = (raw or "").strip().lower()
    if s.startswith("[") and "]" in s:
        s = s[1:s.index("]")]
    elif s.count(":") == 1:
        s = s.split(":")[0]
    s = s.rstrip(".")
    try:
        return str(ipaddress.ip_address(s))
    except ValueError:
        pass
    return s if _DNS.match(s) else None


def _extra_names() -> list[str]:
    out = []
    try:
        saved = (folder() / "noms.txt").read_text(encoding="utf-8").splitlines()
    except OSError:
        saved = []
    for raw in (os.environ.get("VDF_HTTPS_NOMS") or "").split(",") + saved:
        n = clean_name(raw)
        if n and n not in out:
            out.append(n)
    return out


def add_name(raw: str) -> str:
    """Ajoute une adresse au prochain certificat (bouton « Ajouter cette adresse »)."""
    n = clean_name(raw)
    if not n:
        raise TLSError("err.https_host", host=(raw or "")[:80])
    names = _extra_names()
    if n not in names:
        folder().mkdir(parents=True, exist_ok=True)
        with (folder() / "noms.txt").open("a", encoding="utf-8") as f:
            f.write(n + "\n")
    return n


def _local_addresses() -> list[str]:
    found = []
    for family, target in ((socket.AF_INET, ("192.0.2.1", 9)), (socket.AF_INET6, ("2001:db8::1", 9))):
        try:  # adresse de la carte réseau principale (rien n'est envoyé)
            with socket.socket(family, socket.SOCK_DGRAM) as s:
                s.connect(target)
                found.append(s.getsockname()[0])
        except OSError:
            pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None):
            found.append(info[4][0])
    except OSError:
        pass
    out = []
    for a in found:
        n = clean_name(a.split("%")[0])
        if n and n not in out and not ipaddress.ip_address(n).is_unspecified:
            out.append(n)
    return out


def wanted_names() -> list[str]:
    """Adresses que le certificat doit couvrir : cet ordinateur, ses adresses réseau, les adresses ajoutées."""
    names = ["localhost", "127.0.0.1", "::1"]
    for raw in (socket.gethostname(), socket.getfqdn()):
        n = clean_name(raw)
        if n and n not in names:
            names.append(n)
    for n in _local_addresses() + _extra_names():
        if n not in names:
            names.append(n)
    return names


def _is_ip(n: str) -> bool:
    try:
        ipaddress.ip_address(n)
        return True
    except ValueError:
        return False


def _permitted_for(names: list[str]) -> tuple[list[str], list[str]]:
    """Contraintes de l'autorité : réseau local + noms de cet ordinateur et adresses ajoutées hors réseau local."""
    dns = list(LOCAL_DNS)
    nets = list(LOCAL_NETS)
    for n in names:
        if _is_ip(n):
            if not _covered(n, dns, nets):
                ip = ipaddress.ip_address(n)
                nets.append(f"{ip}/{ip.max_prefixlen}")
        elif not _covered(n, dns, nets):
            dns.append(n)
    return dns, nets


def _covered(name: str, dns: list[str], nets: list[str]) -> bool:
    if _is_ip(name):
        ip = ipaddress.ip_address(name)
        return any(ip.version == ipaddress.ip_network(net).version and ip in ipaddress.ip_network(net) for net in nets)
    return any(name == d or name.endswith("." + d) for d in dns)


# ---------------------------------------------------------------------- certificats

def _write_private(path: Path, data: bytes) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def _write_public(path: Path, data: bytes) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _load(path: Path):
    from cryptography import x509

    try:
        return x509.load_pem_x509_certificate(path.read_bytes())
    except (OSError, ValueError):
        return None


def _constraints(ca) -> tuple[list[str], list[str]] | None:
    from cryptography import x509

    try:
        nc = ca.extensions.get_extension_for_class(x509.NameConstraints).value
    except x509.ExtensionNotFound:
        return None
    dns = [g.value for g in nc.permitted_subtrees or [] if isinstance(g, x509.DNSName)]
    nets = [str(g.value) for g in nc.permitted_subtrees or [] if isinstance(g, x509.IPAddress)]
    return dns, nets


def _san(cert) -> list[str]:
    from cryptography import x509

    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    except x509.ExtensionNotFound:
        return []
    return [str(v) for v in san.get_values_for_type(x509.DNSName) + san.get_values_for_type(x509.IPAddress)]


def _make_ca(names: list[str]):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    app = config.edition()["name"]
    key = ec.generate_private_key(ec.SECP256R1())
    host = (socket.gethostname() or "").strip()[:40]
    subject = x509.Name([
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, app),
        x509.NameAttribute(NameOID.COMMON_NAME, f"{app} — autorité locale{f' ({host})' if host else ''}"),
    ])
    dns, nets = _permitted_for(names)
    now = _now()
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(hours=1)).not_valid_after(now + dt.timedelta(days=CA_DAYS))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False, key_encipherment=False,
                                         data_encipherment=False, key_agreement=False, key_cert_sign=True,
                                         crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.NameConstraints(
                permitted_subtrees=[x509.DNSName(d) for d in dns]
                + [x509.IPAddress(ipaddress.ip_network(n)) for n in nets], excluded_subtrees=None), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .sign(key, hashes.SHA256()))
    d = folder()
    _write_private(d / "autorite.key", key.private_bytes(serialization.Encoding.PEM,
                                                           serialization.PrivateFormat.PKCS8,
                                                           serialization.NoEncryption()))
    _write_public(d / "autorite.crt", cert.public_bytes(serialization.Encoding.PEM))
    return cert, key


def _make_server(names: list[str], ca, ca_key):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    sans = [x509.IPAddress(ipaddress.ip_address(n)) if _is_ip(n) else x509.DNSName(n) for n in names]
    now = _now()
    cert = (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, config.edition()["name"])]))
            .issuer_name(ca.subject).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(hours=1)).not_valid_after(now + dt.timedelta(days=CERT_DAYS))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                                         data_encipherment=False, key_agreement=False, key_cert_sign=False,
                                         crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.SubjectAlternativeName(sans), critical=False)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    d = folder()
    _write_private(d / "serveur.key", key.private_bytes(serialization.Encoding.PEM,
                                                          serialization.PrivateFormat.PKCS8,
                                                          serialization.NoEncryption()))
    _write_public(d / "serveur.crt", cert.public_bytes(serialization.Encoding.PEM))
    return cert


def ensure_auto() -> dict:
    """Crée ou renouvelle l'autorité locale et le certificat du serveur. Rend {"ca_changed", "cert_changed"} ;
    ca_changed : l'autorité déjà installée sur les appareils a été remplacée (à réinstaller)."""
    from cryptography.hazmat.primitives import serialization

    d = folder()
    d.mkdir(parents=True, exist_ok=True)
    names = wanted_names()
    ca = _load(d / "autorite.crt")
    had_ca = ca is not None
    ca_key = None
    if ca is not None:
        try:
            ca_key = serialization.load_pem_private_key((d / "autorite.key").read_bytes(), password=None)
        except (OSError, ValueError, TypeError):
            ca = None
    limits = _constraints(ca) if ca is not None else None
    new_ca = (ca is None or limits is None or ca.not_valid_after_utc - _now() < dt.timedelta(days=CERT_DAYS)
                  or not all(_covered(n, *limits) for n in names))
    if new_ca:
        ca, ca_key = _make_ca(names)
    srv = _load(d / "serveur.crt")
    cert_changed = (new_ca or srv is None or not (d / "serveur.key").is_file()
                    or srv.issuer != ca.subject
                    or srv.not_valid_after_utc - _now() < dt.timedelta(days=RENEW_DAYS)
                    or not set(names) <= set(_san(srv)))
    if cert_changed:
        _make_server(names, ca, ca_key)
    return {"ca_changed": new_ca and had_ca, "cert_changed": cert_changed}


def prepare() -> tuple[str, str] | None:
    """Au lancement : (certificat, clé) à donner au serveur web, ou None pour rester en http://."""
    mode, _ = setting()
    if mode == "off":
        return None
    if mode == "files":
        cert, key = Path(os.environ["VDF_HTTPS_CERT"]), Path(os.environ["VDF_HTTPS_KEY"])
        for p in (cert, key):
            if not p.is_file() or not os.access(p, os.R_OK):
                raise TLSError("err.https_file", path=str(p))
        return str(cert), str(key)
    ensure_auto()
    return str(folder() / "serveur.crt"), str(folder() / "serveur.key")


def started(files: tuple[str, str] | None) -> None:
    STARTED["mode"] = setting()[0] if files else "off"
    STARTED["cert"] = _fingerprint(Path(files[0])) if files else None


def _fingerprint(path: Path) -> str | None:
    cert = _load(path)
    if cert is None:
        return None
    from cryptography.hazmat.primitives import hashes

    return cert.fingerprint(hashes.SHA256()).hex(":").upper()


def ca_file() -> Path | None:
    p = folder() / "autorite.crt"
    return p if setting()[0] == "auto" and p.is_file() else None


def info(host: str | None = None) -> dict:
    mode, source = setting()
    out = {"mode": mode, "source": source, "names": [], "expires": None, "ca": None, "host": None,
           "host_covered": None, "running": STARTED["mode"], "restart": False}
    cert_path = None
    if mode == "auto":
        cert_path = folder() / "serveur.crt"
        ca = _load(folder() / "autorite.crt")
        if ca is not None:
            out["ca"] = {"fingerprint": _fingerprint(folder() / "autorite.crt"),
                         "expires": ca.not_valid_after_utc.date().isoformat()}
    elif mode == "files":
        cert_path = Path(os.environ["VDF_HTTPS_CERT"])
    cert = _load(cert_path) if cert_path else None
    if cert is not None:
        out["names"] = _san(cert)
        out["expires"] = cert.not_valid_after_utc.date().isoformat()
    n = clean_name(host or "")
    if n:
        out["host"] = n
        if cert is not None:
            out["host_covered"] = any(n == s or (s.startswith("*.") and n.endswith(s[1:]) and n.count(".") ==
                                                 s.count(".")) for s in out["names"])
        elif mode == "auto":  # certificat pas encore créé : il couvrira cette adresse si elle est connue
            out["host_covered"] = n in wanted_names()
    running_cert = _fingerprint(cert_path) if cert_path and mode != "off" else None
    out["restart"] = mode != STARTED["mode"] or (mode != "off" and running_cert != STARTED["cert"])
    return out
