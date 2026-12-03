# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Plusieurs entreprises dans la même application.

- Chaque entreprise a tout à elle : fournisseurs, prix négociés, factures, chantiers, réglages, en-tête des
  courriers (sa propre base, voir db.py). On passe de l'une à l'autre en haut de l'écran.
- Chaque compte ne voit que les entreprises cochées pour lui (les administrateurs les voient toutes).
- Une facture va dans l'entreprise ouverte. Si elle est adressée à une autre entreprise de l'application (nom,
  autre nom ou SIREN lus sur le document), l'application le signale et propose de la déplacer.
"""

from __future__ import annotations

import re
import shutil
from datetime import datetime

from . import config, db
from .normalize import norm_text

# réglages repris de l'entreprise ouverte quand on en crée une autre (le reste part des valeurs par défaut)
COPY_KEYS = ("tolerance_abs", "tolerance_pct", "fuzzy_threshold", "currency", "ocr_langs", "ocr_psm", "ocr_min_conf",
             "ocr_quality", "digest_weekday", "digest_hour", "app_url")
NAME_MAX = 120
# formes juridiques : « SAS Noble Habitat » et « Noble Habitat SARL » sont reconnus comme « Noble Habitat »
_LEGAL = {"SAS", "SASU", "SARL", "EURL", "SA", "SCI", "SNC", "SCOP", "EI", "EIRL", "SC", "SCM", "SELARL", "GIE",
          "LTD", "LIMITED", "GMBH", "SRL", "SPA", "SL", "STI", "AS", "AŞ", "LLC", "INC", "CO", "ETS", "STE", "SOCIETE"}


def _row(r) -> dict:
    d = dict(r)
    d["aliases"] = d.get("aliases") or ""
    return d


def listing(con=None, ids: list[int] | None = None) -> list[dict]:
    """Entreprises existantes (ou celles de `ids`), dans l'ordre d'affichage."""
    def q(c):
        rows = [_row(r) for r in c.execute(
            "SELECT id, name, siret, aliases, position FROM companies WHERE deleted_at IS NULL ORDER BY position, id")]
        return [r for r in rows if ids is None or r["id"] in ids]
    if con is not None:
        return q(con)
    with db.session(db.MAIN) as c:
        return q(c)


def get(cid: int) -> dict | None:
    with db.session(db.MAIN) as c:
        r = c.execute("SELECT id, name, siret, aliases, position FROM companies WHERE id = ? AND deleted_at IS NULL",
                      (cid,)).fetchone()
    return _row(r) if r else None


def _clean(name: str | None, siret: str | None, aliases: str | None) -> tuple[str, str | None, str]:
    name = " ".join((name or "").split())[:NAME_MAX]
    siret = re.sub(r"\D", "", siret or "")[:14] or None
    al = ", ".join(a for a in (" ".join(x.split()) for x in (aliases or "").replace("\n", ",").split(",")) if a)[:500]
    return name, siret, al


def create(name: str, siret: str | None = None, aliases: str | None = None, activity: str | None = None,
           copy_from: int | None = None) -> int:
    name, siret, aliases = _clean(name, siret, aliases)
    with db.session(db.MAIN) as c:
        pos = (c.execute("SELECT COALESCE(MAX(position), 0) FROM companies").fetchone()[0] or 0) + 1
        cid = c.execute("INSERT INTO companies(name, siret, aliases, position, created_at) VALUES (?, ?, ?, ?, ?)",
                        (name, siret, aliases, pos, db.now())).lastrowid
    db.init_company(cid)
    with db.session(copy_from or db.MAIN) as c:
        src = db.get_settings(c)
    with db.session(cid) as c:
        for k in COPY_KEYS:
            if k in src:
                c.execute("INSERT OR REPLACE INTO main.settings(key, value) VALUES (?, ?)", (k, src[k]))
        if activity in db.ACTIVITIES:
            c.execute("INSERT OR REPLACE INTO main.settings(key, value) VALUES ('activity', ?)", (activity,))
        c.execute("INSERT OR REPLACE INTO main.settings(key, value) VALUES ('company_name', ?)", (name,))
        from .engine import MATCH_VERSION
        c.execute("INSERT OR REPLACE INTO main.settings(key, value) VALUES ('match_version', ?)", (MATCH_VERSION,))
    return cid


def update(cid: int, name: str | None = None, siret: str | None = None, aliases: str | None = None) -> dict:
    cur = get(cid)
    if not cur:
        raise KeyError(cid)
    n, s, a = _clean(cur["name"] if name is None else name, cur["siret"] if siret is None else siret,
                     cur["aliases"] if aliases is None else aliases)
    with db.session(db.MAIN) as c:
        c.execute("UPDATE companies SET name = ?, siret = ?, aliases = ? WHERE id = ?", (n, s, a, cid))
    return get(cid)


def delete(cid: int) -> str:
    """Retire une entreprise (jamais la n° 1). Sa base est rangée dans le dossier « corbeille » des données :
    rien n'est effacé, elle peut être récupérée."""
    if cid == db.MAIN:
        raise ValueError("main")
    path = db.company_db(cid)
    with db.session(db.MAIN) as c:
        c.execute("UPDATE companies SET deleted_at = ? WHERE id = ?", (db.now(), cid))
        c.execute("DELETE FROM user_companies WHERE company_id = ?", (cid,))
    if not path.exists():
        return ""
    con = db.connect(cid)
    try:
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        con.close()
    bin_dir = config.DATA_DIR / "corbeille"
    bin_dir.mkdir(parents=True, exist_ok=True)
    dest = bin_dir / f"entreprise-{cid}-{datetime.now():%Y%m%d-%H%M%S}.sqlite3"
    shutil.move(str(path), str(dest))
    for ext in ("-wal", "-shm"):
        side = path.with_name(path.name + ext)
        if side.exists():
            try:
                side.unlink()
            except OSError:
                pass
    return str(dest)


# ---------------------------------------------------------------------------------------------- qui est facturé ?

def _core(name: str) -> str:
    words = [w for w in norm_text(name).split() if w not in _LEGAL]
    return " ".join(words)


def identity(cid: int) -> dict:
    """Ce qui permet de reconnaître l'entreprise sur un document : ses noms et son SIREN."""
    c = get(cid) or {"name": "", "siret": None, "aliases": ""}
    names = [c["name"], *c["aliases"].split(",")]
    siret = c.get("siret")
    try:
        with db.session(cid) as con:
            st = {r[0]: r[1] for r in con.execute(
                "SELECT key, value FROM main.settings WHERE key IN ('company_name')")}
        names.append(st.get("company_name") or "")
    except Exception:  # noqa: BLE001  (base absente : on se contente du nom de la liste)
        pass
    cores = []
    for n in names:
        k = _core(n or "")
        if len(k.replace(" ", "")) >= 4 and k not in cores:
            cores.append(k)
    return {"id": cid, "name": c["name"], "names": cores, "siren": (siret or "")[:9] if siret and len(siret) >= 9 else None}


def _digit_groups(text: str) -> list[str]:
    return [re.sub(r"\D", "", g) for g in re.findall(r"\d[\d . ]{7,24}\d", text or "")]


def _found(ident: dict, text_norm: str, groups: list[str], buyer_norm: str, buyer_digits: str) -> bool:
    if ident["siren"] and (ident["siren"] in buyer_digits or any(ident["siren"] in g for g in groups)):
        return True
    return any(f" {n} " in text_norm or (buyer_norm and f" {n} " in buyer_norm) for n in ident["names"])


def check_owner(current: int, text: str | None, buyer_name: str | None = None, buyer_siret: str | None = None) -> dict:
    """Le document est-il pour l'entreprise ouverte ?
    - others : autres entreprises de l'application dont le nom ou le SIREN est sur le document ;
    - current_found : le nom ou le SIREN de l'entreprise ouverte est sur le document ;
    - known : l'entreprise ouverte a un nom ou un SIREN à chercher.
    Une facture électronique dit qui est l'acheteur : c'est lui qui compte."""
    text_norm = f" {norm_text(text or '')} "
    groups = _digit_groups(text or "")
    buyer_norm = f" {norm_text(buyer_name or '')} " if buyer_name else ""
    buyer_digits = re.sub(r"\D", "", buyer_siret or "")
    me = identity(current)
    others = []
    for c in listing():
        if c["id"] == current:
            continue
        ident = identity(c["id"])
        if buyer_name or buyer_digits:
            hit = _found(ident, " ", [], buyer_norm, buyer_digits)
        else:
            hit = _found(ident, text_norm, groups, "", "")
        if hit:
            others.append({"id": c["id"], "name": c["name"]})
    if buyer_name or buyer_digits:
        mine = _found(me, " ", [], buyer_norm, buyer_digits)
    else:
        mine = _found(me, text_norm, groups, "", "")
    return {"others": others, "current_found": mine, "known": bool(me["names"] or me["siren"])}


def overview_row(cid: int, dash: dict) -> dict:
    keys = ("documents", "factures", "avoirs", "devis", "fournisseurs", "lignes_sans_prix", "lignes_a_verifier",
            "documents_avec_ecarts")
    return {"id": cid, **{k: dash.get(k, 0) for k in keys}, "par_devise": dash.get("par_devise", [])}


def overview_total(rows: list[dict]) -> dict:
    keys = ("documents", "factures", "avoirs", "devis", "fournisseurs", "lignes_sans_prix", "lignes_a_verifier",
            "documents_avec_ecarts")
    tot = {k: sum(r[k] for r in rows) for k in keys}
    cur: dict[str, dict] = {}
    for r in rows:
        for p in r["par_devise"]:
            d = cur.setdefault(p.get("devise") or "", {"devise": p.get("devise"), "a_reclamer": 0.0, "en_votre_faveur": 0.0})
            d["a_reclamer"] = round(d["a_reclamer"] + (p.get("a_reclamer") or 0), 2)
            d["en_votre_faveur"] = round(d["en_votre_faveur"] + (p.get("en_votre_faveur") or 0), 2)
    tot["par_devise"] = list(cur.values())
    return tot

