# Documents modifiables, tâche ouverte comme un Markdown

## Why

Demandes de l'utilisateur : un document ouvert dans l'application doit être modifiable dans la mesure du possible (texte, Markdown, Word, PowerPoint, PDF) ; la frise de profondeur est inutile ; une tâche n'est qu'un Markdown ouvert comme un autre, dont la plus-value est d'être confiée à un agent.

## What Changes

- Édition des fichiers texte, avec refus de l'écrasement concurrent.
- Édition du texte des documents Word et PowerPoint paragraphe par paragraphe, par retouche du XML sur place ; copie d'avant modification gardée hors du cerveau.
- PDF : ouverture dans un éditeur de bureau (pas d'édition fiable dans un navigateur).
- Donnée protégée : confirmation explicite avant écriture.
- Interface : réglage de profondeur retiré ; la tâche s'affiche avec le composant des notes, plus une bande de propriétés et l'action « Confier à l'agent ».

## Capabilities

### Modified Capabilities

- `cerveau` : édition des documents.
