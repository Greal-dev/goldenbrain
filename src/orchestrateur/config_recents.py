"""Réglage `[recents]` : durée d'une tâche dans la vue « Récent ».

Rôle : porter et valider `jours`, lu par `recent.py` ; module à part pour garder `config.py` sous 500 lignes.
Frontières : aucune lecture de fichier, aucun calcul de date.
Invariants portés : INV-RECENT-3.
"""

from dataclasses import dataclass


@dataclass
class ConfigRecents:
    jours: int = 3  # INV-RECENT-3 : sans activité depuis ce nombre de jours, la tâche sort de « Récent »

    def __post_init__(self):
        if not 1 <= self.jours <= 365:
            raise ValueError(f"recents.jours hors de 1 à 365 : {self.jours}")
