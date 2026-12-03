"""Routes « Transformer en projet » et « Transformer en tâche ».

Rôle : traduire HTTP en `conversion.en_projet` / `conversion.en_tache`.
Frontières : aucune logique ici ; les refus (409) viennent du domaine, un doublon de nom rend `existant` comme
la création d'un projet (INV-ARBRE-4).
Invariants portés : INV-CONVERSION-1.
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from . import conversion, transformations


class CorpsEnTache(BaseModel):
    conteneur: str


def routes(moteur, tache) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.post("/taches/{ident}/en-projet")
    async def en_projet(ident: str):
        try:
            rel = conversion.en_projet(moteur, ident)
        except transformations.ExisteDeja as e:
            return JSONResponse({"detail": str(e), "existant": e.rel}, status_code=409)
        return {"conteneur": rel, "tache": tache(ident)}

    @r.post("/conteneurs/en-tache")
    async def en_tache(c: CorpsEnTache):
        return {"tache": tache(conversion.en_tache(moteur, c.conteneur))}

    return r
