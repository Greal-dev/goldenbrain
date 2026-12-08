"""Routes `/api/consignes` : inventaire des consignes et des skills, lecture, écriture, « Optimiser par IA ».

Rôle : traduire HTTP en gestes de `consignes` ; « Optimiser » crée et lance une tâche par le moteur, dans le
conteneur réglé (`[consignes] conteneur`, à défaut l'arrivée). Frontières : aucune décision de fichier ici ;
routes réservées au poste (`api_appareils.POSTE_SEUL`) et refusées à tout agent (en-tête de tâche ou jeton
d'exécuteur), lecture comprise — sauf le branchement par un agent local (INV-SYNCCFG-3) : un fichier de consignes peut citer des chemins et des usages personnels.
La synchronisation entre postes (`api_synchro`) est incluse sous ce routeur, donc sous les mêmes gardes ;
une écriture réussie la déclenche (`synchro_config.apres_ecriture`).
Invariants portés : INV-CONSIGNES-1, INV-EXEC-5, INV-SYNCCFG-1, INV-SYNCCFG-3.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from . import api_executeurs, api_synchro, consignes, langues, synchro_config

boucle_synchro = synchro_config.boucle  # INV-SYNCCFG-1 : planificateur de fond, lancé avec le serveur
# INV-SYNCCFG-3 : seules routes de synchronisation ouvertes à un agent local (ni jeton, ni conflit, ni fichier).
AGENT_SYNCHRO = frozenset(f"/api/consignes/synchro{s}" for s in ("", "/acces", "/brancher", "/debrancher"))


class CorpsFichier(BaseModel):
    chemin: str = Field(min_length=1, max_length=2000)
    texte: str


class CorpsOptimiser(BaseModel):
    chemin: str = Field(min_length=1, max_length=2000)


def routes(config, moteur) -> APIRouter:
    def humain(request: Request) -> None:
        # INV-CONSIGNES-1, INV-EXEC-5 : un agent ne relit ni ne réécrit les consignes qui le gouvernent ;
        # INV-SYNCCFG-3 : un agent local peut lire l'état, synchroniser, vérifier l'accès, brancher, débrancher.
        if (request.headers.get("x-orch-tache") and request.url.path in AGENT_SYNCHRO
                and not request.headers.get(api_executeurs.ENTETE) and not api_executeurs.distante(config, request)):
            return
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
        fait = await asyncio.to_thread(consignes.ecrire, vault, c.chemin, c.texte, config.donnees)
        synchro_config.apres_ecriture(langues.t("serveur.synchro.ecriture", fichier=fait["rel"]))
        return fait

    @r.post("/optimiser", status_code=201)
    async def optimiser(c: CorpsOptimiser):
        o = await asyncio.to_thread(consignes.optimisation, vault, c.chemin)
        ident = moteur.creer(o["titre"], o["description"], config.consignes_conteneur or None,
                             lancer=True, mission=o["mission"])
        return {"id": ident, "titre": o["titre"]}

    r.include_router(api_synchro.routes(config, moteur))
    return r
