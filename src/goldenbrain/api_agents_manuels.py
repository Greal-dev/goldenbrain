"""Routes `GET /api/agents-manuels` et `POST /api/agents-manuels/{pid}/rattacher` : sessions lancées à la main.

Rôle : exposer le relevé de `agents_manuels` (section « Lancés à la main » de l'écran « En cours ») et
enregistrer le rattachement d'une session à une tâche.
Frontières : aucune détection ici ; aucun geste sur un processus ; aucune écriture vault ; la régulation
des simultanés (INV-SIMULT-1) n'en dépend pas.
Invariants portés : INV-MANUELS-3 (rattachement par l'humain seul, 403 à un agent, INV-EXEC-5).
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from . import api_executeurs, langues
from .agents_manuels import Detecteur, Rattachements
from .api_appareils import Reserve
from .vault import NonTrouve


class CorpsRattacher(BaseModel):
    tache: str = Field(min_length=1, max_length=200)


def routes(moteur) -> APIRouter:
    """Sous-routeur de l'écran « En cours » (`api_travaux`, préfixe `/api`)."""
    r = APIRouter(prefix="/agents-manuels")
    detecteur = Detecteur()
    liens = Rattachements(moteur.config.donnees / "etat" / "sessions_manuelles.json")

    @r.get("")
    async def lister():
        sessions = await asyncio.to_thread(detecteur.releve)
        return {"sessions": liens.completer(sessions)}

    @r.post("/{pid}/rattacher")
    async def rattacher(pid: int, c: CorpsRattacher, request: Request):
        if request.headers.get("x-orch-tache") or request.headers.get(api_executeurs.ENTETE):
            raise Reserve(langues.t("serveur.manuels.agent_refuse"))  # INV-MANUELS-3, INV-EXEC-5
        moteur.vault.tache(c.tache)  # tâche inconnue : 404
        sessions = await asyncio.to_thread(detecteur.releve)
        session = next((s for s in sessions if s["pid"] == pid), None)
        if session is None:
            raise NonTrouve(langues.t("serveur.manuels.introuvable"))
        liens.poser(session, c.tache, sessions)
        return {**session, "tache": c.tache}

    return r
