## MODIFIED Requirements

### Requirement: Interface de bureau au choix
Le système SHALL proposer trois interfaces de bureau à la même adresse : Ancienne, Volets et Atelier. Le même choix SHALL figurer dans les paramètres de chacune, le dernier choix étant retenu sans modifier les données. Un écran étroit SHALL toujours recevoir l'interface du téléphone. L'interface compilée SHALL être versionnée avec le dépôt : servir l'application MUST NOT demander d'outil de compilation.

#### Scenario: Passage à la nouvelle interface
- **WHEN** l'utilisateur choisit une autre interface dans les paramètres
- **THEN** l'élément affiché y est rouvert, et la prochaine visite s'ouvre dans cette interface

#### Scenario: Retour
- **WHEN** l'utilisateur choisit l'ancienne interface
- **THEN** elle s'ouvre sur le même élément

#### Scenario: Saisie en cours
- **WHEN** l'utilisateur quitte l'onglet d'une note modifiée et non enregistrée dans l'Atelier
- **THEN** l'onglet reste ouvert et marqué, et la saisie y est retrouvée

## ADDED Requirements

### Requirement: Onglets de l'Atelier
L'Atelier SHALL permettre d'ouvrir une tâche, une note, un document ou un dossier dans son propre onglet, devant ou en arrière-plan. Un onglet ainsi ouvert MUST NOT être remplacé par un simple clic ailleurs. Les onglets SHALL être retrouvés à la visite suivante.

#### Scenario: Ouvrir en arrière-plan
- **WHEN** l'utilisateur choisit « Ouvrir en arrière-plan » au clic droit sur une tâche
- **THEN** un onglet s'ajoute, et l'élément affiché ne change pas

#### Scenario: Fermer les autres
- **WHEN** l'utilisateur ferme les autres onglets alors que l'un d'eux porte une saisie non enregistrée
- **THEN** cet onglet reste ouvert
