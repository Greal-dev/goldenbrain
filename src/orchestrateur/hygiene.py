"""Hygiène mémoire des agents : dossier temporaire par tâche sur disque, purge, garde de `/tmp`, orphelins.

Rôle : (1) chaque tour d'agent reçoit `TMPDIR`, `TMP`, `TEMP` = `<donnees>/tmp/<tâche>/` (`env_tache`, appelé
par `harnais.processus.environnement`) ; (2) ce dossier est vidé `[hygiene] delai_h` heures après la
conclusion de la tâche, ou après `inactif_h` heures d'inactivité d'une tâche ouverte ; (3) quand `/tmp` (tmpfs)
dépasse `tmp_max_pct` % ou l'échange 80 %, les entrées inactives de l'utilisateur partent dans
`<donnees>/corbeille-tmp/<date>/`, vidée après `corbeille_j` jours ; (4) les processus portant `ORCH_TACHE`
sans tour en cours sont des orphelins, arrêtés si leur tâche est fermée, listés sinon.
Frontières : aucun planificateur propre (`examiner_si_du`, appelé par la veille de la vigie, au plus toutes les
10 min) ; aucune suppression hors `<donnees>/tmp/` et `<donnees>/corbeille-tmp/` ; `/tmp`, `/proc`, `statvfs`,
l'arrêt et l'horloge sont injectables (les tests ne touchent ni au vrai `/tmp` ni à un vrai processus).
Invariants portés : INV-HYGIENE-1, INV-HYGIENE-2, INV-HYGIENE-3, INV-HYGIENE-4.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import os
import shutil
import stat
import sys
import threading
import time
from pathlib import Path
from urllib.parse import quote, unquote

from . import hygiene_systeme as sysh
from . import langues

log = logging.getLogger(__name__)
LINUX = sys.platform.startswith("linux")
PAS_S = 600.0  # une passe toutes les 10 min au plus : parcourir /tmp et /proc n'est pas gratuit
ECHANGE_MAX_PCT = 80.0
FERMES = ("fait", "cloture", "abandonne")
VARIABLES = ("TMPDIR", "TMP", "TEMP")
RACINE: Path | None = None  # `<donnees>/tmp`, posé au démarrage de la veille ; None : aucune injection
# Frontières système par défaut ; les tests les détournent tous (conftest) : jamais le vrai /tmp ni un vrai arrêt.
TMP, PROC, ARRET = Path("/tmp"), Path("/proc"), sysh.arreter


def _systeme() -> tuple[Path, Path]:
    """Racines `/tmp` et `/proc` ; `ORCH_HYGIENE_RACINE` (poste factice des essais d'interface, comme
    `ORCH_ACCUEIL_HOME`) les remplace par `<racine>/tmp` et `<racine>/proc`."""
    if r := os.environ.get("ORCH_HYGIENE_RACINE"):
        return Path(r) / "tmp", Path(r) / "proc"
    return TMP, PROC


def dossier_tache(racine: Path, ident: str) -> Path:
    return racine / quote(ident, safe="")


def env_tache(env: dict[str, str]) -> dict[str, str]:
    """INV-HYGIENE-1 : variables du dossier temporaire du tour ; le dossier est créé et daté (activité)."""
    ident, racine = env.get("ORCH_TACHE"), RACINE
    if not ident or racine is None:
        return {}
    d = dossier_tache(racine, ident)
    try:
        d.mkdir(parents=True, exist_ok=True)
        os.utime(d)
    except OSError as e:
        log.warning("dossier temporaire de %s non créé : %s", ident, e)
        return {}
    return dict.fromkeys(VARIABLES, str(d))


def _go(o: int) -> str:
    return f"{o / 1024 ** 3:.1f}".replace(".", ",")


class Hygiene:
    def __init__(self, moteur, tmp: Path | None = None, proc: Path | None = None, statvfs=os.statvfs,
                 arret=None, horloge=time.time, monotone=time.monotonic, linux: bool = LINUX,
                 uid: int | None = None):
        defaut_tmp, defaut_proc = _systeme()
        self.m, self.tmp, self.proc, self.statvfs = moteur, Path(tmp or defaut_tmp), Path(proc or defaut_proc), statvfs
        self.arret = arret or ARRET
        self.horloge, self.monotone, self.linux = horloge, monotone, linux
        self.uid = uid if uid is not None else (os.getuid() if hasattr(os, "getuid") else -1)
        self._prochaine = 0.0
        self._verrou = threading.Lock()
        self.derniere: dict | None = None

    @property
    def cfg(self):
        return self.m.config.hygiene

    @property
    def racine(self) -> Path:
        return self.m.config.donnees / "tmp"

    @property
    def corbeille(self) -> Path:
        return self.m.config.donnees / "corbeille-tmp"

    def demarrer(self) -> None:
        global RACINE
        RACINE = self.racine

    def fermer(self) -> None:
        global RACINE
        if RACINE == self.racine:
            RACINE = None

    # --- état des tâches ---------------------------------------------------------------------
    def _tache(self, ident: str):
        try:
            return self.m.vault.tache(ident)
        except Exception:  # tâche disparue du vault
            return None

    def _fermee(self, t) -> bool:
        return t is not None and t.statut in FERMES and not self.m.vault.a_valider(t)

    # --- purge des dossiers de tâches (INV-HYGIENE-2) ----------------------------------------
    def purger(self) -> tuple[int, int]:
        """Dossiers de tâches vidés : (nombre, octets). Jamais pendant un tour de la tâche."""
        n = octets = 0
        try:
            dossiers = list(self.racine.iterdir())
        except OSError:
            return 0, 0
        ouverts = sysh.chemins_ouverts(self.proc) if self.linux else set()
        for d in dossiers:
            if d.is_symlink() or not d.is_dir() or d.parent != self.racine:
                continue  # INV-HYGIENE-3 : un lien n'est jamais suivi
            ident = unquote(d.name)
            if ident in self.m.tours:
                continue
            t = self._tache(ident)
            activite = d.lstat().st_mtime
            try:
                activite = max(activite, t.chemin.stat().st_mtime) if t is not None else activite
            except OSError:
                pass
            delai = self.cfg.delai_h if (t is None or self._fermee(t)) else self.cfg.inactif_h
            # Un programme resté ouvert (profil de navigateur d'une tâche en attente) garde son dossier.
            if self.horloge() - activite < delai * 3600 or ident in self.m.tours or sysh.ouvert(d, ouverts):
                continue
            taille = sysh.parcourir(d)[0]
            shutil.rmtree(d, ignore_errors=True)
            n, octets = n + 1, octets + taille
            log.info("hygiène : dossier temporaire de %s vidé (%s octets)", ident, taille)
        return n, octets

    # --- garde de /tmp (INV-HYGIENE-3) -------------------------------------------------------
    def etat_tmp(self) -> dict:
        if not self.linux:
            return {"type": "", "utilise_o": 0, "total_o": 0, "pct": 0.0}
        utilise, total = sysh.occupation(self.tmp, self.statvfs)
        return {"type": sysh.systeme_fichiers(self.tmp, self.proc), "utilise_o": utilise, "total_o": total,
                "pct": round(100.0 * utilise / total, 1) if total else 0.0}

    def _depasse(self) -> bool:
        e = self.etat_tmp()
        return ((e["type"] == "tmpfs" and e["pct"] > self.cfg.tmp_max_pct)
                or sysh.echange_pct(self.proc) > ECHANGE_MAX_PCT)

    def _destination(self, nom: str) -> Path:
        jour = self.corbeille / dt.date.fromtimestamp(self.horloge()).isoformat()
        cible, i = jour / nom, 1
        while cible.exists() or cible.is_symlink():
            cible, i = jour / f"{nom}-{i}", i + 1
        return cible

    def garder(self, force: bool = False, inactif_h: float | None = None) -> tuple[int, int, str]:
        """Entrées de `/tmp` déplacées vers la corbeille : (nombre, octets, dossier). Linux seulement."""
        if not self.linux or not (force or self._depasse()):
            return 0, 0, ""
        ouverts, seuil = sysh.chemins_ouverts(self.proc), (inactif_h or self.cfg.tmp_inactif_h) * 3600
        donnees = str(self.m.config.donnees.resolve())
        n = octets = 0
        dossier = ""
        try:
            entrees = list(os.scandir(self.tmp))
        except OSError:
            return 0, 0, ""
        for e in entrees:
            try:
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            chemin = Path(e.path)
            # INV-HYGIENE-3 : ni lien, ni socket, ni tube, ni bien d'autrui, ni dossier système, ni fichier ouvert.
            if (stat.S_ISLNK(st.st_mode) or not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode))
                    or st.st_uid != self.uid or sysh.exclu(e.name, self.uid)
                    or donnees == str(chemin) or donnees.startswith(str(chemin) + "/")
                    or sysh.ouvert(chemin, ouverts)):
                continue
            taille, recent = sysh.parcourir(chemin)
            if self.horloge() - recent < seuil:
                continue
            cible = self._destination(e.name)
            try:
                cible.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(chemin), str(cible))
            except OSError as err:
                log.warning("hygiène : %s non déplacé : %s", chemin, err)
                continue
            n, octets, dossier = n + 1, octets + taille, str(cible.parent)
        return n, octets, dossier

    def vider_corbeille(self) -> int:
        """Jours de corbeille plus vieux que `corbeille_j` supprimés ; seul le nom daté fait foi."""
        aujourdhui, n = dt.date.fromtimestamp(self.horloge()), 0
        try:
            jours = list(self.corbeille.iterdir())
        except OSError:
            return 0
        for d in jours:
            try:
                date = dt.date.fromisoformat(d.name)
            except ValueError:
                continue
            if d.is_symlink() or not d.is_dir() or (aujourdhui - date).days < self.cfg.corbeille_j:
                continue
            shutil.rmtree(d, ignore_errors=True)
            n += 1
        return n

    # --- orphelins (INV-HYGIENE-4) -----------------------------------------------------------
    def processus(self) -> list[dict]:
        if not self.linux:
            return []
        return [{**p, "orphelin": p["tache"] not in self.m.tours} for p in sysh.processus_taches(self.proc)]

    def arreter_orphelins(self, procs: list[dict] | None = None) -> list[int]:
        """Orphelins des tâches fermées arrêtés (arbre entier) ; ceux des tâches ouvertes sont gardés."""
        procs = self.processus() if procs is None else procs
        pids = [p["pid"] for p in procs if p["orphelin"] and self._fermee(self._tache(p["tache"]))]
        if pids:
            self.arret(pids)
            log.info("hygiène : orphelins arrêtés : %s", pids)
        return pids

    def fermer_orphelin(self, pid: int) -> dict:
        """Geste humain « Fermer » : seul un orphelin recensé à l'instant est arrêté."""
        from .vault import Invalide
        if not any(p["pid"] == pid and p["orphelin"] for p in self.processus()):
            raise Invalide(langues.t("serveur.hygiene.pas_orphelin", pid=pid))
        self.arret([pid])
        return {"arrete": pid}

    def routes(self):
        """Routeur `/api/hygiene` (branché par `api` sur la vigie, qui porte cette instance)."""
        from . import api_hygiene  # import tardif : la couche HTTP n'est chargée que par le serveur
        return api_hygiene.routes(self.m.config, self)

    # --- passes ------------------------------------------------------------------------------
    def passe(self, force: bool = False, inactif_h: float | None = None) -> dict:
        with self._verrou:
            dossiers, octets_d = self.purger()
            entrees, octets_t, ou = self.garder(force, inactif_h)
            orphelins = self.arreter_orphelins()
            self.vider_corbeille()
        rendu = {"date": dt.datetime.fromtimestamp(self.horloge()).isoformat(timespec="seconds"), "dossiers": dossiers, "entrees": entrees,
                 "octets": octets_d + octets_t, "corbeille": ou, "orphelins": orphelins}
        if entrees:
            phrase = langues.t("serveur.hygiene.rendus", go=_go(octets_t), n=entrees, dossier=ou)
            log.warning("hygiène : %s", phrase)
            self.m.incidents.noter("", "", phrase, phrase, "hygiene")
        if force or dossiers or entrees or orphelins:
            self.derniere = rendu
        return rendu

    async def examiner_si_du(self) -> None:
        """Appelé par la veille de la vigie : une passe toutes les `PAS_S` au plus, hors de la boucle."""
        if self.monotone() < self._prochaine:
            return
        self._prochaine = self.monotone() + PAS_S
        await asyncio.to_thread(self.passe)

    def vue(self) -> dict:
        """`GET /api/hygiene` : /tmp, échange, disque et mémoire par tâche, corbeille, dernière purge."""
        procs, par = self.processus(), {}
        try:
            dossiers = {unquote(d.name): sysh.parcourir(d)[0] for d in self.racine.iterdir()
                        if d.is_dir() and not d.is_symlink()}
        except OSError:
            dossiers = {}
        for ident in [*dossiers, *(p["tache"] for p in procs)]:
            if ident in par:
                continue
            t = self._tache(ident)
            mes = [p for p in procs if p["tache"] == ident]
            par[ident] = {"id": ident, "titre": t.titre if t else ident, "statut": t.statut if t else "",
                          "disque_o": dossiers.get(ident, 0), "rss_o": sum(p["rss_o"] for p in mes),
                          "processus": [{k: p[k] for k in ("pid", "nom", "rss_o", "orphelin")} for p in mes]}
        return {"tmp": self.etat_tmp(), "echange_pct": sysh.echange_pct(self.proc) if self.linux else 0.0,
                "taches": sorted(par.values(), key=lambda x: -(x["disque_o"] + x["rss_o"])),
                "corbeille_o": sysh.parcourir(self.corbeille)[0] if self.corbeille.is_dir() else 0,
                "derniere_purge": self.derniere}
