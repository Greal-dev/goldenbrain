## ADDED Requirements

### Requirement: Coquille mobile
Le système SHALL présenter, sous 928 px de large, un tiroir (projets, tâches, récents, recherche) et trois onglets (Discussion, À traiter, Fichiers), et SHALL s'ouvrir sur l'accueil, qui annonce le nombre de tâches qui attendent l'utilisateur.

#### Scenario: Retrouver une tâche
- **WHEN** l'utilisateur ouvre le tiroir, déplie un projet et touche une tâche
- **THEN** sa conversation s'ouvre et son titre mène à sa fiche

#### Scenario: Bouton Retour
- **WHEN** le tiroir est ouvert et l'utilisateur presse Retour
- **THEN** le tiroir se ferme et l'écran ne change pas

### Requirement: Ce qui attend l'utilisateur
Le système SHALL réunir les tâches qui attendent une réponse, celles à valider et celles au travail, avec leur état en entier ; valider MUST demander confirmation.

#### Scenario: Tâche terminée non validée
- **WHEN** un agent termine une tâche
- **THEN** elle figure parmi les tâches à valider, dans l'écran et dans `gb aujourdhui`

### Requirement: L'ordinateur seule source
Le système SHALL lire tâches, conversations et fichiers en direct ; le téléphone MUST NOT conserver que les fichiers d'interface, les réglages d'affichage et les brouillons.

#### Scenario: Ordinateur injoignable
- **WHEN** l'application s'ouvre alors que l'ordinateur ne répond pas
- **THEN** elle le dit, donne l'heure du dernier échange et n'affiche aucune donnée ancienne

#### Scenario: Message écrit sans l'ordinateur
- **WHEN** l'utilisateur envoie un message alors que l'ordinateur ne répond pas
- **THEN** le message reste en brouillon et n'est jamais envoyé sans un nouveau geste

### Requirement: Notification sans contenu
Le système SHALL prévenir les appareils abonnés quand une tâche attend l'utilisateur ; la notification MUST NOT contenir ni titre, ni nom de projet, ni extrait.

#### Scenario: Question d'un agent
- **WHEN** une tâche passe au statut d'attente de l'utilisateur
- **THEN** chaque appareil abonné reçoit une notification sans contenu, qui ouvre « À traiter »

### Requirement: Dictée relue avant envoi
Le système SHALL transcrire sur le poste un message dicté et rendre le texte dans la zone de saisie ; il MUST NOT l'envoyer à l'agent sans geste de l'utilisateur, et l'audio MUST être effacé.

#### Scenario: Dictée terminée
- **WHEN** l'utilisateur termine une dictée
- **THEN** le texte apparaît dans la saisie, modifiable, et rien n'est parti
