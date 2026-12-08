"""Commande `orch documents <id>` : documents liés d'une tâche (ou d'un projet), en lecture seule.

Rôle : donner à l'agent la liste des documents que la tâche a créés, modifiés, consultés, cités ou qu'on y a liés
(nature, chemin, date), pour les retrouver sans fouiller le vault ; sur un conteneur, l'agrégat de ses tâches.
Frontières : API seule (`GET /api/documents?de=`), aucune écriture ; lier ou retirer un document reste un geste humain.
Invariants portés : INV-DOCS-1.
"""

from __future__ import annotations

COMMANDES = ("documents",)


def ajouter(sous) -> None:
    d = sous.add_parser("documents", help="documents liés d'une tâche ou d'un conteneur (nature, chemin, date), lecture seule")
    d.add_argument("id", help="identifiant d'une tâche ou d'un conteneur")


def executer(a, appeler, quoter, source: str = "") -> list[str]:
    r = appeler("GET", f"/documents?de={quoter(a.id)}")
    if not r["documents"]:
        return [f"{a.id} : aucun document lié"]
    return [f"{a.id} : {r['total']} document(s)"] + [
        f"- {x['nature']} · {x['chemin']} · {x['date']}" + ("" if x["existe"] is not False else " · introuvable")
        + (f" · {x['tache']}" if x["tache"] != a.id else "") for x in r["documents"]]
