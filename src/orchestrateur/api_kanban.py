"""Routes `/api/kanban` : tableau 4 colonnes et journal simplifié d'une tâche (palier 2).

Rôle : exposer `GET /api/kanban` et `GET /api/kanban/taches/{ident}` en lecture seule.
Frontières : aucune logique métier ici (`kanban.py`) ; les changements de statut passent par
`POST /api/taches/{ident}/statut` et les échanges par `POST /api/manager/message`.
Invariants portés : INV-PALIER-2, INV-VAULT-3.
"""

from __future__ import annotations

from fastapi import APIRouter

from . import kanban


def routes(config, moteur, harnais_de, connecteur) -> APIRouter:
    r = APIRouter(prefix="/api/kanban")

    @r.get("")
    async def lister(limite_terminees: int = kanban.LIMITE_TERMINEES_DEFAUT):
        tache_tri = str(connecteur.etat.get("tache_tri") or "")
        return kanban.tableau(moteur, tache_tri=tache_tri, limite_terminees=limite_terminees)

    @r.get("/taches/{ident}")
    async def lire(ident: str):
        return await kanban.detail_tache(config, moteur, harnais_de, ident)

    return r
