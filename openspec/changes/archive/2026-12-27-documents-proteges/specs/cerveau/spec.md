## ADDED Requirements

### Requirement: Lecture des documents protégés
Le système SHALL afficher en lecture seule le texte d'un `.docx` ou `.pptx` protégé après saisie de son mot de passe. Le mot de passe et le contenu clair MUST NOT être écrits sur le disque ni passés en argument, et la saisie MUST NOT être possible à distance.

#### Scenario: Mot de passe juste
- **WHEN** l'utilisateur ouvre un document protégé et saisit son mot de passe
- **THEN** le texte s'affiche et le fichier n'est pas modifié
