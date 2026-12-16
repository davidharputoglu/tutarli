# -*- mode: python ; coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
# PyInstaller : construit dist/<win_name de l'édition>/ (ex. dist/Tutarli/) : programme + Python + composants.
#   cd packaging/windows && pyinstaller --noconfirm --distpath ../../dist --workpath ../../build vdf.spec
#   édition privée : VDF_EDITION=prive avant la commande (PowerShell : $env:VDF_EDITION="prive")
import json
import os
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, "..", ".."))
BACKEND = os.path.join(ROOT, "backend")
sys.path.insert(0, BACKEND)  # pour que PyInstaller trouve le paquet « vdf » et ses fichiers

EDITION = os.environ.get("VDF_EDITION", "public").strip().lower() or "public"
EDITIONS = os.path.join(BACKEND, "vdf", "editions")
with open(os.path.join(EDITIONS, EDITION + ".json"), encoding="utf-8") as f:
    WIN_NAME = json.load(f)["win_name"]  # ex. Tutarli
# édition du programme construit (lue par l'application quand VDF_EDITION n'est pas réglé)
with open(os.path.join(EDITIONS, "default.txt"), "w", encoding="utf-8") as f:
    f.write(EDITION + "\n")
ICON = os.path.join(ROOT, "assets", "logo-public.ico" if EDITION == "public" else "logo-prive.ico")

datas = collect_data_files("vdf")  # interface, éditions, traductions
hidden = (collect_submodules("uvicorn") + collect_submodules("vdf")
          + collect_submodules("segno")
          + ["pystray._win32", "multipart", "python_multipart", "itsdangerous"])

a = Analysis(
    [os.path.join(SPECPATH, "launcher.py")],
    pathex=[BACKEND],
    datas=datas,
    hiddenimports=hidden,
    excludes=["tkinter", "pytest", "reportlab", "numpy", "pandas", "scipy", "matplotlib", "lxml", "fontTools", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=WIN_NAME,
    icon=ICON,
    console=False,
    version=os.path.join(SPECPATH, "version.txt") if os.path.exists(os.path.join(SPECPATH, "version.txt")) else None,
)
coll = COLLECT(exe, a.binaries, a.datas, name=WIN_NAME)
