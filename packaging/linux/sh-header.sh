#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
# =====================================================================================================
#  @NAME@ — installeur autonome pour Linux et Raspberry Pi (toutes distributions)
#
#    sh @APP@-<version>-linux.sh            installation guidée
#    sh @APP@-<version>-linux.sh --oui      réponses par défaut
#    sh @APP@-<version>-linux.sh --help     toutes les options
# =====================================================================================================
set -e
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT INT TERM
LINE=$(awk '/^__ARCHIVE_SUIVANTE__$/ { print NR + 1; exit 0 }' "$0")
tail -n +"$LINE" "$0" | tar xz -C "$TMP"
bash "$TMP/@APP@/scripts/installer-linux.sh" "$@"
exit $?
# shellcheck disable=SC2317  # marqueur : l'archive commence à la ligne suivante
__ARCHIVE_SUIVANTE__
