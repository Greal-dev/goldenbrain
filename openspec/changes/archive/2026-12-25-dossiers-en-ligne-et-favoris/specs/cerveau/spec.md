## ADDED Requirements

### Requirement: Dossier en ligne traité comme un niveau
Le système SHALL accepter comme niveau un dossier présent seulement dans une racine miroir : l'ouvrir, parler à son responsable, y créer une tâche, une note ou un projet, y ranger un élément. Le dossier SHALL être créé dans le cerveau au premier de ces gestes qui écrit ; une lecture MUST NOT rien créer. Un dossier ignoré, caché, inconnu ou de tâches MUST NOT être créé ainsi.

#### Scenario: Consultation
- **WHEN** l'utilisateur ouvre un dossier en ligne et sa conversation vide
- **THEN** la fiche et la conversation s'affichent, et aucun dossier n'est créé dans le cerveau

#### Scenario: Premier message
- **WHEN** l'utilisateur envoie un message au responsable d'un dossier en ligne
- **THEN** le dossier est créé dans le cerveau, l'agent y travaille, et ses documents en ligne restent visibles

#### Scenario: Dossier ignoré
- **WHEN** un message vise un dossier en ligne dont le nom est ignoré
- **THEN** il est refusé et rien n'est créé

### Requirement: Fichiers favoris
Le système SHALL permettre de marquer une note ou un document comme favori et fournir la liste des favoris. Le fichier marqué MUST NOT être modifié. Un favori SHALL suivre son fichier rangé ailleurs depuis l'application ; un fichier disparu SHALL rester listé comme introuvable jusqu'à son retrait. Une tâche MUST NOT être marquée favorite.

#### Scenario: Marquer puis retirer
- **WHEN** l'utilisateur clique sur le marque-page d'un fichier, puis de nouveau
- **THEN** le fichier entre dans la liste, puis en sort, et son contenu n'a pas changé

#### Scenario: Fichier rangé ailleurs
- **WHEN** un document favori est déplacé vers un autre projet
- **THEN** la liste l'ouvre à son nouvel emplacement
