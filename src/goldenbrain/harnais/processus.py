"""Processus d'un harnais en ligne de commande : résolution de l'exécutable, flux JSON par ligne, arrêt.

Rôle : outillage commun aux adaptateurs `codex` et `opencode` (lancement, lecture des lignes
JSON de stdout, arrêt de l'arbre de processus) ; point unique de l'environnement d'un tour (`environnement`,
employé aussi par `claude`).
Frontières : ne connaît aucun format d'événement ; n'écrit pas dans le vault.
Invariants portés : INV-HYGIENE-1 (dossier temporaire de la tâche, sur disque), INV-FENETRES-2 (bureau des fenêtres),
INV-OPENCODE-1.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import AsyncIterator

from .. import fenetres, hygiene, opencode_gere, poste_ram

LIMITE_LIGNE = 64 * 1024 * 1024  # une ligne d'événement dépasse souvent les 64 Ko par défaut


def resoudre(commande: str) -> list[str]:
    """Argv de tête pour lancer `commande` sans passer par un lanceur `.cmd`.

    Un `.cmd` npm ne se lance pas par `create_subprocess_exec` et ses guillemets sont fragiles :
    on lit sa cible (`"%dp0%\\…\\x.exe"` ou `x.js` lancé par node) et on lance celle-ci.
    """
    # INV-OPENCODE-1 : la copie gérée ne sert qu'à défaut d'un OpenCode de l'utilisateur sur son PATH.
    exe = shutil.which(commande) or (opencode_gere.installe() if commande == "opencode" else "")
    if not exe:
        raise FileNotFoundError(f"exécutable introuvable : {commande}")
    lanceur = Path(exe)
    if lanceur.suffix.lower() not in (".cmd", ".bat"):
        return [exe]
    cibles = re.findall(r'"%dp0%\\([^"]+\.(?:exe|js))"',
                        lanceur.read_text("utf-8", errors="replace"), re.I)
    cibles = [c for c in cibles if c.lower() != "node.exe"]
    if not cibles:
        raise FileNotFoundError(f"lanceur non résolu : {exe}")
    cible = lanceur.parent / cibles[-1]
    if cible.suffix.lower() != ".js":
        return [str(cible)]
    node = lanceur.parent / "node.exe"
    node = str(node) if node.exists() else shutil.which("node")
    if not node:
        raise FileNotFoundError("node introuvable")
    return [node, str(cible)]


def environnement(env: dict[str, str]) -> dict[str, str]:
    """Environnement complet d'un tour. INV-HYGIENE-1 : `TMPDIR`, `TMP`, `TEMP` visent le dossier de la tâche
    sous `<donnees>/tmp/` (disque) : clones et profils jetables ne remplissent plus `/tmp` (tmpfs, en RAM).
    INV-FENETRES-2 : `ORCH_BUREAU` dit le bureau virtuel où ouvrir une fenêtre nécessaire."""
    return {**os.environ, **env, **hygiene.env_tache(env), **fenetres.env_tour(env)}


# Sous POSIX le fils mène son propre groupe : l'arrêt vise tout l'arbre (chaîne MCP, outils), pas
# seulement le fils. Windows : `taskkill /T /F`, inchangé.
SESSION_PROPRE = {} if sys.platform == "win32" else {"start_new_session": True}


def _groupe_de(pid: int) -> int | None:
    try:
        return os.getpgid(pid)
    except OSError:
        return None  # sorti entre le recensement et la lecture


def detaches_de(racine: int, groupe: int) -> list[int]:
    """Descendants (ou membres de la session) de `racine` hors de son groupe : ceux que `killpg`
    n'atteint pas. Partagé avec le test d'arrêt, qui en fait son diagnostic."""
    return [p for p in poste_ram.arbre(racine) if p != racine and _groupe_de(p) not in (groupe, None)]


async def arreter_arbre(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is not None:
        return
    if sys.platform == "win32":
        # taskkill /T : le harnais lance des sous-processus (outils) qu'un kill laisserait.
        tk = await asyncio.create_subprocess_exec(
            "taskkill", "/PID", str(proc.pid), "/T", "/F",
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        await tk.wait()
        return
    try:
        groupe = os.getpgid(proc.pid)
        # Recensé AVANT le signal : un processus qui a changé de groupe (navigateur Playwright,
        # serveur lancé par l'agent) échappe à `killpg` mais pas à la parenté ni à la session.
        detaches = detaches_de(proc.pid, groupe)
        if groupe == os.getpgrp():  # fils lancé sans session propre : ne jamais tuer notre groupe
            proc.kill()
        else:
            os.killpg(groupe, signal.SIGKILL)
        for p in detaches:
            try:
                os.kill(p, signal.SIGKILL)
            except OSError:
                pass  # déjà parti
    except ProcessLookupError:
        pass  # déjà parti
    except PermissionError:
        proc.kill()


def ready_stdin(text: str):
    """INV-EXEC-13 : consigne déjà écrite dans un fichier anonyme, à donner comme entrée standard.

    Un tube ne se remplit qu'au prochain passage de la boucle ; serveur saturé (13 à 26 s relevées le 13/12),
    Claude n'attend que 3 s, puis part sans consigne et échoue. L'appelant ferme le fichier après le lancement.
    """
    file = tempfile.TemporaryFile()
    try:
        file.write(text.encode("utf-8"))
        file.seek(0)
    except BaseException:
        file.close()
        raise
    return file


class Processus:
    """Un processus de tour : prompt par stdin, une ligne JSON (dict) par événement."""

    def __init__(self):
        self.proc: asyncio.subprocess.Process | None = None
        self.code: int | None = None
        self.stderr = ""

    async def lignes(self, argv: list[str], entree: str, dossier: str,
                     env: dict[str, str]) -> AsyncIterator[dict]:
        # Prompt par stdin, jamais en argument : citations de la ligne de commande Windows.
        with ready_stdin(entree) as stdin:  # INV-EXEC-13
            self.proc = proc = await asyncio.create_subprocess_exec(
                *argv, cwd=dossier, env=environnement(env), limit=LIMITE_LIGNE,
                stdin=stdin, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE, **SESSION_PROPRE)
        erreurs = asyncio.create_task(proc.stderr.read())
        try:
            async for ligne in proc.stdout:
                try:
                    brut = json.loads(ligne)
                except ValueError:
                    continue
                if isinstance(brut, dict):
                    yield brut
            self.code = await proc.wait()
            self.stderr = (await erreurs).decode("utf-8", "replace").strip()
        finally:
            # Sortie anormale (exception, annulation, générateur abandonné) : pas d'orphelin.
            if proc.returncode is None:
                await self.arreter()
            erreurs.cancel()

    def fin_anormale(self) -> str:
        return self.stderr[-2000:] or f"processus terminé (code {self.code})"

    async def arreter(self) -> None:
        proc = self.proc
        if not proc or proc.returncode is not None:
            return
        await arreter_arbre(proc)
