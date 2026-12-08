"""Routes `GET /api/commandes` et `POST /api/commandes/{nom}` : commandes `/` du composeur.

Rôle : traduire HTTP en appel à `commandes` ; geste humain seulement ; `?tache=` ajoute les commandes de son harnais.
Frontières : aucune logique de commande ici ; poste et appareils appairés (garde ordinaire de `/api`).
Invariants portés : INV-COMMANDES-1, INV-COMMANDES-2.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from . import api_executeurs, commandes, langues
from .api_appareils import Reserve


class CorpsCommande(BaseModel):
    source: str = Field(min_length=1, max_length=200)
    texte: str = Field(max_length=64_000)


def routes(moteur) -> APIRouter:
    r = APIRouter(prefix="/api/commandes")

    def humain(request: Request) -> None:
        if request.headers.get("x-orch-tache") or request.headers.get(api_executeurs.ENTETE):
            raise Reserve(langues.t("serveur.commandes.agent_refuse"))

    @r.get("")
    async def lister(request: Request, tache: str = ""):
        humain(request)
        # INV-COMMANDES-2 : même harnais que celui qu'affiche la tâche (le sien, sinon celui par défaut).
        harnais = str(moteur.vault.tache(tache).fm.get("harnais") or "") if tache else ""
        return commandes.lister(harnais or moteur.config.moteur.harnais_defaut)

    @r.post("/{nom}")
    async def lancer(nom: str, c: CorpsCommande, request: Request):
        humain(request)
        return commandes.executer(moteur, nom, c.source, c.texte)

    return r
