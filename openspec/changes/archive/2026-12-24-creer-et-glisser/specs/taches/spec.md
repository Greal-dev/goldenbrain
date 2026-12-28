## MODIFIED Requirements

### Requirement: Déplacement d'une tâche
Le système SHALL permettre de ranger une tâche dans un autre niveau sans réécrire son contenu, hormis les liens vers ce qui a bougé ; ses sous-tâches du même niveau et leurs conversations SHALL la suivre. Le déplacement SHALL être refusé tant qu'un agent travaille sur la tâche ou l'une de ses sous-tâches, et SHALL ne jamais écraser un fichier.

#### Scenario: Changement de projet
- **WHEN** l'utilisateur range une tâche dans un autre projet
- **THEN** son fichier change de dossier à l'identique et sa conversation s'ouvre au nouvel emplacement

#### Scenario: Nom déjà pris
- **WHEN** une tâche du même nom existe dans le niveau visé
- **THEN** le déplacement est refusé et les deux fichiers sont inchangés

#### Scenario: Liens vers la tâche
- **WHEN** une note cite la tâche par son chemin `[[…]]`
- **THEN** le lien mène au nouvel emplacement
