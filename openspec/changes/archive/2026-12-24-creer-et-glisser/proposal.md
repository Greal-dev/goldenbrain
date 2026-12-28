# Créer et ranger depuis le volet d'exploration

## Why

Le volet d'exploration montrait l'arborescence sans permettre d'y créer un projet, ni une routine, ni d'y ranger quoi que ce soit : il fallait passer par l'explorateur de fichiers ou par la fiche de chaque tâche. Une note déplacée à la main cassait les liens vers elle.

## What Changes

- « + Nouveau » (et un « + » sur chaque dossier) : tâche, routine ou projet. Une routine se règle en clair (fréquence, jour, heure).
- Un projet est un dossier et sa fiche.
- Glisser-déposer d'une tâche, d'une note ou d'un document vers un projet ou un dossier, avec « Annuler ».
- Les liens `[[chemin]]` vers ce qui a bougé sont réécrits.
- `gb projet`, et `gb deplacer` étendu aux notes et aux documents.

## Capabilities

### Modified Capabilities

- `pilotage` : création et rangement depuis le volet d'exploration.
- `taches` : les liens suivent une tâche déplacée.
