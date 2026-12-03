# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""La licence affichée par l'application est bien le texte officiel de l'AGPL v3, identique au fichier LICENSE."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VDF = ROOT / "backend" / "vdf"


def test_license_files_identical():
    lic = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "GNU AFFERO GENERAL PUBLIC LICENSE" in lic and "Version 3, 19 November 2007" in lic
    assert "Remote Network Interaction" in lic
    assert (ROOT / "frontend" / "public" / "licence" / "agpl-3.0.txt").read_text(encoding="utf-8") == lic
    built = VDF / "static" / "licence" / "agpl-3.0.txt"
    if built.exists():
        assert built.read_text(encoding="utf-8") == lic


def test_editions_license():
    pub = json.loads((VDF / "editions" / "public.json").read_text(encoding="utf-8"))
    assert pub["license"] == "AGPL-3.0-or-later"
    assert (ROOT / "frontend" / "public" / pub["license_logo"].lstrip("/")).exists()
    if not (VDF / "editions" / "prive.json").exists():
        return  # dépôt public sans l'édition privée
    prv = json.loads((VDF / "editions" / "prive.json").read_text(encoding="utf-8"))
    assert prv["license"] == "proprietary" and "license_logo" not in prv
    # La version privée : français, anglais et turc seulement.
    assert sorted(prv["languages"]) == ["en", "fr", "tr"]
