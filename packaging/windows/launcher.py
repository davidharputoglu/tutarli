# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Programme Windows (Tutarli.exe, ou celui de l'édition privée) construit avec PyInstaller.

Par défaut : icône dans la zone de notification + ouverture du navigateur (pas de fenêtre noire).
« Tutarli.exe --console » garde l'affichage des messages (dépannage).
Les messages sont aussi écrits dans %LOCALAPPDATA%\\<nom du programme>\\journal.txt (ex. %LOCALAPPDATA%\\Tutarli\\journal.txt).
"""

import multiprocessing
import os
import sys
from pathlib import Path


def _log_file():
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / Path(sys.executable).stem  # ex. Tutarli
    base.mkdir(parents=True, exist_ok=True)
    return open(base / "journal.txt", "a", encoding="utf-8", buffering=1)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    if "--console" in sys.argv:
        sys.argv.remove("--console")
    else:
        if sys.stdout is None or sys.stderr is None:  # programme sans console
            log = _log_file()
            sys.stdout = sys.stdout or log
            sys.stderr = sys.stderr or log
        one_shot = ("--installer-langues", "--creer-admin", "--reinitialiser-admin")
        if "--tray" not in sys.argv and not any(a in sys.argv for a in one_shot):
            sys.argv.append("--tray")
    from vdf.__main__ import main

    main()
