"""Routes du développement en tâche unique : réglage d'un projet, aperçu, mutualisation, « Défaire », fiche archivée.

Rôle : traduire HTTP en appels à `tache_unique` et `mutualisation` ; `lire` sert `GET /api/taches/{id}` d'une
fiche archivée (lecture seule) quand l'index ne la connaît plus.
Frontières : aucune logique de vault ici ; refuse tout geste d'un agent (en-tête de sa tâche ou jeton
d'exécuteur) ou d'un appareil distant.
Invariants portés : INV-EXEC-5 (activer, mutualiser, défaire : geste humain au poste, 403 sinon),
INV-UNIQUE-1, INV-UNIQUE-2 (`orch lire` d'une fiche archivée).
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request
from pydantic import BaseModel

from . import api_executeurs, langues, mutualisation, tache_unique
from .vault import ErreurOrch, NonTrouve


class Interdit(ErreurOrch):
    code = 403


class CorpsReglage(BaseModel):
    conteneur: str
    mode: str


class CorpsPerimetre(BaseModel):
    conteneur: str


def lire(vault, tache, ident: str) -> dict:
    """Vue d'une tâche ; à défaut, vue en lecture seule de sa fiche archivée (INV-UNIQUE-2)."""
    try:
        return tache(ident)
    except NonTrouve:
        if (t := vault.archivee(ident)) is None:
            raise
    return {"id": t.id, "chemin": str(t.chemin), "titre": t.titre, "conteneur": t.conteneur, "archivee": True,
            "fil_ariane": [vault.conteneur(t.conteneur).titre if t.conteneur in vault.index()[1] else t.conteneur,
                           langues.t("serveur.unique.archives")],
            "statut": t.statut, "etat_execution": "inactif", "executant": "ia", "parent": None, "enfants": [],
            "frontmatter": t.fm, "fiche": t.fiche, "etiquettes": [], "notes": []}


def routes(config, moteur) -> APIRouter:
    r = APIRouter(prefix="/api/developpement")

    def _humain(request: Request) -> None:
        # INV-EXEC-5 : changer la structure d'un projet est un geste humain, au poste.
        if (request.headers.get("x-orch-tache") or request.headers.get(api_executeurs.ENTETE)
                or api_executeurs.distante(config, request)):
            raise Interdit(langues.t("serveur.unique.humain_seul"))

    @r.get("")
    async def lire_reglage(conteneur: str):
        return await asyncio.to_thread(tache_unique.vue, moteur, conteneur)

    @r.post("/reglage")
    async def regler(c: CorpsReglage, request: Request):
        _humain(request)
        return tache_unique.regler(moteur, c.conteneur, c.mode)

    @r.get("/mutualisation")
    async def apercu(conteneur: str):
        return await asyncio.to_thread(mutualisation.apercu, moteur, conteneur)

    @r.post("/mutualisation")
    async def mutualiser(c: CorpsPerimetre, request: Request):
        _humain(request)
        return mutualisation.mutualiser(moteur, c.conteneur)

    @r.post("/mutualisation/defaire")
    async def defaire(c: CorpsPerimetre, request: Request):
        _humain(request)
        return mutualisation.defaire(moteur, c.conteneur)

    return r
