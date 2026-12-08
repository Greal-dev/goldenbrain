"""Routes du temps : vue « Aujourd'hui » et pose d'échéance / priorité d'une tâche.

Rôle : corps de `POST /taches` (qui porte aussi le temps, hors d'`api.py`, plafonné à 500 lignes) ;
traduire HTTP en appels à `temps.py` et `Vault.poser_temps` ; poser le but d'une tâche (`buts.poser`).
Frontières : aucune logique de date ici ; la garde INV-API-1 reste celle d'`api.py`.
Invariants portés : INV-TEMPS-1 (écriture stricte via `temps.valider`), INV-VAULT-1 (par `Vault`), INV-BUT-1, INV-BUT-3.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

from . import buts, langues, temps
from .vault import Conflit, Vault


class CorpsGroupe(BaseModel):
    nom: str
    dans: str  # id du conteneur sous lequel le projet naît (ou dossier de projets : alors `prefixe`)
    prefixe: str = ""  # code de casquette : projet créé dans un dossier non-conteneur de la racine (« Projets/C5-… »)


class CorpsTache(BaseModel):
    titre: str
    description: str = ""
    de: str | None = None  # tâche de l'agent qui crée : la description devient obligatoire
    conteneur: str | None = None
    parent: str | None = None
    lancer: bool = False
    mission: str = ""  # consigne du premier tour quand `lancer` (sinon la description)
    but: str = ""  # INV-BUT-1 : but et critère d'achèvement de la séance, une ligne (`but:` de la fiche)
    executant: str | None = None  # INV-EXECUTANT-1 : « humain » pose la tâche « Moi » dès la création (geste de l'interface)
    harnais: str | None = None
    modele: str | None = None
    echeance: str | None = None
    priorite: str | None = None
    forcer: bool = False  # INV-RAPPROCHEMENT-1 : créer malgré une tâche proche ; interface : aussi malgré un parent plein
    hors_rangement: bool = False  # INV-PLAFOND-1 : pour un agent, la seule dérogation au plafond / à la nature
    genre: str | None = None  # nature de la tâche (INV-NATURE-1) ; absente : déduite du titre
    etiquettes: list[str] = []  # INV-ETIQUETTE-1 : posées à la création (un agent : existantes seulement)
    groupe: str | None = None  # titre d'un regroupement à créer sous le parent pour y ranger la tâche (INV-PLAFOND-1)
    nouveau_groupe: CorpsGroupe | None = None  # projet à créer d'abord, où la tâche se range


class CorpsBut(BaseModel):
    but: str = ""  # vide = retire


class CorpsTemps(BaseModel):
    # Absent = inchangé ; chaîne vide = retire la clé.
    echeance: str | None = None
    priorite: str | None = None


def routes(vault: Vault, publier, tache, humain=None) -> APIRouter:  # humain : ids en « Action humaine nécessaire » (INV-MAIN-4)
    r = APIRouter(prefix="/api")

    @r.get("/aujourdhui")
    async def aujourdhui():
        return temps.aujourdhui(vault, humain() if humain else None)

    @r.post("/taches/{ident}/temps")
    async def poser(ident: str, c: CorpsTemps):
        temps.poser(vault, ident, c.echeance, c.priorite)
        publier("arbre")
        return tache(ident)

    @r.post("/taches/{ident}/but")
    async def poser_but(ident: str, c: CorpsBut):
        buts.poser(vault, ident, c.but)  # INV-BUT-1 : édité depuis la fiche
        return tache(ident)

    @r.post("/taches/{ident}/but/verifie")
    async def confirmer_but(ident: str, req: Request):
        if req.headers.get("X-Orch-Tache", "").strip():  # INV-BUT-3 : seul l'utilisateur confirme un but, jamais un agent
            raise Conflit(langues.t("serveur.but.agent"))
        buts.confirmer(vault, ident)
        publier("arbre")
        return tache(ident)

    return r
