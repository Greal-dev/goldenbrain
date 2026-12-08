"""Routes « Marquer urgente » et « Détacher » : `POST /api/taches/{id}/urgente` et `/urgente/detacher`.

Rôle : traduire HTTP en `urgence.marquer` / `urgence.detacher`, puis publier `arbre` (le bandeau relit l'état par le SSE).
Frontières : geste réservé à l'humain, refusé (403) à un agent (`X-Orch-Tache`) ou à un exécuteur (jeton) ;
un POST et non un DELETE, pour que « Détacher » reste possible depuis le téléphone (INV-DISTANT-7).
Invariants portés : INV-URGENT-1.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from . import api_executeurs, langues, urgence


def routes(moteur, tache) -> APIRouter:
    r = APIRouter(prefix="/api/taches/{ident}/urgente")

    def refus(request: Request):
        if request.headers.get("x-orch-tache") or request.headers.get(api_executeurs.ENTETE):  # INV-URGENT-1
            return JSONResponse({"detail": langues.t("serveur.urgence.humain_seul")}, status_code=403)
        return None

    @r.post("")
    async def marquer(ident: str, request: Request):
        if (non := refus(request)):
            return non
        urgence.marquer(moteur.vault, ident)
        moteur.publier("arbre")
        return tache(ident)

    @r.post("/detacher")
    async def detacher(ident: str, request: Request):
        if (non := refus(request)):
            return non
        urgence.detacher(moteur.vault, ident)
        moteur.publier("arbre")
        return tache(ident)

    return r
