"""Notifications à l'écran du poste : une tâche qui attend l'utilisateur s'affiche jusqu'à ce qu'il clique.

Elles ne doivent pas gêner : une seule à la fois par défaut, aucune tant que l'application est au premier
plan, et un silence de `repos_minutes` après tout clic.

Passe par `notify-send` (service de notification du bureau) : urgence critique, sans expiration. Le clic
ramène la page déjà ouverte sur la tâche, ou l'ouvre dans le navigateur. Windows et macOS ont leur propre
notification, qui ne rend pas compte du clic : elle vaut pour vue dès qu'elle est affichée.
"""
from __future__ import annotations

import html
import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import quote

from . import plateforme

TITRE_PAGE = "GoldenBrain Zéro"         # fin du titre de la page (gb/web/app.js)
REPOS_S = 1
VEILLE_S = 60                           # un statut changé hors de l'application se remarque aussi
PAGE_S = 4
ESSAI_S = 30                            # service de notification absent (session pas encore ouverte)


def en_attente(app) -> set[str]:
    voulu = app.cfg["taches"]["roles"]["attente_utilisateur"]
    return {i for i, t in app.cerveau.scanner()["taches"].items() if t["statut"] == voulu}


def en_clair(texte: str, longueur: int = 220) -> str:
    """Première lecture d'une zone Markdown : sans mise en forme, sur quelques lignes."""
    t = re.sub(r"<!--.*?-->", " ", texte, flags=re.S)
    t = re.sub(r"!?\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", t)
    t = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"\*\*|`|^\s*(?:#+|[-*+]|>)\s+", "", t, flags=re.M)
    t = " ".join(t.split())
    return t if len(t) <= longueur else t[:longueur].rsplit(" ", 1)[0] + "…"


def environnement() -> dict:
    """Un service démarré avant la session graphique n'en connaît pas l'écran : systemd le sait."""
    env = dict(os.environ)
    if not env.get("DISPLAY") and not env.get("WAYLAND_DISPLAY"):
        try:
            r = subprocess.run(["systemctl", "--user", "show-environment"], capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            return env
        for ligne in r.stdout.splitlines():
            cle, _, valeur = ligne.partition("=")
            if cle in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS"):
                env[cle] = valeur
    return env


class Bureau(threading.Thread):
    def __init__(self, app):
        super().__init__(daemon=True, name="bureau")
        self.app = app
        self.fichier = Path(app.executions.dossier) / "bureau.json"
        self.verrou = threading.RLock()
        self.connues: set[str] | None = None    # tâches en attente déjà signalées ou à l'écran
        self.file: list[str] = []               # à montrer, dans l'ordre d'arrivée
        self.ouvertes: dict[str, int] = {}      # à l'écran : tâche -> numéro de notification
        self.reprises: dict[str, int] = {}      # à l'écran lors de l'arrêt : remplacées, pas doublées
        self.silence = 0.0                      # heure avant laquelle rien ne s'affiche
        self._lire()

    # --- État : ce qui n'a pas été cliqué survit à un redémarrage -----------------

    def _lire(self):
        try:
            d = json.loads(plateforme.lire(self.fichier))
            self.connues, self.file = set(d["connues"]), list(d["file"])
            self.reprises = {k: int(v) for k, v in d["ouvertes"].items()}
            self.file = [i for i in self.reprises if i not in self.file] + self.file
            self.silence = float(d.get("silence", 0))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass

    def _ecrire(self):
        donnees = {"connues": sorted(self.connues or ()), "file": self.file,
                   "ouvertes": {**self.reprises, **self.ouvertes}, "silence": self.silence}
        try:
            plateforme.ecrire_atomique(self.fichier, json.dumps(donnees, ensure_ascii=False))
        except OSError as e:                    # disque plein : le clic de l'utilisateur doit aboutir quand même
            self.app.executions.journal(f"notifications à l'écran : état non enregistré, {e}")

    # --- Veille ------------------------------------------------------------------

    def passer(self):
        """Relève les tâches qui se sont mises à attendre, montre ce qui peut l'être."""
        with self.verrou:
            avant = (self.connues, list(self.file), dict(self.reprises))
            attente = en_attente(self.app)
            if self.connues is None:            # premier démarrage : l'arriéré ne s'affiche pas
                self.connues = attente
            parties = {os.path.basename(i): i for i in self.connues - attente}
            for ident in sorted(attente - self.connues):
                ancien = parties.get(os.path.basename(ident))
                if ancien:                      # rangée dans un autre projet : pas une nouvelle demande
                    self.file = [ident if i == ancien else i for i in self.file]
                    if ancien in self.reprises:
                        self.reprises[ident] = self.reprises.pop(ancien)
                elif ident not in self.file and ident not in self.ouvertes:
                    self.file.append(ident)
            self.connues = attente
            self.file = [i for i in self.file if i in attente]
            self.reprises = {i: n for i, n in self.reprises.items() if i in attente}
            for ident in list(self.file):
                if len(self.ouvertes) >= self.app.cfg["bureau"]["simultanees"]:
                    break
                if time.time() < self.silence:
                    break
                if self.app.executions.est_active("t:" + ident):
                    continue                    # l'agent finit d'abord sa réponse
                if self.sous_les_yeux(ident):
                    self.file.remove(ident)
                    self.reprises.pop(ident, None)
                    continue
                if self.devant():
                    break                       # l'application est à l'écran : ses listes suffisent
                self.file.remove(ident)
                self.ouvertes[ident] = self.reprises.pop(ident, 0)
                threading.Thread(target=self._montrer, args=(ident, self.ouvertes[ident]), daemon=True).start()
            if avant != (self.connues, self.file, self.reprises) or self.ouvertes:
                self._ecrire()

    def run(self):
        outil = plateforme.outil_de_notification()
        if not shutil.which(outil):
            self.app.executions.journal(f"notifications à l'écran indisponibles : {outil} est absent")
            return
        q = self.app.executions.abonner("*")
        while True:
            try:
                self.passer()
            except Exception as e:              # le fil doit survivre
                self.app.executions.journal(f"bureau : {type(e).__name__} {e}")
            try:
                q.get(timeout=VEILLE_S)
                time.sleep(REPOS_S)
                while True:
                    q.get_nowait()
            except queue.Empty:
                pass

    def _xdotool(self, *args) -> str:
        try:
            r = subprocess.run(["xdotool", *args], capture_output=True, text=True, timeout=5, env=environnement())
            return r.stdout.strip() if r.returncode == 0 else ""
        except (OSError, subprocess.TimeoutExpired):
            return ""

    def sous_les_yeux(self, ident: str) -> bool:
        """La conversation de la tâche est affichée dans la fenêtre au premier plan."""
        return bool(self.app.executions._abonnes.get("t:" + ident)) and self.devant()

    def devant(self) -> bool:
        """L'application est la fenêtre au premier plan."""
        return TITRE_PAGE in (plateforme.titre_au_premier_plan() if plateforme.WINDOWS else
                              self._xdotool("getactivewindow", "getwindowname"))

    # --- Affichage ---------------------------------------------------------------

    def message(self, ident: str) -> tuple[str, str]:
        t = self.app.cerveau.scanner()["taches"][ident]
        lieu = t["niveau"].split("/")[-1] or self.app.cfg["cerveau"]["nom"]
        etat = en_clair(self.app.cerveau.etat_de(ident), 80)
        with self.verrou:
            autres = len([i for i in self.file if i != ident])
        suite = f" · {autres} autre{'s' if autres > 1 else ''} en attente" if autres else ""
        return t["titre"], f"{html.escape(lieu)} · attend votre réponse{suite}" + (f"\n{html.escape(etat)}" if etat else "")

    def _montrer(self, ident: str, remplace: int):
        if plateforme.WINDOWS or plateforme.MACOS:
            return self._montrer_natif(ident)
        action, montree = "", False
        try:
            titre, corps = self.message(ident)
            commande = ["notify-send", "--app-name=GoldenBrain", "--urgency=critical", "--expire-time=0",
                        "--icon=dialog-question", "--print-id", "--wait", "--action=default=Ouvrir",
                        f"--action=pause=Dans {self.app.cfg['bureau']['repos_minutes']} min", "--action=fermer=Ignorer"]
            if remplace:
                commande.append(f"--replace-id={remplace}")
            if shutil.which("stdbuf"):          # le numéro arrive à l'affichage, pas à la fermeture
                commande = ["stdbuf", "-oL", *commande]
            p = subprocess.Popen([*commande, "--", titre, corps.replace("\\", "\\\\")], stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, text=True, env=environnement())
            for ligne in p.stdout:
                ligne = ligne.strip()
                if ligne.isdigit() and not montree:
                    montree = True
                    with self.verrou:
                        self.ouvertes[ident] = int(ligne)
                        self._ecrire()
                elif ligne:
                    action = ligne
            montree = p.wait() == 0 and montree
        except (OSError, KeyError) as e:
            self.app.executions.journal(f"notification à l'écran : {type(e).__name__}")
        if not montree:
            time.sleep(ESSAI_S)                 # sa place reste prise : pas d'essais en rafale
        with self.verrou:
            self.ouvertes.pop(ident, None)
            if montree:                         # tout clic : on laisse l'utilisateur tranquille un moment
                self.silence = time.time() + 60 * self.app.cfg["bureau"]["repos_minutes"]
            if (not montree or action == "pause") and ident not in self.file:
                self.file.insert(0, ident)      # « Dans 15 min » : elle reviendra si elle attend encore
            self._ecrire()
        # XFCE annonce le clic sur le corps comme une simple fermeture : tout clic ouvre, sauf les deux boutons
        if montree and action not in ("fermer", "pause"):
            self.ouvrir(ident)
        self.app.executions._diffuser("*", {"t": "bureau"})     # la suivante prend la place

    def _montrer_natif(self, ident: str):
        try:
            titre, corps = self.message(ident)
            montree = plateforme.notifier(titre, html.unescape(corps), self.adresse(ident))
        except KeyError:                        # rangée ailleurs entre-temps : la veille la retrouvera
            montree = True
        with self.verrou:
            self.ouvertes.pop(ident, None)
            if montree:
                self.silence = time.time() + 60 * self.app.cfg["bureau"]["repos_minutes"]
            self._ecrire()
        if not montree:                         # refusée par le système : insister lancerait un programme par minute
            self.app.executions.journal("notification à l'écran refusée par le système")

    def adresse(self, ident: str) -> str:
        return f"http://127.0.0.1:{self.app.cfg['serveur']['port']}/#/" + (f"tache/{quote(ident)}" if ident else "")

    def ouvrir(self, ident: str):
        """Ramène la page déjà ouverte sur la tâche ; sinon ouvre le navigateur."""
        taches = self.app.cerveau.scanner()["taches"]
        if ident not in taches:                 # rangée ailleurs, ou archivée, depuis l'affichage
            ident = next((i for i in taches if os.path.basename(i) == os.path.basename(ident)), "")
        fenetre = next(iter(self._xdotool("search", "--name", TITRE_PAGE).split()), "")
        if fenetre:
            self._xdotool("windowactivate", fenetre)
            # Couverte ou réduite, la page avait fermé son flux et le rouvre : chaque flux neuf est prévenu,
            # jusqu'à ce que la page s'abonne à la conversation, preuve qu'elle est arrivée.
            ex, cible, prevenus = self.app.executions, "t:" + ident if ident else "d:", set()
            fin = time.monotonic() + PAGE_S
            while time.monotonic() < fin:
                with ex.verrou:
                    neufs = {q for q in ex._abonnes.get("*", ()) if getattr(q, "page", False)} - prevenus
                for q in neufs:
                    q.put({"t": "aller", "cible": cible})
                prevenus |= neufs
                time.sleep(0.1)
                if prevenus and ex._abonnes.get(cible):
                    return
        try:
            subprocess.Popen(["xdg-open", self.adresse(ident)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True, env=environnement())
        except OSError as e:
            self.app.executions.journal(f"ouverture depuis une notification : {e}")
