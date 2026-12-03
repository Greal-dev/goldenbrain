"""Réglage des commandes du composeur : `[commandes]` de `config.toml`.

Rôle : porter la tâche qui reçoit les retours d'expérience de `/rex`.
Frontières : données seules, sans import du paquet (`config` l'importe) ; la logique est dans `commandes`.
Invariants portés : INV-COMMANDES-1.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ConfigCommandes:
    """`rex_tache` : identifiant de la tâche de développement de GoldenBrain (vide = `/rex` refusé)."""
    rex_tache: str = ""

    def __post_init__(self):
        if not isinstance(self.rex_tache, str) or len(self.rex_tache) > 200 or "\x00" in self.rex_tache:
            raise ValueError("commandes.rex_tache : identifiant de tâche (texte)")
