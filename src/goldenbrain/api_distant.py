"""Route du pilotage distant : `POST /api/taches/{id}/distant/arreter` (bouton Arrêter de l'écran).

Rôle : rendre la main à GoldenBrain sur une tâche pilotée depuis l'app Claude. L'ouverture passe
par le message `/remote-control` (`envoi_immediat.recevoir`), pas par une route.
Frontières : la logique vit dans `distant.py` ; aucune écriture vault ici.
Invariants portés : INV-REMOTE-1 (geste humain : un agent reçoit 403 ; un appareil appairé, lui,
peut arrêter — c'est le téléphone de l'utilisateur).
"""

from __future__ import annotations

from fastapi import APIRouter, Request

from . import api_executeurs, langues
from .vault import ErreurOrch


class Interdit(ErreurOrch):
    code = 403


def routes(config, moteur) -> APIRouter:
    r = APIRouter()

    @r.post("/api/taches/{ident}/distant/arreter")
    async def arreter(ident: str, request: Request):
        if request.headers.get("x-orch-tache") or request.headers.get(api_executeurs.ENTETE):
            raise Interdit(langues.t("serveur.distant.humain_seul"))  # INV-REMOTE-1
        return await moteur.natif.distants.arreter(ident)

    return r
