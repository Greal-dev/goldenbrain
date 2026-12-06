"""Routes des connecteurs : inventaire, sonde, choix des connecteurs d'une tâche.

Rôle : traduire HTTP en gestes de `connecteurs` ; écrire la clé `connecteurs:` d'une fiche ; effacer
à la création les fichiers de tour laissés par un arrêt brutal.
Frontières : aucune lecture de configuration d'assistant ici ; routes réservées au poste
(`api_appareils.POSTE_SEUL`) et refusées à tout agent, lecture comprise : l'inventaire dit les accès
dont dispose la personne.
Invariants portés : INV-CONN-1, INV-VERROU-1, INV-VAULT-1.
"""

from __future__ import annotations

import asyncio

import yaml
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from . import api_executeurs, connecteurs, fiches, langues
from .api_appareils import Reserve
from .harnais import mcp_tour
from .vault import Invalide, NonTrouve


def _reecrivable(texte: str, noms: list[str]) -> bool:
    """INV-VAULT-1 : l'écriture ne change que `connecteurs:` et laisse un en-tête lisible.

    Une liste saisie à la main et coupée (ligne vide, commentaire) laisserait des éléments
    orphelins : mieux vaut refuser que déplacer ou casser ce que la personne a écrit.
    """
    nouveau = fiches.modifier_cles(texte, {"connecteurs": noms or None})
    try:
        avant, apres = (yaml.safe_load("".join(fiches.decouper(t)[0] or [])) or {} for t in (texte, nouveau))
    except yaml.YAMLError:
        return False
    if not isinstance(avant, dict) or not isinstance(apres, dict) or apres.get("connecteurs", []) != noms:
        return False
    return {k: v for k, v in avant.items() if k != "connecteurs"} == {k: v for k, v in apres.items() if k != "connecteurs"}


class CorpsTester(BaseModel):
    harnais: str = Field(min_length=1, max_length=40)
    nom: str = Field(min_length=1, max_length=200)


class CorpsChoix(BaseModel):
    connecteurs: list[str] = Field(max_length=50)
    forcer: bool = False


def routes(config, moteur, tache) -> APIRouter:
    mcp_tour.purger(config.donnees / "etat")  # INV-CONN-1

    def humain(request: Request) -> None:
        # INV-CONN-1 : un agent ne se donne pas des accès et n'inventorie pas ceux de la personne.
        if (request.headers.get("x-orch-tache") or request.headers.get(api_executeurs.ENTETE)
                or api_executeurs.distante(config, request)):
            raise Reserve(langues.t("serveur.connecteurs.humain_seul"))

    r = APIRouter(dependencies=[Depends(humain)])

    @r.get("/api/connecteurs")
    async def inventaire():
        return await asyncio.to_thread(connecteurs.inventaire, connecteurs.maison(), config)

    @r.post("/api/connecteurs/tester")
    async def tester(c: CorpsTester):
        fait = await asyncio.to_thread(connecteurs.tester, c.harnais, c.nom, connecteurs.maison())
        if fait is None:
            raise NonTrouve(langues.t("serveur.connecteurs.inconnu"))
        return fait

    @r.put("/api/taches/{ident}/connecteurs")
    async def choisir(ident: str, c: CorpsChoix):
        fiche = moteur.vault.tache(ident)
        moteur.demi_verrou(ident, c.forcer, seule=True)  # INV-VERROU-1 : le tour en cours garde sa sélection
        if any(len(n) > 200 or not n.strip().isprintable() for n in c.connecteurs):
            raise Invalide(langues.t("serveur.connecteurs.nom_invalide"))
        noms = connecteurs.demandes({"connecteurs": c.connecteurs})
        if not _reecrivable(fiches.lire(fiche.chemin), noms):
            raise Invalide(langues.t("serveur.connecteurs.fiche_a_corriger"))
        moteur.vault.modifier(ident, {"connecteurs": noms or None})  # INV-VAULT-1
        moteur.publier("arbre")
        return tache(ident)

    return r
