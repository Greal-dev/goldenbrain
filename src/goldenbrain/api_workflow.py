"""Routes du workflow « push » : graphe, carte d'une tâche, réglage (consigne, mode), décisions du contrôle.

Rôle : traduire HTTP en appels à `workflow.Workflow` et `workflow_vue`, hors d'`api.py` (plafonné à 500 lignes).
La pose et le retrait des arêtes passent par les routes des liens (`POST /api/taches/{id}/liens`, types `relais`
et `controle_par`). Les erreurs du vault (`Invalide`, `NonTrouve`, `Conflit`) sont traduites par `api.py`.
Frontières : aucune logique d'enchaînement ici ; la garde INV-API-1 reste celle d'`api.py`.
Invariants portés : INV-WORKFLOW-3 (décisions : contrôleur désigné ou humain), INV-WORKFLOW-6 (contrat du graphe), INV-IDENTITE-1 (auteur d'une décision).
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

from . import identite_agent, langues, workflow_vue
from .vault import Invalide


class CorpsReglages(BaseModel):
    consigne: str | None = None  # "" : retirée
    mode: str | None = None  # tous | chacun


class CorpsDecision(BaseModel):
    de: str = ""  # tâche contrôleuse (l'agent passe `ORCH_TACHE`) ; vide : l'humain
    remarques: str = ""


def routes(moteur) -> APIRouter:
    w = moteur.vigie.workflow
    vault = moteur.vault
    r = APIRouter(prefix="/api/workflow")

    @r.get("")
    async def graphe(racine: str = ""):
        return workflow_vue.graphe(w, racine.strip() or None)

    @r.get("/taches/{ident}")
    async def carte(ident: str):
        return workflow_vue.vue(w, ident)

    @r.post("/taches/{ident}/reglages")
    async def reglages(ident: str, c: CorpsReglages):
        vault.tache(ident)
        maj: dict = {}
        if c.consigne is not None:
            maj["consigne_relais"] = " ".join(c.consigne.split()) or None  # INV-VAULT-1 : clé retirée si vide
        if c.mode is not None:
            if c.mode not in ("tous", "chacun"):
                raise Invalide(langues.t("serveur.workflow.mode_invalide"))
            maj["relais_mode"] = "chacun" if c.mode == "chacun" else None  # « tous » est le défaut : pas de clé
        if maj:
            vault.modifier(ident, maj)
            moteur.publier("arbre")
        return workflow_vue.vue(w, ident)

    @r.post("/taches/{ident}/valider")
    async def valider(ident: str, c: CorpsDecision, request: Request):
        w.valider(ident, identite_agent.auteur(request, c.de.strip()))
        return workflow_vue.vue(w, ident)

    @r.post("/taches/{ident}/refuser")
    async def refuser(ident: str, c: CorpsDecision, request: Request):
        w.refuser(ident, c.remarques, identite_agent.auteur(request, c.de.strip()))
        return workflow_vue.vue(w, ident)

    return r
