## ADDED Requirements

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
