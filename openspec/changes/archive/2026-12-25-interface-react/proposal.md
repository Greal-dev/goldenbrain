# Nouvelle interface de bureau en React

## Why

L'interface actuelle est rapide mais datée ; l'édition se fait dans une simple zone de texte et chaque écran manipule la page à la main. Mesures du 25/12/2026 sur le poste : 119 ms pour ouvrir une liste de 237 tâches, 1,7 s pour 5 000 ; la maquette React fait 44 et 53 ms.

## What Changes

- Interface de bureau en React, TypeScript et Tailwind : deux volets par défaut, trois au choix ; à côté de l'ancienne, qui reste en service.
- Arborescence et listes qui ne dessinent que les lignes visibles ; édition dans CodeMirror.
- Sources dans `interface/`, résultat compilé versionné dans `gb/web/nouvelle*` : utiliser GoldenBrain ne demande toujours ni Node ni paquet.
- `GET /api/recents` accepte `limite` ; `GET /api/etat` donne le nombre de tâches qui attendent l'utilisateur.
- Le téléphone garde son interface. Le moteur de discussion reste commun aux trois.

## Capabilities

### Modified Capabilities

- `facades` : interface de bureau au choix.
