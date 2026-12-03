# Mettre le projet sur GitHub, pas à pas

Compte : **davidharputoglu** — dépôt prévu : **tutarli** (adresse déjà écrite dans l'application,
les installeurs et l'image Docker).

## 1. Créer le dépôt
1. Sur https://github.com/new : nom `tutarli`, **Public** (la licence AGPL demande que le code de Tutarlı soit
   accessible), sans README ni licence (ils sont déjà dans le dossier).
2. Avant d'envoyer : décidez si l'**édition privée** de votre client doit rester hors du dépôt public (conseillé : son
   nom n'est écrit que dans ses propres fichiers). Si oui, ajoutez à `.gitignore` :
   ```
   backend/vdf/editions/prive.json
   backend/vdf/static/brand/logo-prive-*
   backend/vdf/static/brand/favicon-prive.ico
   frontend/public/brand/logo-prive-*
   frontend/public/brand/favicon-prive.ico
   assets/logo-prive*
   assets/icons-prive/
   ```
   et gardez ces fichiers dans un second dépôt **privé**. Le dépôt public ne fabriquera alors que Tutarlı.

## 2. Envoyer le code (depuis le dossier du projet)
Avec GitHub Desktop : *File → Add local repository…* → le dossier → *Publish repository*.
Ou en ligne de commande :
```bash
git init -b main
git add .
git commit -m "Première version"
git remote add origin https://github.com/davidharputoglu/tutarli.git
git push -u origin main
```
Le dossier `_a_supprimer/` (anciens fichiers) et les fichiers de travail sont ignorés grâce à `.gitignore`.

## 3. Réglages du dépôt (onglet Settings)
- **General** : cochez *Issues* ; dans *Features*, décochez *Wiki* si vous n'en voulez pas.
- **Actions → General** : *Workflow permissions* = *Read and write* (pour publier les versions).
- **Code security** : activez *Private vulnerability reporting* et *Dependabot alerts*.
- **Branches** : règle sur `main` → *Require status checks to pass* (Tests).
- **Packages** : après la première image Docker, rendez le paquet `tutarli` public
  (sinon `docker pull` demande un compte).

## 4. Ce qui se passe ensuite tout seul
- À chaque envoi : essais (serveur, interface, scripts d'installation, installeur Windows compilé à blanc).
- À chaque étiquette `v…` (`git tag v0.1.0 && git push --tags`) : installeurs Windows, Linux (.deb, .rpm, .sh),
  Raspberry Pi, empreintes SHA-256, page de version, et image Docker `ghcr.io/davidharputoglu/tutarli`
  pour PC, ARM64 et Raspberry Pi 32 bits.
- Chaque mois : Dependabot propose les mises à jour des composants.

## 5. Avant la première version publique
- Remplacer le logo provisoire de l'édition privée (`assets/logo-prive.png`) par celui du client.
- Faire relire les traductions par des personnes dont c'est la langue maternelle.
