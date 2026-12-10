"""Annuaire des responsabilités : les tâches voisines qui tiennent déjà un sujet, dans la consigne de chaque tour.

Rôle : lister, au lancement de chaque tour, les tâches ouvertes voisines de la tâche (même conteneur, parent ou
enfant, tâche liée) avec ce qu'elles tiennent (`tient:` du frontmatter, à défaut leur titre), pour qu'un agent
s'adresse à la tâche qui tient le sujet (`orch demander`) au lieu d'en créer une nouvelle.
Frontières : lecture seule de l'index du vault ; ne lance rien, n'écrit rien ; ne juge pas le sujet (c'est
l'agent qui rapproche son besoin de ce qui est tenu).
Invariants portés : INV-RESP-1 (l'annuaire ne dit que ce que les fiches déclarent ou ce que leur titre annonce ;
aucune tâche pilotage n'y figure ; la garde y voit routines et tâches réalisées, pour qu'elles fassent le travail
une seule fois : une routine se lance, une tâche réalisée se rouvre par l'humain).
"""

from __future__ import annotations

from . import liens, rapprochement

MAX = 12            # tâches voisines listées au plus (la consigne reste lisible)
MAX_SUBJECTS = 6    # sujets tenus retenus par tâche


def holds(t) -> list[str]:
    """Sujets déclarés par la tâche (`tient:` : liste ou texte), nettoyés."""
    brut = t.fm.get("tient")
    if isinstance(brut, str):
        brut = [brut]
    return [s for s in (str(x).strip() for x in (brut or [])) if s][:MAX_SUBJECTS]


def read_subjects(text) -> list[str]:
    """Sujets d'une valeur `tient` proposée ou acceptée (séparés par « ; »), nettoyés et bornés à `MAX_SUBJECTS`.
    Ce qui dépasse la borne est écarté : la fiche garde la même forme que celle qu'un humain écrit à la main."""
    return [s for s in (x.strip() for x in str(text or "").split(";")) if s][:MAX_SUBJECTS]


def _linked(t) -> set[str]:
    return {i for key in liens.TYPES for i in liens.ids(t.fm, key)}


def neighbors(vault, ident: str, open_statuses) -> list:
    """Tâches ouvertes voisines de `ident`, triées par titre, au plus `MAX`."""
    taches, _ = vault.index()
    if ident not in taches:
        return []
    t = taches[ident]
    parents = vault._parents(taches)
    my_links = _linked(t)
    out = []
    for s in taches.values():
        if s.id == ident or s.pilotage or s.statut not in open_statuses:
            continue
        neighbor = ((s.conteneur == t.conteneur and parents.get(s.id) == parents.get(ident))
                    or parents.get(s.id) == ident or parents.get(ident) == s.id
                    or s.id in my_links or ident in _linked(s))
        if neighbor:
            out.append(s)
    return sorted(out, key=lambda s: s.titre.lower())[:MAX]


def instruction(vault, ident: str, open_statuses) -> str:
    """Bloc de la consigne de tour : une ligne par tâche voisine, vide s'il n'y en a aucune."""
    neighbors_ = neighbors(vault, ident, open_statuses)
    if not neighbors_:
        return ""
    lines = [f"- [[{s.id}]] — {s.titre} — tient : {'; '.join(holds(s)) or 'son titre (aucun sujet déclaré)'}"
             for s in neighbors_]
    return ("\nTâches voisines et sujets qu'elles tiennent. Un sujet tenu par l'une d'elles ne se reprend pas ici : "
            "demande-le-lui par `orch demander <id> \"<besoin>\"`, sa réponse revient dans ton fil.\n"
            + "\n".join(lines) + "\n")


def _routine(s) -> bool:
    """Import tardif : routines → reseau → propositions → responsabilites formerait un cycle au chargement."""
    from . import routines

    return routines.est_routine(s)


def tenues(vault, title: str, *, exclude=()) -> list[dict]:
    """INV-RESP-1 (garde de création d'un agent) : tâches qui tiennent un sujet recoupant le titre demandé (deux mots
    communs, un seul si le sujet n'en a qu'un), routines et tâches réalisées comprises. Forme des candidates du
    rapprochement (409), pour que le rendu CLI et la mesure les lisent comme les autres."""
    request = rapprochement.mots(title)
    if not request:
        return []
    taches, _ = vault.index()
    parents = vault._parents(taches)
    out = []
    for s in taches.values():
        if s.id in exclude or s.pilotage:
            continue
        if any((ms := rapprochement.mots(subject)) and len(ms & request) >= min(2, len(ms)) for subject in holds(s)):
            out.append({"id": s.id, "titre": s.titre, "statut": s.statut, "ouverte": vault.ouverte(s), "conteneur": s.conteneur,
                        "fil_ariane": vault.fil_ariane(s.id, parents), "score": 1.0, "forte": True,
                        "etiquettes": [], "tient": holds(s),
                        "routine": _routine(s)})
    return sorted(out, key=lambda c: c["titre"].lower())[:MAX]
