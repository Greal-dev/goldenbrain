"""Verrou d'exemplaire unique : `prendre(nom)` rend le fichier verrouillé, ou None si un autre vit.

Rôle : empêcher deux `check_ui.py` simultanés (≈ 1,4 Go en pic). Frontières : fichier dans un
dossier fixe du poste (jamais sous `TMPDIR`, propre à chaque tâche : sinon chaque tâche prenait son
propre verrou et les `check_ui` s'empilaient, 11/12) ; `fcntl.flock` sous POSIX, `msvcrt.locking`
sous Windows. Le verrou tombe
avec le processus (même tué) : aucun fichier périmé à nettoyer.
Attente : `prendre(nom, attente=s)` réessaie jusqu'à l'échéance. Un demandeur prioritaire (la CI
locale) tient pendant son attente la marque `<nom>-prioritaire` ; les autres lui cèdent le tour, sans
quoi les portes des agents, enchaînées, ne laissaient jamais passer la CI (02/12).
"""

import os
import sys
import time
from pathlib import Path


def dossier_verrous() -> Path:
    # INV-VERROU-1 : dossier fixe du poste, indépendant de TMPDIR (propre à chaque tâche).
    if (d := os.environ.get("GOLDENBRAIN_VERROUS")):
        return Path(d)
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "GoldenBrain" / "verrous"
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"
    return Path(base) / "goldenbrain" / "verrous"


def _verrouiller(nom: str):
    dossier = dossier_verrous()
    dossier.mkdir(parents=True, exist_ok=True)
    fichier = open(dossier / f"goldenbrain-{nom}.verrou", "a+", encoding="utf-8")
    try:
        if sys.platform == "win32":
            import msvcrt
            msvcrt.locking(fichier.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fichier, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fichier.close()
        return None
    return fichier


def _tenu(nom: str) -> bool:
    if (f := _verrouiller(nom)) is None:
        return True
    f.close()
    return False


def prendre(nom: str, attente: float = 0, prioritaire: bool = False, pas: float = 2):
    """Verrou `nom`, ou None si un autre exemplaire le tient encore après `attente` secondes."""
    echeance, marque = time.monotonic() + attente, None
    try:
        while True:
            if prioritaire and marque is None:
                marque = _verrouiller(f"{nom}-prioritaire")
            if prioritaire or not _tenu(f"{nom}-prioritaire"):
                if (fichier := _verrouiller(nom)) is not None:
                    return fichier
            if time.monotonic() >= echeance:
                return None
            time.sleep(pas)
    finally:
        if marque is not None:
            marque.close()
