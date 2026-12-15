"""Identité d'agent : clé de tâche émise par le serveur, gestes réservés à l'humain.

Rôle : donner à chaque tour d'agent une clé signée (tâche et profondeur d'envoi), la lire sur
chaque requête, réserver à l'humain les gestes d'administration et de validation, et substituer
aux `de` / `sauts` déclarés ceux que la clé établit.
Frontières : aucun métier, aucun accès au vault ; seul état : le secret de signature sous
`<donnees>/etat/`. Cette garde porte sur les chemins ordinaires ; elle n'isole pas un
processus du compte (voir SECURITY.md).
Invariants portés : INV-IDENTITE-1 (clé de tâche), INV-IDENTITE-2 (gestes réservés à l'humain).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from . import api_executeurs, langues
from .vault import ErreurOrch

VARIABLE = "ORCH_CLE"
ENTETE = "x-orch-cle"
ENTETE_TACHE = "x-orch-tache"
SANS_TACHE = "agent"  # expéditeur d'un tour de rôle sans tâche : jamais vide, qui vaudrait l'humain
_VERSION = "v1"

# INV-IDENTITE-2 : (méthodes, chemin) réservés à l'humain. `redemarrer-differe` n'y est pas :
# c'est la voie des agents, qui attend qu'aucun tour ne tourne.
_ECRITURES = ("POST", "PUT", "PATCH", "DELETE")
_RESERVES = tuple((methodes, re.compile(chemin)) for methodes, chemin in (
    (("POST",), r"/api/executeurs/(jetons|appairage|reparations)"),
    (("DELETE",), r"/api/executeurs/jetons/[^/]+"),
    (("POST",), r"/api/appareils/(appairage|demande)"),
    (("DELETE",), r"/api/appareils/[^/]+"),
    (("PUT",), r"/api/telegram"),
    (("POST",), r"/api/telegram/(jeton/terminal|webhook/desactiver)"),
    (("POST",), r"/api/(redemarrer|mise-a-jour)"),
    (_ECRITURES, r"/api/maj-auto(/.*)?"),
    (_ECRITURES, r"/api/installation(/.*)?"),
    (("PUT",), r"/api/(interface|prudence|dossier-travail|conduct)"),
    (("POST",), r"/api/manager/message"),
    (("POST",), r"/api/sujets(/synthese|/[^/]+/(message|deplacer|geste))?"),  # tableau des sujets : la parole de l’utilisateur au Manager
    (("POST",), r"/api/validation-auto/reglage"),
    # Un agent ne valide ni ne clôt : le contrôle passe par /api/workflow (INV-WORKFLOW-3).
    (("POST",), r"/api/taches/[^/]+/(valider|renvoyer|en-ligne)"),
    (("POST",), r"/api/chaines/executions/[^/]+/poursuivre"),
    (("POST",), r"/api/validation-auto/rouvrir"),
    # Gestes d'écran dont le message part sans expéditeur, ou qui reviennent sur une conversation.
    (("POST",), r"/api/pilotage"),
    (("POST",), r"/api/taches/[^/]+/(deriver|modifier|agent)"),
    (_ECRITURES, r"/api/equipe/[^/]+"),
    (_ECRITURES, r"/api/accueil/.+"),
    # Ce qui s'exécutera sans nouveau geste ; adapter la chaîne d'une tâche (`ajuster`) reste aux agents.
    (("POST",), r"/api/routines(/[^/]+/(convertir|retirer|modifier|executer))?"),
    (("POST",), r"/api/chaines(/lancer|/[^/]+/retirer)?"),
    (("POST",), r"/api/ops/install"),  # crée une routine et écrit un réglage (INV-OPS-2)
    (("POST",), r"/api/propositions/[^/]+/(accepter|refuser|annuler)"),
    (("POST",), r"/api/decisions/(valider|fermer)"),
))


class Reserve(ErreurOrch):
    code = 403


@dataclass(frozen=True)
class Agent:
    prouve: bool  # la clé présentée est valide
    tache: str  # "" : tâche inconnue
    sauts: int = 0  # n'a de sens que si `prouve`


@lru_cache(maxsize=32)
def _secret(donnees: str) -> bytes:
    """Secret de signature, créé au premier usage et lisible du seul compte ; il survit aux redémarrages."""
    chemin = Path(donnees) / "etat" / "cle_agents"
    chemin.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(3):
        try:
            fd = os.open(chemin, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(secrets.token_hex(32))
        for _ in range(10):  # un autre tour peut être en train de l'écrire : attendre avant de juger
            try:
                lu = chemin.read_bytes().strip()
            except FileNotFoundError:
                break
            if len(lu) >= 32 and lu.isascii():
                return lu
            time.sleep(0.05)
        chemin.unlink(missing_ok=True)  # écriture interrompue ou contenu abîmé : on recommence
    raise OSError(f"secret illisible : {chemin}")


def _signature(donnees, charge: str) -> str:
    return hmac.new(_secret(str(donnees)), charge.encode("ascii"), hashlib.sha256).hexdigest()


def emettre(donnees, tache: str = "", sauts: int = 0) -> str:
    """INV-IDENTITE-1 : clé sans état, « v1.<sauts>.<tâche>.<signature> »."""
    ident = base64.urlsafe_b64encode(tache.encode("utf-8")).decode("ascii")
    charge = f"{_VERSION}.{int(sauts)}.{ident}"
    return f"{charge}.{_signature(donnees, charge)}"


def lire(donnees, cle: str) -> tuple[str, int] | None:
    """(tâche, sauts) d'une clé valide ; None sinon."""
    charge, _, signature = cle.rpartition(".")
    if not charge.isascii() or not signature.isascii() \
            or not hmac.compare_digest(signature, _signature(donnees, charge)):
        return None
    try:
        version, sauts, ident = charge.split(".")
        if version != _VERSION:
            return None
        return base64.urlsafe_b64decode(ident).decode("utf-8"), int(sauts)
    except ValueError:
        return None


def environnement(donnees, tache: str = "", sauts: int = 0) -> dict[str, str]:
    """À fondre dans l'environnement d'un processus d'agent."""
    return {VARIABLE: emettre(donnees, tache, sauts)}


def _marquer(request, tache: str) -> None:
    """Pose l'en-tête de tâche que lisent les gardes en aval."""
    brut = request.scope["headers"]  # la liste même que lit `request.headers`
    brut[:] = [(n, v) for n, v in brut if n != ENTETE_TACHE.encode()]
    brut.append((ENTETE_TACHE.encode(), tache.encode("latin-1", "replace")))


def reconnaitre(donnees, request) -> Agent | None:
    """Agent à l'origine de la requête, None pour l'humain. Une clé valide fait foi : l'en-tête
    de tâche est réécrit d'après elle. Pour un agent, il n'est jamais vide : toutes les gardes
    en aval qui le lisent le reconnaissent."""
    entetes = request.headers
    cle = entetes.get(ENTETE)
    if cle and (lu := lire(donnees, cle)):
        tache, sauts = lu
        _marquer(request, tache or SANS_TACHE)
        return Agent(True, tache, sauts)
    declaree = entetes.get(ENTETE_TACHE) or ""
    if not (cle or declaree or entetes.get(api_executeurs.ENTETE)):
        return None
    if not declaree:
        _marquer(request, SANS_TACHE)
    return Agent(False, declaree)


def refus(config, request) -> tuple[int, str] | None:
    """Passage unique de la garde : pose `request.state.agent`, refuse les gestes réservés."""
    agent = request.state.agent = reconnaitre(config.donnees, request)
    if agent is None:
        return None
    methode, chemin = request.method, request.scope["path"]  # le chemin que lit le routeur
    # INV-IDENTITE-2 : seule une forme ordinaire du chemin est admise d'un agent.
    if any(c < " " or c == "\x7f" for c in chemin) or any(methode in m and r.fullmatch(chemin) for m, r in _RESERVES):
        return 403, langues.t("serveur.identite.humain_seul")
    return None


def _agent(request) -> Agent | None:
    return getattr(getattr(request, "state", None), "agent", None)


def exiger_humain_pour(request, statut: str, ouverts) -> None:
    """INV-IDENTITE-2 : poser un statut non ouvert (fait, clos, abandonné) est une clôture."""
    if _agent(request) and statut not in ouverts:
        raise Reserve(langues.t("serveur.identite.humain_seul"))


def signer(request, corps):
    """INV-IDENTITE-1 : `de` et `sauts` d'un corps viennent de la clé, pas de la déclaration.
    Sans clé (exécuteur ancien, processus détaché), la valeur déclarée reste, jamais vide."""
    if not (agent := _agent(request)):
        return corps
    if agent.prouve:
        corps.de = agent.tache or SANS_TACHE
        if hasattr(corps, "sauts"):
            corps.sauts = agent.sauts + 1
    elif not corps.de:
        corps.de = agent.tache or SANS_TACHE
    return corps


def auteur(request, declare: str) -> str:
    """Auteur d'une décision de contrôle ; "" désigne l'humain, qu'un agent ne peut pas être."""
    if not (agent := _agent(request)):
        return declare
    if nom := agent.tache or (declare if not agent.prouve else ""):
        return nom
    raise Reserve(langues.t("serveur.identite.humain_seul"))
