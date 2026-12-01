"""Routes `/api/consignes` : inventaire des consignes et des skills, lecture, écriture, « Optimiser par IA ».

Rôle : traduire HTTP en gestes de `consignes` ; « Optimiser » crée et lance une tâche par le moteur, dans le
conteneur réglé (`[consignes] conteneur`, à défaut l'arrivée). Frontières : aucune décision de fichier ici ;
routes réservées au poste (`api_appareils.POSTE_SEUL`) et refusées à tout agent (en-tête de tâche ou jeton
d'exécuteur), lecture comprise : un fichier de consignes peut citer des chemins et des usages personnels.
Invariants portés : INV-CONSIGNES-1, INV-EXEC-5.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from . import api_executeurs, consignes, langues


class CorpsFichier(BaseModel):
    chemin: str = Field(min_length=1, max_length=2000)
    texte: str


class CorpsOptimiser(BaseModel):
    chemin: str = Field(min_length=1, max_length=2000)


def routes(config, moteur) -> APIRouter:
    def humain(request: Request) -> None:
        # INV-CONSIGNES-1, INV-EXEC-5 : un agent ne relit ni ne réécrit les consignes qui le gouvernent.
        if (request.headers.get("x-orch-tache") or request.headers.get(api_executeurs.ENTETE)
                or api_executeurs.distante(config, request)):
            raise consignes.Refus(langues.t("serveur.consignes.humain_seul"))

    r = APIRouter(prefix="/api/consignes", dependencies=[Depends(humain)])
    vault = moteur.vault

    @r.get("")
    async def inventaire():
        return await asyncio.to_thread(consignes.inventaire, vault)

    @r.get("/fichier")
    async def lire(chemin: str):
        return await asyncio.to_thread(consignes.lire, vault, chemin)

    @r.put("/fichier")
    async def ecrire(c: CorpsFichier):
        return await asyncio.to_thread(consignes.ecrire, vault, c.chemin, c.texte, config.donnees)

    @r.post("/optimiser", status_code=201)
    async def optimiser(c: CorpsOptimiser):
        o = await asyncio.to_thread(consignes.optimisation, vault, c.chemin)
        ident = moteur.creer(o["titre"], o["description"], config.consignes_conteneur or None,
                             lancer=True, mission=o["mission"])
        return {"id": ident, "titre": o["titre"]}

    return r
