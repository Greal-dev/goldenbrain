# Documents lus dossier par dossier, routines illisibles inertes

## Why

Mesure sur le cerveau réel : lister un dossier du Drive monté coûte environ 0,65 s ; le parcours récursif des documents bloquait l'onglet. Par ailleurs le cerveau porte des rythmes sans heure (`mensuel`, `hebdomadaire`) qui ne doivent ni se déclencher ni être annoncés comme routines.

## What Changes

- `GET /api/documents` lit un seul dossier par requête et rend ses sous-dossiers à ouvrir (`sous`).
- Une tâche porte `routine_active` ; une routine illisible reste inerte et n'est pas annoncée.

## Capabilities

### Modified Capabilities

- `cerveau` : lecture des documents un dossier à la fois.
- `routines` : routine illisible inerte.
