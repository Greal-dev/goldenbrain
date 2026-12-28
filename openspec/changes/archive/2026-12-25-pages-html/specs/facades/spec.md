## ADDED Requirements

### Requirement: Page HTML avec ses fichiers voisins
Le système SHALL afficher une page HTML du cerveau avec les styles, images, polices et médias qu'elle appelle par un chemin relatif, sans exécuter ses scripts. L'utilisateur SHALL pouvoir activer les scripts de la page affichée ; ils s'exécutent alors dans une origine opaque, sans lire l'application ni les services du poste. Cet affichage MUST NOT servir un autre type de fichier, ni répondre à la porte distante.

#### Scenario: Style et image voisins
- **WHEN** l'utilisateur ouvre une page qui appelle `style.css` et `image.png` de son dossier
- **THEN** la page s'affiche avec ce style et cette image, et ses scripts restent inactifs

#### Scenario: Scripts activés
- **WHEN** l'utilisateur choisit « Activer les scripts »
- **THEN** la page s'anime, et une requête de sa part vers l'application échoue
