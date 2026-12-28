# Dossiers en ligne, fichiers favoris, saisie dans le tableau

## Why

Un dossier qui n'existe que dans une racine miroir (Drive) ne pouvait recevoir ni conversation, ni tâche, ni note. Les fichiers souvent rouverts n'avaient pas de vue. L'Atelier n'avait ni « Aujourd'hui » ni « Importantes » dans son volet, et cachait le filtre de contenu dans une liste.

## What Changes

- Un dossier en ligne se comporte comme un niveau. Il est créé dans le cerveau au premier geste qui y écrit, jamais à la lecture, jamais en masse : un millier de dossiers vides n'aiderait personne.
- Fichiers favoris : marque-page sur notes et documents, vue dédiée dans les trois interfaces, `gb favoris` et `gb favori`. La liste vit dans l'état de l'application, car un document ne porte pas de propriété.
- Atelier : volet de gauche à quatre vues (arborescence, aujourd'hui, importantes, fichiers favoris), filtre de contenu en boutons.
- Atelier : statut et échéance se choisissent dans leur case du tableau, pour une tâche ou pour la sélection.
- Correction : quitter le filtre « Notes » faisait tomber les interfaces Volets et Atelier.

## Capabilities

### Modified Capabilities

- `cerveau` : dossiers en ligne, fichiers favoris.
- `facades` : vues et tableau de l'Atelier.
