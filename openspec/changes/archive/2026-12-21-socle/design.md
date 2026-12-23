# Conception — socle

## Principes

1. **Le cerveau est la seule source.** Tâches, notes, documents : des fichiers du second cerveau. Aucune base de données. L'application ne tient qu'un index en mémoire, reconstruit par balayage.
2. **Rien d'éphémère dans le cerveau.** Conversations, journaux d'exécution, brouillons : dans le dossier d'état (`~/.local/state/goldenbrain-zero/`), purgés après rétention. Le cerveau ne reçoit que la tâche (un fichier, registre inclus), les notes et les livrables.
3. **Un cœur, deux façades.** Le cœur (`gb/`) porte toute la logique. La CLI `gb` (pour l'IA et le terminal) et l'API HTTP (pour l'interface) n'en sont que des façades : tout geste de l'interface existe en commande.
4. **Zéro dépendance.** Python ≥ 3.11, bibliothèque standard. Interface : HTML, CSS, JavaScript sans compilation.
5. **Adaptation par configuration.** Noms de dossiers, champs, statuts, harnais : `~/.config/goldenbrain-zero/config.toml`. `gb init <chemin>` détecte les conventions du cerveau.

## Modèle

- **Niveau** : un dossier du cerveau. La racine est le niveau « management » ; un dossier qui a des sous-niveaux porteurs de tâches est une « direction » ; un dossier terminal est « opérationnel ».
- **Tâche** : fichier Markdown dans un dossier de tâches (`taches/` par défaut) d'un niveau. Elle appartient au niveau parent de ce dossier. Une tâche d'un niveau supervise les tâches des niveaux inférieurs. Identifiant : chemin relatif du fichier.
- **Registre** : section `## Registre` de la tâche ; une ligne par action (`- AAAA-MM-JJ HH:MM · auteur · texte`), 200 caractères au plus, ajout seul.
- **Note** : tout autre fichier Markdown. **Document** : tout fichier non Markdown, dans le cerveau ou dans une racine miroir (même arborescence, par exemple un Drive monté).
- **Cible de conversation** : `t:<id de tâche>` (parler à l'exécutant d'une tâche) ou `d:<chemin de dossier>` (parler au responsable d'un niveau, sans créer de fichier).
- **Harnais** : définition déclarative d'un agent en ligne de commande (commande, reprise de session, format de sortie, motifs de limite d'usage). **Profil** : un harnais + un compte (abonnement ou clé d'API, par variables d'environnement ; les secrets sont résolus par commande, jamais écrits). Un profil par défaut, un ordre de repli (un profil `repli = false` ne sert que choisi explicitement) ; un profil qui atteint sa limite est marqué épuisé et le suivant prend le relais. La continuité entre harnais tient au fichier de tâche (brief + registre), pas à la session.
- **Routine** : champ `routine:` de la tâche (cron à 5 champs, ou `quotidien HH:MM`, `hebdo <jour> HH:MM`, `mensuel <J> HH:MM`). **Automatisation** : champ `automatisation:` (commande shell exécutée dans le niveau) ; une routine dotée d'une automatisation exécute la commande, sinon lance l'agent.
- **Bilan de fichiers** : après chaque exécution, les fichiers créés ou modifiés dans le cerveau pendant l'exécution sont relevés ; les créations attendent un tri (garder / supprimer → corbeille) ; une modification de fichier protégé lève une alerte.

## Modules

| Module | Rôle |
|---|---|
| `config.py` | configuration, défauts, détection (`init`), état persistant (profil par défaut, profils épuisés) |
| `frontmatter.py` | lecture et écriture chirurgicale du frontmatter, registre |
| `cerveau.py` | confinement des chemins, balayage, arbre, tâches, notes, documents, recherche |
| `harnais.py` | définitions des harnais, profils, construction de commande, normalisation des sorties, détection de limite |
| `executions.py` | lancement, flux, arrêt, bascule, conversations, bilan de fichiers, tri, ménage |
| `routines.py` | expression de routine, ordonnanceur avec rattrapage |
| `api.py` | serveur HTTP, API JSON, flux SSE, fichiers statiques |
| `cli.py` | commande `gb` |
| `web/` | interface |

## Contrat d'API

Base `/api`. JSON en UTF-8. Erreur : `{"erreur": "<message>"}` avec le code HTTP (400 entrée invalide, 403 interdit, 404 introuvable, 409 fichier modifié entre-temps). Toute requête autre que GET porte l'en-tête `X-GB: 1` et `Content-Type: application/json`.

Types :

```
Tache = { id, titre, statut, libelle, groupe ("ouvert"|"attente"|"clos"), niveau (chemin du dossier, "" = racine),
          echeance (""|AAAA-MM-JJ), routine, automatisation, modifie (ISO), active (bool : exécution en cours),
          dernier_registre (texte|null), a_trier (nombre de fichiers en attente de tri) }
Evenement = { h (ISO), t ("utilisateur"|"texte"|"outil"|"systeme"|"erreur"|"brut"|"fin"), texte,
              profil?, code?, limite?, fichiers? }
`mtime` est un témoin de version opaque (empreinte du contenu), à renvoyer tel quel.
Fichier = { chemin, etat ("cree"|"modifie"|"supprime"), ephemere (bool), protege (bool), tri ("attente"|"garde"|"") }
```

| Méthode et chemin | Entrée | Réponse |
|---|---|---|
| GET `/etat` | | `{ cerveau:{nom,racine}, statuts:[{valeur,libelle,groupe}], roles:{defaut,lancement,termine,attente_utilisateur}, profils:[{id,libelle,harnais,installe,verifie,repli,epuise_jusqua,defaut}], ordre:[id], actives:[cible], a_trier:n }` |
| GET `/arbre` | | `{ chemin:"", nom, fiche, ouvertes, ouvertes_total, enfants:[…] }` |
| GET `/niveau?chemin=` | | `{ chemin, nom, role, fil:[{chemin,nom}], fiche:{chemin}|null, taches:[Tache], sous_taches:[Tache], notes:[{chemin,titre,modifie}], sous_dossiers:[{chemin,nom,ouvertes_total}] }` |
| GET `/tache?id=` | | `Tache + { corps, registre:[{date,auteur,texte}], meta:{…}, mtime, profil, fichiers:[Fichier], supervisees:n }` |
| POST `/tache` | `{niveau,titre,corps?,routine?,automatisation?,echeance?}` | Tache |
| PATCH `/tache` | `{id, statut?,echeance?,routine?,automatisation?,profil?, corps?+mtime}` | Tache détaillée |
| POST `/registre` | `{id,texte,auteur?}` | `{ok:true}` |
| GET `/note?chemin=` | | `{chemin,titre,contenu,mtime}` |
| PUT `/note` | `{chemin,contenu,mtime}` | `{mtime}` |
| POST `/note` | `{dossier,titre,contenu?}` | `{chemin}` |
| GET `/documents?chemin=` | | `{documents:[{nom,chemin,source,taille,modifie}]}` |
| GET `/fichier?chemin=&source=` | | le fichier |
| GET `/conversation?cible=` | | `{evenements:[Evenement], active, profil}` |
| POST `/message` | `{cible,texte,profil?}` | `{ok:true,profil}` |
| POST `/stop` | `{cible}` | `{ok:true}` |
| POST `/automatisation` | `{id}` | `{ok:true}` |
| POST `/tri` | `{id ou cible, chemin, action:"garder"|"supprimer"}` | `{ok:true}` |
| GET `/aujourdhui` | | `{attente:[Tache], actives:[Tache], echeances:[Tache], routines:[Tache], a_trier:[{id,titre,chemin}]}` |
| GET `/recherche?q=` | | `{taches:[Tache], notes:[{chemin,titre}]}` |
| POST `/profils` | `{defaut?,ordre?,reactiver?}` | comme `/etat` |
| GET `/flux?cible=` | | SSE : chaque message est un Evenement de la cible. `cible=*` : `{t:"etat"}` à chaque changement (lancement, fin, écriture) — l'interface recharge ses listes. |

## Sécurité

- Écoute sur `127.0.0.1` ; en-tête `Host` vérifié contre la liste des hôtes autorisés ; `Origin`, s'il est présent, doit correspondre.
- Tout chemin reçu est résolu puis vérifié à l'intérieur de la racine (ou d'une racine miroir pour les documents).
- Les secrets des profils sont lus à l'exécution par la commande configurée, jamais stockés ni journalisés.
- Défaut d'autonomie : les harnais sont lancés sans demande de permission (sans écran, une demande bloquerait l'exécution). Réglable par harnais dans la configuration.

## Charte d'interface

1. Typographie : pile système (`system-ui`), 14 px de base, titres en graisse 650, chiffres tabulaires ; police à chasse fixe pour les chemins et les sorties d'outil.
2. Couleurs : fond papier chaud clair, texte encre ; un seul accent (ambre doré) pour l'action principale et l'élément sélectionné ; thème sombre par `prefers-color-scheme`.
3. Statuts : pastille de couleur + libellé ; ouvert = neutre, en cours = accent, attente = orange, clos = gris atténué.
4. Espacements : grille de 4 px ; lignes de liste de 36 px ; rayons de 6 px ; aucune ombre décorative.
5. Structure à 1366 px : barre latérale (arbre, 260 px) · liste du niveau (380 px) · détail (reste). À 390 px : une colonne, navigation par empilement avec retour.
6. Zone utile de référence : 1366 × 700.
7. États : vide (une phrase + l'action possible), chargement (squelette discret), erreur (bandeau en haut du panneau, texte de l'erreur, action « Réessayer »).
8. Clavier : `/` recherche, `n` nouvelle tâche, `Échap` ferme, `Ctrl+Entrée` envoie.
9. Mouvement : transitions de 120 ms au plus, aucune animation d'attente autre que la pastille d'exécution.
10. Vocabulaire : celui de l'utilisateur (tâche, note, document, niveau, registre, harnais), jamais celui du code.
