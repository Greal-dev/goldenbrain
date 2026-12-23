## ADDED Requirements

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
