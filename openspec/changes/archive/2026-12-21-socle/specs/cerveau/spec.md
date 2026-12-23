## ADDED Requirements

### Requirement: Confinement dans le cerveau
Le système SHALL refuser toute lecture ou écriture dont le chemin résolu sort de la racine du cerveau (ou d'une racine miroir pour un document), liens symboliques compris.

#### Scenario: Chemin remontant
- **WHEN** une lecture, une écriture ou une création vise `../secret.md` ou un chemin passant par un lien symbolique sortant
- **THEN** l'opération échoue avec « interdit » et le fichier visé reste inchangé

### Requirement: Écriture chirurgicale
Le système SHALL ne modifier, lors d'un changement de champ d'une tâche, que la ligne de ce champ dans le frontmatter ; le reste du fichier MUST rester identique à l'octet près, fins de ligne comprises.

#### Scenario: Changement de statut
- **WHEN** le statut d'une tâche passe de `a-faire` à `fait`
- **THEN** le fichier ne diffère de l'original que par la ligne `statut:`

#### Scenario: Modification du brief
- **WHEN** le brief d'une tâche est remplacé
- **THEN** le frontmatter et la section du registre sont conservés tels quels

### Requirement: Refus de l'écrasement concurrent
Le système SHALL refuser l'enregistrement d'un brief ou d'une note si le fichier a changé depuis sa lecture.

#### Scenario: Fichier modifié entre-temps
- **WHEN** un enregistrement présente un témoin de version périmé
- **THEN** il est refusé (conflit) et le contenu présent sur le disque est conservé

### Requirement: Adaptation au plan de classement
Le système SHALL lire les conventions du cerveau (dossiers de tâches, champ et valeurs de statut, fiche de contexte, dossiers ignorés, racines miroir) dans la configuration, sans imposer de structure.

#### Scenario: Autre vocabulaire de statuts
- **WHEN** la configuration déclare le champ `status` et les valeurs `todo` et `done`
- **THEN** les tâches sont lues et écrites avec ce champ et ces valeurs
