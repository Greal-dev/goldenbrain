"""Veille du poste : empêche la mise en veille AUTOMATIQUE tant qu'au moins un agent travaille, jamais la veille voulue.

Rôle : un abonné du moteur (démarré et arrêté par la vigie) compte les tours en cours à chaque `tour_debut`/`tour_fin`
(et, par sécurité, toutes les `RESYNC_S` secondes : la file d'événements peut déborder). Au premier tour il prend le
verrou d'inactivité ; au dernier il le relâche. Le verrou est un seul fils : `systemd-inhibit --what=idle` (logind ;
jamais `sleep`, qui refuserait aussi la veille manuelle du menu) qui lance `python3` système, lequel demande en plus
l'inhibition D-Bus de xfce4-power-manager (`org.freedesktop.PowerManagement.Inhibit`, seule à retenir la veille
d'inactivité de XFCE) puis bloque sur son entrée standard. Le serveur tient l'autre bout du tuyau : le fermer
(relâchement) ou mourir (arrêt brutal) libère tout, sans verrou orphelin.
Frontières : Linux seulement, au mieux ; sans `systemd-inhibit` ou sans python système, la garde est inactive et
muette (un message au journal). Aucune dépendance nouvelle (le module `dbus` du python système est facultatif).
Le lanceur de processus est injectable : les tests ne prennent jamais un vrai verrou.
Invariants portés : INV-VEILLE-1.
"""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import subprocess
import sys

log = logging.getLogger(__name__)
LINUX = sys.platform.startswith("linux")
RESYNC_S = 30.0  # recompte même sans événement : un événement perdu (file pleine) ne laisse pas un verrou faux
ARRET_S = 2.0
RAISON = "Agents au travail : pas de mise en veille automatique"
# Fils du verrou : xfce4-power-manager n'écoute pas logind ; sans module `dbus`, le verrou logind seul reste posé.
PROGRAMME = (
    "import sys\n"
    "try:\n"
    "    import dbus\n"
    "    o = dbus.SessionBus().get_object('org.freedesktop.PowerManagement', '/org/freedesktop/PowerManagement/Inhibit')\n"
    "    o.Inhibit('GoldenBrain', 'Agents au travail', dbus_interface='org.freedesktop.PowerManagement.Inhibit')\n"
    "except Exception:\n"
    "    pass\n"
    "sys.stdin.read()\n"
)


def _lancer(argv: list[str]) -> subprocess.Popen:
    return subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def commande() -> list[str] | None:
    """Ligne de commande du verrou, ou None si le poste ne permet pas de la poser."""
    if not LINUX:
        return None
    inhibit, python = shutil.which("systemd-inhibit"), "/usr/bin/python3"
    if not inhibit or not os.access(python, os.X_OK):
        return None
    return [inhibit, "--what=idle", "--who=GoldenBrain", f"--why={RAISON}", "--mode=block", python, "-I", "-c", PROGRAMME]


class Veille:
    def __init__(self, moteur, lanceur=None, argv: list[str] | None = None) -> None:
        self.m = moteur
        self.lanceur = lanceur or _lancer
        self.argv = argv if argv is not None else commande()
        self.fils = None  # le fils qui tient le verrou ; None : verrou relâché
        self._tache: asyncio.Task | None = None
        self._q: asyncio.Queue | None = None

    @property
    def tenu(self) -> bool:
        return self.fils is not None and self.fils.poll() is None

    def demarrer(self) -> None:
        if not self.argv:
            log.info("veille : verrou d'inactivité indisponible sur ce poste (Linux avec systemd-inhibit requis)")
            return
        q = self._q = self.m.abonner()
        self._tache = asyncio.get_running_loop().create_task(self._ecouter(q))
        self.ajuster()

    def fermer(self) -> None:
        if self._tache:
            self._tache.cancel()
        if self._q is not None:
            self.m.desabonner(self._q)
            self._q = None
        self.relacher()

    async def _ecouter(self, q: asyncio.Queue) -> None:
        while True:
            try:
                e = await asyncio.wait_for(q.get(), RESYNC_S)
            except TimeoutError:
                e = None
            type_ = e.get("type") if e else None
            if e is None or type_ in ("tour_debut", "tour_fin"):
                try:
                    # `tour_debut` est publié avant l'inscription du tour : il suffit à prendre le verrou.
                    self.ajuster(debut=type_ == "tour_debut")
                except Exception:  # INV-EXEC-6 : l'écoute ne meurt pas en silence
                    log.exception("veille : ajustement du verrou")

    def ajuster(self, debut: bool = False) -> None:
        """INV-VEILLE-1 : verrou tenu si et seulement si au moins un tour est en cours."""
        if (debut or self.m.tours) and not getattr(self.m, "ferme", False):
            if not self.tenu:
                self.prendre()
        else:
            self.relacher()

    def prendre(self) -> None:
        self.relacher()  # un fils mort est remplacé, jamais empilé
        try:
            self.fils = self.lanceur(self.argv)
        except OSError as e:
            self.fils = None
            log.warning("veille : verrou d'inactivité non posé (%s)", e)

    def relacher(self) -> None:
        fils, self.fils = self.fils, None
        if fils is None:
            return
        try:
            if fils.stdin:
                fils.stdin.close()  # fin de fichier : le fils rend l'inhibition D-Bus et logind
            fils.wait(timeout=ARRET_S)
        except Exception:
            try:
                fils.kill()
            except Exception:
                pass
