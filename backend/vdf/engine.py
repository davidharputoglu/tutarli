# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Moteur de vérification : rapproche chaque ligne de facture d'un article de la liste de prix
du fournisseur, calcule les écarts et le montant de l'erreur, repère les articles sans prix."""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from difflib import SequenceMatcher

from .db import get_settings, now, row, rows
from .i18n import msg, parse_notes
from .normalize import (match_form, norm_ref, norm_text, norm_unit, round2, round4, same_numbers, spec_numbers,
                        word_key)

# Une désignation n'est certaine que si elle est identique (mêmes mots, synonymes du métier compris, dans n'importe
# quel ordre). Une simple ressemblance ne donne jamais « écart » ni « conforme » : la ligne est « à vérifier ».
SURE_RATIO = 1.0
MATCH_VERSION = "4"  # à augmenter quand les règles de rapprochement changent : tout est vérifié à nouveau


# ====================================================================== index de prix

class PriceIndex:
    """Liste de prix d'un fournisseur, telle qu'applicable à une date donnée."""

    def __init__(self, items: list[dict], on_date: str | None, learned: list[tuple[str, str]] = ()):
        self.items = {it["id"]: it for it in items}
        by_ref: dict[str, list[dict]] = defaultdict(list)
        by_desig: dict[str, list[dict]] = defaultdict(list)
        for it in items:
            if it["ref_norm"]:
                by_ref[it["ref_norm"]].append(it)
            elif it["desig_norm"]:
                by_desig[it["desig_norm"]].append(it)
        self.by_ref = {k: _effective(v, on_date) for k, v in by_ref.items()}
        self.by_ref = {k: v for k, v in self.by_ref.items() if v}
        current = list(self.by_ref.values())
        for v in by_desig.values():
            e = _effective(v, on_date)
            if e:
                current.append(e)
        self.current = current
        self.mforms = [match_form(it["desig_norm"] or "") for it in current]
        self.specs = [spec_numbers(it.get("designation") or it["desig_norm"]) for it in current]
        self.by_desig_exact = {}
        self.by_mform_exact = {}
        self.by_words = {}
        self.token_index: dict[str, set[int]] = defaultdict(set)
        for i, it in enumerate(current):
            if it["desig_norm"]:
                self.by_desig_exact.setdefault(it["desig_norm"], it)
                self.by_mform_exact.setdefault(self.mforms[i], it)
                self.by_words.setdefault(word_key(self.mforms[i]), it)
                for t in set(self.mforms[i].split(" ")):
                    if len(t) >= 2:
                        self.token_index[t].add(i)
        # rapprochements confirmés à la main sur des factures précédentes : désignation -> article
        self.learned: dict[str, dict] = {}
        for desig, key in learned:
            kind, _, val = key.partition(":")
            it = self.by_ref.get(val) if kind == "R" else self.by_desig_exact.get(val)
            if it:
                self.learned[desig] = it

    def by_reference(self, ref: str | None) -> dict | None:
        r = norm_ref(ref)
        return self.by_ref.get(r) if r else None

    def by_learning(self, designation: str | None) -> dict | None:
        return self.learned.get(norm_text(designation)) if designation else None

    def by_designation(self, designation: str | None, threshold: float) -> tuple[dict | None, float, dict | None]:
        """(article, ressemblance, article proche écarté). Ressemblance 1.0 : désignation identique. Un article
        dont les valeurs chiffrées diffèrent (dimensions, poids, diamètre…) n'est jamais retenu : il est rendu
        comme « article proche écarté », pour l'indiquer sans le confondre."""
        d = norm_text(designation)
        if not d:
            return None, 0.0, None
        exact = self.by_desig_exact.get(d)
        if exact:
            return exact, 1.0, None
        d = match_form(d)
        spec = spec_numbers(designation)
        exact = self.by_mform_exact.get(d) or self.by_words.get(word_key(d))
        # même texte, mais jamais des chiffres différents (« 2*5 L » : deux bidons de 5 L, pas un de 2,5 L)
        if exact and same_numbers(spec, spec_numbers(exact.get("designation") or exact["desig_norm"])):
            return exact, 1.0, None
        toks = [t for t in set(d.split(" ")) if len(t) >= 2]
        score: dict[int, int] = defaultdict(int)
        for t in toks:
            idx = self.token_index.get(t)
            if idx and len(idx) < 2000:
                for i in idx:
                    score[i] += 1
        if not score:
            return None, 0.0, None
        cands = sorted(score.items(), key=lambda kv: -kv[1])[:40]
        d_sorted = " ".join(sorted(d.split(" ")))
        best, best_r, near, near_r = None, 0.0, None, 0.0
        for i, _ in cands:
            it, mf = self.current[i], self.mforms[i]
            sm = SequenceMatcher(None, d, mf)
            if sm.real_quick_ratio() < threshold - 0.1:
                continue
            r = max(sm.ratio(), SequenceMatcher(None, d_sorted, " ".join(sorted(mf.split(" ")))).ratio())
            if not same_numbers(spec, self.specs[i]):
                if r > near_r:
                    near, near_r = it, r
                continue
            if r > best_r:
                best, best_r = it, r
        near = near if near_r >= threshold else None
        if best_r >= threshold:
            return best, best_r, near
        return None, best_r, near


def _effective(versions: list[dict], on_date: str | None) -> dict | None:
    """Parmi plusieurs prix d'un même article, celui en vigueur à la date du document."""
    ordered = sorted(versions, key=lambda it: (it["valid_from"] or "", it["id"]))
    if not on_date:
        return ordered[-1]
    applicable = [it for it in ordered if not it["valid_from"] or it["valid_from"] <= on_date]
    return applicable[-1] if applicable else ordered[0]


def load_index(con: sqlite3.Connection, supplier_id: int | None, on_date: str | None) -> PriceIndex:
    if not supplier_id:
        return PriceIndex([], on_date)
    items = rows(con.execute("SELECT * FROM price_items WHERE supplier_id = ?", (supplier_id,)))
    learned = [tuple(r) for r in con.execute(
        "SELECT desig_norm, item_key FROM match_memory WHERE supplier_id = ?", (supplier_id,))]
    return PriceIndex(items, on_date, learned)


def item_key(item: dict) -> str:
    """Clé stable d'un article de la liste de prix (le même article garde sa clé d'une version de prix à l'autre)."""
    return f"R:{item['ref_norm']}" if item.get("ref_norm") else f"D:{item.get('desig_norm') or ''}"


def remember_match(con: sqlite3.Connection, supplier_id: int | None, designation: str | None,
                   item_id: int | None) -> None:
    """Rapprochement confirmé (ou retiré) à la main : retenu pour les factures suivantes du même fournisseur."""
    d = norm_text(designation)
    if not supplier_id or not d:
        return
    if item_id is None:
        con.execute("DELETE FROM match_memory WHERE supplier_id = ? AND desig_norm = ?", (supplier_id, d))
        return
    it = row(con.execute("SELECT * FROM price_items WHERE id = ? AND supplier_id = ?", (item_id, supplier_id)))
    if it:
        con.execute("""INSERT OR REPLACE INTO match_memory(supplier_id, desig_norm, item_key, created_at)
                       VALUES (?, ?, ?, datetime('now', 'localtime'))""", (supplier_id, d, item_key(it)))


# ====================================================================== vérification

def _tolerance(settings: dict, expected: float) -> float:
    abs_tol = float(settings.get("tolerance_abs") or 0)
    pct_tol = float(settings.get("tolerance_pct") or 0)
    return max(abs_tol, abs(expected) * pct_tol / 100.0) + 1e-9


def check_line(line: dict, index: PriceIndex, settings: dict, doc_type: str) -> dict:
    """Calcule le statut d'une ligne. Renvoie les champs de résultat à enregistrer."""
    res = dict(match_item_id=None, match_type=None, expected_price=None, expected_unit=None,
               status=None, diff_unit=None, diff_amount=None, note=None)
    notes: list[dict] = []

    if line.get("ignored"):
        res["status"] = "ignore"
        return res

    qty, pu, amount = line.get("quantity"), line.get("unit_price"), line.get("amount")
    sign = -1.0 if doc_type == "avoir" else 1.0
    if doc_type == "avoir":
        qty = abs(qty) if qty is not None else None
        pu = abs(pu) if pu is not None else None
        amount = abs(amount) if amount is not None else None

    # prix réellement payé par unité
    paid = None
    if qty and amount is not None and abs(qty) > 1e-9:
        paid = amount / qty
    elif pu is not None:
        paid = pu
    if pu is not None and qty and amount is not None:
        calc = pu * qty
        if abs(calc - amount) > max(0.02, abs(amount) * 0.005):
            notes.append(msg("note.calc", q=f"{qty:g}", pu=f"{pu:.4g}", calc=f"{calc:.2f}", amount=f"{amount:.2f}"))

    # rapprochement
    threshold = float(settings.get("fuzzy_threshold") or 0.86)
    item, how, ratio = None, None, 1.0
    if line.get("forced_item_id"):
        item = index.items.get(line["forced_item_id"])
        how = "manuel" if item else None
    if not item:
        item = index.by_reference(line.get("reference"))
        how = "reference" if item else None
    near = None
    if not item:
        item = index.by_learning(line.get("designation"))
        how = "appris" if item else None
        if item:
            notes.append(msg("note.learned", des=item["designation"]))
    if not item:
        item, ratio, near = index.by_designation(line.get("designation"), threshold)
        how = "designation" if item else None
        if item and line.get("reference") and item.get("ref_norm") and norm_ref(line["reference"]) != item["ref_norm"]:
            notes.append(msg("note.ref_diff", inv=line["reference"], ref=item["reference"]))
            ratio = min(ratio, SURE_RATIO - 0.01)

    if not item:
        if near:  # même famille d'article, mais autres dimensions ou valeurs : pas le même article
            notes.append(msg("note.other_numbers", des=near["designation"]))
        conf = line.get("ocr_conf")
        if conf is not None and conf < float(settings.get("ocr_min_conf") or 75):
            notes.append(msg("note.ocr_line", conf=round(conf)))
        res["status"] = "manquant"
        res["note"] = _dump(notes)
        return res

    res.update(match_item_id=item["id"], match_type=how, expected_price=item["price"], expected_unit=item["unit"])
    if paid is None:
        res["status"] = "a_verifier"
        notes.append(msg("note.price_unreadable"))
        res["note"] = _dump(notes)
        return res

    expected = float(item["price"])
    diff = paid - expected
    res["diff_unit"] = round4(diff)
    res["diff_amount"] = round2(diff * (qty if qty is not None else 1.0) * sign)
    status = "ok" if abs(diff) <= _tolerance(settings, expected) else "ecart"
    if status == "ok":
        res["diff_unit"], res["diff_amount"] = 0.0, 0.0

    lu, iu = norm_unit(line.get("unit")), norm_unit(item.get("unit"))
    if lu and iu and lu != iu:
        notes.append(msg("note.unit_diff", inv=line.get("unit"), ref=item.get("unit")))
        status = "a_verifier"
    if how == "designation" and ratio < SURE_RATIO:
        # simple ressemblance : ni « trop cher » ni « conforme » tant que personne ne l'a confirmée
        notes.append(msg("note.fuzzy", pct=min(99, round(ratio * 100)), des=item["designation"]))
        status = "a_verifier"
    if notes and status == "ok" and any(n["k"] == "note.calc" for n in notes):
        status = "a_verifier"
    if item.get("to_confirm"):
        notes.append(msg("note.ref_to_confirm"))
    conf = line.get("ocr_conf")
    if conf is not None and conf < float(settings.get("ocr_min_conf") or 75) and status != "ok":
        notes.append(msg("note.ocr_digits", conf=round(conf)))
        if status == "ecart":
            status = "a_verifier"

    res["status"] = status
    res["note"] = _dump(notes)
    return res


def _dump(notes: list) -> str | None:
    return json.dumps(notes, ensure_ascii=False) if notes else None


def verify_document(con: sqlite3.Connection, doc_id: int, settings: dict | None = None) -> None:
    doc = row(con.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)))
    if not doc:
        return
    settings = settings or get_settings(con)
    index = load_index(con, doc["supplier_id"], doc["doc_date"])
    for ln in rows(con.execute("SELECT * FROM doc_lines WHERE document_id = ?", (doc_id,))):
        r = check_line(ln, index, settings, doc["doc_type"])
        con.execute(
            """UPDATE doc_lines SET match_item_id=:match_item_id, match_type=:match_type,
               expected_price=:expected_price, expected_unit=:expected_unit, status=:status,
               diff_unit=:diff_unit, diff_amount=:diff_amount, note=:note WHERE id=:id""",
            {**r, "id": ln["id"]},
        )
    con.execute("UPDATE documents SET updated_at = ? WHERE id = ?", (now(), doc_id))


def verify_supplier_documents(con: sqlite3.Connection, supplier_id: int) -> int:
    settings = get_settings(con)
    ids = [r[0] for r in con.execute("SELECT id FROM documents WHERE supplier_id = ?", (supplier_id,))]
    for i in ids:
        verify_document(con, i, settings)
    return len(ids)


def verify_all(con: sqlite3.Connection) -> int:
    settings = get_settings(con)
    ids = [r[0] for r in con.execute("SELECT id FROM documents")]
    for i in ids:
        verify_document(con, i, settings)
    return len(ids)


# ====================================================================== synthèses

def summarize(doc: dict, lines: list[dict]) -> dict:
    s = dict(n_lines=len(lines), ok=0, ecart=0, manquant=0, a_verifier=0, ignore=0,
             total_lines=0.0, a_reclamer=0.0, en_votre_faveur=0.0, a_verifier_montant=0.0, sans_prix_montant=0.0)
    for ln in lines:
        st = ln.get("status") or "manquant"
        s[st] = s.get(st, 0) + 1
        if st == "ignore":
            continue
        amt = abs(ln["amount"]) if doc.get("doc_type") == "avoir" and ln.get("amount") is not None else (ln.get("amount") or 0.0)
        s["total_lines"] += amt
        d = ln.get("diff_amount") or 0.0
        if st == "ecart":
            if d > 0:
                s["a_reclamer"] += d
            else:
                s["en_votre_faveur"] += -d
        elif st == "a_verifier":
            s["a_verifier_montant"] += d
        elif st == "manquant":
            s["sans_prix_montant"] += amt
    for k in ("total_lines", "a_reclamer", "en_votre_faveur", "a_verifier_montant", "sans_prix_montant"):
        s[k] = round2(s[k])
    total_doc = doc.get("total_ht_doc")
    s["total_doc"] = total_doc
    s["total_coherent"] = None if total_doc is None else abs(abs(total_doc) - s["total_lines"]) <= max(0.05, abs(total_doc) * 0.002)
    if s["n_lines"] == 0:
        s["etat"] = "vide"
    elif s["ecart"]:
        s["etat"] = "ecarts"
    elif s["a_verifier"]:
        s["etat"] = "a_verifier"
    elif s["manquant"]:
        s["etat"] = "prix_manquants"
    else:
        s["etat"] = "conforme"
    return s


def document_with_lines(con: sqlite3.Connection, doc_id: int) -> dict | None:
    doc = row(con.execute(
        """SELECT d.*, s.name AS supplier_name, s.currency AS supplier_currency FROM documents d
           LEFT JOIN suppliers s ON s.id = d.supplier_id WHERE d.id = ?""", (doc_id,)))
    if not doc:
        return None
    doc["currency"] = doc.get("currency") or doc.get("supplier_currency") or get_settings(con).get("currency") or "EUR"
    lines = rows(con.execute(
        """SELECT l.*, p.reference AS item_reference, p.designation AS item_designation, p.to_confirm AS item_to_confirm
           FROM doc_lines l LEFT JOIN price_items p ON p.id = l.match_item_id
           WHERE l.document_id = ? ORDER BY l.line_no""", (doc_id,)))
    doc["warnings"] = json.loads(doc["warnings"] or "[]")
    doc["pages"] = 1 + len(json.loads(doc.get("extra_files") or "[]"))
    doc["page_names"] = [doc.get("file_name")] + [f.get("name") for f in json.loads(doc.get("extra_files") or "[]")]
    doc.pop("extra_files", None)
    for ln in lines:
        ln["notes"] = parse_notes(ln.get("note"))
    doc["lines"] = lines
    doc["summary"] = summarize(doc, lines)
    return doc


def _scoped(where: str, params: tuple, scope: tuple | None) -> tuple[str, tuple]:
    """Ajoute la portée du compte (chantiers, fournisseurs, confidentialité ; voir auth.doc_scope)."""
    if not scope or scope[0] == "1=1":
        return where, tuple(params)
    sql, sp = scope
    where = f"{where} AND ({sql})" if where.strip() else f"WHERE {sql}"
    return where, (*params, *sp)


def list_documents(con: sqlite3.Connection, where: str = "", params: tuple = (), scope: tuple | None = None) -> list[dict]:
    where, params = _scoped(where, params, scope)
    docs = rows(con.execute(
        f"""SELECT d.*, s.name AS supplier_name, s.currency AS supplier_currency FROM documents d
            LEFT JOIN suppliers s ON s.id = d.supplier_id {where}
            ORDER BY COALESCE(d.doc_date, d.created_at) DESC, d.id DESC""", params))
    if not docs:
        return []
    ids = [d["id"] for d in docs]
    by_doc: dict[int, list[dict]] = defaultdict(list)
    for chunk in range(0, len(ids), 500):
        part = ids[chunk:chunk + 500]
        q = ",".join("?" * len(part))
        for ln in rows(con.execute(
                f"SELECT document_id, status, amount, diff_amount FROM doc_lines WHERE document_id IN ({q})", part)):
            by_doc[ln["document_id"]].append(ln)
    default_cur = get_settings(con).get("currency") or "EUR"
    for d in docs:
        d["warnings"] = json.loads(d["warnings"] or "[]")
        d["currency"] = d.get("currency") or d.get("supplier_currency") or default_cur
        d["summary"] = summarize(d, by_doc.get(d["id"], []))
    return docs


def _per_currency(items: list[dict], fields: tuple[str, ...]) -> list[dict]:
    """Additionne des montants par devise : on n'additionne jamais des euros et des livres turques."""
    acc: dict[str, dict] = {}
    for it in items:
        a = acc.setdefault(it["devise"], {"devise": it["devise"], **{f: 0.0 for f in fields}, "n": 0})
        a["n"] += 1
        for f in fields:
            a[f] += it.get(f) or 0.0
    out = sorted(acc.values(), key=lambda a: -a["n"])
    for a in out:
        for f in fields:
            a[f] = round2(a[f])
    return out


def chantier_recap(con: sqlite3.Connection, chantier_norm: str | None, scope: tuple | None = None) -> dict:
    """Récapitulatif des achats de matériaux d'un chantier (factures − avoirs ; devis à part)."""
    if chantier_norm:
        where, params = "WHERE d.chantier_norm = ?", (chantier_norm,)
    else:
        where, params = "WHERE COALESCE(d.chantier_norm, '') = ''", ()
    docs = list_documents(con, where, params, scope)
    achats = [d for d in docs if d["doc_type"] in ("facture", "avoir")]
    devis = [d for d in docs if d["doc_type"] == "devis"]
    by_supplier: dict[tuple, dict] = {}
    articles: dict[tuple, dict] = {}
    flows = []
    for d in achats:
        sign = -1.0 if d["doc_type"] == "avoir" else 1.0
        cur = d["currency"]
        amt = d["summary"]["total_lines"] * sign
        flows.append({"devise": cur, "total_achats_ht": amt, "a_reclamer": d["summary"]["a_reclamer"],
                      "en_votre_faveur": d["summary"]["en_votre_faveur"]})
        sup = d.get("supplier_name") or "Fournisseur inconnu"
        bs = by_supplier.setdefault((sup, cur), {"fournisseur": sup, "devise": cur, "documents": 0, "montant_ht": 0.0,
                                                 "a_reclamer": 0.0})
        bs["documents"] += 1
        bs["montant_ht"] += amt
        bs["a_reclamer"] += d["summary"]["a_reclamer"]
        for ln in rows(con.execute("SELECT * FROM doc_lines WHERE document_id = ? AND ignored = 0", (d["id"],))):
            key = (sup, cur, norm_ref(ln["reference"]) or norm_text(ln["designation"]))
            a = articles.setdefault(key, {"fournisseur": sup, "devise": cur, "reference": ln["reference"],
                                          "designation": ln["designation"], "unite": ln["unit"], "quantite": 0.0,
                                          "montant_ht": 0.0})
            a["quantite"] += abs(ln["quantity"] or 0.0) * sign
            a["montant_ht"] += abs(ln["amount"] or 0.0) * sign
    for bs in by_supplier.values():
        bs["montant_ht"] = round2(bs["montant_ht"])
        bs["a_reclamer"] = round2(bs["a_reclamer"])
    arts = sorted(articles.values(), key=lambda a: (a["devise"], -a["montant_ht"]))
    for a in arts:
        a["quantite"] = round4(a["quantite"])
        a["montant_ht"] = round2(a["montant_ht"])
    totals = _per_currency(flows, ("total_achats_ht", "a_reclamer", "en_votre_faveur"))
    main = totals[0] if totals else {"devise": get_settings(con).get("currency") or "EUR", "total_achats_ht": 0.0,
                                     "a_reclamer": 0.0, "en_votre_faveur": 0.0}
    name = next((d["chantier"] for d in docs if d.get("chantier")), None)
    return {
        "chantier": name or "(sans chantier)",
        "chantier_norm": chantier_norm or "",
        "devise": main["devise"],
        "total_achats_ht": main["total_achats_ht"],
        "a_reclamer": main["a_reclamer"],
        "en_votre_faveur": main["en_votre_faveur"],
        "par_devise": totals,
        "fournisseurs": sorted(by_supplier.values(), key=lambda b: -b["montant_ht"]),
        "articles": arts,
        "documents": achats,
        "devis": devis,
    }


def chantiers_list(con: sqlite3.Connection, scope: tuple | None = None, docs: list[dict] | None = None) -> list[dict]:
    docs = list_documents(con, scope=scope) if docs is None else docs
    out: dict[str, dict] = {}
    flows: dict[str, list] = defaultdict(list)
    for d in docs:
        key = d.get("chantier_norm") or ""
        c = out.setdefault(key, {"chantier": d.get("chantier") or "(sans chantier)", "chantier_norm": key,
                                 "factures": 0, "devis": 0, "derniere_date": None})
        if d["doc_type"] == "devis":
            c["devis"] += 1
            continue
        sign = -1.0 if d["doc_type"] == "avoir" else 1.0
        c["factures"] += 1
        flows[key].append({"devise": d["currency"], "total_achats_ht": d["summary"]["total_lines"] * sign,
                           "a_reclamer": d["summary"]["a_reclamer"]})
        if d.get("doc_date") and (not c["derniere_date"] or d["doc_date"] > c["derniere_date"]):
            c["derniere_date"] = d["doc_date"]
    default_cur = get_settings(con).get("currency") or "EUR"
    for key, c in out.items():
        c["par_devise"] = _per_currency(flows.get(key, []), ("total_achats_ht", "a_reclamer"))
        main = c["par_devise"][0] if c["par_devise"] else {"devise": default_cur, "total_achats_ht": 0.0, "a_reclamer": 0.0}
        c["devise"], c["total_achats_ht"], c["a_reclamer"] = main["devise"], main["total_achats_ht"], main["a_reclamer"]
    return sorted(out.values(), key=lambda c: (c["chantier_norm"] == "", -c["total_achats_ht"]))


def missing_prices(con: sqlite3.Connection, supplier_id: int | None = None, scope: tuple | None = None) -> list[dict]:
    """Articles facturés sans prix dans la liste, regroupés par fournisseur et article."""
    params: tuple = ()
    extra = ""
    if supplier_id:
        extra, params = " AND d.supplier_id = ?", (supplier_id,)
    if scope and scope[0] != "1=1":
        extra += f" AND ({scope[0]})"
        params = (*params, *scope[1])
    lns = rows(con.execute(
        f"""SELECT l.*, d.supplier_id, s.name AS supplier_name, d.number, d.doc_date, d.chantier, d.doc_type,
                   COALESCE(d.currency, s.currency) AS currency
            FROM doc_lines l JOIN documents d ON d.id = l.document_id
            LEFT JOIN suppliers s ON s.id = d.supplier_id
            WHERE l.status = 'manquant'{extra}
            ORDER BY d.doc_date DESC""", params))
    groups: dict[tuple, dict] = {}
    default_cur = get_settings(con).get("currency") or "EUR"
    for ln in lns:
        key = (ln["supplier_id"], norm_ref(ln["reference"]) or norm_text(ln["designation"]))
        g = groups.get(key)
        price = None
        if ln["quantity"] and ln["amount"] is not None and abs(ln["quantity"]) > 1e-9:
            price = abs(ln["amount"] / ln["quantity"])
        elif ln["unit_price"] is not None:
            price = abs(ln["unit_price"])
        if not g:
            g = groups[key] = {
                "supplier_id": ln["supplier_id"], "supplier_name": ln["supplier_name"] or "Fournisseur inconnu",
                "devise": ln["currency"] or default_cur, "reference": ln["reference"], "designation": ln["designation"], "unit": ln["unit"],
                "dernier_prix_facture": round4(price), "prix_min": price, "prix_max": price,
                "occurrences": 0, "quantite_totale": 0.0, "montant_total": 0.0, "documents": [], "line_ids": [],
            }
        g["occurrences"] += 1
        g["quantite_totale"] += abs(ln["quantity"] or 0)
        g["montant_total"] += abs(ln["amount"] or 0)
        g["line_ids"].append(ln["id"])
        if price is not None:
            g["prix_min"] = price if g["prix_min"] is None else min(g["prix_min"], price)
            g["prix_max"] = price if g["prix_max"] is None else max(g["prix_max"], price)
        if ln["document_id"] not in [d["id"] for d in g["documents"]]:
            g["documents"].append({"id": ln["document_id"], "number": ln["number"], "date": ln["doc_date"], "chantier": ln["chantier"]})
    out = list(groups.values())
    for g in out:
        g["prix_min"], g["prix_max"] = round4(g["prix_min"]), round4(g["prix_max"])
        g["quantite_totale"], g["montant_total"] = round4(g["quantite_totale"]), round2(g["montant_total"])
    return sorted(out, key=lambda g: (g["supplier_name"], -g["montant_total"]))


def dashboard(con: sqlite3.Connection, scope: tuple | None = None, supplier_ids: list | None = None) -> dict:
    """supplier_ids : fournisseurs visibles (None = tous)."""
    docs = list_documents(con, scope=scope)
    achats = [d for d in docs if d["doc_type"] in ("facture", "avoir")]
    if supplier_ids is None:
        n_sup = con.execute("SELECT COUNT(*) FROM suppliers").fetchone()[0]
        n_items = con.execute("SELECT COUNT(*) FROM price_items").fetchone()[0]
    else:
        q = ",".join("?" * len(supplier_ids)) or "NULL"
        n_sup = con.execute(f"SELECT COUNT(*) FROM suppliers WHERE id IN ({q})", supplier_ids).fetchone()[0]
        n_items = con.execute(f"SELECT COUNT(*) FROM price_items WHERE supplier_id IN ({q})", supplier_ids).fetchone()[0]
    return {
        "documents": len(docs),
        "factures": sum(1 for d in docs if d["doc_type"] == "facture"),
        "avoirs": sum(1 for d in docs if d["doc_type"] == "avoir"),
        "devis": sum(1 for d in docs if d["doc_type"] == "devis"),
        "fournisseurs": n_sup,
        "articles_en_liste": n_items,
        "par_devise": _per_currency(
            [{"devise": d["currency"], "a_reclamer": d["summary"]["a_reclamer"],
              "en_votre_faveur": d["summary"]["en_votre_faveur"]} for d in achats], ("a_reclamer", "en_votre_faveur")),
        "a_reclamer": round2(sum(d["summary"]["a_reclamer"] for d in achats)),  # toutes devises : indicatif
        "en_votre_faveur": round2(sum(d["summary"]["en_votre_faveur"] for d in achats)),
        "lignes_sans_prix": sum(d["summary"]["manquant"] for d in docs),
        "lignes_a_verifier": sum(d["summary"]["a_verifier"] for d in docs),
        "documents_avec_ecarts": sum(1 for d in docs if d["summary"]["ecart"]),
        "derniers": docs[:8],
        "chantiers": chantiers_list(con, docs=docs)[:8],
    }
