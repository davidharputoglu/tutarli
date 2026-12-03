# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Comparer les offres.

- Prix des fournisseurs : pour un article tapé par l'acheteur (« agglo 20 », « BA13 », un code article), le prix
  convenu chez chaque fournisseur, le moins cher repéré pour chaque unité (on ne compare pas un prix au m² à un prix
  à la pièce).
- Devis côte à côte : les lignes de plusieurs devis sont rapprochées article par article ; pour chaque article, le
  meilleur prix unitaire, l'écart des autres, et le total si l'on achète chaque article au moins cher.
"""

from __future__ import annotations

import re
import sqlite3
from collections import defaultdict
from datetime import date
from difflib import SequenceMatcher

from .db import rows
from .engine import _effective, document_with_lines
from .normalize import match_form, norm_ref, norm_text, norm_unit, round2, round4, same_numbers, spec_numbers

ALIGN_THRESHOLD = 0.80  # ressemblance minimale de deux désignations de devis différents pour un même article
SAME_PRICE = 0.005      # écart de prix unitaire en dessous duquel deux offres sont « au même prix »


_SPEC_PART = re.compile(r"([\d.]+)(\D*)")
_SPEC_UNIT = {"KG": "kg", "L": "L"}


def _spec_key(v: str) -> tuple:
    m = _SPEC_PART.match(v)
    return (m.group(2), float(m.group(1))) if m else ("~", 0.0)


def _spec_text(v: str) -> str:
    """« 35KG » → « 35 kg », « 0.33L » → « 0.33 L », « 20 » → « 20 »."""
    m = _SPEC_PART.match(v)
    if not m or not m.group(2):
        return v
    return f"{m.group(1)} {_SPEC_UNIT.get(m.group(2), m.group(2))}"


def _ratio(a: str, b: str) -> float:
    """Ressemblance de deux désignations (forme de comparaison), mots dans l'ordre ou non."""
    if not a or not b:
        return 0.0
    r = SequenceMatcher(None, a, b).ratio()
    if r >= 0.999:
        return r
    return max(r, SequenceMatcher(None, " ".join(sorted(a.split())), " ".join(sorted(b.split()))).ratio())


# ====================================================================== prix des fournisseurs

def _current_items(items: list[dict], on_date: str) -> list[dict]:
    """Pour chaque article de chaque fournisseur, le prix en vigueur à cette date (comme pour la vérification)."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for it in items:
        key = (it["supplier_id"], "R", it["ref_norm"]) if it["ref_norm"] else (it["supplier_id"], "D", it["desig_norm"])
        groups[key].append(it)
    out = []
    for versions in groups.values():
        e = _effective(versions, on_date)
        if e:
            out.append(e)
    return out


def _coverage(q_tokens: list[str], words: list[str]) -> float:
    """Part des mots cherchés présents dans la désignation (« 20 » trouve « 20X50X20 », « BA » trouve « BA13 »)."""
    if not q_tokens:
        return 0.0
    found = 0
    for t in q_tokens:
        if len(t) == 1:
            found += t in words
        else:
            found += any(t in w for w in words)
    return found / len(q_tokens)


def search_prices(con: sqlite3.Connection, query: str, supplier_ids: list[int] | None = None,
                  on_date: str | None = None, per_supplier: int = 5) -> dict:
    """Offres des fournisseurs pour un article. `supplier_ids` : fournisseurs visibles par le compte (None = tous)."""
    on_date = on_date or date.today().isoformat()
    q_norm = norm_text(query)
    out = {"query": query, "date": on_date, "offers": [], "groups": []}
    if not q_norm or (supplier_ids is not None and not supplier_ids):
        return out
    q_mf = match_form(q_norm)
    q_tokens = [t for t in q_mf.split(" ") if t]
    q_ref = norm_ref(query)
    q_spec = spec_numbers(query)
    where, params = "", []
    if supplier_ids is not None:
        where, params = f"WHERE p.supplier_id IN ({','.join('?' * len(supplier_ids))})", list(supplier_ids)
    items = rows(con.execute(
        f"""SELECT p.*, s.name AS supplier_name, s.currency AS supplier_currency
            FROM price_items p JOIN suppliers s ON s.id = p.supplier_id {where}""", params))
    default_cur = (con.execute("SELECT value FROM settings WHERE key = 'currency'").fetchone() or ["EUR"])[0] or "EUR"
    found: dict[int, list[dict]] = defaultdict(list)
    for it in _current_items(items, on_date):
        mf = match_form(it["desig_norm"] or "")
        spec = spec_numbers(it["designation"] or it["desig_norm"])
        if q_ref and len(q_ref) >= 3 and it["ref_norm"] == q_ref:
            cov, r, kind = 1.0, 1.0, "reference"
        else:
            if q_spec - spec:  # « agglo 20 » ne trouve pas un bloc de 15, ni un tube de 200
                continue
            cov = _coverage(q_tokens, mf.split(" "))
            r = _ratio(q_mf, mf)
            kind = "designation"
            if cov < 1.0 and r < 0.8:
                continue
        found[it["supplier_id"]].append({
            "supplier_id": it["supplier_id"], "supplier_name": it["supplier_name"],
            "currency": it["supplier_currency"] or default_cur,
            "item_id": it["id"], "reference": it["reference"], "designation": it["designation"],
            "unit": it["unit"], "unit_norm": it["unit_norm"] or "", "price": it["price"],
            "valid_from": it["valid_from"], "to_confirm": bool(it["to_confirm"]),
            "match": kind, "score": round(0.7 * cov + 0.3 * r, 4), "_spec": spec,
        })
    offers = []
    for lst in found.values():
        lst.sort(key=lambda o: (-o["score"], o["price"]))
        offers += lst[:per_supplier]
    # on ne compare que le même article : même unité, même devise, et mêmes valeurs chiffrées (dimensions, poids,
    # diamètre…). Un bloc de 15 et un bloc de 20 vont dans deux groupes, jamais l'un « moins cher » que l'autre.
    clusters: list[tuple[tuple, list[dict]]] = []
    for o in sorted(offers, key=lambda o: -o["score"]):
        key = (o["unit_norm"], o["currency"])
        for k, members in clusters:
            if k == key and all(same_numbers(o["_spec"], m["_spec"]) for m in members):
                members.append(o)
                break
        else:
            clusters.append((key, [o]))
    out_groups = []
    for (unit, cur), lst in clusters:
        common = lst[0]["_spec"]
        for o in lst[1:]:
            common = common & o["_spec"]
        spec_label = " · ".join(_spec_text(v) for v in sorted(common.elements(), key=_spec_key))
        best = min(o["price"] for o in lst)
        for o in lst:
            o["best"] = o["price"] - best < SAME_PRICE
            o["diff"] = round4(o["price"] - best)
            o["diff_pct"] = round2((o["price"] - best) / best * 100) if best else None
        lst.sort(key=lambda o: (o["price"], -o["score"]))
        out_groups.append({"unit": lst[0]["unit"] or unit, "unit_norm": unit, "currency": cur, "best_price": best,
                           "spec": spec_label, "suppliers": len({o["supplier_id"] for o in lst}), "offers": lst})
    for o in offers:
        o.pop("_spec", None)
    # d'abord les unités où plusieurs fournisseurs se comparent, puis les plus pertinentes
    out_groups.sort(key=lambda g: (-g["suppliers"], -max(o["score"] for o in g["offers"]), g["unit_norm"]))
    out["groups"] = out_groups
    out["offers"] = [o for g in out_groups for o in g["offers"]]
    return out


# ====================================================================== devis côte à côte

def _contained(a: str, b: str) -> bool:
    """Tous les mots (au moins deux) de la désignation la plus courte se retrouvent dans l'autre."""
    wa, wb = set(a.split()), set(b.split())
    short, long_ = (wa, wb) if len(wa) <= len(wb) else (wb, wa)
    return len(short) >= 2 and short <= long_

def _paid_price(ln: dict) -> float | None:
    if ln.get("quantity") and ln.get("amount") is not None:
        return abs(ln["amount"] / ln["quantity"])
    return abs(ln["unit_price"]) if ln.get("unit_price") is not None else None


def compare_documents(con: sqlite3.Connection, doc_ids: list[int], threshold: float = ALIGN_THRESHOLD) -> dict:
    """Rapproche les lignes de plusieurs devis (ou factures) article par article."""
    docs = [d for d in (document_with_lines(con, i) for i in doc_ids) if d]
    groups: list[dict] = []
    for d in docs:
        for ln in d["lines"]:
            price = _paid_price(ln)
            if ln.get("ignored") or price is None:
                continue
            mf = match_form(norm_text(ln.get("designation")))
            ref = norm_ref(ln.get("reference"))
            spec = spec_numbers(ln.get("designation"))
            unit = norm_unit(ln.get("unit"))
            best, best_r = None, 0.0
            for g in groups:
                if d["id"] in g["cells"]:
                    continue
                if not (ref and len(ref) >= 3 and ref in g["refs"]) and not same_numbers(spec, g["spec"]):
                    continue  # autres dimensions ou valeurs : un autre article
                r = 1.0 if ref and len(ref) >= 3 and ref in g["refs"] else _ratio(mf, g["mf"])
                if r < threshold and _contained(mf, g["mf"]) and (not unit or not g["unit"] or unit == g["unit"]):
                    r = threshold  # « Ciment 35kg » et « Ciment 32,5 sac de 35 kg » : tous les mots du plus court
                if r > best_r:
                    best, best_r = g, r
            cell = {"line_id": ln["id"], "reference": ln.get("reference"), "designation": ln.get("designation"),
                    "quantity": ln.get("quantity"), "unit": ln.get("unit"), "unit_norm": norm_unit(ln.get("unit")),
                    "price": round4(price), "amount": ln.get("amount"), "status": ln.get("status"),
                    "expected_price": ln.get("expected_price")}
            if best is not None and best_r >= threshold:
                best["cells"][d["id"]] = cell
                if ref:
                    best["refs"].add(ref)
            else:
                groups.append({"mf": mf, "unit": unit, "spec": spec, "refs": {ref} if ref else set(),
                               "designation": ln.get("designation"),
                               "reference": ln.get("reference"), "cells": {d["id"]: cell}})
    currencies = {d["currency"] for d in docs}
    same_cur = len(currencies) <= 1
    # total : montants du devis ; total_ref : mêmes quantités pour tous (la plus grande demandée), pour comparer
    totals = {d["id"]: {"document_id": d["id"], "total": 0.0, "total_ref": 0.0, "lines": 0, "missing": 0, "best_lines": 0}
              for d in docs}
    qty_differ = False
    basket = 0.0
    basket_complete = True
    out_groups = []
    for g in groups:
        cells = g["cells"]
        units = {c["unit_norm"] for c in cells.values() if c["unit_norm"]}
        comparable = same_cur and len(units) <= 1 and len(cells) >= 2
        best = min(c["price"] for c in cells.values())
        qty_ref = max((c["quantity"] or 0) for c in cells.values()) or None
        if len({c["quantity"] for c in cells.values()}) > 1:
            qty_differ = True
        for did, c in cells.items():
            amount = c["amount"] if c["amount"] is not None else (c["price"] * c["quantity"] if c["quantity"] else None)
            c["amount"] = round2(amount) if amount is not None else None
            c["best"] = comparable and c["price"] - best < SAME_PRICE
            c["diff"] = round4(c["price"] - best) if comparable else None
            c["diff_pct"] = round2((c["price"] - best) / best * 100) if comparable and best else None
            t = totals[did]
            t["total"] += c["amount"] or 0.0
            t["total_ref"] += c["price"] * (qty_ref or 0)
            t["lines"] += 1
            t["best_lines"] += c["best"]
        for did in totals:
            if did not in cells:
                totals[did]["missing"] += 1
        if qty_ref:
            basket += best * qty_ref
        else:
            basket_complete = False
        out_groups.append({"designation": g["designation"], "reference": g["reference"], "comparable": comparable,
                           "units_differ": len(units) > 1, "best_price": round4(best),
                           "quantity": qty_ref, "best_amount": round2(best * qty_ref) if qty_ref else None,
                           "cells": {str(k): v for k, v in cells.items()}})
    # articles présents dans plusieurs devis d'abord (ce sont eux que l'on compare), puis dans l'ordre des devis
    out_groups.sort(key=lambda g: -len(g["cells"]))
    for t in totals.values():
        t["total"] = round2(t["total"])
        t["total_ref"] = round2(t["total_ref"])
    complete = [t for t in totals.values() if t["missing"] == 0]
    best_single = min(complete, key=lambda t: t["total_ref"]) if complete and same_cur else None
    return {
        "documents": [{"id": d["id"], "number": d.get("number"), "doc_type": d["doc_type"], "date": d.get("doc_date"),
                       "supplier_id": d.get("supplier_id"), "supplier_name": d.get("supplier_name"),
                       "chantier": d.get("chantier"), "currency": d["currency"], **totals[d["id"]]} for d in docs],
        "groups": out_groups,
        "currency": next(iter(currencies)) if same_cur and currencies else None,
        "currencies_differ": not same_cur,
        "quantities_differ": qty_differ,
        "basket_total": round2(basket) if same_cur and basket_complete else None,
        "best_single": best_single["document_id"] if best_single else None,
        "saving": round2(best_single["total_ref"] - basket) if best_single and same_cur and basket_complete else None,
    }
