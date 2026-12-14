"""Commandes `orch demander <tâche> "<besoin>"` et `orch mobiliser <projet>` : solliciter ailleurs, la réponse revient.

Rôle : `demander` pose une demande à la tâche qui tient un sujet (`POST /api/taches/{id}/demandes`), sans en créer une
autre ; `mobiliser` retrouve un projet (identifiant, nom de dossier, titre ou morceau de titre) et y envoie le
consultant de l'équipe (`POST /api/consulting`).
Frontières : API seule ; le demandeur est la tâche de la session, donnée par le serveur ; un expert ne mobilise
personne (`ORCH_PERSONA`), comme pour `orch solliciter`.
Invariants portés : INV-DEMANDE-2, INV-CONSULTING-1, INV-EQUIPE-1.
"""

from __future__ import annotations

import os

from .cli_erreurs import ErreurCli

COMMANDES = ("demander", "mobiliser")


def ajouter(sous) -> None:
    p = sous.add_parser("demander", help="demander à la tâche qui tient un sujet ; sa réponse revient dans ton fil")
    p.add_argument("id", help="identifiant de la tâche à interroger")
    p.add_argument("besoin", help="la demande, en clair")
    p = sous.add_parser("mobiliser", help="mobiliser le consultant MBB sur un projet : un rapport de 300 mots au plus")
    p.add_argument("projet", help="identifiant (orch conteneurs) ou nom du projet")


def _find(projects: list[dict], wanted: str) -> str:
    """Un nom exact l'emporte sur un morceau de titre ; jamais de choix au hasard entre deux projets."""
    w = wanted.strip().casefold()
    exact = [p for p in projects if w in (p["id"].casefold(), p["id"].rpartition("/")[2].casefold(),
                                          p["titre"].casefold())]
    found = exact or [p for p in projects if w and w in p["titre"].casefold()]
    if len(found) == 1:
        return found[0]["id"]
    if not found:
        raise ErreurCli(f"projet inconnu : {wanted} (`orch conteneurs` les liste)")
    raise ErreurCli("plusieurs projets portent ce nom, précise l'identifiant :\n"
                    + "\n".join(f"- {p['id']} : {p['titre']}" for p in found))


def executer(a, appeler, quoter, source: str = "") -> list[str]:
    if a.commande == "mobiliser":
        if os.environ.get("ORCH_PERSONA"):
            raise ErreurCli("un persona ne mobilise pas le consultant")
        node = _find(appeler("GET", "/conteneurs"), a.projet)
        appeler("POST", "/consulting", {"node": node})
        return [f"consultant mobilisé sur {node} ; le rapport s'affichera sur la page du projet et dans "
                f"{node}/rapports/" + (" ; il te reviendra aussi en message" if source else "")]
    appeler("POST", f"/taches/{quoter(a.id)}/demandes", {"besoin": a.besoin})
    return [f"demande posée à {a.id} ; la réponse reviendra dans ton fil"]
