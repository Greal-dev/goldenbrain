"""Routes `/api/consignes/synchro*` : accès au dépôt de configuration, branchement du poste, passes, conflits,
historique.

Rôle : traduire HTTP en gestes de `synchro_config` / `synchro_acces` ; persister `[synchro_config]` (adresse,
interrupteur) dans `config.toml`. Frontières : routeur inclus dans celui de `api_consignes` : mêmes gardes
(poste seulement, refusé à un agent et à un appareil distant, INV-CONSIGNES-1 ; branchement ouvert à un agent local,
sans changer l'adresse enregistrée, INV-SYNCCFG-3) ; aucun jeton dans une réponse.
Invariants portés : INV-SYNCCFG-1, INV-SYNCCFG-2.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from . import consignes, langues, synchro_acces, synchro_config, synchro_registre
from .config_synchro import ADRESSE
from .vault import ErreurOrch, Invalide, NonTrouve


class Refuse(ErreurOrch):
    code = 409


class CorpsDepot(BaseModel):
    depot: str = Field(min_length=1, max_length=500)


class CorpsJeton(CorpsDepot):
    jeton: str  # INV-SYNCCFG-2 : aucune contrainte de schéma, dont l'erreur pourrait citer la valeur


class CorpsConflit(BaseModel):
    chemin: str = Field(min_length=1, max_length=2000)
    choix: str = Field(pattern="^(poste|autre)$")


class CorpsRetour(BaseModel):
    chemin: str = Field(min_length=1, max_length=2000)
    sha: str = Field(pattern="^[0-9a-f]{7,40}$")


def instance(config) -> synchro_config.Synchro:
    r = config.synchro_config
    dossier = Path(r.dossier).expanduser() if r.dossier else Path("etat") / "synchro-config"
    dossier = dossier if dossier.is_absolute() else config.donnees / dossier
    return synchro_config.Synchro(r, dossier, config.donnees / "etat" / "synchro-config.json")


def _adresse(depot: str) -> str:
    depot = depot.strip()
    if not ADRESSE.fullmatch(depot):
        raise Invalide(langues.t("serveur.synchro.adresse"))
    return depot


def _refus(e: synchro_acces.Refus) -> Refuse:
    return Refuse(langues.t(f"serveur.synchro.{e.motif}"))


def routes(config, moteur) -> APIRouter:
    s = instance(config)
    synchro_config.installer(s)  # INV-SYNCCFG-1 : point de branchement unique (`apres_ecriture`)
    gh = synchro_acces.ConnexionGh()
    r = APIRouter(prefix="/synchro")

    def regler(depot: str, actif: bool) -> None:
        config.synchro_config.depot, config.synchro_config.actif = depot, actif
        if config.chemin:
            from .api_interface import remplacer_section  # import tardif : api_interface importe l'API
            remplacer_section(config.chemin, "synchro_config", [("depot", json.dumps(depot)),
                                                                ("actif", "true" if actif else "false")],
                              garder=("dossier",))

    def public() -> dict:
        execs = getattr(getattr(moteur, "executeurs", None), "public", lambda: [])()
        return {**s.public(), "gh": bool(synchro_acces.gh()),
                "executeurs": [{"nom": x["nom"], "synchro": x.get("synchro") or {}} for x in execs]}

    @r.get("")
    async def lire():
        return await asyncio.to_thread(public)

    @r.post("")
    async def synchroniser():
        await asyncio.to_thread(s.passe, True, langues.t("serveur.synchro.demandee"))
        return await asyncio.to_thread(public)

    @r.post("/acces")
    async def acces(c: CorpsDepot):
        return await asyncio.to_thread(synchro_acces.verifier, _adresse(c.depot))

    @r.post("/jeton")
    async def jeton(c: CorpsJeton):
        try:
            return await asyncio.to_thread(synchro_acces.deposer_jeton, _adresse(c.depot), c.jeton)
        except synchro_acces.Refus as e:
            raise _refus(e) from None  # INV-SYNCCFG-2 : ni trace ni contexte qui porterait le jeton

    @r.post("/connexion-gh")
    async def connexion_gh():
        try:
            return await asyncio.to_thread(gh.lancer)
        except synchro_acces.Refus as e:
            raise _refus(e) from None

    @r.get("/connexion-gh")
    async def connexion_gh_etat():
        return dict(gh.etat)

    @r.post("/brancher")
    async def brancher(c: CorpsDepot, request: Request):
        depot = _adresse(c.depot)
        enregistre = config.synchro_config.depot.strip()
        if request.headers.get("x-orch-tache") and enregistre and depot != enregistre:  # INV-SYNCCFG-3
            raise consignes.Refus(langues.t("serveur.synchro.depot_enregistre"))
        regler(depot, True)
        try:
            await asyncio.to_thread(s.brancher)
        except (synchro_config.ErreurSynchro, OSError) as e:
            raise Refuse(langues.t("serveur.synchro.brancher_echec", erreur=str(e))) from None
        return await asyncio.to_thread(public)

    @r.post("/debrancher")
    async def debrancher():
        await asyncio.to_thread(s.debrancher)
        regler(config.synchro_config.depot, False)
        return await asyncio.to_thread(public)

    @r.get("/conflit")
    async def voir(chemin: str):
        try:
            return await asyncio.to_thread(s.voir, chemin)
        except KeyError:
            raise NonTrouve(langues.t("serveur.synchro.sans_conflit")) from None

    @r.post("/conflit")
    async def resoudre(c: CorpsConflit):
        try:
            await asyncio.to_thread(s.resoudre, c.chemin, c.choix)
        except KeyError:
            raise NonTrouve(langues.t("serveur.synchro.sans_conflit")) from None
        return await asyncio.to_thread(public)

    def depot_de(chemin: str) -> str:
        rel = synchro_registre.vers_depot(Path(chemin), s.maison(), s.dossier)
        if not rel:
            raise NonTrouve(langues.t("serveur.synchro.hors_synchro"))
        return rel

    @r.get("/versions")
    async def versions(chemin: str):
        rel = depot_de(chemin)
        return {"chemin": rel, "versions": await asyncio.to_thread(s.versions, rel)}

    @r.post("/revenir")
    async def revenir(c: CorpsRetour):
        rel = depot_de(c.chemin)
        try:
            await asyncio.to_thread(s.revenir, rel, c.sha)
        except (KeyError, ValueError, synchro_config.ErreurSynchro):
            raise Refuse(langues.t("serveur.synchro.retour_impossible")) from None
        return await asyncio.to_thread(public)

    return r
