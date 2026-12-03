# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Résumé périodique par mail.

Chaque compte qui le demande (et qui a une adresse mail) reçoit, chaque jour ou chaque semaine, ce qui s'est
passé dans son périmètre : documents reçus, factures avec des écarts et montant à réclamer, réclamations en
cours, prix manquants, factures non payées. Le contenu respecte ses droits : chantiers et fournisseurs
autorisés, documents confidentiels, et sans le droit de voir les montants, seulement des nombres.

Un résumé manqué (ordinateur éteint à l'heure prévue) part au démarrage suivant. Sans rien à signaler, rien
n'est envoyé.
"""

from __future__ import annotations

import logging
import os
import threading
from datetime import datetime, timedelta
from html import escape

from . import auth, config, db, engine, fmt, mailer
from .i18n import t

log = logging.getLogger("vdf.digest")
TICK = 60
FREQS = ("daily", "weekly")
_stop = threading.Event()
_thread: threading.Thread | None = None
_lock = threading.Lock()


# ---------------------------------------------------------------------------------------------- calendrier

def last_slot(now: datetime, freq: str, weekday: int, hour: int) -> datetime:
    """Dernière heure d'envoi prévue avant `now` (chaque jour à `hour`, ou chaque `weekday` ISO à `hour`)."""
    slot = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    if freq == "daily":
        return slot if slot <= now else slot - timedelta(days=1)
    slot -= timedelta(days=(now.isoweekday() - weekday) % 7)
    return slot if slot <= now else slot - timedelta(days=7)


def due(u: dict, now: datetime, s: dict) -> datetime | None:
    """Heure prévue du résumé à envoyer à ce compte maintenant, ou None."""
    if u.get("digest") not in FREQS or not u.get("email") or not auth.can_login(u):
        return None
    slot = last_slot(now, u["digest"], int(s["digest_weekday"] or 1), int(s["digest_hour"] or 7))
    last = u.get("digest_last")
    return slot if not last or last < slot.isoformat(timespec="seconds") else None


# ---------------------------------------------------------------------------------------------- contenu

def build(con, u: dict, since: str, until: str) -> dict:
    """Ce qui concerne ce compte entre `since` et `until` (dates ISO), dans ses droits."""
    money_ok = auth.has(u, "amounts.view")
    out = {"since": since, "until": until, "money": money_ok, "docs": None, "claims": None, "missing": None,
           "unpaid": None, "to_confirm": None}
    if auth.has(u, "docs.view"):
        scope = auth.doc_scope(u)
        new = engine.list_documents(con, "WHERE d.created_at >= ? AND d.created_at < ?", (since, until), scope)
        by_type = {k: [d for d in new if d["doc_type"] == k] for k in ("facture", "avoir", "devis")}
        over = [d for d in by_type["facture"] if d["summary"]["a_reclamer"] > 0]
        out["docs"] = {
            "facture": len(by_type["facture"]), "avoir": len(by_type["avoir"]), "devis": len(by_type["devis"]),
            "conformes": sum(1 for d in by_type["facture"] if d["summary"]["etat"] == "conforme"),
            "ecarts": len(over),
            "a_reclamer": _per_cur(over, lambda d: d["summary"]["a_reclamer"]),
            "top": [{"id": d["id"], "number": d.get("number"), "supplier": d.get("supplier_name"),
                     "chantier": d.get("chantier"), "currency": d["currency"], "amount": d["summary"]["a_reclamer"]}
                    for d in sorted(over, key=lambda d: -d["summary"]["a_reclamer"])[:5]],
        }
        claims = engine.list_documents(con, "WHERE d.claim_status IN ('a_reclamer', 'reclame')", (), scope)
        todo = [d for d in engine.list_documents(con, "WHERE d.doc_type = 'facture' AND COALESCE(d.claim_status, '') = ''",
                                                 (), scope) if d["summary"]["a_reclamer"] > 0]
        out["claims"] = {
            "to_send": len(todo) + sum(1 for d in claims if d["claim_status"] == "a_reclamer"),
            "to_send_amount": _per_cur(todo + [d for d in claims if d["claim_status"] == "a_reclamer"],
                                       lambda d: d["summary"]["a_reclamer"]),
            "waiting": sum(1 for d in claims if d["claim_status"] == "reclame"),
            "waiting_amount": _per_cur([d for d in claims if d["claim_status"] == "reclame"],
                                       lambda d: d["summary"]["a_reclamer"]),
        }
        missing = engine.missing_prices(con, None, scope)
        out["missing"] = len(missing)
        # factures non payées : seulement si l'entreprise suit les paiements dans l'application
        if auth.has(u, "claims.edit") and con.execute("SELECT 1 FROM documents WHERE paid = 1 LIMIT 1").fetchone():
            unpaid = engine.list_documents(con, "WHERE d.doc_type = 'facture' AND d.paid = 0", (), scope)
            out["unpaid"] = {"n": len(unpaid), "amount": _per_cur(unpaid, lambda d: d["summary"]["total_lines"])}
    if auth.has(u, "prices.edit"):
        sql, params = "SELECT COUNT(*) FROM price_items WHERE to_confirm = 1", []
        if u["suppliers"] is not None:
            sql += f" AND supplier_id IN ({','.join('?' * len(u['suppliers'])) or 'NULL'})"
            params = [int(x) for x in u["suppliers"]]
        out["to_confirm"] = con.execute(sql, params).fetchone()[0]
    return out


def _per_cur(docs: list[dict], f) -> list[dict]:
    tot: dict[str, float] = {}
    for d in docs:
        tot[d["currency"]] = round(tot.get(d["currency"], 0.0) + (f(d) or 0.0), 2)
    return [{"currency": c, "amount": a} for c, a in sorted(tot.items(), key=lambda kv: -kv[1])]


def worth_sending(c: dict) -> bool:
    d, cl = c.get("docs") or {}, c.get("claims") or {}
    return bool(d.get("facture") or d.get("avoir") or d.get("devis") or cl.get("to_send") or cl.get("waiting")
                or c.get("missing") or c.get("to_confirm"))


# ---------------------------------------------------------------------------------------------- mise en forme

def _amounts(lst: list[dict], lang: str) -> str:
    return " + ".join(fmt.money(x["amount"], x["currency"], lang) for x in lst) if lst else fmt.money(0, "EUR", lang)


def render(c: dict, u: dict, lang: str, url: str, freq: str) -> tuple[str, str, str]:
    """(objet, texte, HTML) du résumé."""
    app = config.edition()["name"]
    if c.get("company"):  # plusieurs entreprises : un résumé par entreprise, son nom dans l'objet
        app = f"{app} ({c['company']})"
    period = t(lang, "digest.period", start=fmt.date(c["since"], lang), end=fmt.date(c["until"], lang))
    subj = t(lang, "digest.subject_" + freq, app=app, period=period)
    items: list[tuple[str, str | None]] = []  # (phrase, lien)
    d, cl = c.get("docs"), c.get("claims")
    if d is not None:
        received = d["facture"] + d["avoir"] + d["devis"]
        if received:
            items.append((t(lang, "digest.received", n=received, invoices=d["facture"], credits=d["avoir"],
                            quotes=d["devis"]), url + "#/documents"))
            if d["ecarts"]:
                key = "digest.overbilled" if c["money"] else "digest.overbilled_nomoney"
                items.append((t(lang, key, n=d["ecarts"], amount=_amounts(d["a_reclamer"], lang)), None))
                for x in d["top"]:
                    who = " — ".join(v for v in (x.get("supplier"), x.get("number"), x.get("chantier")) if v)
                    items.append(("    · " + who + (f" : {fmt.money(x['amount'], x['currency'], lang)}" if c["money"] else ""),
                                  url + f"#/documents/{x['id']}"))
            elif d["facture"]:
                items.append((t(lang, "digest.all_ok", n=d["facture"]), None))
        else:
            items.append((t(lang, "digest.nothing_new"), None))
        if cl and cl["to_send"]:
            key = "digest.claims_to_send" if c["money"] else "digest.claims_to_send_nomoney"
            items.append((t(lang, key, n=cl["to_send"], amount=_amounts(cl["to_send_amount"], lang)),
                          url + "#/documents?etat=ecarts&type=facture"))
        if cl and cl["waiting"]:
            key = "digest.claims_waiting" if c["money"] else "digest.claims_waiting_nomoney"
            items.append((t(lang, key, n=cl["waiting"], amount=_amounts(cl["waiting_amount"], lang)),
                          url + "#/documents?suivi=reclame"))
        if c.get("missing"):
            items.append((t(lang, "digest.missing", n=c["missing"]), url + "#/manquants"))
        if c.get("unpaid") and c["unpaid"]["n"]:
            key = "digest.unpaid" if c["money"] else "digest.unpaid_nomoney"
            items.append((t(lang, key, n=c["unpaid"]["n"], amount=_amounts(c["unpaid"]["amount"], lang)),
                          url + "#/documents?suivi=non_paye"))
    if c.get("to_confirm"):
        items.append((t(lang, "digest.to_confirm", n=c["to_confirm"]), url + "#/fournisseurs"))
    name = u.get("display_name") or u["username"]
    hello = t(lang, "digest.hello", name=name)
    intro = t(lang, "digest.intro", period=period)
    foot = t(lang, "digest.footer", app=app)
    text_lines = [hello, "", intro, ""] + [f"- {s}" if not s.startswith("    ") else s for s, _ in items]
    text_lines += ["", t(lang, "digest.open", url=url), "", foot]
    html_items = "".join(
        f"<li{' class=sub' if s.startswith('    ') else ''}>"
        + (f'<a href="{escape(link)}">{escape(s.strip())}</a>' if link else escape(s.strip())) + "</li>"
        for s, link in items)
    rtl = lang in ("ar", "ug")
    html = f"""<!doctype html><html lang="{lang}" dir="{'rtl' if rtl else 'ltr'}"><head><meta charset="utf-8"><style>
body{{font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#1c2a30;line-height:1.5}}
h1{{font-size:18px;margin:0 0 .6em}}ul{{padding-inline-start:1.2em}}li{{margin:.25em 0}}li.sub{{list-style:none;color:#4a5a61}}
a{{color:#0a5f68}}.btn{{display:inline-block;padding:.5em 1em;background:#0f7f8a;color:#fff;border-radius:6px;text-decoration:none;font-weight:bold}}
small{{color:#75868d}}</style></head><body>
<h1>{escape(subj)}</h1><p>{escape(hello)}</p><p>{escape(intro)}</p><ul>{html_items}</ul>
<p><a class="btn" href="{escape(url)}">{escape(t(lang, "digest.open_button", app=app))}</a></p>
<p><small>{escape(foot)}</small></p></body></html>"""
    return subj, "\n".join(text_lines).strip() + "\n", html


# ---------------------------------------------------------------------------------------------- envoi

def period_start(u: dict, slot: datetime) -> str:
    """Début de la période : le résumé précédent, au plus un mois en arrière."""
    default = slot - timedelta(days=1 if u.get("digest") == "daily" else 7)
    last = u.get("digest_last")
    start = datetime.fromisoformat(last) if last else default
    return max(start, slot - timedelta(days=31)).isoformat(timespec="seconds")


def with_company(content: dict) -> dict:
    """Plusieurs entreprises : le résumé dit de laquelle il parle."""
    ids = db.company_ids()
    if len(ids) > 1:
        from .companies import get
        c = get(db.company_id())
        content["company"] = (c or {}).get("name") or str(db.company_id())
    return content


def link(s: dict) -> str:
    """Adresse de l'application dans les liens du résumé ; avec plusieurs entreprises, elle ouvre la bonne."""
    url = mailer.app_url(s)
    return f"{url}?e={db.company_id()}" if len(db.company_ids()) > 1 else url


def send_to(con, u: dict, now: datetime | None = None, force: bool = False, since: str | None = None) -> dict:
    """Prépare et envoie le résumé d'un compte. `force` : même sans rien à signaler (bouton « Recevoir maintenant »)."""
    now = now or datetime.now()
    s = mailer.settings(con)
    freq = u.get("digest") if u.get("digest") in FREQS else "weekly"
    slot = last_slot(now, freq, int(s["digest_weekday"] or 1), int(s["digest_hour"] or 7))
    since = since or period_start({**u, "digest": freq}, slot)
    until = now.isoformat(timespec="seconds")
    content = with_company(build(con, u, since, until))
    if not force and not worth_sending(content):
        return {"sent": False, "reason": "nothing"}
    lang = u.get("lang") or config.DEFAULT_LANG or "fr"
    subj, text, html = render(content, u, lang, link(s), freq)
    mailer.send(s, [u["email"]], subj, text, html)
    return {"sent": True, "to": u["email"], "subject": subj}


def run(now: datetime | None = None) -> list[dict]:
    """Envoie les résumés prévus. Appelé chaque minute par le fil d'arrière-plan."""
    now = now or datetime.now()
    done = []
    if not _lock.acquire(blocking=False):
        return done
    try:
        with db.session(db.MAIN) as con:
            s = mailer.settings(con)  # créneau d'envoi : celui de la première entreprise
            users = [auth.load_user(con, r[0]) for r in con.execute(
                "SELECT id FROM users WHERE digest IN ('daily', 'weekly') AND email IS NOT NULL AND email != ''")]
        for u in users:
            slot = due(u, now, s)
            if not slot:
                continue
            # un résumé par entreprise du compte, avec le serveur d'envoi de cette entreprise (ou de la première)
            for cid in u["companies"]:
                with db.use(cid), db.session() as con:
                    me = auth.load_user(con, u["id"])
                    if not mailer.ready(mailer.settings(con)):
                        continue
                    try:
                        r = send_to(con, me, now, since=period_start(u, slot))
                    except mailer.SendError as e:
                        log.warning("Résumé de %s non envoyé : %s %s", u["username"], e.key, e.params)
                        auth.audit(con, None, "digest.error", "user", u["id"], target=u["username"], error=e.key)
                        # on réessaiera au prochain créneau, pas toutes les minutes
                        r = {"sent": False, "reason": e.key}
                    if r.get("sent"):
                        auth.audit(con, None, "digest.sent", "user", u["id"], target=u["username"], email=u["email"])
                done.append({"user": u["username"], "company": cid, **r})
            with db.session(db.MAIN) as con:
                con.execute("UPDATE users SET digest_last = ? WHERE id = ?", (now.isoformat(timespec="seconds"), u["id"]))
    finally:
        _lock.release()
    return done


def _loop() -> None:
    while not _stop.wait(TICK):
        try:
            run()
        except Exception:  # noqa: BLE001
            log.exception("Résumé périodique")


def start() -> None:
    global _thread
    if os.environ.get("VDF_NO_AUTO") or (_thread and _thread.is_alive()):
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="vdf-resume", daemon=True)
    _thread.start()


def stop() -> None:
    _stop.set()
