# Application mobile

## Why

L'interface étroite de Zéro montre les trois volets du bureau l'un après l'autre : quatre boutons en bas, l'écran d'ouverture est l'arborescence, une tâche se rejoint en changeant deux fois de volet. Rien ne la rend joignable hors du poste. L'utilisateur veut, depuis son téléphone, l'expérience de l'application Claude, avec ses projets, ses tâches et les fichiers de l'ordinateur.

## What Changes

- Sous 928 px, une coquille mobile remplace les volets : tiroir (projets, tâches, récents, recherche), trois onglets (Discussion, À traiter, Fichiers), zone de saisie au-dessus des onglets.
- L'application s'installe sur l'écran d'accueil (PWA) ; elle ne garde sur le téléphone que ses fichiers d'interface et les brouillons.
- Un accès distant éteint par défaut : réseau privé, téléphone associé par un code à usage unique, révocable, gestes sensibles confirmés ou réservés au poste.
- Les fichiers de l'ordinateur se parcourent dans une liste de dossiers déclarée, sans les secrets.
- Une notification sans contenu prévient quand une tâche attend l'utilisateur.
- Photo, fichier et message vocal se joignent depuis le téléphone.

Hors périmètre : voir ou commander l'écran de l'ordinateur (décision du 23/12/2026) ; application native ; conversation vocale en direct ; consultation hors ligne des tâches.

## Capabilities

### New Capabilities

- `mobile` : coquille mobile, installation, comportement sans l'ordinateur, notifications.
- `acces-distant` : porte distante, association, révocation, dossiers visibles, gestes.

## Impact

`gb/api.py` (porte distante, tâches à valider, dépôt de fichier), un module `gb/appareils.py`, `gb/config.py` (table `[distant]`), `gb/cli.py` (`gb appareil`), `gb/web/` (coquille mobile, manifeste, service worker). Aucune dépendance. L'usage sur le poste ne change pas.

Pièces : `comparaison.md`, `design.md`, `securite.md`, `maquette/index.html` (à ouvrir dans un navigateur).
