"""Routes `/api/prudence` (niveau de liberté des agents) et `/api/dossier-travail` (dossier d'un projet).

Rôle : traduire HTTP en lecture et écriture de `[prudence]` (`config.toml`) et de la clé `depot:` d'un `contexte.md`.
Frontières : réservé au poste (`api_appareils.POSTE_SEUL`) ; toute écriture refusée à un agent (en-tête de tâche ou
jeton d'exécuteur) ; la règle vit dans `prudence` et `depot`.
Invariants portés : INV-PRUDENCE-1, INV-DEPOT-3.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from . import api_executeurs, depot, langues, prudence
from .api_appareils import Reserve
from .api_simultanes import ecrire_cles
from .vault import Invalide


class CorpsPrudence(BaseModel):
    niveau: str


class CorpsDossier(BaseModel):
    conteneur: str = Field(min_length=1, max_length=500)
    dossier: str = Field("", max_length=1000)  # "" : retirer
    confirmer: bool = False


def routes(config, moteur) -> APIRouter:
    r = APIRouter()

    def geste_humain(request: Request) -> None:
        # INV-PRUDENCE-1 : un agent ne relâche jamais la prudence ni ne déplace son propre dossier de travail.
        if api_executeurs.distante(config, request) or request.headers.get("x-orch-tache") \
                or request.headers.get(api_executeurs.ENTETE):
            raise Reserve(langues.t("serveur.prudence.poste_seul"))

    def etat() -> dict:
        return prudence.vue(config.prudence.niveau, config.harnais, list(moteur.registre))

    @r.get("/api/prudence")
    def lire():
        return etat()

    @r.put("/api/prudence")
    def regler(c: CorpsPrudence, request: Request):
        geste_humain(request)
        try:
            nouveau = prudence.ConfigPrudence(c.niveau)
        except ValueError as e:
            raise Invalide(str(e)) from e
        if config.chemin:
            ecrire_cles(config.chemin, "prudence", {"niveau": nouveau.niveau})
        config.prudence = nouveau  # lu au prochain tour, sans redémarrage
        return etat()

    @r.get("/api/dossier-travail")
    def lire_dossier(conteneur: str):
        return depot.vue_conteneur(moteur.vault, conteneur)

    @r.put("/api/dossier-travail")
    def poser_dossier(c: CorpsDossier, request: Request):
        geste_humain(request)
        if attente := depot.poser(moteur.vault, c.conteneur, c.dossier, c.confirmer):
            return {**depot.vue_conteneur(moteur.vault, c.conteneur), **attente}
        moteur.publier("arbre")
        return depot.vue_conteneur(moteur.vault, c.conteneur)

    return r
