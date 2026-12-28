"""Ce qui rend les tests portables : commandes factices en Python (ni bash ni coreutils), droits, dossier personnel."""
import os
import stat
import sys
from pathlib import Path

WINDOWS = os.name == "nt"
_BIN = Path(__file__).resolve().parent.parent / "bin"
GB = str(_BIN / "windows/gb.cmd" if WINDOWS else _BIN / "gb")
_POSER = "import os, sys; f = sys.argv[1]; open(f + '.part', 'wb').write({}); os.replace(f + '.part', f)"


def programme(code: str, *args: str) -> list[str]:
    return [sys.executable, "-c", code, *args]


def dire(texte: str, delai: float = 0) -> list[str]:
    """Attend, puis écrit `texte` (où `{prompt}`, `{cle}`… sont remplacés par l'application)."""
    return programme(f"import sys, time; time.sleep({delai}); sys.stdout.write(sys.argv[1])", texte)


def copier(vers) -> list[str]:
    return programme(_POSER.format("open(sys.argv[2], 'rb').read()"), str(vers), "{chemin}")


def noter_chemin(vers) -> list[str]:
    return programme(_POSER.format("sys.argv[2].encode()"), str(vers), "{chemin}")


def prive(p: Path) -> bool:
    """Lisible de son seul propriétaire ; Windows n'a pas ces droits, le profil de l'utilisateur protège le fichier."""
    return WINDOWS or stat.S_IMODE(p.stat().st_mode) == 0o600


def chez(monkeypatch, dossier: Path):
    monkeypatch.setenv("HOME", str(dossier))
    monkeypatch.setenv("USERPROFILE", str(dossier))
