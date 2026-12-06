"""Sonde des outils d'un connecteur GoldenBrain de transport stdio : les NOMS d'outils, rien d'autre.

Rôle : lancer la commande déjà confirmée et enregistrée au registre, mener la poignée de main MCP
(`initialize`, `notifications/initialized`, `tools/list` avec pagination) et rendre les noms d'outils
que le serveur déclare, puis tuer l'arbre de processus.
Frontières : ne reçoit qu'une `Entree` lue du registre, jamais une commande venue d'une requête ;
n'écrit ni registre, ni vault, ni disque ; ne filtre aucun outil (lot 3) ; un serveur `http` n'est pas sondé.
Invariants portés : INV-CONN-3, INV-CONN-2.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import signal
import sys
import tempfile
import uuid

from . import connecteurs_registre as registre
from .harnais import processus

DELAI = 10.0                 # secondes, poignée de main entière : lancement, trois échanges, lecture
LIGNE_MAX = 2 * 1024 * 1024  # octets d'une ligne de réponse
TOTAL_MAX = 8 * 1024 * 1024  # octets lus au total, toutes lignes confondues
NOMS_MAX = 200
NOM_LONG = 64
PAGES_MAX = 20
CURSEUR_MAX = 4096
NOM_OUTIL = re.compile(rf"[A-Za-z0-9_.:-]{{1,{NOM_LONG}}}")
VERSION = "2025-06-18"
MARQUE = "GB_SONDE_MARQUE"    # variable d'environnement propre à une sonde : elle désigne ses descendants


class Echec(Exception):
    """Une sonde qui n'aboutit pas ; `code` désigne le message (`serveur.connecteurs.sonde_<code>`).

    Le texte d'erreur du serveur et la ligne qu'il a envoyée n'y entrent jamais : le code seul voyage.
    """

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class _Flux:
    """Lecture bornée de stdout : une ligne JSON par message ; au-delà des bornes, la sonde s'arrête."""

    def __init__(self, proc):
        self.proc, self.total = proc, 0

    async def message(self, attendu: int) -> dict:
        """Le message de réponse d'identifiant `attendu` ; notifications et requêtes du serveur sont ignorées."""
        while True:
            try:
                ligne = await self.proc.stdout.readline()
            except ValueError:  # une ligne plus longue que LIGNE_MAX
                raise Echec("trop_gros") from None
            if not ligne:
                raise Echec("muet")  # stdout fermé : le serveur s'est arrêté sans répondre
            self.total += len(ligne)
            if self.total > TOTAL_MAX:
                raise Echec("trop_gros")
            try:
                msg = json.loads(ligne)
            except (ValueError, RecursionError):  # JSON invalide, ou imbriqué à faire déborder la pile
                raise Echec("invalide") from None
            if not isinstance(msg, dict):
                raise Echec("invalide")
            if msg.get("id") == attendu and ("result" in msg or "error" in msg):
                if "error" in msg or not isinstance(msg.get("result"), dict):
                    raise Echec("invalide")  # le texte d'erreur du serveur n'est jamais repris
                return msg["result"]


async def _envoyer(proc, message: dict) -> None:
    try:
        proc.stdin.write(json.dumps(message).encode("utf-8") + b"\n")
        await proc.stdin.drain()
    except (BrokenPipeError, ConnectionResetError):
        raise Echec("muet") from None


def _noms(outils, vus: set[str], noms: list[str]) -> tuple[int, bool]:
    """Ajoute à `noms` les noms conformes de `outils` ; rend (noms écartés, borne atteinte). Rien d'autre n'en sort."""
    if not isinstance(outils, list):
        raise Echec("invalide")
    ecartes, borne = 0, False
    for o in outils:
        nom = o.get("name") if isinstance(o, dict) else None
        if not isinstance(nom, str) or not NOM_OUTIL.fullmatch(nom):
            ecartes += 1
        elif nom not in vus:
            if len(noms) >= NOMS_MAX:
                borne = True
            else:
                vus.add(nom)
                noms.append(nom)
    return ecartes, borne


async def _echanger(proc) -> dict:
    flux = _Flux(proc)
    await _envoyer(proc, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": VERSION, "capabilities": {}, "clientInfo": {"name": "goldenbrain-sonde", "version": "1"}}})
    await flux.message(1)
    await _envoyer(proc, {"jsonrpc": "2.0", "method": "notifications/initialized"})
    noms, vus, ecartes, tronque, curseur, ident = [], set(), 0, False, None, 1
    for _ in range(PAGES_MAX):
        ident += 1
        await _envoyer(proc, {"jsonrpc": "2.0", "id": ident, "method": "tools/list",
                              "params": {"cursor": curseur} if curseur else {}})
        page = await flux.message(ident)
        en_moins, borne = _noms(page.get("tools"), vus, noms)
        ecartes, tronque = ecartes + en_moins, tronque or borne
        suivant = page.get("nextCursor")
        if not isinstance(suivant, str) or not suivant or suivant == curseur:
            break
        if len(suivant) > CURSEUR_MAX:
            raise Echec("invalide")
        curseur = suivant
        if len(noms) >= NOMS_MAX:
            tronque = True  # d'autres pages existent : la liste est partielle
            break
    else:
        tronque = True  # PAGES_MAX pages lues, la suite n'est pas demandée
    return {"noms": noms, "ecartes": ecartes, "tronque": tronque}


def _marques(marque: str) -> list[int]:
    """Processus (hors le nôtre) dont l'environnement initial porte la marque de cette sonde (Linux : `/proc`)."""
    cible, moi, trouves = f"{MARQUE}={marque}".encode(), os.getpid(), []
    try:
        entrees = os.listdir("/proc")
    except OSError:
        return trouves
    for nom in entrees:
        if nom.isdigit() and int(nom) != moi:
            try:
                with open(f"/proc/{nom}/environ", "rb") as f:
                    if cible in f.read(65536).split(b"\0"):  # la marque est la première variable transmise
                        trouves.append(int(nom))
            except OSError:
                continue  # sorti, ou d'un autre utilisateur
    return trouves


def _balayer(groupe: int, marque: str) -> None:
    """Tue ce que `processus.arreter_arbre` ne voit plus quand le fils direct est déjà sorti (INV-CONN-3).

    Un serveur qui se dédouble puis laisse le père sortir fait mener la poignée de main par la copie, qui
    garde les secrets de son environnement : le groupe est tué sans condition (un identifiant de groupe ne
    sert pas à autrui tant qu'un membre vit), puis tout processus qui porte encore la marque de la sonde,
    même passé dans une autre session. Hors Linux, seul le groupe est atteint ; Windows : `taskkill /T`.
    """
    if sys.platform == "win32":
        return
    for _ in range(3):  # un survivant a pu en lancer un autre entre le recensement et le signal
        if groupe != os.getpgrp():
            try:
                os.killpg(groupe, signal.SIGKILL)
            except OSError:
                pass  # plus personne dans le groupe
        restants = _marques(marque)
        for pid in restants:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        if not restants:
            break


def _secrets(donnees, e: registre.Entree) -> dict[str, str]:
    """Ce que le serveur reçoit d'un tour : chaque secret présent sous son nom, et sous `GB_MCP_<NOM>_<CLE>`."""
    env = {}
    for cle in e.secrets:
        if registre.etat_secret(donnees, e.nom, cle)["secret_present"]:  # une valeur en attente de validation ne sert pas
            valeur = registre.valeur_secret(donnees, e.nom, cle)
            env[cle] = env[registre.variable(e.nom, cle)] = valeur
    return env


async def sonder(donnees, e: registre.Entree) -> dict:
    """`{"noms": [...], "ecartes": n, "tronque": bool}` pour un connecteur stdio ; `Echec` sinon (INV-CONN-3).

    La commande est celle de l'entrée du registre, relue par l'appelant : jamais une chaîne de requête.
    """
    if e.transport != "stdio":
        raise Echec("http")
    env = await asyncio.to_thread(_secrets, donnees, e)
    try:
        argv = [*processus.resoudre(e.commande), *e.arguments]
    except FileNotFoundError:
        raise Echec("introuvable") from None
    except OSError:
        raise Echec("lancement") from None
    marque = uuid.uuid4().hex
    with tempfile.TemporaryDirectory(prefix="sonde-", ignore_cleanup_errors=True) as dossier:
        try:  # stderr jeté : le texte d'erreur d'un serveur ne sort ni en réponse ni en journal
            proc = await asyncio.create_subprocess_exec(
                *argv, cwd=dossier, env={MARQUE: marque, **processus.environnement(env)}, limit=LIGNE_MAX,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL, **processus.SESSION_PROPRE)
        except FileNotFoundError:
            raise Echec("introuvable") from None
        except OSError:
            raise Echec("lancement") from None
        try:
            async with asyncio.timeout(DELAI):
                return await _echanger(proc)
        except TimeoutError:
            raise Echec("delai") from None
        finally:  # un petit-fils qui a changé de groupe est atteint aussi (processus.arreter_arbre)
            try:
                await processus.arreter_arbre(proc)
            finally:
                _balayer(proc.pid, marque)  # même si le fils direct est déjà sorti ou l'attente interrompue
            try:
                await asyncio.wait_for(proc.wait(), 5)
            except (TimeoutError, ProcessLookupError):
                pass
