#!/usr/bin/env python3
"""Installe GoldenBrain Zéro pour la session macOS en cours (launchd) : le service démarre à son ouverture.

  python3 installation/macos.py [--desinstaller]

Le service garde le Python qui lance ce script (3.11 ou plus récent) et le PATH de ce terminal : relancez-le
après avoir installé un assistant dans un nouveau dossier.
"""
import os
import plistlib
import subprocess
import sys
from pathlib import Path

NOM = "goldenbrain-zero"        # le même que SERVICE dans gb/plateforme.py
DEPOT = Path(__file__).resolve().parent.parent


def fiche(python: str, chemins: str, journal: Path) -> bytes:
    return plistlib.dumps({
        "Label": NOM,
        "ProgramArguments": [python, str(DEPOT / "bin/gb"), "servir"],
        "EnvironmentVariables": {"PATH": chemins},      # launchd n'en donne qu'un minimal : aucun assistant n'y serait trouvé
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "StandardOutPath": str(journal),
        "StandardErrorPath": str(journal),
    })


def main() -> int:
    if sys.platform != "darwin":
        sys.exit("Ce script installe le service sous macOS. Linux : systemd/ ; Windows : installation/windows.ps1.")
    if sys.version_info < (3, 11):
        sys.exit("Python 3.11 ou plus récent est requis : lancez ce script avec lui.")
    session, p = f"gui/{os.getuid()}", Path.home() / "Library/LaunchAgents" / f"{NOM}.plist"
    subprocess.run(["launchctl", "bootout", f"{session}/{NOM}"], capture_output=True)      # absent la première fois
    if "--desinstaller" in sys.argv[1:]:
        p.unlink(missing_ok=True)
        print("Service retiré. Votre configuration et vos notes sont intactes.")
        return 0
    configuration = Path(os.environ.get("GB_CONFIG") or Path.home() / ".config" / NOM / "config.toml")
    if not configuration.exists():
        sys.exit(f"Commencez par : {DEPOT / 'bin/gb'} init <dossier de notes>")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(fiche(sys.executable, os.environ.get("PATH", ""), Path.home() / f"Library/Logs/{NOM}.log"))
    r = subprocess.run(["launchctl", "bootstrap", session, str(p)])
    if r.returncode:
        return r.returncode
    print("Service installé et démarré : http://127.0.0.1:8400 (ou le port de votre configuration)\n"
          f"Commande gb : ajoutez {DEPOT / 'bin'} au PATH de votre terminal.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
