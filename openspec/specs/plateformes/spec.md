# plateformes Specification

## Purpose

TBD - created by archiving change windows-macos. Update Purpose after archive.

## Requirements

### Requirement: Trois systèmes, un même comportement
Le système SHALL fonctionner sous Linux, Windows et macOS avec la seule bibliothèque standard de Python 3.11 ou plus récent. Une fonction absente d'un système SHALL être refusée ou éteinte avec un message, sans arrêter l'application.

#### Scenario: Outil de notification absent
- **WHEN** le service démarre sur un poste sans outil de notification
- **THEN** le journal nomme l'outil manquant et le service continue

#### Scenario: Aperçu à distance sans isolement du réseau
- **WHEN** un téléphone demande l'aperçu d'un document bureautique sur un système qui ne peut couper la conversion du réseau
- **THEN** l'aperçu est refusé avec sa raison

### Requirement: Chemins de Windows
Sous Windows, le système SHALL accepter un chemin écrit avec des antislashs, et ne rendre que des identifiants à barre oblique. Il SHALL refuser un chemin relatif qui nomme un lecteur ou un flux NTFS, masquer les secrets quel que soit le séparateur, et ne créer aucun nom réservé par Windows. Un partage réseau cité dans un texte MUST NOT être consulté, car Windows s'y authentifierait.

#### Scenario: Flux NTFS
- **WHEN** une requête demande `note.md::$DATA` ou `C:\secret.md`
- **THEN** elle est refusée

#### Scenario: Partage réseau cité
- **WHEN** un texte cite `\\serveur\partage\a.txt`, hors du cerveau et de ses miroirs
- **THEN** aucun lien n'est proposé et le serveur n'est pas contacté

### Requirement: Fins de ligne conservées
Le système SHALL conserver les fins de ligne d'un fichier entièrement en CRLF, sur tout système.

#### Scenario: Case cochée dans un fichier CRLF
- **WHEN** l'utilisateur coche une case d'une tâche dont les lignes finissent par CRLF
- **THEN** un seul caractère du fichier change

### Requirement: Message transmis intact à l'agent
Sous Windows, le système SHALL transmettre un message à l'agent sans que cmd.exe l'interprète ni le coupe, et le donner sur l'entrée standard quand il dépasse la longueur d'une ligne de commande. S'il ne peut garantir l'un ou l'autre, il SHALL refuser d'exécuter plutôt que de déformer le message.

#### Scenario: Agent installé par npm
- **WHEN** l'agent est un lanceur `.cmd` de npm et que le message porte plusieurs lignes et un « & »
- **THEN** le programme visé par le lanceur est exécuté directement, et reçoit le message entier

### Requirement: Arrêt de l'agent et de sa descendance
Le système SHALL arrêter, avec un agent, les processus qu'il a lancés.

#### Scenario: Commande longue
- **WHEN** l'utilisateur arrête un agent qui attend une commande
- **THEN** la commande s'arrête aussi

### Requirement: Notification native de Windows et de macOS
Sous Windows et macOS, le système SHALL afficher la notification du système. N'apprenant pas le clic, il SHALL la tenir pour vue dès l'affichage : elle ne revient pas, et le silence réglé commence aussitôt. Le texte d'une tâche MUST NOT entrer dans le script qui l'affiche.

#### Scenario: Titre piégé
- **WHEN** une tâche dont le titre contient des guillemets et `$(…)` se met à attendre l'utilisateur
- **THEN** la notification montre ce titre tel quel et rien n'est exécuté

### Requirement: Service de session
Le système SHALL fournir de quoi démarrer à l'ouverture de session sous Linux, Windows et macOS, sans droit d'administrateur, et `gb redemarrer` SHALL agir sur ce service.

#### Scenario: Service non installé
- **WHEN** l'utilisateur lance `gb redemarrer` sous Windows ou macOS sans avoir installé le service
- **THEN** la commande échoue et renvoie à l'installation
