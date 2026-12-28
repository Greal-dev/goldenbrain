## ADDED Requirements

### Requirement: Vues du volet de l'Atelier
Le volet de gauche de l'Atelier SHALL donner accès en un clic à l'arborescence, à la vue « Aujourd'hui », aux tâches importantes et aux fichiers favoris. L'arborescence SHALL montrer en permanence le filtre entre tout, tâches, notes et documents.

#### Scenario: Changer de vue
- **WHEN** l'utilisateur clique sur « Aujourd'hui » dans la barre de gauche
- **THEN** le volet liste ce qui l'attend, et l'élément affiché au centre ne change pas

### Requirement: Statut et échéance dans le tableau
Le tableau de l'Atelier SHALL permettre de changer le statut par une liste et l'échéance par un calendrier, ouverts d'un clic dans la case, sans ouvrir la tâche. Sur une ligne sélectionnée, le choix SHALL valoir pour toute la sélection, ce que la liste annonce. Valider SHALL demander confirmation et ne porter que sur une tâche.

#### Scenario: Fixer une échéance
- **WHEN** l'utilisateur clique dans une case d'échéance vide puis sur un jour
- **THEN** l'échéance est inscrite dans la tâche, et une annulation est proposée

#### Scenario: Plusieurs tâches
- **WHEN** deux tâches sont sélectionnées et que l'utilisateur choisit un statut dans la case de l'une
- **THEN** les deux tâches prennent ce statut
