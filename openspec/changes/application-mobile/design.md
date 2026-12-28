# Conception

Marquage : [vérifié] constaté dans le code, sur le poste ou dans une documentation citée ; [à vérifier] à prouver dans le lot nommé.

## Une seule application, une coquille de plus

Même adresse, mêmes modules (`core.js`, `detail.js`, `lists.js`). Sous 928 px, `mobile.js` et `mobile.css` remplacent les volets et leur barre. Deux applications séparées divergeraient à chaque évolution.

| Écran | Données existantes | Manque |
|---|---|---|
| Accueil, À traiter | `GET /api/aujourdhui` : `attente`, `actives`, `a_trier`, `interrompues` | Les tâches terminées à valider n'y sont pas [vérifié] : ajouter `a_valider` |
| Tiroir | `GET /api/arbre`, `niveau`, `recents`, `recherche` | rien |
| Conversation | `GET /api/conversation`, `POST /api/message`, `GET /api/flux`, `POST /api/stop` | Recharger au retour au premier plan : Android coupe le flux en arrière-plan [à vérifier, lot 2] |
| Fiche | `GET /api/tache`, `POST /api/case`, `PUT /api/zone`, `PATCH /api/tache` | rien |
| Fichiers | `GET /api/documents`, `texte`, `apercu`, `fichier`, limités au cerveau et aux miroirs [vérifié] | Dossiers cités par les tâches, en lecture seule (`gb/poste.py`) |
| Joindre, vocal | Corps JSON de 2 Mo au plus [vérifié] | Route de dépôt en flux, 20 Mo au plus |

La carte d'une tâche en attente affiche sa zone « État » en entier : l'agent y écrit déjà ce qu'il attend. Aucun champ nouveau.

## Charte

1. Couleurs de `app.css`, thèmes clair et sombre ; l'ambre est réservé au geste principal.
2. Police du système, 16 px ; 14 px pour le secondaire ; 12 px pour les seuls onglets.
3. Contraste d'au moins 4,5:1 ; l'encre la plus pâle du bureau n'est pas reprise.
4. Cible tactile : 44 px de haut au moins, 36 px pour une puce.
5. Marges de 20 px, listes séparées par un filet, pas de cartes empilées.
6. Un geste principal par écran, à portée de pouce.
7. Le bouton Retour d'Android ferme le tiroir ou la feuille avant de changer d'écran.
8. Vide : dire quoi faire. Erreur : dire la cause et le remède. Chargement : squelette au-delà de 300 ms.
9. Mouvement seulement en réponse à un geste ; aucun si l'appareil le demande.
10. Tout état porté par une couleur l'est aussi par un mot.

## PWA plutôt que native

| Critère | PWA | Android native |
|---|---|---|
| Règle du dépôt (aucune dépendance, aucune compilation) | tenue | rompue : outillage Android, signature, mises à jour |
| Code partagé avec le bureau | presque tout | conversation, Markdown, fiche et aperçus à refaire |
| Icône, plein écran | oui, en HTTPS | oui |
| Notification, application fermée | oui, par le service de push du navigateur | oui |
| Micro, photo, fichier | oui, en HTTPS | oui |
| Partage depuis une autre application | oui sur Android [à vérifier, lot 6] | oui |
| Widget, bouton vocal permanent | non | oui |
| iPhone un jour | oui, avec des limites | seconde application |

**Décision : PWA.** Les seuls gains propres au natif sont le widget et l'accès vocal permanent, que le brief ne demande pas. Motif de révision : les notifications du lot 5 n'arrivent pas de façon fiable sur le téléphone réel.

## Accès : `tailscale serve` devant une porte distincte

Le service garde `127.0.0.1:8400`, inchangé. L'accès distant ouvre une **seconde porte**, `127.0.0.1:8401`, où toute requête est tenue pour distante. `tailscale serve` la publie en HTTPS, sur le réseau privé seulement (https://tailscale.com/docs/features/tailscale-serve).

- L'ancien GoldenBrain interdisait `serve`, car les requêtes relayées arrivaient par la boucle locale et passaient pour locales. La porte distincte supprime ce défaut : l'origine se lit au port, pas à l'adresse.
- Écarté : écouter sur l'adresse Tailscale avec un certificat en fichier. Il se renouvelle à la main tous les 90 jours, et l'écoute échoue si Tailscale démarre après le service.
- Le poste est déjà dans le réseau privé, un certificat y a déjà été émis et l'utilisateur a déjà le droit de piloter Tailscale [vérifié] : aucune commande d'administrateur à prévoir.
- À prouver au lot 1 : flux d'événements non retenu par le relais ; renouvellement automatique du certificat ; installation et service worker sur ce nom.

## Sans l'ordinateur

L'ordinateur est la seule source, donc rien n'est recopié.

| Situation | Comportement |
|---|---|
| Éteint, en veille, ou Tailscale coupé sur le téléphone | L'application s'ouvre (fichiers d'interface en cache), dit qu'il ne répond pas, donne l'heure du dernier échange et les vérifications à faire. Elle ne prétend pas distinguer ces trois causes. |
| Message écrit pendant ce temps | Gardé en brouillon sur le téléphone, **jamais envoyé seul** : une consigne lancée des heures plus tard peut être périmée. |
| Besoin d'écrire quand même | Telegram, déjà en service : il garde le message 24 h et le remet au retour [à vérifier, lot 1]. |
| Coupure pendant un travail | L'agent continue sur le poste ; la conversation est relue au retour. |
| Retour | Nouvel essai au premier plan, puis toutes les 15 s tant que l'écran est ouvert. |

Le poste est un portable réglé pour se verrouiller sans se mettre en veille quand le capot se ferme [vérifié] : il reste joignable. Éteint ou batterie vide, il ne l'est plus.

## Notifications

- Déclencheurs : une tâche passe à « attend ma réponse » ; une tâche confiée depuis le téléphone se termine ou échoue. Pas de rappel, une seule notification remplacée par la suivante.
- Le message ne contient **rien** : le téléphone affiche « Une tâche attend votre réponse ». Google, qui le transporte, ne voit que l'heure et l'appareil.
- Sans contenu, aucun chiffrement n'est à programmer. Reste une signature ECDSA P-256, absente de la bibliothèque standard : la commande `openssl`, présente sur le poste, la produit [à vérifier, lot 5].
- Repli si l'essai échoue : le pont Telegram envoie la même phrase. Aujourd'hui il ne fait que répondre [vérifié].

## Vocal

1. **Dès le lot 2, sans code** : la dictée du clavier du téléphone fonctionne dans la zone de saisie. Selon son réglage, elle peut passer par Google.
2. **Lot 6** : le micro enregistre, le poste transcrit avec le moteur déjà installé pour Telegram, le texte revient **dans la saisie** pour relecture. Durée mesurée le 23/12/2026 : 121 s pour 77 s de parole. C'est acceptable pour un message, trop lent pour une conversation.
3. Conversation vocale en direct : écartée, faute de moteur assez rapide sur le poste.

## Parcours arrêtés

- **Décider** : notification, À traiter, lire la question, Répondre. Trois gestes, sans passer par l'arborescence.
- **Confier** : ouvrir, écrire, envoyer. La direction range et délègue.
- **Retrouver** : tiroir, chercher ou déplier, toucher la tâche ; son titre mène à la fiche.
- **Montrer un fichier** : depuis la discussion, `+`, Un fichier de l'ordinateur, choisir, Joindre ; la pièce revient dans la saisie de cette discussion. Ou depuis Fichiers, vers une discussion au choix.
- **Ajouter pendant un travail** : le message part en file et le dit ; le bouton rond arrête le travail quand la saisie est vide.
- **Rattraper une coupure** : une tâche interrompue figure dans « À traiter », avec Relancer et Écarter.

## Gestes

- Glisser vers la droite n'importe où ouvre le tiroir ; vers la gauche le ferme. Le bord de l'écran reste au geste Retour d'Android.
- Appui long sur un onglet : discussions récentes, filtre de « À traiter », fichiers récents. Raccourci seulement : la même chose existe par un simple toucher ailleurs.
- La réponse qui s'écrit ne touche jamais à la saisie : le texte en cours et le clavier restent en place.
- Tablette tenue droite : même coquille, colonne de 640 px centrée.

## Contrat entre serveur et écran

Erreurs : `{"erreur": "…"}`. À distance, 401 = appareil non associé ou révoqué, 428 = confirmation requise (refaire la requête avec `"confirmer": true`), 403 = réservé au poste.

| Route | Rend |
|---|---|
| `GET /api/etat` | en plus : `distant: {a_distance, appareil, actif}`, `dictee: bool` |
| `GET /api/aujourdhui` | en plus : `a_valider: [tâche]` ; chaque tâche de `attente` et `a_valider` porte `etat` (zone État, texte) |
| `GET /api/poste?chemin=` | `{chemin, parent, dossiers: [{nom, chemin}], documents: [{nom, chemin, source: "poste", taille, modifie}], masques, tronque}` ; chemin vide : les racines visibles |
| `GET /api/poste/recherche?q=` | `{documents: [{nom, chemin, source, dossier}], partiel}` : dossiers cités, cerveau et miroirs |
| `GET /api/texte`, `apercu`, `fichier`, `bureautique` | acceptent `source=poste`, avec le `chemin` rendu ci-dessus |
| `GET /api/pages?chemin=&source=` | `{pages}` ; Android n'affiche pas un PDF dans une page web, l'écran en montre les images |
| `GET /api/page?chemin=&source=&n=` | image PNG de la page `n`, à partir de 1 (PDF ou document bureautique) |
| `POST /api/liens` | à distance : un lien vers un dossier ou fichier du poste porte `source: "poste"` et `chemin`, ou n'est pas rendu |
| `POST /api/depot?cible=&nom=` | corps brut, 20 Mo au plus : `{nom, chemin, taille}` ; le `chemin` se cite dans le message |
| `POST /api/dictee` | corps brut audio, 20 Mo au plus : `{id}` |
| `GET /api/dictee?id=` | `{etat: "en-cours" \| "fait" \| "echec", texte, erreur}` ; relisible dix minutes |
| `GET /api/notifications` | `{cle, abonne}` : clé publique VAPID en base64url |
| `POST /api/notifications` | `{abonnement: PushSubscription \| null}` : abonne ou désabonne cet appareil |
| `POST /api/association` | `{code, nom}`, sans jeton : pose le cookie, `{ok, nom}` |
| `POST /api/dissociation` | dissocie l'appareil appelant |
| `GET /api/appareils` | poste seul : `{actif, adresse, appareils: [{nom, cree, vu}], annonce}` |
| `POST /api/appareils` | poste seul : `{nom}` donne `{code, adresse, qr (SVG), expire_s}` |
| `POST /api/appareils/revoquer` | poste seul : `{nom}` ou `{tous: true}` |

L'adresse du code est `https://<nom>/associer.html#<code>`. Sans jeton, seuls sont servis `associer.html`, `associer.js`, `associer.css`, `manifest.webmanifest` et `icone-*.png` ; toute autre page rend 401 avec le contenu d'`associer.html`.
