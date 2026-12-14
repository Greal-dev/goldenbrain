"""Routes de l'onglet « Documents liés » : relevé, ouverture, lien ajouté ou retiré à la main.

Rôle : traduire HTTP en gestes de `documents` et `documents_classe` (promouvoir ou rétrograder). Frontières : aucune logique ici ; le relevé se lit comme les notes
liées (appareils appairés compris, sans lecture hors vault à distance) ; ouvrir, lier et retirer sont des gestes
humains du poste : appareil distant refusé par la garde (`api_appareils.POSTE_SEUL`), agent refusé ici (403).
Invariants portés : INV-DOCS-1, INV-API-1.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from . import api_executeurs, documents, documents_classe, langues
from .api_suppression import Interdit

PREFIXE = "/api/documents"


class CorpsOuvrir(BaseModel):
    de: str = Field(min_length=1, max_length=500)
    chemin: str = Field(min_length=1, max_length=4000)


class CorpsLien(BaseModel):
    tache: str = Field(min_length=1, max_length=500)
    chemin: str = Field(min_length=1, max_length=4000)


class CorpsSection(CorpsLien):
    section: Literal["importants", "autres"]


def _humain(request: Request) -> None:
    # INV-DOCS-1 : ouvrir un fichier du poste, lier ou délier sont des gestes humains ; un agent reçoit 403.
    if request.headers.get("x-orch-tache") or request.headers.get(api_executeurs.ENTETE):
        raise Interdit(langues.t("serveur.documents.agent_refuse"))


def routes(config, moteur) -> APIRouter:
    r = APIRouter()

    @r.get(PREFIXE)
    def lire(de: str, request: Request):
        return documents_classe.report(moteur, de, api_executeurs.distante(config, request))

    @r.post(PREFIXE + "/ouvrir")
    def ouvrir(c: CorpsOuvrir, request: Request):
        _humain(request)
        return documents.ouvrir(moteur, c.de, c.chemin)

    @r.post(PREFIXE + "/lier")
    def lier(c: CorpsLien, request: Request):
        _humain(request)
        return documents.lier(moteur, c.tache, c.chemin)

    @r.post(PREFIXE + "/retirer")
    def retirer(c: CorpsLien, request: Request):
        _humain(request)
        return documents.retirer(moteur, c.tache, c.chemin)

    @r.post(PREFIXE + "/classer")
    def set_section(c: CorpsSection, request: Request):
        _humain(request)
        return documents_classe.classify(moteur, c.tache, c.chemin, c.section)

    return r
