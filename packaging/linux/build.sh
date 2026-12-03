#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
# =====================================================================================================
#  Fabrique les paquets Linux dans dist/ (NOM = « slug » de l'édition : tutarli pour l'édition libre) :
#    NOM_<version>_all.deb          Debian, Ubuntu, Mint, Raspberry Pi OS (PC, ARM 32/64 bits)
#    NOM-<version>-1.noarch.rpm     Fedora, RHEL, Rocky, Alma (si « fpm » est installé)
#    NOM-<version>-linux.sh         installeur autonome toutes distributions (guidé)
#    NOM-<version>-source.tar.gz
#  Les paquets sont indépendants du processeur : les composants Python sont installés à la première
#  installation (pip, avec piwheels.org sur Raspberry Pi 32 bits).
#
#  Usage : packaging/linux/build.sh [public|prive]
# =====================================================================================================
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
HERE="$ROOT/packaging/linux"
EDITION="${1:-public}"
EDJSON="$ROOT/backend/vdf/editions/$EDITION.json"
[ -f "$EDJSON" ] || { echo "Édition inconnue : $EDITION (public ou prive)"; exit 1; }
edfield() { python3 -c 'import json, sys; print(json.load(open(sys.argv[1], encoding="utf-8")).get(sys.argv[2], ""))' "$EDJSON" "$1"; }
APP="$(edfield slug)"          # ex. tutarli : paquet, commande, service, dossiers, utilisateur système
NAME="$(edfield name)"         # ex. Tutarlı : nom affiché
URL="$(edfield source_url)"   # adresse du code source (vide pour l'édition privée)
ICONS="$ROOT/assets/icons"; [ "$EDITION" = "public" ] || ICONS="$ROOT/assets/icons-prive"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT/backend/vdf/__init__.py")"
DIST="$ROOT/dist"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
mkdir -p "$DIST"

[ -f "$ROOT/backend/vdf/static/index.html" ] || { echo "Interface absente : lancez d'abord « npm run build » dans frontend/"; exit 1; }

echo "== $NAME $VERSION ($EDITION)"

# fichiers modèles : @APP@ et @NAME@ remplacés par ceux de l'édition
tpl() { sed -e "s|@APP@|$APP|g" -e "s|@NAME@|$NAME|g" "$HERE/$1"; }

# ---------------------------------------------------------------- arborescence installée
R="$STAGE/root"
OPT="$R/opt/$APP"
mkdir -p "$OPT/backend" "$R/usr/bin" "$R/usr/share/applications" "$R/lib/systemd/system" "$R/etc/$APP" \
         "$R/usr/share/doc/$APP"
cp -r "$ROOT/backend/vdf" "$OPT/backend/"
cp "$ROOT/backend/requirements.txt" "$OPT/backend/"
find "$OPT" -name "__pycache__" -type d -prune -exec rm -rf {} +
echo "$EDITION" > "$OPT/backend/vdf/editions/default.txt"
tpl launcher.sh > "$R/usr/bin/$APP"; chmod 0755 "$R/usr/bin/$APP"
tpl app.desktop > "$R/usr/share/applications/$APP.desktop"
tpl app.service > "$R/lib/systemd/system/$APP.service"
tpl config.env | sed "s/^VDF_EDITION=.*/VDF_EDITION=$EDITION/" > "$R/etc/$APP/config.env"
chmod 0644 "$R/usr/share/applications/$APP.desktop" "$R/lib/systemd/system/$APP.service" "$R/etc/$APP/config.env"
for s in 16 32 48 64 128 256 512; do
  mkdir -p "$R/usr/share/icons/hicolor/${s}x${s}/apps"
  install -m 0644 "$ICONS/$s.png" "$R/usr/share/icons/hicolor/${s}x${s}/apps/$APP.png"
done
SCRIPTS="$STAGE/scripts"; mkdir -p "$SCRIPTS"
for s in postinst prerm postrm; do tpl "$s" > "$SCRIPTS/$s"; chmod 0755 "$SCRIPTS/$s"; done
install -m 0644 "$ROOT/README.md" "$R/usr/share/doc/$APP/README.md"

# Licence : l'édition publique est un logiciel libre (GNU AGPL v3 ou ultérieure), l'édition privée est propriétaire.
if [ "$EDITION" = "public" ]; then
  LICENSE_ID="AGPL-3.0-or-later"
  install -m 0644 "$ROOT/LICENSE" "$R/usr/share/doc/$APP/LICENSE"
  cat > "$R/usr/share/doc/$APP/copyright" <<COPYRIGHT
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: $APP
Upstream-Contact: David HARPUTOGLU <kasparof57@gmail.com>
Source: ${URL:-https://github.com/davidharputoglu/$APP}

Files: *
Copyright: 2026 David HARPUTOGLU
License: AGPL-3.0-or-later
 This program is free software: you can redistribute it and/or modify it under the terms of
 the GNU Affero General Public License as published by the Free Software Foundation, either
 version 3 of the License, or (at your option) any later version.
 .
 The complete text of the GNU Affero General Public License version 3 is in
 "/usr/share/doc/$APP/LICENSE".

Files: backend/vdf/static/brand/agplv3.svg
Copyright: José Obed for the Free Software Foundation
License: public-domain
COPYRIGHT
else
  LICENSE_ID="Proprietary"
  printf 'Copyright: 2026 David HARPUTOGLU\nLicense: proprietary, all rights reserved.\n' > "$R/usr/share/doc/$APP/copyright"
fi

DEPS_DEB="python3 (>= 3.9), python3-venv, python3-pip, tesseract-ocr, tesseract-ocr-osd, tesseract-ocr-fra, poppler-utils"
RECS_DEB="tesseract-ocr-tur, tesseract-ocr-eng"
DESC="Vérification des factures, avoirs et devis fournisseurs par rapport aux prix négociés
 Compare chaque ligne de facture à la liste de prix du fournisseur, calcule le montant
 des écarts, repère les articles sans prix et fait le récapitulatif des achats par
 chantier. Lit les factures électroniques (Factur-X, UBL), les PDF, Excel/CSV, et les
 scans et photos grâce à un OCR multilingue (plus de 120 langues)."

# ---------------------------------------------------------------- .deb
mkdir -p "$R/DEBIAN"
cat > "$R/DEBIAN/control" <<EOF
Package: $APP
Version: $VERSION
Section: misc
Priority: optional
Architecture: all
Depends: $DEPS_DEB
Recommends: $RECS_DEB
Maintainer: David HARPUTOGLU <kasparof57@gmail.com>
Installed-Size: $(du -sk "$R" | cut -f1)
Description: $DESC
EOF
[ -n "$URL" ] && sed -i "/^Installed-Size:/i Homepage: $URL" "$R/DEBIAN/control"
echo "/etc/$APP/config.env" > "$R/DEBIAN/conffiles"
for s in postinst prerm postrm; do install -m 0755 "$SCRIPTS/$s" "$R/DEBIAN/$s"; done
DEB="$DIST/${APP}_${VERSION}_all.deb"
dpkg-deb --root-owner-group --build "$R" "$DEB" >/dev/null
echo "   $DEB"
rm -rf "$R/DEBIAN"

# ---------------------------------------------------------------- .rpm (fpm)
if command -v fpm >/dev/null; then
  RPM="$DIST/${APP}-${VERSION}-1.noarch.rpm"
  rm -f "$RPM"
  URLOPT=(); [ -n "$URL" ] && URLOPT=(--url "$URL")
  fpm -s dir -t rpm -n "$APP" -v "$VERSION" --iteration 1 -a noarch -C "$R" \
      --description "$(echo "$DESC" | head -1)" "${URLOPT[@]}" \
      --maintainer "David HARPUTOGLU <kasparof57@gmail.com>" --license "$LICENSE_ID" \
      -d python3 -d python3-pip -d tesseract -d tesseract-langpack-fra -d poppler-utils \
      --config-files "/etc/$APP/config.env" \
      --after-install "$SCRIPTS/postinst" --before-remove "$SCRIPTS/prerm" --after-remove "$SCRIPTS/postrm" \
      -p "$RPM" . >/dev/null
  echo "   $RPM"
else
  echo "   (.rpm ignoré : installez fpm — gem install fpm — et rpm)"
fi

# ---------------------------------------------------------------- source + .sh autonome
SRC="$STAGE/src/$APP"
mkdir -p "$SRC"
( cd "$ROOT" && tar --exclude=node_modules --exclude=__pycache__ --exclude=.pytest_cache --exclude=dist \
    --exclude=.git --exclude=.venv -cf - . ) | ( cd "$SRC" && tar xf - )
echo "$EDITION" > "$SRC/backend/vdf/editions/default.txt"
TGZ="$DIST/${APP}-${VERSION}-source.tar.gz"
tar -C "$STAGE/src" -czf "$TGZ" "$APP"
echo "   $TGZ"

SH="$DIST/${APP}-${VERSION}-linux.sh"
tpl sh-header.sh > "$SH"
tar -C "$STAGE/src" -czf - "$APP" >> "$SH"
chmod +x "$SH"
echo "   $SH"
