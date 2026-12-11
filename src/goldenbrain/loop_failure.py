"""Échec de la boucle d'une tâche, rendu visible (mixin de `Moteur`, déplacé verbatim).

Rôle : journalise l'exception, retire le tour des actifs et publie `tour_fin` bloqué ; la file continue.
Frontières : ne lance aucun tour et ne décide pas du statut autrement que « bloque » ; l'état
(tours, actifs) reste celui du moteur.
Invariants portés : INV-EXEC-6 (aucune mort silencieuse), INV-EXEC-9 (liste des actifs sauvée).
"""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)


class MixinLoopFailure:
    def _loop_failure(self, ident: str, e: Exception) -> None:
        log.exception("boucle de la tâche %s : %s", ident, e)
        self.tours.pop(ident, None)
        self.actifs.pop(ident, None)
        self._sauver_actifs()
        self.publier("tour_fin", tache=ident, statut="bloque", fiche_absente=False,
                     erreur=f"{type(e).__name__}: {e}")
