# Ranger une tâche : déplacement et niveau de capture

## Why

Une tâche créée sans projet restait à la racine (« Direction générale »), sans moyen de la ranger depuis l'application. Un document traité restait dans l'Inbox : aucune règle ne demandait à l'agent de l'en sortir.

## What Changes

- Déplacement d'une tâche vers un autre niveau, sur ordinateur, téléphone et par `gb deplacer` ; ses sous-tâches et leurs conversations suivent.
- Réglage `capture` : une tâche créée sans projet va dans ce niveau (« Inbox »), jamais à la racine.
- Règle donnée aux agents : ce qui est traité quitte le niveau de capture.

## Capabilities

### Modified Capabilities

- `taches` : déplacement, niveau de capture.
