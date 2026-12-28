# Windows et macOS

## Why

L'application ne tourne que sous Linux : elle ne démarre pas sous Windows (`fcntl`), et suppose ailleurs `bash`, `xdg-open`, `systemctl`, `/proc` ou des chemins à barre oblique.

## What Changes

- Tout ce qui dépend du système est réuni dans `gb/plateforme.py`. Linux y garde les appels d'origine.
- Windows d'abord, macOS ensuite : démarrage, chemins, verrous, arrêt des agents, ouverture des fichiers, notifications, redémarrage du service.
- `bin/windows/gb.cmd` (et `gb` pour Git Bash), `installation/windows.ps1` (tâche planifiée), `installation/macos.py` (launchd).
- Un fichier en CRLF le reste après une écriture, sur tout système : la spécification « à l'octet près, fins de ligne comprises » n'était pas tenue.
- Intégration continue sur Ubuntu, Windows et macOS, Python 3.11 et 3.13.

Hors périmètre : reconnaître un chemin `C:\…` sans extension dans l'interface (`gb/web/core.js`, qui demande de recompiler), l'isolement réseau de la conversion bureautique, la corbeille native.

## Impact

`gb/plateforme.py` et ses appelants dans `gb/`, `bin/windows/`, `installation/`, `tests/`, `.github/workflows/tests.yml`, `.gitattributes`, README.md, AGENTS.md.
