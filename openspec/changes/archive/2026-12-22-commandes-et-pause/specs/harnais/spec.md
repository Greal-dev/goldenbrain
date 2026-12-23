## ADDED Requirements

### Requirement: Commandes de conversation
Le système SHALL traiter lui-même, dans toute conversation, les commandes `/harnais`, `/model`, `/nouveau`, `/stop` et `/aide`, sans lancer de harnais ; le choix de harnais et de modèle SHALL être mémorisé pour la conversation.

#### Scenario: Changement de harnais par commande
- **WHEN** l'utilisateur envoie `/harnais` suivi du début du nom d'un profil
- **THEN** le profil est retenu pour la conversation, aucune exécution ne démarre et le fil l'annonce

#### Scenario: Nouvelle session
- **WHEN** l'utilisateur envoie `/nouveau` puis un message
- **THEN** le harnais repart sans reprise de session, avec le contexte complet

### Requirement: Commandes natives transmises
Le système SHALL transmettre au harnais, telle quelle et sans préambule, toute commande « / » qui n'est pas une commande de l'application ; il MUST refuser explicitement quand le harnais n'en accepte pas en mode sans écran.

#### Scenario: Commande native
- **WHEN** l'utilisateur envoie `/compact` à un harnais qui accepte les commandes
- **THEN** le harnais reçoit exactement `/compact`

#### Scenario: Harnais sans commande
- **WHEN** l'utilisateur envoie une commande « / » à un harnais qui n'en accepte pas
- **THEN** l'exécution s'arrête sur une erreur qui le dit
