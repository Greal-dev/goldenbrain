## MODIFIED Requirements

### Requirement: Notification à l'écran du poste
Quand une tâche se met à attendre l'utilisateur, le système SHALL afficher sur le poste une notification courte qui reste jusqu'au clic, page ouverte ou non. Il SHALL n'en afficher qu'une à la fois par défaut, se taire 15 minutes après tout clic (durée réglable), ne rien afficher tant que l'application est au premier plan, et taire l'arriéré du premier démarrage.

#### Scenario: Demande pendant un autre travail
- **WHEN** un agent met sa tâche en attente de l'utilisateur et finit sa réponse
- **THEN** la notification montre le titre, le projet, un extrait de l'état et le nombre d'autres en attente

#### Scenario: Clic
- **WHEN** l'utilisateur clique sur la notification
- **THEN** la tâche s'ouvre dans la page déjà ouverte, ou à défaut dans le navigateur, et aucune autre n'apparaît pendant 15 minutes

#### Scenario: Dans 15 minutes
- **WHEN** l'utilisateur choisit « Dans 15 min »
- **THEN** la notification se ferme et revient après ce délai si la tâche attend toujours

#### Scenario: Plus tard
- **WHEN** l'utilisateur choisit « Ignorer »
- **THEN** la notification se ferme, la tâche reste en attente et n'est plus rappelée

#### Scenario: Redémarrage du service
- **WHEN** le service redémarre alors qu'une notification n'a pas été cliquée
- **THEN** elle est affichée de nouveau, sans doublon
