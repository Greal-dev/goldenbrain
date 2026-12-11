"""Agents de conduite : routes `/api/conduct` (agent par défaut) et `/api/taches/{id}/agent` (agent d'une tâche).

Rôle : lister les agents de conduite, régler le défaut (`[team] default_agent`), affecter un agent à une tâche
(`agent:` dans la fiche). Seul un persona de conduite actif est acceptable.
Frontières : la consigne est construite par `conduct` ; l'effet vaut à partir du tour suivant (INV-CONDUCT-2).
Invariants portés : INV-CONDUCT-1, INV-CONDUCT-2.
"""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from . import langues
from .api_simultanes import ecrire_cles
from .vault import Invalide


class BodyDefault(BaseModel):
    default: str = ""  # vide = aucun agent par défaut


class BodyTask(BaseModel):
    agent: str | None = None  # None ou vide : la tâche suit le défaut


def _validate(team, ident: str) -> str:
    """Identifiant d'un agent de conduite actif ; lève `Invalide` sinon (INV-CONDUCT-1)."""
    if not ident:
        return ""
    p = team.lire(ident)
    if not (p["conduct"] and p["actif"]):
        raise Invalide(langues.t("serveur.conduct.agent_inactif", ident=ident))
    return ident


def _view(team, default: str) -> dict:
    return {"default": default,
            "agents": [{"id": p["id"], "nom": p["nom"], "actif": p["actif"], "subagents": p["subagents"]}
                       for p in team.lister_conduite()]}


def routes(config, engine, tache) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.get("/conduct")
    async def lire():
        return _view(engine.revues.equipe, config.equipe.default_agent)

    @r.put("/conduct")
    async def adjust(c: BodyDefault):
        default = _validate(engine.revues.equipe, c.default.strip())
        if config.chemin:
            ecrire_cles(config.chemin, "equipe", {"default_agent": default})  # d'abord le disque
        config.equipe.default_agent = default
        return _view(engine.revues.equipe, default)

    @r.post("/taches/{ident}/agent")
    async def affecter(ident: str, c: BodyTask):
        agent = _validate(engine.revues.equipe, (c.agent or "").strip())
        engine.vault.modifier(ident, {"agent": agent or None})
        return tache(ident)

    return r
