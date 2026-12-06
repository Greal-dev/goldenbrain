"""Routes `/api/manager` : volet de conversation avec l'assistant (le « manager »), sur tous les écrans.

Rôle : lire le fil commun, y écrire une instruction, presser un bouton de choix ou de geste.
Frontières : aucune logique ici (`manager.Fil`) ; l'assistant est la tâche permanente du connecteur
Telegram, qu'il soit configuré ou non.
Branche aussi le rapport d'avancement (`superviseur`, routes `/api/manager/supervision`), posé sur le moteur
pour que la veille de la vigie l'examine.
Invariants portés : INV-MANAGER-1, INV-API-1 (écritures sous l'en-tête X-Orchestrateur, contrôlé par le
garde commun), INV-TELEGRAM-3, INV-SUPERVISION-3, INV-PALIER-2 (champ optionnel `tache` depuis le Kanban).
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from . import api_supervision, langues, superviseur
from .vault import Conflit


class CorpsMessage(BaseModel):
    texte: str = Field(max_length=8000)
    tache: str | None = Field(None, max_length=200)


class CorpsBouton(BaseModel):
    n: int = Field(ge=1)
    choix: str = Field(max_length=40)  # confirmer | annuler | choix:<i>


class CorpsMoteur(BaseModel):
    harnais: str | None = Field(None, max_length=40)
    modele: str | None = Field(None, max_length=120)
    auto: bool = False


def routes(connecteur) -> APIRouter:
    r = APIRouter(prefix="/api/manager")
    fil = connecteur.fil

    @r.get("")
    async def lire():
        return fil.public()

    @r.post("/message")
    async def message(c: CorpsMessage):
        return fil.instruction(c.texte, tache=c.tache)

    @r.post("/bouton")
    async def bouton(c: CorpsBouton, req: Request):
        # INV-MANAGER-1 : un agent (en-tête X-Orch-Tache) ne confirme pas son propre geste.
        if req.headers.get("X-Orch-Tache", "").strip():
            raise Conflit(langues.t("serveur.api_manager.agent_bouton"))
        return fil.bouton(c.n, c.choix)

    @r.post("/moteur")
    async def moteur(c: CorpsMoteur, req: Request):
        # INV-MANAGER-1 : un agent ne change pas le moteur du manager.
        if req.headers.get("X-Orch-Tache", "").strip():
            raise Conflit(langues.t("serveur.api_manager.agent_moteur"))
        return fil.moteur(c.harnais, c.modele, c.auto)

    # INV-SUPERVISION-3 : un seul superviseur, examiné par la veille de la vigie (pas de second planificateur).
    connecteur.moteur.superviseur = sup = superviseur.Superviseur(connecteur)
    r.include_router(api_supervision.routes(sup))
    return r
