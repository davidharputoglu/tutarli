# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Courrier de réclamation : lettre au fournisseur qui liste les lignes facturées au-dessus du prix convenu et
demande l'avoir correspondant. Une lettre par fournisseur, pour une ou plusieurs de ses factures.

La lettre existe en trois formes, dans la langue choisie : texte (mail, à copier), page à imprimer ou à
enregistrer en PDF depuis le navigateur (toutes les écritures s'affichent, l'arabe de droite à gauche), et mail
HTML envoyé par l'application avec, en pièce jointe, le rapport de contrôle Excel de chaque facture.
"""

from __future__ import annotations

from datetime import date as _date
from html import escape

from . import config, engine, fmt, mailer
from .db import row
from .i18n import MsgError, t

RTL = {"ar", "ug"}


def collect(con, doc_ids: list[int]) -> dict:
    """Factures et lignes à réclamer. Toutes les factures doivent venir du même fournisseur."""
    docs = []
    for did in doc_ids:
        d = engine.document_with_lines(con, did)
        if not d:
            raise MsgError("err.doc_not_found")
        if d["doc_type"] != "facture":
            raise MsgError("err.claim_invoices_only")
        docs.append(d)
    sids = {d.get("supplier_id") for d in docs}
    if len(sids) != 1 or None in sids:
        raise MsgError("err.claim_one_supplier")
    supplier = row(con.execute("SELECT * FROM suppliers WHERE id = ?", (next(iter(sids)),)))
    out_docs, totals = [], {}
    for d in docs:
        lines = [ln for ln in d["lines"] if ln.get("status") == "ecart" and (ln.get("diff_amount") or 0) > 0]
        if not lines:
            continue
        amount = round(sum(ln["diff_amount"] for ln in lines), 2)
        totals[d["currency"]] = round(totals.get(d["currency"], 0.0) + amount, 2)
        out_docs.append({
            "id": d["id"], "number": d.get("number"), "date": d.get("doc_date"), "chantier": d.get("chantier"),
            "currency": d["currency"], "amount": amount, "claim_status": d.get("claim_status"),
            "lines": [{"reference": ln.get("reference"), "designation": ln.get("designation") or ln.get("item_designation"),
                       "quantity": ln.get("quantity"), "unit": ln.get("unit"), "billed": _paid(ln),
                       "agreed": ln.get("expected_price"), "diff_unit": ln.get("diff_unit"),
                       "diff": ln.get("diff_amount")} for ln in lines],
        })
    if not out_docs:
        raise MsgError("err.claim_nothing")
    company = {k[len("company_"):]: v for k, v in mailer.settings(con).items() if k in mailer.COMPANY_KEYS}
    return {"supplier": {"id": supplier["id"], "name": supplier["name"], "email": supplier.get("email"),
                         "address": supplier.get("address")},
            "documents": out_docs, "totals": [{"currency": c, "amount": a} for c, a in totals.items()],
            "company": company}


def _paid(ln: dict) -> float | None:
    if ln.get("quantity") and ln.get("amount") is not None:
        return abs(ln["amount"] / ln["quantity"])
    return abs(ln["unit_price"]) if ln.get("unit_price") is not None else None


def _total_txt(data: dict, lang: str) -> str:
    return " + ".join(fmt.money(x["amount"], x["currency"], lang) for x in data["totals"])


def subject(data: dict, lang: str) -> str:
    docs = data["documents"]
    if len(docs) == 1:
        return t(lang, "letter.subject_one", number=docs[0]["number"] or "—")
    return t(lang, "letter.subject_many", n=len(docs))


def _intro(data: dict, lang: str) -> str:
    docs = data["documents"]
    if len(docs) == 1:
        return t(lang, "letter.intro_one", number=docs[0]["number"] or "—", date=fmt.date(docs[0]["date"], lang))
    return t(lang, "letter.intro_many")


def _doc_title(d: dict, lang: str) -> str:
    s = t(lang, "letter.invoice", number=d["number"] or "—", date=fmt.date(d["date"], lang))
    if d.get("chantier"):
        s += " — " + t(lang, "letter.chantier", chantier=d["chantier"])
    return s


def _place_date(data: dict, lang: str, today: str) -> str:
    city = (data["company"].get("city") or "").strip()
    return t(lang, "letter.place_date", city=city, date=fmt.date(today, lang)) if city else \
        t(lang, "letter.date", date=fmt.date(today, lang))


def _signature(data: dict) -> list[str]:
    c = data["company"]
    out = [x for x in (c.get("signatory"), c.get("name")) if x and x.strip()]
    contact = " — ".join(x for x in (c.get("phone"), c.get("email")) if x and x.strip())
    if contact:
        out.append(contact)
    return out


def text(data: dict, lang: str, with_attachments: bool = False) -> str:
    """Corps du mail en texte simple (aussi pour « Copier »)."""
    out = [t(lang, "letter.greeting"), "", _intro(data, lang), ""]
    for d in data["documents"]:
        cur = d["currency"]
        out.append(_doc_title(d, lang))
        for ln in d["lines"]:
            label = (f"[{ln['reference']}] " if ln.get("reference") else "") + (ln.get("designation") or "")
            out.append("- " + t(lang, "letter.line", designation=label.strip(), qty=fmt.num(ln["quantity"], lang),
                                unit=ln.get("unit") or "", billed=fmt.money(ln["billed"], cur, lang, 4),
                                agreed=fmt.money(ln["agreed"], cur, lang, 4), diff=fmt.money(ln["diff"], cur, lang)))
        if len(data["documents"]) > 1:
            out.append(t(lang, "letter.subtotal", amount=fmt.money(d["amount"], cur, lang)))
        out.append("")
    out += [t(lang, "letter.total", amount=_total_txt(data, lang)), "", t(lang, "letter.request")]
    if with_attachments:
        out.append(t(lang, "letter.attachment"))
    out += [t(lang, "letter.contact"), "", t(lang, "letter.closing"), ""]
    out += _signature(data)
    return "\n".join(out).strip() + "\n"


def _table_html(d: dict, lang: str) -> str:
    cur = d["currency"]
    head = "".join(f"<th{' class=n' if i >= 2 else ''}>{escape(h)}</th>" for i, h in enumerate([
        t(lang, "col.code"), t(lang, "col.designation"), t(lang, "col.qty"), t(lang, "letter.col_billed"),
        t(lang, "letter.col_agreed"), t(lang, "letter.col_diff")]))
    body = []
    for ln in d["lines"]:
        qty = fmt.num(ln["quantity"], lang) + (f" {escape(ln['unit'])}" if ln.get("unit") else "")
        body.append(
            f"<tr><td><bdi>{escape(ln.get('reference') or '')}</bdi></td><td><bdi>{escape(ln.get('designation') or '')}</bdi></td>"
            f"<td class=n><bdi>{qty}</bdi></td><td class=n>{fmt.money(ln['billed'], cur, lang, 4)}</td>"
            f"<td class=n>{fmt.money(ln['agreed'], cur, lang, 4)}</td><td class=n><b>{fmt.money(ln['diff'], cur, lang)}</b></td></tr>")
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def _body_html(data: dict, lang: str, with_attachments: bool) -> str:
    parts = [f"<p>{escape(t(lang, 'letter.greeting'))}</p>", f"<p>{escape(_intro(data, lang))}</p>"]
    for d in data["documents"]:
        parts.append(f"<h3>{escape(_doc_title(d, lang))}</h3>")
        parts.append(_table_html(d, lang))
        if len(data["documents"]) > 1:
            parts.append(f"<p class=sub>{escape(t(lang, 'letter.subtotal', amount=fmt.money(d['amount'], d['currency'], lang)))}</p>")
    parts.append(f"<p class=total>{escape(t(lang, 'letter.total', amount=_total_txt(data, lang)))}</p>")
    parts.append(f"<p>{escape(t(lang, 'letter.request'))}"
                 + (f" {escape(t(lang, 'letter.attachment'))}" if with_attachments else "") + "</p>")
    parts.append(f"<p>{escape(t(lang, 'letter.contact'))}</p>")
    parts.append(f"<p>{escape(t(lang, 'letter.closing'))}</p>")
    sig = _signature(data)
    if sig:
        parts.append("<p class=sig>" + "<br>".join(f"<bdi>{escape(x)}</bdi>" for x in sig) + "</p>")
    return "\n".join(parts)


def email_html(data: dict, lang: str, with_attachments: bool = False) -> str:
    d = "rtl" if lang in RTL else "ltr"
    return f"""<!doctype html><html lang="{lang}" dir="{d}"><head><meta charset="utf-8"><style>
body{{font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#1c2a30;line-height:1.45}}
table{{border-collapse:collapse;margin:.4em 0 .8em}}th,td{{border:1px solid #c9d5d8;padding:4px 8px;text-align:start}}
th{{background:#eef4f5}}.n{{text-align:end;white-space:nowrap}}h3{{font-size:14px;margin:1.2em 0 .2em}}
.total{{font-weight:bold;font-size:15px}}</style></head><body>{_body_html(data, lang, with_attachments)}</body></html>"""


def letter_html(data: dict, lang: str, today: str | None = None) -> str:
    """Lettre complète à imprimer (ou à enregistrer en PDF depuis le navigateur), format A4."""
    today = today or _date.today().isoformat()
    c, s = data["company"], data["supplier"]
    d = "rtl" if lang in RTL else "ltr"
    sender_lines = [x for x in (c.get("name"),) if x] + [x for x in (c.get("address") or "").splitlines() if x.strip()]
    contact = [x for x in (t(lang, "letter.phone", phone=c["phone"]) if c.get("phone") else "", c.get("email")) if x]
    recipient = [s["name"]] + [x for x in (s.get("address") or "").splitlines() if x.strip()]
    missing_company = "" if c.get("name") else f"<p class=hint>{escape(t(lang, 'letter.no_company'))}</p>"
    app_name = escape(config.edition()["name"])
    return f"""<!doctype html>
<html lang="{lang}" dir="{d}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(subject(data, lang))}</title>
<style>
@page{{size:A4;margin:18mm 18mm 20mm}}
:root{{color-scheme:light}}
body{{margin:0;background:#e9eef0;font-family:"Segoe UI",Roboto,"Noto Sans",Arial,sans-serif;color:#1c2a30;font-size:11pt;line-height:1.45}}
.bar{{display:flex;gap:.6rem;align-items:center;justify-content:center;padding:.7rem;background:#1c2a30;color:#fff;font-size:10.5pt}}
.bar button{{font:inherit;padding:.4rem .9rem;border-radius:6px;border:0;background:#fff;color:#1c2a30;font-weight:600;cursor:pointer}}
.page{{max-width:210mm;min-height:297mm;margin:1rem auto;background:#fff;padding:18mm;box-sizing:border-box;box-shadow:0 2px 14px rgba(0,0,0,.15)}}
.head{{display:flex;justify-content:space-between;gap:2rem;margin-bottom:12mm}}
.from b{{font-size:12pt}}.to{{margin-top:14mm;min-width:70mm}}
.date{{text-align:end;margin-bottom:8mm}}
.obj{{font-weight:700;margin-bottom:6mm}}
table{{width:100%;border-collapse:collapse;margin:2mm 0 4mm;font-size:9.5pt}}
th,td{{border-bottom:1px solid #c9d5d8;padding:1.6mm 2mm;text-align:start;vertical-align:top}}
th{{border-bottom:1.5px solid #1c2a30;font-weight:600}}.n{{text-align:end;white-space:nowrap}}
h3{{font-size:10.5pt;margin:5mm 0 0}}.sub{{text-align:end;margin:0}}.total{{font-weight:700;font-size:12pt;margin-top:5mm}}
.sig{{margin-top:12mm}}.hint{{background:#fdf0cc;padding:2mm 3mm;border-radius:4px;font-size:9.5pt}}
@media print{{body{{background:#fff}}.bar,.hint{{display:none}}.page{{margin:0;padding:0;box-shadow:none;min-height:0;max-width:none}}}}
</style></head><body>
<div class="bar"><span>{app_name}</span><button onclick="window.print()">{escape(t(lang, "letter.print"))}</button></div>
<div class="page">
{missing_company}
<div class="head">
  <div class="from">{"<br>".join(("<b><bdi>" + escape(x) + "</bdi></b>") if i == 0 and c.get("name") else "<bdi>" + escape(x) + "</bdi>" for i, x in enumerate(sender_lines + contact))}</div>
  <div class="to">{"<br>".join(("<b><bdi>" + escape(x) + "</bdi></b>") if i == 0 else "<bdi>" + escape(x) + "</bdi>" for i, x in enumerate(recipient))}</div>
</div>
<div class="date">{escape(_place_date(data, lang, today))}</div>
<div class="obj">{escape(t(lang, "letter.subject_label"))} {escape(subject(data, lang))}</div>
{_body_html(data, lang, with_attachments=False)}
</div></body></html>"""
