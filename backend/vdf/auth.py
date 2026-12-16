# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Comptes, droits et journal des actions.

- Le premier administrateur est créé à la première ouverture (ou par l'installeur, si on l'a choisi).
  Depuis un autre appareil que l'ordinateur où tourne l'application, il faut le code d'installation
  écrit dans le dossier des données (code-installation.txt) : une personne du réseau ne peut pas
  prendre la place de l'administrateur.
- Chaque compte a des droits cochés (les rôles ne sont que des modèles de départ), des chantiers et des
  fournisseurs autorisés (tous ou une liste) ; un document confidentiel n'est visible que de son auteur,
  des personnes choisies et des administrateurs.
- Un compte qui a le droit « gérer les utilisateurs » crée des comptes, sans jamais donner plus que ses
  propres droits ; il ne gère que les comptes qu'il a créés (et ceux créés par eux).
- Administrateur oublié : déposer un fichier « reinitialiser-admin » (ou .txt) dans le dossier des données,
  puis ouvrir l'application : elle propose de créer un nouvel administrateur.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import sqlite3
from datetime import date, datetime, timedelta

from . import config, db
from .normalize import norm_text

# ---------------------------------------------------------------------------------------------- droits

RIGHTS = [
    "docs.view",       # voir les documents (dans ses chantiers et fournisseurs)
    "docs.import",     # importer des factures, devis, avoirs, photos
    "docs.edit",       # corriger un document, ses lignes ; le rendre confidentiel
    "docs.delete",     # supprimer un document
    "amounts.view",    # voir les prix et les montants
    "prices.view",     # voir les listes de prix convenus
    "prices.edit",     # modifier les listes de prix, compléter les prix manquants
    "suppliers.edit",  # créer, modifier, supprimer des fournisseurs
    "chantiers.edit",  # renommer, fusionner des chantiers
    "claims.edit",     # suivi des réclamations et des paiements
    "exports",         # exports Excel
    "settings.edit",   # réglages : tolérances, OCR, boîte mail, dossier surveillé
    "users.manage",    # créer des comptes et donner des accès (jamais plus que les siens)
    "audit.view",      # voir le journal des actions
]

# un droit en suppose d'autres
REQUIRES = {
    "docs.import": ["docs.view"],
    "docs.edit": ["docs.view"],
    "docs.delete": ["docs.view"],
    "prices.view": ["amounts.view"],
    "prices.edit": ["prices.view", "amounts.view"],
    "claims.edit": ["docs.view", "amounts.view"],
    "exports": ["amounts.view"],
}

ROLES = {  # modèles de départ, modifiables compte par compte
    "admin": list(RIGHTS),
    "gestionnaire": [r for r in RIGHTS],
    "acheteur": ["docs.view", "docs.import", "docs.edit", "amounts.view", "prices.view", "prices.edit",
                 "suppliers.edit", "exports"],
    "comptable": ["docs.view", "amounts.view", "prices.view", "claims.edit", "exports"],
    "chantier": ["docs.view", "docs.import", "amounts.view"],
    "lecture": ["docs.view", "amounts.view", "prices.view"],
}

MIN_PASSWORD = 8
MAX_FAILED = 5
LOCK_MINUTES = 5
PBKDF2_ITER = 200_000

# le certificat à installer sur les appareils (connexion sécurisée) est public : il ne contient aucun secret
OPEN_PATHS = {"/api/info", "/api/login", "/api/login/code", "/api/logout", "/api/setup",
              "/api/https/certificat"}
# avec un mot de passe provisoire, seules ces adresses répondent tant qu'il n'est pas changé
PW_CHANGE_PATHS = OPEN_PATHS | {"/api/me", "/api/me/password"}

RESET_FILES = ("reinitialiser-admin", "reinitialiser-admin.txt", "reset-admin", "reset-admin.txt")
SETUP_CODE_FILE = "code-installation.txt"


class AuthError(Exception):
    def __init__(self, status: int, key: str, **params):
        super().__init__(key)
        self.status, self.key, self.params = status, key, params


def normalize_rights(rights) -> list[str]:
    out = {r for r in (rights or []) if r in RIGHTS}
    changed = True
    while changed:
        changed = False
        for r in list(out):
            for need in REQUIRES.get(r, []):
                if need not in out:
                    out.add(need)
                    changed = True
    return [r for r in RIGHTS if r in out]


# ---------------------------------------------------------------------------------------------- mots de passe

def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, PBKDF2_ITER)
    b = lambda x: base64.b64encode(x).decode("ascii")  # noqa: E731
    return f"pbkdf2_sha256${PBKDF2_ITER}${b(salt)}${b(dk)}"


def check_password(pw: str, stored: str) -> bool:
    try:
        algo, it, salt, dk = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        got = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), base64.b64decode(salt), int(it))
        return hmac.compare_digest(got, base64.b64decode(dk))
    except (ValueError, TypeError):
        return False


_DUMMY_HASH = None


def _dummy_check(pw: str) -> None:
    """Même durée qu'une vraie vérification : on ne devine pas quels identifiants existent."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password(secrets.token_hex(8))
    check_password(pw, _DUMMY_HASH)


def validate_password(pw: str | None) -> None:
    if not pw or len(pw) < MIN_PASSWORD:
        raise AuthError(400, "err.password_short", n=MIN_PASSWORD)


# ---------------------------------------------------------------------------------------------- comptes

def username_norm(u: str) -> str:
    return " ".join((u or "").strip().lower().split())


def _loads(v, default=None):
    if v is None:
        return default
    try:
        return json.loads(v)
    except (TypeError, ValueError):
        return default


def load_user(con: sqlite3.Connection, uid: int) -> dict | None:
    """Compte, avec ses entreprises et ses chantiers et fournisseurs dans l'entreprise ouverte."""
    u = db.row(con.execute("SELECT * FROM users WHERE id = ?", (uid,)))
    return _decode(u, con) if u else None


def companies_of(con, u: dict) -> list[int]:
    """Entreprises que ce compte peut ouvrir (toutes pour un administrateur)."""
    if u["is_admin"]:
        return db.company_ids(con)
    return [r[0] for r in con.execute(
        """SELECT c.id FROM user_companies uc JOIN companies c ON c.id = uc.company_id
           WHERE uc.user_id = ? AND c.deleted_at IS NULL ORDER BY c.position, c.id""", (u["id"],))]


def _decode(u: dict, con=None) -> dict:
    u = dict(u)
    admin = bool(u["is_admin"])
    u["rights"] = list(RIGHTS) if admin else normalize_rights(_loads(u["rights"], []))
    u["is_admin"] = admin
    u["active"] = bool(u["active"])
    u["must_change_pw"] = bool(u["must_change_pw"])
    u["all_companies_view"] = bool(u.get("all_companies_view"))
    u["twofa"] = bool(u.get("totp_secret"))
    u["chantiers"] = u["suppliers"] = None
    if con is not None:
        u["companies"] = companies_of(con, u)
        if not admin:
            row = con.execute("SELECT chantiers, suppliers FROM user_companies WHERE user_id = ? AND company_id = ?",
                              (u["id"], db.company_id())).fetchone()
            # entreprise non autorisée : rien d'autre que ses propres documents
            u["chantiers"], u["suppliers"] = (_loads(row[0]), _loads(row[1])) if row else ([], [])
    return u


def save_scope(con, uid: int, chantiers, suppliers, company: int | None = None) -> None:
    """Chantiers et fournisseurs autorisés d'un compte dans une entreprise (l'entreprise ouverte par défaut)."""
    con.execute("INSERT OR REPLACE INTO user_companies(user_id, company_id, chantiers, suppliers) VALUES (?, ?, ?, ?)",
                (uid, company or db.company_id(), None if chantiers is None else json.dumps(chantiers, ensure_ascii=False),
                 None if suppliers is None else json.dumps(suppliers)))


def set_companies(con, actor: dict, target_id: int, wanted: list[int]) -> list[int]:
    """Entreprises d'un compte. Un responsable ne donne que les siennes, avec au plus ses propres accès ;
    les entreprises qu'il ne gère pas restent comme elles étaient."""
    mine = set(companies_of(con, actor))
    wanted = {int(c) for c in wanted if int(c) in mine}
    have = {r[0] for r in con.execute("SELECT company_id FROM user_companies WHERE user_id = ?", (target_id,))}
    for cid in have & mine - wanted:
        con.execute("DELETE FROM user_companies WHERE user_id = ? AND company_id = ?", (target_id, cid))
    for cid in wanted - have:
        ch = su = None
        if not actor["is_admin"]:
            row = con.execute("SELECT chantiers, suppliers FROM user_companies WHERE user_id = ? AND company_id = ?",
                              (actor["id"], cid)).fetchone()
            ch, su = (_loads(row[0]), _loads(row[1])) if row else ([], [])
        save_scope(con, target_id, ch, su, company=cid)
    return sorted(wanted)


def public(u: dict) -> dict:
    """Ce que l'interface reçoit d'un compte (jamais le mot de passe)."""
    keys = ("id", "username", "display_name", "is_admin", "role", "rights", "chantiers", "suppliers", "active",
            "expires_at", "must_change_pw", "lang", "created_by", "created_at", "last_login", "email", "digest",
            "companies", "all_companies_view", "twofa", "totp_since")
    return {k: u.get(k) for k in keys}


def is_expired(u: dict) -> bool:
    return bool(u.get("expires_at")) and u["expires_at"] < date.today().isoformat()


def can_login(u: dict) -> bool:
    return u["active"] and not is_expired(u)


def has(u: dict | None, right: str) -> bool:
    return bool(u) and (u["is_admin"] or right in u["rights"])


def users_count(con) -> int:
    return con.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def admin_count(con) -> int:
    return con.execute("SELECT COUNT(*) FROM users WHERE is_admin = 1 AND active = 1").fetchone()[0]


def reset_requested() -> bool:
    return any((config.DATA_DIR / f).exists() for f in RESET_FILES)


def setup_required(con) -> bool:
    return admin_count(con) == 0 or reset_requested()


def setup_code(create: bool = True) -> str | None:
    """Code demandé pour créer l'administrateur depuis un autre appareil que cet ordinateur."""
    p = config.DATA_DIR / SETUP_CODE_FILE
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                return line
    if not create:
        return None
    config.ensure_dirs()
    code = f"{secrets.randbelow(10**4):04d}-{secrets.randbelow(10**4):04d}"
    p.write_text(
        "# Code d'installation / Setup code / Kurulum kodu\n"
        "# Demandé pour créer le premier administrateur depuis un autre appareil que cet ordinateur.\n"
        "# Asked to create the first administrator from another device than this computer.\n"
        f"{code}\n", encoding="utf-8")
    return code


def clear_setup_files() -> None:
    for f in (SETUP_CODE_FILE, *RESET_FILES):
        try:
            (config.DATA_DIR / f).unlink(missing_ok=True)
        except OSError:
            pass


def create_user(con, *, username: str, password: str, display_name: str | None = None, is_admin: bool = False,
                role: str | None = None, rights=None, chantiers=None, suppliers=None, expires_at: str | None = None,
                must_change_pw: bool = False, lang: str | None = None, created_by: int | None = None) -> int:
    username = " ".join((username or "").strip().split())
    if not username:
        raise AuthError(400, "err.username_required")
    validate_password(password)
    if con.execute("SELECT 1 FROM users WHERE username_norm = ?", (username_norm(username),)).fetchone():
        raise AuthError(400, "err.username_taken", name=username)
    t = db.now()
    cur = con.execute(
        """INSERT INTO users(username, username_norm, display_name, password_hash, is_admin, role, rights, chantiers,
           suppliers, active, expires_at, must_change_pw, lang, created_by, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,1,?,?,?,?,?,?)""",
        (username, username_norm(username), (display_name or "").strip() or None, hash_password(password),
         1 if is_admin else 0, "admin" if is_admin else role, json.dumps(normalize_rights(rights)),
         None, None, expires_at or None, 1 if must_change_pw else 0, lang, created_by, t, t))
    uid = cur.lastrowid
    if not is_admin:
        save_scope(con, uid, chantiers, suppliers)  # dans l'entreprise ouverte
    return uid


def setup_admin(con, *, username: str, password: str, display_name: str | None = None,
                must_change_pw: bool = False, expires_at: str | None = None, lang: str | None = None) -> int:
    """Premier administrateur, ou nouvel administrateur après « reinitialiser-admin »."""
    existing = db.row(con.execute("SELECT * FROM users WHERE username_norm = ?", (username_norm(username),)))
    if existing:
        validate_password(password)
        con.execute(
            """UPDATE users SET password_hash = ?, is_admin = 1, role = 'admin', active = 1, expires_at = ?,
               must_change_pw = ?, failed_logins = 0, locked_until = NULL, session_version = session_version + 1,
               display_name = COALESCE(?, display_name), updated_at = ? WHERE id = ?""",
            (hash_password(password), expires_at or None, 1 if must_change_pw else 0,
             (display_name or "").strip() or None, db.now(), existing["id"]))
        uid = existing["id"]
    else:
        uid = create_user(con, username=username, password=password, display_name=display_name, is_admin=True,
                          must_change_pw=must_change_pw, expires_at=expires_at, lang=lang)
    clear_setup_files()
    return uid


def authenticate(con, username: str, password: str) -> dict:
    u = db.row(con.execute("SELECT * FROM users WHERE username_norm = ?", (username_norm(username),)))
    if not u:
        _dummy_check(password)
        raise AuthError(401, "err.bad_login")
    u = _decode(u, con)
    now = datetime.now()
    if u.get("locked_until") and u["locked_until"] > now.isoformat(timespec="seconds"):
        raise AuthError(429, "err.locked", minutes=LOCK_MINUTES)
    if not check_password(password, u["password_hash"]):
        n = (u.get("failed_logins") or 0) + 1
        lock = (now + timedelta(minutes=LOCK_MINUTES)).isoformat(timespec="seconds") if n >= MAX_FAILED else None
        con.execute("UPDATE users SET failed_logins = ?, locked_until = ? WHERE id = ?",
                    (0 if lock else n, lock, u["id"]))
        raise AuthError(401, "err.bad_login")
    if not u["active"]:
        raise AuthError(403, "err.account_disabled")
    if is_expired(u):
        raise AuthError(403, "err.account_expired", date=u["expires_at"])
    con.execute("UPDATE users SET failed_logins = 0, locked_until = NULL, last_login = ? WHERE id = ?",
                (db.now(), u["id"]))
    return u


def second_factor(con, u: dict, raw: str) -> str:
    """Code du téléphone ou code de secours : « code » ou « secours » s'il est bon. Chaque erreur compte : après
    MAX_FAILED erreurs de suite, le compte est bloqué (de plus en plus longtemps)."""
    from . import twofa

    secret = twofa.unseal(u.get("totp_secret"))
    if secret is None:
        raise AuthError(409, "err.twofa_broken")
    step = twofa.verify(secret, raw, u.get("totp_last"))
    if step is not None:
        con.execute("UPDATE users SET totp_last = ?, totp_failed = 0 WHERE id = ?", (step, u["id"]))
        return "code"
    left = twofa.use_recovery(u.get("totp_recovery"), raw)
    if left is not None:
        con.execute("UPDATE users SET totp_recovery = ?, totp_failed = 0 WHERE id = ?", (left, u["id"]))
        return "secours"
    n = (u.get("totp_failed") or 0) + 1
    lock = None
    if n % MAX_FAILED == 0:
        lock = (datetime.now() + timedelta(minutes=LOCK_MINUTES * (n // MAX_FAILED))).isoformat(timespec="seconds")
    con.execute("UPDATE users SET totp_failed = ?, locked_until = COALESCE(?, locked_until) WHERE id = ?",
                (n, lock, u["id"]))
    raise AuthError(401, "err.bad_code")


def login_second_step(con, uid: int, sv: int, raw: str) -> tuple[dict, str]:
    """Deuxième étape de la connexion (après le mot de passe)."""
    u = load_user(con, uid)
    if not u or u["session_version"] != sv or not u.get("totp_secret"):
        raise AuthError(401, "err.twofa_expired")
    now = datetime.now()
    if u.get("locked_until") and u["locked_until"] > now.isoformat(timespec="seconds"):
        left = (datetime.fromisoformat(u["locked_until"]) - now).total_seconds()
        raise AuthError(429, "err.locked", minutes=max(1, int(left // 60) + 1))
    if not u["active"]:
        raise AuthError(403, "err.account_disabled")
    if is_expired(u):
        raise AuthError(403, "err.account_expired", date=u["expires_at"])
    how = second_factor(con, u, raw)
    con.execute("UPDATE users SET last_login = ? WHERE id = ?", (db.now(), uid))
    return load_user(con, uid), how


def twofa_clear(con, uid: int) -> None:
    con.execute("""UPDATE users SET totp_secret = NULL, totp_pending = NULL, totp_recovery = NULL, totp_last = NULL,
                   totp_failed = 0, totp_since = NULL, updated_at = ? WHERE id = ?""", (db.now(), uid))


def change_password(con, uid: int, new: str) -> None:
    validate_password(new)
    con.execute("""UPDATE users SET password_hash = ?, must_change_pw = 0, session_version = session_version + 1,
                   updated_at = ? WHERE id = ?""", (hash_password(new), db.now(), uid))


# ---------------------------------------------------------------------------------------------- délégation

def descendants(con, uid: int) -> set[int]:
    """Comptes créés par ce compte, et ceux créés par eux, etc."""
    out: set[int] = set()
    todo = [uid]
    while todo:
        cur = todo.pop()
        for (cid,) in con.execute("SELECT id FROM users WHERE created_by = ?", (cur,)):
            if cid not in out and cid != uid:
                out.add(cid)
                todo.append(cid)
    return out


def can_manage(con, actor: dict, target: dict) -> bool:
    if actor["id"] == target["id"]:
        return False  # on ne modifie pas ses propres droits
    if actor["is_admin"]:
        return True
    if not has(actor, "users.manage") or target["is_admin"]:
        return False
    return target["id"] in descendants(con, actor["id"])


def _subset_scope(child, parent):
    """Portée (None = tout) bornée par celle du parent."""
    if parent is None:
        return child
    if child is None:
        return list(parent)
    return [x for x in child if x in parent]


def clamp_to(actor: dict, rights, chantiers, suppliers) -> tuple[list, list | None, list | None]:
    """Un compte ne peut pas donner plus que ce qu'il a."""
    rights = normalize_rights(rights)
    if actor["is_admin"]:
        return rights, chantiers, suppliers
    rights = [r for r in rights if r in actor["rights"]]
    return rights, _subset_scope(chantiers, actor["chantiers"]), _subset_scope(suppliers, actor["suppliers"])


def cascade_clamp(con, uid: int) -> None:
    """Après une réduction des droits d'un compte, ceux qu'il a créés sont réduits aussi."""
    parent = load_user(con, uid)
    if not parent or parent["is_admin"]:
        return
    for (cid,) in con.execute("SELECT id FROM users WHERE created_by = ?", (uid,)).fetchall():
        child = load_user(con, cid)
        if not child or child["is_admin"]:
            continue
        r, ch, su = clamp_to(parent, child["rights"], child["chantiers"], child["suppliers"])
        con.execute("UPDATE users SET rights = ? WHERE id = ?", (json.dumps(r), cid))
        if db.company_id() in child["companies"]:
            save_scope(con, cid, ch, su)
        cascade_clamp(con, cid)


# ---------------------------------------------------------------------------------------------- portée

def full_scope(u: dict | None) -> bool:
    return u is None or u["is_admin"] or (u["chantiers"] is None and u["suppliers"] is None)


def doc_scope(u: dict | None, alias: str = "d") -> tuple[str, list]:
    """Condition SQL des documents visibles par ce compte (chantiers, fournisseurs, confidentialité)."""
    if u is None or u["is_admin"]:
        return "1=1", []
    parts, params = [], []
    if u["chantiers"] is not None:
        if u["chantiers"]:
            parts.append(f"COALESCE({alias}.chantier_norm, '') IN ({','.join('?' * len(u['chantiers']))})")
            params += [norm_text(c) if c else "" for c in u["chantiers"]]
        else:
            parts.append("0")
    if u["suppliers"] is not None:
        if u["suppliers"]:
            parts.append(f"{alias}.supplier_id IN ({','.join('?' * len(u['suppliers']))})")
            params += [int(s) for s in u["suppliers"]]
        else:
            parts.append("0")
    base = " AND ".join(parts) or "1=1"
    uid = u["id"]
    sql = (f"(({base}) OR {alias}.created_by = ?) AND ({alias}.confidential = 0 OR {alias}.created_by = ? OR "
           f"EXISTS (SELECT 1 FROM doc_access a WHERE a.document_id = {alias}.id AND a.user_id = ?))")
    return sql, params + [uid, uid, uid]


def supplier_ok(u: dict | None, sid: int | None) -> bool:
    return u is None or u["suppliers"] is None or (sid is not None and int(sid) in [int(s) for s in u["suppliers"]])


def chantier_ok(u: dict | None, chantier_norm: str | None) -> bool:
    if u is None or u["chantiers"] is None:
        return True
    return (chantier_norm or "") in {norm_text(c) if c else "" for c in u["chantiers"]}


def can_see_document(con, u: dict | None, did: int) -> bool:
    sql, params = doc_scope(u)
    return con.execute(f"SELECT 1 FROM documents d WHERE d.id = ? AND {sql}", (did, *params)).fetchone() is not None


# ---------------------------------------------------------------------------------------------- montants masqués

MONEY_KEYS = {
    "unit_price", "amount", "expected_price", "diff_unit", "diff_amount", "total_ht_doc", "total_doc", "total_lines",
    "total_ht", "a_reclamer", "en_votre_faveur", "a_verifier_montant", "sans_prix_montant", "total_achats_ht",
    "montant_ht", "montant_total", "dernier_prix_facture", "prix_min", "prix_max", "price",
}
HIDDEN_KEYS = {"raw_text"}  # le texte lu contient les prix


def hide_amounts(obj):
    """Sans le droit « voir les prix et les montants » : les montants sont retirés des réponses."""
    if isinstance(obj, list):
        return [hide_amounts(x) for x in obj]
    if isinstance(obj, dict):
        return {k: (None if k in MONEY_KEYS else hide_amounts(v)) for k, v in obj.items() if k not in HIDDEN_KEYS}
    return obj


# ---------------------------------------------------------------------------------------------- journal

def audit(con, user: dict | None, action: str, target_type: str | None = None, target_id: int | None = None,
          ip: str | None = None, **detail) -> None:
    con.execute(
        """INSERT INTO audit(at, user_id, username, action, target_type, target_id, detail, ip, company_id)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (db.now(), user["id"] if user else None, user["username"] if user else detail.pop("username", None), action,
         target_type, target_id, json.dumps(detail, ensure_ascii=False, default=str) if detail else None, ip,
         db.company_id()))
