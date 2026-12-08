"""Transcription locale de la dictée vocale (INV-DICTEE-1).

Rôle : écrire l'audio reçu dans un fichier temporaire, lancer le programme réglé en `[dictee] commande`, rendre son texte ;
dire l'état de la voie locale et éprouver une commande sur une seconde de silence (section « Dictée » des Réglages).
Frontières : aucun shell (liste d'arguments) ; le programme est externe et non installé par GoldenBrain ; le fichier
temporaire est toujours supprimé ; ne touche ni au vault ni aux tâches ; n'écrit pas `config.toml` (route `api_dictee`).
Invariants portés : INV-DICTEE-1.
"""

from __future__ import annotations

import io
import os
import shlex
import shutil
import subprocess
import tempfile
import time
import wave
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
    return executer(config.dictee.commande, audio, langue)


def executer(commande: str, audio: bytes, langue: str) -> str:
    if len(audio) > TAILLE_MAX:
        raise DicteeErreur(413, "serveur.dictee.trop_gros", mo=TAILLE_MAX // (1024 * 1024))
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        f.write(audio)
    try:
        r = subprocess.run(arguments(commande, f.name, langue), capture_output=True, text=True,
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


def programme(commande: str) -> bool:
    """Le premier mot de la commande désigne-t-il un programme trouvable (PATH ou chemin) ?"""
    try:
        mots = shlex.split(commande)
    except ValueError:
        return False
    return bool(mots) and shutil.which(os.path.expanduser(mots[0])) is not None


def etat(config) -> dict:
    c = config.dictee.commande
    return {"commande": c, "locale": disponible(config), "programme": disponible(config) and programme(c)}


def ecrivable(commande: str) -> None:
    # INV-DICTEE-1 : la commande s'écrit telle quelle entre guillemets dans config.toml ; guillemet double, barre oblique
    # inverse ou caractère de contrôle y casseraient la ligne (chemins Windows : « / » ; espaces : guillemets simples).
    if any(c in '"\\' or ord(c) < 32 for c in commande):
        raise DicteeErreur(400, "serveur.dictee.caracteres")


def echantillon() -> bytes:
    """Une seconde de silence, WAV PCM 16 kHz mono 16 bits : de quoi éprouver la commande sans micro."""
    tampon = io.BytesIO()
    with wave.Wave_write(tampon) as w:  # binaire en mémoire (et non `open()` texte)
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\0\0" * 16000)
    return tampon.getvalue()


def tester(commande: str, langue: str) -> dict:
    if not commande.strip():
        raise DicteeErreur(501, "serveur.dictee.non_reglee")
    debut = time.monotonic()
    texte = executer(commande, echantillon(), langue)
    return {"texte": texte, "duree": round(time.monotonic() - debut, 1)}
