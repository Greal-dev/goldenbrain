"""Réglage de l'hygiène mémoire des agents : `[hygiene]` de `config.toml`.

Rôle : porter les délais de purge des dossiers temporaires par tâche, le seuil de remplissage de `/tmp`,
l'inactivité exigée d'une entrée de `/tmp` avant son déplacement et la durée de vie de la corbeille.
Frontières : données seules, sans import du paquet (`config` l'importe) ; la logique est dans `hygiene`.
Invariants portés : INV-HYGIENE-2, INV-HYGIENE-3.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ConfigHygiene:
    """`delai_h` : heures après la conclusion d'une tâche avant de vider son dossier temporaire ; `inactif_h` :
    heures d'inactivité d'une tâche ouverte avant de le vider ; `tmp_max_pct` : remplissage de `/tmp` (tmpfs)
    qui déclenche la garde ; `tmp_inactif_h` : inactivité d'une entrée de `/tmp` avant déplacement ;
    `corbeille_j` : jours de conservation de la corbeille."""
    delai_h: float = 24
    inactif_h: float = 72
    tmp_max_pct: float = 50
    tmp_inactif_h: float = 12
    corbeille_j: float = 7

    def __post_init__(self):
        if not (0 < self.delai_h and 0 < self.inactif_h and 1 <= self.tmp_max_pct <= 99
                and 0 < self.tmp_inactif_h and 0 < self.corbeille_j):
            raise ValueError("hygiene : delai_h, inactif_h, tmp_inactif_h, corbeille_j positifs ; tmp_max_pct de 1 à 99")
