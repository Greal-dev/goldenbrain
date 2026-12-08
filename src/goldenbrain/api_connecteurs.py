"""Routes des connecteurs : inventaire, sonde, registre GoldenBrain, choix des connecteurs d'une tâche.

Rôle : traduire HTTP en gestes de `connecteurs` et `connecteurs_registre` (déclarer, modifier, retirer
un connecteur, avec aperçu intégral et confirmation ; lister les outils d'un connecteur stdio déclaré) ;
écrire la clé `connecteurs:` d'une fiche, après confirmation de l'alerte de combinaison ; effacer à la création les fichiers de tour laissés par un arrêt brutal et achever une écriture du registre interrompue.
Frontières : aucune lecture de configuration d'assistant ici ; routes réservées au poste
(`api_appareils.POSTE_SEUL`) et refusées à tout agent, lecture comprise : l'inventaire dit les accès
dont dispose la personne. Une valeur de secret entre par le corps d'une requête et va au coffre ;
aucune réponse ne la rend, aucun message ne la cite.
Invariants portés : INV-CONN-1, INV-CONN-2, INV-CONN-3, INV-CONN-5, INV-VERROU-1, INV-VAULT-1.
"""

from __future__ import annotations

import asyncio
import logging

import yaml
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from . import api_executeurs, connecteurs, connecteurs_classement as classement, fiches, langues, prudence
from . import connecteurs_combinaison as combinaison
from . import connecteurs_registre as registre
from . import connecteurs_sonde as sonde
from . import connecteurs_sources as sources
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


class CorpsSecret(BaseModel):
    cle: str = Field(min_length=1, max_length=40)
    valeur: str = Field("", max_length=8192, repr=False)  # saisie une fois ; vide = on garde celle du coffre


class CorpsDeclare(BaseModel):
    nom: str = Field("", max_length=40)
    transport: str = Field("", max_length=10)
    commande: str = Field("", max_length=500)
    arguments: list[str] = Field(default_factory=list, max_length=50)
    url: str = Field("", max_length=2000)
    secrets: list[CorpsSecret] = Field(default_factory=list, max_length=10)
    confirmation: str = Field("", max_length=4000)  # l'aperçu exact que la personne a lu et confirmé


def _entree(c: CorpsDeclare, nom: str) -> registre.Entree:
    return registre.valider({"nom": nom, "transport": c.transport, "commande": c.commande,
                             "arguments": c.arguments, "url": c.url, "secrets": [s.cle for s in c.secrets]})


class CorpsClasse(BaseModel):
    outil: str = Field(min_length=1, max_length=64)
    classe: str = Field(min_length=1, max_length=10)  # lecture | ecriture ; contrôlé par le registre


class CorpsChoix(BaseModel):
    connecteurs: list[str] = Field(max_length=50)
    forcer: bool = False
    confirmer_combinaison: bool = False  # INV-CONN-5 : la personne a lu l'alerte de ce choix


class CorpsAlerte(BaseModel):
    connecteurs: list[str] = Field(max_length=50)


def routes(config, moteur, tache) -> APIRouter:
    mcp_tour.purger(config.donnees / "etat")  # INV-CONN-1
    try:
        if registre.dossier_prive(config.donnees):  # INV-CONN-2 : droits trop larges corrigés, signalés
            logging.getLogger(__name__).warning("dossier des secrets des connecteurs : droits corrigés en 0700")
        registre.reprise(config.donnees)  # INV-CONN-2 : un arrêt en pleine écriture ne laisse ni demi-état ni secret orphelin
    except OSError:
        logging.getLogger(__name__).warning("registre des connecteurs : reprise inachevée")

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
        fait = await asyncio.to_thread(connecteurs.tester, c.harnais, c.nom, connecteurs.maison(), config.donnees)
        if fait is None:
            raise NonTrouve(langues.t("serveur.connecteurs.inconnu"))
        return fait

    def vue(e: registre.Entree) -> dict:
        """Une entrée du registre pour l'écran : la déclaration en entier et l'état de ses secrets, aucune valeur."""
        secrets = [registre.etat_secret(config.donnees, e.nom, c) for c in e.secrets]
        return {"nom": e.nom, "transport": e.transport, "commande": e.commande, "arguments": e.arguments,
                "url": e.url, "apercu": registre.apercu(e), "secrets": secrets, "classement": dict(e.surcharges),
                "pret": all(s["secret_present"] for s in secrets)}

    def enregistrer(c: CorpsDeclare, nom: str, creation: bool) -> dict:
        e = _entree(c, nom)
        if c.confirmation != registre.apercu(e):  # INV-CONN-2 : rien ne s'enregistre sans l'aperçu confirmé
            raise Invalide(langues.t("serveur.connecteurs.confirmation_requise"))
        if creation and any(d.nom == nom for a in sources.ASSISTANTS
                            for d in sources.declarations(connecteurs.maison(), a)):
            raise Invalide(langues.t("serveur.connecteurs.nom_pris_assistant"))
        registre.enregistrer(config.donnees, e, {s.cle: s.valeur for s in c.secrets}, creation)
        return vue(e)

    @r.get("/api/connecteurs/declares")
    async def declares():
        return {"connecteurs": [vue(e) for e in await asyncio.to_thread(registre.lire, config.donnees)]}

    @r.post("/api/connecteurs/apercu")
    async def apercu(c: CorpsDeclare):
        return {"apercu": registre.apercu(_entree(c, c.nom))}

    @r.post("/api/connecteurs/declares")
    async def declarer(c: CorpsDeclare):
        return await asyncio.to_thread(enregistrer, c, c.nom, True)

    @r.put("/api/connecteurs/declares/{nom}")
    async def modifier(nom: str, c: CorpsDeclare):
        return await asyncio.to_thread(enregistrer, c, nom, False)

    @r.put("/api/connecteurs/declares/{nom}/classement")
    async def classer(nom: str, c: CorpsClasse):
        """INV-CONN-3 : le classement d'un outil se pose à l'écran, par la personne ; aucun agent ne l'atteint."""
        e = await asyncio.to_thread(registre.classer, config.donnees, nom, c.outil, c.classe)
        return vue(e)

    @r.delete("/api/connecteurs/declares/{nom}")
    async def retirer(nom: str):
        if not await asyncio.to_thread(registre.retirer, config.donnees, nom):
            raise NonTrouve(langues.t("serveur.connecteurs.inconnu"))
        return {"ok": True}

    @r.post("/api/connecteurs/declares/{nom}/outils")
    async def outils(nom: str):
        """INV-CONN-3 : commande et secrets lus d'un seul geste sous le verrou du registre ; la requête ne porte que le nom."""
        lu = await asyncio.to_thread(registre.instantane, config.donnees, nom)
        if lu is None:
            raise NonTrouve(langues.t("serveur.connecteurs.inconnu"))
        e, env = lu
        try:
            trouve = await sonde.sonder(e, env)
            await asyncio.to_thread(registre.memoriser_vus, config.donnees, nom, trouve["noms"])  # la garde n'autorise que ces noms
            classes = {n: classement.effectif(n, e.surcharges) for n in trouve["noms"]}  # le classement que l'écran affiche
            return {"ok": True, **trouve, "classes": classes}
        except sonde.Echec as f:
            return {"ok": False, "erreur": f.code, "message": langues.t(f"serveur.connecteurs.sonde_{f.code}")}

    def alerter(fiche, noms: list[str]) -> dict:
        """INV-CONN-5 : l'alerte de combinaison du choix `noms` sur cette tâche (une liste vide : l'état de la fiche)."""
        assistant = str(fiche.fm.get("harnais") or config.moteur.harnais_defaut)
        lot = connecteurs.profils(assistant, fiche.fm, noms, connecteurs.maison(), config.donnees,
                                  config.harnais.get(assistant, {}))
        return combinaison.evaluer(lot, prudence.niveau_de(config) == "libre")

    @r.post("/api/taches/{ident}/connecteurs/alerte")
    async def alerte(ident: str, c: CorpsAlerte):
        noms = connecteurs.demandes({"connecteurs": c.connecteurs})
        return await asyncio.to_thread(alerter, moteur.vault.tache(ident), noms)

    @r.put("/api/taches/{ident}/connecteurs")
    async def choisir(ident: str, c: CorpsChoix):
        fiche = moteur.vault.tache(ident)
        moteur.demi_verrou(ident, c.forcer, seule=True)  # INV-VERROU-1 : le tour en cours garde sa sélection
        if any(len(n) > 200 or not n.strip().isprintable() for n in c.connecteurs):
            raise Invalide(langues.t("serveur.connecteurs.nom_invalide"))
        noms = connecteurs.demandes({"connecteurs": c.connecteurs})
        if not _reecrivable(fiches.lire(fiche.chemin), noms):
            raise Invalide(langues.t("serveur.connecteurs.fiche_a_corriger"))
        ajoutes = set(noms) - set(connecteurs.demandes(fiche.fm))  # retirer une case ne demande jamais de confirmation
        if ajoutes and not c.confirmer_combinaison:
            verdict = await asyncio.to_thread(alerter, fiche, noms)
            if verdict["alerte"] and ajoutes & {*verdict["externe"], *verdict["sortant"]}:
                raise Invalide(langues.t("serveur.connecteurs.combinaison_a_confirmer"))
        moteur.vault.modifier(ident, {"connecteurs": noms or None})  # INV-VAULT-1
        moteur.publier("arbre")
        return tache(ident)

    return r
