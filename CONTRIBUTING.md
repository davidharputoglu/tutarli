# Contribuer

Merci de votre aide ! Le projet est en français ; les échanges en anglais ou en turc sont bienvenus aussi.
*Contributions in English or Turkish are welcome too.*

## Préparer son poste
```bash
# serveur (Python 3.10 ou plus récent)
cd backend
python -m venv .venv && . .venv/bin/activate        # Windows : .venv\Scripts\activate
pip install -r requirements-dev.txt
python -m pytest -q                                  # tous les essais
python -m vdf                                        # http://127.0.0.1:8470

# interface (Node.js 20 ou plus récent)
cd frontend
npm ci
npm run dev                                          # interface en direct, branchée sur le serveur ci-dessus
npm run build                                        # interface compilée dans backend/vdf/static
```
Le moteur OCR (Tesseract) est nécessaire pour les essais de lecture des scans et photos ; sans lui, ces essais sont
sautés.

## Règles
- **Pas de vraie facture** dans le dépôt : les essais utilisent des documents fictifs (`backend/tests/samples*.py`).
  Pour signaler un document mal lu, masquez les noms, adresses et numéros de client.
- **Textes de l'interface** : jamais écrits en dur. Ajoutez la clé dans `backend/vdf/locales/fr.json` **et** dans
  toutes les autres langues (le test `test_locales` refuse une langue incomplète). Les textes de l'installeur sont les
  clés `inst.*` ; après modification : `python packaging/windows/messages.py`.
- **Droits des comptes** : toute nouvelle adresse de l'API vérifie le droit qui va avec (`_need(...)` dans
  `backend/vdf/main.py`) et la portée du compte (chantiers, fournisseurs, documents confidentiels).
- **Licence** : chaque nouveau fichier source commence par
  `SPDX-License-Identifier: AGPL-3.0-or-later` et `Copyright (C) 2026 David HARPUTOGLU`.
  En proposant une modification, vous acceptez qu'elle soit publiée sous GNU AGPL v3 ou ultérieure.

## Traductions
Les fichiers sont dans `backend/vdf/locales/<code>.json`. Les traductions des langues turciques, de l'arabe et de
l'ouïghour gagneront à être relues par des personnes dont c'est la langue maternelle : corrigez directement le fichier
et proposez la modification, ou ouvrez un ticket « Traduction ».

## Publier une version
1. Mettre à jour `backend/vdf/__init__.py` (`__version__`).
2. `git tag v0.2.0 && git push --tags` : GitHub construit les installeurs (Windows, .deb, .rpm, .sh, Raspberry Pi)
   et l'image Docker, puis crée la page de version.
