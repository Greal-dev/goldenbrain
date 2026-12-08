"""Routes de la page « Décisions » : liste des décisions en attente et gestes par lot.

Rôle : traduire HTTP en appels à `decisions` (lecture des journaux hors de la boucle d'événements).
Les gestes à l'unité réutilisent les routes existantes (valider, renvoyer, messages, temps,
propositions) : aucun second chemin d'écriture.
Frontières : aucune logique de décision ici.
Invariants portés : INV-DECISIONS-1 (lots exécutés geste par geste, un refus n'arrête pas le lot).
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from . import accords, api_executeurs, decisions, evitable, langues, scan
from .api_appareils import Reserve


class CorpsValidations(BaseModel):
    taches: list[str]


class CorpsDocumenter(BaseModel):
    tache: str


class CorpsFermetures(BaseModel):
    numeros: list[int]


class CorpsEvitable(BaseModel):
    actif: bool | None = None
    seuil: int | None = None


class ChoixAgent(BaseModel):
    id: str
    action: str
    tache: str = ""


class CorpsAgents(BaseModel):
    choix: list[ChoixAgent]


class CorpsAccord(BaseModel):
    id: str
    accord: bool


def routes(moteur) -> APIRouter:
    r = APIRouter(prefix="/api/decisions")

    @r.get("")
    async def lister():
        return await asyncio.to_thread(decisions.rassembler, moteur)

    @r.get("/evitable")
    async def evitable_lire():
        return evitable.lire(moteur.config.donnees)

    @r.put("/evitable")
    async def evitable_regler(c: CorpsEvitable):
        # INV-EVITABLE-1 : réglage de la pastille, sans effet sur le vault.
        return evitable.regler(moteur.config.donnees, c.actif, c.seuil)

    @r.post("/valider")
    async def valider(c: CorpsValidations):
        res = decisions.valider_lot(moteur, c.taches)
        moteur.publier("arbre")
        return res

    @r.post("/documenter", status_code=202)
    async def documenter(c: CorpsDocumenter):
        return {"etat_execution": decisions.documenter(moteur, c.tache)}

    @r.post("/fermer")
    async def fermer(c: CorpsFermetures):
        return decisions.fermer_lot(moteur, c.numeros)

    @r.post("/scan")
    async def scanner():
        # INV-SCAN-1 : le scan dépose des propositions en attente ; rien n'est appliqué ici.
        return await asyncio.to_thread(scan.scanner, moteur)

    @r.post("/agents")
    async def agents(c: CorpsAgents):
        # INV-AGENTSCC-1 : rattacher, créer ou ignorer, sur le geste de l'utilisateur, un par un.
        return await asyncio.to_thread(moteur.agents_cc.appliquer, [x.model_dump() for x in c.choix])

    @r.post("/accords")
    async def accord(c: CorpsAccord, request: Request):
        # INV-CONN-4 : seule la personne, sur le poste, accorde ; un agent (ou un exécuteur, ou un appareil distant) n'y répond jamais.
        if (api_executeurs.distante(moteur.config, request) or request.headers.get("x-orch-tache")
                or request.headers.get(api_executeurs.ENTETE)):
            raise Reserve(langues.t("serveur.decisions.accord_poste_seul"))
        if not await asyncio.to_thread(accords.repondre, moteur.config.donnees, c.id, c.accord):
            raise HTTPException(404, langues.t("serveur.decisions.accord_introuvable"))
        moteur.publier("arbre")
        return {"ok": True}

    return r
