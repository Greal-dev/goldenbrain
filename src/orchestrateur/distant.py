"""Pilotage distant : la conversation Claude d'une tâche confiée à l'app Claude (`/remote-control`).

Rôle : sur le message humain `/remote-control`, lancer en arrière-plan, sans fenêtre, sous un pseudo-
terminal, `claude --resume <session> --remote-control=<titre>` (même consigne, modèle et
environnement que l'interface native) ; `/remote-control stop`, le bouton Arrêter ou la fin du
processus rendent la main à GoldenBrain par `Natifs.clore` (fiche relue, file reprise).
Frontières : ne lance aucun tour ; partage le registre `Natifs.ouverts` (donc ses gardes : ni tour, ni
envoi immédiat tant que la tâche est pilotée à distance) ; aucune E/S vault hors `Vault` ; l'état vit
en mémoire (ponytail: un redémarrage du serveur oublie l'entrée — le processus meurt avec lui, le
pseudo-terminal se fermant (SIGHUP) : aucun orphelin ; persister `ouverts` si le cas se présente).
Invariants portés : INV-REMOTE-1.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import subprocess
import sys

from . import langues
from .harnais import processus
from .propositions import maintenant
from .vault import Conflit

log = logging.getLogger(__name__)
RATTACHEMENT_S = 4.0  # temps laissé au processus pour échouer avant qu'on le dise rattaché
TAMPON = 8192  # derniers octets de sortie gardés : assez pour lire une erreur de démarrage
COMMANDE = re.compile(r"^/remote-control(?:\s+(stop))?$", re.IGNORECASE)
ECHEC = re.compile(r"^\s*error:|unknown option|not logged in|please run /login"
                   r"|remote.control.{0,40}(?:not available|unavailable|disabled|failed)",
                   re.IGNORECASE | re.MULTILINE)
ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07")


def commande(texte: str) -> str | None:
    """« ouvrir », « arreter », ou None si le message n'est pas une commande de pilotage distant."""
    if not (m := COMMANDE.match((texte or "").strip())):
        return None
    return "arreter" if m.group(1) else "ouvrir"


def _argv(argv: list[str], titre: str) -> list[str]:
    """`--remote-control=<titre>` après la session : le premier message, s'il existe, reste en dernier.

    Forme `=` : le titre est une valeur, jamais une option (un titre « --version » ou « --settings=… »
    serait sinon lu par `claude` comme une option : l'argument suivant `--remote-control` est facultatif)."""
    drapeau = f"--remote-control={titre}"
    for i, a in enumerate(argv):
        if a in ("--resume", "--session-id"):
            return [*argv[:i + 2], drapeau, *argv[i + 2:]]
    return [*argv, drapeau]


class Distants:
    """INV-REMOTE-1 : une tâche pilotée à distance est occupée comme une interface native."""

    def __init__(self, moteur):
        self.m = moteur

    @property
    def natif(self):
        return self.m.natif

    async def traiter(self, ident: str, action: str) -> dict:
        etat = await (self.ouvrir(ident) if action == "ouvrir" else self.arreter(ident))
        return {"etat_execution": self.m.etat_de(ident), "distant": etat}

    async def ouvrir(self, ident: str) -> dict:
        m = self.m
        t = m.vault.tache(ident)
        nom = str(t.fm.get("harnais") or m.config.moteur.harnais_defaut)
        if nom != "claude":  # INV-REMOTE-1 : refus AVANT toute préparation (qui écrirait la session)
            raise Conflit(langues.t("serveur.distant.non_disponible", nom=nom))
        t, nom, _h, spec, session, neuve, modele, avant = self.natif.preparer(ident)
        if "argv" not in spec:
            raise Conflit(langues.t("serveur.distant.non_disponible", nom=nom))
        argv = _argv(spec["argv"], t.titre)
        env = {**processus.environnement(spec["env"]), "TERM": "xterm-256color"}
        sortie = bytearray()
        proc, fermer = await self._lancer(argv, spec["dossier"], env, sortie)
        if ident in self.natif.ouverts:  # course perdue pendant le lancement : aucun orphelin, l'entrée en place reste
            await processus.arreter_arbre(proc)
            await proc.wait()
            fermer()
            raise Conflit(langues.t("serveur.natif.deja_ouverte"))
        o = {"distant": True, "nom": t.titre, "proc": proc, "neuve": neuve, "depuis": maintenant(),
             "moteur": "/".join(x for x in (nom, modele) if x), "avant": avant, "sortie": sortie}
        self.natif.ouverts[ident] = o
        m.publier("arbre")
        if motif := await self._rattacher(proc, sortie):
            await self._echouer(ident, proc, fermer, motif)
        o["veille"] = asyncio.get_running_loop().create_task(self._veiller(ident, proc, fermer))
        return {"tache": ident, "harnais": nom, "session": session, "nom": t.titre}

    async def arreter(self, ident: str) -> dict:
        o = self.natif.ouvert(ident)
        if not o or not o.get("distant"):
            raise Conflit(langues.t("serveur.distant.pas_distant"))
        await processus.arreter_arbre(o["proc"])  # INV-REMOTE-1 : tout l'arbre, aucun orphelin
        if veille := o.get("veille"):
            await asyncio.wait({veille}, timeout=10)
        return {"tache": ident}

    async def _lancer(self, argv: list[str], dossier: str, env: dict, sortie: bytearray):
        """Processus sans fenêtre ; sa sortie (pty sous POSIX, tube sous Windows) nourrit `sortie`."""
        def garder(octets: bytes) -> None:
            sortie.extend(octets)
            del sortie[:-TAMPON]

        if sys.platform == "win32":
            proc = await asyncio.create_subprocess_exec(
                *argv, cwd=dossier, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)

            async def drainer() -> None:
                while octets := await proc.stdout.read(4096):
                    garder(octets)
            tache = asyncio.get_running_loop().create_task(drainer())
            return proc, tache.cancel
        import pty
        maitre, esclave = pty.openpty()
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv, cwd=dossier, env=env, stdin=esclave, stdout=esclave, stderr=esclave,
                **processus.SESSION_PROPRE)
        except BaseException:
            os.close(maitre)
            raise
        finally:
            os.close(esclave)
        boucle = asyncio.get_running_loop()

        def lire() -> None:
            try:
                octets = os.read(maitre, 4096)
            except OSError:  # EIO : le processus a fermé le terminal
                octets = b""
            if octets:
                garder(octets)
            else:
                boucle.remove_reader(maitre)

        def fermer() -> None:
            boucle.remove_reader(maitre)
            try:
                os.close(maitre)
            except OSError:
                pass
        boucle.add_reader(maitre, lire)
        return proc, fermer

    @staticmethod
    async def _rattacher(proc, sortie: bytearray) -> str | None:
        """Motif d'échec si le processus meurt ou affiche une erreur pendant `RATTACHEMENT_S`."""
        limite = asyncio.get_running_loop().time() + RATTACHEMENT_S
        while asyncio.get_running_loop().time() < limite:
            texte = ANSI.sub("", sortie.decode("utf-8", "replace"))
            if m := ECHEC.search(texte):
                return texte[m.start():].strip().splitlines()[0][:200]
            if proc.returncode is not None:
                return (texte.strip().splitlines() or [f"code {proc.returncode}"])[-1][:200]
            await asyncio.sleep(0.1)
        return None

    async def _echouer(self, ident: str, proc, fermer, motif: str) -> None:
        """INV-REMOTE-1 : échec de rattachement — arbre arrêté, entrée retirée, motif écrit sur la fiche."""
        await processus.arreter_arbre(proc)
        await proc.wait()
        fermer()
        self.natif.clore(ident)
        message = langues.t("serveur.distant.echec", motif=motif)
        try:
            self.m.vault.consigner(ident, "Traces", f"- {maintenant()} — {message}")
        except Exception:  # noqa: BLE001 — la trace manquée ne masque jamais l'échec
            log.exception("trace d'échec du pilotage distant : %s", ident)
        raise Conflit(message)

    async def _veiller(self, ident: str, proc, fermer) -> None:
        await proc.wait()  # annulée à l'arrêt du serveur : aucune clôture
        fermer()
        try:
            self.natif.clore(ident)  # INV-REMOTE-1 : la main revient à GoldenBrain
        except Exception:  # INV-EXEC-6 : la clôture ne meurt jamais en silence
            log.exception("clôture du pilotage distant : %s", ident)
            self.natif.ouverts.pop(ident, None)
            self.m.publier("arbre")
