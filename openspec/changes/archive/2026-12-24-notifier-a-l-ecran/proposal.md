# Notifier à l'écran quand une tâche attend l'utilisateur

## Why

Une tâche qui attend une réponse ne se voyait que dans l'application : la demande restait ignorée si la page était fermée ou couverte.

## What Changes

- Le service affiche une notification du bureau, par-dessus les fenêtres, dès qu'une tâche se met à attendre l'utilisateur. Elle reste jusqu'au clic.
- Le clic ouvre la tâche dans la page déjà ouverte, sinon dans le navigateur ; « Plus tard » ferme sans ouvrir.
- Réglage `[bureau]` : `actif`, `simultanees`.

## Capabilities

### Modified Capabilities

- `facades` : notification à l'écran du poste.
