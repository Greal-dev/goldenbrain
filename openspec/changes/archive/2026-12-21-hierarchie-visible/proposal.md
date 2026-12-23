# Hiérarchie, création et conversation de niveau rendues visibles

## Why

Premier essai de l'utilisateur : la hiérarchie entre tâches, la création d'une tâche et la conversation avec un niveau intermédiaire existaient mais ne se trouvaient pas.

## What Changes

- Une tâche expose sa chaîne hiérarchique : tâches des niveaux supérieurs, organigramme des niveaux inférieurs, tâche mère et sous-tâches (champ `parent`).
- Un niveau expose l'organigramme imbriqué de ses niveaux inférieurs.
- Interface : organigramme dans la vue d'un niveau, bloc « Hiérarchie » dans une tâche, bouton permanent « Nouvelle tâche », conversation du niveau affichée d'office dans le panneau de droite.

## Capabilities

### Modified Capabilities

- `taches` : chaîne hiérarchique et tâche mère.
