# Afficher les pages HTML avec leurs fichiers voisins

## Why

Une page HTML du cerveau s'affichait sans ses images ni ses styles rangés à côté, et sans ses scripts.

## What Changes

- Adresse `/api/page-web/<fixe|active>/<source>/<chemin>`, qui suit l'arborescence ; types de fichiers limités.
- Sources à compiler (JSX, TSX, Vue, Svelte, SCSS…) : affichées et modifiables en code, sans rendu.
- Bouton « Activer les scripts », page par page, dans un cadre isolé.

## Capabilities

### Modified Capabilities

- `facades` : affichage des pages HTML.
