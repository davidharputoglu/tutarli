# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Traductions partagées par le serveur et l'interface (fichiers vdf/locales/<langue>.json).

Un message est un dictionnaire {"k": "clé", paramètres…} : il est stocké tel quel et traduit à l'affichage,
dans la langue de la personne qui regarde (l'interface) ou demandée pour un export Excel.
Un paramètre dont la valeur commence par « @ » désigne une autre clé à traduire (ex. "@via.projet").
"""

from __future__ import annotations

import json
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

LOCALES_DIR = Path(__file__).resolve().parent / "locales"
DEFAULT = "fr"


@lru_cache
def _load(lang: str) -> dict:
    p = LOCALES_DIR / f"{lang}.json"
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))


def available() -> list[str]:
    return sorted(p.stem for p in LOCALES_DIR.glob("*.json"))


class _Safe(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def plural_category(lang: str, n) -> str:
    """Catégorie de pluriel CLDR des nombres entiers, pour les langues de l'application."""
    try:
        n = abs(int(n))
    except (TypeError, ValueError):
        return "other"
    if lang == "ar":
        if n == 0:
            return "zero"
        if n in (1, 2):
            return "one" if n == 1 else "two"
        if 3 <= n % 100 <= 10:
            return "few"
        if 11 <= n % 100 <= 99:
            return "many"
        return "other"
    if lang == "fr":
        return "one" if n in (0, 1) else "other"
    return "one" if n == 1 else "other"


# Vocabulaire de l'activité (réglage « Activité ») : {grp} {Grp} {grps} {Grps} dans les textes deviennent
# « chantier », « magasin », « projet » ou « dossier » (ou le nom choisi à la main), et {ex} des exemples d'articles.
# vocabulaire de l'activité de l'entreprise ouverte (une par requête), réglé par set_terms()
_TERMS: ContextVar[dict] = ContextVar("vdf_vocabulaire", default={"activity": "autre", "one": "", "other": ""})
TERM_KEYS = ("grp", "Grp", "grps", "Grps", "ex")


def set_terms(activity: str, one: str = "", other: str = "") -> None:
    _TERMS.set({"activity": activity or "autre", "one": (one or "").strip(), "other": (other or "").strip()})


def _cap(s: str, lang: str) -> str:
    if not s:
        return s
    first = "İ" if s[0] == "i" and lang in ("tr", "az") else s[0].upper()
    return first + s[1:]


def terms(lang: str | None) -> dict:
    lang = (lang or DEFAULT).split("-")[0].lower()
    cur = _TERMS.get()
    d, fb, act = _load(lang), _load(DEFAULT), cur["activity"]

    def preset(form: str) -> str:
        return d.get(f"grp.{act}.{form}") or fb.get(f"grp.{act}.{form}") or ""

    one = cur["one"] or preset("one")
    other = cur["other"] or cur["one"] or preset("other")
    return {"grp": one, "Grp": _cap(one, lang), "grps": other, "Grps": _cap(other, lang), "ex": preset("ex")}


def t(lang: str | None, key: str, /, **params) -> str:
    lang = (lang or DEFAULT).split("-")[0].lower()
    val = _load(lang).get(key)
    if val is None:
        val = _load(DEFAULT).get(key, key)
    if isinstance(val, dict):  # pluriel {"one": …, "other": …} (et zero/two/few/many en arabe)
        val = val.get(plural_category(lang, params.get("n", 0))) or val.get("other", "")
    if "{grp" in str(val) or "{Grp" in str(val) or "{ex}" in str(val):
        params = {**terms(lang), **params}
    clean = {}
    for k, v in params.items():
        if isinstance(v, str) and v.startswith("@"):
            v = t(lang, v[1:])
        clean[k] = v
    return str(val).format_map(_Safe(clean))


def msg(key: str, /, **params) -> dict:
    return {"k": key, **params}


class MsgError(Exception):
    """Erreur portant un message traduisible (fichier illisible, OCR absent…)."""

    def __init__(self, key: str, /, **params):
        self.key, self.params = key, params
        super().__init__(t(DEFAULT, key, **params))

    def as_msg(self) -> dict:
        return msg(self.key, **self.params)


def render(lang: str | None, m) -> str:
    """Message structuré ou ancien texte (versions précédentes) -> texte."""
    if m is None:
        return ""
    if isinstance(m, str):
        return m
    params = {k: v for k, v in m.items() if k != "k"}
    return t(lang, m.get("k", ""), **params)


def render_all(lang: str | None, items) -> str:
    return " ; ".join(render(lang, m) for m in (items or []))


def parse_notes(raw: str | None) -> list:
    """La colonne `note` contient une liste JSON de messages (ou un ancien texte libre)."""
    if not raw:
        return []
    if raw.startswith("["):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            pass
    return [raw]


def lang_from(request) -> str:
    """Langue demandée : paramètre ?lang=, sinon en-tête Accept-Language, sinon français."""
    q = request.query_params.get("lang") if request is not None else None
    if q:
        return q.split("-")[0].lower()
    al = request.headers.get("accept-language", "") if request is not None else ""
    for part in al.split(","):
        code = part.split(";")[0].strip().split("-")[0].lower()
        if code and (LOCALES_DIR / f"{code}.json").exists():
            return code
    return DEFAULT
