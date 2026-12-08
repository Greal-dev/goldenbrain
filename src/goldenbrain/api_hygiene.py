"""Routes `/api/hygiene` : mémoire et disque des agents, « Nettoyer maintenant », « Fermer » un orphelin.

Rôle : traduire HTTP en gestes de `hygiene`. Lecture ouverte ; « Nettoyer » (non destructif : déplacement
vers la corbeille sur disque, purge bornée à `<donnees>/tmp/`) admis à un agent local (`orch hygiene
nettoyer`, agent « Ops ») ; « Fermer » un orphelin réservé à l'humain du poste.
Frontières : aucune décision de nettoyage ici ; refus d'un geste par un exécuteur distant (jeton) ou une
requête distante ; « Fermer » refusé aussi à tout agent (`X-Orch-Tache`).
Invariants portés : INV-HYGIENE-5, INV-EXEC-5.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from . import api_executeurs, langues
from .vault import ErreurOrch


class Refus(ErreurOrch):
    code = 403


class CorpsNettoyer(BaseModel):
    inactif_h: float | None = Field(None, ge=1, le=24 * 365)


class CorpsFermer(BaseModel):
    pid: int = Field(gt=1)


def routes(config, hygiene) -> APIRouter:
    r = APIRouter(prefix="/api/hygiene")

    def local(request: Request) -> None:
        if request.headers.get(api_executeurs.ENTETE) or api_executeurs.distante(config, request):
            raise Refus(langues.t("serveur.hygiene.poste_seul"))

    @r.get("")
    async def lire():
        return await asyncio.to_thread(hygiene.vue)

    @r.post("/nettoyer")
    async def nettoyer(c: CorpsNettoyer, request: Request):
        local(request)  # INV-HYGIENE-5 : agent local admis, le geste est récupérable
        return await asyncio.to_thread(hygiene.passe, True, c.inactif_h)

    @r.post("/fermer")
    async def fermer(c: CorpsFermer, request: Request):
        local(request)
        if request.headers.get("x-orch-tache"):  # INV-EXEC-5, INV-HYGIENE-5 : arrêter un processus reste humain
            raise Refus(langues.t("serveur.hygiene.humain_seul"))
        return await asyncio.to_thread(hygiene.fermer_orphelin, c.pid)

    return r
