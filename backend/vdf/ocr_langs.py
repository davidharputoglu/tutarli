# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Catalogue des langues OCR (modèles Tesseract « tessdata »).

La langue de l'interface et les langues de lecture des factures sont indépendantes :
une interface en français peut lire des factures en turc, en arabe, en allemand…
"""

from __future__ import annotations

# code Tesseract -> (nom en français, écriture détectée par Tesseract OSD)
LANGS: dict[str, tuple[str, str]] = {
    "afr": ("Afrikaans", "Latin"), "amh": ("Amharique", "Ethiopic"), "ara": ("Arabe", "Arabic"),
    "asm": ("Assamais", "Bengali"), "aze": ("Azéri (latin)", "Latin"), "aze_cyrl": ("Azéri (cyrillique)", "Cyrillic"),
    "bel": ("Biélorusse", "Cyrillic"), "ben": ("Bengali", "Bengali"), "bod": ("Tibétain", "Tibetan"),
    "bos": ("Bosnien", "Latin"), "bre": ("Breton", "Latin"), "bul": ("Bulgare", "Cyrillic"), "cat": ("Catalan", "Latin"),
    "ceb": ("Cebuano", "Latin"), "ces": ("Tchèque", "Latin"), "chi_sim": ("Chinois simplifié", "Han"),
    "chi_sim_vert": ("Chinois simplifié vertical", "Han"), "chi_tra": ("Chinois traditionnel", "Han"),
    "chi_tra_vert": ("Chinois traditionnel vertical", "Han"), "chr": ("Cherokee", "Cherokee"), "cos": ("Corse", "Latin"),
    "cym": ("Gallois", "Latin"), "dan": ("Danois", "Latin"), "deu": ("Allemand", "Latin"), "div": ("Divehi", "Thaana"),
    "dzo": ("Dzongkha", "Tibetan"), "ell": ("Grec", "Greek"), "eng": ("Anglais", "Latin"), "enm": ("Anglais médiéval", "Latin"),
    "epo": ("Espéranto", "Latin"), "equ": ("Formules mathématiques", "Latin"), "est": ("Estonien", "Latin"),
    "eus": ("Basque", "Latin"), "fao": ("Féroïen", "Latin"), "fas": ("Persan", "Arabic"), "fil": ("Filipino", "Latin"),
    "fin": ("Finnois", "Latin"), "fra": ("Français", "Latin"), "frk": ("Allemand (Fraktur)", "Fraktur"),
    "frm": ("Moyen français", "Latin"), "fry": ("Frison", "Latin"), "gla": ("Gaélique écossais", "Latin"),
    "gle": ("Irlandais", "Latin"), "glg": ("Galicien", "Latin"), "grc": ("Grec ancien", "Greek"),
    "guj": ("Gujarati", "Gujarati"), "hat": ("Créole haïtien", "Latin"), "heb": ("Hébreu", "Hebrew"),
    "hin": ("Hindi", "Devanagari"), "hrv": ("Croate", "Latin"), "hun": ("Hongrois", "Latin"), "hye": ("Arménien", "Armenian"),
    "iku": ("Inuktitut", "Canadian_Aboriginal"), "ind": ("Indonésien", "Latin"), "isl": ("Islandais", "Latin"),
    "ita": ("Italien", "Latin"), "ita_old": ("Italien ancien", "Latin"), "jav": ("Javanais", "Latin"),
    "jpn": ("Japonais", "Japanese"), "jpn_vert": ("Japonais vertical", "Japanese"), "kan": ("Kannada", "Kannada"),
    "kat": ("Géorgien", "Georgian"), "kat_old": ("Géorgien ancien", "Georgian"), "kaz": ("Kazakh", "Cyrillic"),
    "khm": ("Khmer", "Khmer"), "kir": ("Kirghiz", "Cyrillic"), "kmr": ("Kurde (kurmandji)", "Latin"),
    "kor": ("Coréen", "Hangul"), "kor_vert": ("Coréen vertical", "Hangul"), "lao": ("Lao", "Lao"), "lat": ("Latin", "Latin"),
    "lav": ("Letton", "Latin"), "lit": ("Lituanien", "Latin"), "ltz": ("Luxembourgeois", "Latin"),
    "mal": ("Malayalam", "Malayalam"), "mar": ("Marathi", "Devanagari"), "mkd": ("Macédonien", "Cyrillic"),
    "mlt": ("Maltais", "Latin"), "mon": ("Mongol", "Cyrillic"), "mri": ("Maori", "Latin"), "msa": ("Malais", "Latin"),
    "mya": ("Birman", "Myanmar"), "nep": ("Népalais", "Devanagari"), "nld": ("Néerlandais", "Latin"),
    "nor": ("Norvégien", "Latin"), "oci": ("Occitan", "Latin"), "ori": ("Oriya", "Oriya"), "pan": ("Pendjabi", "Gurmukhi"),
    "pol": ("Polonais", "Latin"), "por": ("Portugais", "Latin"), "pus": ("Pachto", "Arabic"), "que": ("Quechua", "Latin"),
    "ron": ("Roumain", "Latin"), "rus": ("Russe", "Cyrillic"), "san": ("Sanskrit", "Devanagari"), "sin": ("Cingalais", "Sinhala"),
    "slk": ("Slovaque", "Latin"), "slv": ("Slovène", "Latin"), "snd": ("Sindhi", "Arabic"), "spa": ("Espagnol", "Latin"),
    "spa_old": ("Espagnol ancien", "Latin"), "sqi": ("Albanais", "Latin"), "srp": ("Serbe (cyrillique)", "Cyrillic"),
    "srp_latn": ("Serbe (latin)", "Latin"), "sun": ("Soundanais", "Latin"), "swa": ("Swahili", "Latin"),
    "swe": ("Suédois", "Latin"), "syr": ("Syriaque", "Syriac"), "tam": ("Tamoul", "Tamil"), "tat": ("Tatar", "Cyrillic"),
    "tel": ("Télougou", "Telugu"), "tgk": ("Tadjik", "Cyrillic"), "tha": ("Thaï", "Thai"), "tir": ("Tigrigna", "Ethiopic"),
    "ton": ("Tongien", "Latin"), "tur": ("Turc", "Latin"), "uig": ("Ouïghour", "Arabic"), "ukr": ("Ukrainien", "Cyrillic"),
    "urd": ("Ourdou", "Arabic"), "uzb": ("Ouzbek (latin)", "Latin"), "uzb_cyrl": ("Ouzbek (cyrillique)", "Cyrillic"),
    "vie": ("Vietnamien", "Latin"), "yid": ("Yiddish", "Hebrew"), "yor": ("Yoruba", "Latin"),
    # modèles par écriture : servent aux langues sans modèle propre
    "script/Latin": ("Toutes langues en alphabet latin", "Latin"),
    "script/Cyrillic": ("Toutes langues en alphabet cyrillique", "Cyrillic"),
    "script/Arabic": ("Toutes langues en alphabet arabe", "Arabic"),
    "script/Greek": ("Toutes langues en alphabet grec", "Greek"),
    "script/Hebrew": ("Toutes langues en alphabet hébreu", "Hebrew"),
    "script/Devanagari": ("Toutes langues en devanagari", "Devanagari"),
    "script/HanS": ("Chinois simplifié (écriture)", "Han"),
    "script/Japanese": ("Japonais (écriture)", "Japanese"),
    "script/Hangul": ("Coréen (écriture)", "Hangul"),
    "script/Georgian": ("Géorgien (écriture)", "Georgian"),
    "script/Armenian": ("Arménien (écriture)", "Armenian"),
    "script/Thai": ("Thaï (écriture)", "Thai"),
}

# langues sans modèle propre -> modèle(s) à utiliser
SPECIAL_LANGS: dict[str, tuple[str, list[str]]] = {
    "tuk": ("Turkmène", ["script/Latin", "tur"]),
    "gag": ("Gagaouze", ["tur", "script/Latin"]),
    "crh": ("Tatar de Crimée", ["tur", "script/Latin"]),
    "kaa": ("Karakalpak", ["uzb", "script/Latin"]),
    "bak": ("Bachkir", ["tat", "script/Cyrillic"]),
    "chv": ("Tchouvache", ["script/Cyrillic", "rus"]),
    "sah": ("Iakoute", ["script/Cyrillic", "rus"]),
    "krc": ("Karatchaï-balkar", ["script/Cyrillic", "rus"]),
    "kum": ("Koumyk", ["script/Cyrillic", "rus"]),
    "nog": ("Nogaï", ["script/Cyrillic", "rus"]),
    "alt": ("Altaï", ["script/Cyrillic", "rus"]),
    "tyv": ("Touvain", ["script/Cyrillic", "rus"]),
    "kjh": ("Khakasse", ["script/Cyrillic", "rus"]),
}

TURKIC = ["tur", "aze", "aze_cyrl", "kaz", "kir", "uzb", "uzb_cyrl", "tat", "uig",
          "tuk", "gag", "crh", "kaa", "bak", "chv", "sah", "krc", "kum", "nog", "alt", "tyv", "kjh"]

# codes de langue d'interface (ISO 639-1) -> codes OCR
UI_TO_OCR = {
    "fr": "fra", "en": "eng", "ar": "ara", "es": "spa", "pt": "por", "it": "ita", "de": "deu", "nl": "nld",
    "tr": "tur", "az": "aze", "kk": "kaz", "ky": "kir", "uz": "uzb", "tt": "tat", "ug": "uig", "tk": "tuk",
    "ru": "rus", "pl": "pol", "ro": "ron",
}

DEFAULT_ACTIVE = ["fra", "tur", "eng"]


def name(code: str) -> str:
    if code in LANGS:
        return LANGS[code][0]
    if code in SPECIAL_LANGS:
        return SPECIAL_LANGS[code][0]
    return code


def script(code: str) -> str | None:
    if code in LANGS:
        return LANGS[code][1]
    if code in SPECIAL_LANGS:
        return script(SPECIAL_LANGS[code][1][0])
    return None


def models_for(code: str) -> list[str]:
    """Modèles tessdata nécessaires pour lire une langue."""
    if code in SPECIAL_LANGS:
        return list(SPECIAL_LANGS[code][1])
    return [code]


def catalog(edition_langs: list[str] | None = None) -> list[dict]:
    app_codes = {UI_TO_OCR.get(c, c) for c in (edition_langs or [])}
    out = []
    for code, (nm, sc) in LANGS.items():
        if code in ("osd", "equ"):
            continue
        out.append({"code": code, "nom": nm, "ecriture": sc, "turcique": code in TURKIC, "app": code in app_codes,
                    "modeles": [code], "par_ecriture": code.startswith("script/")})
    for code, (nm, models) in SPECIAL_LANGS.items():
        out.append({"code": code, "nom": nm, "ecriture": script(code), "turcique": True, "app": code in app_codes,
                    "modeles": models, "par_ecriture": False, "sans_modele_propre": True})
    return sorted(out, key=lambda d: (d["par_ecriture"], d["nom"]))
