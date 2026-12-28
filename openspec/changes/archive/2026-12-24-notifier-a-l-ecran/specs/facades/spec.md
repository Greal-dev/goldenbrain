## ADDED Requirements

### Requirement: Notification à l'écran du poste
Quand une tâche se met à attendre l'utilisateur, le système SHALL afficher sur le poste une notification qui passe par-dessus les fenêtres et reste jusqu'au clic, page ouverte ou non. Il SHALL n'en afficher qu'une par demande, limiter le nombre affiché en même temps, et taire l'arriéré du premier démarrage ainsi que la conversation déjà affichée au premier plan.

#### Scenario: Demande pendant un autre travail
- **WHEN** un agent met sa tâche en attente de l'utilisateur et finit sa réponse
- **THEN** la notification montre le titre, le projet et l'état de la tâche, et reste affichée tant qu'elle n'est pas cliquée

#### Scenario: Clic
- **WHEN** l'utilisateur clique sur la notification
- **THEN** la tâche s'ouvre dans la page déjà ouverte, ramenée au premier plan, ou à défaut dans le navigateur

#### Scenario: Plus tard
- **WHEN** l'utilisateur choisit « Plus tard »
- **THEN** la notification se ferme, la tâche reste en attente et rien ne s'ouvre

#### Scenario: Redémarrage du service
- **WHEN** le service redémarre alors qu'une notification n'a pas été cliquée
- **THEN** elle est affichée de nouveau, sans doublon
