# Commandes de conversation et pause des routines

## Why

L'utilisateur veut changer de harnais et de modèle par commande dans toute conversation, retrouver dans le chat les commandes natives de chaque harnais, et reprendre les horaires de l'ancienne application sans double déclenchement tant que celle-ci tourne.

## What Changes

- Commandes de l'application dans toute conversation : `/harnais`, `/model`, `/nouveau`, `/stop`, `/aide`.
- Toute autre commande « / » est transmise au harnais, selon sa forme propre ; un harnais qui n'en accepte pas le dit.
- Relevé des commandes natives d'un harnais, sans appel au modèle.
- Routines : prochaine occurrence, pause générale, reprise sans rafale de rattrapage.

## Capabilities

### Modified Capabilities

- `harnais` : commandes de conversation et commandes natives.
- `routines` : pause générale.
