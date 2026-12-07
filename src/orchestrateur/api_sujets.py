"""Routes `/api/sujets` : tableau des sujets du palier 2 (conversation utilisateur ↔ Manager, synthèse des tâches).

Rôle : lister les cartes (`?tout=true` : toute la colonne « Fait ») et la couverture (tâches ouvertes non rattachées) ;
gestes de l'utilisateur (créer, écrire sur une carte, la déplacer, demander renommer / fusionner / écarter, première
synthèse), chacun un message au Manager ; gestes du Manager (`proposer`, `lier`, `colonne`, `reponse`, `renommer`,
`fusionner`, `ecarter`), réservés à son agent.
Frontières : aucune logique ici (`sujets.Sujets`) ; les gestes de l'utilisateur sont refusés à tout agent
par `identite_agent` (INV-IDENTITE-2) ; le rafraîchissement passe par l'événement SSE `sujets`.
Invariants portés : INV-SUJETS-2, INV-SUJETS-3, INV-SUJETS-4, INV-API-1.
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


class CorpsProposition(BaseModel):
    titre: str = Field(max_length=300)
    liens: list[str] = Field(default_factory=list, max_length=200)


class CorpsTitre(BaseModel):
    titre: str = Field(max_length=300)


class CorpsFusion(BaseModel):
    avec: str = Field(max_length=120)


class CorpsGeste(BaseModel):
    geste: str = Field(max_length=20)
    texte: str = Field("", max_length=300)
    avec: str = Field("", max_length=120)


def routes(connecteur) -> APIRouter:
    r = APIRouter(prefix="/api/sujets")
    s = sujets.Sujets(connecteur)

    def manager_seul(req: Request) -> None:
        # INV-SUJETS-3 : lier, placer, répondre sont les gestes du Manager seul ; l'utilisateur, lui, lui écrit.
        tri = str(connecteur.etat.get("tache_tri") or "")
        if not tri or req.headers.get("X-Orch-Tache", "").strip() != tri:
            raise Reserve(langues.t("serveur.sujets.manager_seul"))

    @r.get("")
    async def lister(tout: bool = False):
        return s.lister(tout)

    @r.post("")
    async def creer(c: CorpsTexte):
        return s.creer(c.texte)

    # Déclarées avant `/{ident}` : `couverture` et `synthese` ne sont pas des identifiants de carte.
    @r.get("/couverture")
    async def couverture():
        return {"taches": s.couverture()}

    @r.post("/synthese")
    async def synthese():
        return s.synthese()

    @r.post("/proposer")
    async def proposer(c: CorpsProposition, req: Request):
        manager_seul(req)
        return s.proposer(c.titre, c.liens)

    @r.get("/{ident}")
    async def lire(ident: str):
        return s.lire(ident)

    @r.post("/{ident}/message")
    async def message(ident: str, c: CorpsTexte):
        return s.message(ident, c.texte)

    @r.post("/{ident}/deplacer")
    async def deplacer(ident: str, c: CorpsColonne):
        return s.demander(ident, c.colonne)

    @r.post("/{ident}/geste")
    async def geste(ident: str, c: CorpsGeste):
        return s.geste(ident, c.geste, c.texte, c.avec)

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

    @r.post("/{ident}/renommer")
    async def renommer(ident: str, c: CorpsTitre, req: Request):
        manager_seul(req)
        return s.renommer(ident, c.titre)

    @r.post("/{ident}/fusionner")
    async def fusionner(ident: str, c: CorpsFusion, req: Request):
        manager_seul(req)
        return s.fusionner(ident, c.avec)

    @r.post("/{ident}/ecarter")
    async def ecarter(ident: str, req: Request):
        manager_seul(req)
        return s.ecarter(ident)

    return r
