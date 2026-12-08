"""Adaptateur OpenCode : un tour en `opencode run --format json`, reprise par `-s <id>`.

Rôle : traduire le flux JSON d'`opencode run` en `Evenement` (formats observés en réel le 13/11
sur opencode 1.18.31, extraits dans `tests/donnees/opencode-*.jsonl`) ; découvrir les modèles
(`opencode models`).
Frontières : n'écrit pas dans le vault ; une instance par tour ; pas de transcript lisible
(la route `/conversation` se rabat sur les journaux).
Guet du journal (incident du 18/11) : sur un quota épuisé, `opencode run` écrit l'erreur dans son
journal (`~/.local/share/opencode/log/*.log`) et reste vivant ; le guet la lit et arrête le tour.
Invariants portés : INV-QUOTA-2 (quota lu dans le journal du harnais) ; INV-EXEC-3 repose sur
l'événement `session` émis tôt.
OpenCode 2 : `--standalone` (sans lui, un service persistant qui ignorerait l'environnement du tour) ;
copie gérée : aucun tour sans modèle choisi, et modèle imposé aussi aux usages annexes (INV-OPENCODE-1) ;
niveau « limité » : politique de permissions passée par l'environnement (INV-PRUDENCE-1) ;
INV-CONN-1 (connecteurs du tour fondus dans cette variable, sans écrire la conf d'OpenCode).
"""

from __future__ import annotations

import asyncio
import functools
import json
import os
import re
import shutil
import subprocess
from contextlib import aclosing, suppress
from pathlib import Path
from typing import AsyncIterator

from . import Evenement, Message, suivi as _suivi
from .processus import Processus, resoudre
from .. import echecs, langues, opencode_gere

VARIABLE_CONF = "OPENCODE_CONFIG_CONTENT"
GUET_S = 3.0  # INV-QUOTA-2 : intervalle de lecture du journal d'OpenCode
ERREUR_JOURNAL = re.compile(r'error\.error="((?:[^"\\]|\\.)*)"')


def _journal_courant(dossier: Path) -> Path | None:
    try:
        return max(dossier.glob("*.log"), key=lambda f: f.stat().st_mtime, default=None)
    except OSError:
        return None


@functools.lru_cache(maxsize=8)
def _majeure(tete: tuple[str, ...], date: float) -> int:
    sortie = subprocess.run([*tete, "--version"], capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
    m = re.search(rb"(\d+)\.\d+\.\d+", sortie.stdout)
    return int(m[1]) if m else 1


def version_majeure(tete: list[str]) -> int:
    """Version majeure de l'exécutable, relue quand le fichier change ; un échec n'est pas retenu."""
    try:
        date = os.stat(tete[-1]).st_mtime
    except OSError:
        date = 0.0
    try:
        return _majeure(tuple(tete), date)
    except (OSError, subprocess.SubprocessError):
        return 1


def quota_du_journal(lignes: list[str], session: str) -> str:
    """Motif d'un quota épuisé dans des lignes du journal d'OpenCode (session du tour), ou ""."""
    for ligne in lignes:
        if "level=ERROR" in ligne and (not session or f"session.id={session}" in ligne):
            motif = (m[1] if (m := ERREUR_JOURNAL.search(ligne)) else ligne).strip()
            if echecs.est_quota(motif):
                return motif
    return ""


def _resume_outil(part: dict) -> str:
    etat = part.get("state") or {}
    entree = etat.get("input") or {}
    detail = entree.get("command") if isinstance(entree, dict) else None
    detail = " ".join(str(detail or etat.get("title") or "").split())
    nom = str(part.get("tool") or "?")
    return f"{nom}: {detail[:160]}" if detail else nom


def analyser(brut: dict, etat: dict) -> list[Evenement]:
    """Une ligne JSON d'`opencode run --format json` -> événements ; `etat` porte le fil du tour."""
    out: list[Evenement] = []
    sid = brut.get("sessionID")
    if sid and sid != etat.get("session"):
        etat["session"] = str(sid)
        out.append(Evenement("session", session=etat["session"], brut=brut))
    part = brut.get("part") if isinstance(brut.get("part"), dict) else {}
    type_ = brut.get("type")
    if type_ == "text" and str(part.get("text") or "").strip():
        etat["dernier"] = str(part["text"])
        out.append(Evenement("texte", texte=etat["dernier"], brut=brut))
    elif type_ == "step_finish":
        t = part.get("tokens") if isinstance(part.get("tokens"), dict) else {}
        c = t.get("cache") if isinstance(t.get("cache"), dict) else {}
        etat["contexte"] = (int(t.get("input") or 0) + int(c.get("read") or 0) + int(c.get("write") or 0)) or None
        etat["cout"] = (etat.get("cout") or 0) + float(part.get("cost") or 0)
    elif type_ == "tool_use":
        out.append(Evenement("outil", texte=_resume_outil(part), brut=brut))
        out.extend(_suivi.opencode(part))  # INV-TRAVAUX-1
    elif type_ == "error":
        erreur = brut.get("error") if isinstance(brut.get("error"), dict) else {}
        donnees = erreur.get("data") if isinstance(erreur.get("data"), dict) else {}
        etat["conclu"] = True
        out.append(Evenement("erreur", brut=brut, texte=str(
            donnees.get("message") or erreur.get("message") or erreur.get("name")  # `message` direct : OpenCode 2
            or erreur.get("type") or "erreur opencode")))
    return out


def _fondre(base: dict, ajout: dict) -> dict:
    sortie = dict(base)
    for cle, v in ajout.items():
        sortie[cle] = _fondre(sortie[cle], v) if isinstance(v, dict) and isinstance(sortie.get(cle), dict) else v
    return sortie


def _env_mcp(choix: dict, env: dict[str, str]) -> dict[str, str]:
    """Connecteurs du tour par `OPENCODE_CONFIG_CONTENT`, sans effacer ce qu'il portait déjà."""
    try:
        deja = json.loads(env.get(VARIABLE_CONF) or os.environ.get(VARIABLE_CONF) or "{}")
    except ValueError:
        deja = {}
    return {VARIABLE_CONF: json.dumps(_fondre(deja if isinstance(deja, dict) else {}, choix))}


class HarnaisOpencode:
    nom = "opencode"
    # Pas d'option de consigne système en `run` : le moteur la place en tête du 1er message.
    consigne_native = False
    sait_deriver = True  # `-s <id> --fork` (essai réel du 13/11)
    compactage_natif = False  # aucune option de seuil dans `opencode run` : repli commun
    ordre_compactage = "/compact"
    compactage: tuple[float, int] | None = None
    analyser = staticmethod(analyser)

    def __init__(self, conf: dict | None = None):
        conf = conf or {}
        self.commande = conf.get("commande", "opencode")
        self.dossier = conf.get("dossier") or str(Path.home())
        self.arguments = list(conf.get("arguments", []))
        self.modele_defaut = str(conf.get("modele_defaut") or "")
        self.politique = dict(conf.get("politique") or {})  # posée par `prudence` au niveau « limité »
        self.journal = Path(conf.get("journal") or "~/.local/share/opencode/log").expanduser()
        self.mcp_env: dict = conf.get("opencode_mcp_env") or {}  # INV-CONN-1 : choix de la tâche
        self.mcp_definitions: dict = conf.get("opencode_mcp_definitions") or {}  # INV-CONN-2 : références, pas de valeur
        self._p = Processus()
        self._trace = ""

    def _tete(self) -> tuple[list[str], bool, bool]:
        """(argv de tête, copie gérée, OpenCode 2 ou plus)."""
        tete = resoudre(self.commande)
        gere = opencode_gere.est_gere(tete[0])
        return tete, gere, gere or version_majeure(tete) >= 2

    def _argv(self, session: str | None, deriver: bool, modele: str) -> list[str]:
        # Message par stdin (lu par `opencode run` quand stdin n'est pas un terminal).
        tete, _, v2 = self._tete()
        argv = [*tete, "run", *(["--standalone"] if v2 else []), "--format", "json", *self.arguments]
        if session:
            argv += ["-s", session] + (["--fork"] if deriver else [])
        if modele:
            argv += ["-m", modele]
        return argv

    def _environnement(self, env: dict[str, str], gere: bool, modele: str) -> dict[str, str]:
        """INV-OPENCODE-1, INV-PRUDENCE-1 : réglages imposés au tour, qui priment ceux du poste et du dossier."""
        contenu, env = dict(self.politique), dict(env)
        if self.politique:
            env.update(OPENCODE_DISABLE_PROJECT_CONFIG="1", OPENCODE_CONFIG_PROJECT_DISABLE="1")
        if gere:
            env["OPENCODE_DISABLE_AUTOUPDATE"] = "1"  # copie épinglée : elle ne change que par GoldenBrain
            # Sans cela elle joint `~/.claude/CLAUDE.md` à chaque envoi au modèle (essai réel du 05/12, 2.4.5).
            env["OPENCODE_DISABLE_CLAUDE_CODE"] = "1"
            contenu.update(model=modele, small_model=modele)  # rien ne part vers un modèle non choisi
        if contenu:
            env["OPENCODE_CONFIG_CONTENT"] = json.dumps(contenu)
        return env

    async def lancer(self, message: str, *, session: str | None, deriver: bool,
                     consigne: str, env: dict[str, str], modele: str = "") -> AsyncIterator[Evenement]:
        etat: dict = {}
        modele = modele or self.modele_defaut
        _, gere, v2 = await asyncio.to_thread(self._tete)
        if gere and not modele:  # INV-OPENCODE-1 : sans choix, OpenCode prendrait de lui-même un modèle tiers
            yield Evenement("erreur", texte=langues.t("serveur.opencode.modele_requis"))
            return
        argv = await asyncio.to_thread(self._argv, session, deriver, modele)
        env = self._environnement(env, gere, modele)
        if self.mcp_env or self.mcp_definitions:  # INV-CONN-1 : fondu après la politique et le modèle imposés, qu'il ne remplace pas
            definitions = {"mcp": {"servers": self.mcp_definitions} if v2 else self.mcp_definitions}
            env = {**env, **_env_mcp(_fondre(self.mcp_env, definitions) if self.mcp_definitions else self.mcp_env, env)}
        guet = asyncio.ensure_future(self._guetter(etat))
        try:
            async with aclosing(self._p.lignes(argv, message, self.dossier, env)) as flux:
                async for brut in flux:
                    for ev in analyser(brut, etat):
                        yield ev
        finally:
            guet.cancel()
            with suppress(asyncio.CancelledError):
                await guet
        if etat.get("quota"):  # INV-QUOTA-2 : processus arrêté par le guet, motif du journal
            yield Evenement("erreur", texte=etat["quota"])
            return
        if etat.get("conclu"):
            return
        # Pas d'événement de fin dans le flux : la fin propre est la sortie en code 0.
        if self._p.code == 0:
            yield Evenement("fin", session=etat.get("session", ""), texte=etat.get("dernier", ""),
                            mesure={"contexte": etat.get("contexte"), "cout": etat.get("cout")})
        else:
            yield Evenement("erreur", texte=self._p.fin_anormale())

    async def _guetter(self, etat: dict) -> None:
        """INV-QUOTA-2 : lit les octets nouveaux du journal ; un quota de la session arrête le tour."""
        fichier = _journal_courant(self.journal)
        debut = fichier.stat().st_size if fichier else 0
        while True:
            await asyncio.sleep(GUET_S)
            if (courant := _journal_courant(self.journal)) != fichier:
                fichier, debut = courant, 0  # rotation : nouveau fichier, lu depuis le début
            if not fichier:
                continue
            try:
                with open(fichier, encoding="utf-8", errors="replace") as f:
                    f.seek(debut)
                    lignes = f.read().splitlines()
                    debut = f.tell()
            except OSError:
                continue
            if lignes:
                self._trace = lignes[-1]
            if motif := quota_du_journal(lignes, str(etat.get("session") or "")):
                etat["quota"] = motif
                await self._p.arreter()
                return

    def derniere_trace(self) -> str:
        """Dernière ligne du journal d'OpenCode lue pendant le tour (vigie, INV-VIGIE-1)."""
        return self._trace

    async def arreter(self) -> None:
        await self._p.arreter()

    def transcript(self, session: str, limite: int) -> list[Message]:
        raise NotImplementedError

    def decouvrir_modeles(self) -> list[str]:
        """`opencode models` (appel bloquant : à lancer hors de la boucle d'événements)."""
        tete, gere, v2 = self._tete()
        env = {**os.environ, "OPENCODE_DISABLE_AUTOUPDATE": "1"} if gere else None
        sortie = subprocess.run([*tete, "models", *(["--standalone"] if v2 else [])], cwd=self.dossier,
                                capture_output=True, timeout=60, stdin=subprocess.DEVNULL, env=env)
        lignes = sortie.stdout.decode("utf-8", "replace").splitlines()
        return [m.strip() for m in lignes if "/" in m and " " not in m.strip()]

    def commande_terminal(self, session: str) -> str:
        commande = self.commande
        if not shutil.which(commande) and commande == "opencode" and (gere := opencode_gere.installe()):
            commande = f'"{gere}"'  # copie gérée : absente du PATH
        return " ".join([commande, "-s", session])
