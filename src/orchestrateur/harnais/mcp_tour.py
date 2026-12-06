"""Fichier temporaire des serveurs MCP d'un tour.

Rôle : écrire, lisible du seul utilisateur, la sélection de serveurs qu'un assistant lit à son
démarrage ; l'effacer après le tour, et effacer au démarrage les restes d'un arrêt brutal.
Frontières : ne choisit pas les serveurs (`connecteurs.py`) ; ne journalise jamais le contenu, qui
peut porter un secret.
Invariants portés : INV-CONN-1.
"""

from __future__ import annotations

import json
import logging
import os
import uuid
from pathlib import Path

PREFIXE = "mcp-tour-"
JOURNAL = logging.getLogger(__name__)


def ecrire(dossier: str | Path, serveurs: dict) -> Path:
    cible = Path(dossier)
    cible.mkdir(parents=True, exist_ok=True)
    fichier = cible / f"{PREFIXE}{uuid.uuid4().hex}.json"
    fd = os.open(fichier, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"mcpServers": serveurs}, f)
    except BaseException:  # un fichier écrit à moitié peut déjà porter un secret
        effacer(fichier)
        raise
    return fichier


def effacer(fichier: Path | None) -> None:
    if fichier:
        try:
            fichier.unlink(missing_ok=True)
        except OSError:  # ne doit ni masquer l'issue du tour ni empêcher le démarrage ; la purge reprendra
            JOURNAL.warning("fichier de tour non effacé : %s", fichier.name)


def purger(dossier: str | Path) -> None:
    """Orphelins d'un serveur arrêté en plein tour."""
    for fichier in Path(dossier).glob(f"{PREFIXE}*.json"):
        effacer(fichier)
