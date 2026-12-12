"""Fiche absente ≠ question : relance automatique bornée, puis `bloque` motivé.

Rôle : juger la fin d'un tour réussi qui ne rend aucun bloc `<fiche>` (texte libre, ou résultat vide) :
la première fois, redemander la fiche (le moteur resoumet `MESSAGE`) ; la seconde, bloquer la tâche avec
un motif lisible. Compter ces cas (`public`).
Frontières : ne touche ni au vault ni à la file (le moteur applique le verdict) ; un tour arrêté à la main
ou en échec n'est jamais jugé ici.
Invariants portés : INV-EXEC-12 (au plus une relance de fiche par tâche et par panne ; jamais de retour
vers l'utilisateur sur une simple fiche manquante).
"""

from __future__ import annotations

import logging

from . import fiches
from .vault import ErreurOrch

log = logging.getLogger(__name__)

MESSAGE = ("[GoldenBrain — fiche manquante] Ton dernier message ne se termine pas par un bloc <fiche> lisible : "
           "le bloc s'encadre des balises <fiche> et </fiche>, pas d'un bloc de code (``` ) ; la ligne `statut:` "
           "doit valoir exactement en_cours, en_attente ou terminee (jamais cloture, validé "
           "ni plusieurs valeurs). Ne refais pas le travail : rends seulement le bloc <fiche> final (statut, "
           "fait, resultat, essai, situation, reste, prochain_pas, sous_taches). terminee = ton travail est "
           "fait, l'utilisateur le valide ; en_attente = l'utilisateur seul peut te répondre, avec une "
           "question dans prochain_pas ; en_cours = tu continues ou tu attends une machine ou un autre agent.")
MOTIF = "fiche absente ou statut illisible après relance : l'agent n'a pas rendu de bloc <fiche> valide"


class RelanceFiche:
    def __init__(self):
        self.relancees: set[str] = set()  # tâches déjà relancées, tant que leur fiche manque
        self.compte = {"absentes": 0, "relancees": 0, "bloquees": 0}

    def juger(self, ident: str, final: str | None) -> str | None:
        """None (fiche présente et lisible), `relancer` ou `bloquer`. INV-FINTOUR-1 : une fiche dont la ligne
        `statut:` est absente ou illisible vaut une fiche absente : relancée, jamais lue comme « Bloqué »."""
        if final is not None and fiches.analyser_rendu(final) is not None and fiches.declaration(final):
            self.relancees.discard(ident)
            return None
        self.compte["absentes"] += 1
        if ident in self.relancees:
            self.relancees.discard(ident)
            self.compte["bloquees"] += 1
            return "bloquer"
        self.relancees.add(ident)
        self.compte["relancees"] += 1
        return "relancer"

    def public(self) -> dict:
        return dict(self.compte)


def redemander(moteur, ident: str) -> None:
    """Remet dans la file de la tâche la demande de fiche ; un refus de la file se journalise."""
    try:
        moteur.soumettre(ident, MESSAGE)
    except ErreurOrch as e:
        log.warning("relance de fiche de %s impossible : %s", ident, e)
