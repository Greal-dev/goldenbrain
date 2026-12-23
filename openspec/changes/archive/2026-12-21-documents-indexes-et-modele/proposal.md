# Documents indexés et ouvrables, choix du modèle

## Why

Retours de l'utilisateur : l'explorateur de documents est lent (mesuré : 1,5 s par dossier sur le Drive monté), le nombre de documents n'est pas affiché, un document se télécharge au lieu de s'ouvrir ; le chat ne permet pas de choisir le modèle.

## What Changes

- Index des documents des racines miroir, relevé en arrière-plan (mesuré : 23 s pour 24 103 documents), servi de mémoire (1,6 ms).
- Compteurs de documents par niveau, miroirs compris.
- Ouverture d'un document par l'application par défaut, ou par son lien quand le miroir en fournit un.
- Choix du modèle par conversation, mémorisé par profil ; liste des modèles par harnais.

## Capabilities

### Modified Capabilities

- `cerveau` : index, compteurs et ouverture des documents.
- `harnais` : choix du modèle.
