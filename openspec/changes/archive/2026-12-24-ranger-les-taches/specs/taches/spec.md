## ADDED Requirements

### Requirement: Déplacement d'une tâche
Le système SHALL permettre de ranger une tâche dans un autre niveau sans réécrire son contenu ; ses sous-tâches du même niveau et leurs conversations SHALL la suivre. Le déplacement SHALL être refusé tant qu'un agent travaille sur la tâche ou l'une de ses sous-tâches, et SHALL ne jamais écraser un fichier.

#### Scenario: Changement de projet
- **WHEN** l'utilisateur range une tâche dans un autre projet
- **THEN** son fichier change de dossier à l'identique et sa conversation s'ouvre au nouvel emplacement

#### Scenario: Nom déjà pris
- **WHEN** une tâche du même nom existe dans le niveau visé
- **THEN** le déplacement est refusé et les deux fichiers sont inchangés

### Requirement: Niveau de capture
Lorsqu'un niveau de capture est réglé, le système SHALL y placer toute tâche créée sans projet et n'en créer aucune à la racine. Le contexte donné aux agents SHALL demander que tout document traité quitte ce niveau, rangé dans son projet ou mis à la corbeille.

#### Scenario: Tâche sans projet
- **WHEN** une tâche est créée sans niveau alors que `capture` vaut « Inbox »
- **THEN** elle est rangée dans « Inbox » et la racine n'en porte aucune
