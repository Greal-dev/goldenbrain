# pilotage Specification

## Purpose
Faire travailler les agents en équipe hiérarchique : un parent discute, décide et délègue ; seuls les exécutants agissent sur les fichiers.

## Requirements

### Requirement: Un parent pilote et n'exécute pas
Le système SHALL tenir pour pilote le responsable d'un niveau et toute tâche qui a des sous-tâches ouvertes ; un pilote SHALL recevoir pour règle de ne rien réaliser lui-même et de confier le travail à des tâches subordonnées ; quand le harnais le permet, ses outils d'écriture MUST être refusés.

#### Scenario: Demande de production à un responsable de niveau
- **WHEN** l'utilisateur demande à un responsable de niveau de produire un fichier
- **THEN** le responsable crée une tâche au niveau qui convient et la lance, et c'est l'exécutant de cette tâche qui écrit le fichier

#### Scenario: Tâche qui reçoit une sous-tâche
- **WHEN** une tâche reçoit une sous-tâche ouverte
- **THEN** elle devient pilote, et les règles du pilote lui sont envoyées au message suivant même si sa session est en cours

#### Scenario: Rôle forcé
- **WHEN** une tâche porte `pilote: non` dans son frontmatter
- **THEN** elle reste exécutante même avec des sous-tâches

### Requirement: Écart d'un pilote signalé
Le système SHALL signaler dans la conversation tout fichier, hors tâches, créé ou modifié pendant l'exécution d'un pilote, sauf si une exécution subordonnée a tourné pendant ce temps : les changements reviennent alors à celle-ci.

#### Scenario: Pilote qui écrit lui-même
- **WHEN** un pilote crée un fichier sans qu'aucun subordonné n'ait tourné
- **THEN** une alerte nomme le fichier dans la conversation

#### Scenario: Subordonné qui écrit pendant que le pilote attend
- **WHEN** un subordonné crée un fichier pendant l'exécution du pilote
- **THEN** aucune alerte n'est émise et le fichier attend son tri chez le subordonné
