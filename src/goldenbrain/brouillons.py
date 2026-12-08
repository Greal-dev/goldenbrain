"""Brouillons du composeur : un fichier JSON par tâche, hors fiche du vault.

Rôle : garder le texte préparé dans la barre de message d'une tâche (jamais envoyé, jamais dans le fil) pour le
restituer sur n'importe quel appareil.
Frontières : lit et écrit `<donnees>/etat/brouillons/<id>.json` seulement ; aucun accès au vault ni au moteur.
Invariants portés : INV-BROUILLON-1, INV-VAULT-1 (la fiche n'est jamais touchée), INV-VAULT-2 (écriture atomique).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from . import fiches

PLAFOND = 64 * 1024  # octets UTF-8 : un brouillon n'est pas un document


def _chemin(config, ident: str) -> Path:
    return config.donnees / "etat" / "brouillons" / (quote(ident, safe="") + ".json")


def lire(config, ident: str) -> dict:
    try:
        d = json.loads(_chemin(config, ident).read_text(encoding="utf-8"))
        return {"texte": str(d.get("texte") or ""), "maj": str(d.get("maj") or "")}
    except (OSError, ValueError, AttributeError):
        return {"texte": "", "maj": ""}


def ecrire(config, ident: str, texte: str) -> dict:
    """Pose le brouillon ; une saisie vide l'efface (INV-BROUILLON-1)."""
    if not texte.strip():
        effacer(config, ident)
        return {"texte": "", "maj": ""}
    c = _chemin(config, ident)
    c.parent.mkdir(parents=True, exist_ok=True)
    d = {"texte": texte, "maj": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    fiches.ecrire_atomique(c, json.dumps(d, ensure_ascii=False))
    return d


def effacer(config, ident: str) -> None:
    _chemin(config, ident).unlink(missing_ok=True)
