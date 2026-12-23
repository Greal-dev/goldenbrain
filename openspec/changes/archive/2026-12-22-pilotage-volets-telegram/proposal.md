# Pilotage hiérarchique, volets à la manière d'une application de bureau, pont Telegram

## Why

Demandes de l'utilisateur : la vue « Tout » de l'explorateur n'affichait aucun élément ; l'interface doit se rapprocher des applications de bureau (rail de vues, explorateur en cascade, discussion, affichage des documents, volets réglables et masquables) ; un agent parent ne doit rien exécuter lui-même mais discuter et confier des tâches à des agents enfants ; un bot Telegram doit permettre la gouvernance globale du second cerveau.

## What Changes

- Pilotage : le responsable d'un niveau et une tâche qui a des sous-tâches ouvertes sont des pilotes ; règles dédiées, outils d'écriture refusés quand le harnais le permet, alerte si un pilote écrit.
- Aperçu des documents : texte borné, bureautique convertie en PDF hors du cerveau, types passifs lisibles par le navigateur.
- Pont Telegram : conversations autorisées seulement, jeton lu par la commande de secrets.
- Interface : rail de vues, explorateur unique en cascade (« Tout » montre tâches, notes et documents), volet de discussion, volet d'affichage, volets masquables.

## Capabilities

### New Capabilities

- `pilotage` : rôle de pilote et délégation.
- `telegram` : pont de messagerie.

### Modified Capabilities

- `cerveau` : aperçu des documents.
- `facades` : types servis sans bac à sable.
