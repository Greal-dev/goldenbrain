## ADDED Requirements

### Requirement: Chaîne hiérarchique d'une tâche
Le système SHALL fournir, pour toute tâche, les tâches ouvertes de chaque niveau supérieur (du plus proche à la racine) et l'organigramme imbriqué des niveaux inférieurs qui portent des tâches ouvertes.

#### Scenario: Tâche opérationnelle
- **WHEN** l'utilisateur ouvre une tâche d'un niveau terminal
- **THEN** il voit les tâches du niveau parent, puis celles de chaque niveau jusqu'à la racine

#### Scenario: Tâche de management
- **WHEN** l'utilisateur ouvre une tâche de la racine
- **THEN** il voit les niveaux inférieurs imbriqués avec leurs tâches ouvertes, sans les niveaux qui n'en ont pas

### Requirement: Tâche mère et sous-tâches
Le système SHALL rattacher une tâche à une tâche mère par le champ de parenté, résolu par nom de fichier d'abord dans le même niveau ; une tâche mère inconnue MUST être refusée à l'écriture.

#### Scenario: Création d'une sous-tâche
- **WHEN** une tâche est créée avec une tâche mère
- **THEN** le champ de parenté porte le nom de fichier de la mère, et la mère liste la nouvelle tâche parmi ses sous-tâches

#### Scenario: Mère inconnue
- **WHEN** une tâche est créée avec une tâche mère qui n'existe pas
- **THEN** la création est refusée
