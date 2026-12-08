"""Routes `/api/manager/supervision` : réglage et déclenchement du rapport d'avancement du manager.

Rôle : lire le réglage (fréquence, heure, jour, prochaine échéance, dernier rapport) et, sur demande, le relevé
courant ; changer le réglage (`[supervision]` de `config.toml`) ; « Rapport maintenant ».
Frontières : aucune logique ici (`superviseur`, `supervision`) ; écritures refusées à un agent (en-tête X-Orch-Tache).
Invariants portés : INV-SUPERVISION-3 (réglage et rapport maintenant : gestes humains), INV-API-1 (écritures sous
l'en-tête X-Orchestrateur, contrôlé par le garde commun), INV-FINIR-1 (« Pour finir » : lecture, et « pas maintenant »,
geste humain qui n'écrit que l'état de silence).
"""

from __future__ import annotations

from dataclasses import replace

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from . import langues, pour_finir
from .api_simultanes import ecrire_cles
from .vault import Conflit, Invalide


class CorpsSupervision(BaseModel):
    frequence: str = Field(max_length=20)
    heures: list[str] = Field(default_factory=lambda: ["08:30"], min_length=1, max_length=24)
    jour: str = Field("lundi", max_length=10)


def routes(sup) -> APIRouter:
    r = APIRouter(prefix="/supervision")
    config = sup.m.config

    def humain(req: Request) -> None:
        # INV-SUPERVISION-3 : un agent ne règle pas ni ne déclenche le rapport (le manager se ferait écrire à lui-même).
        if req.headers.get("X-Orch-Tache", "").strip():
            raise Conflit(langues.t("serveur.supervision.agent"))

    @r.get("")
    async def lire(releve: bool = False):
        return {**sup.public(), **({"releve": sup.relever()} if releve else {})}

    @r.put("")
    async def regler(c: CorpsSupervision, req: Request):
        humain(req)
        try:
            nouveau = replace(config.supervision, frequence=c.frequence, heures=c.heures, jour=c.jour)
        except ValueError as e:
            raise Invalide(str(e)) from e
        if nouveau.frequence != "desactive" and config.supervision.frequence == "desactive":
            # Activer ne vaut pas rapport immédiat : le premier part à la prochaine échéance (« Rapport maintenant » sinon).
            sup.etat["derniere"] = sup.horloge().isoformat(timespec="seconds")
            sup._sauver()
        if config.chemin:
            ecrire_cles(config.chemin, "supervision", {"frequence": nouveau.frequence, "heure": nouveau.heure,
                                                       "heures": nouveau.heures, "jour": nouveau.jour})
        config.supervision = nouveau  # lu à la veille suivante, sans redémarrage
        return sup.public()

    @r.get("/pour-finir")
    def finir():  # sync : le calcul lit tout le vault, il ne doit pas bloquer la boucle d'événements
        return {"lignes": pour_finir.calculer(sup.m, sup.horloge())}

    @r.post("/pour-finir/{ident}/pas-maintenant")
    async def pas_maintenant(ident: str, req: Request):
        humain(req)
        return {"retour": pour_finir.pas_maintenant(sup.m, ident, sup.horloge().date())}

    @r.post("/maintenant", status_code=202)
    async def maintenant(req: Request):
        humain(req)
        return {"tache": sup.lancer()}

    return r
