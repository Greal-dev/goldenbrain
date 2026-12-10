"""Commande `orch demander <tâche> "<besoin>"` : demander à la tâche qui tient un sujet, sans en créer une autre.

Rôle : poser la demande par `POST /api/taches/{id}/demandes` ; la réponse de la tâche cible revient dans le fil
du demandeur.
Frontières : API seule ; le demandeur est la tâche de la session (`ORCH_TACHE`), donnée par le serveur.
Invariants portés : INV-DEMANDE-2.
"""

from __future__ import annotations

COMMANDES = ("demander",)


def ajouter(sous) -> None:
    p = sous.add_parser("demander", help="demander à la tâche qui tient un sujet ; sa réponse revient dans ton fil")
    p.add_argument("id", help="identifiant de la tâche à interroger")
    p.add_argument("besoin", help="la demande, en clair")


def executer(a, appeler, quoter, source: str = "") -> list[str]:
    appeler("POST", f"/taches/{quoter(a.id)}/demandes", {"besoin": a.besoin})
    return [f"demande posée à {a.id} ; la réponse reviendra dans ton fil"]
