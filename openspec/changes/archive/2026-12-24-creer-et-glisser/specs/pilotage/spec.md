## ADDED Requirements

### Requirement: Création depuis l'exploration
Le système SHALL proposer, au même endroit, de créer une tâche, une routine ou un projet, dans le niveau choisi. Un projet SHALL être un dossier portant sa fiche ; son nom SHALL être admis par tout système de fichiers, et sa création SHALL ne remplacer aucun élément existant, quelle qu'en soit la casse.

#### Scenario: Nouveau projet
- **WHEN** l'utilisateur crée le projet « Été à Nantes » dans un niveau
- **THEN** le dossier « Ete-a-Nantes » y apparaît avec une fiche titrée « Été à Nantes », et rien d'autre ne change

#### Scenario: Nom pris ou réservé
- **WHEN** le nom est déjà pris, vide, ou réservé aux dossiers de tâches et aux dossiers ignorés
- **THEN** la création est refusée et rien n'est créé

#### Scenario: Nouvelle routine
- **WHEN** l'utilisateur choisit « Routine », une fréquence et une heure
- **THEN** la tâche créée porte ce rythme et se déclenchera à la prochaine échéance

### Requirement: Rangement d'une note ou d'un document
Le système SHALL permettre de déplacer une note ou un document vers un autre niveau ou dossier du cerveau, par glisser-déposer comme par commande. Il SHALL ne jamais écraser un fichier, SHALL demander confirmation pour un fichier protégé, et SHALL réécrire les liens `[[chemin]]` vers l'élément sans toucher au reste ni à l'historique. Un document en ligne SHALL rester en ligne. Le geste SHALL pouvoir être annulé.

#### Scenario: Note déplacée
- **WHEN** l'utilisateur dépose une note sur un autre projet
- **THEN** son contenu est identique au nouvel emplacement et les liens vers elle y mènent

#### Scenario: Document en ligne
- **WHEN** l'utilisateur dépose un document en ligne sur un projet
- **THEN** le document rejoint le dossier de documents de ce projet, en ligne, et l'affichage suit aussitôt

#### Scenario: Fichier du cerveau déposé dans un dossier en ligne
- **WHEN** un fichier local est déposé dans un dossier qui n'existe qu'en ligne
- **THEN** il y est copié, la copie est comparée, puis l'original va à la corbeille

#### Scenario: Refus
- **WHEN** un fichier du même nom existe à destination, ou que la destination est hors du cerveau
- **THEN** le déplacement est refusé et aucun fichier ne change

#### Scenario: Accès distant
- **WHEN** un appareil distant demande à créer un projet ou à déplacer une note ou un document
- **THEN** le geste est refusé
