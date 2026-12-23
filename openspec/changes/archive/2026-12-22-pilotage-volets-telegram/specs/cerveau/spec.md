## ADDED Requirements

### Requirement: Aperçu des documents
Le système SHALL fournir le début d'un fichier texte (borné), et un PDF d'aperçu d'un document bureautique converti hors du cerveau ; il MUST NOT écrire dans le cerveau pour produire un aperçu.

#### Scenario: Document Word
- **WHEN** l'aperçu d'un fichier `.docx` est demandé
- **THEN** un PDF est rendu, mis en cache dans le dossier d'état, et la liste des fichiers du cerveau est inchangée

#### Scenario: Fichier binaire demandé comme texte
- **WHEN** le texte d'un fichier binaire est demandé
- **THEN** la demande est refusée
