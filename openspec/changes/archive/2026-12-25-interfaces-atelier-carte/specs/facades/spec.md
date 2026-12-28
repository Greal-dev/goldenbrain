## MODIFIED Requirements

### Requirement: Interface de bureau au choix
Le système SHALL proposer quatre interfaces de bureau à la même adresse : Ancienne, Volets, Atelier et Carte. Le même choix SHALL figurer dans les paramètres de chacune, le dernier choix étant retenu sans modifier les données. Un écran étroit SHALL toujours recevoir l'interface du téléphone. L'interface compilée SHALL être versionnée avec le dépôt : servir l'application MUST NOT demander d'outil de compilation.

#### Scenario: Passage à la nouvelle interface
- **WHEN** l'utilisateur choisit une autre interface dans les paramètres
- **THEN** l'élément affiché y est rouvert, et la prochaine visite s'ouvre dans cette interface

#### Scenario: Retour
- **WHEN** l'utilisateur choisit l'ancienne interface
- **THEN** elle s'ouvre sur le même élément

#### Scenario: Saisie en cours
- **WHEN** l'utilisateur quitte l'onglet d'une note modifiée et non enregistrée dans l'Atelier
- **THEN** l'onglet reste ouvert et marqué, et la saisie y est retrouvée
