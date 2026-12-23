## MODIFIED Requirements

### Requirement: Documents servis sans exécution
Le système SHALL servir un fichier du cerveau avec une politique de bac à sable, de sorte qu'un document HTML ou SVG ne s'exécute pas dans l'origine de l'application ; les types sans script (PDF, image matricielle, son, vidéo) SHALL être servis sans cette politique pour rester lisibles par le navigateur.

#### Scenario: Document HTML
- **WHEN** un document HTML du cerveau est ouvert depuis l'interface
- **THEN** la réponse porte `Content-Security-Policy: sandbox`

#### Scenario: Document PDF
- **WHEN** un document PDF du cerveau est affiché dans l'interface
- **THEN** la réponse ne porte pas de politique de bac à sable
