## ADDED Requirements

### Requirement: Admission selon la charge et la priorité
Le système SHALL retenir une exécution de fond (routine, délégation d'un agent) tant que la mémoire disponible, la charge du processeur ou le nombre d'exécutions simultanées dépasse les seuils configurés, et SHALL faire partir d'abord les tâches de priorité haute ; un message de l'utilisateur MUST NOT être retenu.

#### Scenario: Machine saturée
- **WHEN** deux exécutions de fond attendent, l'une de priorité basse arrivée la première, l'autre de priorité haute
- **THEN** à la libération des ressources, la haute part d'abord

#### Scenario: Message de l'utilisateur
- **WHEN** l'utilisateur écrit à une tâche alors que la machine est saturée
- **THEN** son message part aussitôt

### Requirement: Messages pendant un traitement
Le système SHALL accepter un message adressé à une cible dont une exécution est en cours, le mettre en file et l'envoyer à la fin de cette exécution ; un arrêt MUST annuler les messages en file.

#### Scenario: Deux messages pendant un traitement
- **WHEN** deux messages arrivent pendant une exécution
- **THEN** ils partent ensemble, dans l'ordre, dès qu'elle se termine
