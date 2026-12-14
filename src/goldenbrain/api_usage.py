"""Routes du journal d'usage : réglage, réception des gestes de l'interface, purge.

Rôle : relier l'interface au journal `usage.Journal` (INV-USAGE-1). Frontières : aucune lecture du journal ici
(la restitution est `orch usage`) ; les gestes d'API sont consignés par le middleware, pas par ces routes.
Invariants portés : INV-USAGE-1 (réglage « desactive » : rien n'est reçu ni écrit), INV-USAGE-3 (le journal
ne se consulte ni ne s'envoie hors du poste : aucune route de lecture).
"""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from . import usage


class BodySetting(BaseModel):
    mode: Literal["desactive", "gestes", "gestes_contenu"]


class BodyEvents(BaseModel):
    events: list[dict] = Field(default_factory=list, max_length=usage.LOT_MAX)


class BodyPurge(BaseModel):
    days: int = Field(ge=1, le=3650)


def routes(usage_log: usage.UsageLog) -> APIRouter:
    r = APIRouter(prefix="/api/usage")

    @r.get("/reglage")
    def read_setting() -> dict:
        return {"mode": usage_log.mode}

    @r.put("/reglage")
    def adjust(corps: BodySetting) -> dict:
        return {"mode": usage_log.adjust(corps.mode)}

    @r.post("/evenements")
    def receive(corps: BodyEvents) -> dict:  # INV-USAGE-1 : rien n'est écrit sous « desactive »
        return {"consignes": usage_log.record(corps.events, "interface")}

    @r.post("/purge")
    def purge(corps: BodyPurge) -> dict:
        return {"supprimees": usage_log.purge(corps.days)}

    return r
