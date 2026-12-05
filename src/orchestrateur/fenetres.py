"""Garde des fenêtres d'agents : toute fenêtre ouverte par un processus lancé par GoldenBrain va sur le bureau virtuel
réservé aux traitements automatisés (`[fenetres] bureau`, défaut 4), jamais sur celui de l'utilisateur.

Rôle : (1) un fil léger, démarré et arrêté par la vigie, liste toutes les `PAS_S` secondes les fenêtres gérées (X11,
`xprop -root _NET_CLIENT_LIST`), remonte l'ascendance du processus de chacune (`/proc`) et, si un ancêtre ou le
processus lui-même porte `ORCH_TACHE`, la déplace sur le bureau cible (`xdotool set_desktop_for_window`) ;
(2) `env_tour` expose aux tours d'agent le bureau cible (`ORCH_BUREAU`, appelé par `harnais.processus.environnement`) ;
(3) `etat` et la route `GET /api/fenetres` disent l'état de la garde (encart des Réglages).
Frontières : ne ferme, ne redimensionne ni ne crée aucune fenêtre ; ne touche jamais une fenêtre sans `ORCH_TACHE`
dans son ascendance ; les appels X (`X`) et la racine `/proc` (celle de l'hygiène) sont injectables : les tests
n'appellent jamais le vrai affichage. Pas de planificateur de tâches : un fil d'attente à intervalle fixe.
Invariants portés : INV-FENETRES-1, INV-FENETRES-2, INV-FENETRES-3.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from . import hygiene
from . import hygiene_systeme as sysh

log = logging.getLogger(__name__)
LINUX = sys.platform.startswith("linux")
PAS_S = 2.0  # INV-FENETRES-1 : une fenêtre d'agent ne reste pas plus de quelques secondes sur le bureau de l'utilisateur
OUTILS = ("xdotool", "xprop")
ASCENDANCE_MAX = 64  # borne de la remontée : une boucle de parenté (pid réutilisé) ne fige pas le fil
TITRE_MAX = 80
BUREAU = 0  # bureau cible (1-based) posé au démarrage de la garde ; 0 : `ORCH_BUREAU` non injecté


def _x(argv: list[str]) -> str | None:
    """Commande X (`xdotool`, `xprop`) : sa sortie, ou None si elle échoue (fenêtre fermée entre-temps)."""
    try:
        r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=2)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


X = _x  # frontière : les tests la détournent toujours (conftest), jamais le vrai affichage


def env_tour(env: dict[str, str]) -> dict[str, str]:
    """INV-FENETRES-2 : un tour d'agent connaît le bureau où ouvrir une fenêtre nécessaire."""
    return {"ORCH_BUREAU": str(BUREAU)} if env.get("ORCH_TACHE") and BUREAU else {}


class Fenetres:
    def __init__(self, moteur, x=None, proc: Path | None = None, quel=shutil.which, environ=None,
                 linux: bool = LINUX):
        self.m, self._xi, self.quel, self.linux = moteur, x, quel, linux
        self.proc = Path(proc) if proc else hygiene._systeme()[1]  # INV-HYGIENE-3 : même racine /proc que l'hygiène
        self.environ = os.environ if environ is None else environ
        self.deplacees = 0
        self.derniere: dict | None = None
        self._connues: dict[int, tuple[int, str]] = {}  # fenêtre -> (pid, tâche) : le pid d'une fenêtre ne change pas
        self._arret = threading.Event()
        self._fil: threading.Thread | None = None

    @property
    def cfg(self):
        return self.m.config.fenetres

    def x(self, argv: list[str]) -> str | None:
        return (self._xi or X)(argv)

    def raison(self) -> str:
        """Pourquoi la garde est inactive (« » : active) ; code traduit par l'interface (`fenetres.raison_<code>`)."""
        if not self.cfg.bureau:
            return "desactivee"
        if not self.linux:
            return "hors_linux"
        if not self.environ.get("DISPLAY"):
            return "sans_affichage"
        if not all(self.quel(o) for o in OUTILS):
            return "outils_absents"
        return ""

    # --- cycle ---------------------------------------------------------------------------------
    def demarrer(self) -> None:
        global BUREAU
        BUREAU = self.cfg.bureau
        if r := self.raison():
            # INV-FENETRES-3 : inactive sans erreur, dit une seule fois au journal et dans les Réglages.
            (log.info if r == "desactivee" else log.warning)("fenêtres : garde inactive (%s)", r)
            return
        self._arret.clear()
        self._fil = threading.Thread(target=self._boucle, name="garde-fenetres", daemon=True)
        self._fil.start()

    def fermer(self) -> None:
        global BUREAU
        if BUREAU == self.cfg.bureau:
            BUREAU = 0
        self._arret.set()
        if self._fil is not None:
            self._fil.join(timeout=3)
            self._fil = None

    def _boucle(self) -> None:
        while not self._arret.wait(PAS_S):
            try:
                self.passe()
            except Exception:  # INV-EXEC-6 : la garde ne meurt pas en silence
                log.exception("garde des fenêtres")

    # --- une passe -----------------------------------------------------------------------------
    def tache_de(self, pid: int) -> str:
        """`ORCH_TACHE` du processus ou de son plus proche ancêtre qui le porte ; « » sinon. Jamais le serveur
        lui-même, ni la tâche qui l'a lancé (serveur d'essai démarré par un agent), comme INV-HYGIENE-4."""
        soi, tache_soi = os.getpid(), os.environ.get("ORCH_TACHE", "")
        p, vus = pid, set()
        while p > 1 and p != soi and p not in vus and len(vus) < ASCENDANCE_MAX:
            vus.add(p)
            if tache := sysh.tache_de(self.proc, p):
                return "" if tache == tache_soi else tache
            p = sysh.parent(self.proc, p)
        return ""

    def _origine(self, w: int) -> tuple[int, str] | None:
        try:
            pid = int((self.x(["xdotool", "getwindowpid", str(w)]) or "").strip())
        except ValueError:
            return None  # pas encore de _NET_WM_PID : revue à la passe suivante
        return pid, self.tache_de(pid)

    def passe(self) -> int:
        """INV-FENETRES-1 : fenêtres d'agents hors du bureau cible déplacées ; leur nombre."""
        if self.raison():
            return 0
        cible = self.cfg.bureau - 1  # xdotool numérote les bureaux à partir de 0
        liste = self.x(["xprop", "-root", "_NET_CLIENT_LIST"])
        if liste is None:
            return 0
        fenetres = [int(h, 16) for h in re.findall(r"0x[0-9a-fA-F]+", liste.partition("#")[2])]
        self._connues = {w: o for w, o in self._connues.items() if w in fenetres}
        n = 0
        for w in fenetres:
            if w not in self._connues:
                if (o := self._origine(w)) is None:
                    continue
                self._connues[w] = o
            pid, tache = self._connues[w]
            if not tache:
                continue  # INV-FENETRES-1 : fenêtre de l'utilisateur, jamais touchée
            try:
                actuel = int((self.x(["xdotool", "get_desktop_for_window", str(w)]) or "").strip())
            except ValueError:
                continue
            if actuel == cible or self.x(["xdotool", "set_desktop_for_window", str(w), str(cible)]) is None:
                continue
            titre = " ".join((self.x(["xdotool", "getwindowname", str(w)]) or "").split())
            titre = titre[:TITRE_MAX] + ("…" if len(titre) > TITRE_MAX else "")
            self.deplacees, n = self.deplacees + 1, n + 1
            self.derniere = {"titre": titre, "tache": tache, "titre_tache": self._titre(tache), "pid": pid,
                             "date": dt.datetime.now().isoformat(timespec="seconds")}
            log.info("fenêtres : fenêtre 0x%x « %s » (pid %s, tâche %s) déplacée du bureau %s au bureau %s",
                     w, titre, pid, tache, actuel + 1, cible + 1)
        return n

    def _titre(self, ident: str) -> str:
        try:
            return self.m.vault.tache(ident).titre
        except Exception:  # tâche disparue du vault
            return ident

    # --- vue -----------------------------------------------------------------------------------
    def etat(self) -> dict:
        """`GET /api/fenetres` : `{bureau, active, raison, deplacees, derniere}` (INV-FENETRES-3)."""
        raison = self.raison()
        return {"bureau": self.cfg.bureau, "active": not raison, "raison": raison,
                "deplacees": self.deplacees, "derniere": self.derniere}

    def routes(self):
        """Routeur `/api/fenetres` (branché par `api` sur la vigie, qui porte cette instance) ; lecture seule."""
        from fastapi import APIRouter  # import tardif : la couche HTTP n'est chargée que par le serveur
        r = APIRouter(prefix="/api/fenetres")

        @r.get("")
        def lire():
            return self.etat()

        return r
