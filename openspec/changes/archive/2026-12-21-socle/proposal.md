# Socle de GoldenBrain Zéro

## Why

L'application précédente ne donne pas satisfaction. Elle est redéveloppée de zéro : une orchestration multi-harnais légère, qui lance et pilote des tâches, et organise les connaissances d'un second cerveau, quel que soit son plan de classement.

## What Changes

- Cœur sans dépendance qui lit et écrit les trois types de fichiers du cerveau (tâches, notes, documents) en place.
- Tâches hiérarchisées par l'arborescence : management à la racine, supervision aux niveaux intermédiaires, opérationnel au fond.
- Lancement et pilotage des tâches par des harnais interchangeables (claude, agy, codex, opencode, grok, pi, hermes, openclaw), avec profil par défaut, bascule à l'épuisement d'un abonnement et usage par clé d'API.
- Registre succinct des actions dans chaque tâche.
- Routines et automatisations déclenchées par une tâche.
- Garde contre l'inflation documentaire : état hors du cerveau, brouillon par tâche, bilan et tri des fichiers créés.
- Deux façades sur le même cœur : commande `gb` et interface web.

## Capabilities

### New Capabilities

- `cerveau` : lecture et écriture confinées et chirurgicales des fichiers du second cerveau.
- `taches` : hiérarchie, statuts, registre.
- `harnais` : profils, exécution, bascule.
- `routines` : planification et automatisations.
- `hygiene` : bilan de fichiers, tri, rétention.
- `facades` : API HTTP et commande.

## Impact

Nouveau dépôt, aucune reprise de code. Le cerveau n'est pas migré : l'application lit ses fichiers tels qu'ils sont.
