# Remonter d'une occurrence à sa routine

## Why

Une remarque d'amélioration faite sur une occurrence est perdue à la suivante : elle doit aller à la routine. Le lien n'était qu'en bas de fiche, et l'agent de la routine, pilote tant qu'une occurrence est ouverte, ne pouvait pas corriger sa propre fiche.

## What Changes

- Lien vers la routine en tête de la fiche et de la discussion d'une occurrence.
- `gb corriger <id> "<passage>" "<nouveau passage>"`, permis au pilote ; consigne correspondante à l'agent d'une routine.

## Capabilities

### Modified Capabilities

- `routines` : lien vers la routine, correction de sa procédure.
