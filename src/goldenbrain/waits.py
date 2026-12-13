"""Attentes en file par cause et par tâche bloquante (P7 de l'étude ontologie et usage des agents).

Rôle : à partir des lignes `attente` du journal de mesure (écrites au lancement par `poste.py`),
répond à « combien de temps chaque tâche attend-elle, à cause de quoi, et qui la retient ? ».
Quatre causes dans le tour : prérequis, poste, réseau, créneau ; la file avant le tour est `file_s`.
Un temps est réparti à parts égales entre les tâches bloquantes listées (prérequis, créneau) ;
le poste est attribué à son dernier détenteur vu. Une ligne sans `par` (antérieure) reste
comptée par cause, sans bloquant : `non_releve`. Fonction pure : ni vault ni moteur.
Frontières : l'appelant fournit les lignes (`Mesures.lire()`) ; la route et la commande n'y ajoutent rien.
Invariants portés : INV-ATTENTE-1.
"""

from __future__ import annotations

CAUSES = ("prerequis", "poste", "reseau", "creneau")


def _parts(row: dict) -> dict[str, float]:
    return {c: float(row.get(f"{c}_s") or 0.0) for c in CAUSES}


def _blockers(row: dict, cause: str, secondes: float) -> list[tuple[str, str, float]]:
    """(cause, bloquant, secondes) : qui a retenu la tâche pendant ce temps, pour cette cause."""
    by = row.get("par")
    if not isinstance(by, dict):
        return [(cause, "non_releve", secondes)]
    if cause == "poste":
        return [(cause, by.get("poste") or "non_releve", secondes)]
    if cause == "reseau":
        return [(cause, f"reseau:{by['reseau']}" if by.get("reseau") else "non_releve", secondes)]
    ids = [str(i) for i in by.get(cause) or []]
    if not ids:
        return [(cause, "non_releve", secondes)]
    return [(cause, i, secondes / len(ids)) for i in ids]


def aggregate(rows: list[dict], since: str = "") -> dict:
    """Totaux par cause, par tâche en attente, et par bloquant. `since` (AAAA-MM-JJ) filtre par date."""
    retenues = [x for x in rows if x.get("type") == "attente" and str(x.get("date", "")) >= since]
    causes = {c: {"lancements": 0, "total_s": 0.0} for c in CAUSES}
    taches: dict[str, dict] = {}
    blockers: dict[tuple[str, str], float] = {}
    for x in retenues:
        parts = _parts(x)
        t = taches.setdefault(str(x.get("tache", "")), {"lancements": 0, "attente_s": 0.0, "par_cause": {c: 0.0 for c in CAUSES}})
        t["lancements"] += 1
        for c, s in parts.items():
            if s > 0:
                causes[c]["lancements"] += 1
                causes[c]["total_s"] += s
                t["par_cause"][c] += s
                t["attente_s"] += s
                for cause, who, sec in _blockers(x, c, s):
                    blockers[(cause, who)] = blockers.get((cause, who), 0.0) + sec
    arrondi = lambda v: round(v, 1)  # noqa: E731 — un seul rôle : présenter les secondes
    for c in causes.values():
        c["total_s"] = arrondi(c["total_s"])
    return {
        "lancements": len(retenues),
        "depuis": since,
        "causes": causes,
        "taches": sorted(({"tache": k, "lancements": v["lancements"], "attente_s": arrondi(v["attente_s"]),
                           "par_cause": {c: arrondi(s) for c, s in v["par_cause"].items() if s > 0}}
                          for k, v in taches.items()), key=lambda v: -v["attente_s"]),
        "bloquants": sorted(({"cause": c, "qui": q, "secondes": arrondi(s)} for (c, q), s in blockers.items()),
                            key=lambda v: -v["secondes"]),
    }
