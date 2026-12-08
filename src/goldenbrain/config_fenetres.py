"""Réglage de la garde des fenêtres d'agents : `[fenetres]` de `config.toml`.

Rôle : porter le bureau virtuel où vont les fenêtres ouvertes par les agents (numéroté à partir de 1, comme
l'humain le voit ; 0 désactive la garde).
Frontières : données seules, sans import du paquet (`config` l'importe) ; la logique est dans `fenetres`.
Invariants portés : INV-FENETRES-1.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ConfigFenetres:
    """`bureau` : bureau virtuel cible des fenêtres d'agents, de 1 à 36 ; 0 : garde désactivée."""
    bureau: int = 4

    def __post_init__(self):
        if isinstance(self.bureau, bool) or not isinstance(self.bureau, int) or not 0 <= self.bureau <= 36:
            raise ValueError("fenetres : bureau entier de 0 (désactivé) à 36")
