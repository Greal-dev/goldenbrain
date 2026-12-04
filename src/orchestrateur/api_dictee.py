"""Routes `GET|POST /api/dictee` : transcription locale de la dictée vocale du composeur.

Rôle : dire si la voie locale est réglée, puis transcrire l'audio WAV reçu (corps binaire borné).
Frontières : geste humain seulement (403 avec `X-Orch-Tache` ou un jeton d'exécuteur) ; poste et appareils appairés
(garde ordinaire de `/api` : l'audio ne sert qu'à produire du texte que l'utilisateur relit).
Invariants portés : INV-DICTEE-1.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool

from . import api_executeurs, dictee, langues
from .api_appareils import Reserve


def routes(config) -> APIRouter:
    r = APIRouter(prefix="/api/dictee")

    def humain(request: Request) -> None:
        if request.headers.get("x-orch-tache") or request.headers.get(api_executeurs.ENTETE):
            raise Reserve(langues.t("serveur.dictee.agent_refuse"))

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
        code = langue if langue in langues.LANGUES else langues.courante()
        return {"texte": await run_in_threadpool(dictee.transcrire, config, audio, code)}

    return r
