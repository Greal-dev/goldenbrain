"""Routes du consultant mobilisé sur un projet : où il en est, son dernier rapport, le geste qui le lance.

Rôle : traduire HTTP en appel à `consulting.Consulting`, dont l'unique instance vit ici.
Frontières : aucune logique de mission ; la famille « Équipe » débrayée ferme le geste (`api_interface.FERMEES`).
Invariants portés : INV-CONSULTING-1, INV-IDENTITE-1 (la tâche qui mobilise par `orch` vient de la clé du tour ; un
agent sans tâche établie, dont le consultant lui-même, reçoit 403).
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

from . import identite_agent, langues
from .consulting import Consulting


class Mission(BaseModel):
    node: str


def routes(engine) -> APIRouter:
    r = APIRouter(prefix="/api/consulting")
    consulting = Consulting(engine)

    @r.get("")
    async def read(node: str):
        return consulting.state(node)

    @r.post("", status_code=202)
    async def launch(c: Mission, request: Request):
        # INV-IDENTITE-1 : la tâche à qui revient l'issue ne se lit jamais dans le corps ; aucune pour l'utilisateur.
        if agent := identite_agent._agent(request):
            if not agent.prouve or not agent.tache:  # sans clé valide, ni tâche ni sauts ne sont établis
                raise identite_agent.Reserve(langues.t("serveur.identite.humain_seul"))
            consulting.launch(c.node, agent.tache, agent.sauts + 1)
        else:
            consulting.launch(c.node)
        return consulting.state(c.node)

    return r
