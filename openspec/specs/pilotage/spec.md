# pilotage Specification

## Purpose
Faire travailler les agents en équipe hiérarchique : un parent discute, décide et délègue ; seuls les exécutants agissent sur les fichiers.

## Requirements

### Requirement: Un parent pilote et n'exécute pas
Le système SHALL tenir pour pilote le responsable d'un niveau et toute tâche qui a des sous-tâches ouvertes ; un pilote SHALL recevoir pour règle de ne rien réaliser lui-même et de confier le travail à des tâches subordonnées ; quand le harnais le permet, ses outils d'écriture MUST être refusés.

#### Scenario: Demande de production à un responsable de niveau
- **WHEN** l'utilisateur demande à un responsable de niveau de produire un fichier
- **THEN** le responsable crée une tâche au niveau qui convient et la lance, et c'est l'exécutant de cette tâche qui écrit le fichier

#### Scenario: Tâche qui reçoit une sous-tâche
- **WHEN** une tâche reçoit une sous-tâche ouverte
- **THEN** elle devient pilote, et les règles du pilote lui sont envoyées au message suivant même si sa session est en cours

#### Scenario: Rôle forcé
- **WHEN** une tâche porte `pilote: non` dans son frontmatter
- **THEN** elle reste exécutante même avec des sous-tâches

### Requirement: Écart d'un pilote signalé
Le système SHALL signaler dans la conversation tout fichier, hors tâches, créé ou modifié pendant l'exécution d'un pilote, sauf si une exécution subordonnée a tourné pendant ce temps : les changements reviennent alors à celle-ci.

#### Scenario: Pilote qui écrit lui-même
- **WHEN** un pilote crée un fichier sans qu'aucun subordonné n'ait tourné
- **THEN** une alerte nomme le fichier dans la conversation

#### Scenario: Subordonné qui écrit pendant que le pilote attend
- **WHEN** un subordonné crée un fichier pendant l'exécution du pilote
- **THEN** aucune alerte n'est émise et le fichier attend son tri chez le subordonné

### Requirement: Création depuis l'exploration
Le système SHALL proposer, au même endroit, de créer une tâche, une note, une routine ou un projet, dans le niveau choisi. Un projet SHALL être un dossier portant sa fiche ; son nom SHALL être admis par tout système de fichiers, et sa création SHALL ne remplacer aucun élément existant, quelle qu'en soit la casse.

#### Scenario: Nouveau projet
- **WHEN** l'utilisateur crée le projet « Été à Nantes » dans un niveau
- **THEN** le dossier « Ete-a-Nantes » y apparaît avec une fiche titrée « Été à Nantes », et rien d'autre ne change

#### Scenario: Nom pris ou réservé
- **WHEN** le nom est déjà pris, vide, ou réservé aux dossiers de tâches et aux dossiers ignorés
- **THEN** la création est refusée et rien n'est créé

#### Scenario: Nouvelle routine
- **WHEN** l'utilisateur choisit « Routine », une fréquence et une heure
- **THEN** la tâche créée porte ce rythme et se déclenchera à la prochaine échéance

#### Scenario: Nouvelle note
- **WHEN** l'utilisateur choisit « Note », un titre et un niveau, sans contenu
- **THEN** la note est créée dans ce niveau et s'ouvre prête à écrire ; si une note du même nom existe, la création est refusée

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
