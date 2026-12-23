## ADDED Requirements

### Requirement: Choix du modèle
Le système SHALL permettre de choisir le modèle d'un profil pour une conversation, le mémoriser pour les messages suivants et permettre de revenir au modèle par défaut ; un nom de modèle qui pourrait être pris pour une option de commande MUST être refusé.

#### Scenario: Modèle mémorisé
- **WHEN** un message est envoyé avec un modèle, puis un second sans en préciser
- **THEN** les deux utilisent ce modèle

#### Scenario: Nom invalide
- **WHEN** le modèle demandé commence par un tiret ou contient un espace
- **THEN** l'envoi est refusé
