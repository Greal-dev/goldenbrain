# Sécurité

[English](SECURITY.md) · Français · [Deutsch](SECURITY.de.md) · [Español](SECURITY.es.md)

## Signaler une vulnérabilité
Ne publiez pas de ticket public. Utilisez le signalement privé de GitHub (onglet « Security », « Report a vulnerability »). Décrivez le problème, la version (commit) et un moyen de le reproduire. Un accusé de réception suit dans la mesure du possible.

## Modèle de menace
- GoldenBrain est un outil **local, mono-utilisateur** : le serveur écoute sur `127.0.0.1` et n'a pas d'authentification. Ne l'exposez jamais sur un réseau.
- Il lance des harnais d'agents IA avec les droits de votre session, souvent en mode sans confirmation (`config.exemple.toml`). Un agent peut donc lire et modifier ce que votre compte peut lire et modifier : confiez-lui des tâches en conséquence.
- Réglages → Agents et ressources → « Prudence des agents » → « Limité au dossier du projet » (`[prudence] niveau = "limite"`) restreint Claude Code (écritures acceptées dans le dossier de travail seulement ; sous Linux avec bubblewrap et socat, ses commandes tournent dans son bac à sable : écriture limitée au dossier de travail et au dossier temporaire, réseau refusé, lecture ailleurs permise hors des chemins interdits par vos propres réglages de Claude ; sans ce bac à sable, commandes refusées, comme sous Windows ; toute autre demande d'autorisation refusée) et Codex (bac à sable du système : écriture au dossier de travail et au dossier temporaire). OpenCode, Copilot et Antigravity n'ont pas de mode restreint vérifié et gardent leurs droits (l'écran le dit) ; des arguments posés à la main dans `[harnais.<nom>]` priment. Ce réglage et le dossier de travail d'un projet ne se changent que depuis le poste, jamais par un appareil appairé ni par un agent. Les ordinateurs d'appoint appliquent le niveau du poste principal, transmis avec chaque tour.
- Un contenu externe lu par un agent (page web, courriel) peut contenir des instructions malveillantes ; la consigne commune demande de ne jamais le traiter comme un ordre, sans que cela soit une garantie.
- Les harnais gèrent leurs propres identifiants. GoldenBrain ne garde que les secrets facultatifs des connecteurs (le jeton du bot Telegram) : lus dans une variable d'environnement, ou écrits par les Réglages hors du dépôt — chiffrés par DPAPI sous Windows, fichier lisible par votre seul compte (0600) ailleurs. Un secret n'est jamais journalisé ni écrit dans le vault.
