# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Exports Excel dans la langue demandée : rapport de contrôle (réclamation fournisseur), écarts,
prix manquants, récap chantier, liste de prix. Les montants gardent la devise du document."""

from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .i18n import render_all, t

FILL = {"ecart": "FDE2E1", "manquant": "FEF3C7", "a_verifier": "E0E7FF", "ok": "DCFCE7"}
HEAD_FILL = PatternFill("solid", fgColor="0E7C86")
HEAD_FONT = Font(bold=True, color="FFFFFF")
SYMBOL = {"EUR": "€", "USD": "$", "GBP": "£", "TRY": "₺", "RUB": "₽", "KZT": "₸", "AZN": "₼"}


def _fmt(cur: str | None, decimals: int = 2) -> str:
    sym = SYMBOL.get((cur or "EUR").upper(), (cur or "EUR").upper())
    return f'#,##0.{"0" * decimals} "{sym}"'


def _fmt_money(v: float | None, cur: str | None) -> str:
    if v is None:
        return "—"
    sym = SYMBOL.get((cur or "EUR").upper(), (cur or "EUR").upper())
    return f"{v:,.2f} {sym}".replace(",", " ")


def _table(ws, headers: list[str], data: list[list], money_cols=(), money4_cols=(), status_col=None,
           status_keys: list | None = None, start_row: int = 1, currencies: list | None = None) -> None:
    for ci, h in enumerate(headers, 1):
        c = ws.cell(row=start_row, column=ci, value=h)
        c.fill, c.font = HEAD_FILL, HEAD_FONT
        c.alignment = Alignment(vertical="center", wrap_text=True)
    for ri, r in enumerate(data, start_row + 1):
        cur = currencies[ri - start_row - 1] if currencies else None
        for ci, v in enumerate(r, 1):
            c = ws.cell(row=ri, column=ci, value=v)
            if ci in money_cols:
                c.number_format = _fmt(cur)
            elif ci in money4_cols:
                c.number_format = _fmt(cur, 4)
        if status_col and status_keys:
            key = status_keys[ri - start_row - 1]
            if key in FILL:
                ws.cell(row=ri, column=status_col).fill = PatternFill("solid", fgColor=FILL[key])
    for ci, h in enumerate(headers, 1):
        width = max([len(str(h))] + [len(str(r[ci - 1])) for r in data if r[ci - 1] is not None] + [8])
        ws.column_dimensions[get_column_letter(ci)].width = min(55, width + 2)
    ws.freeze_panes = ws.cell(row=start_row + 1, column=1)
    if data:
        ws.auto_filter.ref = f"A{start_row}:{get_column_letter(len(headers))}{start_row + len(data)}"


def _title(ws, lines: list[str]) -> int:
    for i, txt in enumerate(lines, 1):
        ws.cell(row=i, column=1, value=txt).font = Font(bold=(i == 1), size=14 if i == 1 else 11)
    return len(lines) + 2


def _save(wb: Workbook) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _paid(ln: dict) -> float | None:
    if ln.get("quantity") and ln.get("amount") is not None:
        return abs(ln["amount"] / ln["quantity"])
    return abs(ln["unit_price"]) if ln.get("unit_price") is not None else None


def document_report(doc: dict, app_name: str, lang: str) -> bytes:
    s, cur = doc["summary"], doc.get("currency")
    wb = Workbook()
    ws = wb.active
    ws.title = t(lang, "xl.sheet_check")[:31]
    kind = t(lang, f"doctype.{doc['doc_type']}")
    start = _title(ws, [
        t(lang, "xl.check_title", kind=kind, number=doc.get("number") or "—",
          supplier=doc.get("supplier_name") or t(lang, "common.unknown_supplier")),
        t(lang, "xl.check_sub", date=doc.get("doc_date") or "—", chantier=doc.get("chantier") or "—"),
        t(lang, "xl.check_totals", claim=_fmt_money(s["a_reclamer"], cur), favor=_fmt_money(s["en_votre_faveur"], cur),
          missing=s["manquant"]),
        t(lang, "xl.generated", app=app_name),
    ])
    headers = [t(lang, k) for k in ("col.code", "col.designation", "col.qty", "col.unit", "col.paid", "col.agreed",
                                     "col.diff_unit", "col.error", "col.amount", "col.status", "col.note")]
    data, keys = [], []
    for ln in doc["lines"]:
        data.append([ln.get("reference"), ln.get("designation"), ln.get("quantity"), ln.get("unit"), _paid(ln),
                     ln.get("expected_price"), ln.get("diff_unit"), ln.get("diff_amount"), ln.get("amount"),
                     t(lang, f"status.{ln.get('status')}"), render_all(lang, ln.get("notes"))])
        keys.append(ln.get("status"))
    _table(ws, headers, data, money_cols=(8, 9), money4_cols=(5, 6, 7), status_col=10, status_keys=keys,
           start_row=start, currencies=[cur] * len(data))
    return _save(wb)


def ecarts_report(docs: list[dict], app_name: str, supplier_name: str | None, lang: str) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = t(lang, "xl.sheet_diffs")[:31]
    totals: dict[str, float] = {}
    for d in docs:
        for ln in d["lines"]:
            if ln["status"] == "ecart" and (ln["diff_amount"] or 0) > 0:
                totals[d["currency"]] = totals.get(d["currency"], 0.0) + ln["diff_amount"]
    total_txt = " + ".join(_fmt_money(v, c) for c, v in totals.items()) or _fmt_money(0, "EUR")
    start = _title(ws, [t(lang, "xl.diffs_title", supplier=supplier_name or t(lang, "common.all_suppliers")),
                        t(lang, "xl.diffs_total", total=total_txt), t(lang, "xl.generated", app=app_name)])
    headers = [t(lang, k) for k in ("col.supplier", "col.document", "col.date", "col.chantier", "col.code",
                                     "col.designation", "col.qty", "col.unit", "col.paid", "col.agreed",
                                     "col.diff_unit", "col.error", "col.status")]
    data, keys, curs = [], [], []
    for d in docs:
        for ln in d["lines"]:
            if ln["status"] not in ("ecart", "a_verifier"):
                continue
            data.append([d.get("supplier_name"), d.get("number"), d.get("doc_date"), d.get("chantier"), ln.get("reference"),
                         ln.get("designation"), ln.get("quantity"), ln.get("unit"), _paid(ln), ln.get("expected_price"),
                         ln.get("diff_unit"), ln.get("diff_amount"), t(lang, f"status.{ln['status']}")])
            keys.append(ln["status"])
            curs.append(d["currency"])
    _table(ws, headers, data, money_cols=(12,), money4_cols=(9, 10, 11), status_col=13, status_keys=keys,
           start_row=start, currencies=curs)
    return _save(wb)


def missing_report(groups: list[dict], app_name: str, lang: str) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = t(lang, "xl.sheet_missing")[:31]
    start = _title(ws, [t(lang, "xl.missing_title"), t(lang, "xl.missing_help", col=t(lang, "col.agreed")), t(lang, "xl.generated", app=app_name)])
    headers = [t(lang, k) for k in ("col.supplier", "col.code", "col.designation", "col.unit", "col.last_price",
                                     "col.min_price", "col.max_price", "col.occurrences", "col.total_qty",
                                     "col.total_amount", "col.agreed")]
    data = [[g["supplier_name"], g["reference"], g["designation"], g["unit"], g["dernier_prix_facture"], g["prix_min"],
             g["prix_max"], g["occurrences"], g["quantite_totale"], g["montant_total"], None] for g in groups]
    _table(ws, headers, data, money_cols=(10,), money4_cols=(5, 6, 7, 11), start_row=start,
           currencies=[g.get("devise") for g in groups])
    return _save(wb)


def chantier_report(recap: dict, app_name: str, lang: str) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = t(lang, "xl.sheet_summary")[:31]
    tot = " + ".join(_fmt_money(x["total_achats_ht"], x["devise"]) for x in recap["par_devise"]) or "0"
    claim = " + ".join(_fmt_money(x["a_reclamer"], x["devise"]) for x in recap["par_devise"]) or "0"
    start = _title(ws, [t(lang, "xl.chantier_title", chantier=recap["chantier"] if recap.get("chantier_norm")
                                          else t(lang, "chantier.none")), t(lang, "xl.chantier_total", total=tot),
                        t(lang, "xl.chantier_claim", total=claim), t(lang, "xl.generated", app=app_name)])
    _table(ws, [t(lang, k) for k in ("col.supplier", "col.documents", "col.amount", "col.to_claim")],
           [[b["fournisseur"], b["documents"], b["montant_ht"], b["a_reclamer"]] for b in recap["fournisseurs"]],
           money_cols=(3, 4), start_row=start, currencies=[b["devise"] for b in recap["fournisseurs"]])
    ws2 = wb.create_sheet(t(lang, "xl.sheet_materials")[:31])
    _table(ws2, [t(lang, k) for k in ("col.supplier", "col.code", "col.designation", "col.unit", "col.qty", "col.amount")],
           [[a["fournisseur"], a["reference"], a["designation"], a["unite"], a["quantite"], a["montant_ht"]]
            for a in recap["articles"]], money_cols=(6,), currencies=[a["devise"] for a in recap["articles"]])
    ws3 = wb.create_sheet(t(lang, "xl.sheet_documents")[:31])
    _table(ws3, [t(lang, k) for k in ("col.type", "col.number", "col.date", "col.supplier", "col.amount",
                                      "col.to_claim", "col.state")],
           [[t(lang, f"doctype.{d['doc_type']}"), d["number"], d["doc_date"], d.get("supplier_name"),
             d["summary"]["total_lines"], d["summary"]["a_reclamer"], t(lang, f"etat.{d['summary']['etat']}")]
            for d in recap["documents"]], money_cols=(5, 6), currencies=[d["currency"] for d in recap["documents"]])
    return _save(wb)


def price_list_export(items: list[dict], supplier_name: str, lang: str, currency: str | None = None) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = t(lang, "xl.sheet_prices")[:31]
    _table(ws, [t(lang, k) for k in ("col.code", "col.designation", "col.unit", "col.net_price", "col.valid_from",
                                     "col.to_confirm", "col.source")],
           [[i["reference"], i["designation"], i["unit"], i["price"], i["valid_from"],
             t(lang, "common.yes") if i["to_confirm"] else "", i["source"]] for i in items],
           money4_cols=(4,), currencies=[currency] * len(items))
    return _save(wb)


def compare_report(cmp: dict, app_name: str, lang: str) -> bytes:
    """Devis côte à côte : un article par ligne, prix unitaire de chaque devis, le meilleur en vert."""
    wb = Workbook()
    ws = wb.active
    ws.title = t(lang, "xl.sheet_compare")[:31]
    docs = cmp["documents"]
    cur = cmp.get("currency")
    names = [f"{d.get('supplier_name') or t(lang, 'common.unknown_supplier')} — {d.get('number') or ''}".strip(" —")
             for d in docs]
    lines = [t(lang, "xl.compare_title"), t(lang, "xl.generated", app=app_name)]
    if cmp.get("basket_total") is not None:
        lines.insert(1, t(lang, "xl.compare_basket", total=_fmt_money(cmp["basket_total"], cur)))
    if cmp.get("currencies_differ"):
        lines.insert(1, t(lang, "cmp.currencies_differ"))
    start = _title(ws, lines)
    headers = [t(lang, "col.code"), t(lang, "col.designation"), t(lang, "col.qty")] + names + [t(lang, "cmp.best_price")]
    data, best_cells = [], []
    for g in cmp["groups"]:
        row_ = [g.get("reference"), g.get("designation"), g.get("quantity")]
        best_row = []
        for i, d in enumerate(docs):
            c = g["cells"].get(str(d["id"]))
            row_.append(c["price"] if c else None)
            if c and c.get("best"):
                best_row.append(4 + i)
        row_.append(g["best_price"] if g["comparable"] else None)
        data.append(row_)
        best_cells.append(best_row)
    price_cols = tuple(range(4, 4 + len(docs) + 1))
    _table(ws, headers, data, money4_cols=price_cols, start_row=start, currencies=[cur] * len(data))
    good = PatternFill("solid", fgColor=FILL["ok"])
    for ri, cols in enumerate(best_cells, start + 1):
        for ci in cols:
            ws.cell(row=ri, column=ci).fill = good
    # totaux : montant de chaque devis, aux mêmes quantités, articles absents
    r = start + len(data) + 2
    for key, field in (("cmp.total_quote", "total"), ("cmp.total_same_qty", "total_ref"), ("cmp.missing_items", "missing")):
        ws.cell(row=r, column=2, value=t(lang, key)).font = Font(bold=True)
        for i, d in enumerate(docs):
            c = ws.cell(row=r, column=4 + i, value=d[field])
            if field != "missing":
                c.number_format = _fmt(d.get("currency"))
        r += 1
    return _save(wb)
