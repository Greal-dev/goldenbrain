# Modèle de sécurité de l'accès distant

**L'enjeu.** Les agents tournent sans demande d'autorisation : écrire à un agent équivaut à exécuter des commandes sur le poste. Un téléphone associé a donc, par ce biais, **les pouvoirs de l'utilisateur sur tout l'ordinateur**. Masquer un dossier dans l'écran Fichiers évite une fuite par mégarde ; cela n'empêche pas de demander son contenu à un agent. La vraie barrière est l'association.

## Contre qui

| Menace | Réponse |
|---|---|
| Inconnu sur Internet | Aucune adresse publique, aucun port de la box ouvert, jamais `tailscale funnel` |
| Autre appareil du réseau privé, ou invité | Jeton d'appareil exigé, en plus du réseau |
| Page web piégée, ouverte sur le poste ou le téléphone | Hôte et origine vérifiés, en-tête `X-GB`, cookie `SameSite=Strict` |
| Téléphone perdu ou volé | Verrou du téléphone, révocation immédiate, expiration après 30 jours sans usage |
| Document piégé ouvert dans l'aperçu | Bac à sable existant ; politique de contenu stricte sur l'application |
| Google, transporteur des notifications | Notification sans contenu |

Non couvert : un téléphone volé **déverrouillé**, jusqu'à sa révocation ; un poste déjà compromis.

## Accès

1. Éteint par défaut (`[distant] actif = false`). Éteint, la seconde porte n'existe pas.
2. La porte distante écoute sur `127.0.0.1` seulement. `0.0.0.0`, `::` ou une adresse publique font échouer le démarrage de cette porte.
3. Toute requête qui y arrive est distante : sans jeton valide, réponse 401 pour les pages, l'API, les fichiers et le flux. Exceptions : la page d'association, ses fichiers et l'échange du code.
4. L'identité Tailscale transmise par le relais est contrôlée en plus et doit être le compte configuré. Elle ne remplace pas le jeton.
5. Aucun en-tête n'abaisse une requête distante au rang de requête locale.

## Association

1. Sur le poste seulement : Paramètres, Appareils, « Ajouter un téléphone », ou `gb appareil ajouter <nom>`.
2. Le poste affiche un code QR et sa version à recopier : 128 bits d'aléa pour le QR ; dix caractères sans ambiguïté pour la saisie. Le code vaut deux minutes, une fois ; cinq échecs bloquent les associations une minute et annulent le code.
3. Le code voyage dans le fragment de l'adresse, qui n'est envoyé dans aucune requête.
4. En échange, le téléphone reçoit un jeton de 256 bits en cookie `HttpOnly`, `Secure`, `SameSite=Strict`. Le poste n'en garde que l'empreinte, dans le dossier d'état (droits 600), hors du cerveau. Dix appareils au plus.
5. Le poste annonce la nouvelle association à l'écran.

Le générateur de code QR de l'ancien GoldenBrain (229 lignes, sans dépendance) est repris. L'association à distance par Telegram ne l'est pas : elle ferait dépendre l'accès du poste d'un compte Telegram.

Contre un essai répété, le blocage vaut pour tous : cinq codes faux ferment l'association une minute, sans toucher aux appareils déjà associés.

## Révocation

- Sur le poste : Paramètres, Appareils, ou `gb appareil revoquer <nom>` ; `gb appareil revoquer --tous`.
- Sur le téléphone : « Dissocier ce téléphone ».
- Effet immédiat : requêtes refusées, flux ouvert coupé dans la seconde. Un travail déjà lancé continue ; le journal dit quel appareil l'a lancé.
- Téléphone perdu, loin du poste : retirer l'appareil dans la console Tailscale, depuis n'importe quel navigateur. **Telegram n'est pas une voie de secours**, car il est sur le même téléphone.
- Journal : associations, refus, révocations, premier passage du jour ; 200 lignes au plus.

## Dossiers visibles

Règle fixée par l'utilisateur le 23/12/2026 : **tous les dossiers auxquels renvoient les tâches**, en plus du cerveau et de ses miroirs. Elle se calcule seule, sans liste à tenir.

- Dossier cité : visible avec ses sous-dossiers. Fichier cité : le dossier qui le contient est visible, sans ses sous-dossiers ; sinon un seul fichier posé dans `~/Documents` ouvrirait tout Documents.
- Le dossier personnel lui-même n'est jamais une racine : il contient tout le reste, y compris ce qu'aucune tâche ne cite.
- Relevé du 23/12/2026 : 37 dossiers, dont les comptabilités et les dépôts de code cités. Téléchargements n'est cité nulle part, il n'est donc pas visible.
- Hors du cerveau : lecture seule. Le chemin est résolu puis confronté aux racines, liens symboliques compris.
- Toujours masqués, à distance, cerveau et miroirs compris, sans réglage pour les montrer : noms commençant par un point (donc configuration, état, profils de navigateur, `.git`) ; fichiers de clés et de secrets reconnus à leur nom (`gb/poste.py`, `MASQUES`) ; fichier texte dont le contenu porte une clé privée ou un jeton d'un format connu.
- Le nombre d'éléments masqués s'affiche, jamais leur nom. Un accès direct à leur chemin répond « introuvable ».
- La règle vaut pour la liste, l'aperçu, la recherche et la copie.
- Une note ou une tâche qui parle de secrets reste lisible ; elle ne l'est plus si son contenu porte une clé ou un jeton, ou si son nom annonce des mots de passe. Elle ne se modifie pas non plus à distance.
- Toute réponse et tout événement envoyés au téléphone sont caviardés : une clé écrite dans l'état, le registre ou une discussion s'affiche « [clé masquée] ».
- Un chemin recopié dans une tâche ou son registre, même depuis un courriel, rend son dossier visible : conséquence de la règle, sans effet pour qui n'est pas associé.
- Limites : un mot de passe écrit en clair dans un fichier ordinaire n'est pas reconnu ; au-delà de 5 Mo, le contenu n'est plus examiné ; un secret sans format connu, cité dans une discussion, n'est pas reconnu ; une clé écrite dans un document bureautique ou un PDF reste visible dans son aperçu en image.

## Gestes depuis le téléphone

| Libres | Confirmés | Réservés au poste |
|---|---|---|
| Lire, chercher | Valider une tâche (elle est archivée) | Associer ou révoquer un autre appareil |
| Écrire à un agent, lui confier une tâche | Arrêter un travail | Configuration |
| Cocher, changer statut, échéance, priorité | Écrire dans une donnée protégée | Écrire ou modifier la commande d'une automatisation |
| Créer une tâche ou une note | Lancer une automatisation ou une routine existante | Redémarrer le service, ouvrir une application du poste |
| Joindre une photo, un fichier, un vocal | Supprimer un fichier à trier | |
| Choisir le harnais d'une discussion | Suspendre les routines, changer le harnais par défaut | |

Copier un fichier sur le téléphone demande une confirmation à l'écran seulement : l'aperçu donne déjà le contenu.

La confirmation est exigée par le serveur (réponse 428 déjà en usage pour les données protégées), pas seulement par l'écran. Une route absente de cette table est refusée à distance : une route ajoutée plus tard reste fermée tant qu'on ne l'y a pas inscrite.

## Tenue du service

- 64 connexions distantes au plus, dont 8 associations en cours, corps d'association attendu 5 secondes au plus : un appareil non associé ne bloque pas le poste.
- Fichiers envoyés par blocs ; page de PDF bornée à 1 600 points, mémoire et processeur plafonnés ; conversion bureautique sans réseau, refusée à distance si le système ne permet pas de la couper.
- À distance, seuls les textes, tableaux et documents bureautiques du cerveau se modifient, jamais un script ni une configuration.
- L'interface, sur le poste comme à distance, n'exécute que ses propres fichiers (politique de contenu).
- Le jeton est lié au nom du poste, pas au port : aucun autre service ne doit être publié sous ce nom.

## Avant d'ouvrir

1. Un test par règle ci-dessus, prouvant que le geste interdit échoue.
2. Une revue adversariale indépendante, sans défaut grave ouvert.
3. L'accord écrit de l'utilisateur, puis l'activation par lui ou devant lui.
4. Contrôle après activation : `ss -ltn` ne montre 8400 et 8401 que sur `127.0.0.1` ; `tailscale serve status` ne mentionne pas `funnel` ; une requête sans jeton répond 401.
