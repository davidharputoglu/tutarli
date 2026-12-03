# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Lecture des tableaux Excel (.xlsx, .xlsm, .xls) et CSV, avec repérage automatique des colonnes."""

from __future__ import annotations

import csv
import io
from pathlib import Path

from ..i18n import MsgError
from ..normalize import norm_text, parse_date, parse_number

# Champ -> liste de (intitulé normalisé, poids). Un poids plus élevé l'emporte en cas de doublon.
FIELDS: dict[str, list[tuple[str, int]]] = {
    "reference": [("CODE ARTICLE", 10), ("REF ARTICLE", 10), ("REFERENCE ARTICLE", 10), ("CODE PRODUIT", 9),
                  ("REFERENCE", 8), ("REF", 8), ("CODE", 7), ("N ARTICLE", 7), ("NO ARTICLE", 7), ("ARTICLE", 4),
                  ("REF FOURNISSEUR", 6), ("REF FABRICANT", 3), ("SKU", 6), ("CODE EAN", 2), ("EAN", 2), ("GENCOD", 2)],
    "designation": [("DESIGNATION", 10), ("LIBELLE", 10), ("LIBELLE ARTICLE", 10), ("DESCRIPTION", 9),
                    ("DESIGNATION ARTICLE", 10), ("PRODUIT", 6), ("ARTICLE", 3), ("NOM", 4)],
    "unit": [("UNITE", 10), ("UNITE DE VENTE", 10), ("UNITE VENTE", 10), ("UV", 9), ("U", 7), ("UNIT", 8), ("UNITE FACTUREE", 10)],
    "price_net": [("PRIX NET", 10), ("PRIX NET HT", 10), ("PU NET", 10), ("PU NET HT", 10), ("NET", 7), ("PRIX REMISE", 9),
                  ("PRIX CLIENT", 9), ("PRIX NEGOCIE", 10), ("PRIX CONVENU", 10), ("PRIX ACHAT", 8), ("PRIX D ACHAT", 8),
                  ("PU", 6), ("PU HT", 6), ("PRIX", 5), ("PRIX HT", 6), ("PRIX UNITAIRE", 6), ("PRIX UNITAIRE HT", 6),
                  ("TARIF", 4), ("TARIF HT", 4), ("UNIT PRICE", 6), ("PRICE", 5)],
    "price_gross": [("PRIX BRUT", 10), ("PU BRUT", 10), ("PRIX PUBLIC", 10), ("PRIX CATALOGUE", 10), ("TARIF PUBLIC", 10),
                    ("BRUT", 7), ("PRIX BASE", 7), ("TARIF BRUT", 10)],
    "discount": [("REMISE", 10), ("REMISE %", 10), ("TAUX REMISE", 10), ("REM", 8), ("REMISE CLIENT", 10), ("DISCOUNT", 8)],
    "base_qty": [("PAR", 6), ("POUR", 5), ("PRIX PAR", 8), ("BASE PRIX", 8), ("QTE PRIX", 7)],
    "quantity": [("QTE", 10), ("QUANTITE", 10), ("QTE FACTUREE", 10), ("QUANTITE FACTUREE", 10), ("QTY", 9),
                 ("QTE LIVREE", 8), ("NB", 5), ("NOMBRE", 6)],
    "amount": [("MONTANT HT", 10), ("MONTANT NET HT", 10), ("TOTAL HT", 9), ("MONTANT", 8), ("TOTAL LIGNE", 9),
               ("MONTANT LIGNE", 9), ("TOTAL", 6), ("NET HT", 6), ("AMOUNT", 7)],
    "chantier": [("CHANTIER", 10), ("REF CHANTIER", 10), ("NOM CHANTIER", 10), ("AFFAIRE", 8), ("VOTRE REFERENCE", 7),
                 ("VOTRE REF", 7), ("REF CLIENT", 5), ("PROJET", 6)],
    "doc_number": [("N FACTURE", 10), ("NUMERO FACTURE", 10), ("NO FACTURE", 10), ("FACTURE", 7), ("N DOCUMENT", 8),
                   ("NUMERO DOCUMENT", 8), ("PIECE", 5), ("N PIECE", 7)],
    "doc_date": [("DATE FACTURE", 10), ("DATE", 6), ("DATE DOCUMENT", 9), ("DATE PIECE", 8)],
    "valid_from": [("DATE EFFET", 10), ("DATE D EFFET", 10), ("DATE DEBUT", 9), ("VALIDE DU", 9), ("A PARTIR DU", 9),
                   ("DATE APPLICATION", 9), ("DEBUT VALIDITE", 9)],
    "supplier": [("FOURNISSEUR", 10), ("NOM FOURNISSEUR", 10), ("VENDEUR", 6)],
}


# ---------------------------------------------------------------- lecture brute

def read_rows(path: Path) -> list[list]:
    ext = path.suffix.lower()
    if ext in (".xlsx", ".xlsm"):
        return _read_xlsx(path)
    if ext == ".xls":
        return _read_xls(path)
    return _read_csv(path)


def _read_xlsx(path: Path) -> list[list]:
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    best: list[list] = []
    best_score = -1
    for ws in wb.worksheets:
        data = [list(r) for r in ws.iter_rows(values_only=True)]
        data = [r for r in data if any(c not in (None, "") for c in r)]
        hdr = find_header(data)
        score = (hdr[2] if hdr else 0) * 100000 + len(data)
        if score > best_score:
            best, best_score = data, score
    wb.close()
    return best


def _read_xls(path: Path) -> list[list]:
    import xlrd

    book = xlrd.open_workbook(path)
    best: list[list] = []
    best_score = -1
    for sh in book.sheets():
        data = []
        for i in range(sh.nrows):
            r = []
            for c in sh.row(i):
                if c.ctype == xlrd.XL_CELL_DATE:
                    try:
                        r.append(xlrd.xldate.xldate_as_datetime(c.value, book.datemode))
                    except Exception:  # noqa: BLE001
                        r.append(c.value)
                else:
                    r.append(c.value)
            if any(v not in (None, "") for v in r):
                data.append(r)
        hdr = find_header(data)
        score = (hdr[2] if hdr else 0) * 100000 + len(data)
        if score > best_score:
            best, best_score = data, score
    return best


def _read_csv(path: Path) -> list[list]:
    raw = path.read_bytes()
    text = None
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    sample = text[:20000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t|")
        delim = dialect.delimiter
    except csv.Error:
        delim = max(";,\t|", key=sample.count)
    return [r for r in csv.reader(io.StringIO(text), delimiter=delim) if any(c.strip() for c in r)]


# ---------------------------------------------------------------- repérage des colonnes

def _score_cell(cell, field: str) -> int:
    t = norm_text(str(cell)) if cell is not None else ""
    if not t or len(t) > 60:
        return 0
    best = 0
    for label, w in FIELDS[field]:
        if t == label:
            best = max(best, w * 3)
        elif len(label) >= 3 and (t.startswith(label + " ") or t.endswith(" " + label)):
            best = max(best, w * 2)
        elif len(label) >= 4 and f" {label} " in f" {t} ":
            best = max(best, w)
    return best


def map_columns(header: list) -> dict[str, int]:
    """Associe chaque champ connu à une colonne (affectation gloutonne par score)."""
    scores = []
    for ci, cell in enumerate(header):
        for f in FIELDS:
            s = _score_cell(cell, f)
            if s:
                scores.append((s, f, ci))
    scores.sort(reverse=True)
    used_cols, mapping = set(), {}
    for s, f, ci in scores:
        if f in mapping or ci in used_cols:
            continue
        mapping[f] = ci
        used_cols.add(ci)
    return mapping


def find_header(data: list[list], max_scan: int = 40) -> tuple[int, dict, int] | None:
    best = None
    for i, r in enumerate(data[:max_scan]):
        m = map_columns(r)
        has_price = any(k in m for k in ("price_net", "price_gross", "amount"))
        has_item = any(k in m for k in ("reference", "designation"))
        if not (has_price and has_item):
            continue
        score = len(m)
        if not best or score > best[2]:
            best = (i, m, score)
    return best


def _cell(r: list, m: dict, f: str):
    ci = m.get(f)
    if ci is None or ci >= len(r):
        return None
    v = r[ci]
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


def _text(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip()
    return s or None


# ---------------------------------------------------------------- listes de prix

def parse_price_table(path: Path) -> tuple[list[dict], dict]:
    data = read_rows(path)
    hdr = find_header(data)
    if not hdr:
        raise MsgError("err.columns_prices")
    hi, m, _ = hdr
    items, skipped = [], 0
    for r in data[hi + 1:]:
        ref, des = _text(_cell(r, m, "reference")), _text(_cell(r, m, "designation"))
        if not ref and not des:
            skipped += 1
            continue
        net = parse_number(_cell(r, m, "price_net"))
        gross = parse_number(_cell(r, m, "price_gross"))
        disc = parse_number(_cell(r, m, "discount"))
        if disc is not None and 0 < disc < 1 and isinstance(_cell(r, m, "discount"), float):
            disc *= 100  # 0,35 lu comme 35 %
        price = net
        if price is None and gross is not None:
            price = gross * (1 - (disc or 0) / 100)
        if price is None:
            skipped += 1
            continue
        base = parse_number(_cell(r, m, "base_qty"))
        if base and base > 1:
            price = price / base
        items.append({
            "reference": ref, "designation": des, "unit": _text(_cell(r, m, "unit")),
            "price": round(price, 6), "valid_from": parse_date(_cell(r, m, "valid_from")),
        })
    info = {"header_row": hi + 1, "columns": {f: _text(data[hi][ci]) for f, ci in m.items()}, "skipped": skipped}
    return items, info


# ---------------------------------------------------------------- factures en tableau

def parse_invoice_table(path: Path) -> list[dict]:
    """Un fichier peut contenir plusieurs factures (colonne N° facture) : renvoie une liste de documents."""
    data = read_rows(path)
    hdr = find_header(data)
    if not hdr:
        raise MsgError("err.columns_invoice")
    hi, m, _ = hdr
    docs: dict[str, dict] = {}
    order: list[str] = []
    for r in data[hi + 1:]:
        ref, des = _text(_cell(r, m, "reference")), _text(_cell(r, m, "designation"))
        qty = parse_number(_cell(r, m, "quantity"))
        net = parse_number(_cell(r, m, "price_net"))
        gross = parse_number(_cell(r, m, "price_gross"))
        disc = parse_number(_cell(r, m, "discount"))
        amount = parse_number(_cell(r, m, "amount"))
        if not ref and not des:
            continue
        if des and norm_text(des).startswith(("TOTAL", "SOUS TOTAL", "TVA", "NET A PAYER")):
            continue
        pu = net if net is not None else (gross * (1 - (disc or 0) / 100) if gross is not None else None)
        base = parse_number(_cell(r, m, "base_qty"))
        if pu is not None and base and base > 1:
            pu = pu / base
        if pu is None and amount is None:
            continue
        if amount is None and pu is not None and qty is not None:
            amount = round(pu * qty, 2)
        if qty is None and pu and amount is not None:
            qty = round(amount / pu, 4)
        key = _text(_cell(r, m, "doc_number")) or ""
        if key not in docs:
            order.append(key)
            docs[key] = {
                "doc_type": "facture", "number": key or None, "date": parse_date(_cell(r, m, "doc_date")),
                "chantier": _text(_cell(r, m, "chantier")), "supplier_name": _text(_cell(r, m, "supplier")),
                "supplier_siret": None, "total_ht": None, "lines": [], "warnings": [], "text": "",
            }
        d = docs[key]
        if not d["chantier"]:
            d["chantier"] = _text(_cell(r, m, "chantier"))
        d["lines"].append({"reference": ref, "designation": des, "quantity": qty,
                           "unit": _text(_cell(r, m, "unit")), "unit_price": pu, "amount": amount})
    out = [docs[k] for k in order]
    for d in out:
        if d["number"] and norm_text(d["number"]).startswith("AV"):
            d["doc_type"] = "avoir"
    return out
