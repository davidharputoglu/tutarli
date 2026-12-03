#!/usr/bin/env bash
# shellcheck disable=SC2154  # les textes M_* sont définis par « eval » à partir des fichiers de langue
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
# =====================================================================================================
#  Tutarlı (ou son édition privée) — installation sous Linux (Debian, Ubuntu, Mint, Raspberry Pi OS, Fedora,
#  Arch, openSUSE…) sur PC (x86_64) et Raspberry Pi 3 minimum (ARM 32 et 64 bits).
#  Les questions sont posées dans la langue choisie (textes : backend/vdf/locales, clés « inst.* »).
#
#  Installation guidée :              ./scripts/installer-linux.sh
#  Pour tous les utilisateurs :       sudo ./scripts/installer-linux.sh
#  Sans questions (réponses par défaut) : ./scripts/installer-linux.sh --oui
#  Options :
#     --langue CODE       langue de l'installation et de l'application (fr, en, tr, ar, es, pt, it, az, kk…)
#     --dossier CHEMIN    dossier du programme (défaut ~/.local/share/tutarli, /opt/… avec sudo)
#     --donnees CHEMIN    dossier des données (défaut …/donnees, /var/lib/… avec sudo)
#     --port N            port de l'application (défaut 8470)
#     --reseau            accessible depuis les autres appareils du réseau (sinon : cet ordinateur seulement)
#     --edition NOM       public (Tutarlı) ou prive (édition privée) ; défaut : celle de ce paquet
#     --service           démarrage automatique (service systemd) — conseillé sur Raspberry Pi serveur
#     --langues CODES     langues de lecture OCR (défaut fra,tur,eng ; ex. fra,tur,eng,ara,deu)
#     --surveiller CHEMIN dossier surveillé (factures déposées = importées toutes seules)
#     --admin IDENTIFIANT créer l'administrateur maintenant (mot de passe demandé au clavier) ;
#                         sans cette option, il est créé à la première ouverture de l'application
#     --sans-paquets      ne pas installer les paquets système (Python, Tesseract, poppler)
#     --oui               accepter les réponses par défaut
# =====================================================================================================
set -euo pipefail

SRC="$(cd "$(dirname "$0")/.." && pwd)"
ROOT=0; [ "$(id -u)" = "0" ] && ROOT=1
UI=""; DIR=""; DATA_DIR=""; PORT=""; RESEAU=""; EDITION=""; SERVICE=""; LANGS=""; WATCH="__ask__"
ADMIN_USER=""; ADMIN_MODE=""; PAQUETS=1; OUI=0

while [ $# -gt 0 ]; do
  case "$1" in
    --langue) UI="$2"; shift ;;
    --dossier) DIR="$2"; shift ;;
    --donnees) DATA_DIR="$2"; shift ;;
    --port) PORT="$2"; shift ;;
    --reseau) RESEAU=1 ;;
    --edition) EDITION="$2"; shift ;;
    --service) SERVICE=1 ;;
    --langues) LANGS="$2"; shift ;;
    --surveiller) WATCH="$2"; shift ;;
    --admin) ADMIN_USER="$2"; ADMIN_MODE=2; shift ;;
    --sans-paquets) PAQUETS=0 ;;
    --oui|-y) OUI=1 ;;
    -h|--help) sed -n '2,27p' "$0"; exit 0 ;;
    *) echo "Option inconnue / unknown option: $1"; exit 1 ;;
  esac
  shift
done
[ -t 0 ] || OUI=1
# édition par défaut : celle choisie à la fabrication du paquet (editions/default.txt), sinon l'édition libre
if [ -z "$EDITION" ]; then
  EDITION="$(tr -d '[:space:]' < "$SRC/backend/vdf/editions/default.txt" 2>/dev/null || true)"
  EDITION="${EDITION:-public}"
fi

SUDO=""; [ "$ROOT" = "0" ] && command -v sudo >/dev/null && SUDO="sudo"

# ---------------------------------------------------------------- paquets système
install_packages() {
  if command -v apt-get >/dev/null; then
    $SUDO apt-get update -y
    $SUDO apt-get install -y python3 python3-venv python3-pip tesseract-ocr tesseract-ocr-osd \
      tesseract-ocr-fra tesseract-ocr-tur tesseract-ocr-eng poppler-utils
  elif command -v dnf >/dev/null; then
    $SUDO dnf install -y python3 python3-pip tesseract tesseract-osd tesseract-langpack-fra \
      tesseract-langpack-tur tesseract-langpack-eng poppler-utils || $SUDO dnf install -y python3 tesseract poppler-utils
  elif command -v pacman >/dev/null; then
    $SUDO pacman -S --needed --noconfirm python python-pip tesseract tesseract-data-osd tesseract-data-fra \
      tesseract-data-tur tesseract-data-eng poppler
  elif command -v zypper >/dev/null; then
    $SUDO zypper install -y python3 python3-pip tesseract-ocr tesseract-ocr-traineddata-french \
      tesseract-ocr-traineddata-english poppler-tools || true
  else
    echo "${M_l_unknown_pm:-Package manager not recognised: install python3 (with venv), tesseract and poppler yourself.}"
  fi
}
# Python sert aussi à lire les textes traduits de l'installation : installé d'abord s'il manque
if ! command -v python3 >/dev/null; then
  [ "$PAQUETS" = "1" ] && install_packages
  command -v python3 >/dev/null || { echo "python3 introuvable / python3 not found."; exit 1; }
  PAQUETS_FAITS=1
fi

# ---------------------------------------------------------------- langue des questions
py() { python3 - "$@"; }
EDITION_LANGS="$(py "$SRC/backend/vdf/editions/$EDITION.json" <<'PY'
import json, sys
print(" ".join(json.load(open(sys.argv[1], encoding="utf-8"))["languages"]))
PY
)" || { echo "Édition inconnue / unknown edition: $EDITION"; exit 1; }
if [ -z "$UI" ]; then
  SYS="${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}"; SYS="${SYS%%_*}"; SYS="${SYS%%.*}"
  case " $EDITION_LANGS " in *" $SYS "*) UI="$SYS" ;; *) UI="${EDITION_LANGS%% *}" ;; esac
  if [ "$OUI" = "0" ]; then
    py "$EDITION_LANGS" <<'PY'
import sys
names = {"fr": "Français", "en": "English", "tr": "Türkçe", "ar": "العربية", "es": "Español", "pt": "Português",
         "it": "Italiano", "az": "Azərbaycanca", "kk": "Қазақша", "ky": "Кыргызча", "uz": "Oʻzbekcha",
         "tt": "Татарча", "ug": "ئۇيغۇرچە", "tk": "Türkmençe"}
print("  ".join(f"{c} = {names.get(c, c)}" for c in sys.argv[1].split()))
PY
    read -r -p "Langue / Language / Dil [$UI] : " ans
    case " $EDITION_LANGS " in *" ${ans:-$UI} "*) UI="${ans:-$UI}" ;; esac
  fi
fi
eval "$(py "$SRC/backend/vdf/locales" "$UI" <<'PY'
import json, shlex, sys
from pathlib import Path
d, lang = Path(sys.argv[1]), sys.argv[2]
base = json.loads((d / "en.json").read_text(encoding="utf-8"))
try:
    cur = json.loads((d / f"{lang}.json").read_text(encoding="utf-8"))
except OSError:
    cur = {}
for k, v in base.items():
    if k.startswith("inst."):
        print(f"M_{k[5:]}={shlex.quote(cur.get(k, v))}")
PY
)"

label() {  # « Identifiant : » -> « Identifiant »
  local s="${1%:}"; s="${s%" "}"; s="${s%" "}"; echo "$s"
}
ask() {  # ask "question" "défaut" -> réponse
  local q="$1" def="$2" ans
  if [ "$OUI" = "1" ]; then echo "$def"; return; fi
  read -r -p "$q [$def] : " ans
  echo "${ans:-$def}"
}
yesno() {  # yesno "question" 1|"" -> 1 ou ""
  local def="$M_l_no"; [ -n "$2" ] && def="$M_l_yes"
  local a; a="$(ask "$1 ($M_l_yes/$M_l_no)" "$def")"
  case "${a:0:1}" in "") echo "$2" ;; y|Y|1) echo 1 ;; *) case "$M_l_yes_letters" in *"${a:0:1}"*) echo 1 ;; *) echo "" ;; esac ;; esac
}

# nom affiché (ex. Tutarlı) et nom technique (ex. tutarli : dossiers, commande, service, utilisateur système)
NAME="$(py "$SRC/backend/vdf/editions/$EDITION.json" <<'PY'
import json, sys
print(json.load(open(sys.argv[1], encoding="utf-8"))["name"])
PY
)"
APP="$(py "$SRC/backend/vdf/editions/$EDITION.json" <<'PY'
import json, sys
print(json.load(open(sys.argv[1], encoding="utf-8")).get("slug", "tutarli"))
PY
)"
echo "=== $NAME — $M_l_title ($(uname -m)) ==="
if [ "$ROOT" = "1" ]; then
  echo "$M_l_scope_all"
  DEF_DIR="/opt/$APP"; DEF_DATA="/var/lib/$APP"
else
  echo "$M_l_scope_me"
  DEF_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/$APP"; DEF_DATA="$DEF_DIR/donnees"
fi
DIR="${DIR:-$(ask "$M_l_dir" "$DEF_DIR")}"
DATA_DIR="${DATA_DIR:-$(ask "$M_data_title" "$DEF_DATA")}"
PORT="${PORT:-$(ask "$M_l_port" "8470")}"
[ -n "$RESEAU" ] || RESEAU="$(yesno "$M_l_network" "")"
[ -n "$SERVICE" ] || SERVICE="$(yesno "$M_l_service" "")"
case "$UI" in fr) OCR_UI=fra ;; en) OCR_UI=eng ;; tr) OCR_UI=tur ;; ar) OCR_UI=ara ;; es) OCR_UI=spa ;; pt) OCR_UI=por ;;
  it) OCR_UI=ita ;; az) OCR_UI=aze ;; kk) OCR_UI=kaz ;; ky) OCR_UI=kir ;; uz) OCR_UI=uzb ;; tt) OCR_UI=tat ;;
  ug) OCR_UI=uig ;; tk) OCR_UI=tuk ;; *) OCR_UI=eng ;; esac
DEF_OCR="fra,tur,eng"; case ",$DEF_OCR," in *",$OCR_UI,"*) ;; *) DEF_OCR="$DEF_OCR,$OCR_UI" ;; esac
LANGS="${LANGS:-$(ask "$M_l_ocr" "$DEF_OCR")}"
[ "$WATCH" = "__ask__" ] && WATCH="$(ask "$M_l_watch" "")"
if [ -z "$ADMIN_MODE" ]; then
  echo "$M_admin_desc"
  ADMIN_MODE="$(ask "$M_l_admin" "1")"
fi
ADMIN_PW=""; ADMIN_NAME=""; ADMIN_TEMP=""
if [ "$ADMIN_MODE" = "2" ]; then
  [ -n "$ADMIN_USER" ] || ADMIN_USER="$(ask "$(label "$M_admin_user")" "admin")"
  [ "$OUI" = "1" ] || ADMIN_NAME="$(ask "$(label "$M_admin_name")" "")"
  if [ ! -t 0 ]; then echo "$M_admin_failed"; ADMIN_MODE=1; fi
  while [ "$ADMIN_MODE" = "2" ]; do
    read -r -s -p "$M_admin_pw " ADMIN_PW; echo
    read -r -s -p "$M_admin_pw2 " pw2; echo
    if [ "${#ADMIN_PW}" -lt 8 ]; then echo "$M_admin_err_pw"; continue; fi
    if [ "$ADMIN_PW" != "$pw2" ]; then echo "$M_admin_err_pw2"; continue; fi
    break
  done
  [ "$ADMIN_MODE" = "2" ] && ADMIN_TEMP="$(yesno "${M_admin_temp}" 1)"
fi
HOST="127.0.0.1"; [ -n "$RESEAU" ] && HOST="0.0.0.0"

# ---------------------------------------------------------------- paquets système
if [ "$PAQUETS" = "1" ] && [ -z "${PAQUETS_FAITS:-}" ]; then
  echo "--- $M_l_packages"
  install_packages
fi

# ---------------------------------------------------------------- application
echo "--- $M_l_copy : $DIR"
mkdir -p "$DIR"
rm -rf "$DIR/backend"
cp -r "$SRC/backend" "$DIR/backend"
rm -rf "$DIR/backend/tests" "$DIR/backend/.pytest_cache"
find "$DIR/backend" -name "__pycache__" -type d -prune -exec rm -rf {} +
if [ ! -f "$DIR/backend/vdf/static/index.html" ]; then
  if command -v npm >/dev/null && [ -d "$SRC/frontend" ]; then
    (cd "$SRC/frontend" && npm ci --no-audit --no-fund && npm run build) && cp -r "$SRC/backend/vdf/static" "$DIR/backend/vdf/"
  else
    echo "$M_l_no_ui"
  fi
fi
cp -r "$SRC/assets" "$DIR/" 2>/dev/null || true
cp "$SRC/LICENSE" "$DIR/" 2>/dev/null || true

echo "--- $M_l_python"
python3 -m venv "$DIR/venv"
PIPX=""
case "$(uname -m)" in armv6l|armv7l) PIPX="--extra-index-url https://www.piwheels.org/simple" ;; esac
"$DIR/venv/bin/pip" install -q --upgrade pip
# shellcheck disable=SC2086
"$DIR/venv/bin/pip" install -q $PIPX -r "$DIR/backend/requirements.txt"

# ---------------------------------------------------------------- données et droits
mkdir -p "$DATA_DIR"
RUN_USER=""
if [ "$ROOT" = "1" ]; then
  # installation pour tous : un utilisateur système (nom technique de l'édition) fait tourner le service ; son groupe peut écrire
  # dans les données (la personne qui a lancé sudo y est ajoutée pour ouvrir l'application depuis son bureau)
  if ! id "$APP" >/dev/null 2>&1; then
    useradd --system --home-dir "$DATA_DIR" --no-create-home --shell /usr/sbin/nologin "$APP" 2>/dev/null || \
    adduser --system --home "$DATA_DIR" --no-create-home --group "$APP" 2>/dev/null || true
  fi
  getent group "$APP" >/dev/null || groupadd --system "$APP" 2>/dev/null || true
  [ -n "${SUDO_USER:-}" ] && usermod -a -G "$APP" "$SUDO_USER" 2>/dev/null || true
  RUN_USER="$APP"
fi
if [ -n "$WATCH" ]; then mkdir -p "$WATCH"; fi

cat > "$DIR/config.env" <<EOF
# Réglages — modifiez puis redémarrez l'application
VDF_HOST=$HOST
VDF_PORT=$PORT
VDF_EDITION=$EDITION
VDF_LANG=$UI
VDF_DATA_DIR=$DATA_DIR
VDF_OCR_LANGS=$LANGS
$( [ -n "$WATCH" ] && echo "VDF_WATCH_DIR=$WATCH" || echo "# VDF_WATCH_DIR=   (dossier surveillé)" )
EOF

cat > "$DIR/lancer.sh" <<EOF
#!/usr/bin/env bash
set -a; . "$DIR/config.env"; set +a
export PYTHONPATH="$DIR/backend"
umask 002
exec "$DIR/venv/bin/python" -m vdf "\$@"
EOF
chmod +x "$DIR/lancer.sh"

echo "--- $M_ocr_downloading ($LANGS)"
"$DIR/lancer.sh" --installer-langues "$LANGS" || echo "$M_l_ocr_later"

if [ "$ADMIN_MODE" = "2" ]; then
  echo "--- $M_admin_creating"
  PWF="$(mktemp)"; chmod 600 "$PWF"; printf '%s\n' "$ADMIN_PW" > "$PWF"; ADMIN_PW=""
  set -- --creer-admin "$ADMIN_USER" --mot-de-passe-fichier "$PWF"
  [ -n "$ADMIN_NAME" ] && set -- "$@" --nom "$ADMIN_NAME"
  [ -n "$ADMIN_TEMP" ] && set -- "$@" --provisoire
  if "$DIR/lancer.sh" "$@" >/dev/null; then echo "$M_admin_created"; else echo "$M_admin_failed"; fi
  rm -f "$PWF"
else
  echo "$M_admin_first_open"
fi

if [ "$ROOT" = "1" ]; then
  chown -R "$APP:$APP" "$DATA_DIR" 2>/dev/null || true
  chmod -R g+rwX "$DATA_DIR" && find "$DATA_DIR" -type d -exec chmod g+s {} + 2>/dev/null || true
  if [ -n "$WATCH" ]; then chown -R "$APP:$APP" "$WATCH" 2>/dev/null || true; chmod -R g+rwX "$WATCH" || true; fi
fi

# ---------------------------------------------------------------- raccourci et menu
BIN="$HOME/.local/bin"; [ "$ROOT" = "1" ] && BIN="/usr/local/bin"
mkdir -p "$BIN" && ln -sf "$DIR/lancer.sh" "$BIN/$APP"
ICON="$DIR/backend/vdf/static/brand/logo-$EDITION-192.png"; [ -f "$ICON" ] || ICON="$DIR/backend/vdf/static/brand/logo-public-192.png"
DESKTOP_DIR="$HOME/.local/share/applications"; [ "$ROOT" = "1" ] && DESKTOP_DIR="/usr/share/applications"
mkdir -p "$DESKTOP_DIR"
cat > "$DESKTOP_DIR/$APP.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=$NAME
Exec=$DIR/lancer.sh
Icon=$ICON
Terminal=false
Categories=Office;Finance;
EOF

# ---------------------------------------------------------------- service
if [ -n "$SERVICE" ]; then
  echo "--- $M_l_service_step"
  if [ "$ROOT" = "1" ]; then
    cat > "/etc/systemd/system/$APP.service" <<EOF
[Unit]
Description=$NAME
After=network-online.target
Wants=network-online.target

[Service]
User=$RUN_USER
Group=$APP
UMask=0002
Environment=VDF_NO_BROWSER=1
ExecStart=$DIR/lancer.sh --no-browser
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
    systemctl daemon-reload && systemctl enable --now "$APP"
  else
    mkdir -p "$HOME/.config/systemd/user"
    cat > "$HOME/.config/systemd/user/$APP.service" <<EOF
[Unit]
Description=$NAME
After=network-online.target

[Service]
Environment=VDF_NO_BROWSER=1
ExecStart=$DIR/lancer.sh --no-browser
Restart=on-failure

[Install]
WantedBy=default.target
EOF
    systemctl --user daemon-reload && systemctl --user enable --now "$APP" || true
    command -v loginctl >/dev/null && loginctl enable-linger "$USER" 2>/dev/null || true
  fi
fi

IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo
echo "=== $M_l_done ==="
echo "$M_l_run $APP"
if [ -n "$RESEAU" ]; then echo "$M_l_address http://${IP:-127.0.0.1}:$PORT/"; else echo "$M_l_address http://127.0.0.1:$PORT/"; fi
echo "$M_l_files $DIR/config.env — $DATA_DIR"
