"""Réglage de la synchronisation de la configuration des assistants : `[synchro_config]` de `config.toml`.

Rôle : porter l'adresse du dépôt git privé, le dossier du clone local et l'interrupteur.
Frontières : données seules, sans import du paquet (`config` l'importe) ; la logique est dans `synchro_config`.
Invariants portés : INV-SYNCCFG-1.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# INV-SYNCCFG-1 : une adresse qui commencerait par « - » passerait pour une option de git.
ADRESSE = re.compile(r"(https://|ssh://|git@|file://|/|[A-Za-z]:[\\/])[^\s\x00]{1,500}")


@dataclass
class ConfigSynchro:
    """`depot` : adresse du dépôt privé (vide = rien) ; `dossier` : clone local (vide = `<donnees>/etat/synchro-config`)."""
    depot: str = ""
    dossier: str = ""
    actif: bool = False

    def __post_init__(self):
        if not isinstance(self.actif, bool):
            raise ValueError("synchro_config.actif : vrai ou faux")
        if self.depot and not ADRESSE.fullmatch(self.depot):
            raise ValueError("synchro_config.depot : adresse git attendue (https://, ssh://, git@, file:// ou chemin)")
