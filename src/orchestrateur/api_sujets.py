"""Routes `/api/sujets` : tableau des sujets du palier 2 (conversation utilisateur ↔ Manager).

Rôle : lister les cartes ; gestes de l'utilisateur (créer, écrire sur une carte, la déplacer), chacun un
message au Manager ; gestes du Manager (`lier`, `colonne`, `reponse`), réservés à son agent.
Frontières : aucune logique ici (`sujets.Sujets`) ; les gestes de l'utilisateur sont refusés à tout agent
par `identite_agent` (INV-IDENTITE-2) ; le rafraîchissement passe par l'événement SSE `sujets`.
Invariants portés : INV-SUJETS-2, INV-SUJETS-3, INV-API-1.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from . import langues, sujets
from .identite_agent import Reserve


class CorpsTexte(BaseModel):
    texte: str = Field(max_length=8000)


class CorpsColonne(BaseModel):
    colonne: str = Field(max_length=20)


class CorpsLien(BaseModel):
    cible: str = Field(max_length=300)
    retirer: bool = False


class CorpsReponse(BaseModel):
    texte: str = Field(max_length=8000)
    colonne: str | None = Field(None, max_length=20)


def routes(connecteur) -> APIRouter:
    r = APIRouter(prefix="/api/sujets")
    s = sujets.Sujets(connecteur)

    def manager_seul(req: Request) -> None:
        # INV-SUJETS-3 : lier, placer, répondre sont les gestes du Manager seul ; l'utilisateur, lui, lui écrit.
        tri = str(connecteur.etat.get("tache_tri") or "")
        if not tri or req.headers.get("X-Orch-Tache", "").strip() != tri:
            raise Reserve(langues.t("serveur.sujets.manager_seul"))

    @r.get("")
    async def lister():
        return s.lister()

    @r.post("")
    async def creer(c: CorpsTexte):
        return s.creer(c.texte)

    @r.get("/{ident}")
    async def lire(ident: str):
        return s.lire(ident)

    @r.post("/{ident}/message")
    async def message(ident: str, c: CorpsTexte):
        return s.message(ident, c.texte)

    @r.post("/{ident}/deplacer")
    async def deplacer(ident: str, c: CorpsColonne):
        return s.demander(ident, c.colonne)

    @r.post("/{ident}/lier")
    async def lier(ident: str, c: CorpsLien, req: Request):
        manager_seul(req)
        return s.lier(ident, c.cible, c.retirer)

    @r.post("/{ident}/colonne")
    async def colonne(ident: str, c: CorpsColonne, req: Request):
        manager_seul(req)
        return s.placer(ident, c.colonne)

    @r.post("/{ident}/reponse")
    async def reponse(ident: str, c: CorpsReponse, req: Request):
        manager_seul(req)
        return s.repondre(ident, c.texte, c.colonne)

    return r
