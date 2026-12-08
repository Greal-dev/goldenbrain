"""Accords humains en attente (INV-CONN-4) : lecture des demandes des hooks, réponse de la personne.

Rôle : le hook `harnais/garde_mcp.py` dépose, pour chaque appel d'outil d'écriture d'un connecteur, une demande
`<donnees>/etat/accords/<id>.demande.json` et attend `<id>.reponse` ; ce module liste ces demandes pour la page
Décisions, écrit la réponse (`oui` ou `non`) et purge les demandes abandonnées (hook tué par Claude).
Frontières : le dossier est la seule source (aucun état en mémoire) ; ne lance rien et ne décide jamais seul ;
ne touche qu'aux fichiers dont le nom est un uuid4 hexadécimal. Le nom d'outil et les arguments sont des données
non fiables (l'agent les a écrits) : ils ne sont ni interprétés ni journalisés ici, l'écran les affiche en texte.
Invariants portés : INV-CONN-4 (refus par défaut, réponse à usage unique, identifiant validé avant tout accès disque).
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from .harnais import garde_mcp

IDENTIFIANT = re.compile(r"[0-9a-f]{32}")  # fullmatch : « $ » tolérerait un « \n » final
MARGE = 30  # secondes : au-delà du délai du hook, la demande est abandonnée (le hook l'a déjà effacée s'il vit)


def dossier(donnees) -> Path:
    return Path(donnees) / "etat" / "accords"


def _effacer(*fichiers: Path) -> None:
    for f in fichiers:
        try:
            f.unlink()
        except OSError:
            pass


def _periodee(demande_le: float, delai: float, maintenant: float) -> bool:
    return maintenant > demande_le + delai + MARGE


def en_attente(donnees, maintenant: float | None = None) -> list[dict]:
    """Les demandes encore valables, la plus ancienne d'abord ; efface les périmées et les orphelines."""
    maintenant = time.time() if maintenant is None else maintenant
    d = dossier(donnees)
    if not d.is_dir():
        return []
    vues = []
    for f in sorted(d.iterdir()):
        identifiant = f.name.split(".", 1)[0]
        if not IDENTIFIANT.fullmatch(identifiant):
            continue
        try:
            if f.name.endswith(".demande.json"):
                brut = json.loads(f.read_text(encoding="utf-8"))
                demande_le, delai = float(brut["demande_le"]), float(brut["delai"])
                if _periodee(demande_le, delai, maintenant):
                    _effacer(f, d / f"{identifiant}.reponse")
                    continue
                if (d / f"{identifiant}.reponse").exists():
                    continue  # déjà répondue : le hook la lit et l'efface, la carte ne doit pas rester
                vues.append({"id": identifiant, "outil": str(brut.get("outil", "")),
                             "arguments": str(brut.get("arguments", "")),
                             "tache": str(brut.get("tache", "")), "demande_le": demande_le,
                             "echeance": demande_le + delai})
            elif f.name.endswith(".reponse") and maintenant - f.stat().st_mtime > garde_mcp.DELAI_ACCORD + MARGE:
                _effacer(f)  # réponse sans demande qui l'attende : jamais relue, jamais gardée
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sorted(vues, key=lambda v: v["demande_le"])


def repondre(donnees, identifiant: str, accord: bool) -> bool:
    """Écrit la réponse d'une demande en attente ; faux si l'identifiant est invalide, inconnu ou périmé.

    Une seule réponse par demande : la création est exclusive, une seconde réponse échoue.
    """
    if not isinstance(identifiant, str) or not IDENTIFIANT.fullmatch(identifiant):
        return False
    if identifiant not in {v["id"] for v in en_attente(donnees)}:
        return False
    chemin = dossier(donnees) / f"{identifiant}.reponse"
    temporaire = chemin.with_name(f"{identifiant}.reponse.tmp")
    try:
        # Contenu complet avant publication (le hook ne lit jamais une réponse vide) ; `link` échoue si une réponse existe déjà.
        fd = os.open(temporaire, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("oui" if accord else "non")
        os.link(temporaire, chemin)
    except OSError:
        return False
    finally:
        _effacer(temporaire)
    return True
