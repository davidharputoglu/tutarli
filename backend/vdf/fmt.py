# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Nombres, montants et dates écrits dans les courriers et les mails, selon la langue du destinataire."""

from __future__ import annotations

SYMBOL = {"EUR": "€", "USD": "$", "GBP": "£", "TRY": "₺", "RUB": "₽", "KZT": "₸", "AZN": "₼", "CHF": "CHF"}
# séparateur des milliers et des décimales
SEPARATORS = {
    "fr": (" ", ","), "es": (".", ","), "pt": (".", ","), "it": (".", ","), "tr": (".", ","),
    "az": (".", ","), "kk": (" ", ","), "ky": (" ", ","), "uz": (" ", ","), "tt": (" ", ","),
    "tk": (" ", ","), "en": (",", "."), "ar": (",", "."), "ug": (",", "."),
}
SYMBOL_FIRST = {"en", "ar", "ug"}


def _lang(lang: str | None) -> str:
    return (lang or "fr").split("-")[0].lower()


def num(v: float | None, lang: str | None = "fr", decimals: int | None = None) -> str:
    if v is None:
        return "—"
    th, dec = SEPARATORS.get(_lang(lang), (" ", ","))
    if decimals is None:  # quantités : pas de zéros inutiles
        s = f"{v:,.3f}".rstrip("0").rstrip(".")
    else:
        s = f"{v:,.{decimals}f}"
    return s.replace(",", "\x00").replace(".", dec).replace("\x00", th)


def money(v: float | None, cur: str | None = "EUR", lang: str | None = "fr", decimals: int = 2) -> str:
    if v is None:
        return "—"
    cur = (cur or "EUR").upper()
    sym = SYMBOL.get(cur, cur)
    if decimals > 2:  # prix unitaires : 4 décimales au plus, sans zéros inutiles au-delà de 2
        s = f"{abs(v):.{decimals}f}".rstrip("0")
        decimals = max(2, len(s.split(".")[1]) if "." in s else 2)
    body = num(abs(v), lang, decimals)
    sign = "-" if v < 0 else ""
    return f"{sign}{sym}{body}" if _lang(lang) in SYMBOL_FIRST and len(sym) == 1 else f"{sign}{body} {sym}"


def date(iso: str | None, lang: str | None = "fr") -> str:
    if not iso:
        return "—"
    y, m, d = iso[:10].split("-")
    if _lang(lang) in ("tr", "az", "kk", "ky", "uz", "tt", "tk"):
        return f"{d}.{m}.{y}"
    return f"{d}/{m}/{y}"
