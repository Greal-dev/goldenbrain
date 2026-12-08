"""Lecture du workflow « push » : la carte d'une tâche (fiche) et le graphe (future vue Workflow).

Rôle : dire, pour une tâche, à qui elle passe le relais, qui la contrôle, de qui elle reçoit (et combien ont livré
ce cycle), son réglage et l'état de son contrôle ; rendre le graphe `{noeuds, aretes}` de `GET /api/workflow`.
Frontières : lecture seule (vault indexé, état de `workflow.Workflow`, état de la main) ; aucune écriture.
Invariants portés : INV-WORKFLOW-6 (contrat de `GET /api/workflow`).
"""

from __future__ import annotations

import datetime as dt

from . import etat_main, executant, langues, liens
from .vault import NonTrouve

RECENT_J = 7


def _ref(taches: dict, k: str) -> dict:
    return {"id": k, "titre": taches[k].titre, "statut": taches[k].statut}


def vue(w, ident: str) -> dict:
    """Carte « workflow » de la fiche."""
    t = w.vault.tache(ident)
    taches = w.vault.index()[0]
    recues = w.etat["entrees"].get(ident) or {}
    sources = list(dict.fromkeys(s for s, _ in w.sources(taches, ident)))
    rec = w.etat["controle"].get(ident)
    return {"ensuite": [_ref(taches, k) for k in w._cibles(taches, ident, "relais")],
            "controle_par": [_ref(taches, k) for k in w._cibles(taches, ident, "controle_par")],
            "recoit_de": [{**_ref(taches, s), "livree": s in recues} for s in sources],
            "livrees": sum(1 for s in sources if s in recues), "attendues": len(w.attendues(taches, ident)),
            "mode": w.mode(t), "consigne": str(t.fm.get("consigne_relais") or ""),
            "controle": {"etat": rec.get("etat", ""), "refus": int(rec.get("refus") or 0), "max": w.max,
                         "par": w.attente_controle(ident)} if rec else None}


def _sous_arbre(w, taches: dict, racine: str) -> set[str]:
    if racine in taches:
        return set(w.vault.descendance(racine))
    sous = {k for k, t in taches.items() if t.conteneur == racine or t.conteneur.startswith(racine + "/")}
    if not sous and racine not in {t.conteneur for t in taches.values()}:
        raise NonTrouve(langues.t("serveur.workflow.racine_inconnue", id=racine))
    return sous


def _aretes(w, taches: dict) -> list[dict]:
    ouverts = w.vault.cfg.statuts_ouverts
    sortie = []
    for cle, type_ in (("relais", "relais"), ("controle_par", "controle")):
        for a, cs in liens.flux(taches, cle).items():
            sortie += [{"de": a, "vers": b, "type": type_, "etat": w.etat_arete(a, b, type_) or "attente"} for b in cs]
    requiert = liens.prerequis(taches)[0]
    for b, avant in requiert.items():  # `B: prerequis: [A]` : A débloque B
        sortie += [{"de": a, "vers": b, "type": "prerequis",
                    "etat": "attente" if taches[a].statut in ouverts else "declenche"} for a in avant]
    return sortie


def _recente(w, t) -> bool:
    if t.statut in w.vault.cfg.statuts_ouverts:
        return True
    try:
        jour = dt.date.fromisoformat(str(t.fm.get("updated") or "")[:10])
    except ValueError:
        return False
    return (dt.date.today() - jour).days <= RECENT_J


def graphe(w, racine: str | None = None) -> dict:
    """INV-WORKFLOW-6 : sans racine, les tâches ouvertes ou terminées depuis 7 jours reliées par au moins une arête ;
    avec racine (tâche ou conteneur), la composante connexe des tâches de son sous-arbre."""
    m, taches = w.m, w.vault.index()[0]
    toutes = _aretes(w, taches)
    if racine:
        garde = _sous_arbre(w, taches, racine)
        voisins: dict[str, set] = {}
        for a in toutes:
            voisins.setdefault(a["de"], set()).add(a["vers"])
            voisins.setdefault(a["vers"], set()).add(a["de"])
        pile = list(garde)
        while pile:
            for v in voisins.get(pile.pop(), ()):
                if v not in garde:
                    garde.add(v)
                    pile.append(v)
        aretes = [a for a in toutes if a["de"] in garde and a["vers"] in garde]
    else:
        aretes = [a for a in toutes if _recente(w, taches[a["de"]]) and _recente(w, taches[a["vers"]])]
        garde = {k for a in aretes for k in (a["de"], a["vers"])}
    ctx = etat_main.Contexte(m)

    def noeud(k: str) -> dict:
        t = taches[k]
        main = etat_main.lire(m, t, ctx) or {}
        return {"id": k, "titre": t.titre, "statut": t.statut, "etat_execution": m.etat_de(k),
                "main": {"phrase": main.get("phrase", "")}, "executant": executant.de(t), "conteneur": t.conteneur}

    return {"noeuds": [noeud(k) for k in sorted(garde, key=lambda k: (taches[k].conteneur, taches[k].titre))],
            "aretes": aretes}
