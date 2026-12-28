# routines Specification

## Purpose
Faire d'une tâche une routine planifiée et lui attacher une automatisation.

## Requirements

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

### Requirement: Routine illisible inerte
Le système SHALL tenir pour inactive toute routine dont l'expression n'est pas lisible : elle MUST NOT se déclencher ni être annoncée parmi les routines.

#### Scenario: Rythme sans heure
- **WHEN** une tâche porte la valeur `hebdomadaire` dans son champ de routine
- **THEN** aucune exécution n'est lancée et la tâche est marquée `routine_active: false`

### Requirement: Pause générale des routines
Le système SHALL permettre de suspendre tous les déclenchements de routines ; à la reprise, les occurrences passées pendant la pause MUST NOT être rattrapées.

#### Scenario: Occurrence pendant la pause
- **WHEN** l'heure d'une routine arrive alors que les routines sont en pause
- **THEN** rien n'est lancé

#### Scenario: Reprise
- **WHEN** la pause est levée après une occurrence manquée
- **THEN** la routine ne part qu'à son occurrence suivante

### Requirement: Remonter d'une occurrence à sa routine
Le système SHALL afficher, en tête de la fiche et de la discussion d'une occurrence, un lien vers sa routine.

#### Scenario: Occurrence ouverte
- **WHEN** l'utilisateur ouvre une occurrence
- **THEN** un clic sur le lien d'en-tête ouvre la fiche et la discussion de la routine

### Requirement: Corriger la procédure d'une routine
Le système SHALL permettre à l'agent d'une routine, même pilote, de corriger un passage de la fiche de celle-ci ; le passage doit être présent une seule fois, et ni le frontmatter ni le registre ne changent.

#### Scenario: Remarque de l'utilisateur
- **WHEN** une étape est ajoutée au déroulé de la routine
- **THEN** l'occurrence suivante contient cette étape

#### Scenario: Passage ambigu
- **WHEN** le passage cité est absent ou présent plusieurs fois
- **THEN** la correction est refusée et le fichier est inchangé
