# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Écrit, à lancer avant chaque compilation de l'installeur Windows :

    python packaging/windows/messages.py

- packaging/windows/messages.iss : textes de l'installeur, à partir des fichiers de langue de l'application
  (clés « inst.* » de backend/vdf/locales). Une seule source pour toutes les traductions ; enregistré dans le dépôt.
- packaging/windows/editions.iss : nom, programme, identifiant Windows et langues de chaque édition présente dans
  backend/vdf/editions (public = Tutarlı, prive = l'édition privée). Non enregistré dans le dépôt : le nom de
  l'édition privée reste dans son seul fichier prive.json.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCALES = ROOT / "backend" / "vdf" / "locales"
EDITIONS = ROOT / "backend" / "vdf" / "editions"
OUT = Path(__file__).with_name("messages.iss")
OUT_EDITIONS = Path(__file__).with_name("editions.iss")

# langues de l'assistant d'installation : celles qui ont un fichier .isl officiel dans Inno Setup 6
INSTALLER_LANGS = ["fr", "en", "tr", "es", "pt", "it"]
PRIVATE_INSTALLER_LANGS = ["fr", "en", "tr"]

# nom de chaque langue dans sa propre langue
AUTONYMS = {
    "fr": "Français", "en": "English", "tr": "Türkçe", "ar": "العربية", "es": "Español", "pt": "Português",
    "it": "Italiano", "az": "Azərbaycanca", "kk": "Қазақша", "ky": "Кыргызча", "uz": "Oʻzbekcha", "tt": "Татарча",
    "ug": "ئۇيغۇرچە", "tk": "Türkmençe", "de": "Deutsch",
}
OCR_CHOICES = [
    ("fra", "Français"), ("eng", "English"), ("tur", "Türkçe"), ("ara", "العربية"), ("spa", "Español"),
    ("por", "Português"), ("ita", "Italiano"), ("deu", "Deutsch"), ("nld", "Nederlands"), ("aze", "Azərbaycanca"),
    ("kaz", "Қазақша"), ("kir", "Кыргызча"), ("uzb", "Oʻzbekcha"), ("tat", "Татарча"), ("uig", "ئۇيغۇرچە"),
    ("tuk", "Türkmençe"), ("rus", "Русский"), ("pol", "Polski"), ("ron", "Română"),
]


def _iss_value(s: str) -> str:
    if "{" in s or "}" in s or "\n" in s:
        raise ValueError(f"texte d'installeur non accepté par Inno Setup : {s!r}")
    return s.replace("%", "%%")


def _iss_str(s: str) -> str:
    if '"' in s:
        raise ValueError(f"guillemet non accepté dans un #define Inno Setup : {s!r}")
    return '"' + s + '"'


def build_editions() -> str:
    out = [
        "; Généré par packaging/windows/messages.py à partir de backend/vdf/editions — ne pas modifier à la main.",
        "",
    ]
    first = True
    for f in sorted(EDITIONS.glob("*.json"), key=lambda p: (p.stem != "public", p.stem)):
        ed = json.loads(f.read_text(encoding="utf-8"))
        out.append(f'#{"if" if first else "elif"} Edition == "{f.stem}"')
        first = False
        out += [
            f"  #define AppName {_iss_str(ed['name'])}",
            f"  #define WinName {_iss_str(ed['win_name'])}",
            f"  #define AppGuid {_iss_str(ed['windows_app_id'])}",
            f"  #define AppURL {_iss_str(ed.get('source_url', ''))}",
            "  #define AppLangs " + _iss_str("|".join(f"{c}={AUTONYMS[c]}" for c in ed["languages"])),
        ]
    out += ["#else", '  #error Édition inconnue : relancez packaging/windows/messages.py ou vérifiez /DEdition', "#endif", ""]
    return "\n".join(out)


def build() -> str:
    out = [
        "; SPDX-License-Identifier: AGPL-3.0-or-later",
        "; Copyright (C) 2026 David HARPUTOGLU",
        "; Généré par packaging/windows/messages.py à partir de backend/vdf/locales — ne pas modifier à la main.",
        "",
        '#define OcrLangs "' + "|".join(f"{c}={n}" for c, n in OCR_CHOICES) + '"',
        "",
        "[CustomMessages]",
    ]
    for lang in INSTALLER_LANGS:
        data = json.loads((LOCALES / f"{lang}.json").read_text(encoding="utf-8"))
        if lang not in PRIVATE_INSTALLER_LANGS:
            out.append('#if Edition == "public"')
        for k, v in data.items():
            if k.startswith("inst.") and not k.startswith("inst.l_"):
                out.append(f"{lang}.{k.replace('.', '_')}={_iss_value(v)}")
        if lang not in PRIVATE_INSTALLER_LANGS:
            out.append("#endif")
        out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8-sig")
    OUT_EDITIONS.write_text(build_editions(), encoding="utf-8-sig")
    print(f"{OUT} et {OUT_EDITIONS} écrits.")
