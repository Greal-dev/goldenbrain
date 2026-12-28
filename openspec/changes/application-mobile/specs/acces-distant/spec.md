## ADDED Requirements

### Requirement: Porte distante fermée par défaut
Le système SHALL n'ouvrir la porte distante que si la configuration l'active, sur l'interface de bouclage seulement, et SHALL traiter comme distante toute requête qui y arrive, quels que soient ses en-têtes.

#### Scenario: Configuration absente
- **WHEN** le service démarre sans activation explicite
- **THEN** aucune seconde porte n'écoute

#### Scenario: Adresse publique demandée
- **WHEN** la configuration demande une écoute sur toutes les interfaces
- **THEN** la porte distante refuse de démarrer et l'usage local continue

### Requirement: Appareil associé
Le système SHALL refuser toute requête distante sans jeton d'appareil valide, flux d'événements et fichiers compris. Le jeton MUST s'obtenir par un code créé sur le poste, valable deux minutes et une fois ; seule son empreinte MUST être conservée.

#### Scenario: Sans jeton
- **WHEN** une requête distante sans jeton vise une page, l'API, un fichier ou le flux
- **THEN** la réponse est 401 et ne révèle aucune donnée

#### Scenario: Code rejoué ou expiré
- **WHEN** un code déjà utilisé ou vieux de plus de deux minutes est présenté
- **THEN** l'association est refusée

#### Scenario: Essais répétés
- **WHEN** cinq codes faux se suivent
- **THEN** le code en cours est annulé et toute association est bloquée une minute

### Requirement: Révocation immédiate
Le système SHALL couper aussitôt l'accès d'un appareil révoqué, y compris son flux ouvert, et SHALL faire expirer un appareil resté trente jours sans usage.

#### Scenario: Révocation pendant l'usage
- **WHEN** un appareil dont le flux est ouvert est révoqué sur le poste
- **THEN** le flux se ferme et la requête suivante reçoit 401

### Requirement: Dossiers cités par les tâches
Le système SHALL ne montrer à distance que le cerveau, ses miroirs et les dossiers auxquels renvoient les tâches, ces derniers en lecture seule et sans jamais prendre le dossier personnel entier pour racine. Il SHALL masquer les fichiers susceptibles de contenir des secrets dans la liste, l'aperçu, la recherche et la copie.

#### Scenario: Dossier cité
- **WHEN** une tâche cite un fichier d'un dossier du poste
- **THEN** les fichiers de ce dossier sont consultables ; ses sous-dossiers et les dossiers voisins qu'aucune tâche ne cite répondent « introuvable »

#### Scenario: Contenu secret
- **WHEN** un fichier au nom ordinaire contient une clé privée ou un jeton d'un format connu
- **THEN** sa lecture à distance est refusée

#### Scenario: Fichier de clés
- **WHEN** un dossier cité contient `coffre.kdbx`
- **THEN** la liste compte un élément masqué sans le nommer, et l'accès direct à son chemin répond « introuvable »

#### Scenario: Lien symbolique sortant
- **WHEN** un dossier cité contient un lien vers un dossier qu'aucune tâche ne cite
- **THEN** sa lecture est refusée

### Requirement: Gestes distants limités
Le système SHALL classer chaque route en libre, confirmée ou réservée au poste, et SHALL refuser à distance toute route non classée ; la confirmation MUST être exigée par le serveur.

#### Scenario: Commande d'une automatisation
- **WHEN** un appareil associé tente de modifier la commande d'une automatisation
- **THEN** la requête est refusée et la tâche est inchangée

#### Scenario: Validation sans confirmation
- **WHEN** un appareil valide une tâche sans confirmation
- **THEN** la réponse demande la confirmation et la tâche n'est pas archivée

#### Scenario: Route ajoutée plus tard
- **WHEN** une route nouvelle n'est pas classée
- **THEN** elle est refusée à distance et reste utilisable sur le poste
