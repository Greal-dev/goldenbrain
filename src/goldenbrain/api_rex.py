"""Routes du REX et de l'apprentissage des skills : relance d'un REX, passe de repérage des répétitions.

Rôle : traduire HTTP en appel à `moteur.rex.declencher(force=True)` et à `moteur.repetitions.passe()` ; poser sur
le moteur la leçon à chaud (`moteur.lecons`) et le repérage des répétitions (`moteur.repetitions`) et la consultation du parent (`moteur.consultation`), dont les veilles
partent avec le serveur (`api.cycle`).
Frontières : aucune logique ici ; le REX automatique part de `Vault.apres_statut`.
Invariants portés : INV-REX-1 (la relance manuelle ignore l'interrupteur, la dérogation et « déjà fait », jamais l'absence de session),
INV-LECON-1, INV-CONSULT-1, INV-SKILLAUTO-1 (la passe à la demande ne fait que proposer).
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter

from . import consultation, langues, lecons, repetitions
from .vault import Conflit


def routes(moteur) -> APIRouter:
    r = APIRouter(prefix="/api")
    moteur.lecons, moteur.repetitions = lecons.Lecons(moteur), repetitions.Repetitions(moteur)
    moteur.consultation = consultation.Consultation(moteur)  # INV-CONSULT-1
    fond: set[asyncio.Task] = set()

    @r.post("/taches/{ident}/rex", status_code=202)
    async def lancer_rex(ident: str):
        moteur.vault.tache(ident)
        if motif := moteur.rex.declencher(ident, force=True):
            raise Conflit(f"REX impossible : {motif}")
        return {"rex": "lance"}

    @r.post("/skills/repetitions", status_code=202)
    async def reperer():
        if moteur.repetitions.en_cours:
            raise Conflit(langues.t("serveur.repetitions.en_cours"))
        tache = asyncio.get_running_loop().create_task(moteur.repetitions.passe())
        fond.add(tache)
        tache.add_done_callback(fond.discard)
        return {"passe": "lancee"}

    return r
