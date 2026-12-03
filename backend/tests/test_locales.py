# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Chaque langue de l'interface a toutes les clés du français, avec les mêmes paramètres {…}."""
import json
import re
from pathlib import Path

LOC = Path(__file__).resolve().parents[1] / "vdf" / "locales"
EDITIONS = Path(__file__).resolve().parents[1] / "vdf" / "editions"


def _params(v) -> set:
    # {grp} {Grp} {grps} {Grps} : le mot de l'activité, sous la forme qui convient à chaque langue
    found = set(re.findall(r"\{(\w+)\}", json.dumps(v, ensure_ascii=False)))
    return {"grp" if f in ("grp", "Grp", "grps", "Grps") else f for f in found}


def test_locales_complete():
    fr = json.loads((LOC / "fr.json").read_text(encoding="utf-8"))
    for f in sorted(LOC.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        assert set(d) == set(fr), (f.name, sorted(set(fr) ^ set(d))[:10])
        bad = [k for k in fr if _params(d[k]) != _params(fr[k])]
        assert not bad, (f.name, bad[:10])
        for k, v in d.items():
            if isinstance(v, dict):
                assert "other" in v, (f.name, k)


def test_public_edition_fully_translated():
    pub = json.loads((EDITIONS / "public.json").read_text(encoding="utf-8"))
    missing = [lang for lang in pub["languages"] if not (LOC / f"{lang}.json").exists()]
    assert not missing


def test_plural_rules():
    from vdf.i18n import t
    assert t("ar", "doc.v_lines", n=2) == "سطران"
    assert t("ar", "doc.v_lines", n=11) == "11 سطرًا"
    assert t("fr", "doc.v_lines", n=0) == "0 ligne"
    assert t("kk", "doc.v_lines", n=3) == "3 жол"
