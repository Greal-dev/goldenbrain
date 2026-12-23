## ADDED Requirements

### Requirement: Pause générale des routines
Le système SHALL permettre de suspendre tous les déclenchements de routines ; à la reprise, les occurrences passées pendant la pause MUST NOT être rattrapées.

#### Scenario: Occurrence pendant la pause
- **WHEN** l'heure d'une routine arrive alors que les routines sont en pause
- **THEN** rien n'est lancé

#### Scenario: Reprise
- **WHEN** la pause est levée après une occurrence manquée
- **THEN** la routine ne part qu'à son occurrence suivante
