# telegram Specification

## Purpose
Gouverner le second cerveau depuis un bot Telegram, sans ouvrir l'application à d'autres que l'utilisateur.

## Requirements

### Requirement: Pont Telegram restreint
Le système SHALL relayer vers la conversation courante (la direction générale par défaut) les messages des seules conversations Telegram autorisées, et y renvoyer les réponses ; un message d'une autre conversation MUST être ignoré sans réponse ; le jeton MUST être lu par la commande de secrets et n'apparaître dans aucun fichier.

#### Scenario: Message autorisé
- **WHEN** un message arrive d'une conversation autorisée
- **THEN** il est traité comme un message saisi dans l'interface et la réponse de l'agent est renvoyée dans cette conversation

#### Scenario: Message d'un inconnu
- **WHEN** un message arrive d'une conversation non autorisée
- **THEN** rien n'est exécuté et rien n'est répondu

#### Scenario: Changement d'interlocuteur
- **WHEN** l'utilisateur envoie `/niveau` ou `/tache` suivi d'une cible
- **THEN** les messages suivants partent au responsable de ce niveau ou à l'exécutant de cette tâche

### Requirement: Messages vocaux transcrits sur le poste
Le système SHALL télécharger un vocal ou un fichier audio d'une conversation autorisée, le transcrire par la commande configurée, renvoyer la transcription dans la conversation, puis la traiter comme un message saisi. Les vocaux MUST être traités dans leur ordre d'arrivée sans retarder les messages texte ; l'audio MUST être effacé après traitement ; le jeton, présent dans l'adresse de téléchargement, MUST n'apparaître ni dans un fichier, ni au journal, ni dans une réponse.

#### Scenario: Vocal autorisé
- **WHEN** un vocal arrive d'une conversation autorisée
- **THEN** sa transcription est renvoyée, puis la réponse de l'agent, et il ne reste aucun fichier audio

#### Scenario: Message texte pendant une transcription longue
- **WHEN** un message texte arrive pendant qu'un vocal est en cours de transcription
- **THEN** il est traité sans attendre la fin de la transcription

#### Scenario: Vocal d'un inconnu
- **WHEN** un vocal arrive d'une conversation non autorisée
- **THEN** rien n'est téléchargé et rien n'est répondu

#### Scenario: Redémarrage demandé pendant une transcription
- **WHEN** `gb redemarrer` est lancé alors qu'un vocal est en file ou en cours de transcription
- **THEN** le redémarrage attend la fin du traitement des vocaux

### Requirement: Aucun message autorisé sans réponse
Le système SHALL répondre par un message clair quand un vocal ne peut pas être traité (moteur non configuré, absent ou en échec, fichier au-delà de la limite de Telegram, aucune parole reconnue) et quand le type du message n'est pas pris en charge ; ces messages MUST NOT être transmis à l'agent.

#### Scenario: Moteur en échec
- **WHEN** la commande de transcription est absente, échoue ou dépasse son délai
- **THEN** l'utilisateur reçoit la raison et l'agent n'est pas appelé

#### Scenario: Fichier trop gros
- **WHEN** l'audio dépasse la taille qu'un bot peut télécharger
- **THEN** l'utilisateur en est averti sans tentative de téléchargement

#### Scenario: Type non pris en charge
- **WHEN** une photo, un document ou un autre contenu sans texte arrive d'une conversation autorisée
- **THEN** l'utilisateur est averti que ce type n'est pas pris en charge
