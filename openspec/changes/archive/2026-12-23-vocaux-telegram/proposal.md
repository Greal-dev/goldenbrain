# Messages vocaux Telegram : réception, transcription locale, jamais de silence

## Why

Le pont Telegram écarte sans réponse tout message sans texte : les vocaux de l'utilisateur sont perdus sans qu'il le sache.

## What Changes

- Un vocal ou un fichier audio d'une conversation autorisée est téléchargé, transcrit sur le poste, puis traité comme un message saisi ; la transcription est renvoyée avant la réponse de l'agent.
- Le moteur de transcription est une commande configurable (`transcrire`), installée hors du dépôt, qui reste sans dépendance.
- Tout échec et tout type non pris en charge reçoivent une réponse claire ; les conversations non autorisées restent ignorées.
- `gb redemarrer` attend aussi la fin des transcriptions.

## Capabilities

### Modified Capabilities

- `telegram` : messages vocaux et audio, réponses d'échec.
