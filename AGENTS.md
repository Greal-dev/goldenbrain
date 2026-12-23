# GoldenBrain Zéro

Orchestration multi-harnais sur un second cerveau : lancer et piloter des tâches, organiser tâches, notes et documents. Python ≥ 3.11, bibliothèque standard seule ; interface sans compilation.

## Règles du dépôt

- **Aucune dépendance**, ni Python ni JavaScript. Une dépendance se justifie par une mesure, pas par une commodité.
- **Le cerveau est la seule source.** Pas de base de données. Tout ce qui est éphémère (conversations, brouillons, journal) vit dans le dossier d'état, hors du cerveau.
- **Un cœur, deux façades.** La logique est dans `gb/` hors `api.py` et `cli.py`. Tout geste de l'interface existe en commande `gb`.
- **Écriture chirurgicale.** Une écriture dans le cerveau ne touche que ce que le geste demande (`frontmatter.definir`, `ajouter_registre`, `remplacer_brief`).
- **Tout chemin reçu passe par `Cerveau.resoudre`.**
- Les invariants sont dans `openspec/specs/`, chacun prouvé par un test de `tests/`. Méthode : OpenSpec (`openspec/changes/<change>/`), archivé et commité en fin de change.

## Carte

| Fichier | Rôle |
|---|---|
| `gb/config.py` | configuration TOML, défauts (`DEFAUTS` = référence des clés), détection `gb init`, état JSON |
| `gb/frontmatter.py` | frontmatter et registre |
| `gb/cerveau.py` | confinement, balayage, tâches, notes, documents, recherche |
| `gb/harnais.py` | définitions des harnais (`INTEGRES`), profils, normalisation des sorties |
| `gb/executions.py` | lancement, flux, bascule de profil, bilan de fichiers, tri, ménage |
| `gb/routines.py` | expressions de routine, ordonnanceur |
| `gb/telegram.py` | pont Telegram : messages écrits, vocaux transcrits par une commande externe |
| `gb/api.py` | serveur HTTP ; contrat dans `openspec/specs/` et la conception archivée |
| `gb/cli.py` | commande `gb` (`gb aide`) |
| `gb/web/` | interface (modules ES, aucun outil de build) |

## Commandes

- Tests : `python3 -m pytest -q`
- Serveur : `bin/gb servir` (service utilisateur `goldenbrain-zero.service`, port 8400)
- Essai sans toucher au cerveau réel : `GB_CONFIG=<config d'essai> GB_ETAT=<dossier d'essai> bin/gb …`
- Configuration : `~/.config/goldenbrain-zero/config.toml` ; état : `~/.local/state/goldenbrain-zero/`

## Ajouter un harnais

Une entrée dans `INTEGRES` (`gb/harnais.py`) ou une table `[harnais.<nom>]` dans la configuration : `commande`, `reprise` (ou `commande_reprise`), `autonomie`, `modele`, `format`. Si son format de sortie n'est ni `claude`, `agy`, `codex`, `opencode`, ni lisible par `generique`, ajouter une méthode `_<format>` à `Normaliseur`, avec un cas dans `test_normalisation_des_formats`. Vérifier par un essai réel avant de passer `verifie` à vrai.

## Transcription des vocaux Telegram

Le dépôt n'embarque aucun moteur : `[telegram] transcrire = ["<commande>", "{fichier}"]` rend le texte sur sa sortie standard. Sur ce poste : `~/.local/share/transcription/` (`transcrire.py` et son environnement `venv`, faster-whisper, hors du dépôt). Le modèle, lu dans `~/.cache/huggingface`, se change par la variable `TRANSCRIRE_MODELE` ; il doit y être déjà téléchargé, le script n'accède pas au réseau. Essai : `venv/bin/python transcrire.py <fichier audio>`.

## Mise en service

- Copie servie : `~/.local/share/goldenbrain-zero` (worktree détaché, distinct de la copie de travail). Mettre à jour : `git -C ~/.local/share/goldenbrain-zero checkout --detach main` puis `gb redemarrer`.
- **Ne jamais redémarrer le service par `systemctl restart` pendant qu'une exécution tourne** : elle serait coupée (faute commise le 22/12/2026 : trois exécutions perdues). `gb redemarrer` attend que plus rien ne tourne. Les fichiers de `gb/web/` sont lus à chaque requête : une évolution d'interface seule ne demande aucun redémarrage.
- Une exécution coupée par un arrêt est relevée au démarrage suivant (`gb interrompues`, `gb reprendre <n>`).
- Service : `systemd/goldenbrain-zero.service`, copié dans `~/.config/systemd/user/`.
- Commande : `~/.local/bin/gb` est un lien vers `bin/gb` de la copie servie.
