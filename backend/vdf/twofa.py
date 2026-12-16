# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Double authentification : un code à 6 chiffres d'une application du téléphone (Google Authenticator,
Microsoft Authenticator, FreeOTP, Aegis…) en plus du mot de passe — norme TOTP (RFC 6238), sans service extérieur.

- Le secret partagé avec le téléphone est chiffré dans la base (AES-256-GCM, clé tirée de la clé de l'installation) :
  une copie de la base seule ne permet pas de fabriquer des codes.
- Un code déjà utilisé est refusé (pas de rejeu) ; on accepte le code précédent et le suivant (horloge décalée).
- 10 codes de secours à usage unique, gardés seulement sous forme d'empreinte, pour le téléphone perdu.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import os
import secrets
import struct
import time
from urllib.parse import quote

from . import config

DIGITS = 6
PERIOD = 30
WINDOW = 1                 # code précédent et suivant acceptés
RECOVERY_COUNT = 10
_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"   # sans 0/o, 1/l/i : se recopie sans erreur


# ---------------------------------------------------------------------- codes TOTP

def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def code_at(secret: str, step: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    h = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    n = (struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 10 ** DIGITS
    return f"{n:0{DIGITS}d}"


def current_step(now: float | None = None) -> int:
    return int((time.time() if now is None else now) // PERIOD)


def clean_code(raw: str) -> str:
    return "".join(c for c in (raw or "") if not c.isspace() and c != "-").lower()


def verify(secret: str, raw: str, last_step: int | None = None, now: float | None = None) -> int | None:
    """Étape de temps du code s'il est bon et pas encore utilisé, sinon None."""
    code = clean_code(raw)
    if len(code) != DIGITS or not code.isdigit():
        return None
    cur = current_step(now)
    found = None
    for step in range(cur - WINDOW, cur + WINDOW + 1):
        if hmac.compare_digest(code_at(secret, step), code):
            found = step
    if found is None or (last_step is not None and found <= last_step):
        return None
    return found


def uri(secret: str, account: str) -> str:
    """Adresse otpauth:// lue par les applications (QR code)."""
    issuer = config.edition()["name"]
    label = quote(f"{issuer}:{account}", safe="")
    return (f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer, safe='')}"
            f"&algorithm=SHA1&digits={DIGITS}&period={PERIOD}")


def qr_svg(text: str) -> str:
    import segno

    out = io.BytesIO()
    segno.make(text, error="m").save(out, kind="svg", scale=5, border=2, dark="#000", light="#fff", xmldecl=False,
                                     svgns=True, nl=False)
    return out.getvalue().decode("utf-8")


def grouped(secret: str) -> str:
    return " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))


# ---------------------------------------------------------------------- codes de secours

def new_recovery_codes() -> list[str]:
    out = []
    while len(out) < RECOVERY_COUNT:
        c = "".join(secrets.choice(_ALPHABET) for _ in range(10))
        c = f"{c[:5]}-{c[5:]}"
        if c not in out:
            out.append(c)
    return out


def _hash_code(code: str) -> str:
    return hashlib.sha256(("vdf-secours:" + clean_code(code)).encode("utf-8")).hexdigest()


def hash_recovery(codes: list[str]) -> str:
    return json.dumps([_hash_code(c) for c in codes])


def use_recovery(stored: str | None, raw: str) -> str | None:
    """Liste des empreintes restantes (JSON) si le code de secours est bon, sinon None."""
    code = clean_code(raw)
    if len(code) != 10 or any(c not in _ALPHABET for c in code):
        return None
    try:
        hashes = json.loads(stored or "[]")
    except ValueError:
        return None
    h = _hash_code(code)
    for i, x in enumerate(hashes):
        if hmac.compare_digest(x, h):
            return json.dumps(hashes[:i] + hashes[i + 1:])
    return None


def recovery_left(stored: str | None) -> int:
    try:
        return len(json.loads(stored or "[]"))
    except ValueError:
        return 0


# ---------------------------------------------------------------------- secret chiffré dans la base

def _aes(secret: str | None = None):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    return AESGCM(hashlib.sha256(("vdf-2fa:" + (secret or config.secret_key())).encode("utf-8")).digest())


def seal(value: str, secret: str | None = None) -> str:
    nonce = os.urandom(12)
    return "gcm:" + base64.b64encode(nonce + _aes(secret).encrypt(nonce, value.encode("utf-8"), b"totp")).decode()


def unseal(value: str | None, secret: str | None = None) -> str | None:
    if not value or not value.startswith("gcm:"):
        return None
    try:
        raw = base64.b64decode(value[4:])
        return _aes(secret).decrypt(raw[:12], raw[12:], b"totp").decode("utf-8")
    except Exception:  # noqa: BLE001  (autre clé, valeur abîmée)
        return None
