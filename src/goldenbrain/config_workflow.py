"""Réglage du workflow « push » entre tâches : `[workflow]` de `config.toml`.

Rôle : porter le plafond d'allers-retours d'un contrôle refusé.
Frontières : données seules, sans import du paquet (`config` l'importe) ; la logique est dans `workflow`.
Invariants portés : INV-WORKFLOW-3.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ConfigWorkflow:
    """`max_allers_retours` : refus d'un contrôleur renvoyés à la tâche contrôlée ; au-delà, elle passe à l'humain."""
    max_allers_retours: int = 3

    def __post_init__(self):
        if isinstance(self.max_allers_retours, bool) or not 1 <= int(self.max_allers_retours) <= 20:
            raise ValueError("workflow : max_allers_retours de 1 à 20")
