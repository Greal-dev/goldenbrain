# hygiene Specification

## Purpose
Empêcher l'inflation documentaire : séparer l'éphémère du durable et faire trier ce que les agents créent.

## Requirements

### Requirement: Rien d'éphémère dans le cerveau
Le système SHALL conserver conversations, journaux et brouillons dans son dossier d'état, hors du cerveau ; il MUST NOT créer de fichier dans le cerveau hors création explicite d'une tâche ou d'une note.

#### Scenario: Conversation avec un agent
- **WHEN** une tâche est lancée puis reprise
- **THEN** la liste des fichiers du cerveau est inchangée, hors fichiers écrits par l'agent lui-même

### Requirement: Bilan et tri des fichiers
Le système SHALL relever, après chaque exécution, les fichiers créés, modifiés ou supprimés dans le cerveau ; les créations SHALL attendre un tri (garder ou supprimer) et la modification d'un fichier protégé SHALL être signalée.

#### Scenario: Fichier créé par un agent
- **WHEN** un agent crée un fichier dans le cerveau
- **THEN** le fichier figure dans les fichiers à trier, marqué éphémère si son nom correspond aux motifs configurés

#### Scenario: Suppression au tri
- **WHEN** l'utilisateur supprime un fichier à trier
- **THEN** le fichier part à la corbeille ; un fichier qui n'attend pas de tri ne peut pas être supprimé par ce geste

### Requirement: Rétention
Le système SHALL purger conversations et brouillons des tâches closes et des conversations inactives au-delà de la durée de rétention.

#### Scenario: Ménage
- **WHEN** le ménage s'exécute
- **THEN** l'état d'une tâche close et ancienne est supprimé, celui d'une tâche ouverte est conservé
