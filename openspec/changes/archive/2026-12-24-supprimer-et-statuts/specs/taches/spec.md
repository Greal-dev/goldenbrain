## ADDED Requirements

### Requirement: Suppression d'une tâche
Le système SHALL permettre à l'utilisateur de mettre une tâche à la corbeille après confirmation, sans rien verser à l'historique ni toucher aux documents produits. La suppression SHALL être refusée tant qu'un agent y travaille ou qu'une sous-tâche est ouverte, et la commande SHALL la refuser à un agent.

#### Scenario: Tâche inutile
- **WHEN** l'utilisateur confirme la suppression d'une tâche
- **THEN** seul son fichier quitte le cerveau et il reste récupérable dans la corbeille

#### Scenario: Demande d'un agent
- **WHEN** un agent exécute `gb supprimer <id>` pendant une exécution
- **THEN** la commande échoue et la tâche est inchangée

### Requirement: Statuts sans doublon
Le système SHALL traiter un statut de même libellé et de même groupe qu'un statut porteur de rôle comme son synonyme, et ne proposer qu'un des deux. « Terminé » et « Validé » SHALL être proposés séparément ; choisir « Validé » demande la même confirmation que la validation.

#### Scenario: Synonyme de terminé
- **WHEN** un fichier porte `terminee` alors que `fait` tient le rôle « terminé »
- **THEN** la tâche attend une validation et la Definition of Done est exigée pour l'un comme pour l'autre
