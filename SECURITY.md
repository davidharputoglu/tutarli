# Sécurité

## Signaler une faille
Ne publiez pas la faille dans un ticket public. Utilisez **Security → Report a vulnerability** sur la page GitHub du
projet, ou écrivez à kasparof57@gmail.com. Vous recevrez une réponse sous 7 jours.

## Ce que l'application protège
- Comptes avec mot de passe (PBKDF2-SHA256), blocage temporaire après 5 essais, journal des actions.
- Double authentification au choix de chacun (TOTP, RFC 6238) : secret chiffré dans la base (AES-256-GCM), code déjà
  utilisé refusé, erreurs comptées et blocage de plus en plus long, 10 codes de secours gardés en empreintes ; aucune
  session n'est ouverte entre le mot de passe et le code (5 minutes pour le taper).
- Connexion sécurisée (HTTPS) intégrée : autorité de certification locale limitée au réseau local (contrainte de
  noms X.509), clés ECDSA P-256 lisibles par l'application seule, certificat renouvelé avant expiration ; cookie de
  session marqué « Secure » en HTTPS.
- Premier administrateur créé à la première ouverture ; depuis un autre appareil, il faut le code d'installation
  écrit sur la machine (`code-installation.txt` du dossier des données).
- Droits par compte, chantiers et fournisseurs autorisés, documents confidentiels, montants masqués.
- Mot de passe de la boîte mail jamais renvoyé à l'interface ni écrit en clair dans la base.

## Conseils d'installation
- Sur un réseau d'entreprise, gardez l'application derrière le pare-feu et activez la **connexion sécurisée**
  (Paramètres) dès qu'elle est ouverte depuis d'autres appareils. Pour un accès depuis internet, passez par un relais
  HTTPS (Caddy, nginx, Traefik) ou donnez-lui votre propre certificat (`VDF_HTTPS_CERT`, `VDF_HTTPS_KEY`).
- Activez la **double authentification** au moins pour les administrateurs (Mon compte).
- Sauvegardez régulièrement (Paramètres → Sauvegarde, réservé aux administrateurs) avec la **sauvegarde chiffrée** :
  AES-256-GCM, clé tirée du mot de passe par scrypt ; tout y est (bases, documents d'origine, clé des mails).
- Les bases ne sont pas chiffrées sur le disque : protégez l'ordinateur lui-même (session avec mot de passe,
  chiffrement du disque, BitLocker par exemple).
