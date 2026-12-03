# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Normalisation des textes, nombres, dates et unités — toutes écritures (latine, cyrillique, arabe…)
et formats de nombres français, internationaux, turcs, arabes (chiffres ٠١٢٣…)."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from contextvars import ContextVar
from functools import lru_cache
from datetime import date, datetime

# ---------------------------------------------------------------- texte

_PUNCT = re.compile(r"[\W_]+")
_SPACES = re.compile(r"\s+")

# chiffres arabes orientaux et persans, séparateurs arabes -> équivalents latins (1 caractère pour 1)
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789,\u202f")


def latin_digits(s: str) -> str:
    return s.translate(DIGITS)


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def norm_text(s: str | None) -> str:
    """Majuscules, sans accents ni ponctuation, espaces simples. 'Plaque BA13 – 2,50m' -> 'PLAQUE BA13 2 50M'."""
    if not s:
        return ""
    s = strip_accents(latin_digits(str(s))).upper().replace("²", "2").replace("³", "3")
    s = _PUNCT.sub(" ", s)
    return _SPACES.sub(" ", s).strip()


def norm_ref(s: str | None) -> str:
    """Code article comparable : sans espaces, points, tirets ni zéros de tête. '00 123-456' -> '123456'."""
    if s is None:
        return ""
    s = strip_accents(latin_digits(str(s))).upper()
    if re.fullmatch(r"\d+\.0", s):  # code numérique lu comme flottant par Excel
        s = s[:-2]
    s = re.sub(r"[\W_]", "", s)
    return s.lstrip("0") or s


# Vocabulaire du bâtiment (activité « Bâtiment ») : mêmes articles, mots différents selon le fournisseur ou la région
# (« agglo » en Moselle et dans l'Est, « parpaing » ailleurs, « bloc béton » sur les tarifs). Un « panneau aggloméré »
# (bois) n'est pas un agglo.
_BUILDING = [
    (re.compile(r"(?<!PANNEAU )(?<!PANNEAUX )\bAGGLO(?:MERE)?S?\b(?! (?:BOIS|MELAMINE|STRATIFIE|BRUT|PANNEAU))"),
     "PARPAING"),
    (re.compile(r"\bPARPAINGS\b"), "PARPAING"),
    (re.compile(r"\bBLOCS? BETONS?\b"), "PARPAING"),
    (re.compile(r"\bBLOCS?(?= (?:CREUX|PLEIN|PLEINS|D ANGLE|ANGLE|DE COFFRAGE|COFFRAGE|A BANCHER|CHAINAGE|LINTEAU)\b)"),
     "PARPAING"),
    (re.compile(r"\bPLACO(?:PLATRE)?S?\b"), "PLAQUE PLATRE"),
    (re.compile(r"\bFERS?\b(?= (?:A )?BETON\b)"), "FER"),
]
# règles en service : celles de l'entreprise ouverte (une par requête), réglées par configure()
_RULES: ContextVar[tuple | None] = ContextVar("vdf_mots_equivalents", default=None)
_DEFAULT_RULES = tuple(_BUILDING)


@lru_cache(maxsize=64)
def _rules(activity: str | None, equivalences: str | None) -> tuple:
    rules = list(_BUILDING) if activity == "batiment" else []
    for line in (equivalences or "").splitlines():
        words = [norm_text(w) for w in line.split("=")]
        words = [w for w in words if w]
        if len(words) < 2:
            continue
        for w in sorted(set(words[1:]), key=len, reverse=True):
            if w != words[0]:
                rules.append((re.compile(rf"\b{re.escape(w)}\b"), words[0]))
    return tuple(rules)


def configure(activity: str | None, equivalences: str | None) -> None:
    """Mots équivalents en service : ceux du bâtiment pour l'activité « Bâtiment », plus ceux réglés à la main
    (une ligne par groupe : « pdt = pomme de terre », « agglo = parpaing = bloc béton »). Le premier mot de chaque
    ligne sert de forme commune. Vaut pour la requête (ou le fil) en cours : chaque entreprise a les siens."""
    _RULES.set(_rules(activity, equivalences or ""))
_DIMS = re.compile(r"(?<![.\d])\b\d+(?:X\d+)+\b(?!\.)")
_STOP = {"DE", "D", "DU", "DES", "LA", "LE", "LES", "L", "A", "AU", "AUX", "EN", "ET", "POUR", "AVEC", "SUR"}


def match_form(desig_norm: str) -> str:
    """Forme de comparaison d'une désignation déjà normalisée (norm_text) : synonymes du métier, mots vides
    retirés, dimensions et mesures collées (« 2500 X 1200 MM » -> « 2500X1200 », « 1 T » -> « 1T »)."""
    s = f" {desig_norm} "
    rules = _RULES.get()
    for rx, rep in (_DEFAULT_RULES if rules is None else rules):
        s = rx.sub(rep, s)
    # poids et volumes dans une même unité, avant de retirer « L » des mots vides : « 0,33 L » (lu « 0 33 L »),
    # « 33 cl » et « 330 ml » -> « 0.33L » ; « 500 g » et « 0,5 kg » -> « 0.5KG »
    s = _DECIMAL_QTY.sub(r"\1.\2\3", s)
    s = _QTY.sub(lambda m: _base_qty(float(m.group(1)), m.group(2)), s)
    s = " ".join(w for w in s.split() if w not in _STOP)
    s = re.sub(r"(\d) ?X ?(?=\d)", r"\1X", s)
    # dimensions dans un ordre fixe : « 20X50X20 » et « 20X20X50 » sont le même agglo
    s = _DIMS.sub(lambda m: "X".join(sorted(m.group(0).split("X"), key=int)), s)
    s = re.sub(r"(\d) ?MM\b", r"\1", s)
    s = re.sub(r"\b(\d+) (KG|G|GR|MG|T|M|M2|M3|L|CL|DL|ML|CM)\b", r"\1\2", s)
    return s.strip()


_SPEC_NUM = re.compile(r"(\d+(?:[.,]\d+)?)(?: ?(MG|KG|GR|G|T|ML|CL|DL|L)\b)?")
_BASE = {"MG": ("KG", 1e-6), "G": ("KG", 1e-3), "GR": ("KG", 1e-3), "KG": ("KG", 1.0), "T": ("KG", 1000.0),
         "ML": ("L", 1e-3), "CL": ("L", 1e-2), "DL": ("L", 1e-1), "L": ("L", 1.0)}


_DECIMAL_QTY = re.compile(r"(?<![\d.])(\d{1,4}) (\d{1,3}) ?(MG|KG|GR|G|T|ML|CL|DL|L)\b")
_QTY = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?) ?(MG|KG|GR|G|T|ML|CL|DL|L)\b")


def _base_qty(v: float, unit: str) -> str:
    base, factor = _BASE[unit]
    return f"{round(v * factor, 9):g}{base}"


def spec_numbers(designation: str | None) -> Counter:
    """Valeurs chiffrées d'une désignation (dimensions, poids, diamètre, section, longueur, classe…), comme un
    ensemble : « Bloc creux 20x50x20 B40 » -> {20, 20, 50, 40} ; « Ciment 32,5 sac 35 kg » -> {32.5, 35}."""
    out: Counter = Counter()
    for m in _SPEC_NUM.finditer(strip_accents(latin_digits(str(designation or ""))).upper()):
        try:
            v = float(m.group(1).replace(",", "."))
        except ValueError:
            continue
        unit = m.group(2)
        if unit:  # poids et volumes dans une même unité : « 500 g » = « 0,5 kg », « 33 cl » = « 0,33 L »
            out[_base_qty(v, unit)] += 1
        else:
            out[f"{v:g}"] += 1
    return out


# mentions qui ne changent pas l'article : marques de certification, « pièce », « unité »
_NOISE = {"NF", "CE", "CSTB", "ACERMI", "PIECE", "PIECES", "PCE", "PCS", "UNITE"}


def word_key(mform: str) -> str:
    """Les mots d'une désignation (forme de comparaison), sans ordre ni mentions de certification. Même clé :
    même article (« Agglos creux 20x20x50 B40 » = « Bloc béton creux B40 20x20x50 NF »)."""
    return " ".join(sorted(set(mform.split()) - _NOISE))


def same_numbers(a: Counter, b: Counter) -> bool:
    """Deux désignations peuvent désigner le même article seulement si les valeurs chiffrées de l'une se
    retrouvent toutes dans l'autre. 15x20x50 et 20x20x50, 25 kg et 35 kg, HA 10 et HA 12, M48 et M70, Ø100 et
    Ø110 : articles différents, jamais confondus."""
    return not (a - b) or not (b - a)


def tokens(s: str) -> list[str]:
    return [t for t in norm_text(s).split(" ") if t]


# ---------------------------------------------------------------- nombres

_NUM_RE = re.compile(
    r"""(?<![\w.,])            # pas collé à un mot
        -?\s?
        (?:\d{1,3}(?:[   .]\d{3})+|\d+)   # partie entière, milliers séparés ou non
        (?:[.,]\d+)?            # décimales
        (?![\w])""",
    re.X,
)


def parse_number(value) -> float | None:
    """'1 234,56' / '1.234,56' / '1,234.56' / '12.5' / 12 / '-3,00 €' -> float."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = latin_digits(str(value)).strip()
    if not s:
        return None
    neg = s.startswith("-") or (s.startswith("(") and s.endswith(")")) or s.endswith("-")
    s = re.sub(r"[^\d,.   ]", "", s).replace(" ", " ").replace(" ", " ").strip()
    if not s or not re.search(r"\d", s):
        return None
    s = s.replace(" ", "")
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):  # 1.234,56
            s = s.replace(".", "").replace(",", ".")
        else:  # 1,234.56
            s = s.replace(",", "")
    elif "," in s:
        parts = s.split(",")
        if len(parts) > 2:  # 1,234,567
            s = s.replace(",", "")
        else:
            s = s.replace(",", ".")
    elif s.count(".") > 1:  # 1.234.567
        s = s.replace(".", "")
    try:
        n = float(s)
    except ValueError:
        return None
    return -n if neg else n


def find_numbers(line: str) -> list[tuple[int, int, float, str]]:
    """Tous les nombres d'une ligne : (début, fin, valeur, texte brut)."""
    out = []
    line = latin_digits(line)
    for m in _NUM_RE.finditer(line):
        raw = m.group(0)
        v = parse_number(raw)
        if v is not None:
            out.append((m.start(), m.end(), v, raw.strip()))
    return out


# ---------------------------------------------------------------- dates

_DATE_RES = [
    (re.compile(r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})\b"), "dmy"),
    (re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"), "ymd"),
    (re.compile(r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2})\b"), "dmy2"),
    (re.compile(r"\b(\d{4})(\d{2})(\d{2})\b"), "ymd"),
]


def parse_date(value) -> str | None:
    """Renvoie une date ISO 'AAAA-MM-JJ' ou None."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    s = latin_digits(str(value)).strip()
    for rx, kind in _DATE_RES:
        m = rx.search(s)
        if not m:
            continue
        a, b, c = (int(x) for x in m.groups())
        if kind == "ymd":
            y, mo, d = a, b, c
        elif kind == "dmy":
            d, mo, y = a, b, c
        else:
            d, mo, y = a, b, 2000 + c
        try:
            return date(y, mo, d).isoformat()
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------- unités

UNIT_ALIASES = {
    "U": "U", "UN": "U", "UNI": "U", "UNITE": "U", "PCE": "U", "PC": "U", "PIECE": "U", "PIECES": "U",
    "EA": "U", "C62": "U", "H87": "U", "P": "U",
    "M": "M", "ML": "M", "MTR": "M", "MET": "M", "METRE": "M", "LM": "M",
    "M2": "M2", "MQ": "M2", "MTK": "M2", "MCA": "M2",
    "M3": "M3", "MTQ": "M3", "MC": "M3",
    "KG": "KG", "KGM": "KG", "KILO": "KG",
    "T": "T", "TNE": "T", "TO": "T", "TONNE": "T",
    "L": "L", "LTR": "L", "LITRE": "L",
    "SAC": "SAC", "SA": "SAC", "SC": "SAC",
    "RL": "ROULEAU", "ROUL": "ROULEAU", "ROULEAU": "ROULEAU", "RO": "ROULEAU",
    "PAL": "PALETTE", "PALETTE": "PALETTE", "PF": "PALETTE",
    "BTE": "BOITE", "BT": "BOITE", "BOITE": "BOITE", "BX": "BOITE",
    "LOT": "LOT", "LO": "LOT", "KIT": "LOT", "SET": "LOT", "JEU": "LOT",
    "CART": "CARTON", "CARTON": "CARTON", "CT": "CARTON",
    "PAQ": "PAQUET", "PAQUET": "PAQUET", "PQT": "PAQUET", "PA": "PAQUET", "PK": "PAQUET",
    "BAR": "BARRE", "BARRE": "BARRE", "BRE": "BARRE",
    "FUT": "FUT", "SEAU": "SEAU", "BID": "BIDON", "BIDON": "BIDON",
    "H": "H", "HUR": "H", "HEURE": "H", "FORFAIT": "FORFAIT", "FFT": "FORFAIT", "FT": "FORFAIT",
    "CENT": "CENT", "MIL": "MILLE", "MILLE": "MILLE",
}


# unités dans d'autres langues (turc, allemand, anglais, espagnol, portugais, italien, néerlandais,
# polonais, russe/cyrillique, arabe) — clés normalisées au chargement
_UNITS_INTL = {
    "U": ["adet", "ad", "stk", "stück", "stueck", "pcs", "pce", "piece", "each", "ud", "uds", "unidad", "unidades",
          "un", "und", "pz", "pezzo", "pezzi", "nr", "szt", "sztuka", "st", "шт", "штук", "штука", "قطعة", "عدد", "حبة"],
    "M": ["mt", "metre", "meter", "metro", "metros", "mb", "lfm", "м", "пм", "متر"],
    "M2": ["m²", "qm", "mq", "metrekare", "м2", "м²", "кв м", "متر مربع", "م2"],
    "M3": ["m³", "cbm", "metreküp", "м3", "м³", "куб м", "م3"],
    "KG": ["kilogram", "kilogramm", "кг", "كغ", "كجم"],
    "T": ["ton", "tonne", "tonelada", "tonnellata", "т", "тн", "طن"],
    "L": ["lt", "liter", "litro", "litre", "л", "لتر"],
    "SAC": ["torba", "çuval", "cuval", "sack", "bag", "saco", "sacco", "zak", "worek", "мешок", "меш", "كيس"],
    "ROULEAU": ["rulo", "rolle", "roll", "rollo", "rotolo", "rol", "rolka", "рул", "рулон", "لفة"],
    "PALETTE": ["palet", "pallet", "paleta", "paletta", "pal", "палета", "поддон", "منصة"],
    "PAQUET": ["paket", "pack", "pkt", "paquete", "pacco", "pak", "paczka", "уп", "упак", "пачка", "علبة"],
    "BOITE": ["kutu", "box", "karton", "caja", "scatola", "doos", "коробка"],
    "BARRE": ["çubuk", "cubuk", "stange", "bar", "barra", "pręt", "pret", "пруток"],
    "H": ["saat", "std", "stunde", "hr", "hour", "hora", "ora", "uur", "godz", "ч", "час", "ساعة"],
    "FORFAIT": ["götürü", "goturu", "pauschal", "pausch", "lump sum", "global", "forfait", "a corpo", "паушально"],
    "LOT": ["takım", "takim", "satz", "set", "juego", "kit", "комплект", "компл", "طقم"],
}
for _canon, _words in _UNITS_INTL.items():
    for _w in _words:
        _k = norm_text(_w).replace(" ", "")
        if _k:
            UNIT_ALIASES.setdefault(_k, _canon)


def norm_unit(u: str | None) -> str:
    if not u:
        return ""
    key = norm_text(u).replace(" ", "")
    return UNIT_ALIASES.get(key, key)


def is_unit_token(tok: str) -> bool:
    return norm_text(tok).replace(" ", "") in UNIT_ALIASES


def round2(x: float | None) -> float | None:
    return None if x is None else round(x + 0.0, 2)


def round4(x: float | None) -> float | None:
    return None if x is None else round(x + 0.0, 4)
