## ADDED Requirements

### Requirement: Report d'une tâche
Le système SHALL permettre de reporter une tâche non close à une date. Jusqu'à cette date, elle MUST NOT figurer dans les récentes, les importantes, ce qui attend l'utilisateur ni les échéances ; elle SHALL rester trouvable (arborescence, recherche, `est:reporte`) et revenir d'elle-même à la date dite.

#### Scenario: Report puis retour
- **WHEN** une tâche est reportée à une date future
- **THEN** elle sort des listes, puis y revient dès que la date est atteinte
