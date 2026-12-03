#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
# Lancement depuis le dossier du projet (Linux / macOS), sans installation.
# Options : --port 8470  --host 0.0.0.0 (accès réseau)  --edition prive
set -e
DIR="$(cd "$(dirname "$0")/.." && pwd)"
VENV="$DIR/.venv"
if [ ! -x "$VENV/bin/python" ]; then python3 -m venv "$VENV"; "$VENV/bin/pip" install -q --upgrade pip; fi
if ! cmp -s "$DIR/backend/requirements.txt" "$VENV/.requirements"; then "$VENV/bin/pip" install -q -r "$DIR/backend/requirements.txt" && cp "$DIR/backend/requirements.txt" "$VENV/.requirements"; fi
PYTHONPATH="$DIR/backend" exec "$VENV/bin/python" -m vdf "$@"
