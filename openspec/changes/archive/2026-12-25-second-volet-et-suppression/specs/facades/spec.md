## ADDED Requirements

### Requirement: Second volet de l'Atelier
L'Atelier SHALL pouvoir afficher un second élément à côté du premier. Enregistrer au clavier MUST ne concerner que le volet où l'utilisateur a agi en dernier. Fermer le second volet MUST NOT fermer l'onglet ni perdre une saisie.

#### Scenario: Deux saisies en cours
- **WHEN** les deux volets portent une saisie et que l'utilisateur, dans celui de droite, fait Ctrl+S
- **THEN** seul le fichier de droite est enregistré

#### Scenario: Le même élément
- **WHEN** l'utilisateur ouvre dans le volet principal l'élément affiché à côté
- **THEN** les deux volets échangent leur contenu

### Requirement: Suppression à portée dans l'Atelier
L'Atelier SHALL proposer la suppression d'une tâche depuis son statut, au clic droit et au clavier, toujours une tâche à la fois et après confirmation.

#### Scenario: Refus de la confirmation
- **WHEN** l'utilisateur annule
- **THEN** la tâche est inchangée

#### Scenario: Suppression confirmée
- **WHEN** l'utilisateur confirme
- **THEN** le fichier va à la corbeille et l'onglet de la tâche se ferme
