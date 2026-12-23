## ADDED Requirements

### Requirement: Index des documents des racines miroir
Le système SHALL relever en arrière-plan les noms des documents des racines miroir et SHALL servir listes et compteurs depuis cet index, sans relire la racine miroir à chaque consultation ; un document présent dans le cerveau et dans le miroir MUST être compté une seule fois.

#### Scenario: Miroir injoignable après relevé
- **WHEN** un dossier de documents est consulté alors que la racine miroir ne répond plus
- **THEN** la liste est servie depuis l'index

#### Scenario: Compteur d'un niveau
- **WHEN** un niveau a des documents dans un sous-dossier du miroir qui n'est pas un niveau
- **THEN** ces documents sont comptés dans ce niveau

### Requirement: Ouverture directe d'un document
Le système SHALL ouvrir un document dans l'application par défaut du poste, ou fournir son lien quand le miroir en définit un ; il MUST refuser d'ouvrir un fichier exécutable ou situé hors du cerveau.

#### Scenario: Fichier exécutable
- **WHEN** l'ouverture vise un fichier `.desktop` ou marqué exécutable
- **THEN** elle est refusée
