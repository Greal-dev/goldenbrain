"""Une tâche « En attente » n'est jamais prise par une IA ; seul l'utilisateur la remet en mouvement.

Rôle : le point de passage unique de toute soumission (`Moteur.soumettre`) refuse un envoi qui ne vient pas d'un geste
humain vers une tâche En attente (clé disque `bloque`, sans tour en échec : voir `statuts.affiche`). Cela couvre d'un
coup le lancement automatique, la relance (échecs, reprise après interruption, tâches figées, files de quota), la
proposition de fin de tâche, le superviseur, la propagation et les messages d'autres tâches : aucun ne passe par un autre
chemin que `soumettre`. Un message de l'utilisateur la remet en mouvement (le tour la passe « En cours »). Une tâche
« Bloquée » (question de l'agent) n'est pas concernée : elle reprend d'elle-même quand une réponse arrive.
Frontières : lit le vault, n'écrit rien ; aucun harnais.
Invariants portés : INV-STATUT-2.
"""

from __future__ import annotations

from . import executant, langues, statuts
from .vault import Conflit


def en_attente(vault, ident: str) -> bool:
    """Vrai si la tâche s'affiche « En attente » (jamais prise par une IA)."""
    t = vault.tache(ident)
    return statuts.affiche(t.statut, t.fm, vault.retour) == "en-attente"


def exiger_prenable(moteur, ident: str, humain: bool) -> None:
    """INV-EXECUTANT-1 (rien ne part sur une tâche « Moi ») puis INV-STATUT-2 (rien d'automatique sur « En attente »)."""
    executant.exiger_ia(moteur.vault.tache(ident))
    if not humain and en_attente(moteur.vault, ident):
        raise Conflit(langues.t("serveur.moteur.en_attente", id=ident))
