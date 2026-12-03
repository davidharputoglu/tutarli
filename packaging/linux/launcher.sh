#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
# @NAME@ — lancement (paquet .deb / .rpm)
# Réglages : /etc/@APP@/config.env (ou ~/.local/share/@APP@/config.env)
APP=/opt/@APP@
if [ ! -x "$APP/venv/bin/python" ]; then
  echo "Les composants Python ne sont pas installés. Lancez :  sudo $APP/reinstaller-composants.sh"
  echo "ou réinstallez le paquet avec une connexion internet."
  exit 1
fi
export PYTHONPATH="$APP/backend"
exec "$APP/venv/bin/python" -m vdf "$@"
