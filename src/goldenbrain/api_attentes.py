"""Route `GET /api/attentes` : attentes en file agrégées par cause et par tâche bloquante (P7).

Rôle : servir `waits.aggregate` sur le journal de mesure (`engine.mesures`), filtré à partir d'une date
optionnelle (paramètre HTTP `depuis`). Lecture seule : rien n'est écrit, rien n'est réordonné. INV-ATTENTE-1.
Frontières : le calcul est dans `waits` ; le journal dans `compactage.Mesures`.
Invariants portés : INV-ATTENTE-1.
"""

from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException, Query

from .waits import aggregate

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def routes(config, engine) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.get("/attentes")
    async def lire(since: str = Query("", alias="depuis")):
        if since and not _DATE.match(since):
            raise HTTPException(status_code=400, detail="depuis : date attendue AAAA-MM-JJ")
        return aggregate(engine.mesures.lire(), since)

    return r
