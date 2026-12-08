"""Fichier temporaire des serveurs MCP d'un tour.

Rôle : écrire, lisible du seul utilisateur, la sélection de serveurs qu'un assistant lit à son
démarrage ; l'effacer après le tour, et effacer au démarrage les restes d'un arrêt brutal ; lire au
coffre les secrets que les références de cette sélection désignent (`environnement`).
Frontières : ne choisit pas les serveurs (`connecteurs.py`) ; ne journalise jamais le contenu, qui
peut porter un secret ; `environnement` est le seul endroit qui rend une valeur de secret.
Invariants portés : INV-CONN-1, INV-CONN-2.
"""

from __future__ import annotations

import json
import logging
import os
import uuid
from pathlib import Path

from .. import coffre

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


def ecrire_json(dossier: str | Path, genre: str, contenu: dict) -> Path:
    """Fichier JSON de tour (liste blanche, réglages de hook) : mêmes droits et mêmes purges que `ecrire`."""
    cible = Path(dossier)
    cible.mkdir(parents=True, exist_ok=True)
    fichier = cible / f"{PREFIXE}{genre}-{uuid.uuid4().hex}.json"
    fd = os.open(fichier, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(contenu, f)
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


def environnement(references: dict[str, str]) -> dict[str, str]:
    """Variables du tour qui portent les secrets : `{variable: fichier du coffre}` -> `{variable: valeur}`.

    INV-CONN-2 : la valeur va dans l'environnement du processus de l'assistant, jamais dans son
    argv ni dans un fichier ; un secret absent n'est pas posé.
    """
    sortie = {}
    for variable, fichier in references.items():
        valeur = coffre.lire("", Path(fichier))[0]
        if valeur:
            sortie[variable] = valeur
    return sortie
