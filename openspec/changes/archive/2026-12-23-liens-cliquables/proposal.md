# Liens cliquables dans les conversations

## Why

Les agents citent surtout les fichiers par leur chemin entre accents graves (98 occurrences relevées, contre 26 liens Markdown) : rien de cela n'était cliquable, ni les liens Markdown vers un fichier ou un dossier.

## What Changes

- Une adresse web est cliquable sous toutes ses formes (entre accents graves, avec parenthèses, commençant par `www.`).
- Un chemin cité devient un lien s'il existe : tâche, note, niveau et document s'ouvrent dans l'application, dossier et fichier du poste dans l'application par défaut.
- Le miroir distant est interrogé dans un fil à part et borné : 7 s mesurées pour un dossier froid.
- `gb ouvrir <chemin>` ; le préambule demande aux agents de citer les chemins complets.

## Capabilities

### Modified Capabilities

- `facades` : liens cités dans un texte.
