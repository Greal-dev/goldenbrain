## ADDED Requirements

### Requirement: Deux façades, un cœur
Le système SHALL offrir chaque geste de l'interface sous forme de commande `gb`, les deux passant par le même cœur.

#### Scenario: Geste d'un agent
- **WHEN** un agent exécute `gb registre "<texte>"` pendant une exécution
- **THEN** la ligne est ajoutée à la tâche courante et l'interface ouverte se met à jour

### Requirement: Requêtes vérifiées
Le système SHALL refuser toute requête dont l'hôte n'est pas autorisé ou dont l'origine est étrangère, et toute écriture sans l'en-tête `X-GB`.

#### Scenario: Écriture depuis une autre origine
- **WHEN** une page d'une autre origine tente une écriture
- **THEN** la requête est refusée et rien n'est modifié

### Requirement: Documents servis sans exécution
Le système SHALL servir un fichier du cerveau avec une politique de bac à sable, de sorte qu'un document HTML ne s'exécute pas dans l'origine de l'application.

#### Scenario: Document HTML
- **WHEN** un document HTML du cerveau est ouvert depuis l'interface
- **THEN** la réponse porte `Content-Security-Policy: sandbox`
