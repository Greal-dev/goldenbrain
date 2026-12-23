## ADDED Requirements

### Requirement: Hiérarchie par l'arborescence
Le système SHALL rattacher chaque tâche au niveau (dossier) qui contient son dossier de tâches ; une tâche d'un niveau SHALL superviser les tâches de tous les niveaux inférieurs. La racine est le niveau « management », un niveau qui a des tâches en dessous est une « direction », un niveau terminal est « opérationnel ».

#### Scenario: Vue d'un niveau intermédiaire
- **WHEN** l'utilisateur ouvre un niveau qui a des sous-dossiers porteurs de tâches
- **THEN** il voit les tâches de ce niveau et, à part, celles des niveaux inférieurs

#### Scenario: Parler au responsable d'un niveau
- **WHEN** l'utilisateur envoie un message à un niveau sans passer par une tâche
- **THEN** un agent répond avec le contexte de ce niveau et aucun fichier n'est créé dans le cerveau

### Requirement: Registre succinct
Le système SHALL tenir dans chaque tâche un registre des actions : une ligne datée par action, 200 caractères au plus, ajoutée en fin de registre ; les lignes existantes MUST NOT être modifiées.

#### Scenario: Ajout d'une ligne longue
- **WHEN** une action de 500 caractères sur plusieurs lignes est consignée
- **THEN** une seule ligne de 200 caractères au plus est ajoutée et les lignes antérieures sont inchangées

#### Scenario: Action sans consignation par l'agent
- **WHEN** une exécution a modifié des fichiers sans que l'agent écrive au registre
- **THEN** l'application consigne elle-même une ligne

### Requirement: Statuts validés
Le système SHALL refuser un statut absent du vocabulaire configuré.

#### Scenario: Statut inconnu
- **WHEN** un statut hors vocabulaire est demandé
- **THEN** la modification est refusée et le fichier reste inchangé
