# Un lien vers un site compte comme un fichier

## Why

Le suivi des loyers est passé d'une page du cerveau à un site. Un site ne figurait ni dans les fichiers ni dans les favoris : il fallait retrouver son adresse dans une note.

## What Changes

- Un fichier `.url` (raccourci Internet, lu aussi par Windows et macOS) est un document du cerveau : listé, favori, déplacé, supprimé comme les autres. Un clic ouvre le site ; sa page montre l'adresse et permet de la corriger.
- Création : « Lien » dans la fenêtre de création, `gb lien <niveau> "<titre>" <adresse>`. Réservée au poste.
- Seules les adresses http et https s'ouvrent.
- Limite : un lien présent seulement en ligne s'ouvre depuis sa page, car le lire dans une liste coûterait une seconde par fichier.

## Capabilities

### Modified Capabilities

- `cerveau` : fichiers liens.
