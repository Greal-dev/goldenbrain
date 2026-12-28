## ADDED Requirements

### Requirement: Tâches importantes
Le système SHALL permettre de marquer une tâche d'une étoile, inscrite dans son fichier, et fournir la liste des tâches étoilées de tous les niveaux. L'étoile SHALL s'éteindre quand la tâche est validée ou annulée ; une tâche terminée qui attend sa validation SHALL la garder.

#### Scenario: Étoile posée puis retirée
- **WHEN** l'utilisateur clique sur l'étoile vide à gauche d'un titre, puis de nouveau
- **THEN** la tâche entre dans la liste des importantes, puis en sort, et son fichier redevient identique

#### Scenario: Tâche annulée
- **WHEN** une tâche étoilée est validée ou annulée
- **THEN** elle quitte la liste et son fichier ne porte plus l'étoile
