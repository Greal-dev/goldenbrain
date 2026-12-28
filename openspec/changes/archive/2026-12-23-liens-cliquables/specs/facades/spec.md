## ADDED Requirements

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
