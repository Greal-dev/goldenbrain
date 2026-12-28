"""Transcription d'un enregistrement par la commande externe configurée ; l'audio ne quitte pas le poste."""
from __future__ import annotations

import os
import secrets
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from . import plateforme
from .cerveau import Erreur, Introuvable

GARDE_S = 600           # le texte reste relisible : la réponse peut se perdre en route


def transcrire(cfg: dict, fichier: Path, journal) -> str:
    """`cfg` : section [telegram] (`transcrire`, `transcrire_max_minutes`)."""
    commande = cfg.get("transcrire")
    if not commande:
        raise Erreur("aucun moteur de transcription n'est configuré.")
    minutes = cfg.get("transcrire_max_minutes", 30)
    try:
        r = plateforme.run([os.path.expanduser(a).replace("{fichier}", str(fichier)) for a in commande],
                           capture_output=True, text=True, timeout=minutes * 60)
    except subprocess.TimeoutExpired:
        raise Erreur(f"la transcription a dépassé {minutes} minutes.")
    except OSError:
        raise Erreur("le moteur de transcription est introuvable sur le poste.")
    if r.returncode:
        detail = (r.stderr.strip().splitlines() or ["sans message"])[-1][:300]
        journal(f"transcription : code {r.returncode}, {detail}")
        raise Erreur("le moteur de transcription a échoué (détail au journal).")
    if not r.stdout.strip():
        raise Erreur("aucune parole reconnue.")
    return r.stdout.strip()


class Dictees:
    """Dictées en cours : transcrites une par une, gardées dix minutes en mémoire, jamais envoyées à un agent."""

    def __init__(self, cfg: dict, dossier: Path, journal):
        self.cfg, self.dossier, self.journal = cfg, dossier, journal
        self._travaux: dict[str, dict] = {}
        self._verrou = threading.Lock()
        self._une = threading.Lock()

    def disponible(self) -> bool:
        return bool(self.cfg.get("transcrire"))

    def en_cours(self) -> int:
        with self._verrou:
            return sum(1 for t in self._travaux.values() if t["etat"] == "en-cours")

    def lancer(self, audio: bytes) -> dict:
        if not self.disponible():
            raise Erreur("aucun moteur de transcription n'est configuré.")
        if not audio:
            raise Erreur("enregistrement vide")
        if self.en_cours() >= 3:
            raise Erreur("trois dictées attendent déjà : patientez")
        ident = secrets.token_urlsafe(12)
        with self._verrou:
            for k in [k for k, t in self._travaux.items() if t["etat"] != "en-cours"
                      and time.monotonic() - t["fin"] > GARDE_S]:
                del self._travaux[k]
            self._travaux[ident] = {"etat": "en-cours", "texte": "", "erreur": "", "fin": 0.0}
        threading.Thread(target=self._travail, args=(ident, audio), daemon=True, name="dictee").start()
        return {"id": ident}

    def _travail(self, ident: str, audio: bytes):
        fin = {"etat": "echec", "erreur": "erreur interne"}
        try:
            with self._une, tempfile.TemporaryDirectory(prefix="dictee-", dir=self.dossier) as d:
                f = Path(d) / "audio"
                f.write_bytes(audio)
                fin = {"etat": "fait", "texte": transcrire(self.cfg, f, self.journal)}
        except Erreur as e:
            fin = {"etat": "echec", "erreur": str(e)}
        except Exception as e:
            self.journal(f"dictée : {type(e).__name__}")
        with self._verrou:
            self._travaux[ident].update(fin, fin=time.monotonic())

    def lire(self, ident: str) -> dict:
        with self._verrou:
            t = self._travaux.get(ident)
            if not t or (t["etat"] != "en-cours" and time.monotonic() - t["fin"] > GARDE_S):
                self._travaux.pop(ident, None)
                raise Introuvable("dictée inconnue ou trop ancienne")
            return {k: t[k] for k in ("etat", "texte", "erreur")}
