## ADDED Requirements

### Requirement: Routine portée par la tâche
Le système SHALL déclencher une tâche ouverte selon son champ de routine (cron à cinq champs, ou `quotidien HH:MM`, `hebdo <jour> HH:MM`, `mensuel <J> HH:MM`) ; une expression invalide MUST être refusée à l'écriture.

#### Scenario: Occurrence échue
- **WHEN** l'heure d'une routine arrive
- **THEN** la tâche est lancée une fois

#### Scenario: Rattrapage après un arrêt
- **WHEN** l'application redémarre après avoir manqué une ou plusieurs occurrences
- **THEN** la routine est lancée une seule fois

#### Scenario: Tâche close
- **WHEN** une tâche dotée d'une routine est close
- **THEN** sa routine ne se déclenche plus

### Requirement: Automatisation
Le système SHALL exécuter la commande du champ d'automatisation dans le dossier du niveau, à la demande ou par la routine, et SHALL consigner le résultat au registre.

#### Scenario: Routine avec automatisation
- **WHEN** une routine échoit sur une tâche qui a une automatisation
- **THEN** la commande est exécutée à la place de l'agent et une ligne de registre donne son code de sortie
