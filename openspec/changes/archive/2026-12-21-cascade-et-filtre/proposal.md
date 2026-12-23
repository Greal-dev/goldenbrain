# Vue en cascade et filtre de navigation

## Why

Demande de l'utilisateur : afficher ou masquer les sous-tâches jusqu'au niveau voulu, et filtrer la navigation par type (tâches, notes, documents, tout).

## What Changes

- L'arbre porte, par niveau, le nombre de notes et de documents (propres et cumulés).
- Interface : réglage de profondeur de la cascade, filtre de type en tête de l'arbre.

## Capabilities

### Modified Capabilities

- `cerveau` : compteurs par type dans l'arbre.
