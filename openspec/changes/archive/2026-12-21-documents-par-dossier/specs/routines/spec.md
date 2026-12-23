## ADDED Requirements

### Requirement: Routine illisible inerte
Le système SHALL tenir pour inactive toute routine dont l'expression n'est pas lisible : elle MUST NOT se déclencher ni être annoncée parmi les routines.

#### Scenario: Rythme sans heure
- **WHEN** une tâche porte la valeur `hebdomadaire` dans son champ de routine
- **THEN** aucune exécution n'est lancée et la tâche est marquée `routine_active: false`
