## MODIFIED Requirements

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
