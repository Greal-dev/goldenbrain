"""Routes `/api/accueil/premiers-pas/opencode` : proposer OpenCode à qui n'a aucun assistant IA.

Rôle : dire si la copie gérée est là, la télécharger sur demande (`opencode_gere`), lister les modèles avec ce que
leurs conditions disent des données, enregistrer le modèle que l'utilisateur a choisi et accepté.
Frontières : poste seulement (garde de l'accueil, INV-ACCUEIL-1), écritures refusées à un agent ; ne connecte aucun
compte, ne présélectionne aucun modèle.
Invariants portés : INV-OPENCODE-1.
"""

from __future__ import annotations

import asyncio
import shutil
import threading

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from . import api_executeurs, langues, opencode_gere
from .api_appareils import Reserve
from .api_simultanes import ecrire_cles
from .harnais.opencode import HarnaisOpencode
from .harnais.processus import resoudre
from .vault import Invalide

ROUTE = "/api/accueil/premiers-pas/opencode"

# INV-OPENCODE-1 : relevé à la main des pages officielles d'OpenCode à la date ci-dessous ; un modèle absent du
# relevé est dit « non précisé », jamais présumé sûr.
RELEVE = "2026-12-05"
CONDITIONS = "https://opencode.ai/docs/zen/"
CGU = "https://opencode.ai/legal/terms-of-service"
CONFIDENTIALITE = "https://opencode.ai/legal/privacy-policy"
MENTIONS = {
    "entrainement": ("big-pickle", "tidepool-alpha-free", "seaglass-alpha-free", "iceman-free", "flint-40b-free"),
    "journalise": ("nemotron-3.5-lightning-free", "nemotron-3.5-super-vl-free"),
    "conserve": ("tinsel-alpha-free", "subq-savant-1.4-free"),
    "sans_conservation": ("deepseek-v4.1-flash-free", "hy4-flash-free"),
}


def mention(modele: str) -> str:
    fournisseur, _, nom = modele.partition("/")
    if fournisseur != "opencode":
        return "fournisseur"
    return next((m for m, noms in MENTIONS.items() if nom in noms), "non_precise")


class CorpsModele(BaseModel):
    modele: str = Field(min_length=3, max_length=200)
    accepte: bool = False


def routes(config, moteur) -> APIRouter:
    r = APIRouter()
    telechargement = {"etat": "repos", "recu": 0, "total": 0, "motif": ""}
    verrou = threading.Lock()

    def geste_humain(request: Request) -> None:
        # INV-OPENCODE-1 : un agent ne télécharge pas un programme et ne choisit pas où partent les données.
        if api_executeurs.distante(config, request) or request.headers.get("x-orch-tache") \
                or request.headers.get(api_executeurs.ENTETE):
            raise Reserve(langues.t("serveur.opencode.poste_seul"))

    def conf() -> dict:
        return config.harnais.get("opencode", {})

    def adaptateur() -> HarnaisOpencode:
        return HarnaisOpencode({**conf(), "dossier": str(config.donnees)})

    def etat() -> dict:
        commande = str(conf().get("commande") or "opencode")
        systeme = shutil.which(commande) or ""
        gere = "" if systeme else opencode_gere.installe()
        return {"disponible": opencode_gere.composant() is not None, "version": opencode_gere.version(),
                "systeme": systeme, "gere": gere, "modele": str(conf().get("modele_defaut") or ""),
                "connexion": f'"{gere}" auth login' if gere else f"{commande} auth login",
                "telechargement": dict(telechargement), "releve": RELEVE,
                "liens": {"modeles": CONDITIONS, "cgu": CGU, "confidentialite": CONFIDENTIALITE}}

    def telecharger() -> None:
        def progres(recu: int, total: int) -> None:
            telechargement.update(recu=recu, total=total)

        try:
            opencode_gere.telecharger(progres)
            telechargement.update(etat="repos", motif="")
        except opencode_gere.ErreurOpencode as e:
            telechargement.update(etat="erreur", motif=e.motif)
        except Exception:  # fil détaché : tout échec doit se lire à l'écran, pas se perdre
            telechargement.update(etat="erreur", motif="reseau")

    @r.get(ROUTE)
    def lire():
        return etat()

    @r.post(ROUTE + "/telecharger")
    def demander(request: Request):
        geste_humain(request)
        with verrou:
            if telechargement["etat"] != "en_cours":
                telechargement.update(etat="en_cours", recu=0, total=0, motif="")
                threading.Thread(target=telecharger, daemon=True).start()
        return etat()

    @r.get(ROUTE + "/modeles")
    async def modeles():
        try:
            noms = await asyncio.to_thread(adaptateur().decouvrir_modeles)
        except (OSError, RuntimeError) as e:
            raise Invalide(langues.t("serveur.opencode.modeles_illisibles")) from e
        return {"modeles": [{"id": n, "mention": mention(n)} for n in noms]}

    @r.post(ROUTE + "/choisir")
    async def choisir(c: CorpsModele, request: Request):
        geste_humain(request)
        if not c.accepte:
            raise Invalide(langues.t("serveur.opencode.accepter"))
        if c.modele not in [m["id"] for m in (await modeles())["modeles"]]:
            raise Invalide(langues.t("serveur.opencode.modele_inconnu", modele=c.modele))
        if config.chemin:
            ecrire_cles(config.chemin, "harnais.opencode", {"modele_defaut": c.modele})
        config.harnais["opencode"] = {**conf(), "modele_defaut": c.modele}  # lu au prochain tour
        defaut = config.moteur.harnais_defaut
        try:
            resoudre(str(config.harnais.get(defaut, {}).get("commande") or defaut))
        except FileNotFoundError:  # l'assistant par défaut n'est pas là : OpenCode le remplace
            if config.chemin:
                ecrire_cles(config.chemin, "moteur", {"harnais_defaut": "opencode"})
            config.moteur.harnais_defaut = "opencode"
        return etat()

    return r
