"""Routes `GET|PUT /api/taches/{id}/brouillon` : brouillon du composeur d'une tâche.

Rôle : traduire HTTP en lecture et écriture de `brouillons` ; un texte vide efface (pas de DELETE : à distance, il
exigerait une confirmation de geste à risque).
Frontières : poste et appareils appairés (la garde d'`api_appareils` s'applique à tout `/api`) ; aucun agent, ni en
lecture ni en écriture : le brouillon n'est pas pour l'IA.
Invariants portés : INV-BROUILLON-1.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

from . import api_executeurs, brouillons, langues
from .api_appareils import Reserve
from .vault import Invalide


class CorpsBrouillon(BaseModel):
    texte: str


def routes(config, moteur) -> APIRouter:
    r = APIRouter(prefix="/api/taches")

    def humain(request: Request, ident: str) -> None:
        if request.headers.get("x-orch-tache") or request.headers.get(api_executeurs.ENTETE):
            raise Reserve(langues.t("serveur.brouillon.agent_refuse"))
        moteur.vault.tache(ident)  # 404 si inconnue : aucun fichier pour un identifiant imaginaire

    @r.get("/{ident}/brouillon")
    def lire(ident: str, request: Request):
        humain(request, ident)
        return brouillons.lire(config, ident)

    @r.put("/{ident}/brouillon")
    def poser(ident: str, c: CorpsBrouillon, request: Request):
        humain(request, ident)
        if len(c.texte.encode("utf-8")) > brouillons.PLAFOND:
            raise Invalide(langues.t("serveur.brouillon.trop_long", ko=brouillons.PLAFOND // 1024))
        return brouillons.ecrire(config, ident, c.texte)

    return r
