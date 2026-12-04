"""Transcription locale de la dictée vocale (INV-DICTEE-1).

Rôle : écrire l'audio reçu dans un fichier temporaire, lancer le programme réglé en `[dictee] commande`, rendre son texte.
Frontières : aucun shell (liste d'arguments) ; le programme est externe et non installé par GoldenBrain ; le fichier
temporaire est toujours supprimé ; ne touche ni au vault ni aux tâches.
Invariants portés : INV-DICTEE-1.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import tempfile
from pathlib import Path

from . import langues
from .vault import ErreurOrch

DELAI_S = 120
TAILLE_MAX = 10 * 1024 * 1024  # ~5 min de WAV 16 kHz mono 16 bits


class DicteeErreur(ErreurOrch):
    def __init__(self, code: int, cle: str, **params):
        super().__init__(langues.t(cle, **params))
        self.code = code


def disponible(config) -> bool:
    return bool(config.dictee.commande.strip())


def arguments(commande: str, fichier: str, langue: str) -> list[str]:
    # INV-DICTEE-1 : la substitution suit le découpage, un chemin à espaces reste un seul argument ; `~` développé faute de shell.
    return [os.path.expanduser(a).replace("{fichier}", fichier).replace("{langue}", langue) for a in shlex.split(commande)]


def transcrire(config, audio: bytes, langue: str) -> str:
    if not disponible(config):
        raise DicteeErreur(501, "serveur.dictee.non_reglee")
    if len(audio) > TAILLE_MAX:
        raise DicteeErreur(413, "serveur.dictee.trop_gros", mo=TAILLE_MAX // (1024 * 1024))
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        f.write(audio)
    try:
        r = subprocess.run(arguments(config.dictee.commande, f.name, langue), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=DELAI_S, check=False, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise DicteeErreur(504, "serveur.dictee.delai", s=DELAI_S) from None
    except (OSError, ValueError):
        raise DicteeErreur(502, "serveur.dictee.introuvable") from None
    finally:
        Path(f.name).unlink(missing_ok=True)
    if r.returncode != 0:
        raise DicteeErreur(502, "serveur.dictee.echec", sortie=r.returncode)
    return r.stdout.strip()
