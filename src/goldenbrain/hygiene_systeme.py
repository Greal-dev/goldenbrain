"""Lectures du système pour l'hygiène mémoire : `/tmp`, échange, processus des tâches, fichiers ouverts.

Rôle : fonctions pures sur une racine `/tmp` et une racine `/proc` passées en paramètre (les tests en
fabriquent de fausses) ; parcours d'arborescence sans jamais suivre un lien symbolique ; arrêt d'un
arbre de processus (SIGTERM, puis SIGKILL après un délai).
Frontières : aucune décision (quoi déplacer, qui arrêter : `hygiene`) ; aucune écriture hors de l'arrêt.
Invariants portés : INV-HYGIENE-3 (liens jamais suivis, exclusions système), INV-HYGIENE-4 (processus
reconnus par `ORCH_TACHE`, jamais le serveur lui-même).
"""

from __future__ import annotations

import fnmatch
import os
import signal
import stat
import time
from pathlib import Path

from . import poste_ram

# INV-HYGIENE-3 : sockets et dossiers du système et des sessions ouvertes, jamais déplacés.
EXCLUS = (".X11-unix", ".ICE-unix", ".XIM-unix", ".font-unix", ".Test-unix", "systemd-private*", "ssh-*",
          "tmux-*", "cc-daemon-*", "pulse-*", "dbus-*")
ARRET_S = 10.0


def exclu(nom: str, uid: int) -> bool:
    return nom == f"claude-{uid}" or any(fnmatch.fnmatchcase(nom, m) for m in EXCLUS)


def parcourir(chemin: Path) -> tuple[int, float]:
    """(octets, date de dernière modification la plus récente) de `chemin` et de tout ce qu'il contient,
    par `lstat` : un lien est compté pour lui-même, jamais suivi (INV-HYGIENE-3)."""
    try:
        st = os.lstat(chemin)
    except OSError:
        return 0, 0.0
    taille, recent = st.st_size, st.st_mtime
    if not stat.S_ISDIR(st.st_mode):
        return taille, recent
    for racine, dossiers, fichiers in os.walk(chemin, onerror=lambda _e: None):  # followlinks=False
        for nom in dossiers + fichiers:
            try:
                s = os.lstat(os.path.join(racine, nom))
            except OSError:
                continue
            taille += s.st_size
            recent = max(recent, s.st_mtime)
    return taille, recent


def systeme_fichiers(chemin: Path, proc: Path) -> str:
    """Type du système de fichiers qui porte `chemin` (« tmpfs », « ext4 »…) ; « » si illisible."""
    cible, meilleur, genre = str(chemin), "", ""
    try:
        lignes = (proc / "mounts").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    for ligne in lignes:
        champs = ligne.split()
        if len(champs) < 3:
            continue
        point = champs[1].replace("\\040", " ")
        if (cible == point or cible.startswith(point.rstrip("/") + "/")) and len(point) >= len(meilleur):
            meilleur, genre = point, champs[2]
    return genre


def occupation(chemin: Path, statvfs=None) -> tuple[int, int]:
    """(octets utilisés, octets totaux) du système de fichiers de `chemin` ; (0, 0) si illisible."""
    try:
        # Lu à l'appel : `os.statvfs` n'existe pas sous Windows, le citer en valeur par défaut empêchait l'import.
        s = (statvfs or os.statvfs)(chemin)
    except (OSError, AttributeError):
        return 0, 0
    total = s.f_blocks * s.f_frsize
    return total - s.f_bfree * s.f_frsize, total


def echange_pct(proc: Path) -> float:
    try:
        champs = dict(ligne.split(":", 1) for ligne in
                      (proc / "meminfo").read_text(encoding="utf-8").splitlines() if ":" in ligne)
        total, libre = (int(champs[c].split()[0]) for c in ("SwapTotal", "SwapFree"))
    except (OSError, KeyError, ValueError):
        return 0.0
    return round(100.0 * (total - libre) / total, 1) if total else 0.0


def _pids(proc: Path) -> list[Path]:
    try:
        return [d for d in proc.iterdir() if d.name.isdigit()]
    except OSError:
        return []


def chemins_ouverts(proc: Path) -> set[str]:
    """Fichiers ouverts et dossiers courants de tous les processus lisibles (`/proc/*/fd`, `/proc/*/cwd`)."""
    ouverts: set[str] = set()
    for d in _pids(proc):
        liens = [d / "cwd"]
        try:
            liens += list((d / "fd").iterdir())
        except OSError:
            pass  # processus d'un autre utilisateur ou sorti
        for lien in liens:
            try:
                ouverts.add(os.readlink(lien).removesuffix(" (deleted)"))
            except OSError:
                continue
    return ouverts


def ouvert(chemin: Path, ouverts: set[str]) -> bool:
    c = str(chemin)
    return any(o == c or o.startswith(c + "/") for o in ouverts)


def tache_de(proc: Path, pid: int) -> str:
    """`ORCH_TACHE` de l'environnement de `pid` ; « » si absent, illisible (autre utilisateur) ou sorti."""
    try:
        env = (proc / str(pid) / "environ").read_bytes()
    except OSError:
        return ""
    return next((v.decode("utf-8", "replace") for k, _, v in (x.partition(b"=") for x in env.split(b"\0"))
                 if k == b"ORCH_TACHE"), "")


def parent(proc: Path, pid: int) -> int:
    """Pid du parent (`/proc/<pid>/stat`, après le nom entre parenthèses, qui peut en contenir) ; 0 si illisible."""
    try:
        champs = (proc / str(pid) / "stat").read_text(encoding="utf-8", errors="replace").rsplit(")", 1)[1].split()
        return int(champs[1])
    except (OSError, IndexError, ValueError):
        return 0


def processus_taches(proc: Path) -> list[dict]:
    """INV-HYGIENE-4 : processus dont l'environnement porte `ORCH_TACHE` ; jamais le serveur, ni un
    processus de la tâche qui l'a lancé (serveur d'essai démarré par un agent)."""
    soi, tache_soi = os.getpid(), os.environ.get("ORCH_TACHE", "")
    try:
        page = os.sysconf("SC_PAGE_SIZE")
    except (AttributeError, ValueError, OSError):
        page = 4096
    sortie = []
    for d in _pids(proc):
        pid = int(d.name)
        tache = tache_de(proc, pid)
        if not tache or pid == soi or tache == tache_soi:
            continue
        try:
            nom = (d / "comm").read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            nom = ""
        try:
            rss = int((d / "statm").read_text(encoding="utf-8").split()[1]) * page
        except (OSError, IndexError, ValueError):
            rss = 0
        sortie.append({"pid": pid, "tache": tache, "nom": nom, "rss_o": rss})
    return sortie


def _vivant(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def arreter(pids: list[int], delai_s: float = ARRET_S) -> None:
    """Arbre entier de chaque processus : SIGTERM, puis SIGKILL aux survivants après `delai_s`. Jamais le serveur."""
    cibles = []
    for p in pids:
        cibles += [q for q in poste_ram.arbre(p) if q != os.getpid() and q not in cibles]
    for q in cibles:
        try:
            os.kill(q, signal.SIGTERM)
        except OSError:
            pass  # déjà parti
    fin = time.monotonic() + delai_s
    while time.monotonic() < fin and any(_vivant(q) for q in cibles):
        time.sleep(0.2)
    for q in [q for q in cibles if _vivant(q)]:
        try:
            os.kill(q, getattr(signal, "SIGKILL", signal.SIGTERM))
        except OSError:
            pass
