"""Commande `orch attentes` : attentes en file par cause et par tâche bloquante (P7).

Rôle : `orch attentes [--depuis AAAA-MM-JJ]` affiche, depuis `GET /api/attentes`, le temps passé en
prérequis, poste, réseau et créneau, puis les bloquants qui retiennent le plus de temps.
Frontières : passe par l'API ; rien d'importé du moteur, du vault ni du journal.
Invariants portés : INV-ATTENTE-1.
"""

from __future__ import annotations

from urllib.parse import quote

COMMANDS = ("attentes",)


def add_command(sub) -> None:
    at = sub.add_parser("attentes", help="temps passé en file par cause (prérequis, poste, réseau, créneau) "
                                         "et par tâche bloquante")
    at.add_argument("--depuis", default="", metavar="AAAA-MM-JJ", help="ne compter que les lancements à partir de cette date")


def run(a, call) -> list[str]:
    path = "/attentes" + (f"?depuis={quote(a.depuis)}" if a.depuis else "")
    v = call("GET", path)
    output = [f"{v['lancements']} lancement(s) en attente" + (f" depuis {v['depuis']}" if v["depuis"] else "")]
    for cause, c in v["causes"].items():
        output.append(f"  {cause} : {c['lancements']} lancement(s), {c['total_s']} s")
    for b in v["bloquants"][:10]:
        output.append(f"  bloquant {b['cause']} : {b['qui']}, {b['secondes']} s")
    return output
