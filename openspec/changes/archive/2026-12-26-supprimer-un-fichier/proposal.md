# Supprimer une note ou un document depuis GoldenBrain

## Why

Seule une tâche ou un fichier à trier pouvait être supprimé. Pour le reste, il fallait passer par le gestionnaire de fichiers ou Google Drive.

## What Changes

- « Supprimer » sur la fiche d'une note ou d'un document, dans les trois interfaces de bureau et sur téléphone ; dans l'Atelier, aussi au clic droit et dans la palette. `gb supprimer <chemin>`, refusé à un agent.
- Toujours récupérable : corbeille du bureau pour le cerveau, corbeille du service en ligne pour un montage rclone, où celle du bureau créerait un dossier caché.
- Les deux exemplaires d'un même chemin partent ensemble : en laisser un le ferait revenir par la synchronisation.
- Correction : deux homonymes supprimés dans la même seconde s'écrasaient dans la corbeille de secours.

## Capabilities

### Modified Capabilities

- `cerveau` : suppression d'une note ou d'un document.
