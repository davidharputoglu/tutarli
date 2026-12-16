# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""API web et service de l'interface."""

from __future__ import annotations

import json
import logging
import re
import shutil
import sqlite3
import tempfile
import time
import uuid
from contextlib import asynccontextmanager
from functools import lru_cache
from html import escape
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from starlette.middleware.sessions import SessionMiddleware

from . import (__version__, auth, backup, claims, companies, compare, config, db, digest, engine, i18n, mailer,
               normalize, ocr_langs, parsers, reports, tls, twofa)
from .auth import AuthError
from .i18n import MsgError, msg
from .normalize import norm_ref, norm_text, norm_unit, parse_date, parse_number

log = logging.getLogger("vdf")


@asynccontextmanager
async def _lifespan(_app):
    db.init_db()
    from . import autoimport

    for cid in db.company_ids():
        with db.use(cid), db.session() as con:
            _apply_activity(con)
            # règles de rapprochement changées depuis la dernière ouverture : tout est vérifié à nouveau
            if db.get_settings(con).get("match_version") != engine.MATCH_VERSION:
                engine.verify_all(con)
                con.execute("INSERT OR REPLACE INTO main.settings(key, value) VALUES ('match_version', ?)",
                            (engine.MATCH_VERSION,))
    autoimport.start()
    digest.start()
    with db.session() as con:
        if auth.setup_required(con):
            code = auth.setup_code()
            print(f"Première ouverture : créez le compte administrateur. Code d'installation (depuis un autre "
                  f"appareil) : {code} — fichier {config.DATA_DIR / auth.SETUP_CODE_FILE}", flush=True)
    yield
    autoimport.stop()
    digest.stop()


def _activity(s: dict) -> str:
    return s.get("activity") if s.get("activity") in db.ACTIVITIES else config.edition().get("default_activity", "autre")


def _apply_terms(s: dict) -> str:
    act = _activity(s)
    normalize.configure(act, s.get("equivalences"))
    i18n.set_terms(act, s.get("group_one", ""), s.get("group_other", ""))
    return act


def _apply_activity(con) -> str:
    """Vocabulaire et mots équivalents de l'activité réglée dans l'entreprise ouverte (ou de l'activité par défaut
    de l'édition)."""
    return _apply_terms(db.get_settings(con))


app = FastAPI(title=config.edition()["name"], version=__version__, docs_url="/api/docs", redoc_url=None,
              lifespan=_lifespan)

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class ApiError(HTTPException):
    """Erreur renvoyée à l'interface sous forme de message traduisible {"k": clé, paramètres}."""

    def __init__(self, status: int, key: str, /, **params):
        super().__init__(status, detail=msg(key, **params))


@app.middleware("http")
async def _revalidate_ui(request: Request, call_next):
    """Les fichiers de l'interface gardent le même nom d'une version à l'autre : le navigateur doit revérifier."""
    resp = await call_next(request)
    if not request.url.path.startswith("/api/"):
        resp.headers.setdefault("Cache-Control", "no-cache")
    return resp


# ====================================================================== comptes et droits

@app.exception_handler(AuthError)
async def _auth_error(_request: Request, exc: AuthError):
    return JSONResponse({"detail": msg(exc.key, **exc.params)}, status_code=exc.status)


def _session_user(uid, sv, wanted: int | None = None) -> tuple:
    """Compte connecté et entreprise ouverte : celle demandée par l'interface si le compte y a accès, sinon sa
    première. Renvoie (compte, entreprise, réglages de l'entreprise, demande refusée)."""
    with db.session(db.MAIN) as con:
        u = auth.load_user(con, int(uid))
    if not (u and auth.can_login(u) and sv == u["session_version"]):
        return None, None, None, False
    allowed = u["companies"]
    denied = wanted is not None and wanted not in allowed
    cid = wanted if wanted in allowed else (allowed[0] if allowed else db.MAIN)
    with db.use(cid), db.session() as con:
        u = auth.load_user(con, int(uid))  # chantiers et fournisseurs autorisés dans cette entreprise
        st = db.get_settings(con)
    return u, cid, st, denied


def _wanted_company(request: Request) -> int | None:
    raw = request.headers.get("x-entreprise") or request.query_params.get("e") or ""
    return int(raw) if raw.strip().isdigit() else None


# adresses qui répondent même si l'entreprise demandée n'est plus accessible (l'interface se remet à jour)
_ANY_COMPANY = {"/api/info", "/api/me", "/api/logout", "/api/entreprises"}


@app.middleware("http")
async def _auth_mw(request: Request, call_next):
    p = request.url.path
    request.state.user = None
    request.state.company = db.MAIN
    if p.startswith("/api/"):
        uid = request.session.get("uid")
        if uid:
            u, cid, st, denied = await run_in_threadpool(_session_user, uid, request.session.get("sv"),
                                                         _wanted_company(request))
            request.state.user = u
            if not u:
                request.session.clear()
            else:
                if denied and p not in _ANY_COMPANY:
                    return JSONResponse({"detail": msg("err.company_denied")}, status_code=403)
                # toute la requête travaille dans cette entreprise : sa base, son vocabulaire, ses mots équivalents
                request.state.company = cid
                db.CURRENT.set(cid)
                _apply_terms(st)
        u = request.state.user
        if p not in auth.OPEN_PATHS and not p.startswith("/api/docs"):
            if not u:
                return JSONResponse({"detail": msg("err.login_required")}, status_code=401)
            if u["must_change_pw"] and p not in auth.PW_CHANGE_PATHS:
                return JSONResponse({"detail": msg("err.password_change_required")}, status_code=403)
    return await call_next(request)


# en https://, le cookie de session ne part jamais en clair
app.add_middleware(SessionMiddleware, secret_key=config.secret_key(), session_cookie="vdf_session",
                   max_age=60 * 60 * 24 * 30, same_site="lax", https_only=tls.setting()[0] != "off")


def _is_local(request: Request) -> bool:
    """Requête venue de l'ordinateur même (pas d'un autre appareil, ni à travers un relais)."""
    host = request.client.host if request.client else ""
    relayed = any(h in request.headers for h in ("x-forwarded-for", "forwarded", "x-real-ip"))
    return host in ("127.0.0.1", "::1", "localhost") and not relayed


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _me(request: Request) -> dict:
    return request.state.user


def _need(request: Request, *rights: str) -> dict:
    u = request.state.user
    for r in rights:
        if not auth.has(u, r):
            raise ApiError(403, "err.forbidden")
    return u


def _need_admin(request: Request) -> dict:
    u = request.state.user
    if not (u and u["is_admin"]):
        raise ApiError(403, "err.admin_only")
    return u


def _scope(request: Request) -> tuple:
    u = request.state.user
    if not auth.has(u, "docs.view"):
        return ("0", [])
    return auth.doc_scope(u)


def _shape(request: Request, data):
    """Sans le droit de voir les montants, ils sont retirés de la réponse."""
    return data if auth.has(request.state.user, "amounts.view") else auth.hide_amounts(data)


def _audit(con, request: Request, action: str, target_type: str | None = None, target_id: int | None = None,
           **detail) -> None:
    auth.audit(con, request.state.user, action, target_type, target_id, ip=_ip(request), **detail)


def _need_supplier(request: Request, sid: int | None) -> None:
    if sid is not None and not auth.supplier_ok(request.state.user, sid):
        raise ApiError(404, "err.supplier_not_found")


def _visible_doc(con, request: Request, did: int) -> dict:
    if not auth.can_see_document(con, request.state.user, did):
        raise ApiError(404, "err.doc_not_found")
    return _doc_or_404(con, did)


def _with_access(con, request: Request, d: dict) -> dict:
    """Ajoute au document la liste des personnes autorisées (document confidentiel) et le suivi."""
    d["access"] = db.rows(con.execute(
        """SELECT u.id, u.username, u.display_name FROM doc_access a JOIN users u ON u.id = a.user_id
           WHERE a.document_id = ? ORDER BY u.username""", (d["id"],)))
    if d.get("created_by"):
        a = db.row(con.execute("SELECT id, username, display_name FROM users WHERE id = ?", (d["created_by"],)))
        d["author"] = a
    d["can_set_access"] = _can_set_access(request.state.user, d)
    return d


def _can_set_access(u: dict | None, d: dict) -> bool:
    return bool(u) and (u["is_admin"] or d.get("created_by") == u["id"]
                        or (auth.has(u, "docs.edit") and auth.has(u, "users.manage")))


class LoginIn(BaseModel):
    username: str = ""
    password: str


class SetupIn(BaseModel):
    username: str
    password: str
    display_name: Optional[str] = None
    temporary_password: bool = False
    expires_at: Optional[str] = None
    setup_code: Optional[str] = None
    activity: Optional[str] = None
    company_name: Optional[str] = None
    lang: Optional[str] = None


def _minutes_ago(n: int) -> str:
    from datetime import datetime, timedelta

    return (datetime.now() - timedelta(minutes=n)).isoformat(timespec="seconds")


def _start_session(request: Request, u: dict) -> None:
    request.session.clear()
    request.session["uid"] = u["id"]
    request.session["sv"] = u["session_version"]


@app.post("/api/setup")
def setup(body: SetupIn, request: Request):
    """Premier administrateur (ou nouvel administrateur après « reinitialiser-admin »)."""
    with db.session() as con:
        if not auth.setup_required(con):
            raise ApiError(409, "err.setup_done")
        if not _is_local(request):
            recent = con.execute("SELECT COUNT(*) FROM audit WHERE action = 'setup.bad_code' AND at >= ?",
                                 (_minutes_ago(15),)).fetchone()[0]
            if recent >= 10:
                raise ApiError(429, "err.locked", minutes=15)
            code = auth.setup_code()
            given = re.sub(r"\s", "", body.setup_code or "")
            if not code or given != code:
                auth.audit(con, None, "setup.bad_code", ip=_ip(request), username=body.username)
                con.commit()
                raise ApiError(403, "err.setup_code")
        reset = auth.reset_requested()
        exp = parse_date(body.expires_at) if body.expires_at else None
        uid = auth.setup_admin(con, username=body.username, password=body.password, display_name=body.display_name,
                               must_change_pw=body.temporary_password, expires_at=exp, lang=body.lang)
        u = auth.load_user(con, uid)
        if body.activity in db.ACTIVITIES:
            con.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('activity', ?)", (body.activity,))
            _apply_activity(con)
            engine.verify_all(con)
        if (body.company_name or "").strip():
            name = " ".join(body.company_name.split())[:companies.NAME_MAX]
            con.execute("UPDATE companies SET name = ? WHERE id = ?", (name, db.MAIN))
            con.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('company_name', ?)", (name,))
        auth.audit(con, u, "setup.reset" if reset else "setup.admin", "user", uid, ip=_ip(request),
                   temporary=body.temporary_password, expires_at=exp)
    if not body.temporary_password:
        _start_session(request, u)
    return {"ok": True, "logged_in": not body.temporary_password, "user": auth.public(u)}


@app.post("/api/login")
def login(body: LoginIn, request: Request):
    with db.session() as con:
        try:
            u = auth.authenticate(con, body.username, body.password)
        except AuthError as e:
            auth.audit(con, None, "login.failed", ip=_ip(request), username=body.username.strip()[:80], reason=e.key)
            con.commit()
            raise
        if u.get("totp_secret"):
            # double authentification : la session ne s'ouvre qu'après le code du téléphone (5 minutes pour le taper)
            request.session.clear()
            request.session["pending_2fa"] = {"uid": u["id"], "sv": u["session_version"], "at": int(time.time())}
            return {"ok": True, "need_code": True}
        auth.audit(con, u, "login", "user", u["id"], ip=_ip(request))
    _start_session(request, u)
    return {"ok": True, "user": auth.public(u)}


class CodeIn(BaseModel):
    code: str = ""


TWOFA_DELAY = 300


@app.post("/api/login/code")
def login_code(body: CodeIn, request: Request):
    p = request.session.get("pending_2fa")
    if not isinstance(p, dict) or time.time() - p.get("at", 0) > TWOFA_DELAY:
        request.session.pop("pending_2fa", None)
        raise ApiError(401, "err.twofa_expired")
    with db.session() as con:
        try:
            u, how = auth.login_second_step(con, p["uid"], p["sv"], body.code)
        except AuthError as e:
            row = con.execute("SELECT username FROM users WHERE id = ?", (p["uid"],)).fetchone()
            auth.audit(con, None, "login.failed", ip=_ip(request), username=row[0] if row else None, reason=e.key,
                       step="2fa")
            con.commit()
            if e.key != "err.bad_code":
                request.session.pop("pending_2fa", None)
            raise
        auth.audit(con, u, "login", "user", u["id"], ip=_ip(request), via="2fa-" + how)
    _start_session(request, u)
    out = {"ok": True, "user": auth.public(u)}
    if how == "secours":
        out["recovery_left"] = twofa.recovery_left(u.get("totp_recovery"))
    return out


@app.post("/api/logout")
def logout(request: Request):
    u = request.state.user
    if u:
        with db.session() as con:
            auth.audit(con, u, "logout", "user", u["id"], ip=_ip(request))
    request.session.clear()
    return {"ok": True}


@app.get("/api/me")
def me(request: Request):
    return auth.public(_me(request))


class MeIn(BaseModel):
    display_name: Optional[str] = None
    lang: Optional[str] = None
    email: Optional[str] = None
    digest: Optional[str] = None   # '' | daily | weekly
    all_companies_view: Optional[bool] = None   # afficher « Toutes les entreprises »


def _email_in(v: str | None) -> str | None:
    v = (v or "").strip()
    if v and not mailer.valid_email(v):
        raise ApiError(400, "err.email_invalid", email=v)
    return v or None


def _digest_sets(u: dict, data: dict) -> dict:
    """Adresse et résumé périodique ; un nouvel abonnement part au prochain créneau, pas tout de suite."""
    sets = {}
    if "email" in data:
        sets["email"] = _email_in(data["email"])
    if "digest" in data:
        d = data["digest"] or ""
        if d not in ("", *digest.FREQS):
            raise ApiError(400, "err.setting", key="digest")
        sets["digest"] = d or None
        if d and not u.get("digest"):
            sets["digest_last"] = db.now()
    if sets.get("digest") and not sets.get("email", u.get("email")):
        raise ApiError(400, "err.digest_needs_email")
    return sets


@app.put("/api/me")
def update_me(body: MeIn, request: Request):
    u = _me(request)
    data = body.model_dump(exclude_unset=True)
    with db.session() as con:
        if "display_name" in data:
            con.execute("UPDATE users SET display_name = ? WHERE id = ?", ((data["display_name"] or "").strip() or None, u["id"]))
        if "lang" in data and (data["lang"] in i18n.available() or not data["lang"]):
            con.execute("UPDATE users SET lang = ? WHERE id = ?", (data["lang"] or None, u["id"]))
        if data.get("all_companies_view") is not None:
            con.execute("UPDATE users SET all_companies_view = ? WHERE id = ?", (1 if data["all_companies_view"] else 0,
                                                                                u["id"]))
        sets = _digest_sets(auth.load_user(con, u["id"]), data)
        if sets:
            con.execute(f"UPDATE users SET {', '.join(k + ' = ?' for k in sets)} WHERE id = ?", (*sets.values(), u["id"]))
            if "digest" in sets or "email" in sets:
                _audit(con, request, "user.digest", "user", u["id"], email=sets.get("email"), digest=sets.get("digest"))
        return auth.public(auth.load_user(con, u["id"]))


@app.get("/api/me/resume")
def my_digest_preview(request: Request):
    """Aperçu du résumé (page HTML), tel qu'il partirait maintenant."""
    from datetime import datetime

    u = _me(request)
    with db.session() as con:
        full = auth.load_user(con, u["id"])
        s = mailer.settings(con)
        freq = full.get("digest") or "weekly"
        slot = digest.last_slot(datetime.now(), freq, int(s["digest_weekday"] or 1), int(s["digest_hour"] or 7))
        since = digest.period_start({**full, "digest": freq}, slot)
        content = digest.with_company(digest.build(con, full, since, db.now()))
        lang = full.get("lang") or i18n.lang_from(request)
        _subj, _text, html = digest.render(content, full, lang, digest.link(s), freq)
    return HTMLResponse(html)


@app.post("/api/me/resume/envoyer")
def my_digest_send(request: Request):
    """« Recevoir maintenant » : le résumé part tout de suite à l'adresse du compte, même sans nouveauté."""
    u = _me(request)
    with db.session() as con:
        full = auth.load_user(con, u["id"])
        if not full.get("email"):
            raise ApiError(400, "err.digest_needs_email")
        try:
            r = digest.send_to(con, full, force=True)
        except mailer.SendError as e:
            raise ApiError(400, e.key, **e.params) from e
        _audit(con, request, "digest.sent", "user", u["id"], email=full["email"], manual=True)
        return r


class PasswordIn(BaseModel):
    current: str
    new: str


@app.post("/api/me/password")
def change_my_password(body: PasswordIn, request: Request):
    u = _me(request)
    with db.session() as con:
        full = auth.load_user(con, u["id"])
        if not auth.check_password(body.current, full["password_hash"]):
            raise ApiError(400, "err.password_current")
        if body.new == body.current:
            raise ApiError(400, "err.password_same")
        auth.change_password(con, u["id"], body.new)
        _audit(con, request, "user.password", "user", u["id"])
        u = auth.load_user(con, u["id"])
    _start_session(request, u)  # cette session reste ouverte, les autres sont fermées
    return {"ok": True, "user": auth.public(u)}


# ---------------------------------------------------------------------- double authentification (mon compte)

class PwOnlyIn(BaseModel):
    password: str = ""


class TwofaOffIn(BaseModel):
    password: str = ""
    code: str = ""


def _recheck(con, u: dict, password: str) -> dict:
    """Mot de passe redemandé avant de toucher à la double authentification."""
    full = auth.load_user(con, u["id"])
    if not auth.check_password(password, full["password_hash"]):
        raise ApiError(400, "err.password_current")
    return full


def _twofa_state(u: dict) -> dict:
    return {"enabled": bool(u.get("totp_secret")), "since": u.get("totp_since"),
            "recovery_left": twofa.recovery_left(u.get("totp_recovery")) if u.get("totp_secret") else 0}


@app.get("/api/me/2fa")
def twofa_get(request: Request):
    u = _me(request)
    with db.session() as con:
        return _twofa_state(auth.load_user(con, u["id"]))


@app.post("/api/me/2fa/debut")
def twofa_start(body: PwOnlyIn, request: Request):
    """Nouveau secret à scanner ; rien n'est activé tant qu'un premier code n'a pas été tapé."""
    u = _me(request)
    with db.session() as con:
        full = _recheck(con, u, body.password)
        if full.get("totp_secret"):
            raise ApiError(400, "err.twofa_already")
        secret = twofa.new_secret()
        con.execute("UPDATE users SET totp_pending = ? WHERE id = ?", (twofa.seal(secret), u["id"]))
    link = twofa.uri(secret, u["username"])
    return {"secret": twofa.grouped(secret), "uri": link, "qr": twofa.qr_svg(link)}


@app.post("/api/me/2fa/activer")
def twofa_confirm(body: CodeIn, request: Request):
    u = _me(request)
    with db.session() as con:
        full = auth.load_user(con, u["id"])
        if full.get("totp_secret"):
            raise ApiError(400, "err.twofa_already")
        secret = twofa.unseal(full.get("totp_pending"))
        if not secret:
            raise ApiError(400, "err.twofa_expired")
        step = twofa.verify(secret, body.code)
        if step is None:
            raise ApiError(400, "err.bad_code")
        codes = twofa.new_recovery_codes()
        con.execute("""UPDATE users SET totp_secret = ?, totp_pending = NULL, totp_recovery = ?, totp_last = ?,
                       totp_failed = 0, totp_since = ?, updated_at = ? WHERE id = ?""",
                    (twofa.seal(secret), twofa.hash_recovery(codes), step, db.now(), db.now(), u["id"]))
        _audit(con, request, "twofa.on", "user", u["id"])
        state = _twofa_state(auth.load_user(con, u["id"]))
    return {**state, "recovery_codes": codes}


@app.post("/api/me/2fa/desactiver")
def twofa_off(body: TwofaOffIn, request: Request):
    u = _me(request)
    with db.session() as con:
        full = _recheck(con, u, body.password)
        if not full.get("totp_secret"):
            raise ApiError(400, "err.twofa_off")
        try:
            auth.second_factor(con, full, body.code)
        except AuthError:
            con.commit()  # l'erreur compte
            raise
        auth.twofa_clear(con, u["id"])
        _audit(con, request, "twofa.off", "user", u["id"])
        return _twofa_state(auth.load_user(con, u["id"]))


@app.post("/api/me/2fa/secours")
def twofa_new_recovery(body: PwOnlyIn, request: Request):
    u = _me(request)
    with db.session() as con:
        full = _recheck(con, u, body.password)
        if not full.get("totp_secret"):
            raise ApiError(400, "err.twofa_off")
        codes = twofa.new_recovery_codes()
        con.execute("UPDATE users SET totp_recovery = ? WHERE id = ?", (twofa.hash_recovery(codes), u["id"]))
        _audit(con, request, "twofa.recovery", "user", u["id"])
        state = _twofa_state(auth.load_user(con, u["id"]))
    return {**state, "recovery_codes": codes}


class UserIn(BaseModel):
    username: Optional[str] = None
    display_name: Optional[str] = None
    password: Optional[str] = None          # création, ou nouveau mot de passe donné par un responsable
    temporary_password: Optional[bool] = None
    is_admin: Optional[bool] = None
    role: Optional[str] = None
    rights: Optional[list[str]] = None
    all_chantiers: Optional[bool] = None
    chantiers: Optional[list[str]] = None
    all_suppliers: Optional[bool] = None
    suppliers: Optional[list[int]] = None
    active: Optional[bool] = None
    expires_at: Optional[str] = None
    lang: Optional[str] = None
    email: Optional[str] = None
    digest: Optional[str] = None
    companies: Optional[list[int]] = None   # entreprises de ce compte (sans effet pour un administrateur)


def _user_out(con, actor: dict, u: dict) -> dict:
    out = auth.public(u)
    out["can_edit"] = auth.can_manage(con, actor, u)
    out["expired"] = auth.is_expired(u)
    if u.get("created_by"):
        c = con.execute("SELECT username FROM users WHERE id = ?", (u["created_by"],)).fetchone()
        out["created_by_name"] = c[0] if c else None
    return out


@app.get("/api/users")
def list_users(request: Request):
    actor = _need(request, "users.manage")
    with db.session() as con:
        ids = None if actor["is_admin"] else auth.descendants(con, actor["id"]) | {actor["id"]}
        users = [auth.load_user(con, r[0]) for r in con.execute("SELECT id FROM users ORDER BY username_norm")]
        return [_user_out(con, actor, u) for u in users if ids is None or u["id"] in ids]


@app.get("/api/users/annuaire")
def users_directory(request: Request):
    """Noms des comptes actifs, pour choisir qui voit un document confidentiel."""
    _need(request, "docs.edit")
    with db.session() as con:
        return db.rows(con.execute("SELECT id, username, display_name FROM users WHERE active = 1 ORDER BY username_norm"))


def _scope_in(body: UserIn, current: dict | None) -> tuple:
    ch = current["chantiers"] if current else None
    su = current["suppliers"] if current else None
    if body.all_chantiers is True:
        ch = None
    elif body.chantiers is not None or body.all_chantiers is False:
        ch = [norm_text(c) if c else "" for c in (body.chantiers or [])]
    if body.all_suppliers is True:
        su = None
    elif body.suppliers is not None or body.all_suppliers is False:
        su = [int(x) for x in (body.suppliers or [])]
    return ch, su


@app.post("/api/users")
def create_user(body: UserIn, request: Request):
    actor = _need(request, "users.manage")
    if body.is_admin and not actor["is_admin"]:
        raise ApiError(403, "err.admin_only")
    role = body.role if body.role in auth.ROLES else None
    rights = body.rights if body.rights is not None else auth.ROLES.get(role or "lecture", [])
    ch, su = _scope_in(body, None)
    rights, ch, su = auth.clamp_to(actor, rights, ch, su)
    exp = parse_date(body.expires_at) if body.expires_at else None
    with db.session() as con:
        uid = auth.create_user(con, username=body.username or "", password=body.password or "",
                               display_name=body.display_name, is_admin=bool(body.is_admin), role=role, rights=rights,
                               chantiers=ch, suppliers=su, expires_at=exp,
                               must_change_pw=body.temporary_password is not False, lang=body.lang,
                               created_by=actor["id"])
        extra = _digest_sets(auth.load_user(con, uid), body.model_dump(exclude_unset=True))
        if extra:
            con.execute(f"UPDATE users SET {', '.join(k + ' = ?' for k in extra)} WHERE id = ?", (*extra.values(), uid))
        if not body.is_admin and body.companies is not None:
            auth.set_companies(con, actor, uid, body.companies)
        u = auth.load_user(con, uid)
        _audit(con, request, "user.create", "user", uid, username_new=u["username"], role=u["role"],
               admin=u["is_admin"], rights=u["rights"], chantiers=u["chantiers"], suppliers=u["suppliers"],
               expires_at=exp)
        return _user_out(con, actor, u)


def _managed_user(con, request: Request, uid: int) -> tuple[dict, dict]:
    actor = _me(request)
    u = auth.load_user(con, uid)
    if not u:
        raise ApiError(404, "err.user_not_found")
    if not auth.can_manage(con, actor, u):
        raise ApiError(403, "err.forbidden")
    return actor, u


@app.post("/api/users/{uid}/2fa/reset")
def reset_user_twofa(uid: int, request: Request):
    """Téléphone perdu, plus de codes de secours : un administrateur (ou la personne qui gère ce compte) enlève la
    double authentification ; la personne pourra la remettre dans Mon compte."""
    if _need(request, "users.manage")["id"] == uid:
        raise ApiError(400, "err.twofa_self")
    with db.session() as con:
        actor, u = _managed_user(con, request, uid)
        if not u.get("totp_secret"):
            raise ApiError(400, "err.twofa_off")
        auth.twofa_clear(con, uid)
        _audit(con, request, "user.twofa_reset", "user", uid, username=u["username"])
        return auth.public(auth.load_user(con, uid))


@app.put("/api/users/{uid}")
def update_user(uid: int, body: UserIn, request: Request):
    _need(request, "users.manage")
    with db.session() as con:
        actor, u = _managed_user(con, request, uid)
        data = body.model_dump(exclude_unset=True)
        changes: dict = {}
        sets: dict = {}
        if "username" in data and data["username"] and auth.username_norm(data["username"]) != u["username_norm"]:
            name = " ".join(data["username"].split())
            if con.execute("SELECT 1 FROM users WHERE username_norm = ? AND id != ?",
                           (auth.username_norm(name), uid)).fetchone():
                raise ApiError(400, "err.username_taken", name=name)
            sets.update(username=name, username_norm=auth.username_norm(name))
        if "display_name" in data:
            sets["display_name"] = (data["display_name"] or "").strip() or None
        if "lang" in data:
            sets["lang"] = data["lang"] or None
        sets.update(_digest_sets(u, data))
        if "expires_at" in data:
            sets["expires_at"] = parse_date(data["expires_at"]) if data["expires_at"] else None
        if "is_admin" in data and bool(data["is_admin"]) != u["is_admin"]:
            if not actor["is_admin"]:
                raise ApiError(403, "err.admin_only")
            if u["is_admin"] and auth.admin_count(con) <= 1:
                raise ApiError(400, "err.last_admin")
            sets["is_admin"] = 1 if data["is_admin"] else 0
            if data["is_admin"]:
                sets["role"] = "admin"
        if "active" in data and bool(data["active"]) != u["active"]:
            if u["is_admin"] and not data["active"] and auth.admin_count(con) <= 1:
                raise ApiError(400, "err.last_admin")
            sets["active"] = 1 if data["active"] else 0
            sets["session_version"] = u["session_version"] + 1
        if "role" in data and data["role"] in auth.ROLES and data["role"] != "admin":
            sets["role"] = data["role"]
        if "companies" in data and data["companies"] is not None and not u["is_admin"]:
            before = set(u["companies"])
            after = set(auth.set_companies(con, actor, uid, data["companies"])) | (before - set(actor["companies"]))
            if after != before:
                changes["companies"] = sorted(after)
                u = auth.load_user(con, uid)
        if any(k in data for k in ("rights", "chantiers", "all_chantiers", "suppliers", "all_suppliers")):
            rights = data.get("rights", u["rights"])
            ch, su = _scope_in(body, u)
            rights, ch, su = auth.clamp_to(actor, rights, ch, su)
            sets["rights"] = json.dumps(rights)
            if not u["is_admin"] and db.company_id() in u["companies"]:
                auth.save_scope(con, uid, ch, su)  # chantiers et fournisseurs dans l'entreprise ouverte
            changes.update(rights=rights, chantiers=ch, suppliers=su)
        if data.get("password"):
            auth.validate_password(data["password"])
            sets.update(password_hash=auth.hash_password(data["password"]),
                        must_change_pw=0 if data.get("temporary_password") is False else 1,
                        session_version=u["session_version"] + 1, failed_logins=0, locked_until=None)
            changes["password"] = "reset"
        elif "temporary_password" in data and data["temporary_password"] is not None:
            sets["must_change_pw"] = 1 if data["temporary_password"] else 0
        if sets or changes:
            sets["updated_at"] = db.now()
            con.execute(f"UPDATE users SET {', '.join(k + ' = ?' for k in sets)} WHERE id = ?", (*sets.values(), uid))
            auth.cascade_clamp(con, uid)
            logged = {k: v for k, v in sets.items() if k not in ("password_hash", "session_version", "updated_at",
                                                                  "username_norm", "rights", "chantiers", "suppliers",
                                                                  "failed_logins", "locked_until")}
            _audit(con, request, "user.update", "user", uid, target=u["username"], **logged, **changes)
        return _user_out(con, actor, auth.load_user(con, uid))


@app.delete("/api/users/{uid}")
def delete_user(uid: int, request: Request):
    _need(request, "users.manage")
    with db.session() as con:
        actor, u = _managed_user(con, request, uid)
        if u["is_admin"] and auth.admin_count(con) <= 1:
            raise ApiError(400, "err.last_admin")
        # les comptes qu'il avait créés restent gérés par la personne qui l'avait créé
        con.execute("UPDATE users SET created_by = ? WHERE created_by = ?", (u["created_by"] or actor["id"], uid))
        con.execute("DELETE FROM users WHERE id = ?", (uid,))
        _audit(con, request, "user.delete", "user", uid, target=u["username"])
    for cid in db.company_ids():  # ses documents restent, sans auteur, dans chaque entreprise
        with db.session(cid) as con:
            con.execute("UPDATE main.documents SET created_by = NULL WHERE created_by = ?", (uid,))
            con.execute("DELETE FROM main.doc_access WHERE user_id = ?", (uid,))
    return {"ok": True}


@app.get("/api/roles")
def roles(request: Request):
    _need(request, "users.manage")
    return {"rights": auth.RIGHTS, "requires": auth.REQUIRES, "roles": auth.ROLES}


@app.get("/api/audit")
def get_audit(request: Request, user_id: Optional[int] = None, action: Optional[str] = None,
              du: Optional[str] = None, au: Optional[str] = None, limit: int = 100, offset: int = 0):
    actor = _need(request, "audit.view")
    where, params = [], []
    with db.session() as con:
        if not actor["is_admin"]:
            ids = sorted(auth.descendants(con, actor["id"]) | {actor["id"]})
            where.append(f"user_id IN ({','.join('?' * len(ids))})")
            params += ids
        if user_id:
            where.append("user_id = ?")
            params.append(user_id)
        if action:
            where.append("action LIKE ?")
            params.append(action.rstrip("*") + "%")
        if du:
            where.append("at >= ?")
            params.append(parse_date(du) or du)
        if au:
            where.append("at < date(?, '+1 day')")
            params.append(parse_date(au) or au)
        w = ("WHERE " + " AND ".join(where)) if where else ""
        total = con.execute(f"SELECT COUNT(*) FROM audit {w}", params).fetchone()[0]
        items = db.rows(con.execute(f"SELECT * FROM audit {w} ORDER BY id DESC LIMIT ? OFFSET ?",
                                    (*params, min(limit, 500), offset)))
    for it in items:
        it["detail"] = json.loads(it["detail"]) if it["detail"] else {}
    return {"total": total, "items": items}


# ====================================================================== infos & paramètres

@app.get("/api/info")
def info(request: Request):
    from .parsers import ocr

    u = request.state.user
    with db.session() as con:
        need_setup = auth.setup_required(con)
        reset = need_setup and auth.reset_requested() and auth.admin_count(con) > 0
    if need_setup and not _is_local(request) and not auth.setup_code(create=False):
        code = auth.setup_code()  # « reinitialiser-admin » posé pendant que l'application tourne
        log.warning("Code d'installation : %s (%s)", code, config.DATA_DIR / auth.SETUP_CODE_FILE)
    with db.session() as con:
        st = db.get_settings(con)
    mine = companies.listing(ids=u["companies"]) if u else []
    return {"edition": config.edition(), "version": __version__,
            "company": request.state.company if u else None,
            "companies": [{"id": c["id"], "name": c["name"]} for c in mine],
            "activity": _activity(st), "activity_set": st.get("activity") in db.ACTIVITIES,
            "group_one": st.get("group_one", ""), "group_other": st.get("group_other", ""),
            "ui_languages": [c for c in config.edition().get("languages", ["fr"]) if c in i18n.available()] or ["fr"],
            "default_language": config.DEFAULT_LANG,
            "setup_required": need_setup, "setup_reset": reset,
            "setup_needs_code": need_setup and not _is_local(request),
            "logged_in": bool(u), "user": auth.public(u) if u else None,
            "ocr": ocr.status(), "formats": parsers.SUPPORTED}


@app.get("/api/settings")
def get_settings(request: Request):
    with db.session() as con:
        st = db.get_settings(con)
    return {k: v for k, v in st.items() if k in db.DEFAULT_SETTINGS}


@app.put("/api/settings")
def put_settings(body: dict, request: Request):
    _need(request, "settings.edit")
    allowed = set(db.DEFAULT_SETTINGS)
    with db.session() as con:
        before = db.get_settings(con)
        for k, v in body.items():
            if k in allowed and k not in db.SECRET_SETTINGS:
                if k not in db.TEXT_SETTINGS and parse_number(v) is None:
                    raise ApiError(400, "err.setting", key=k)
                if k == "ocr_langs":
                    codes = [c.strip() for c in str(v).split(",") if c.strip()]
                    unknown = [c for c in codes if c not in ocr_langs.LANGS and c not in ocr_langs.SPECIAL_LANGS]
                    if unknown or not codes:
                        raise ApiError(400, "err.ocr_langs", codes=", ".join(unknown) or "—")
                    v = ",".join(codes)
                if k == "ocr_quality" and v not in ("rapide", "precis"):
                    raise ApiError(400, "err.ocr_quality")
                if k == "activity" and v not in db.ACTIVITIES:
                    raise ApiError(400, "err.setting", key=k)
                if k in ("group_one", "group_other"):
                    v = str(v or "").strip()[:40]
                if k == "equivalences" and len(str(v)) > 20000:
                    raise ApiError(400, "err.setting", key=k)
                con.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)", (k, str(v)))
        after = db.get_settings(con)
        changed = {k: after[k] for k in after if k in allowed and after[k] != before.get(k)}
        if changed:
            _audit(con, request, "settings.update", **changed)
        _apply_activity(con)
        n = engine.verify_all(con)
    return {**get_settings(request), "reverifies": n}


# ====================================================================== entreprises

class CompanyIn(BaseModel):
    name: Optional[str] = None
    siret: Optional[str] = None
    aliases: Optional[str] = None
    activity: Optional[str] = None


def _company_out(c: dict) -> dict:
    with db.session(c["id"]) as con:
        st = db.get_settings(con)
    return {**c, "activity": _activity(st), "activity_set": st.get("activity") in db.ACTIVITIES}


@app.get("/api/entreprises")
def list_companies(request: Request):
    """Entreprises que ce compte peut ouvrir."""
    u = _me(request)
    return [_company_out(c) for c in companies.listing(ids=u["companies"])]


@app.post("/api/entreprises")
def create_company(body: CompanyIn, request: Request):
    _need_admin(request)
    name = " ".join((body.name or "").split())
    if not name:
        raise ApiError(400, "err.company_name")
    cid = companies.create(name, body.siret, body.aliases, body.activity, copy_from=db.company_id())
    with db.session() as con:
        _audit(con, request, "company.create", "company", cid, name=name)
    return _company_out(companies.get(cid))


@app.put("/api/entreprises/{cid}")
def update_company(cid: int, body: CompanyIn, request: Request):
    _need_admin(request)
    if not companies.get(cid):
        raise ApiError(404, "err.company_not_found")
    if body.name is not None and not " ".join(body.name.split()):
        raise ApiError(400, "err.company_name")
    c = companies.update(cid, body.name, body.siret, body.aliases)
    with db.session() as con:
        _audit(con, request, "company.update", "company", cid, name=c["name"], siret=c["siret"], aliases=c["aliases"])
    return _company_out(c)


@app.delete("/api/entreprises/{cid}")
def delete_company(cid: int, request: Request):
    _need_admin(request)
    c = companies.get(cid)
    if not c:
        raise ApiError(404, "err.company_not_found")
    if cid == db.MAIN:
        raise ApiError(400, "err.company_main")
    kept = companies.delete(cid)
    with db.session(db.MAIN) as con:
        _audit(con, request, "company.delete", "company", cid, name=c["name"], kept=kept)
    return {"ok": True}


@app.get("/api/entreprises/ensemble")
def companies_overview(request: Request):
    """« Toutes les entreprises » : les chiffres de chaque entreprise du compte, et leur total."""
    u = _me(request)
    rows = []
    for c in companies.listing(ids=u["companies"]):
        with db.use(c["id"]), db.session() as con:
            me = auth.load_user(con, u["id"])
            scope = ("0", []) if not auth.has(me, "docs.view") else auth.doc_scope(me)
            sup = None if me["suppliers"] is None else [int(x) for x in me["suppliers"]]
            rows.append({**companies.overview_row(c["id"], engine.dashboard(con, scope, sup)), "name": c["name"]})
    return _shape(request, {"entreprises": rows, "total": companies.overview_total(rows)})


def _visible_supplier_ids(con, request: Request) -> list | None:
    u = _me(request)
    return None if u["suppliers"] is None else [int(x) for x in u["suppliers"]]


@app.get("/api/dashboard")
def get_dashboard(request: Request):
    with db.session() as con:
        return _shape(request, engine.dashboard(con, _scope(request), _visible_supplier_ids(con, request)))


@app.get("/api/backup")
def backup_plain(request: Request):
    """Copie complète de la base (sauvegarde) : administrateurs seulement."""
    _need_admin(request)
    with db.session() as con:
        _audit(con, request, "backup")
    ids = db.company_ids()
    with tempfile.TemporaryDirectory() as tmp:
        files = []
        for cid in ids:
            dst = Path(tmp) / (config.DB_PATH.name if cid == db.MAIN else f"entreprises/{cid}.sqlite3")
            dst.parent.mkdir(parents=True, exist_ok=True)
            src = sqlite3.connect(db.company_db(cid))
            out = sqlite3.connect(dst)
            src.backup(out)
            out.close()
            src.close()
            files.append(dst)
        if len(files) == 1:
            return Response(files[0].read_bytes(), media_type="application/octet-stream",
                            headers={"Content-Disposition": f'attachment; filename="sauvegarde-{config.slug()}.sqlite3"'})
        import zipfile
        zp = Path(tmp) / "sauvegarde.zip"
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
            for f in files:
                z.write(f, f.relative_to(tmp).as_posix())
        data = zp.read_bytes()
    # plusieurs entreprises : la base principale et le dossier « entreprises », à remettre dans le dossier des données
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="sauvegarde-{config.slug()}.zip"'})


def _work_dir() -> Path:
    """Dossier de travail des sauvegardes, dans le dossier des données (pas dans /tmp : sur un Raspberry Pi, /tmp
    est souvent en mémoire et trop petit pour les documents)."""
    base = config.DATA_DIR / ".travail-sauvegarde"
    base.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(dir=base))


@app.post("/api/backup/chiffree")
def backup_encrypted(request: Request, password: str = Form(...)):
    """Sauvegarde complète chiffrée par mot de passe (bases de toutes les entreprises, documents d'origine, clé des
    mails) : administrateurs seulement. Le mot de passe n'est gardé nulle part."""
    _need_admin(request)
    work = _work_dir()
    try:
        out, manifest = backup.create(password, work)
    except backup.BackupError as e:
        shutil.rmtree(work, ignore_errors=True)
        raise ApiError(400, e.key, **e.params) from None
    except Exception:
        shutil.rmtree(work, ignore_errors=True)
        raise
    with db.session() as con:
        _audit(con, request, "backup.encrypted", documents=manifest["documents"],
               companies=len(manifest["companies"]), size=out.stat().st_size)
    from starlette.background import BackgroundTask
    return FileResponse(out, media_type="application/octet-stream", filename=out.name,
                        background=BackgroundTask(shutil.rmtree, work, True))


@app.post("/api/backup/restaurer")
def backup_restore(request: Request, file: UploadFile = File(...), password: str = Form(...)):
    """Remet les données d'une sauvegarde chiffrée. Tout est déchiffré et contrôlé d'abord ; les données actuelles
    sont gardées dans le dossier « avant-restauration »."""
    u = _need_admin(request)
    work = _work_dir()
    try:
        enc = work / "sauvegarde.vdfbak"
        with enc.open("wb") as f:
            shutil.copyfileobj(file.file, f, 1 << 20)
        try:
            r = backup.restore(enc, password, work)
        except backup.BackupError as e:
            raise ApiError(400, e.key, **e.params) from None
    finally:
        shutil.rmtree(work, ignore_errors=True)
    # le journal restauré garde la trace de la restauration
    with db.session(db.MAIN) as con:
        auth.audit(con, None, "backup.restore", ip=_ip(request), username=u["username"], backup_date=r["created_at"],
                   documents=r["documents"], kept=r["kept"])
    for cid in db.company_ids():  # règles de rapprochement de cette version
        with db.use(cid), db.session() as con:
            _apply_activity(con)
            if db.get_settings(con).get("match_version") != engine.MATCH_VERSION:
                engine.verify_all(con)
                con.execute("INSERT OR REPLACE INTO main.settings(key, value) VALUES ('match_version', ?)",
                            (engine.MATCH_VERSION,))
    request.session.clear()  # les comptes sont ceux de la sauvegarde : on se reconnecte
    return {"ok": True, **r}


# ====================================================================== connexion sécurisée (HTTPS)

class HttpsIn(BaseModel):
    active: Optional[bool] = None
    add_host: bool = False


def _https_info(request: Request) -> dict:
    out = tls.info(request.headers.get("host"))
    out["secure"] = request.url.scheme == "https"
    out["port"] = config.PORT
    return out


@app.get("/api/https")
def https_get(request: Request):
    _need_admin(request)
    return _https_info(request)


@app.put("/api/https")
def https_set(body: HttpsIn, request: Request):
    """Active ou désactive la connexion sécurisée (au prochain lancement) ; ajoute l'adresse utilisée en ce moment
    au certificat. Le certificat est préparé tout de suite : on peut l'installer sur les appareils avant de
    redémarrer."""
    _need_admin(request)
    host = tls.clean_name(request.headers.get("host") or "")
    try:
        if body.active is not None:
            tls.choose(body.active)
        added = None
        if (body.add_host or body.active) and host and host not in ("localhost", "127.0.0.1", "::1"):
            added = tls.add_name(host)
        changed = tls.ensure_auto() if tls.setting()[0] == "auto" else {}
    except tls.TLSError as e:
        raise ApiError(409 if e.key == "err.https_env" else 400, e.key, **e.params) from None
    with db.session() as con:
        if body.active is not None:
            _audit(con, request, "https.on" if body.active else "https.off")
        if added:
            _audit(con, request, "https.host", host=added)
    return {**_https_info(request), "ca_changed": bool(changed.get("ca_changed"))}


@app.get("/api/https/certificat")
def https_ca():
    p = tls.ca_file()
    if not p:
        raise ApiError(404, "err.not_found")
    return FileResponse(p, media_type="application/x-x509-ca-cert", filename=f"{config.slug()}-autorite.crt")


def _ocr_opts(con) -> dict:
    st = db.get_settings(con)
    langs = [c.strip() for c in (st.get("ocr_langs") or "").split(",") if c.strip()]
    try:
        psm = int(float(st.get("ocr_psm") or 6))
    except ValueError:
        psm = 6
    return {"langs": langs or None, "psm": psm}


# ====================================================================== fournisseurs

class SupplierIn(BaseModel):
    name: str
    siret: Optional[str] = None
    aliases: Optional[str] = None
    notes: Optional[str] = None
    currency: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None


def _cur(c: str | None) -> str | None:
    c = (c or "").strip().upper()
    return c if re.fullmatch(r"[A-Z]{3}", c) else None


def _supplier_or_404(con, sid: int) -> dict:
    s = db.row(con.execute("SELECT * FROM suppliers WHERE id = ?", (sid,)))
    if not s:
        raise ApiError(404, "err.supplier_not_found")
    return s


@app.get("/api/suppliers")
def list_suppliers(request: Request):
    sc, sp = _scope(request)
    ids = _visible_supplier_ids(None, request)
    w, wp = "", []
    if ids is not None:
        w, wp = f"WHERE s.id IN ({','.join('?' * len(ids)) or 'NULL'})", ids
    with db.session() as con:
        return db.rows(con.execute(
            f"""SELECT s.*, (SELECT COUNT(*) FROM price_items p WHERE p.supplier_id = s.id) AS nb_prix,
                      (SELECT COUNT(*) FROM price_items p WHERE p.supplier_id = s.id AND p.to_confirm = 1) AS nb_a_confirmer,
                      (SELECT COUNT(*) FROM documents d WHERE d.supplier_id = s.id AND {sc}) AS nb_documents
               FROM suppliers s {w} ORDER BY s.name""", (*sp, *wp)))


def _clean_siret(s: str | None) -> str | None:
    if not s:
        return None
    d = re.sub(r"\D", "", s)
    return d or None


def _add_to_my_suppliers(con, request: Request, sid: int) -> None:
    """Un compte limité à certains fournisseurs garde la vue sur ceux qu'il crée."""
    u = _me(request)
    if u and u["suppliers"] is not None and sid not in u["suppliers"]:
        u["suppliers"] = [*u["suppliers"], sid]
        con.execute("UPDATE users SET suppliers = ? WHERE id = ?", (json.dumps(u["suppliers"]), u["id"]))


@app.post("/api/suppliers")
def create_supplier(body: SupplierIn, request: Request):
    _need(request, "suppliers.edit")
    name = body.name.strip()
    if not name:
        raise ApiError(400, "err.name_required")
    with db.session() as con:
        cur = con.execute(
            """INSERT INTO suppliers(name, name_norm, siret, aliases, notes, currency, email, address, created_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (name, norm_text(name), _clean_siret(body.siret), body.aliases, body.notes, _cur(body.currency),
             _email_in(body.email), (body.address or "").strip() or None, db.now()))
        _add_to_my_suppliers(con, request, cur.lastrowid)
        _audit(con, request, "supplier.create", "supplier", cur.lastrowid, name=name)
        return _supplier_or_404(con, cur.lastrowid)


@app.put("/api/suppliers/{sid}")
def update_supplier(sid: int, body: SupplierIn, request: Request):
    _need(request, "suppliers.edit")
    _need_supplier(request, sid)
    with db.session() as con:
        _supplier_or_404(con, sid)
        con.execute("""UPDATE suppliers SET name=?, name_norm=?, siret=?, aliases=?, notes=?, currency=?, email=?, address=?
                       WHERE id=?""",
                    (body.name.strip(), norm_text(body.name), _clean_siret(body.siret), body.aliases, body.notes,
                     _cur(body.currency), _email_in(body.email), (body.address or "").strip() or None, sid))
        _audit(con, request, "supplier.update", "supplier", sid, name=body.name.strip())
        return _supplier_or_404(con, sid)


@app.delete("/api/suppliers/{sid}")
def delete_supplier(sid: int, request: Request):
    _need(request, "suppliers.edit")
    _need_supplier(request, sid)
    with db.session() as con:
        s0 = _supplier_or_404(con, sid)
        con.execute("DELETE FROM suppliers WHERE id = ?", (sid,))
        _audit(con, request, "supplier.delete", "supplier", sid, name=s0["name"])
        return {"ok": True}


def detect_supplier(con, parsed: dict) -> tuple[int | None, list[str]]:
    """Fournisseur d'un document : (id, noms en concurrence). Le SIRET/SIREN décide d'abord. Sinon le nom (ou un
    autre nom du fournisseur) cherché dans le document ; si plusieurs fournisseurs y sont cités (une marque dans une
    ligne, par exemple), on ne choisit pas au hasard : on demande lequel, sauf si un seul figure dans le nom lu en
    en-tête."""
    sups = db.rows(con.execute("SELECT * FROM suppliers"))
    siret = _clean_siret(parsed.get("supplier_siret"))
    if siret and len(siret) >= 9:
        for s in sups:
            if s["siret"] and s["siret"][:9] == siret[:9]:
                return s["id"], []
    head = " " + norm_text(parsed.get("supplier_name")) + " "
    hay = " " + norm_text(" ".join(filter(None, [parsed.get("supplier_name"), (parsed.get("text") or "")[:4000]]))) + " "
    found: dict[int, list[str]] = {}
    for s in sups:
        keys = [s["name_norm"]] + [norm_text(a) for a in (s["aliases"] or "").split(",")]
        keys = [k for k in keys if len(k) >= 3]
        if any(f" {k} " in hay for k in keys):
            found[s["id"]] = keys
    if len(found) == 1:
        return next(iter(found)), []
    if len(found) > 1:
        in_head = [sid for sid, keys in found.items() if any(f" {k} " in head for k in keys)]
        if len(in_head) == 1:
            return in_head[0], []
        names = {s["id"]: s["name"] for s in sups}
        return None, sorted(names[sid] for sid in found)
    return None, []


# ====================================================================== listes de prix

class PriceIn(BaseModel):
    reference: Optional[str] = None
    designation: Optional[str] = None
    unit: Optional[str] = None
    price: float
    valid_from: Optional[str] = None
    to_confirm: Optional[bool] = False


def _insert_price(con, sid: int, it: dict, source: str, to_confirm: bool = False) -> int:
    t = db.now()
    cur = con.execute(
        """INSERT INTO price_items(supplier_id, reference, ref_norm, designation, desig_norm, unit, unit_norm, price,
           valid_from, source, to_confirm, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (sid, it.get("reference"), norm_ref(it.get("reference")), it.get("designation"), norm_text(it.get("designation")),
         it.get("unit"), norm_unit(it.get("unit")), float(it["price"]), parse_date(it.get("valid_from")), source,
         1 if to_confirm else 0, t, t))
    return cur.lastrowid


@app.get("/api/suppliers/{sid}/prices")
def list_prices(sid: int, request: Request, q: str = "", limit: int = 200, offset: int = 0, a_confirmer: bool = False):
    _need(request, "prices.view")
    _need_supplier(request, sid)
    with db.session() as con:
        _supplier_or_404(con, sid)
        where, params = "WHERE supplier_id = ?", [sid]
        if q.strip():
            where += " AND (ref_norm LIKE ? OR desig_norm LIKE ?)"
            params += [f"%{norm_ref(q)}%", f"%{norm_text(q)}%"]
        if a_confirmer:
            where += " AND to_confirm = 1"
        total = con.execute(f"SELECT COUNT(*) FROM price_items {where}", params).fetchone()[0]
        items = db.rows(con.execute(
            f"SELECT * FROM price_items {where} ORDER BY designation COLLATE NOCASE, valid_from LIMIT ? OFFSET ?",
            params + [min(limit, 2000), offset]))
        return {"total": total, "items": items}


@app.post("/api/suppliers/{sid}/prices")
def add_price(sid: int, body: PriceIn, request: Request):
    _need(request, "prices.edit")
    _need_supplier(request, sid)
    if not (body.reference or body.designation):
        raise ApiError(400, "err.ref_or_des")
    with db.session() as con:
        _supplier_or_404(con, sid)
        pid = _insert_price(con, sid, body.model_dump(), "manuel", bool(body.to_confirm))
        _audit(con, request, "price.create", "price", pid, supplier_id=sid, reference=body.reference,
               designation=body.designation, price=body.price)
        n = engine.verify_supplier_documents(con, sid)
        return {"id": pid, "reverifies": n}


@app.put("/api/prices/{pid}")
def update_price(pid: int, body: PriceIn, request: Request):
    _need(request, "prices.edit")
    with db.session() as con:
        it = db.row(con.execute("SELECT * FROM price_items WHERE id = ?", (pid,)))
        if not it or not auth.supplier_ok(_me(request), it["supplier_id"]):
            raise ApiError(404, "err.item_not_found")
        _audit(con, request, "price.update", "price", pid, supplier_id=it["supplier_id"],
               reference=body.reference, designation=body.designation, before=it["price"], price=body.price)
        con.execute(
            """UPDATE price_items SET reference=?, ref_norm=?, designation=?, desig_norm=?, unit=?, unit_norm=?, price=?,
               valid_from=?, to_confirm=?, updated_at=? WHERE id=?""",
            (body.reference, norm_ref(body.reference), body.designation, norm_text(body.designation), body.unit,
             norm_unit(body.unit), body.price, parse_date(body.valid_from), 1 if body.to_confirm else 0, db.now(), pid))
        n = engine.verify_supplier_documents(con, it["supplier_id"])
        return {"ok": True, "reverifies": n}


@app.delete("/api/prices/{pid}")
def delete_price(pid: int, request: Request):
    _need(request, "prices.edit")
    with db.session() as con:
        it = db.row(con.execute("SELECT * FROM price_items WHERE id = ?", (pid,)))
        if not it or not auth.supplier_ok(_me(request), it["supplier_id"]):
            raise ApiError(404, "err.item_not_found")
        _audit(con, request, "price.delete", "price", pid, supplier_id=it["supplier_id"], reference=it["reference"],
               designation=it["designation"], price=it["price"])
        con.execute("UPDATE doc_lines SET forced_item_id = NULL WHERE forced_item_id = ?", (pid,))
        con.execute("DELETE FROM price_items WHERE id = ?", (pid,))
        engine.verify_supplier_documents(con, it["supplier_id"])
        return {"ok": True}


def _save_upload(f: UploadFile) -> tuple[Path, str]:
    config.ensure_dirs()
    name = Path(f.filename or "fichier").name
    safe = re.sub(r"[^\w.\-]+", "_", name)[-120:]
    stored = f"{uuid.uuid4().hex[:12]}_{safe}"
    dest = config.FILES_DIR / stored
    with dest.open("wb") as out:
        shutil.copyfileobj(f.file, out)
    return dest, stored


@app.post("/api/suppliers/{sid}/prices/import")
def import_prices(sid: int, request: Request, file: UploadFile = File(...), mode: str = Form("maj"),
                  valid_from: str = Form("")):
    """mode = 'maj' (ajoute et met à jour) ou 'remplacer' (vide la liste avant import)."""
    _need(request, "prices.edit")
    _need_supplier(request, sid)
    with db.session() as con:
        _supplier_or_404(con, sid)
    path, stored = _save_upload(file)
    with db.session() as con:
        opts = _ocr_opts(con)
    try:
        items, meta = parsers.parse_price_list(path, opts)
    except MsgError as e:
        raise ApiError(400, e.key, **e.params) from e
    except Exception as e:  # noqa: BLE001
        raise ApiError(400, "err.read_failed", detail=str(e)) from e
    if not items:
        raise ApiError(400, "err.no_prices")
    vf = parse_date(valid_from) if valid_from else None
    added = updated = unchanged = 0
    with db.session() as con:
        if mode == "remplacer":
            con.execute("UPDATE doc_lines SET forced_item_id = NULL WHERE forced_item_id IN "
                        "(SELECT id FROM price_items WHERE supplier_id = ?)", (sid,))
            con.execute("DELETE FROM price_items WHERE supplier_id = ?", (sid,))
        existing = db.rows(con.execute("SELECT * FROM price_items WHERE supplier_id = ?", (sid,)))
        by_key = {}
        for e in existing:
            by_key[(e["ref_norm"] or "D:" + e["desig_norm"], e["valid_from"] or "")] = e
        for it in items:
            it_vf = it.get("valid_from") or vf
            key = (norm_ref(it.get("reference")) or "D:" + norm_text(it.get("designation")), it_vf or "")
            cur = by_key.get(key)
            if cur:
                if abs(cur["price"] - it["price"]) < 1e-9 and not cur["to_confirm"]:
                    unchanged += 1
                    continue
                con.execute("""UPDATE price_items SET price=?, designation=COALESCE(?, designation), desig_norm=?,
                               unit=COALESCE(?, unit), unit_norm=?, to_confirm=0, source=?, updated_at=? WHERE id=?""",
                            (it["price"], it.get("designation"), norm_text(it.get("designation") or cur["designation"]),
                             it.get("unit"), norm_unit(it.get("unit") or cur["unit"]), f"import {file.filename}",
                             db.now(), cur["id"]))
                updated += 1
            else:
                _insert_price(con, sid, {**it, "valid_from": it_vf}, f"import {file.filename}")
                by_key[key] = {"price": it["price"], "to_confirm": 0, "id": None}
                added += 1
        n = engine.verify_supplier_documents(con, sid)
        _audit(con, request, "price.import", "supplier", sid, file=file.filename, mode=mode, read=len(items),
               added=added, updated=updated)
    return {"lus": len(items), "ajoutes": added, "mis_a_jour": updated, "inchanges": unchanged,
            "colonnes": meta.get("columns"), "ignores": meta.get("skipped", 0), "reverifies": n}


@app.get("/api/suppliers/{sid}/prices.xlsx")
def export_prices(sid: int, request: Request):
    _need(request, "prices.view", "exports")
    _need_supplier(request, sid)
    with db.session() as con:
        s = _supplier_or_404(con, sid)
        items = db.rows(con.execute("SELECT * FROM price_items WHERE supplier_id = ? ORDER BY designation", (sid,)))
    data = reports.price_list_export(items, s["name"], i18n.lang_from(request), s.get("currency"))
    return _xlsx(data, f"liste-de-prix-{_slug(s['name'])}.xlsx")


# ====================================================================== documents (factures, avoirs, devis)

class DocIn(BaseModel):
    currency: Optional[str] = None
    supplier_id: Optional[int] = None
    doc_type: Optional[str] = None
    number: Optional[str] = None
    doc_date: Optional[str] = None
    chantier: Optional[str] = None


class LineIn(BaseModel):
    reference: Optional[str] = None
    designation: Optional[str] = None
    quantity: Optional[float] = None
    unit: Optional[str] = None
    unit_price: Optional[float] = None
    amount: Optional[float] = None
    ignored: Optional[bool] = None
    forced_item_id: Optional[int] = None


def _doc_or_404(con, did: int) -> dict:
    d = engine.document_with_lines(con, did)
    if not d:
        raise ApiError(404, "err.doc_not_found")
    return d


_PAGED_FORMATS = ("PDF", "PDF scanné (OCR)", "Image (OCR)")


def _line_key(ln: dict) -> tuple:
    q, a = ln.get("quantity"), ln.get("amount")
    return (norm_ref(ln.get("reference")) or norm_text(ln.get("designation")),
            None if q is None else round(float(q), 3), None if a is None else round(float(a), 2))


def _is_other_page(con, did: int, p: dict) -> bool:
    """Même numéro de document, mais contenu différent : c'est une autre page d'un PDF ou d'une photo."""
    if p.get("source_format") not in _PAGED_FORMATS:
        return False
    have = {_line_key(r) for r in db.rows(con.execute("SELECT * FROM doc_lines WHERE document_id = ?", (did,)))}
    new = [_line_key(ln) for ln in p.get("lines") or []]
    if not new:
        row = con.execute("SELECT total_ht_doc FROM documents WHERE id = ?", (did,)).fetchone()
        return p.get("total_ht") is not None and (row[0] is None or abs(row[0] - p["total_ht"]) > 0.005)
    return sum(1 for k in new if k in have) < len(new) / 2


def _append_page(con, did: int, p: dict, file_name: str | None, stored: str | None = None) -> None:
    n0 = con.execute("SELECT COALESCE(MAX(line_no), 0) FROM doc_lines WHERE document_id = ?", (did,)).fetchone()[0]
    for i, ln in enumerate(p["lines"], n0 + 1):
        con.execute(
            """INSERT INTO doc_lines(document_id, line_no, reference, designation, quantity, unit, unit_price, amount,
               ocr_conf) VALUES (?,?,?,?,?,?,?,?,?)""",
            (did, i, ln.get("reference"), ln.get("designation"), ln.get("quantity"), ln.get("unit"),
             ln.get("unit_price"), ln.get("amount"), ln.get("ocr_conf")))
    row = db.rows(con.execute("SELECT * FROM documents WHERE id = ?", (did,)))[0]
    warnings = json.loads(row["warnings"] or "[]")
    warnings = [w for w in warnings if not (isinstance(w, dict) and w.get("k") in ("w.total_mismatch", "w.no_lines"))]
    warnings.append(msg("w.page_added", file=file_name or "", n=len(p["lines"])))
    raw = "\n\f\n".join(x for x in (row["raw_text"], p.get("raw_text")) if x)
    extra = json.loads(row.get("extra_files") or "[]")
    if stored:
        extra.append({"stored": stored, "name": file_name})
    con.execute("""UPDATE documents SET total_ht_doc = COALESCE(?, total_ht_doc), chantier = COALESCE(chantier, ?),
                   chantier_norm = COALESCE(chantier_norm, ?), doc_date = COALESCE(doc_date, ?), raw_text = ?,
                   warnings = ?, extra_files = ?, updated_at = ? WHERE id = ?""",
                (p.get("total_ht"), p.get("chantier"), norm_text(p.get("chantier")) or None, p.get("date"), raw,
                 json.dumps(warnings, ensure_ascii=False), json.dumps(extra, ensure_ascii=False) if extra else None,
                 db.now(), did))


@app.post("/api/documents/import")
def import_documents(request: Request, file: UploadFile = File(...), supplier_id: str = Form(""),
                     doc_type: str = Form(""), chantier: str = Form(""), page_of: str = Form("")):
    """page_of : numéro interne d'un document déjà importé dont ce fichier est la page suivante
    (facture papier photographiée page par page avec le téléphone)."""
    u = _need(request, "docs.import")
    if supplier_id.strip().isdigit():
        _need_supplier(request, int(supplier_id))
    if page_of.strip():
        if not page_of.strip().isdigit():
            raise ApiError(400, "err.doc_not_found")
        with db.session() as con:
            target = _visible_doc(con, request, int(page_of))
        if not auth.has(u, "docs.edit") and target.get("created_by") != u["id"]:
            raise ApiError(403, "err.forbidden")
    path, stored = _save_upload(file)
    if page_of.strip():
        return _shape(request, add_page(int(page_of), path, file.filename, u, _ip(request)))
    out = import_saved(path, stored, file.filename, supplier_id, doc_type, chantier, user=u, ip=_ip(request))
    return _shape(request, out)


def add_page(did: int, path: Path, file_name: str | None, user: dict | None, ip: str | None) -> dict:
    with db.session() as con:
        opts = _ocr_opts(con)
    try:
        parsed = parsers.parse_document(path, opts)
    except MsgError as e:
        raise ApiError(400, e.key, **e.params) from e
    except Exception as e:  # noqa: BLE001
        raise ApiError(400, "err.read_failed", detail=str(e)) from e
    lines = [ln for p in parsed for ln in p.get("lines") or []]
    page = {**(parsed[0] if parsed else {}), "lines": lines}
    page["raw_text"] = "\n\f\n".join(p.get("raw_text") or "" for p in parsed) or None
    with db.session() as con:
        _append_page(con, did, page, file_name, path.name)
        engine.verify_document(con, did)
        auth.audit(con, user, "doc.page_added", "document", did, ip=ip, file=file_name, via="photo")
        d = _doc_or_404(con, did)
    return {"documents": [{"id": did, "doublon": False, "page_ajoutee": True, "number": d["number"],
                           "supplier_name": d["supplier_name"], "currency": d["currency"], "chantier": d["chantier"],
                           "summary": d["summary"], "nouveau_fournisseur": False}]}


def import_saved(path: Path, stored: str, file_name: str | None, supplier_id: str = "", doc_type: str = "",
                 chantier: str = "", user: dict | None = None, ip: str | None = None, via: str = "manuel") -> dict:
    """Lit un fichier déjà rangé dans le dossier des fichiers et enregistre ses documents (import manuel,
    boîte mail, dossier surveillé). user : compte qui importe (None : import automatique)."""
    with db.session() as con:
        opts = _ocr_opts(con)
    try:
        parsed_docs = parsers.parse_document(path, opts)
    except MsgError as e:
        raise ApiError(400, e.key, **e.params) from e
    except Exception as e:  # noqa: BLE001
        raise ApiError(400, "err.read_failed", detail=str(e)) from e
    if not parsed_docs:
        raise ApiError(400, "err.no_docs")
    results = []
    several = len(db.company_ids()) > 1
    with db.session() as con:
        for p in parsed_docs:
            warnings = list(p.get("warnings") or [])
            owner = _owner_check(p, user) if several else None
            if owner and owner.get("other"):
                warnings.append(msg("w.other_company", name=owner["other"]["name"], id=owner["other"]["id"]))
            elif owner and owner.get("not_found"):
                warnings.append(msg("w.company_not_found", name=owner["current"]))
            rivals: list[str] = []
            if supplier_id.strip().isdigit():
                sid = int(supplier_id)
            else:
                sid, rivals = detect_supplier(con, p)
            created_supplier = False
            if not sid and not rivals and p.get("supplier_name") and p.get("source_format") in ("Factur-X / CII", "UBL"):
                cur = con.execute(
                    "INSERT INTO suppliers(name, name_norm, siret, currency, created_at) VALUES (?,?,?,?,?)",
                    (p["supplier_name"], norm_text(p["supplier_name"]), _clean_siret(p.get("supplier_siret")),
                     _cur(p.get("currency")), db.now()))
                sid, created_supplier = cur.lastrowid, True
                warnings.append(msg("w.new_supplier", name=p["supplier_name"]))
            if not sid:
                warnings.append(msg("w.supplier_ambiguous", names=", ".join(rivals)) if rivals
                                else msg("w.supplier_unknown"))
            dtype = doc_type if doc_type in ("facture", "avoir", "devis") else p.get("doc_type") or "facture"
            if p.get("number") and sid:
                dup = con.execute("SELECT id FROM documents WHERE supplier_id = ? AND number = ? AND doc_type = ?",
                                  (sid, p["number"], dtype)).fetchone()
                if dup and not auth.can_see_document(con, user, dup[0]):
                    results.append({"id": None, "doublon": True, "number": p["number"]})
                    continue
                if dup:
                    if _is_other_page(con, dup[0], p):
                        # facture papier photographiée page par page : la page s'ajoute au même document
                        _append_page(con, dup[0], p, file_name, stored)
                        engine.verify_document(con, dup[0])
                        auth.audit(con, user, "doc.page_added", "document", dup[0], ip=ip, file=file_name, via=via,
                                   number=p.get("number"))
                        d = _doc_or_404(con, dup[0])
                        results.append({"id": dup[0], "doublon": False, "page_ajoutee": True, "number": d["number"],
                                        "supplier_name": d["supplier_name"], "currency": d["currency"],
                                        "chantier": d["chantier"], "summary": d["summary"],
                                        "nouveau_fournisseur": False})
                    else:
                        results.append({"id": dup[0], "doublon": True, "number": p["number"]})
                    continue
            ch = chantier.strip() or p.get("chantier")
            currency = _cur(p.get("currency"))
            if sid:
                srow = con.execute("SELECT currency FROM suppliers WHERE id = ?", (sid,)).fetchone()
                if srow and not srow[0] and currency:
                    con.execute("UPDATE suppliers SET currency = ? WHERE id = ?", (currency, sid))
                currency = currency or (srow[0] if srow else None)
            t = db.now()
            cur = con.execute(
                """INSERT INTO documents(supplier_id, doc_type, number, doc_date, chantier, chantier_norm, total_ht_doc,
                   file_name, stored_name, source_format, warnings, raw_text, ocr_conf, currency, created_by,
                   created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (sid, dtype, p.get("number"), p.get("date"), ch, norm_text(ch) or None, p.get("total_ht"),
                 file_name, stored, p.get("source_format"), json.dumps(warnings, ensure_ascii=False),
                 p.get("raw_text"), p.get("ocr_conf"), currency, user["id"] if user else None, t, t))
            did = cur.lastrowid
            auth.audit(con, user, "doc.import", "document", did, ip=ip, file=file_name, via=via, doc_type=dtype,
                       number=p.get("number"), supplier_id=sid, chantier=ch)
            for i, ln in enumerate(p["lines"], 1):
                con.execute(
                    """INSERT INTO doc_lines(document_id, line_no, reference, designation, quantity, unit, unit_price, amount,
                       ocr_conf) VALUES (?,?,?,?,?,?,?,?,?)""",
                    (did, i, ln.get("reference"), ln.get("designation"), ln.get("quantity"), ln.get("unit"),
                     ln.get("unit_price"), ln.get("amount"), ln.get("ocr_conf")))
            engine.verify_document(con, did)
            d = _doc_or_404(con, did)
            results.append({"id": did, "doublon": False, "number": d["number"], "supplier_name": d["supplier_name"],
                            "currency": d["currency"],
                            "chantier": d["chantier"], "summary": d["summary"], "nouveau_fournisseur": created_supplier,
                            "autre_entreprise": (owner or {}).get("other")})
    return {"documents": results}


def _owner_check(p: dict, user: dict | None) -> dict:
    """Document adressé à une autre entreprise de l'application que celle ouverte ?"""
    text = "\n".join(x for x in (p.get("raw_text"), p.get("text")) if x)
    r = companies.check_owner(db.company_id(), text, p.get("buyer_name"), p.get("buyer_siret"))
    cur = companies.get(db.company_id()) or {"name": ""}
    out: dict = {"current": cur["name"]}
    if r["others"] and not r["current_found"]:
        o = r["others"][0]
        out["other"] = {**o, "can_move": bool(user) and o["id"] in user["companies"] and auth.has(user, "docs.import")}
    elif r["known"] and not r["current_found"] and len(norm_text(text)) >= 80:
        out["not_found"] = True
    return out


@app.get("/api/documents")
def list_documents(request: Request, supplier_id: Optional[int] = None, chantier: Optional[str] = None,
                   etat: Optional[str] = None, doc_type: Optional[str] = None, q: Optional[str] = None,
                   suivi: Optional[str] = None):
    _need(request, "docs.view")
    where, params = [], []
    if supplier_id:
        where.append("d.supplier_id = ?")
        params.append(supplier_id)
    if chantier is not None:
        where.append("COALESCE(d.chantier_norm, '') = ?")
        params.append(chantier)
    if doc_type:
        where.append("d.doc_type = ?")
        params.append(doc_type)
    if q:
        where.append("(d.number LIKE ? OR d.chantier LIKE ? OR d.file_name LIKE ?)")
        params += [f"%{q}%"] * 3
    if suivi == "en_cours":
        where.append("d.claim_status IN ('a_reclamer', 'reclame')")
    elif suivi == "non_paye":
        where.append("d.doc_type = 'facture' AND d.paid = 0")
    elif suivi:
        where.append("d.claim_status = ?")
        params.append(suivi)
    w = ("WHERE " + " AND ".join(where)) if where else ""
    with db.session() as con:
        docs = engine.list_documents(con, w, tuple(params), _scope(request))
    if etat:
        docs = [d for d in docs if d["summary"]["etat"] == etat]
    for d in docs:
        d.pop("raw_text", None)
    return _shape(request, docs)


@app.get("/api/documents/{did}")
def get_document(did: int, request: Request):
    _need(request, "docs.view")
    with db.session() as con:
        return _shape(request, _with_access(con, request, _visible_doc(con, request, did)))


@app.put("/api/documents/{did}")
def update_document(did: int, body: DocIn, request: Request):
    _need(request, "docs.edit")
    with db.session() as con:
        d = _visible_doc(con, request, did)
        data = body.model_dump(exclude_unset=True)
        if "supplier_id" in data and data["supplier_id"]:
            _need_supplier(request, data["supplier_id"])
        if "chantier" in data and not auth.chantier_ok(_me(request), norm_text(data["chantier"])):
            raise ApiError(403, "err.chantier_not_allowed")
        if "doc_type" in data and data["doc_type"] not in ("facture", "avoir", "devis"):
            raise ApiError(400, "err.doc_type")
        if "doc_date" in data:
            data["doc_date"] = parse_date(data["doc_date"])
        if "chantier" in data:
            data["chantier"] = (data["chantier"] or "").strip() or None
            data["chantier_norm"] = norm_text(data["chantier"]) or None
        if data.get("supplier_id") == 0:
            data["supplier_id"] = None
        if "currency" in data:
            data["currency"] = _cur(data["currency"])
        if data:
            sets = ", ".join(f"{k} = ?" for k in data)
            con.execute(f"UPDATE documents SET {sets} WHERE id = ?", (*data.values(), did))
        if "supplier_id" in data and d["warnings"]:
            w = [x for x in d["warnings"] if not (isinstance(x, dict) and x.get("k") == "w.supplier_unknown")
                 and not (isinstance(x, str) and x.startswith("Fournisseur non reconnu"))]
            con.execute("UPDATE documents SET warnings = ? WHERE id = ?", (json.dumps(w, ensure_ascii=False), did))
        engine.verify_document(con, did)
        if data:
            _audit(con, request, "doc.update", "document", did, number=d["number"], **data)
        return _shape(request, _with_access(con, request, _doc_or_404(con, did)))


class AccessIn(BaseModel):
    confidential: bool
    user_ids: list[int] = []


@app.put("/api/documents/{did}/acces")
def set_document_access(did: int, body: AccessIn, request: Request):
    """Document confidentiel : visible seulement de son auteur, des personnes choisies et des administrateurs."""
    u = _need(request, "docs.view")
    with db.session() as con:
        d = _visible_doc(con, request, did)
        if not _can_set_access(u, d):
            raise ApiError(403, "err.forbidden")
        ids = set(body.user_ids) if body.confidential else set()
        if body.confidential and not u["is_admin"]:
            ids.add(u["id"])  # on ne se retire pas soi-même la vue sur le document
        valid = {r[0] for r in con.execute("SELECT id FROM users")}
        con.execute("UPDATE documents SET confidential = ? WHERE id = ?", (1 if body.confidential else 0, did))
        con.execute("DELETE FROM doc_access WHERE document_id = ?", (did,))
        for uid in sorted(ids & valid):
            con.execute("INSERT INTO doc_access(document_id, user_id) VALUES (?, ?)", (did, uid))
        _audit(con, request, "doc.access", "document", did, number=d["number"], confidential=body.confidential,
               users=sorted(ids & valid))
        return _shape(request, _with_access(con, request, _doc_or_404(con, did)))


CLAIM_STATUSES = ("", "a_reclamer", "reclame", "obtenu", "abandonne")


class FollowIn(BaseModel):
    claim_status: Optional[str] = None
    claim_note: Optional[str] = None
    paid: Optional[bool] = None
    paid_date: Optional[str] = None


@app.put("/api/documents/{did}/suivi")
def set_document_follow_up(did: int, body: FollowIn, request: Request):
    """Suivi comptable : réclamation des écarts au fournisseur, facture payée."""
    _need(request, "claims.edit")
    with db.session() as con:
        d = _visible_doc(con, request, did)
        data = body.model_dump(exclude_unset=True)
        sets: dict = {}
        if "claim_status" in data:
            st = data["claim_status"] or ""
            if st not in CLAIM_STATUSES:
                raise ApiError(400, "err.claim_status")
            sets["claim_status"] = st or None
            if st != (d.get("claim_status") or ""):
                sets["claim_date"] = db.now()[:10] if st else None
        if "claim_note" in data:
            sets["claim_note"] = (data["claim_note"] or "").strip() or None
        if "paid" in data:
            sets["paid"] = 1 if data["paid"] else 0
            sets["paid_date"] = (parse_date(data.get("paid_date")) or db.now()[:10]) if data["paid"] else None
        elif "paid_date" in data and d.get("paid"):
            sets["paid_date"] = parse_date(data["paid_date"])
        if sets:
            con.execute(f"UPDATE documents SET {', '.join(k + ' = ?' for k in sets)} WHERE id = ?", (*sets.values(), did))
            _audit(con, request, "doc.follow_up", "document", did, number=d["number"], **sets)
        return _shape(request, _with_access(con, request, _doc_or_404(con, did)))


@app.delete("/api/documents/{did}")
def delete_document(did: int, request: Request):
    _need(request, "docs.delete")
    with db.session() as con:
        d = _visible_doc(con, request, did)
        extra = _extra_files(con, did)
        con.execute("DELETE FROM documents WHERE id = ?", (did,))
        _audit(con, request, "doc.delete", "document", did, number=d["number"], doc_type=d["doc_type"],
               supplier=d.get("supplier_name"), file=d.get("file_name"))
    if d.get("stored_name") and not _file_in_use(d["stored_name"]):
        (config.FILES_DIR / d["stored_name"]).unlink(missing_ok=True)
    for f in extra:
        name = Path(f.get("stored") or "x").name
        if not _file_in_use(name):
            (config.FILES_DIR / name).unlink(missing_ok=True)
    return {"ok": True}


def _file_in_use(stored: str) -> bool:
    """Fichier encore utilisé par un document, dans n'importe quelle entreprise (après un déplacement, par ex.)."""
    like = f'%"{stored}"%'
    for cid in db.company_ids():
        with db.session(cid) as con:
            if con.execute("SELECT 1 FROM main.documents WHERE stored_name = ? OR extra_files LIKE ? LIMIT 1",
                           (stored, like)).fetchone():
                return True
    return False


class MoveIn(BaseModel):
    company_id: int


@app.post("/api/documents/{did}/deplacer")
def move_document(did: int, body: MoveIn, request: Request):
    """Déplace un document dans une autre entreprise (facture adressée à une autre entreprise de l'application) :
    lignes, corrections et pages suivent ; le fournisseur est retrouvé là-bas (SIRET, puis nom) ou créé."""
    u = _need(request, "docs.import", "docs.delete")
    src_cid, dst_cid = db.company_id(), int(body.company_id)
    if dst_cid == src_cid or dst_cid not in u["companies"]:
        raise ApiError(404, "err.company_not_found")
    with db.session() as con:
        d = _visible_doc(con, request, did)
        doc = db.row(con.execute("SELECT * FROM documents WHERE id = ?", (did,)))
        lines = db.rows(con.execute("SELECT * FROM doc_lines WHERE document_id = ? ORDER BY line_no", (did,)))
        sup = db.row(con.execute("SELECT * FROM suppliers WHERE id = ?", (doc["supplier_id"],))) if doc["supplier_id"] else None
    dst = companies.get(dst_cid)
    with db.use(dst_cid), db.session() as con:
        _apply_activity(con)
        warnings = [w for w in json.loads(doc["warnings"] or "[]")
                    if not (isinstance(w, dict) and w.get("k") in ("w.other_company", "w.company_not_found"))]
        sid = None
        if sup:
            siret = _clean_siret(sup.get("siret"))
            row = con.execute("SELECT id FROM suppliers WHERE siret = ?", (siret,)).fetchone() if siret else None
            row = row or con.execute("SELECT id FROM suppliers WHERE name_norm = ?", (sup["name_norm"],)).fetchone()
            if row:
                sid = row[0]
            else:
                sid = con.execute(
                    """INSERT INTO suppliers(name, name_norm, siret, aliases, currency, email, address, created_at)
                       VALUES (?,?,?,?,?,?,?,?)""",
                    (sup["name"], sup["name_norm"], sup.get("siret"), sup.get("aliases"), sup.get("currency"),
                     sup.get("email"), sup.get("address"), db.now())).lastrowid
                warnings.append(msg("w.new_supplier", name=sup["name"]))
        else:  # fournisseur inconnu dans l'entreprise d'origine : peut-être connu dans celle-ci
            sid, _rivals = detect_supplier(con, {"text": doc.get("raw_text") or ""})
            if sid:
                warnings = [w for w in warnings if not (isinstance(w, dict) and w.get("k") == "w.supplier_unknown")]
        keep = ("doc_type", "number", "doc_date", "chantier", "chantier_norm", "total_ht_doc", "currency", "file_name",
                "stored_name", "source_format", "raw_text", "ocr_conf", "confidential", "claim_status", "claim_date",
                "claim_note", "paid", "paid_date", "extra_files")
        t = db.now()
        cols = ["supplier_id", "warnings", "created_by", "created_at", "updated_at", *keep]
        vals = [sid, json.dumps(warnings, ensure_ascii=False), doc["created_by"] or u["id"], doc["created_at"], t,
                *[doc.get(k) for k in keep]]
        new_id = con.execute(f"INSERT INTO documents({', '.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                             vals).lastrowid
        lcols = ("line_no", "reference", "designation", "quantity", "unit", "unit_price", "amount", "ignored", "ocr_conf",
                 "note")
        for ln in lines:
            con.execute(f"INSERT INTO doc_lines(document_id, {', '.join(lcols)}) VALUES (?, {','.join('?' * len(lcols))})",
                        (new_id, *[ln.get(k) for k in lcols]))
        engine.verify_document(con, new_id)
        _audit(con, request, "doc.moved_in", "document", new_id, from_company=src_cid, from_id=did,
               number=doc["number"])
    with db.session() as con:
        con.execute("DELETE FROM documents WHERE id = ?", (did,))
        _audit(con, request, "doc.moved_out", "document", did, to_company=dst_cid, to_id=new_id, number=d["number"],
               supplier=d.get("supplier_name"))
    return {"ok": True, "company": {"id": dst_cid, "name": dst["name"] if dst else ""}, "id": new_id}


def _extra_files(con, did: int) -> list[dict]:
    r = con.execute("SELECT extra_files FROM documents WHERE id = ?", (did,)).fetchone()
    return json.loads(r[0]) if r and r[0] else []


@app.get("/api/documents/{did}/fichier")
def document_file(did: int, request: Request, page: int = 1):
    """page 1 : fichier importé ; pages suivantes : photos ajoutées ensuite au même document."""
    u = _need(request, "docs.view")
    with db.session() as con:
        d = _visible_doc(con, request, did)
        if not auth.has(u, "amounts.view") and d.get("created_by") != u["id"]:
            raise ApiError(403, "err.forbidden")  # le fichier montre les prix
        extra = _extra_files(con, did)
    stored, name = d["stored_name"], d["file_name"]
    if page > 1:
        if page - 2 >= len(extra):
            raise ApiError(404, "err.file_not_found")
        stored, name = Path(extra[page - 2].get("stored") or "").name, extra[page - 2].get("name")
    p = config.FILES_DIR / (stored or "")
    if not stored or not p.exists():
        raise ApiError(404, "err.file_not_found")
    return FileResponse(p, filename=name or p.name)


@app.get("/api/documents/{did}/rapport.xlsx")
def document_report(did: int, request: Request):
    _need(request, "docs.view", "exports")
    with db.session() as con:
        d = _visible_doc(con, request, did)
        _audit(con, request, "export.document", "document", did, number=d["number"])
    return _xlsx(reports.document_report(d, config.edition()["name"], i18n.lang_from(request)), f"controle-{_slug(d['number'] or str(did))}.xlsx")


def _line_for_edit(con, request: Request, lid: int) -> dict:
    _need(request, "docs.edit")
    ln = db.row(con.execute("SELECT * FROM doc_lines WHERE id = ?", (lid,)))
    if not ln or not auth.can_see_document(con, _me(request), ln["document_id"]):
        raise ApiError(404, "err.line_not_found")
    return ln


@app.post("/api/documents/{did}/lines")
def add_line(did: int, body: LineIn, request: Request):
    _need(request, "docs.edit")
    with db.session() as con:
        _visible_doc(con, request, did)
        n = con.execute("SELECT COALESCE(MAX(line_no), 0) + 1 FROM doc_lines WHERE document_id = ?", (did,)).fetchone()[0]
        data = body.model_dump()
        if data["amount"] is None and data["quantity"] is not None and data["unit_price"] is not None:
            data["amount"] = round(data["quantity"] * data["unit_price"], 2)
        con.execute("""INSERT INTO doc_lines(document_id, line_no, reference, designation, quantity, unit, unit_price, amount)
                       VALUES (?,?,?,?,?,?,?,?)""",
                    (did, n, data["reference"], data["designation"], data["quantity"], data["unit"], data["unit_price"],
                     data["amount"]))
        engine.verify_document(con, did)
        _audit(con, request, "line.create", "document", did, **{k: v for k, v in data.items() if v is not None})
        return _shape(request, _with_access(con, request, _doc_or_404(con, did)))


@app.put("/api/lines/{lid}")
def update_line(lid: int, body: LineIn, request: Request):
    with db.session() as con:
        ln = _line_for_edit(con, request, lid)
        data = body.model_dump(exclude_unset=True)
        if "ignored" in data:
            data["ignored"] = 1 if data["ignored"] else 0
        if data.get("forced_item_id") == 0:
            data["forced_item_id"] = None
        if any(k in data for k in ("quantity", "unit_price", "amount", "reference")):
            data["ocr_conf"] = None  # corrigée à la main : plus de doute de lecture
        if data:
            sets = ", ".join(f"{k} = ?" for k in data)
            con.execute(f"UPDATE doc_lines SET {sets} WHERE id = ?", (*data.values(), lid))
        if "forced_item_id" in data and auth.has(_me(request), "prices.edit"):
            # article confirmé ou choisi à la main par quelqu'un qui gère les prix : retenu pour les autres
            # factures de ce fournisseur (sinon, seulement pour cette ligne)
            sid = con.execute("SELECT supplier_id FROM documents WHERE id = ?", (ln["document_id"],)).fetchone()[0]
            engine.remember_match(con, sid, data.get("designation", ln.get("designation")), data["forced_item_id"])
            engine.verify_supplier_documents(con, sid)
        else:
            engine.verify_document(con, ln["document_id"])
        before = {k: ln.get(k) for k in data if k in ln}
        _audit(con, request, "line.update", "document", ln["document_id"], line=ln["line_no"], before=before,
               **{k: v for k, v in data.items() if k != "ocr_conf"})
        return _shape(request, _with_access(con, request, _doc_or_404(con, ln["document_id"])))


@app.delete("/api/lines/{lid}")
def delete_line(lid: int, request: Request):
    with db.session() as con:
        ln = _line_for_edit(con, request, lid)
        con.execute("DELETE FROM doc_lines WHERE id = ?", (lid,))
        _audit(con, request, "line.delete", "document", ln["document_id"], line=ln["line_no"],
               reference=ln["reference"], designation=ln["designation"], amount=ln["amount"])
        return _shape(request, _with_access(con, request, _doc_or_404(con, ln["document_id"])))


class AddPriceFromLine(BaseModel):
    price: Optional[float] = None
    reference: Optional[str] = None
    designation: Optional[str] = None
    unit: Optional[str] = None
    confirmed: bool = False


@app.post("/api/lines/{lid}/add-price")
def add_price_from_line(lid: int, body: AddPriceFromLine, request: Request):
    """Complète la liste de prix avec un article facturé qui n'y figurait pas."""
    _need(request, "prices.edit")
    with db.session() as con:
        ln = db.row(con.execute(
            "SELECT l.*, d.supplier_id FROM doc_lines l JOIN documents d ON d.id = l.document_id WHERE l.id = ?", (lid,)))
        if not ln or not auth.can_see_document(con, _me(request), ln["document_id"]):
            raise ApiError(404, "err.line_not_found")
        if not ln["supplier_id"]:
            raise ApiError(400, "err.choose_supplier")
        _need_supplier(request, ln["supplier_id"])
        price = body.price
        if price is None:
            if ln["quantity"] and ln["amount"] is not None:
                price = abs(ln["amount"] / ln["quantity"])
            else:
                price = abs(ln["unit_price"] or 0)
        pid = _insert_price(con, ln["supplier_id"], {
            "reference": body.reference if body.reference is not None else ln["reference"],
            "designation": body.designation if body.designation is not None else ln["designation"],
            "unit": body.unit if body.unit is not None else ln["unit"], "price": price,
        }, f"facture (ligne {lid})", to_confirm=not body.confirmed)
        n = engine.verify_supplier_documents(con, ln["supplier_id"])
        _audit(con, request, "price.create", "price", pid, supplier_id=ln["supplier_id"], from_line=lid, price=price,
               confirmed=body.confirmed)
        return {"id": pid, "reverifies": n,
                "document": _shape(request, _with_access(con, request, _doc_or_404(con, ln["document_id"])))}


class BulkPrice(BaseModel):
    supplier_id: int
    reference: Optional[str] = None
    designation: Optional[str] = None
    unit: Optional[str] = None
    price: float
    confirmed: bool = True


@app.post("/api/missing/add")
def add_missing_prices(items: list[BulkPrice], request: Request):
    _need(request, "prices.edit")
    sids = set()
    with db.session() as con:
        for it in items:
            _need_supplier(request, it.supplier_id)
            _supplier_or_404(con, it.supplier_id)
            pid = _insert_price(con, it.supplier_id, it.model_dump(), "complément prix manquants",
                                to_confirm=not it.confirmed)
            _audit(con, request, "price.create", "price", pid, supplier_id=it.supplier_id, reference=it.reference,
                   designation=it.designation, price=it.price, confirmed=it.confirmed)
            sids.add(it.supplier_id)
        n = sum(engine.verify_supplier_documents(con, s) for s in sids)
    return {"ajoutes": len(items), "reverifies": n}


@app.get("/api/missing")
def get_missing(request: Request, supplier_id: Optional[int] = None):
    _need(request, "docs.view")
    with db.session() as con:
        return _shape(request, engine.missing_prices(con, supplier_id, _scope(request)))


@app.get("/api/missing.xlsx")
def export_missing(request: Request, supplier_id: Optional[int] = None):
    _need(request, "docs.view", "exports")
    with db.session() as con:
        groups = engine.missing_prices(con, supplier_id, _scope(request))
        _audit(con, request, "export.missing", supplier_id=supplier_id)
    return _xlsx(reports.missing_report(groups, config.edition()["name"], i18n.lang_from(request)), "prix-manquants.xlsx")


@app.get("/api/ecarts.xlsx")
def export_ecarts(request: Request, supplier_id: Optional[int] = None):
    _need(request, "docs.view", "exports")
    with db.session() as con:
        where, params = ("WHERE d.supplier_id = ?", (supplier_id,)) if supplier_id else ("", ())
        ids = [d["id"] for d in engine.list_documents(con, where, params, _scope(request))]
        _audit(con, request, "export.ecarts", supplier_id=supplier_id)
        docs = [engine.document_with_lines(con, i) for i in ids]
        sname = None
        if supplier_id:
            sname = _supplier_or_404(con, supplier_id)["name"]
    return _xlsx(reports.ecarts_report(docs, config.edition()["name"], sname, i18n.lang_from(request)), "ecarts-de-prix.xlsx")


# ====================================================================== comparer les offres

@app.get("/api/comparer/prix")
def compare_prices(request: Request, q: str = "", date: Optional[str] = None):
    """Prix convenus de chaque fournisseur (visible par le compte) pour un article."""
    _need(request, "prices.view")
    with db.session() as con:
        return compare.search_prices(con, q[:200], _visible_supplier_ids(con, request), parse_date(date) if date else None)


def _compare_ids(ids: str) -> list[int]:
    try:
        out = list(dict.fromkeys(int(x) for x in ids.split(",") if x.strip()))
    except ValueError:
        raise ApiError(400, "err.compare_count") from None
    if not 2 <= len(out) <= 8:
        raise ApiError(400, "err.compare_count")
    return out


def _compare_docs(con, request: Request, ids: str) -> dict:
    doc_ids = _compare_ids(ids)
    for did in doc_ids:
        _visible_doc(con, request, did)
    return compare.compare_documents(con, doc_ids)


@app.get("/api/comparer/devis")
def compare_quotes(request: Request, ids: str = ""):
    """Devis côte à côte (2 à 8 documents visibles par le compte)."""
    _need(request, "docs.view", "amounts.view")
    with db.session() as con:
        return _compare_docs(con, request, ids)


@app.get("/api/comparer/devis.xlsx")
def export_compare_quotes(request: Request, ids: str = ""):
    _need(request, "docs.view", "exports")
    with db.session() as con:
        cmp = _compare_docs(con, request, ids)
        _audit(con, request, "export.compare", documents=[d["id"] for d in cmp["documents"]])
    return _xlsx(reports.compare_report(cmp, config.edition()["name"], i18n.lang_from(request)), "comparaison-devis.xlsx")


@app.post("/api/reverify")
def reverify_all(request: Request):
    _need(request, "docs.edit")
    with db.session() as con:
        return {"reverifies": engine.verify_all(con)}



# ====================================================================== mails et courriers

@app.get("/api/envoi")
def mail_settings_get(request: Request):
    """Serveur d'envoi des mails, en-tête des courriers, résumé périodique. Administrateurs."""
    _need_admin(request)
    with db.session() as con:
        return mailer.public_settings(con)


@app.put("/api/envoi")
def mail_settings_put(body: dict, request: Request):
    _need_admin(request)
    with db.session() as con:
        try:
            changed = mailer.save_settings(con, body)
        except MsgError as e:
            raise ApiError(400, e.key, **e.params) from e
        if changed:
            _audit(con, request, "settings.mail", **changed)
        return mailer.public_settings(con)


class MailTestIn(BaseModel):
    to: str


@app.post("/api/envoi/test")
def mail_settings_test(body: MailTestIn, request: Request):
    _need_admin(request)
    lang = i18n.lang_from(request)
    app_name = config.edition()["name"]
    with db.session() as con:
        try:
            mailer.send(con, [body.to], i18n.t(lang, "mail.test_subject", app=app_name),
                        i18n.t(lang, "mail.test_body", app=app_name) + "\n")
        except mailer.SendError as e:
            raise ApiError(400, e.key, **e.params) from e
        _audit(con, request, "mail.test", to=body.to)
    return {"ok": True}


def _claim_ids(raw) -> list[int]:
    try:
        ids = list(dict.fromkeys(int(x) for x in (raw.split(",") if isinstance(raw, str) else raw) if str(x).strip()))
    except (TypeError, ValueError):
        raise ApiError(400, "err.claim_nothing") from None
    if not 1 <= len(ids) <= 50:
        raise ApiError(400, "err.claim_nothing")
    return ids


def _claim_data(con, request: Request, raw) -> dict:
    _need(request, "claims.edit")
    ids = _claim_ids(raw)
    for did in ids:
        _visible_doc(con, request, did)
    try:
        return claims.collect(con, ids)
    except MsgError as e:
        raise ApiError(400, e.key, **e.params) from e


def _claim_lang(request: Request, lang: str | None) -> str:
    langs = config.edition().get("languages") or ["fr"]
    lang = (lang or "").split("-")[0].lower() or i18n.lang_from(request)
    return lang if lang in langs else ("fr" if "fr" in langs else langs[0])


@app.get("/api/reclamations")
def claim_draft(request: Request, documents: str = "", lang: Optional[str] = None):
    """Brouillon du courrier de réclamation : objet, texte, factures et lignes, destinataire."""
    lang = _claim_lang(request, lang)
    with db.session() as con:
        data = _claim_data(con, request, documents)
        s = mailer.settings(con)
    return {**data, "lang": lang, "subject": claims.subject(data, lang),
            "text": claims.text(data, lang), "smtp_ready": mailer.ready(s),
            "company_ready": bool(s["company_name"].strip())}


@app.get("/api/reclamations/lettre")
def claim_letter(request: Request, documents: str = "", lang: Optional[str] = None):
    """Lettre à imprimer ou à enregistrer en PDF depuis le navigateur."""
    lang = _claim_lang(request, lang)
    with db.session() as con:
        data = _claim_data(con, request, documents)
        _audit(con, request, "claim.letter", "supplier", data["supplier"]["id"],
               documents=[d["id"] for d in data["documents"]])
    return HTMLResponse(claims.letter_html(data, lang))


class ClaimSendIn(BaseModel):
    documents: list[int]
    lang: Optional[str] = None
    to: str
    subject: Optional[str] = None
    text: Optional[str] = None       # texte modifié à la main (sinon le texte préparé, avec sa version HTML)
    attach_reports: bool = True       # rapport de contrôle Excel de chaque facture
    mark: bool = True                 # passer les factures à « Réclamé »
    save_email: bool = False          # garder l'adresse pour ce fournisseur


def _mark_claimed(con, request: Request, ids: list[int], via: str) -> int:
    today = db.now()[:10]
    n = 0
    for did in ids:
        d = con.execute("SELECT claim_status FROM documents WHERE id = ?", (did,)).fetchone()
        if d and (d[0] or "") in ("", "a_reclamer"):
            con.execute("UPDATE documents SET claim_status = 'reclame', claim_date = ?, updated_at = ? WHERE id = ?",
                        (today, db.now(), did))
            _audit(con, request, "doc.follow_up", "document", did, claim_status="reclame", via=via)
            n += 1
    return n


@app.post("/api/reclamations/envoyer")
def claim_send(body: ClaimSendIn, request: Request):
    lang = _claim_lang(request, body.lang)
    to = [a.strip() for a in re.split(r"[,;\s]+", body.to) if a.strip()]
    with db.session() as con:
        data = _claim_data(con, request, body.documents)
        ids = [d["id"] for d in data["documents"]]
        subj = (body.subject or "").strip() or claims.subject(data, lang)
        edited = (body.text or "").strip()
        txt = edited + "\n" if edited else claims.text(data, lang, with_attachments=body.attach_reports)
        html = None if edited else claims.email_html(data, lang, with_attachments=body.attach_reports)
        files = []
        if body.attach_reports:
            for did in ids:
                doc = engine.document_with_lines(con, did)
                name = f"controle-{_slug(doc.get('number') or str(did))}.xlsx"
                files.append((name, reports.document_report(doc, config.edition()["name"], lang), XLSX))
        company = mailer.settings(con)
        try:
            mailer.send(company, to, subj, txt, html, files,
                        reply_to=company["company_email"] or None)
        except mailer.SendError as e:
            raise ApiError(400, e.key, **e.params) from e
        if body.save_email and len(to) == 1:
            con.execute("UPDATE suppliers SET email = ? WHERE id = ?", (to[0], data["supplier"]["id"]))
        _audit(con, request, "claim.sent", "supplier", data["supplier"]["id"], to=", ".join(to), documents=ids,
               total=", ".join(f"{x['amount']} {x['currency']}" for x in data["totals"]))
        marked = _mark_claimed(con, request, ids, "envoi") if body.mark else 0
    return {"ok": True, "to": to, "marked": marked}


class ClaimMarkIn(BaseModel):
    documents: list[int]


@app.post("/api/reclamations/marquer")
def claim_mark(body: ClaimMarkIn, request: Request):
    """Courrier imprimé ou envoyé autrement : les factures passent à « Réclamé » (date du jour)."""
    _need(request, "claims.edit")
    ids = _claim_ids(body.documents)
    with db.session() as con:
        for did in ids:
            _visible_doc(con, request, did)
        return {"marked": _mark_claimed(con, request, ids, "lettre")}


# ====================================================================== import automatique

@app.get("/api/auto")
def auto_get(request: Request):
    """Boîte mail et dossier surveillé : réglages (sans le mot de passe) et dernier passage. Administrateurs."""
    from . import autoimport

    _need_admin(request)
    with db.session() as con:
        return {"settings": autoimport.public_settings(con), "status": autoimport.status(con)}


@app.put("/api/auto")
def auto_put(body: dict, request: Request):
    """Réservé aux administrateurs : un dossier du serveur et des identifiants de boîte mail sont en jeu."""
    from . import autoimport

    _need_admin(request)
    with db.session() as con:
        try:
            changed = autoimport.save_settings(con, body)
        except MsgError as e:
            raise ApiError(400, e.key, **e.params) from e
        if changed:
            _audit(con, request, "settings.auto", **changed)
        return {"settings": autoimport.public_settings(con), "status": autoimport.status(con)}


@app.post("/api/auto/mail/test")
def auto_mail_test(request: Request):
    from . import autoimport

    _need_admin(request)
    with db.session() as con:
        try:
            return autoimport.test_mail(con)
        except autoimport.MailError as e:
            raise ApiError(400, e.key, **e.params) from e


@app.post("/api/auto/{kind}/run")
def auto_run(kind: str, request: Request):
    """Relever la boîte ou vérifier le dossier tout de suite."""
    from . import autoimport

    _need_admin(request)
    if kind not in ("mail", "dossier"):
        raise ApiError(404, "err.not_found")
    r = autoimport.run_mail(force=True) if kind == "mail" else autoimport.run_watch(force=True)
    with db.session() as con:
        _audit(con, request, "auto.run", kind=kind, documents=r.get("documents"), ok=r.get("ok"))
        return {"result": r, "status": autoimport.status(con)}


# ====================================================================== OCR multilingue

@app.get("/api/ocr")
def ocr_info():
    from .parsers import ocr

    with db.session() as con:
        st = db.get_settings(con)
    active = [c for c in (st.get("ocr_langs") or "").split(",") if c]
    stat = ocr.status()
    have = set(stat["langues_installees"])
    cat = ocr_langs.catalog(config.edition().get("languages"))
    for c in cat:
        c["installee"] = all(m in have for m in c["modeles"])
        c["active"] = c["code"] in active
    return {"statut": stat, "actives": active, "langues": cat, "qualite": st.get("ocr_quality"),
            "confiance_min": st.get("ocr_min_conf"), "psm": st.get("ocr_psm")}


class OcrLangsIn(BaseModel):
    codes: list[str]
    quality: Optional[str] = None


@app.post("/api/ocr/langues")
def ocr_install(body: OcrLangsIn, request: Request):
    """Télécharge (ou copie depuis Tesseract) les modèles des langues demandées."""
    from .parsers import ocr

    _need(request, "settings.edit")
    with db.session() as con:
        quality = body.quality or db.get_settings(con).get("ocr_quality") or "rapide"
    models = ["osd"]
    for c in body.codes:
        if c not in ocr_langs.LANGS and c not in ocr_langs.SPECIAL_LANGS:
            raise ApiError(400, "err.ocr_langs", codes=c)
        models += ocr_langs.models_for(c)
    missing = ocr.ensure_models(models, quality=quality if quality in ("rapide", "precis") else "rapide", retry=True)
    return {"installees": [m for m in dict.fromkeys(models) if m not in missing], "echecs": missing}


@app.delete("/api/ocr/langues/{code:path}")
def ocr_remove(code: str, request: Request):
    from .parsers import ocr

    _need(request, "settings.edit")
    if code == "osd":
        raise ApiError(400, "err.osd_required")
    ocr.remove_model(code)
    return {"ok": True}


@app.post("/api/ocr/lire")
def ocr_read(request: Request, file: UploadFile = File(...), langs: str = Form("")):
    """Lecture OCR libre d'une image ou d'un PDF : texte, confiance mot par mot, lignes d'articles reconnues."""
    from .parsers import ocr, textinvoice

    _need(request, "docs.import")
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ocr.IMAGE_EXTS and ext != ".pdf":
        raise ApiError(400, "err.image_or_pdf")
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / ("document" + ext)
        with p.open("wb") as out:
            shutil.copyfileobj(file.file, out)
        with db.session() as con:
            opts = _ocr_opts(con)
            min_conf = float(db.get_settings(con).get("ocr_min_conf") or 75)
        chosen = [c for c in langs.split(",") if c] or opts["langs"]
        try:
            res = ocr.read_any(p, chosen, opts["psm"])
        except MsgError as e:
            raise ApiError(400, e.key, **e.params) from e
        except Exception as e:  # noqa: BLE001
            raise ApiError(400, "err.read_failed", detail=str(e)) from e
    parsed = textinvoice.parse_text_invoice(res.text, res.confs)
    return {
        "texte": res.text, "langues": res.langs, "ecriture": res.script, "rotation": res.rotated,
        "confiance": round(res.mean_conf, 1) if res.mean_conf is not None else None,
        "langue_detectee": textinvoice.guess_language(res.text), "seuil": min_conf,
        "mots": [[{"t": t, "c": round(c, 1)} for t, c in line] for line in res.words],
        "entete": {k: parsed.get(k) for k in ("doc_type", "number", "date", "chantier", "total_ht", "supplier_siret",
                                               "currency")},
        "lignes": parsed["lines"],
    }


@app.post("/api/ocr/installer-moteur")
def ocr_install_engine(request: Request):
    """Windows : installe Tesseract avec winget. Uniquement depuis le PC où tourne l'application."""
    from .parsers import ocr

    _need(request, "settings.edit")
    if not _is_local(request):
        raise ApiError(403, "err.local_only")
    try:
        out = ocr.install_engine_windows()
    except MsgError as e:
        raise ApiError(400, e.key, **e.params) from e
    except Exception as e:  # noqa: BLE001
        raise ApiError(400, "err.read_failed", detail=str(e)) from e
    return {"ok": True, "journal": out, "statut": ocr.status()}

# ====================================================================== chantiers

@app.get("/api/chantiers")
def list_chantiers(request: Request):
    with db.session() as con:
        return _shape(request, engine.chantiers_list(con, _scope(request)))


@app.get("/api/chantiers/noms")
def chantier_names(request: Request):
    """Tous les chantiers connus que ce compte peut donner à un autre (choix des chantiers autorisés)."""
    u = _need(request, "users.manage")
    with db.session() as con:
        names = db.rows(con.execute(
            """SELECT COALESCE(chantier_norm, '') AS chantier_norm, MIN(chantier) AS chantier, COUNT(*) AS documents
               FROM documents GROUP BY COALESCE(chantier_norm, '') ORDER BY chantier_norm"""))
    return [n for n in names if auth.chantier_ok(u, n["chantier_norm"])]


@app.get("/api/chantiers/recap")
def chantier_recap(request: Request, norm: str = ""):
    _need(request, "docs.view")
    with db.session() as con:
        return _shape(request, engine.chantier_recap(con, norm or None, _scope(request)))


@app.get("/api/chantiers/recap.xlsx")
def chantier_recap_xlsx(request: Request, norm: str = ""):
    _need(request, "docs.view", "exports")
    with db.session() as con:
        r = engine.chantier_recap(con, norm or None, _scope(request))
        _audit(con, request, "export.chantier", chantier=norm)
    return _xlsx(reports.chantier_report(r, config.edition()["name"], i18n.lang_from(request)), f"recap-chantier-{_slug(r['chantier'])}.xlsx")


class RenameIn(BaseModel):
    from_norm: str
    to: str


@app.post("/api/chantiers/rename")
def rename_chantier(body: RenameIn, request: Request):
    """Renomme un chantier ou en fusionne deux (ex. « DUPONT WOIPPY » → « MAISON DUPONT - WOIPPY »)."""
    u = _need(request, "chantiers.edit")
    if not auth.full_scope(u):
        raise ApiError(403, "err.scope_limited")  # le renommage touche aussi des documents qu'il ne voit pas
    to = body.to.strip()
    if not to:
        raise ApiError(400, "err.name_required")
    new_norm = norm_text(to)
    with db.session() as con:
        n = con.execute("UPDATE documents SET chantier = ?, chantier_norm = ? WHERE COALESCE(chantier_norm, '') = ?",
                        (to, new_norm, body.from_norm)).rowcount
        # les comptes limités à l'ancien chantier gardent la vue sur le nouveau nom
        for uid, raw in con.execute("SELECT id, chantiers FROM users WHERE chantiers IS NOT NULL").fetchall():
            lst = json.loads(raw)
            if body.from_norm in lst:
                lst = list(dict.fromkeys(new_norm if c == body.from_norm else c for c in lst))
                con.execute("UPDATE users SET chantiers = ? WHERE id = ?", (json.dumps(lst, ensure_ascii=False), uid))
        _audit(con, request, "chantier.rename", before=body.from_norm, after=to, documents=n)
    return {"modifies": n, "chantier_norm": new_norm}


# ====================================================================== utilitaires

def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", norm_text(s).lower()).strip("-")[:60] or "export"


def _xlsx(data: bytes, filename: str) -> Response:
    return Response(data, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="{filename}"'})


# ====================================================================== interface web

@lru_cache
def _index_html() -> str:
    """Page d'accueil avec le nom, le logo et le favicon de l'édition, avant même le JavaScript."""
    ed = config.edition()
    html = (config.STATIC_DIR / "index.html").read_text(encoding="utf-8")
    html = re.sub(r"<title>.*?</title>", lambda _m: f"<title>{escape(ed['name'])}</title>", html, count=1)
    html = html.replace("<html ", f'<html data-edition="{escape(ed["id"])}" ', 1)
    html = html.replace('href="/favicon.ico"', f'href="/brand/favicon-{ed["id"]}.ico"')
    return html.replace("/brand/logo-public-", f"/brand/logo-{ed['id']}-")


if config.STATIC_DIR.exists():
    @app.get("/", include_in_schema=False)
    @app.get("/index.html", include_in_schema=False)
    def _index():
        return HTMLResponse(_index_html(), headers={"Cache-Control": "no-cache"})

    @app.get("/favicon.ico", include_in_schema=False)
    def _favicon():
        f = config.STATIC_DIR / "brand" / f"favicon-{config.edition()['id']}.ico"
        return FileResponse(f if f.exists() else config.STATIC_DIR / "favicon.ico", media_type="image/x-icon")

    app.mount("/", StaticFiles(directory=config.STATIC_DIR, html=True), name="ui")
else:
    @app.get("/")
    def _no_ui():
        return JSONResponse({"message": "Interface non compilée : lancez « npm run build » dans frontend/. API : /api/docs"})
