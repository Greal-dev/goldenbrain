# GoldenBrain Zéro

Orchestration multi-harnais sur un second cerveau : lancer et piloter des tâches, organiser tâches, notes et documents. Python ≥ 3.11, bibliothèque standard seule. L'application se sert telle quelle ; seule la nouvelle interface de bureau se compile, chez le développeur.

## Règles du dépôt

- **Aucune dépendance à l'exécution**, ni Python ni téléchargement par la page. Une dépendance se justifie par une mesure, pas par une commodité.
- **Exception décidée le 25/12/2026** : la nouvelle interface de bureau (`interface/`, React, TypeScript) dépend de paquets à la compilation. Son résultat est versionné dans `gb/web/nouvelle*` : aucun Node pour installer ou servir. Le téléphone et l'ancienne interface restent sans compilation.
- **Le cerveau est la seule source.** Pas de base de données. Tout ce qui est éphémère (conversations, brouillons, journal) vit dans le dossier d'état, hors du cerveau.
- **Un cœur, deux façades.** La logique est dans `gb/` hors `api.py` et `cli.py`. Tout geste de l'interface existe en commande `gb`.
- **Écriture chirurgicale.** Une écriture dans le cerveau ne touche que ce que le geste demande (`frontmatter.definir`, `ajouter_registre`, `remplacer_brief`).
- **Tout chemin reçu passe par `Cerveau.resoudre`.**
- **Linux, Windows, macOS.** Tout ce qui dépend du système passe par `gb/plateforme.py` : sous-processus (`run`, `lancer`, `arreter`), `relatif` et `normaliser` au lieu de `os.path`, `remplacer` et `renommer` au lieu de `os.replace`. Les identifiants s'écrivent avec « / ». Dans les tests, les commandes factices viennent de `tests/outils.py`, sans `bash` ni coreutils.
- Les invariants sont dans `openspec/specs/`, chacun prouvé par un test de `tests/`. Méthode : OpenSpec (`openspec/changes/<change>/`), archivé et commité en fin de change.

## Carte

| Fichier | Rôle |
|---|---|
| `gb/config.py` | configuration TOML, défauts (`DEFAUTS` = référence des clés), détection `gb init`, état JSON |
| `gb/plateforme.py` | tout ce qui dépend du système (chemins, verrous, processus, ouverture, notification, service) |
| `gb/frontmatter.py` | frontmatter et registre |
| `gb/cerveau.py` | confinement, balayage, tâches, notes, documents, recherche |
| `gb/rangement.py` | créer un projet, déplacer une note ou un document, faire suivre les liens |
| `gb/harnais.py` | définitions des harnais (`INTEGRES`), profils, normalisation des sorties |
| `gb/executions.py` | lancement, flux, bascule de profil, bilan de fichiers, tri, ménage |
| `gb/liens.py` | chemins cités dans un texte : résolution, confinement, ouverture |
| `gb/routines.py` | expressions de routine, ordonnanceur |
| `gb/telegram.py` | pont Telegram : messages écrits, vocaux transcrits par une commande externe |
| `gb/transcription.py` | commande de transcription, dictées du téléphone |
| `gb/distant.py` | accès distant : appareils associés, table des gestes (une route absente y est refusée à distance) |
| `gb/poste.py` | dossiers du poste cités par les tâches : lecture seule, secrets masqués |
| `gb/notifications.py` | notifications sans contenu (Web Push signé par `openssl`) |
| `gb/bureau.py` | notification à l'écran du poste, jusqu'au clic (`notify-send`, `xdotool` facultatif) |
| `gb/qr.py` | code QR de l'association |
| `gb/api.py` | serveur HTTP, porte locale et porte distante ; contrat dans `openspec/specs/` et la conception archivée |
| `gb/cli.py` | commande `gb` (`gb aide`) |
| `gb/web/` | téléphone et ancienne interface de bureau (modules ES) ; `nouvelle*` : fichiers compilés, ne jamais les modifier à la main |
| `interface/src/` | sources des interfaces Volets et Atelier (`socle.ts` et fiches communs, une charte par interface sous `[data-coque=…]` dans `style.css`) ; elle importe `core.js`, `links.js`, `appareils.js` et la classe `Conversation` de `gb/web/`, partagés avec le téléphone |

## Commandes

- Tests : `python3 -m pytest -q`
- Interface de bureau, après toute modification de `interface/src/` ou d'un module partagé : `npm --prefix interface ci` (une fois), puis `npm --prefix interface run construire`, puis commit des fichiers `gb/web/nouvelle*`
- Serveur : `bin/gb servir` (service utilisateur `goldenbrain-zero.service`, port 8400)
- Essai sans toucher au cerveau réel ni à l'écran (`[bureau] actif = false` dans la configuration d'essai, sinon ses notifications s'affichent sur le poste) : `GB_CONFIG=<config d'essai> GB_ETAT=<dossier d'essai> bin/gb …`
- Configuration : `~/.config/goldenbrain-zero/config.toml` ; état : `~/.local/state/goldenbrain-zero/`

## Ajouter un harnais

Une entrée dans `INTEGRES` (`gb/harnais.py`) ou une table `[harnais.<nom>]` dans la configuration : `commande`, `reprise` (ou `commande_reprise`), `autonomie`, `modele`, `format`. Si son format de sortie n'est ni `claude`, `agy`, `codex`, `opencode`, ni lisible par `generique`, ajouter une méthode `_<format>` à `Normaliseur`, avec un cas dans `test_normalisation_des_formats`. Vérifier par un essai réel avant de passer `verifie` à vrai.

## Transcription des vocaux Telegram

Le dépôt n'embarque aucun moteur : `[telegram] transcrire = ["<commande>", "{fichier}"]` rend le texte sur sa sortie standard. Sur ce poste : `~/.local/share/transcription/` (`transcrire.py` et son environnement `venv`, faster-whisper, hors du dépôt). Le modèle, lu dans `~/.cache/huggingface`, se change par la variable `TRANSCRIRE_MODELE` ; il doit y être déjà téléchargé, le script n'accède pas au réseau. Essai : `venv/bin/python transcrire.py <fichier audio>`.

## Accès depuis un téléphone

Fermé par défaut. Écrire à un agent équivaut à exécuter des commandes sur le poste : un téléphone associé a les pouvoirs de l'utilisateur. Modèle de sécurité : `openspec/changes/**/application-mobile/securite.md`.

1. Configuration : `[distant] actif = true`, `nom = "<nom complet du poste dans le réseau privé>"`, `compte = "<compte du réseau privé>"`, puis `gb redemarrer`. La porte écoute sur `127.0.0.1:8401`, jamais ailleurs.
2. Publication sur le réseau privé : `tailscale serve --bg --https=443 http://127.0.0.1:8401`. **Jamais `tailscale funnel`**, qui publie sur Internet.
3. Association : Appareils, « Ajouter un téléphone », ou `gb appareil ajouter "<nom>"`.
4. Contrôle : `ss -ltn` ne montre 8400 et 8401 que sur `127.0.0.1` ; `tailscale serve status` ne mentionne pas `funnel` ; une requête sans jeton répond 401.

Fermer : `gb appareil revoquer --tous`, puis `tailscale serve --https=443 off`, puis `actif = false`. Une route nouvelle est refusée à distance tant qu'elle n'est pas inscrite dans `gb/distant.py` (`LIBRES`, `CONFIRMES`). Ne jamais publier le port 8400, qui n'a aucune authentification, ni un autre service sous le même nom : il recevrait le jeton du téléphone.

## Mise en service

- Copie servie : `~/.local/share/goldenbrain-zero` (worktree détaché, distinct de la copie de travail). Mettre à jour : `git -C ~/.local/share/goldenbrain-zero checkout --detach main` puis `gb redemarrer`.
- **Ne jamais redémarrer le service par `systemctl restart` pendant qu'une exécution tourne** : elle serait coupée (faute commise le 22/12/2026 : trois exécutions perdues). `gb redemarrer` attend que plus rien ne tourne. Les fichiers de `gb/web/` sont lus à chaque requête : une évolution d'interface seule ne demande aucun redémarrage.
- Une exécution coupée par un arrêt est relevée au démarrage suivant (`gb interrompues`, `gb reprendre <n>`).
- Service : `systemd/goldenbrain-zero.service`, copié dans `~/.config/systemd/user/`. Windows : `installation/windows.ps1` ; macOS : `installation/macos.py`.
- Commande : `~/.local/bin/gb` est un lien vers `bin/gb` de la copie servie.
- Documents protégés par mot de passe : déchiffrés par `gb/dechiffrer.py` avec l'environnement `~/.local/share/dechiffrement/venv` (`python3 -m venv …` puis `pip install msoffcrypto-tool`).
