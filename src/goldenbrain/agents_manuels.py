"""Sessions d'agents lancées à la main, hors GoldenBrain : détection et rattachement à une tâche.

Rôle : repérer dans la table des processus du poste les sessions Claude Code, Codex, Antigravity et
OpenCode ouvertes dans un terminal sans GoldenBrain ; en donner le harnais, le dossier de travail, l'heure
de début, la mémoire de l'arbre et un état (occupé, en attente, inactif) ; tenir le rattachement que
l'utilisateur en fait à une tâche.
Frontières : lecture seule de `/proc` (racine injectable ; `ORCH_MANUELS_PROC` la remplace pour l'essai) ;
aucun signal envoyé, aucun processus arrêté ; jamais le contenu d'une conversation ; Windows : aucune
détection (liste vide). Le rattachement vit dans `<données>/etat/sessions_manuelles.json`, jamais le vault.
Invariants portés : INV-MANUELS-1 (règle de détection), INV-MANUELS-2 (lecture sans secret, aucun geste
sur le processus), INV-MANUELS-3 (rattachement hors vault, par l'humain seul).
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

WINDOWS = sys.platform == "win32"
# Nom d'exécutable (ou de paquet, pour un script lancé par node) -> harnais.
HARNAIS = {"claude": "claude", "claude-code": "claude", "codex": "codex", "agy": "agy",
           "antigravity": "agy", "opencode": "opencode", "opencode-ai": "opencode"}
INTERPRETES = {"node", "bun", "deno"}
# INV-MANUELS-1 : processus de service des harnais (démon, réserve, appli ChatGPT) — jamais une session.
SERVICE = {"daemon", "bg-spare", "--bg-spare", "bg-pty-host", "--bg-pty-host", "app-server", "exec-server"}
OPTIONS_SESSION = {"--resume", "-r", "--session-id", "resume"}
IDENT = re.compile(r"^[0-9A-Za-z][0-9A-Za-z_-]{7,63}$")
SEUIL_CPU = 5.0      # % d'un cœur sur la fenêtre : au-delà, la session travaille
FENETRE_S = 60.0     # relevé précédent plus vieux : on remesure sur une fenêtre courte
ECHANTILLON_S = 0.5


@dataclass
class _Proc:
    pid: int
    ppid: int
    etat: str
    pgrp: int
    tty: int
    tpgid: int
    ticks: int       # temps processeur, fils terminés compris (utime + stime + cutime + cstime)
    debut: int       # ticks depuis le démarrage du poste
    rss: int         # pages
    argv: list[str]


def racine_proc() -> Path:
    return Path(os.environ.get("ORCH_MANUELS_PROC") or "/proc")


def harnais_de(argv: list[str]) -> str | None:
    """Harnais d'une ligne de commande : exécutable, ou script d'un interpréteur (`node …/codex.js`)."""
    if not argv:
        return None
    arg = argv[1] if Path(argv[0]).stem.lower() in INTERPRETES and len(argv) > 1 else argv[0]
    p = Path(arg.replace("\\", "/"))
    nom = p.stem.lower()
    if nom in ("cli", "index", "main"):  # point d'entrée d'un paquet : le nom est celui du paquet
        nom = next((x.lower() for x in reversed(p.parts[:-1]) if x.lower() in HARNAIS), nom)
    return HARNAIS.get(nom)


def service(argv: list[str]) -> bool:
    return bool(SERVICE.intersection(argv[1:]))


def session_de(argv: list[str]) -> str | None:
    """Identifiant de conversation passé en argument (`--resume <id>`) ; aucun fichier n'est lu."""
    for i, a in enumerate(argv[1:], 1):
        nom, _, val = a.partition("=")
        if nom in OPTIONS_SESSION:
            v = val or (argv[i + 1] if i + 1 < len(argv) else "")
            if IDENT.match(v):
                return v
    return None


def _lire_proc(d: Path) -> _Proc | None:
    try:
        tete, _, reste = (d / "stat").read_text(encoding="utf-8", errors="replace").rpartition(")")
        c = reste.split()
        argv = [a for a in (d / "cmdline").read_bytes().decode("utf-8", "replace").split("\0") if a]
    except OSError:
        return None  # sorti entre la liste et la lecture, ou d'un autre utilisateur
    try:
        return _Proc(int(d.name), int(c[1]), c[0], int(c[2]), int(c[4]), int(c[5]),
                     sum(int(x) for x in c[11:15]), int(c[19]), int(c[21]), argv)
    except (IndexError, ValueError):
        return None


def _orch_tache(d: Path) -> bool:
    """INV-MANUELS-2 : seule la présence de la clé est testée ; aucune valeur n'est gardée."""
    try:
        return any(v.startswith(b"ORCH_TACHE=") for v in (d / "environ").read_bytes().split(b"\0"))
    except OSError:
        return False


def _btime(racine: Path) -> float:
    try:
        for ligne in (racine / "stat").read_text(encoding="utf-8").splitlines():
            if ligne.startswith("btime "):
                return float(ligne.split()[1])
    except (OSError, ValueError):
        pass
    return 0.0


def _table(racine: Path) -> dict[int, _Proc]:
    uid = os.getuid()
    table = {}
    try:
        dossiers = [d for d in racine.iterdir() if d.name.isdigit()]
    except OSError:
        return {}
    for d in dossiers:
        try:
            if d.stat().st_uid != uid:  # INV-MANUELS-1 : processus de l'utilisateur seulement
                continue
        except OSError:
            continue
        if (p := _lire_proc(d)) is not None:
            table[p.pid] = p
    return table


class Detecteur:
    """Relève les sessions ; garde le relevé précédent pour mesurer le processeur sur une fenêtre."""

    def __init__(self, serveur: int | None = None, horloge=time.monotonic, attendre=time.sleep):
        self.serveur = os.getpid() if serveur is None else serveur
        self.horloge, self.attendre = horloge, attendre
        self.precedent: dict[tuple[int, int], tuple[float, int]] = {}
        self.tck = os.sysconf("SC_CLK_TCK") if not WINDOWS else 100
        self.page = os.sysconf("SC_PAGE_SIZE") if not WINDOWS else 4096

    def _racines(self, racine: Path, table: dict[int, _Proc]) -> list[_Proc]:
        sessions = []
        for p in table.values():
            h = harnais_de(p.argv)
            if not h or service(p.argv):
                continue
            anc, vus, exclu = p.ppid, 0, False
            while anc > 1 and vus < 64:
                a = table.get(anc)
                # INV-MANUELS-1 : sous le serveur, ou sous un autre harnais (sous-processus, service) : pas une racine
                if anc == self.serveur or (a and harnais_de(a.argv)):
                    exclu = True
                    break
                if a is None:
                    break
                anc, vus = a.ppid, vus + 1
            if not exclu and not _orch_tache(racine / str(p.pid)):
                sessions.append(p)
        return sessions

    @staticmethod
    def _arbre(pid: int, enfants: dict[int, list[int]]) -> list[int]:
        vus, pile = [], [pid]
        while pile:
            x = pile.pop()
            if x not in vus:
                vus.append(x)
                pile.extend(enfants.get(x, []))
        return vus

    def releve(self, racine: Path | None = None, _reprise: bool = False) -> list[dict]:
        """Sessions manuelles du poste, de la plus ancienne à la plus récente."""
        if WINDOWS:
            return []  # INV-MANUELS-1 : pas de `/proc` ; la section est absente (dit au guide)
        racine = racine or racine_proc()
        table = _table(racine)
        enfants: dict[int, list[int]] = {}
        for p in table.values():
            enfants.setdefault(p.ppid, []).append(p.pid)
        maintenant = self.horloge()
        trouvees = []
        for p in self._racines(racine, table):
            arbre = [table[x] for x in self._arbre(p.pid, enfants) if x in table]
            trouvees.append((p, arbre, sum(x.ticks for x in arbre)))
        if not _reprise and any(self._a_remesurer((p.pid, p.debut), maintenant) for p, _, _ in trouvees):
            self._memoriser(trouvees, maintenant)  # pas de fenêtre récente : une courte suffit à dire « occupé »
            self.attendre(ECHANTILLON_S)
            return self.releve(racine, True)
        btime = _btime(racine)
        sorties = []
        for p, arbre, ticks in trouvees:
            cle = (p.pid, p.debut)
            t0, k0 = self.precedent.get(cle, (maintenant, ticks))
            cpu = 100.0 * (ticks - k0) / self.tck / (maintenant - t0) if maintenant > t0 else 0.0
            actif = cpu > SEUIL_CPU or any(x.etat in ("R", "D") for x in arbre)
            # INV-MANUELS-1 : sans activité, une session dont le terminal l'a au premier plan attend l'utilisateur.
            etat = "occupe" if actif else "attente" if p.tty and p.tpgid == p.pgrp else "inactif"
            s = {"pid": p.pid, "harnais": harnais_de(p.argv), "dossier": self._dossier(racine, p.pid),
                 "depuis": dt.datetime.fromtimestamp(btime + p.debut / self.tck).astimezone().isoformat(timespec="seconds"),
                 "rss_o": sum(x.rss for x in arbre) * self.page, "etat": etat}
            if ident := session_de(p.argv):
                s["session"] = ident
            sorties.append(s)
        self._memoriser(trouvees, maintenant)
        return sorted(sorties, key=lambda s: (s["depuis"], s["pid"]))

    def _a_remesurer(self, cle, maintenant: float) -> bool:
        t0 = self.precedent.get(cle, (None,))[0]
        return t0 is None or maintenant - t0 > FENETRE_S

    def _memoriser(self, trouvees, maintenant: float) -> None:
        self.precedent = {(p.pid, p.debut): (maintenant, ticks) for p, _, ticks in trouvees}

    @staticmethod
    def _dossier(racine: Path, pid: int) -> str:
        try:
            return os.readlink(racine / str(pid) / "cwd")
        except OSError:
            return ""


class Rattachements:
    """Lien session -> tâche, clé `pid@depuis` (un pid réutilisé par un autre processus ne l'hérite pas)."""

    def __init__(self, chemin: Path):
        self.chemin = chemin

    @staticmethod
    def cle(session: dict) -> str:
        return f"{session['pid']}@{session['depuis']}"

    def lire(self) -> dict[str, str]:
        try:
            d = json.loads(self.chemin.read_text(encoding="utf-8"))
            return {str(k): str(v) for k, v in d.items()} if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def poser(self, session: dict, tache: str, vivantes: list[dict]) -> None:
        """INV-MANUELS-3 : fichier d'état seul ; les liens des sessions terminées sont oubliés."""
        garder = {self.cle(s) for s in vivantes}
        d = {k: v for k, v in self.lire().items() if k in garder}
        d[self.cle(session)] = tache
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.chemin.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.chemin)

    def completer(self, sessions: list[dict]) -> list[dict]:
        liens = self.lire()
        return [{**s, "tache": liens[self.cle(s)]} if self.cle(s) in liens else s for s in sessions]
