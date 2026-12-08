"""Les huit statuts d'une tâche et la table d'alias qui lit les anciens noms à la volée.

Rôle : une seule table pour dire (1) les huit statuts que l'utilisateur voit — À faire, En cours, Pause, En attente,
Bloqué, Terminé, Validé, Annulé —, (2) quel nom de fiche se rattache à quel statut, (3) quelle clé s'écrit sur le
disque. Le serveur et l'interface (`GET /api/interface`, champ `statuts`) lisent cette table, aucune autre.
Sens (précision de l'utilisateur, 07/12) : « En attente » = personne ne la prend, aucune IA ne la lance, ne la relance ni ne la
reprend, seul l'utilisateur la remet en mouvement (clé disque `bloque`) ; « Bloqué » = l'IA a posé une question ou il lui
manque une information, elle reprend d'elle-même dès qu'une réponse arrive (clé disque = le statut de retour réglé,
`[vault] statut_retour`, donc « À moi » et Décisions ne bougent pas). Une fiche `bloque` dont le tour a échoué
(`echec_tour`) est « Bloqué » (le manque est le message d'échec, la reprise est automatique) ; avec `waiting-for` ou sans
rien, « En attente ».
Frontières : fonctions pures, sans lecture ni écriture du vault ; ne réécrit aucune fiche (INV-VAULT-1).
Invariants portés : INV-STATUT-1 (huit statuts, alias lus à la volée, clé écrite = clé que lisent aussi les lecteurs
extérieurs au dépôt : hooks du poste, vues du vault ; seul `pause` est une clé nouvelle).
"""

from __future__ import annotations

HUIT = ("a-faire", "en-cours", "pause", "en-attente", "bloque", "termine", "valide", "annule")
# Clé de fiche (ancienne) -> statut, hors `bloque` (selon la fiche) et hors le statut de retour (jamais deviné : un autre
# `retour-…` reste inconnu, INV-STATUT-1).
ALIAS = {"confier-agent": "a-faire", "fait": "termine", "cloture": "valide", "abandonne": "annule"}
# Nouveaux noms lus comme les clés historiques que le reste du serveur connaît (la sémantique ouvert / fermé ne change pas).
NOUVEAUX = {"termine": "fait", "valide": "cloture", "annule": "abandonne"}


def lu(brut: str) -> str:
    """Clé interne d'une fiche : un des nouveaux noms tapés à la main se lit comme son ancienne clé ; le reste est inchangé."""
    cle = str(brut or "").strip().lower()
    return "bloque" if cle == "en-attente" else NOUVEAUX.get(cle, brut)


def saisi(brut: str, retour: str) -> str:
    """Clé écrite pour un statut choisi dans l'interface (les huit noms) : En attente -> `bloque`, Bloqué -> le retour."""
    cle = str(brut or "").strip().lower()
    if cle == "en-attente":
        return "bloque"
    if cle == "bloque":
        return retour
    return NOUVEAUX.get(cle, brut)


def affiche(cle: str, fm: dict, retour: str) -> str | None:
    """Le statut (un des huit) que montre une fiche de clé interne `cle` ; None si le nom est inconnu."""
    cle = str(cle or "").strip().lower()
    if cle == retour:
        return "bloque"
    if cle == "bloque":
        if str(fm.get("waiting-for") or fm.get("waiting_for") or "").strip():
            return "en-attente"
        return "bloque" if str(fm.get("echec_tour") or "").strip() else "en-attente"
    return cle if cle in HUIT else ALIAS.get(cle)


def table(retour: str) -> dict:
    """Ce que l'interface reçoit : les huit dans l'ordre d'affichage, et chaque clé de fiche -> son statut par défaut
    (`bloque` -> En attente : le serveur précise Bloqué par `statut8` quand le tour a échoué)."""
    return {"huit": list(HUIT), "alias": {**{k: k for k in HUIT}, **ALIAS, "bloque": "en-attente", retour: "bloque"},
            "retour": retour}
