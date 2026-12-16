# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Lancement : python -m vdf  [--host 0.0.0.0] [--port 8470] [--no-browser] [--tray]

--tray : icône dans la zone de notification (Windows, et Linux avec un bureau) avec « Ouvrir » et « Quitter » ;
         c'est le mode utilisé par l'installeur Windows (pas de fenêtre noire).
Si l'application tourne déjà sur ce port, le navigateur s'ouvre simplement dessus (une seule instance).

Comptes :
  --creer-admin IDENTIFIANT [--nom "Prénom Nom"] [--provisoire] [--mot-de-passe-fichier F]
        crée l'administrateur (installeur, ou à la main) puis quitte. Le mot de passe est demandé au clavier,
        ou lu dans le fichier F, qui est effacé aussitôt (utilisé par l'installeur Windows).
  --reinitialiser-admin
        administrateur oublié : à la prochaine ouverture, l'application propose d'en créer un nouveau
        (même effet qu'un fichier « reinitialiser-admin » posé dans le dossier des données).
  --desactiver-double-auth IDENTIFIANT
        téléphone perdu et plus de codes de secours : enlève la double authentification de ce compte
        (à faire sur l'ordinateur qui héberge l'application).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import urllib.request
import webbrowser


def _already_running(host: str, port: int) -> str | None:
    """Adresse de l'application si elle tourne déjà sur ce port (en https:// ou en http://), sinon None."""
    import ssl

    # simple question à cet ordinateur : le certificat n'a pas à être vérifié ici
    ctx = ssl._create_unverified_context()  # noqa: S323
    for scheme in ("https", "http"):
        url = f"{scheme}://{host}:{port}/"
        try:
            with urllib.request.urlopen(url + "api/info", timeout=1.5, context=ctx) as r:
                if "edition" in json.loads(r.read().decode("utf-8")):
                    return url
        except Exception:  # noqa: BLE001
            continue
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description="Contrôle des devis, factures et avoirs fournisseurs")
    ap.add_argument("--host", default=None, help="adresse d'écoute (défaut 127.0.0.1, 0.0.0.0 pour le réseau)")
    ap.add_argument("--port", type=int, default=None, help="port (défaut 8470)")
    ap.add_argument("--data", default=None, help="dossier des données")
    ap.add_argument("--edition", default=None, help="public (Tutarlı) ou prive (édition privée)")
    ap.add_argument("--no-browser", action="store_true", help="ne pas ouvrir le navigateur")
    ap.add_argument("--tray", action="store_true", help="icône dans la zone de notification")
    ap.add_argument("--installer-langues", metavar="CODES", default=None,
                    help="télécharge les langues OCR (ex. fra,tur,eng,ara) puis quitte")
    ap.add_argument("--creer-admin", metavar="IDENTIFIANT", default=None, help="crée l'administrateur puis quitte")
    ap.add_argument("--nom", default=None, help="nom affiché de l'administrateur (avec --creer-admin)")
    ap.add_argument("--provisoire", action="store_true",
                    help="mot de passe provisoire, à changer à la première connexion (avec --creer-admin)")
    ap.add_argument("--mot-de-passe-fichier", default=None, help="fichier contenant le mot de passe (effacé après)")
    ap.add_argument("--reinitialiser-admin", action="store_true",
                    help="propose de créer un nouvel administrateur à la prochaine ouverture")
    ap.add_argument("--desactiver-double-auth", metavar="IDENTIFIANT", default=None,
                    help="enlève la double authentification de ce compte (téléphone perdu) puis quitte")
    a = ap.parse_args()
    if a.data:
        os.environ["VDF_DATA_DIR"] = a.data
    if a.edition:
        os.environ["VDF_EDITION"] = a.edition
    if a.host:
        os.environ["VDF_HOST"] = a.host
    if a.port:
        os.environ["VDF_PORT"] = str(a.port)

    from . import config

    if a.reinitialiser_admin:
        config.ensure_dirs()
        (config.DATA_DIR / "reinitialiser-admin").write_text("", encoding="utf-8")
        print("À la prochaine ouverture, l'application proposera de créer un nouvel administrateur.")
        print("Dossier des données :", config.DATA_DIR)
        return

    if a.creer_admin:
        raise SystemExit(_create_admin(a))

    if a.desactiver_double_auth:
        raise SystemExit(_twofa_off(a.desactiver_double_auth))

    if a.installer_langues is not None:
        from . import ocr_langs
        from .parsers import ocr

        codes = [c.strip() for c in a.installer_langues.split(",") if c.strip()] or list(ocr_langs.DEFAULT_ACTIVE)
        models = ["osd"] + [m for c in codes for m in ocr_langs.models_for(c)]
        missing = ocr.ensure_models(models, retry=True)
        print("Langues OCR installées dans", ocr.app_tessdata(), ":", ", ".join(m for m in models if m not in missing))
        if missing:
            print("Échec (connexion internet ?) :", ", ".join(missing))
        raise SystemExit(1 if missing else 0)

    host = "127.0.0.1" if config.HOST in ("0.0.0.0", "::") else config.HOST
    if ":" in host:
        host = f"[{host}]"
    open_browser = not a.no_browser and not os.environ.get("VDF_NO_BROWSER")
    running = _already_running(host, config.PORT)
    if running:
        print(f"Déjà lancé : {running}")
        if open_browser:
            webbrowser.open(running)
        return

    from . import tls

    try:
        files = tls.prepare()
    except tls.TLSError as e:
        from .i18n import t

        print(t(None, e.key, **e.params))
        raise SystemExit(1) from None
    except Exception as e:  # noqa: BLE001  (dossier des données en lecture seule, etc.)
        print(f"Connexion sécurisée (HTTPS) impossible à préparer : {e}")
        raise SystemExit(1) from None
    tls.started(files)
    url = f"{'https' if files else 'http'}://{host}:{config.PORT}/"

    import uvicorn

    from .main import app

    print(f"{config.edition()['name']} {config.edition()['version']} — {url}")
    print(f"Données : {config.DATA_DIR}")
    ssl_opts = {"ssl_certfile": files[0], "ssl_keyfile": files[1]} if files else {}
    server = uvicorn.Server(uvicorn.Config(app, host=config.HOST, port=config.PORT, log_level="info",
                                           log_config=None if getattr(sys, "frozen", False) else uvicorn.config.LOGGING_CONFIG,
                                           **ssl_opts))

    if a.tray:
        from . import tray

        if tray.run(server, url, open_browser):
            return
    if open_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    server.run()


def _create_admin(a) -> int:
    from pathlib import Path

    from . import auth, db

    if a.mot_de_passe_fichier:
        f = Path(a.mot_de_passe_fichier)
        try:
            pw = f.read_text(encoding="utf-8-sig").strip("\r\n")
        finally:
            f.unlink(missing_ok=True)
    else:
        import getpass

        pw = getpass.getpass("Mot de passe : ")
        if getpass.getpass("Encore une fois : ") != pw:
            print("Les deux mots de passe sont différents.")
            return 1
    db.init_db()
    with db.session() as con:
        if not auth.setup_required(con):
            print("Un administrateur existe déjà. Pour en créer un autre : --reinitialiser-admin d'abord.")
            return 1
        try:
            uid = auth.setup_admin(con, username=a.creer_admin, password=pw, display_name=a.nom,
                                   must_change_pw=a.provisoire)
        except auth.AuthError as e:
            from .i18n import t

            print(t(None, e.key, **e.params))
            return 1
        auth.audit(con, auth.load_user(con, uid), "setup.admin", "user", uid, via="installation",
                   temporary=a.provisoire)
    print(f"Administrateur « {a.creer_admin} » créé.")
    return 0


def _twofa_off(username: str) -> int:
    from . import auth, db

    db.init_db()
    with db.session() as con:
        row = con.execute("SELECT id FROM users WHERE username_norm = ?", (auth.username_norm(username),)).fetchone()
        if not row:
            print(f"Compte « {username} » introuvable.")
            return 1
        auth.twofa_clear(con, row[0])
        auth.audit(con, None, "user.twofa_reset", "user", row[0], username=username, via="ligne de commande")
    print(f"Double authentification enlevée pour « {username} » : son mot de passe suffit à la prochaine connexion.")
    return 0


if __name__ == "__main__":
    main()
