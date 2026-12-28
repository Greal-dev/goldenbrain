## ADDED Requirements

### Requirement: Interface de bureau au choix
Le système SHALL servir l'ancienne et la nouvelle interface de bureau à la même adresse, selon le dernier choix de l'utilisateur, sans que ce choix modifie ses données. Un écran étroit SHALL toujours recevoir l'interface du téléphone. L'interface compilée SHALL être versionnée avec le dépôt : servir l'application MUST NOT demander d'outil de compilation.

#### Scenario: Passage à la nouvelle interface
- **WHEN** l'utilisateur choisit la nouvelle interface dans les paramètres
- **THEN** l'élément affiché y est rouvert, et la prochaine visite s'ouvre dans la nouvelle

#### Scenario: Retour
- **WHEN** l'utilisateur choisit l'ancienne interface
- **THEN** elle s'ouvre sur le même élément

### Requirement: Listes complètes
Le système SHALL fournir toutes les tâches demandées, au-delà de la limite par défaut.

#### Scenario: Plus de tâches que la limite
- **WHEN** l'interface demande jusqu'à 5 000 tâches dans un cerveau qui en compte 200
- **THEN** les 200 sont rendues
