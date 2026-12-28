## ADDED Requirements

### Requirement: Suppression d'une note ou d'un document
Le système SHALL permettre à l'utilisateur de mettre une note ou un document à la corbeille après confirmation, y compris un document en ligne, et le fichier SHALL y rester récupérable. L'exemplaire d'un document au même chemin dans une racine miroir SHALL partir avec lui. Le fichier SHALL quitter aussitôt les listes et les favoris.

#### Scenario: Document en ligne
- **WHEN** l'utilisateur confirme la suppression d'un document présent sur une racine en ligne
- **THEN** il est récupérable dans la corbeille du service en ligne, et la liste ne le montre plus

#### Scenario: Présent des deux côtés
- **WHEN** l'utilisateur supprime un document présent dans le cerveau et au même chemin dans le miroir
- **THEN** les deux exemplaires sont mis à la corbeille

### Requirement: Fichiers à l'abri de la suppression
Une donnée protégée SHALL demander une confirmation propre. Une tâche, une fiche de contexte, un historique, un lien ou un fichier cité du poste MUST NOT être supprimé ainsi, et la commande SHALL refuser la suppression à un agent.

#### Scenario: Demande d'un agent
- **WHEN** un agent exécute `gb supprimer <chemin>` pendant une exécution
- **THEN** la commande échoue et le fichier est intact
