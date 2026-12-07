"""Liens `[titre](#t=<id>)` vers les tâches dans le texte du manager.

Rôle : dégrader en texte simple un lien dont l'id n'existe pas, retirer le lien pour Telegram.
Frontières : texte seul ; l'existence d'un id est jugée par le vault passé en argument ; le rendu est dans `web/md.js`.
Invariants portés : INV-MANAGER-3.
"""

from __future__ import annotations

import re

LIEN = re.compile(r"\[([^\]\n]*)\]\(#t=([^)\s]+)\)")


def degrader(texte: str, vault) -> str:
    """INV-MANAGER-3 : le manager peut inventer un id ; sans tâche correspondante, le lien devient son titre."""
    if "(#t=" not in texte:
        return texte
    connues = vault.index()[0]
    return LIEN.sub(lambda m: m.group(0) if m.group(2) in connues else m.group(1), texte)


def sans_liens(texte: str) -> str:
    """INV-MANAGER-3 : `#t=` n'a de sens que dans GoldenBrain ; Telegram reçoit le titre seul (aucune adresse publique n'est réglée)."""
    return LIEN.sub(r"\1", texte)
