"""Route `POST /api/taches/{id}/demandes` : une tâche agent demande quelque chose à la tâche qui tient le sujet.

Rôle : traduire HTTP en `TaskRequests.request` ; le demandeur est la tâche de la clé d'agent prouvée, jamais un champ
du corps. Route asynchrone : réveiller la cible lance un tour, qui exige la boucle du serveur (500 sinon, audit 2026-12-12).
Frontières : aucune logique de demande ici (module `demandes`) ; un humain ou un agent sans tâche reçoit 403.
Invariants portés : INV-DEMANDE-2, INV-MSG-1 (un saut de plus que le tour du demandeur).
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from . import identite_agent, langues


class RequestBody(BaseModel):
    besoin: str = ""


def routes(engine) -> APIRouter:
    r = APIRouter()

    @r.post("/api/taches/{ident}/demandes", status_code=202)
    async def post_request(ident: str, body: RequestBody, request: Request) -> dict:
        agent = identite_agent._agent(request)  # INV-DEMANDE-2 : l'identité vient de la clé, jamais du corps
        if not agent or not agent.prouve or agent.tache in (None, "", identite_agent.SANS_TACHE):
            raise HTTPException(403, langues.t("serveur.demandes.agent_seul"))
        return engine.task_requests.request(agent.tache, ident, body.besoin, agent.sauts + 1)  # INV-DEMANDE-1, INV-MSG-1

    return r
