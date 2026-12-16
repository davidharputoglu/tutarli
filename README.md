<img src="assets/logo-public.png" alt="" width="96" align="right">

# Tutarlı

<a href="LICENSE"><img src="frontend/public/brand/agplv3.svg" alt="Licence GNU AGPL version 3 ou ultérieure" width="130"></a>

Contrôle automatique des **factures, avoirs et devis fournisseurs** par rapport à vos **prix négociés**, pour
toutes les activités : entreprise du bâtiment, grossiste, épicerie, restaurant, commerce, particulier… et pour
plusieurs entreprises à la fois.
« Tutarlı » veut dire « cohérent » en turc.
Version 0.1 — Tutarlı est l'édition libre et gratuite ; une édition privée, sous un autre nom, est faite pour un client.

## Ce que fait l'application

1. **Vous importez la liste de prix** de chaque fournisseur (par exemple votre tarif négocié Point.P) : Excel, CSV, PDF ou scan.
   Les colonnes sont repérées automatiquement : code article, désignation, unité, prix net, ou prix brut + remise.
2. **Vous déposez une facture** (ou un avoir, ou un devis). Chaque ligne est comparée au prix convenu :
   - **Conforme** : le prix correspond ;
   - **Écart de prix** : le logiciel calcule le **montant de l'erreur**, soit (prix facturé − prix convenu) × quantité ;
   - **Prix manquant** : l'article n'est pas dans la liste, avec le message « je n'ai pas le prix de ça ». Vous complétez
     la liste en un clic, et toutes les factures concernées sont vérifiées à nouveau ;
   - **À vérifier** : rapprochement par désignation, unité différente, ou chiffres peu lisibles sur un scan.
   Une même désignation écrite autrement est reconnue : « 20x50x20 » et « 20x20x50 », « 2500 x 1200 mm » et « 2500x1200 »,
   « 500 g » et « 0,5 kg », « 33 cl », « 330 ml » et « 0,33 L ». Pour le bâtiment, « agglo », « parpaing » et « bloc béton »
   désignent le même article (mais jamais un panneau aggloméré), comme « placo » et « plaque de plâtre ». Pour les autres
   mots, voyez **Activité** plus bas.
   **Jamais deux articles confondus** : si les dimensions ou les valeurs chiffrées diffèrent (bloc de 15 et bloc de 20,
   sac de 25 kg et de 35 kg, HA 10 et HA 12, Ø100 et Ø110, riz de 500 g et de 1 kg, farine T45 et T55, bouteille de
   33 cl et de 50 cl, bidon de 5 L et de 5 kg), ce sont deux articles différents ; la ligne est
   « prix manquant », avec l'article proche signalé à côté. Une simple ressemblance n'est jamais déclarée « trop chère »
   ni « conforme » : elle reste « à vérifier » jusqu'à ce que quelqu'un confirme l'article. Une fois confirmé (par une
   personne qui gère les prix), il est retenu pour les factures suivantes du même fournisseur.
   **Jamais deux fournisseurs confondus** : chaque document n'est comparé qu'à la liste de prix de son fournisseur,
   reconnu d'abord par son SIRET ; sans SIRET, si plusieurs fournisseurs sont cités dans le document (une marque dans
   une ligne, par exemple), l'application demande lequel au lieu de choisir.
3. **Récapitulatif par chantier, magasin, projet ou dossier** (selon l'activité) : chaque facture peut porter un nom,
   lu sur le document (« Chantier : », « Affaire : », « Votre référence : », adresse de livraison…) ou tapé à l'import, ce
   qui donne le total des achats par regroupement et par fournisseur, ainsi que la liste des articles achetés. Les avoirs
   sont déduits et les devis comptés à part.
4. **Exports Excel** : contrôle d'une facture (pour réclamer un avoir), tous les écarts d'un fournisseur, les prix
   manquants (pour les demander au fournisseur), le récapitulatif d'un chantier (magasin, projet…), la liste de prix.

Le logiciel vérifie aussi que la somme des lignes lues est égale au total HT imprimé sur la facture. C'est le meilleur
contrôle pour s'assurer qu'aucune ligne n'a été oubliée.

5. **Import automatique** : les factures reçues par mail (pièces jointes) ou déposées dans un **dossier surveillé**
   (scanner réseau, synchronisation) sont importées toutes seules. Au téléphone, le bouton **Photographier une facture**
   ouvre l'appareil photo, puis **Photographier la page suivante** ajoute les autres pages à la même facture.
6. **Suivi** : pour chaque facture, réclamation au fournisseur (à réclamer, réclamé, avoir obtenu) et paiement.
7. **Comparer les offres** : tapez un article (« agglo 20 », « BA13 », un code) et voyez le prix convenu chez chaque
   fournisseur, le moins cher en premier, unité par unité. Ou cochez plusieurs devis : ils sont mis côte à côte article
   par article, avec le meilleur prix de chaque ligne, le total si l'on achète chaque article au moins cher, et
   l'économie par rapport au devis complet le moins cher (export Excel).
8. **Courrier de réclamation** : depuis une facture, ou pour toutes les factures d'un fournisseur pas encore
   réclamées, une lettre qui liste les lignes facturées trop cher et demande l'avoir. Dans la langue choisie : lettre à
   imprimer ou à enregistrer en PDF (en-tête de votre entreprise, adresse du fournisseur), texte à copier, ou mail
   envoyé par l'application avec le rapport de contrôle Excel de chaque facture. Les factures passent à « Réclamé ».
9. **Résumé par mail** : chaque compte peut recevoir, chaque jour ou chaque semaine, ce qui s'est passé dans ses
   chantiers et ses fournisseurs : documents reçus, écarts à réclamer, réclamations en attente, prix manquants
   (sans les montants s'il n'a pas le droit de les voir). Sans rien de nouveau, aucun mail n'est envoyé.

## Activité

À la première ouverture, l'application demande votre activité ; elle se change dans **Paramètres → Activité**.

| Activité | Les factures sont regroupées par | Mots équivalents déjà reconnus |
|---|---|---|
| Bâtiment et travaux | chantier | agglo = parpaing = bloc béton ; placo = plaque de plâtre ; fer à béton |
| Commerce (grossiste, épicerie, restaurant…) | magasin | — |
| Particulier | projet | — |
| Autre activité | dossier | — |

- **Le mot des regroupements** se change à la main (au singulier et au pluriel) : « rayon », « restaurant », « client »…
  Il remplace « chantier » partout : menus, recherche, exports Excel, courriers, résumés par mail.
- **Mots équivalents** : une ligne par article que vos fournisseurs écrivent de plusieurs façons, le premier mot sert de
  nom commun. Par exemple `pdt = pomme de terre = pommes de terre`. Ils valent pour toutes les activités et toutes les
  factures sont vérifiées à nouveau à l'enregistrement. Un mot équivalent ne rapproche jamais deux poids, volumes ou
  dimensions différents.
- Poids et volumes sont comparés dans la même unité quelle que soit l'activité : 500 g = 0,5 kg, 33 cl = 0,33 L.
- L'édition privée commence en « Bâtiment et travaux », l'édition libre en « Autre activité » tant que rien n'est choisi.
  Une base d'avant ce réglage qui contient déjà des chantiers reste en « Bâtiment et travaux ».

## Plusieurs entreprises

Une seule installation peut servir plusieurs entreprises (une entreprise de bâtiment et une épicerie, par exemple).

- **Chaque entreprise a tout à elle** : fournisseurs, prix négociés, factures, chantiers (magasins, projets…), réglages,
  activité, boîte mail et dossier surveillé, en-tête des courriers. Rien ne se mélange : chacune a sa propre base.
- **On change d'entreprise en haut du menu.** Chaque onglet du navigateur garde la sienne.
- **Chaque compte ne voit que ses entreprises** (cochées dans Utilisateurs ; un administrateur les voit toutes), avec
  ses chantiers et fournisseurs autorisés entreprise par entreprise.
- **Une facture va dans l'entreprise ouverte.** Si elle est adressée à une autre entreprise de l'application (son nom,
  un autre nom ou son SIREN lus sur le document ; l'acheteur pour une facture électronique), une **fenêtre rouge** le
  signale et propose de la **déplacer** dans la bonne entreprise (lignes, corrections et pages suivent), de la garder ou
  de la supprimer. Les factures arrivées par mail ou par le dossier surveillé portent le même avertissement en rouge.
- **Toutes les entreprises** : chacun peut afficher, dans Mon compte, un écran qui additionne les chiffres de toutes ses
  entreprises (jamais des devises différentes ensemble).
- **Paramètres → Entreprises** (administrateurs) : nom, SIRET, autres noms écrits sur les factures ; ajouter une
  entreprise (elle part vide, avec les tolérances et l'OCR de l'entreprise ouverte) ou la retirer (sa base est rangée
  dans le dossier `corbeille` des données, rien n'est effacé). La première entreprise ne peut pas être retirée.
- Une entreprise sans serveur d'envoi à elle envoie ses mails avec celui de la première. Le résumé par mail arrive
  entreprise par entreprise, avec son nom dans l'objet.
- Données : la base principale `vdf.sqlite3` (comptes, journal, première entreprise) et une base par autre entreprise
  dans le dossier `entreprises`. La sauvegarde (Paramètres) les contient toutes.

## Comptes et droits

- **Premier administrateur** : à la première ouverture, l'application demande de créer le compte administrateur
  (ou l'installeur le crée, si on l'a choisi). Celui qui installe n'en devient pas l'administrateur s'il ne le veut pas :
  il peut laisser ce choix à la personne qui ouvrira l'application la première fois, ou lui donner un **mot de passe
  provisoire** qu'elle changera à sa première connexion. Depuis un autre appareil que l'ordinateur où tourne
  l'application (téléphone, serveur Docker), il faut aussi le **code d'installation** écrit dans le dossier des données
  (`code-installation.txt`) et affiché au démarrage.
- **Rôles** (modèles de départ, modifiables case par case) : Administrateur, Gestionnaire, Acheteur, Comptable,
  Responsable de chantier (de magasin, de projet… selon l'activité), Lecture seule.
- **Droits** : voir, importer, corriger, supprimer les documents ; voir les prix et montants ; voir ou modifier les
  listes de prix ; gérer les fournisseurs ; renommer les chantiers (magasins, projets…) ; suivre les réclamations et paiements ; exporter ;
  régler l'application ; gérer des utilisateurs ; voir le journal.
- **Ce que chacun voit** : tous les chantiers (magasins, projets…) ou seulement certains, tous les fournisseurs ou seulement certains.
  Un document peut être rendu **confidentiel** : seuls la personne qui l'a importé, les personnes choisies et les
  administrateurs le voient. Sans le droit « voir les prix et les montants », les prix sont masqués partout.
- **Délégation** : un compte qui gère des utilisateurs crée des comptes à son tour, sans jamais donner plus que ses
  propres droits ; s'il perd un droit, les comptes qu'il a créés le perdent aussi.
- **Compte temporaire** (date de fin), compte désactivé, blocage de 5 minutes après 5 mots de passe faux.
- **Double authentification** (Mon compte) : en plus du mot de passe, un code à 6 chiffres donné par une application du
  téléphone (Google Authenticator, Microsoft Authenticator, FreeOTP, Aegis…), norme TOTP, sans service extérieur.
  On scanne un QR code, on tape un premier code, et l'application donne 10 **codes de secours** à usage unique pour le
  jour où le téléphone est perdu. Un code déjà utilisé est refusé ; les codes faux bloquent le compte comme les mots de
  passe faux. Téléphone et codes de secours perdus : un administrateur l'enlève (Utilisateurs → le compte), ou, sur
  l'ordinateur qui héberge l'application, `tutarli --desactiver-double-auth IDENTIFIANT`.
- **Journal des actions** : connexions (et refus), comptes, imports, corrections, prix, réglages, exports.
- **Administrateur oublié** : déposez un fichier vide `reinitialiser-admin` dans le dossier des données (ou lancez
  `tutarli --reinitialiser-admin`) : à la prochaine ouverture, l'application propose d'en créer un
  nouveau. Les autres comptes et les données sont gardés.

## Import automatique

**Paramètres → Import automatique** :
- **Boîte mail (IMAP)** : serveur, identifiant, mot de passe (jamais réaffiché, pas écrit en clair dans la base),
  dossier, fréquence, expéditeurs acceptés. Après l'import, le mail est marqué comme lu ou rangé dans un dossier.
  Un même mail n'est jamais importé deux fois. Gmail : mot de passe d'application. Microsoft 365 et Outlook.com
  refusent ce type de connexion : faites suivre les factures vers une autre boîte, ou utilisez le dossier surveillé.
- **Dossier surveillé** : chaque fichier déposé est importé puis rangé dans `importes/` ; un fichier illisible va dans
  `erreurs/` avec un petit fichier texte qui explique pourquoi. Un fichier posé dans un sous-dossier est rattaché au
  chantier du même nom (`surveillance/Maison Dupont/facture.pdf`).

## Courriers et mails

**Paramètres → Courriers et mails** (administrateurs) :
- **Votre entreprise** : nom, adresse, ville, téléphone, adresse de réponse et signataire, en haut des courriers.
- **Envoi des mails** : serveur d'envoi (SMTP) de la boîte de l'entreprise, avec un bouton d'essai. Le mot de passe
  n'est pas écrit en clair dans la base. Gmail et Outlook demandent un « mot de passe d'application ». Sans serveur
  d'envoi, le courrier s'imprime ou s'ouvre dans votre messagerie.
- **Résumé périodique** : jour et heure d'envoi, adresse de l'application pour les liens des mails. Chacun s'abonne dans
  **Mon compte** (ou un responsable le fait dans la fiche du compte). Un résumé manqué, ordinateur éteint, part au
  démarrage suivant.

L'adresse mail et l'adresse postale de chaque fournisseur se règlent dans sa fiche (bouton **Modifier**).

## Formats acceptés

| Document | Formats |
|---|---|
| Facture électronique (obligatoire en réception depuis le 1er septembre 2026) | Factur-X / ZUGFeRD (PDF avec XML), UBL, CII |
| PDF reçu par mail | PDF texte |
| Papier scanné, photo de téléphone | PDF scanné, JPEG, PNG, TIFF, WebP… (OCR). Une facture de plusieurs pages peut être photographiée page par page : les pages suivantes s'ajoutent à la même facture |
| Export tableur | Excel (.xlsx, .xls), CSV, avec plusieurs factures dans un même fichier possibles |

## OCR multilingue

La langue de lecture des factures est **indépendante de la langue de l'interface**. Avec l'application en français, elle lit
aussi une facture en turc, en arabe, en allemand, en russe…

- Plus de 120 langues (moteur Tesseract), téléchargeables depuis **Paramètres → Lecture OCR**. Par défaut : français, turc, anglais.
- Langues turques : turc, azéri, kazakh, kirghiz, ouzbek, tatar et ouïghour ont leur propre modèle. Le turkmène, le gagaouze,
  le tatar de Crimée, le karakalpak, le bachkir, le tchouvache, l'iakoute… passent par le modèle de leur alphabet (latin ou cyrillique).
- L'écriture du document (latine, arabe, cyrillique…) et son orientation sont détectées automatiquement. Une photo prise de
  travers est redressée.
- Vocabulaire des factures reconnu en plusieurs langues : « fatura », « KDV hariç », « şantiye », « adet », « Rechnung »,
  « Baustelle », « фактура », « فاتورة »… Les chiffres arabes ٠١٢٣ sont convertis.
- Chaque chiffre lu reçoit une certitude. Une ligne douteuse passe en « À vérifier » au lieu de produire un faux écart.
- La page **Lecture OCR** montre ce que le logiciel a lu, avec les mots incertains surlignés.
- Les montants restent dans **la devise du document** (EUR, TRY…) : on n'additionne jamais des euros et des livres turques.

Limite connue : Tesseract lit mal les chiffres arabes orientaux (٠١٢٣) imprimés. Ces lignes ne sont pas reconnues et
l'application le signale ; les chiffres occidentaux en contexte arabe sont bien lus.

## Sauvegarde chiffrée

**Paramètres → Sauvegarde** (administrateurs) :

- **Télécharger la sauvegarde chiffrée** : un seul fichier `.vdfbak` avec tout dedans — les bases de toutes les
  entreprises, les PDF et photos d'origine, et la clé qui permet de relire les mots de passe des boîtes mail.
  Il est chiffré par un mot de passe choisi au moment de la sauvegarde (10 caractères au moins, jamais gardé par
  l'application) : sans lui, rien n'est lisible, pas même la liste des fichiers. Notez-le en lieu sûr.
- **Restaurer une sauvegarde** : fichier `.vdfbak` et son mot de passe. Tout est déchiffré et contrôlé avant de toucher
  aux données ; les données actuelles sont d'abord copiées dans le dossier `avant-restauration` du dossier des données.
  Une sauvegarde venant d'un autre ordinateur garde ses mots de passe de boîtes mail. Après la restauration, on se
  reconnecte avec les comptes de la sauvegarde.
- Chiffrement : AES-256-GCM par blocs d'1 Mo, clé tirée du mot de passe par scrypt. Un fichier modifié, coupé ou
  rallongé est refusé.
- Sans l'application (ordinateur en panne, par exemple), avec Python et le paquet `cryptography` :
  `python -m vdf.backup dechiffrer sauvegarde.vdfbak archive.zip` (depuis le dossier `backend`) donne une archive zip
  ordinaire : `base/` (bases à remettre dans le dossier des données), `documents/` (à remettre dans `fichiers`).
- Une copie non chiffrée de la base reste possible (déconseillé : elle se lit sans mot de passe).

## Connexion sécurisée (HTTPS)

**Paramètres → Connexion sécurisée** (administrateurs), utile surtout quand l'application est ouverte depuis
d'autres appareils du réseau (téléphone, autre ordinateur, Raspberry Pi au bureau) :

- **Activer** : l'application crée sa propre autorité de certification locale et un certificat pour ses adresses
  (renouvelé tout seul). Elle s'applique au prochain lancement ; l'adresse devient `https://…`.
- **Ne plus avoir d'avertissement du navigateur** : téléchargez le certificat à installer et installez-le une fois sur
  chaque appareil (la marche à suivre pour Windows, Mac, Android et iPhone est indiquée). Cette autorité ne peut
  signer que pour les adresses du réseau local (`localhost`, `.local`, `192.168.…`, `10.…`…) : même volée, sa clé ne
  permettrait pas de se faire passer pour un site internet.
- Une adresse absente du certificat (par exemple celle du serveur Docker) : Paramètres propose de l'ajouter ;
  ou `VDF_HTTPS_NOMS=192.168.1.20,serveur.local`.
- Votre propre certificat (Let's Encrypt…) : `VDF_HTTPS_CERT` et `VDF_HTTPS_KEY`. Derrière un relais HTTPS (Caddy,
  nginx, Traefik), laissez la connexion sécurisée désactivée.

## Installation

Les installeurs sont fabriqués par GitHub à chaque version (onglet **Releases** du dépôt) :

| Fichier | Pour |
|---|---|
| `tutarli-<version>-windows-x64-setup.exe` | Windows 10 et 11 |
| `tutarli_<version>_all.deb` | Debian, Ubuntu, Mint, **Raspberry Pi OS** (PC, ARM 32 et 64 bits) |
| `tutarli-<version>-1.noarch.rpm` | Fedora, RHEL, Rocky, Alma |
| `tutarli-<version>-linux.sh` | toutes les distributions Linux (installation guidée) |
| `tutarli-<version>-source.tar.gz` | code source |

### Windows
Double-cliquez sur l'installeur (en français, anglais, turc, espagnol, portugais ou italien). Installation personnalisée :
- **pour tous les utilisateurs** de l'ordinateur ou **pour moi seulement** ;
- le dossier du programme et le **dossier des données** (en installation pour tous, chaque compte Windows peut y écrire) ;
- la **langue de l'application** (toutes les langues de l'édition) ;
- l'**administrateur** : créé maintenant (identifiant, mot de passe, provisoire ou non), ou à la première ouverture ;
- les **langues de lecture** des factures (OCR) et un **dossier surveillé** (facultatif) ;
- le port, l'accès depuis les autres appareils du réseau (règle de pare-feu), le démarrage avec Windows,
  l'installation du moteur OCR.
Une réinstallation ou une mise à jour reprend les réponses précédentes et ne touche pas aux comptes existants.

L'application tourne en arrière-plan avec une icône près de l'horloge (**Ouvrir** / **Quitter**) et s'ouvre dans le navigateur.
Ses réglages sont dans `config.env`, dans le dossier d'installation.

Sans installeur, depuis le code source : `scripts\lancer-windows.bat` (Python 3 requis).

### Linux et Raspberry Pi (3 minimum, ARM 32 et 64 bits)
```bash
sudo apt install ./tutarli_0.1.0_all.deb        # Debian, Ubuntu, Raspberry Pi OS
sudo dnf install ./tutarli-0.1.0-1.noarch.rpm    # Fedora
sh tutarli-0.1.0-linux.sh                        # toutes distributions, installation guidée
```
Les paquets installent l'OCR, une entrée de menu et un service. Pour un serveur ou un Raspberry Pi accessible sur le réseau,
réglez `/etc/tutarli/config.env` (`VDF_HOST=0.0.0.0`, port, langues), puis lancez
`sudo systemctl enable --now tutarli`.

Depuis le code source : `./scripts/installer-linux.sh` (installation guidée dans la langue choisie : dossier du
programme et des données, port, accès réseau, service, langues OCR, dossier surveillé, administrateur maintenant ou à
la première ouverture ; `--help` pour les options). Avec `sudo`, l'installation est faite pour tous les utilisateurs :
un utilisateur système `tutarli` fait tourner le service et le groupe `tutarli` peut écrire dans les données.
Ou simplement `./scripts/lancer.sh`.

### Docker, Portainer, Podman
```bash
docker compose up -d                  # puis http://IP-du-serveur:8470
VDF_PORT=9000 docker compose up -d    # autre port
podman-compose up -d                  # avec Podman
```
Dans Portainer : **Stacks → Add stack**, collez `docker-compose.yml`, puis réglez `VDF_PORT`, `VDF_EDITION`, `VDF_LANG`,
`VDF_OCR_LANGS` et `VDF_SURVEILLANCE` (dossier de l'hôte surveillé). À la première ouverture depuis un autre appareil,
le code d'installation est dans le journal du conteneur (`docker logs tutarli`).
Les données (base, fichiers, langues OCR téléchargées) sont dans le volume `vdf-data`.
L'image est construite pour PC (amd64), ARM64 et Raspberry Pi 32 bits (arm/v7) par GitHub Actions à chaque version
(`.github/workflows/` : `tests.yml` à chaque envoi, `release.yml` et `docker.yml` à chaque étiquette `v*`).
Mise en ligne sur GitHub, pas à pas : [docs/github.md](docs/github.md).

### Réglages (variables d'environnement)
| Variable | Rôle | Défaut |
|---|---|---|
| `VDF_PORT` | port | 8470 |
| `VDF_HOST` | `127.0.0.1` (cet ordinateur) ou `0.0.0.0` (réseau) | 127.0.0.1 (0.0.0.0 dans Docker) |
| `VDF_EDITION` | `public` (Tutarlı) ou `prive` (édition privée) | celle du paquet installé |
| `VDF_LANG` | langue de l'interface par défaut (`fr`, `en`, `tr`…) | langue du navigateur |
| `VDF_DATA_DIR` | dossier des données | `%LOCALAPPDATA%\Tutarli` ou `~/.local/share/tutarli` |
| `VDF_OCR_LANGS` | langues de lecture au premier lancement | `fra,tur,eng` |
| `VDF_WATCH_DIR` | dossier surveillé (active l'import automatique depuis ce dossier) | aucun |
| `VDF_NO_AUTO` | si défini : pas d'import automatique | — |
| `VDF_HTTPS` | `auto` : connexion sécurisée avec le certificat créé par l'application ; `non` : http:// (sinon, choix fait dans Paramètres) | — |
| `VDF_HTTPS_NOMS` | adresses à ajouter au certificat, séparées par des virgules | — |
| `VDF_HTTPS_CERT`, `VDF_HTTPS_KEY` | votre propre certificat et sa clé (fichiers PEM) | — |

Ces réglages peuvent aussi être écrits dans un fichier `config.env` (lignes `NOM=valeur`). Il est cherché à côté du
programme, puis dans `/etc/tutarli/`, puis dans le dossier des données.

## Langues de l'interface
- **Tutarlı** (édition libre) : français, anglais, espagnol, portugais, italien, arabe, et les langues turciques : turc, azéri,
  kazakh, kirghiz, ouzbek, tatar, ouïghour, turkmène.
- **Édition privée** : français, anglais et turc.

Chaque personne choisit sa langue en bas du menu ou dans les Paramètres. Les remarques sur les lignes, les avertissements,
les erreurs, les exports Excel, l'installeur Windows (français, anglais, turc, espagnol, portugais, italien) et le menu de
l'icône suivent la langue choisie. L'arabe et l'ouïghour s'affichent de droite à gauche. Les traductions des langues
turciques, de l'arabe et de l'ouïghour gagneront à être relues par une personne dont c'est la langue maternelle : il suffit
de corriger le fichier `backend/vdf/locales/<code>.json`.

## Éditions
Les fichiers `backend/vdf/editions/public.json` (Tutarlı) et `prive.json` (édition privée) définissent le nom affiché, le
nom technique (`slug` : paquets, commande, service, dossiers ; `win_name` : programme et dossiers Windows), le logo, les
langues de l'interface et les fonctions de chaque édition. Le nom de l'édition privée n'est écrit que dans `prive.json` :
les installeurs le lisent au moment de la fabrication. Logos : `assets/` (source) et `backend/vdf/static/brand/`.
Les données d'une version d'essai d'avant le nom Tutarlı (dossier `VerificateurDevisFacture`) sont reprises telles quelles.

## Développement
```bash
cd frontend && npm install && npm run build      # interface (Svelte) → backend/vdf/static
cd backend && pip install -r requirements-dev.txt && python -m pytest -q
python -m tests.samples exemples                 # factures d'exemple fictives (FR)
python -m tests.samples_intl exemples            # factures d'exemple fictives (TR, RU, AR)
python -m tests.samples_negoce exemples          # documents fictifs façon négoce : tarif, facture 2 pages, photos, devis, avoir
bash packaging/linux/build.sh [public|prive]     # paquets Linux dans dist/
cd packaging/windows && pyinstaller --distpath ../../dist --workpath ../../build vdf.spec   # programme Windows (VDF_EDITION=prive : édition privée)
python packaging/windows/messages.py             # textes et noms des éditions pour l'installeur Windows
iscc /DEdition=public packaging\windows\installer.iss   # installeur Windows (Inno Setup 6)
```
Technologies : Python (FastAPI, SQLite), interface web Svelte, OCR Tesseract.
Pour participer : [CONTRIBUTING.md](CONTRIBUTING.md). Pour signaler une faille : [SECURITY.md](SECURITY.md).

## Crédits, licence et avertissement
- Auteur : **David HARPUTOGLU, aidé par IA**. Contact : kasparof57@gmail.com
- **Édition publique : logiciel libre** sous licence **GNU Affero General Public License, version 3 ou (à votre choix)
  toute version ultérieure** (AGPL-3.0-or-later). Texte complet : fichier [`LICENSE`](LICENSE). Vous pouvez utiliser, étudier,
  modifier et redistribuer le logiciel ; toute version redistribuée doit rester sous la même licence, avec son code source.
  Sur un serveur, la règle est la même : une version modifiée proposée à d'autres personnes à travers le réseau doit leur
  donner accès à son code source (lien « Code source » dans **Paramètres → À propos**).
- **Édition privée** : propriétaire, usage réservé.
- Logo AGPLv3 : José Obed pour la Free Software Foundation, domaine public
  ([source](https://www.gnu.org/graphics/license-logos.html)).
- Ce logiciel aide à repérer des écarts de prix. Il ne remplace pas la vérification humaine des factures avant toute réclamation
  ou tout paiement. Il est fourni « tel quel », sans garantie.
- Les fichiers d'exemple (fournisseurs, chantiers, prix) sont entièrement fictifs.
