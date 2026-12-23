# Structure d'une tâche : Definition of Done, déroulé, état, notes, historique

## Why

Le formalisme des tâches hérité de l'ancienne application mélange état courant, historique et faits durables : il faut tout relire pour savoir où en est une tâche. L'utilisateur a défini la structure cible : une tâche se définit par un déroulé et une Definition of Done ; son état vit au fil du travail ; ses notes sont jetables ; une fois terminée et validée, ses faits rejoignent l'historique du dossier et son fichier est archivé. La priorité ne sert qu'à l'ordre de passage quand la machine sature.

## What Changes

- Zones d'une tâche : « Fini quand », « Déroulé », « État », « Notes », « Registre » ; cases cochables une à une, zones réécrites sans toucher au reste.
- « Terminé » refusé tant que la Definition of Done n'est pas cochée.
- Validation : registre versé à l'historique du niveau, fichier archivé.
- Priorité `haute` / `basse` ; exécutions de fond retenues quand la machine sature, les plus prioritaires d'abord ; l'utilisateur jamais retenu.
- Vue des tâches récentes ; messages acceptés pendant un traitement.

## Capabilities

### Modified Capabilities

- `taches` : structure, Definition of Done, validation, récence.
- `harnais` : admission par priorité, file des messages.
