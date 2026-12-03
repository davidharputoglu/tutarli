# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Éditions : Tutarlı (édition libre) et l'édition privée. Noms, noms techniques, logos, page d'accueil, édition
par défaut d'un paquet, et nom de l'édition privée écrit seulement dans ses propres fichiers."""
import json
import re
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
VDF = ROOT / "backend" / "vdf"
ED_DIR = VDF / "editions"
BRAND = ROOT / "frontend" / "public" / "brand"
EDITIONS = sorted(p.stem for p in ED_DIR.glob("*.json"))


def _ed(name: str) -> dict:
    return json.loads((ED_DIR / f"{name}.json").read_text(encoding="utf-8"))


def test_free_edition_is_tutarli():
    pub = _ed("public")
    assert (pub["name"], pub["slug"], pub["win_name"]) == ("Tutarlı", "tutarli", "Tutarli")
    assert pub["source_url"] == "https://github.com/davidharputoglu/tutarli"


@pytest.mark.parametrize("name", EDITIONS)
def test_edition_identity_and_logos(name):
    ed = _ed(name)
    assert ed["id"] == name and ed["name"].strip()
    assert re.fullmatch(r"[a-z][a-z0-9-]*", ed["slug"])  # paquets, commande, service, utilisateur système
    assert re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", ed["win_name"])  # programme et dossiers Windows
    assert re.fullmatch(r"[0-9A-F]{8}(-[0-9A-F]{4}){3}-[0-9A-F]{12}", ed["windows_app_id"])
    for s in (32, 64, 192, 512):
        assert (BRAND / f"logo-{name}-{s}.png").exists()
    assert (BRAND / f"favicon-{name}.ico").exists()
    assert (ROOT / "assets" / f"logo-{name}.ico").exists()  # icône du programme et de l'installeur Windows
    icons = ROOT / "assets" / ("icons" if name == "public" else f"icons-{name}")
    for s in (16, 32, 48, 64, 128, 256, 512):
        assert (icons / f"{s}.png").exists()  # icônes des paquets Linux


def test_editions_do_not_collide():
    eds = [_ed(n) for n in EDITIONS]
    for key in ("name", "slug", "win_name", "windows_app_id"):
        assert len({e[key].lower() for e in eds}) == len(eds), key


def test_private_name_only_in_its_own_files():
    """Le dépôt public peut contenir le code sans révéler le nom de l'édition privée du client."""
    if "prive" not in EDITIONS:
        pytest.skip("édition privée absente")
    name = _ed("prive")["name"].lower()
    skip_dirs = {"node_modules", "static", "dist", "build", ".git", "__pycache__", "_a_supprimer", ".venv", "venv"}
    allowed = {ED_DIR / "prive.json", ROOT / "packaging" / "windows" / "editions.iss"}
    suffixes = {".py", ".js", ".svelte", ".json", ".md", ".sh", ".iss", ".yml", ".yaml", ".toml", ".txt", ".env",
                ".css", ".html", ".bat", ".ps1", ".spec", ".desktop", ".service", ""}
    found = []
    for p in ROOT.rglob("*"):
        if p.is_dir() or skip_dirs & set(p.relative_to(ROOT).parts) or p in allowed or p.suffix not in suffixes:
            continue
        if p.name == "package-lock.json":
            continue
        try:
            if name in p.read_text(encoding="utf-8").lower():
                found.append(str(p.relative_to(ROOT)))
        except (UnicodeDecodeError, OSError):
            continue
    assert not found, found


def test_default_edition_of_a_package(tmp_path, monkeypatch):
    """Un paquet fabriqué pour une édition (editions/default.txt) s'ouvre dans cette édition ; VDF_EDITION l'emporte."""
    from vdf import config

    d = tmp_path / "editions"
    shutil.copytree(ED_DIR, d, ignore=shutil.ignore_patterns("default.txt"))
    monkeypatch.setattr(config, "EDITIONS_DIR", d)
    monkeypatch.delenv("VDF_EDITION", raising=False)
    assert config.edition_id() == "public"
    other = next((n for n in EDITIONS if n != "public"), "public")
    (d / "default.txt").write_text(other + "\n", encoding="utf-8")
    assert config.edition_id() == other and config.slug() == _ed(other)["slug"]
    monkeypatch.setenv("VDF_EDITION", "public")
    assert config.edition_id() == "public"
    monkeypatch.setenv("VDF_EDITION", "inconnue")
    assert config.edition_id() == other  # édition inconnue : celle du paquet
    (d / "default.txt").write_text("inconnue", encoding="utf-8")
    assert config.edition_id() == "public"


def test_page_title_logo_and_favicon_follow_edition(tmp_path, monkeypatch):
    if not (VDF / "static" / "index.html").exists():
        pytest.skip("interface non compilée")
    import importlib

    from fastapi.testclient import TestClient

    monkeypatch.setenv("VDF_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("VDF_NO_AUTO", "1")
    from vdf import config
    importlib.reload(config)
    from vdf import db, main
    importlib.reload(db)
    importlib.reload(main)
    try:
        for name in EDITIONS:
            monkeypatch.setenv("VDF_EDITION", name)
            config.edition.cache_clear()
            main._index_html.cache_clear()
            with TestClient(main.app) as c:
                html = c.get("/").text
                assert f"<title>{_ed(name)['name']}</title>" in html
                assert f"/brand/favicon-{name}.ico" in html and f"/brand/logo-{name}-64.png" in html
                if name != "public":
                    assert "logo-public" not in html
                r = c.get("/favicon.ico")
                assert r.status_code == 200
                assert r.content == (VDF / "static" / "brand" / f"favicon-{name}.ico").read_bytes()
                assert c.get("/api/info").json()["edition"]["name"] == _ed(name)["name"]
    finally:
        monkeypatch.undo()
        config.edition.cache_clear()
        main._index_html.cache_clear()
