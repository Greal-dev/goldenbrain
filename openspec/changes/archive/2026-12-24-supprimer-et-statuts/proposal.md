# Supprimer une tâche, distinguer Terminé et Validé

## Why

Une tâche inutile ne pouvait pas disparaître. La liste des statuts montrait deux « Terminé » (`fait` et `terminee`) et pas « Validé » ; le second échappait à la Definition of Done et au bouton « Valider ».

## What Changes

- Suppression d'une tâche : corbeille du poste, sur ordinateur, téléphone (confirmation exigée par le serveur) et par `gb supprimer`, refusée aux agents.
- Un statut de même libellé et de même groupe qu'un statut porteur de rôle en est un synonyme.
- « Validé » figure dans la liste et passe par la même confirmation que le bouton ; la liste suit la vie d'une tâche.

## Capabilities

### Modified Capabilities

- `taches` : suppression, statuts sans doublon.
