"""Réglage de la dictée vocale : `[dictee]` de `config.toml`.

Rôle : porter la commande du programme local de transcription (whisper.cpp, etc.).
Frontières : données seules, sans import du paquet (`config` l'importe) ; la logique est dans `dictee`.
Invariants portés : INV-DICTEE-1.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ConfigDictee:
    """`commande` : programme externe, `{fichier}` (WAV) et `{langue}` (fr, en, de, es) substitués ; vide = voie du navigateur."""
    commande: str = ""

    def __post_init__(self):
        if not isinstance(self.commande, str) or len(self.commande) > 2000 or "\x00" in self.commande:
            raise ValueError("dictee.commande : ligne de commande (texte)")
