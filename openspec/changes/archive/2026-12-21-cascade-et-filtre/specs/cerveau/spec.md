## ADDED Requirements

### Requirement: Compteurs par type dans l'arbre
Le système SHALL fournir pour chaque niveau de l'arbre le nombre de tâches ouvertes, de notes et de documents présents dans le cerveau, propres au niveau et cumulés avec ses niveaux inférieurs ; la fiche de contexte d'un niveau MUST NOT être comptée comme une note.

#### Scenario: Filtre par notes
- **WHEN** la navigation est filtrée sur les notes
- **THEN** chaque niveau affiche son nombre cumulé de notes et les niveaux qui n'en ont aucune sont masqués
