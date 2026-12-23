# taches Specification

## Purpose
Organiser le travail par niveaux de l'arborescence (management, direction, opérationnel) et garder dans chaque tâche la trace succincte de ce qui a été fait.

## Requirements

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

### Requirement: Structure en zones
Le système SHALL lire dans une tâche les zones « Fini quand », « Déroulé », « État » et « Notes », créer toute tâche neuve avec ces zones, et permettre de cocher une case ou de réécrire une zone sans modifier le reste du fichier.

#### Scenario: Case cochée
- **WHEN** une étape du déroulé est cochée
- **THEN** un seul caractère du fichier change

#### Scenario: État réécrit
- **WHEN** l'état d'une tâche est réécrit
- **THEN** seules les lignes de la zone « État » changent

### Requirement: Terminé exige la Definition of Done
Le système SHALL refuser le passage d'une tâche au statut « terminé » ou « validé » tant qu'une case de sa zone « Fini quand » n'est pas cochée ; une tâche sans cette zone MUST NOT être bloquée.

#### Scenario: Critère manquant
- **WHEN** une tâche dont un critère de fin n'est pas coché est déclarée terminée
- **THEN** le changement est refusé et le critère manquant est nommé

### Requirement: Validation vers l'historique et archivage
Le système SHALL, à la validation d'une tâche, ajouter les lignes de son registre à l'historique de son niveau, sans modifier les lignes existantes, puis déplacer son fichier vers le dossier d'archives configuré ; la validation MUST être refusée tant qu'une sous-tâche est ouverte.

#### Scenario: Tâche validée
- **WHEN** une tâche terminée est validée
- **THEN** ses faits figurent à la fin de l'historique du niveau et son fichier n'est plus parmi les tâches

#### Scenario: Sous-tâche ouverte
- **WHEN** une tâche qui a une sous-tâche ouverte est validée
- **THEN** la validation est refusée

### Requirement: Tâches récentes
Le système SHALL fournir les tâches par dernière activité connue (registre, conversation, modification), la plus récente d'abord ; une retouche de masse des fichiers MUST NOT compter comme une activité.

#### Scenario: Après un allègement
- **WHEN** toutes les tâches ont été retouchées par un allègement
- **THEN** l'ordre des tâches récentes reste celui de leur activité réelle
