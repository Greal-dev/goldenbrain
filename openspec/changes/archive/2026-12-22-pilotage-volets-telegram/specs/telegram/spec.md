## ADDED Requirements

### Requirement: Pont Telegram restreint
Le système SHALL relayer vers la conversation courante (la direction générale par défaut) les messages des seules conversations Telegram autorisées, et y renvoyer les réponses ; un message d'une autre conversation MUST être ignoré sans réponse ; le jeton MUST être lu par la commande de secrets et n'apparaître dans aucun fichier.

#### Scenario: Message autorisé
- **WHEN** un message arrive d'une conversation autorisée
- **THEN** il est traité comme un message saisi dans l'interface et la réponse de l'agent est renvoyée dans cette conversation

#### Scenario: Message d'un inconnu
- **WHEN** un message arrive d'une conversation non autorisée
- **THEN** rien n'est exécuté et rien n'est répondu

#### Scenario: Changement d'interlocuteur
- **WHEN** l'utilisateur envoie `/niveau` ou `/tache` suivi d'une cible
- **THEN** les messages suivants partent au responsable de ce niveau ou à l'exécutant de cette tâche
