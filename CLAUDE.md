# Orchestrateur — contrat de session

Surface de pilotage de tâches confiées à des agents IA, adossée à un vault Markdown.
L'orchestrateur pilote ; il n'exécute rien : chaque tâche est une conversation d'un harnais natif.

## À lire d'abord
0. `docs/GUIDE.md` (ou `python orch.py guide`) — ce que voit et fait l'utilisateur, écran par écran ; section « Pour un agent IA ».
1. `docs/ARCHITECTURE.md` — carte des modules, invariants `INV-*`, contrats (API, harnais, fiche).
2. `config.exemple.toml` — tout ce qui dépend du vault ou du poste.
3. Consignes vitales ci-dessous (porte, poste, crochet, `$TMPDIR`) ; le détail par thème vit dans le vault, hors dépôt (`Projets/C6-GoldenBrain/CLAUDE.md`), à consulter avant une intégration.

## Consignes vitales d'un agent lancé
- **Porte complète ≈ 37 min** : jamais au premier plan (un Bash meurt à 10 min). Détachée, par `systemd-run --user` : un script réserve le poste, l'entretient, lance `scripts/porte.py`, le libère, puis `orch dire "$ORCH_TACHE" "[suite] …"`. Finir le tour rend le poste d'office : conclure dès la porte lancée.
- **Contrôles d'abord** : `python -c "import sys; sys.path[:0]=['scripts','src']; import check; print(check.controles())"` en secondes, avant toute porte, dans un arbre propre.
- **Poste** : `timeout 590 … orch poste reserver --attente 9 "<motif>"` ; une porte détachée le réserve à nouveau (`--attente 0`) toutes les 60 s ; sans porte vivante, la réservation tombe après 20 min. `liberer` seulement le sien (409 = poste pris par une autre tâche).
- **Interpréteur** : celui que donne `python.local` (non suivi, à la racine du dépôt principal). `python3` système n'a ni `yaml`, ni `fastapi`, ni Playwright ; dans un arbre de travail, lire le `python.local` du dépôt principal.
- **Attendre un processus** : jamais `pgrep -f` ni `pkill -f` sur un motif présent dans sa propre consigne (il se reconnaît, code 144). Retenir le PID (`pgrep -fa`), puis `while kill -0 <pid>` ou une ligne sentinelle dans un journal.
- **Commandes** : pas de `sleep N; cmd` (refusé). Pas de `cd` enchaîné dans un appel (il annule tout l'appel) : chemins absolus, `git -C`. Pas de heredoc multi-lignes : script écrit par `Write` dans `$TMPDIR`, lancé en une ligne. Sorties bornées (`| head -30`).
- **Crochet `block-destructive`** : bloque `rm`, `git rm`, `--force` et les chemins ou identifiants à tirets qui contiennent `-…r`/`-…f` (ex. `-fastapi-vert`). Retirer un fichier suivi : `trash <fichier>` puis `git add -A <dossier>`. Vider un journal : `: > "$F"`. Pousser seul, sans `--force` dans le même appel. Un `Co-Authored-By` peut être bloqué à tort (faux positif connu).
- **`$TMPDIR`** : sous le dépôt (`tmp/<id>`). Toujours citer les chemins. Arbre propre par tâche : `git worktree add --no-track --detach "$W" origin/mvp`. Ne jamais travailler dans l'arbre d'une tâche mère. `git branch --show-current` avant chaque commit.
- **Branches** : partir de `origin/mvp`, jamais de `origin/gb/integration`. Ne jamais commiter sur `main` ni `mvp`. Une porte vise un SHA : rejouer celui que la fiche déclare, et le consigner.
- **Contrôle de fin** : `controle_dossier:` dans la fiche désigne l'arbre propre. Sans lui, les fichiers non suivis (`config.toml.bak`) font échouer le contrôle. Avant de relancer, lire `journal/<date>/<id>-controle-*.log` (`grep CONTRÔLE`).
- **Fiche finale** : le bloc `<fiche>…</fiche>` en clair, jamais dans un bloc de code (il est ignoré). `en_cours` seulement avec une attente nommée (unité détachée, `orch dire`) ; sinon le tour est relancé « conclus ».
- **Tests et fichiers suivis** : noms neutres (« Locataire », « Tâche A »). Un nom personnel ou un chemin de poste fait échouer INV-PUB-1.
- **Lectures** : par plages (`sed -n`, `offset`), jamais de fichier entier relu trois fois. Les grosses sorties vont dans un fichier, lues par `head` ou `cut -c`.
- **Structure** : tâches et liens se proposent par `orch proposer`, jamais en déplaçant des fichiers. Ne pas modifier le statut d'une tâche en cours dans GoldenBrain.
- **Carte** : tout fichier nouveau et tout `INV-*` cité ont leur ligne dans `docs/CODE_MAP.md` ; un module dépasse 500 lignes → échec de la porte.

## Chemins d'exploration
- Vue « Récent » (INV-RECENT-1 à 3) : `src/goldenbrain/recent.py` (sélection, tri, geste humain), `src/goldenbrain/config_recents.py` (`[recents] jours`), `src/goldenbrain/pilotage.py` (conteneurs de pilotage), tests `tests/test_recent.py`.
- Hooks Claude Code (démarrage, inbox, skills) : source `etat/synchro-config/claude/hooks/` (dépôt imbriqué, ignoré par `.gitignore`, branches `gb/…`). `~/.claude/hooks` est un lien symbolique vers ce dossier : éditer la source modifie le hook vivant, sans étape de copie. Archiver l'ancienne version depuis `git show HEAD:claude/hooks/<nom>` avant d'éditer ; un `cp` depuis `~/.claude/hooks` archive déjà la nouvelle.
- Surface de démarrage (`task-surface.sh`) : projet détecté par le registre `Vault/_meta/projets-externes.md` (cwd → projet). Une ligne par poste (chemin Windows et chemin Linux) : sans la ligne Linux, aucun projet n'est détecté.
- Contrôle d'une tâche dont la branche est dans `etat/synchro-config` : la porte de l'orchestrateur est `scripts/check.py` à la racine de ce dépôt ; un contrôle lancé sur `etat/synchro-config/scripts/check.py` échoue (code 2, observé 10-11/12).
- Agent ops et commande `/ops` du bot Telegram (INV-OPS-1 à 3) : `src/goldenbrain/ops_health.py` (relevé de santé, calculé par le code, une mesure illisible manque seule), `src/goldenbrain/telegram_ops.py` (reconnaissance de `/ops`, marque `/ops` des réponses, `install`), `src/goldenbrain/cli_hygiene.py` (`orch ops`, `orch ops install`), tests `tests/test_ops_health.py` et `tests/test_telegram_ops.py`. `orch ops install` (mise en service) est un geste de l'utilisateur : ne pas le jouer. Une diffusion d'information (routine) n'arme jamais l'attente de réponse d'une discussion.
- Chemin d'un `orch dire` : `cli.py` (sous-commande `dire`, appel `POST /taches/{id}/messages`) → `api.py` (`/api/taches/{ident}/messages`) → `envoi_immediat.py` (`recevoir`). Autres appelants de `soumettre` : `demandes.py`, `propagation.py`. Le client a un délai de 30 s ; au-delà il affiche « orchestrateur injoignable » alors que le message peut être enregistré (hypothèse, non vérifiée). Dédoublonnage INV-DIRE-1 : intégré (branche `gb/dedoublon-dire`, be4c6cf6).

## Commandes canoniques
- Python 3.12 avec FastAPI, uvicorn, PyYAML, et pour les tests pytest et httpx (`pip install .[test]` ; TestClient l'exige — sans lui la collecte échoue) ; ne rien installer d'autre. Les lanceurs (`.cmd`, `.sh`) lisent son chemin dans `python.local` (non suivi), sinon `python` du PATH.
- Gate unique : `python scripts/check.py` (tests + contrôles) — doit être vert avant tout commit.
- Contrôles en secondes, à lancer avant toute porte complète (≈ 37 min) : `python -c "import sys; sys.path[:0]=['scripts','src']; import check; print(check.controles())"` (liste vide = verts). Ils refusent les identifiants français nouveaux (INV-IDENT-1), les fichiers absents de `docs/CODE_MAP.md`, les chemins personnels ; lancés à la racine du poste, ils voient aussi les fichiers non suivis (`config.toml.bak`) : les lancer dans un arbre propre.
- Intégration : `python scripts/porte.py` lance la porte complète (check.py + check_ui.py) et, si elle est verte sur un arbre propre, écrit le reçu signé que la CI locale relit (INV-PORTE-1) ; `porte.py verifier` le contrôle.
- Interface : `python scripts/check_ui.py` (Playwright, vrai serveur, vault temporaire, harnais factice ; hors porte rapide) — voir `tests/ui/README.md`.
- Lancer : `lancer.cmd` (Windows) ou `./lancer.sh` (Linux) (le Python embarqué ignore `PYTHONPATH` : le script ajoute `src` lui-même), puis http://127.0.0.1:8300. `config.toml` se copie de `config.exemple.toml`.
- Commande des agents : `python orch.py …` (jamais par un `.cmd` : espaces du chemin et guillemets). Dans un shell, citer chaque morceau du chemin (`"$PY" "$SCRIPT" …`) : une variable `O="$PY $SCRIPT"` puis `$O …` casse sur les espaces (observé 12/12).

## Règles
- Surface publique en anglais (clés de `config.toml`, README, guide de contribution ; anciens noms lus, INV-CONFIG-1 ; commandes et lanceurs au renommage du paquet). Identifiants du code en anglais (INV-IDENT-1 : la porte refuse tout identifiant français nouveau (variables, paramètres, fonctions) ; nommer en anglais dès le premier jet, les clés JSON et chaînes n'étant pas contrôlées ; la dette recensée dans `scripts/identifiants_francais.txt` se renomme par lots avec `scripts/renommeur.py`, jamais à la main) ; documents de conception en français jusqu'au palier 4b ; libellés et messages via les dictionnaires `web/langues/{fr,en,de,es}.json`, source `fr` (INV-LANGUE-1) : `t()` côté interface, `langues.t()` côté serveur ; une clé ajoutée l'est dans les quatre langues (`python scripts/dictionnaires.py ajouter <lot.json>`) ; vocabulaire grand public et stabilité des clés : `docs/VOCABULAIRE.md`.
- Aucune dépendance nouvelle ; interface sans étape de build (HTML, CSS, JS natifs).
- Le vault est la seule base de données. Les tests n'écrivent jamais dans le vrai vault : vault temporaire (`tmp_path`).
- Les tests ne lancent jamais un vrai harnais : adaptateur factice.
- Portabilité Windows : toute lecture/écriture texte (`read_text`, `write_text`, `open`, `subprocess` en `text=True`) porte `encoding="utf-8"` ; la porte le contrôle.
- Module ≤ 500 lignes, en-tête de module (rôle, frontières, invariants portés), commentaire = pourquoi + `INV-*`.
- Un invariant cité dans le code doit exister dans `docs/ARCHITECTURE.md`.
- Guide tenu à jour (INV-GUIDE-1) : une évolution visible (écran, bouton, réglage, commande, installation) n'est « faite » que si `docs/GUIDE.md` (section et date « Mis à jour le ») change dans le même commit, et ses traductions `docs/GUIDE.{en,de,es}.md` avec lui (contenu, date, puis empreinte du français dans `docs/GUIDE.traductions.json` : la porte refuse une traduction qui ne suit pas la dernière version du français ; elle donne l'empreinte attendue ; sans attendre : `PYTHONPATH=src $PY -c "from goldenbrain import guide; print(guide.empreinte(guide.lire(guide.FICHIER)))"`) ; un écran nouveau s'inscrit au registre `guide.SECTIONS`, que la porte vérifie.
- Nouveautés (INV-NOUV-1) : une évolution visible porte dans son message d'enregistrement une ligne `Nouveauté: <ce qui change pour l'utilisateur, en langage courant>` ; `CHANGELOG.md` est produit par la CI (`scripts/nouveautes.py`), jamais écrit à la main.

## Publication
- INV-PUB-1 : aucun fichier suivi ne contient de donnée personnelle (nom, adresse, chemin de poste, projets réels, identifiants de session, jetons). `scripts/check.py` le contrôle ; motifs personnels dans `.sensible` (non suivi, gabarit `.sensible.exemple`). Le réglage personnel vit dans `config.toml` et `python.local`, jamais dans le dépôt.

## Zones dangereuses
- `fiches.py` : INV-VAULT-1 (ne jamais reformater le frontmatter de l'utilisateur). Le bloc géré est le dernier `debut` seul sur sa ligne suivi de son `fin` ; un marqueur cité dans la prose n'est jamais une borne.
- `harnais/claude.py` : processus Windows — prompt par stdin, arrêt de l'arbre de processus (`taskkill /T /F`).
