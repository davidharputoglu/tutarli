# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Aides communes aux essais."""

ADMIN = ("admin", "mot-de-passe-admin")


def login_admin(c, username: str = ADMIN[0], password: str = ADMIN[1], activity: str | None = None) -> dict:
    """Crée le premier administrateur (avec le code d'installation : le client d'essai n'est pas « local »).

    ``activity`` : l'activité choisie à l'installation (« batiment » pour les essais qui parlent d'agglos).
    """
    from vdf import auth

    body = {"username": username, "password": password, "setup_code": auth.setup_code()}
    if activity:
        body["activity"] = activity
    r = c.post("/api/setup", json=body)
    assert r.status_code == 200, r.text
    return r.json()["user"]
