## ADDED Requirements

### Requirement: Documents lus un dossier à la fois
Le système SHALL lister les documents d'un niveau un dossier par requête, sans parcours récursif, et SHALL rendre les sous-dossiers de documents à ouvrir ; un sous-dossier qui est un niveau du cerveau MUST NOT y figurer.

#### Scenario: Dossier de documents sur une racine miroir
- **WHEN** l'utilisateur ouvre les documents d'un niveau dont la racine miroir contient un dossier `Documents`
- **THEN** la réponse liste les fichiers du niveau et le dossier `Documents`, dont le contenu n'est lu qu'à son ouverture
