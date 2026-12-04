"""Routes `/api/dictee` : transcription locale de la dictée vocale, et son réglage depuis la section « Dictée » des Réglages.

Rôle : dire si la voie locale est réglée, puis transcrire l'audio WAV reçu (corps binaire borné) ; lire, écrire
(`[dictee] commande` de `config.toml`, par `ecrire_cles` comme les autres réglages) et éprouver la commande.
Frontières : geste humain seulement (403 avec `X-Orch-Tache` ou un jeton d'exécuteur) ; la transcription est ouverte aux
appareils appairés (l'audio ne sert qu'à produire du texte que l'utilisateur relit) ; le réglage et l'essai, qui lancent un
programme du poste, sont réservés au poste.
Invariants portés : INV-DICTEE-1.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import api_executeurs, dictee, langues
from .api_appareils import Reserve
from .api_simultanes import ecrire_cles
from .config_dictee import ConfigDictee


class CorpsDictee(BaseModel):
    commande: str = Field("", max_length=2000)


def routes(config) -> APIRouter:
    r = APIRouter(prefix="/api/dictee")

    def humain(request: Request) -> None:
        if request.headers.get("x-orch-tache") or request.headers.get(api_executeurs.ENTETE):
            raise Reserve(langues.t("serveur.dictee.agent_refuse"))

    def poste(request: Request) -> None:
        # INV-DICTEE-1 : la commande est un programme lancé sur ce poste ; ni agent, ni exécuteur, ni appareil distant.
        humain(request)
        if api_executeurs.distante(config, request):
            raise Reserve(langues.t("serveur.dictee.poste_seul"))

    def langue_de(langue: str) -> str:
        return langue if langue in langues.LANGUES else langues.courante()

    @r.get("")
    async def etat(request: Request):
        humain(request)
        return {"locale": dictee.disponible(config)}

    @r.post("")
    async def transcrire(request: Request, langue: str = ""):
        humain(request)
        if int(request.headers.get("content-length") or 0) > dictee.TAILLE_MAX:
            raise dictee.DicteeErreur(413, "serveur.dictee.trop_gros", mo=dictee.TAILLE_MAX // (1024 * 1024))
        audio = await request.body()
        return {"texte": await run_in_threadpool(dictee.transcrire, config, audio, langue_de(langue))}

    @r.get("/reglage")
    async def reglage(request: Request):
        poste(request)
        return await run_in_threadpool(dictee.etat, config)

    @r.put("/reglage")
    async def regler(c: CorpsDictee, request: Request):
        poste(request)
        commande = c.commande.strip()
        dictee.ecrivable(commande)
        nouveau = ConfigDictee(commande)  # valide avant d'écrire
        if config.chemin:
            await run_in_threadpool(ecrire_cles, config.chemin, "dictee", {"commande": commande})
        config.dictee = nouveau
        return await run_in_threadpool(dictee.etat, config)

    @r.post("/tester")
    async def tester(c: CorpsDictee, request: Request, langue: str = ""):
        poste(request)
        return await run_in_threadpool(dictee.tester, c.commande.strip() or config.dictee.commande, langue_de(langue))

    return r
