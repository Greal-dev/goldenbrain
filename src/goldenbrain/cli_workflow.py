"""Commandes du workflow « push » : `orch relais`, `orch controle`, `orch valider`, `orch refuser`.

Rôle : poser un relais (`orch relais <A> <B> [--consigne "…"]`) ou un contrôle (`orch controle <A> <B>`) entre deux
tâches, comme `orch lier` (geste direct, sans proposition) ; décider d'un contrôle reçu (`orch valider <A>`,
`orch refuser <A> "<remarques>"`), au nom de la tâche courante (`ORCH_TACHE`) ou de l'humain hors tâche.
Frontières : API seule (`POST /api/taches/{id}/liens`, `/api/workflow/taches/{id}/…`) ; les garde-fous (cycle,
lien déjà présent, contrôleur non désigné, rien à décider) sont ceux du serveur, rendus tels quels.
Invariants portés : INV-WORKFLOW-1 (pose), INV-WORKFLOW-3 (décision du contrôleur désigné).
"""

from __future__ import annotations

COMMANDES = ("relais", "controle", "valider", "refuser")


def ajouter(sous) -> None:
    rl = sous.add_parser("relais", help="à la fin de <id>, lancer <cible> avec le résumé et les documents de <id>")
    rl.add_argument("id")
    rl.add_argument("cible")
    rl.add_argument("--consigne", default=None, help="consigne jointe au message de la cible")
    co = sous.add_parser("controle", help="à la fin de <id>, <cible> contrôle son travail (valider ou refuser)")
    co.add_argument("id")
    co.add_argument("cible")
    va = sous.add_parser("valider", help="contrôleur : le travail de <id> convient ; elle se termine")
    va.add_argument("id")
    rf = sous.add_parser("refuser", help="contrôleur : renvoyer <id> corriger, avec les remarques")
    rf.add_argument("id")
    rf.add_argument("remarques")


def executer(a, appeler, quoter, source: str = "") -> list[str]:
    ident = quoter(a.id)
    if a.commande in ("relais", "controle"):
        type_ = "relais" if a.commande == "relais" else "controle_par"
        appeler("POST", f"/taches/{ident}/liens", {"type": type_, "cible": a.cible})
        if a.commande == "relais" and a.consigne is not None:
            appeler("POST", f"/workflow/taches/{ident}/reglages", {"consigne": a.consigne})
        return [f"{a.commande} posé : {a.id} → {a.cible}"]
    corps = {"de": source, "remarques": getattr(a, "remarques", "")}
    appeler("POST", f"/workflow/taches/{ident}/{a.commande}", corps)
    return [f"{a.id} : {'validée' if a.commande == 'valider' else 'renvoyée corriger'}"]
