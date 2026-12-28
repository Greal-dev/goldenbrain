# facades Specification

## Purpose
Offrir les mêmes gestes à l'utilisateur (interface) et aux agents (commande), avec des requêtes vérifiées.

## Requirements

### Requirement: Deux façades, un cœur
Le système SHALL offrir chaque geste de l'interface sous forme de commande `gb`, les deux passant par le même cœur.

#### Scenario: Geste d'un agent
- **WHEN** un agent exécute `gb registre "<texte>"` pendant une exécution
- **THEN** la ligne est ajoutée à la tâche courante et l'interface ouverte se met à jour

### Requirement: Requêtes vérifiées
Le système SHALL refuser toute requête dont l'hôte n'est pas autorisé ou dont l'origine est étrangère, et toute écriture sans l'en-tête `X-GB`.

#### Scenario: Écriture depuis une autre origine
- **WHEN** une page d'une autre origine tente une écriture
- **THEN** la requête est refusée et rien n'est modifié

### Requirement: Documents servis sans exécution
Le système SHALL servir un fichier du cerveau avec une politique de bac à sable, de sorte qu'un document HTML ou SVG ne s'exécute pas dans l'origine de l'application ; les types sans script (PDF, image matricielle, son, vidéo) SHALL être servis sans cette politique pour rester lisibles par le navigateur.

#### Scenario: Document HTML
- **WHEN** un document HTML du cerveau est ouvert depuis l'interface
- **THEN** la réponse porte `Content-Security-Policy: sandbox`

#### Scenario: Document PDF
- **WHEN** un document PDF du cerveau est affiché dans l'interface
- **THEN** la réponse ne porte pas de politique de bac à sable

### Requirement: Liens cités cliquables
Le système SHALL rendre cliquables, dans tout texte affiché, les adresses web et les chemins de fichiers ou de dossiers qui existent. Un chemin relatif se lit depuis le dossier de la conversation, puis depuis chaque dossier au-dessus. Une référence introuvable SHALL rester un texte ordinaire.

#### Scenario: Chemin entre accents graves
- **WHEN** un agent cite `` `Jardin/plan.md` `` et que la note existe
- **THEN** un clic ouvre la note dans l'application

#### Scenario: Chemin inexistant
- **WHEN** un agent cite un fichier absent ou une commande
- **THEN** le texte reste sans lien

### Requirement: Ouverture confinée d'un lien
Le système SHALL n'ouvrir un lien que sur un geste de l'utilisateur, et seulement s'il désigne un élément du cerveau, d'un miroir ou du dossier personnel, liens symboliques résolus. Un fichier exécutable SHALL ne jamais être lancé : son dossier s'ouvre à sa place.

#### Scenario: Fichier hors du dossier personnel
- **WHEN** un texte cite `/etc/passwd`, directement ou par un lien symbolique
- **THEN** aucun lien n'est proposé et l'ouverture est refusée

#### Scenario: Script
- **WHEN** l'utilisateur clique sur un lien vers un script
- **THEN** le dossier du script s'ouvre et le script n'est pas lancé

### Requirement: Miroir lent sans effet sur les autres liens
Le système SHALL borner l'attente d'un miroir interrogé directement ; les autres liens s'affichent sans l'attendre, et la référence en attente est redemandée.

#### Scenario: Montage figé
- **WHEN** un miroir ne répond pas
- **THEN** les autres références sont résolues dans le délai et celle du miroir est signalée en attente

### Requirement: Notification à l'écran du poste
Quand une tâche se met à attendre l'utilisateur, le système SHALL afficher sur le poste une notification courte qui reste jusqu'au clic, page ouverte ou non. Il SHALL n'en afficher qu'une à la fois par défaut, se taire 15 minutes après tout clic (durée réglable), ne rien afficher tant que l'application est au premier plan, et taire l'arriéré du premier démarrage.

#### Scenario: Demande pendant un autre travail
- **WHEN** un agent met sa tâche en attente de l'utilisateur et finit sa réponse
- **THEN** la notification montre le titre, le projet, un extrait de l'état et le nombre d'autres en attente

#### Scenario: Clic
- **WHEN** l'utilisateur clique sur la notification
- **THEN** la tâche s'ouvre dans la page déjà ouverte, ou à défaut dans le navigateur, et aucune autre n'apparaît pendant 15 minutes

#### Scenario: Dans 15 minutes
- **WHEN** l'utilisateur choisit « Dans 15 min »
- **THEN** la notification se ferme et revient après ce délai si la tâche attend toujours

#### Scenario: Plus tard
- **WHEN** l'utilisateur choisit « Ignorer »
- **THEN** la notification se ferme, la tâche reste en attente et n'est plus rappelée

#### Scenario: Redémarrage du service
- **WHEN** le service redémarre alors qu'une notification n'a pas été cliquée
- **THEN** elle est affichée de nouveau, sans doublon

### Requirement: Page HTML avec ses fichiers voisins
Le système SHALL afficher une page HTML du cerveau avec les styles, images, polices et médias qu'elle appelle par un chemin relatif, sans exécuter ses scripts. L'utilisateur SHALL pouvoir activer les scripts de la page affichée ; ils s'exécutent alors dans une origine opaque, sans lire l'application ni les services du poste. Cet affichage MUST NOT servir un autre type de fichier, ni répondre à la porte distante.

#### Scenario: Style et image voisins
- **WHEN** l'utilisateur ouvre une page qui appelle `style.css` et `image.png` de son dossier
- **THEN** la page s'affiche avec ce style et cette image, et ses scripts restent inactifs

#### Scenario: Scripts activés
- **WHEN** l'utilisateur choisit « Activer les scripts »
- **THEN** la page s'anime, et une requête de sa part vers l'application échoue

### Requirement: Interface de bureau au choix
Le système SHALL proposer trois interfaces de bureau à la même adresse : Ancienne, Volets et Atelier. Le même choix SHALL figurer dans les paramètres de chacune, le dernier choix étant retenu sans modifier les données. Un écran étroit SHALL toujours recevoir l'interface du téléphone. L'interface compilée SHALL être versionnée avec le dépôt : servir l'application MUST NOT demander d'outil de compilation.

#### Scenario: Passage à la nouvelle interface
- **WHEN** l'utilisateur choisit une autre interface dans les paramètres
- **THEN** l'élément affiché y est rouvert, et la prochaine visite s'ouvre dans cette interface

#### Scenario: Retour
- **WHEN** l'utilisateur choisit l'ancienne interface
- **THEN** elle s'ouvre sur le même élément

#### Scenario: Saisie en cours
- **WHEN** l'utilisateur quitte l'onglet d'une note modifiée et non enregistrée dans l'Atelier
- **THEN** l'onglet reste ouvert et marqué, et la saisie y est retrouvée

### Requirement: Listes complètes
Le système SHALL fournir toutes les tâches demandées, au-delà de la limite par défaut.

#### Scenario: Plus de tâches que la limite
- **WHEN** l'interface demande jusqu'à 5 000 tâches dans un cerveau qui en compte 200
- **THEN** les 200 sont rendues

### Requirement: Onglets de l'Atelier
L'Atelier SHALL permettre d'ouvrir une tâche, une note, un document ou un dossier dans son propre onglet, devant ou en arrière-plan. Un onglet ainsi ouvert MUST NOT être remplacé par un simple clic ailleurs. Les onglets SHALL être retrouvés à la visite suivante.

#### Scenario: Ouvrir en arrière-plan
- **WHEN** l'utilisateur choisit « Ouvrir en arrière-plan » au clic droit sur une tâche
- **THEN** un onglet s'ajoute, et l'élément affiché ne change pas

#### Scenario: Fermer les autres
- **WHEN** l'utilisateur ferme les autres onglets alors que l'un d'eux porte une saisie non enregistrée
- **THEN** cet onglet reste ouvert

### Requirement: Second volet de l'Atelier
L'Atelier SHALL pouvoir afficher un second élément à côté du premier. Enregistrer au clavier MUST ne concerner que le volet où l'utilisateur a agi en dernier. Fermer le second volet MUST NOT fermer l'onglet ni perdre une saisie.

#### Scenario: Deux saisies en cours
- **WHEN** les deux volets portent une saisie et que l'utilisateur, dans celui de droite, fait Ctrl+S
- **THEN** seul le fichier de droite est enregistré

#### Scenario: Le même élément
- **WHEN** l'utilisateur ouvre dans le volet principal l'élément affiché à côté
- **THEN** les deux volets échangent leur contenu

### Requirement: Suppression à portée dans l'Atelier
L'Atelier SHALL proposer la suppression d'une tâche depuis son statut, au clic droit et au clavier, toujours une tâche à la fois et après confirmation.

#### Scenario: Refus de la confirmation
- **WHEN** l'utilisateur annule
- **THEN** la tâche est inchangée

#### Scenario: Suppression confirmée
- **WHEN** l'utilisateur confirme
- **THEN** le fichier va à la corbeille et l'onglet de la tâche se ferme

### Requirement: Vues du volet de l'Atelier
Le volet de gauche de l'Atelier SHALL donner accès en un clic à l'arborescence, à la vue « Aujourd'hui », aux tâches importantes et aux fichiers favoris. L'arborescence SHALL montrer en permanence le filtre entre tout, tâches, notes et documents.

#### Scenario: Changer de vue
- **WHEN** l'utilisateur clique sur « Aujourd'hui » dans la barre de gauche
- **THEN** le volet liste ce qui l'attend, et l'élément affiché au centre ne change pas

### Requirement: Statut et échéance dans le tableau
Le tableau de l'Atelier SHALL permettre de changer le statut par une liste et l'échéance par un calendrier, ouverts d'un clic dans la case, sans ouvrir la tâche. Sur une ligne sélectionnée, le choix SHALL valoir pour toute la sélection, ce que la liste annonce. Valider SHALL demander confirmation et ne porter que sur une tâche.

#### Scenario: Fixer une échéance
- **WHEN** l'utilisateur clique dans une case d'échéance vide puis sur un jour
- **THEN** l'échéance est inscrite dans la tâche, et une annulation est proposée

#### Scenario: Plusieurs tâches
- **WHEN** deux tâches sont sélectionnées et que l'utilisateur choisit un statut dans la case de l'une
- **THEN** les deux tâches prennent ce statut
