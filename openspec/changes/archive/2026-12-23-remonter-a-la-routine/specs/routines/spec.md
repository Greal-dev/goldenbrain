## ADDED Requirements

### Requirement: Remonter d'une occurrence à sa routine
Le système SHALL afficher, en tête de la fiche et de la discussion d'une occurrence, un lien vers sa routine.

#### Scenario: Occurrence ouverte
- **WHEN** l'utilisateur ouvre une occurrence
- **THEN** un clic sur le lien d'en-tête ouvre la fiche et la discussion de la routine

### Requirement: Corriger la procédure d'une routine
Le système SHALL permettre à l'agent d'une routine, même pilote, de corriger un passage de la fiche de celle-ci ; le passage doit être présent une seule fois, et ni le frontmatter ni le registre ne changent.

#### Scenario: Remarque de l'utilisateur
- **WHEN** une étape est ajoutée au déroulé de la routine
- **THEN** l'occurrence suivante contient cette étape

#### Scenario: Passage ambigu
- **WHEN** le passage cité est absent ou présent plusieurs fois
- **THEN** la correction est refusée et le fichier est inchangé
