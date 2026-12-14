"""Réglage de la reprise des tâches figées : `[reprise]` de `config.toml`.

Rôle : porter le marche/arrêt, le plafond de relances par tâche sur 24 h et le délai minimal depuis la
dernière activité de la tâche ; le seuil de gel d'un tour (`freeze_s`, INV-VIGIE-3).
Frontières : données seules, sans import du paquet (`config` l'importe) ; la logique est dans `reprise_figees`.
Invariants portés : INV-REPRISE-3, INV-VIGIE-3.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ConfigReprise:
    """`auto` : relance d'office des tâches figées ou en erreur ; `max_par_jour` relances par tâche sur 24 h
    glissantes ; `delai_min` minutes sans activité avant une relance ; `freeze_s` secondes sans aucun signal
    avant qu'un tour en cours soit arrêté puis renvoyé à l'IA (0 : jamais)."""
    auto: bool = True
    max_par_jour: int = 3
    delai_min: float = 10
    freeze_s: float = 3600

    def __post_init__(self):
        if not isinstance(self.auto, bool) or not 1 <= int(self.max_par_jour) <= 20 or not 1 <= self.delai_min <= 1440:
            raise ValueError("reprise : auto (vrai/faux), max_par_jour de 1 à 20, delai_min de 1 à 1440 minutes")
        if not (self.freeze_s == 0 or 600 <= self.freeze_s <= 86400):
            raise ValueError("reprise : freeze_s à 0 (jamais) ou de 600 à 86400 secondes")
