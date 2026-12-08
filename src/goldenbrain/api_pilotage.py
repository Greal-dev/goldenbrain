"""Routes du chat de projet : `/api/pilotage` (conversation d'un nœud de l'arbre).

Rôle : trouver la tâche de pilotage d'un nœud ; au premier message, la créer puis soumettre le
message par le moteur (même chemin que toute tâche) ; ouvrir cette conversation dans l'interface native.
Frontières : la logique vit dans `pilotage.py` ; la suite de la conversation passe par les routes
ordinaires d'une tâche (`/api/taches/{id}/…`).
Invariants portés : INV-PILOTAGE-1 (créée au premier message, jamais à la lecture), INV-NATIF-1
(interface native d'un projet : geste humain au poste, mêmes garde-fous que pour une tâche).
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

from . import api_executeurs, langues, pilotage
from .vault import ErreurOrch, Invalide


class Reserve(ErreurOrch):
    code = 403


class CorpsNatif(BaseModel):
    noeud: str


class CorpsPilotage(BaseModel):
    noeud: str
    texte: str
    harnais: str | None = None
    modele: str | None = None


def routes(moteur, config) -> APIRouter:
    r = APIRouter()

    @r.get("/api/pilotage")
    async def lire(noeud: str):
        return {"noeud": noeud, "tache": pilotage.trouver(moteur.vault, noeud)}

    @r.post("/api/pilotage", status_code=202)
    async def ecrire(c: CorpsPilotage):
        if not c.texte.strip():
            raise Invalide(langues.t("serveur.api_pilotage.message_vide"))
        ident = pilotage.ouvrir(moteur, c.noeud)
        return {"tache": ident,
                "etat_execution": moteur.soumettre(ident, c.texte, harnais=c.harnais, modele=c.modele, humain=True)}

    @r.post("/api/pilotage/natif")
    async def natif(c: CorpsNatif, request: Request):
        # INV-EXEC-5 : ouvrir un terminal est un geste humain, au poste (ni agent, ni exécuteur, ni appareil distant).
        if (request.headers.get("x-orch-tache") or request.headers.get(api_executeurs.ENTETE)
                or api_executeurs.distante(config, request)):
            raise Reserve(langues.t("serveur.api_pilotage.poste_seul"))
        return moteur.natif.ouvrir(pilotage.ouvrir(moteur, c.noeud))  # INV-NATIF-1

    return r
