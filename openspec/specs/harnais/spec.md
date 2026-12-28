# harnais Specification

## Purpose
Confier une tâche à n'importe quel agent en ligne de commande, choisir le compte utilisé et continuer le travail quand un abonnement est épuisé.

## Requirements

### Requirement: Harnais interchangeables
Le système SHALL lancer une tâche avec n'importe quel harnais déclaré (commande, reprise de session, format de sortie), et SHALL permettre d'en ajouter un par la seule configuration.

#### Scenario: Reprise de session
- **WHEN** un second message est envoyé à une tâche déjà traitée par le même profil
- **THEN** le harnais reprend sa session et ne reçoit que le message

#### Scenario: Changement de harnais
- **WHEN** une tâche passe à un profil qui n'a pas de session pour elle
- **THEN** le nouveau harnais reçoit le contexte complet et repart du fichier de tâche (brief et registre)

### Requirement: Profil par défaut et bascule
Le système SHALL utiliser le profil par défaut choisi par l'utilisateur ; quand un profil atteint sa limite d'usage, il SHALL être marqué épuisé et l'exécution SHALL reprendre avec le profil disponible suivant de l'ordre de repli.

#### Scenario: Limite atteinte
- **WHEN** le harnais du profil courant répond par une limite d'usage
- **THEN** le profil est marqué épuisé, l'exécution reprend avec le suivant et la conversation le signale

#### Scenario: Échec ordinaire
- **WHEN** le harnais échoue sans signaler de limite
- **THEN** aucun profil n'est marqué épuisé et aucune bascule n'a lieu

#### Scenario: Aucun profil disponible
- **WHEN** tous les profils sont épuisés
- **THEN** l'exécution s'arrête avec une erreur explicite et la cible n'est plus marquée active

### Requirement: Secrets hors des fichiers
Le système SHALL lire les secrets d'un profil (clé d'API) par la commande configurée au moment du lancement ; ils MUST NOT apparaître dans la ligne de commande, la configuration ni le dossier d'état.

#### Scenario: Profil par clé d'API
- **WHEN** un profil déclare un secret
- **THEN** sa valeur est passée au harnais par l'environnement et n'est écrite dans aucun fichier

### Requirement: Choix du modèle
Le système SHALL permettre de choisir le modèle d'un profil pour une conversation, le mémoriser pour les messages suivants et permettre de revenir au modèle par défaut ; un nom de modèle qui pourrait être pris pour une option de commande MUST être refusé.

#### Scenario: Modèle mémorisé
- **WHEN** un message est envoyé avec un modèle, puis un second sans en préciser
- **THEN** les deux utilisent ce modèle

#### Scenario: Nom invalide
- **WHEN** le modèle demandé commence par un tiret ou contient un espace
- **THEN** l'envoi est refusé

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

### Requirement: Admission selon la charge et la priorité
Le système SHALL retenir une exécution de fond (routine, délégation d'un agent) tant que la mémoire disponible, la charge du processeur ou le nombre d'exécutions simultanées dépasse les seuils configurés, et SHALL faire partir d'abord les tâches de priorité haute ; un message de l'utilisateur MUST NOT être retenu.

#### Scenario: Machine saturée
- **WHEN** deux exécutions de fond attendent, l'une de priorité basse arrivée la première, l'autre de priorité haute
- **THEN** à la libération des ressources, la haute part d'abord

#### Scenario: Message de l'utilisateur
- **WHEN** l'utilisateur écrit à une tâche alors que la machine est saturée
- **THEN** son message part aussitôt

### Requirement: Messages pendant un traitement
Le système SHALL accepter un message adressé à une cible dont une exécution est en cours, le mettre en file et l'envoyer à la fin de cette exécution ; un arrêt MUST annuler les messages en file.

#### Scenario: Deux messages pendant un traitement
- **WHEN** deux messages arrivent pendant une exécution
- **THEN** ils partent ensemble, dans l'ordre, dès qu'elle se termine

### Requirement: Question à part et retour en arrière
Le système SHALL traiter `/aparte <question>` sur une copie jetable de la session, sans modifier la session de la conversation, et `/rewind [n]` en faisant reprendre la session avant les n derniers échanges. Les fichiers modifiés MUST NOT être touchés par `/rewind`. Un harnais qui ne sait pas faire ces gestes SHALL le dire.

#### Scenario: Question à part
- **WHEN** l'utilisateur envoie `/aparte <question>` dans une conversation ouverte
- **THEN** la réponse s'affiche et le message suivant reprend la session sans cet échange

#### Scenario: Retour en arrière
- **WHEN** l'utilisateur envoie `/rewind` puis un message
- **THEN** l'agent reprend la session sans le dernier échange
