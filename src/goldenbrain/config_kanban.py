"""Réglage du tableau des sujets (palier 2) : `[kanban]` de `config.toml`.

Rôle : porter le dossier du vault où vivent les sujets, un fichier Markdown par carte.
Frontières : données seules, sans import du paquet (`config` l'importe) ; la logique est dans `sujets`.
Invariants portés : INV-SUJETS-1.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ConfigKanban:
    """`dossier` : relatif à la racine du vault ; vide = `<conteneur du Manager>/sujets` (INV-SUJETS-1)."""
    dossier: str = ""

    def __post_init__(self):
        morceaux = str(self.dossier).replace("\\", "/").split("/")
        if not isinstance(self.dossier, str) or ".." in morceaux or self.dossier.startswith(("/", "\\")):
            raise ValueError("kanban.dossier : chemin relatif au vault, sans « .. »")
