# GoldenBrain

[English](README.md) · Français · [Deutsch](README.de.md) · [Español](README.es.md)

GoldenBrain est une application qui tourne sur votre ordinateur : vous confiez des tâches à des assistants IA et les suivez toutes depuis un seul écran. Chaque tâche est une note Markdown de votre vault (un simple dossier de notes, Obsidian ou non) et son exécution est une conversation ordinaire d'un assistant IA que vous utilisez déjà dans le terminal — Claude Code, Codex, OpenCode, GitHub Copilot CLI ou Antigravity — que vous pouvez reprendre à tout moment. GoldenBrain place, met en file, surveille et relie ces conversations ; l'agent rend une fiche courte dans la note, et vous validez.

![Arbre des tâches en cascade, avec statut, activité en direct et moteur](docs/captures/arbre-fr.png)

![Une tâche : conversation avec l'agent et notes personnelles côte à côte](docs/captures/tache-fr.png)

![En cours : ce que fait chaque agent, ses sous-agents et son avancement](docs/captures/travaux-fr.png)

![Second cerveau : notes et tâches liées en graphe](docs/captures/graphe-fr.png)

[▶ Vidéo de démonstration (environ 40 s)](docs/captures/demo-fr.webm)

Les clés de configuration sont en anglais (les anciennes clés françaises sont toujours lues, et `config.toml` est migré au premier démarrage) ; les identifiants du code et les documents de conception restent en français. Ce README, le guide de contribution et la politique de sécurité existent en quatre langues. Les captures et la vidéo proviennent d'un vault de démonstration fictif (`python scripts/captures.py`).

## Installation rapide

**En un clic — sans terminal ni Python à installer**

- **Windows** : téléchargez `GoldenBrain-installation.exe` depuis les [versions](https://github.com/Greal-dev/goldenbrain/releases), double-cliquez ; GoldenBrain s'ouvre à la fin, puis depuis le menu Démarrer.
- **Debian, Ubuntu** : téléchargez `goldenbrain_<version>_amd64.deb`, double-cliquez (ou `sudo apt install ./goldenbrain_*.deb`) ; GoldenBrain est dans le menu des applications.
- **macOS et autres Linux** : une commande à copier-coller dans un terminal (Git requis) :
  `curl -fsSL https://github.com/Greal-dev/goldenbrain/raw/main/installation/installer.sh | bash`
  Sur Mac, sans terminal : `GoldenBrain-macos-arm64.zip` (Intel : `x86_64`), à glisser dans Applications ; première ouverture par clic droit → Ouvrir (application non signée).

Python et ses composants sont embarqués ; chaque lancement ouvre GoldenBrain dans le navigateur, et la mise à jour d'un clic reste active. Il vous faut ensuite un vault (un dossier vide suffit) et un assistant IA connecté (tableau ci-dessous). Détails : [guide, « En un clic »](docs/GUIDE.md#en-un-clic).

**Depuis le code (développeurs)**

Prérequis : Git, Python 3.12 ou plus récent, un vault Markdown (par défaut `~/Documents/Vault` ; un dossier vide suffit), et au moins un harnais d'agent installé **et connecté** (tableau ci-dessous).

**Linux et macOS**

```bash
git clone https://github.com/Greal-dev/goldenbrain.git goldenbrain && cd goldenbrain
python3 -m venv .venv
.venv/bin/pip install ".[test]"
echo "$PWD/.venv/bin/python" > python.local
./lancer.sh
```

**Windows (PowerShell)**

```powershell
git clone https://github.com/Greal-dev/goldenbrain.git goldenbrain; cd goldenbrain
py -3.12 -m venv .venv
.venv\Scripts\pip install ".[test]"
Set-Content python.local "$PWD\.venv\Scripts\python.exe" -Encoding ascii
.\lancer.cmd
```

Ouvrez ensuite http://127.0.0.1:8300 (gardez cette adresse : `localhost` répond aussi, mais le navigateur garde des données distinctes par adresse ; `lancer.cmd` l'ouvre pour vous). Le premier lancement crée `config.toml`, qui ne contient que vos écarts ; tout le reste vient de `config.exemple.toml`. Autre vault : dans `config.toml`, `[vault]` puis `root = "~/chemin/du/vault"`. Autre port : `[server]` puis `port = 8301`. Le premier lancement ouvre « Configurer votre second cerveau » : choisissez le dossier du vault dans l'interface (un vault Obsidian existant est repris en place), sans éditer de fichier.

| Assistant IA | Installation (l'application peut la faire) | Connexion |
|---|---|---|
| Claude Code | `curl -fsSL https://claude.ai/install.sh \| bash` (macOS, Linux) · `irm https://claude.ai/install.ps1 \| iex` (Windows) | `claude`, puis `/login` |
| Codex | `npm install -g @openai/codex` | `codex login` |
| GitHub Copilot CLI | `npm install -g @github/copilot` | `copilot login` |
| OpenCode | `npm install -g opencode-ai` | voir sa documentation |
| Antigravity (`agy`) | voir sa documentation | depuis l'application |

Le guide complet — premiers pas, chaque écran, dépannage, démarrage à l'ouverture de session avec systemd — est [`docs/GUIDE.md`](docs/GUIDE.md), aussi dans l'application (bouton « ? ») et par `python orch.py guide`.

## Fonctions clés

- **Tâches confiées aux assistants IA** : « Nouvelle tâche », un titre ; elle part seule, sauf si vous cochez « Garder pour moi (sans IA) ». Assistant et modèle se choisissent par tâche ; file, priorités, prérequis et plafond d'agents simultanés (fixe, ou selon la mémoire libre).
- **Volets Conversation et Notes** : la tâche montre la conversation en direct de l'agent à côté de vos notes datées, que l'agent lit mais n'écrit jamais. « Interface native du harnais » rouvre la même conversation dans un terminal.
- **Moi / IA** : un interrupteur dans l'en-tête de la tâche dit qui la mène. « Moi » : aucun agent n'y travaille ; « IA » : « Confier la suite » la rend à l'agent, avec vos notes pour contexte.
- **Second cerveau et graphe** : parcourir, chercher et modifier tout le vault ; rétroliens, mentions non liées, graphe local et global des notes, tâches et projets. Un agent jardinier propose déplacements et liens ; rien ne change sans votre clic.
- **Décisions** : un écran pour tout ce qui vous attend — tâches à valider, questions des agents, propositions de structure.
- **Telegram** : envoyez un texte, une photo ou une note vocale à votre bot ; il devient une tâche rangée au bon endroit, et le bot peut vous poser des questions.
- **Téléphone et autres PC** : par un réseau privé Tailscale seulement, un téléphone appairé par QR code atteint l'interface ; d'autres PC peuvent exécuter des agents pour le poste principal.
- **Routines** : une consigne exécutée par un agent selon un horaire (« chaque jour 08:00 », cron), avec historique, pause et rattrapage.
- **Mise à jour automatique** : mise à jour en un clic qui suit `main` de [github.com/Greal-dev/goldenbrain](https://github.com/Greal-dev/goldenbrain) (avance rapide seulement, jamais de fusion), automatique au choix, avec retour arrière en cas d'échec.

## Ce qui est éprouvé, ce qui l'est moins

**Stable** : servi au quotidien sur Windows ou Linux (Debian) et couvert par des tests automatiques. **Expérimental** : livré et testé, mais pas encore éprouvé en usage réel, ou dépendant d'un service tiers ; il peut changer ou échouer.

| Fonction | En une phrase | État | Note |
|---|---|---|---|
| Tâches confiées à un assistant IA | Vous décrivez un travail, un assistant IA le mène et vous en rend compte. | Stable | Claude Code, Codex, OpenCode, Antigravity ; Windows et Linux |
| Copilot CLI | Le même travail confié à GitHub Copilot. | Expérimental | Jamais essayé avec un abonnement réel |
| Second cerveau, notes et graphe | Parcourir, chercher et relier vos notes, avec un graphe des liens. | Stable | Un vault Obsidian existant est repris en place |
| Décisions | Un écran unique pour ce qui attend votre accord. | Stable | |
| Routines | Une consigne exécutée par un assistant selon un horaire. | Stable | |
| Telegram | Une photo, un texte ou une note vocale envoyé à votre bot devient une tâche. | Stable | Il faut créer votre propre bot Telegram |
| Messagerie (Gmail, Microsoft 365) | Lire et ranger votre courrier depuis l'application. | Expérimental | Dépend d'un compte tiers ; peu éprouvé |
| Téléphone et ordinateurs d'appoint | Atteindre l'interface depuis un téléphone, ou faire travailler un autre PC. | Expérimental | Réseau privé Tailscale seulement |
| Mise à jour en un clic | Mettre à jour sans toucher au code, avec retour arrière en cas d'échec. | Stable | La mise à jour automatique est désactivée par défaut |
| Installation en un clic | Un installateur qui embarque Python et ses composants. | Stable | Windows (.exe) et Debian/Ubuntu (.deb) |
| Installation sur macOS | Le même installateur, pour macOS. | Expérimental | Construit mais jamais essayé ; zip non signé |
| Interface en quatre langues | Français, anglais, allemand, espagnol. | Stable | Réglages et documents de conception en français |

## Piloter GoldenBrain depuis un agent

Tout assistant IA en ligne de commande (Claude Code, Codex, OpenCode…) peut piloter GoldenBrain par `python orch.py` ou par l'API REST locale. Lisez [`AGENTS.md`](AGENTS.md) et la section « Pour un agent IA » du guide : commandes, routes, règles et exemples de bout en bout.

## Limites connues

- Par défaut, les agents travaillent **sans demander de confirmation** (`--dangerously-skip-permissions` pour Claude Code et Antigravity, `--dangerously-bypass-approvals-and-sandbox` pour Codex, `--auto` pour OpenCode, `--allow-all-tools --no-ask-user` Copilot), depuis votre dossier personnel sauf si la tâche en désigne un autre : un agent peut lire, modifier ou supprimer vos fichiers. Essayez d'abord avec une consigne anodine et lisez [SECURITY.md](SECURITY.md) avant de confier un vrai travail ; les arguments sont dans `config.exemple.toml`.
- Un seul utilisateur, un seul poste : le serveur écoute sur `127.0.0.1` sans authentification. Ne l'exposez jamais à Internet ; l'accès à distance passe par Tailscale seulement.
- Interface en français, anglais, allemand et espagnol ; les clés de configuration sont en anglais ; les identifiants du code et les documents de conception restent en français pour l'instant.
- Windows et Linux (Debian) servent au quotidien ; macOS devrait fonctionner mais n'a pas été essayé.
- Un assistant IA doit être connecté par vous, avec votre abonnement ou votre clé : GoldenBrain peut proposer de l'installer, jamais se connecter ni payer à votre place. Node.js est requis pour ceux qui passent par `npm`. L'adaptateur Copilot CLI n'a pas encore été essayé sur un abonnement réel.
- Les tests d'interface (Playwright) ne font pas partie de `python scripts/check.py` ; ils se lancent en local avec `python scripts/check_ui.py`.
- GoldenBrain garde vos données sur la machine. Il ne contacte que GitHub (vérifier les mises à jour et, une fois, proposer une étoile), et Telegram ou Microsoft 365 si vous les activez ; les assistants que vous lancez parlent à leurs propres fournisseurs.

## Pour les développeurs

`CLAUDE.md` (contrat de session), `docs/ARCHITECTURE.md` (modules, invariants `INV-*`), `docs/CODE_MAP.md`, [`CONTRIBUTING.fr.md`](CONTRIBUTING.fr.md). Porte : `python scripts/check.py` ; interface : `python scripts/check_ui.py`.

## Licence

GoldenBrain est un logiciel libre, sous [licence Apache 2.0](LICENSE) ; voir aussi [NOTICE](NOTICE). Les contributions sont bienvenues : voir [CONTRIBUTING.fr.md](CONTRIBUTING.fr.md) et la [feuille de route](ROADMAP.fr.md).
