"""Indicateur de gain de mémoire : fichiers et volume sortis des notes lues par les agents.

Rôle : relire les journaux `suppressions.jsonl` et `regroupements.jsonl` et chiffrer ce que les suppressions
et les regroupements ont retiré des notes indexées (annuaires, recherche). Lecture seule : ni le vault ni les
journaux ne sont modifiés.
Frontières : ne mesure pas les lectures réelles d'un agent ; hypothèse retenue : une note archivée ne figure
plus dans l'index. Les tailles sont relues sur le disque, jamais estimées (INV-FOOTPRINT-1).
"""

import json
from pathlib import Path

SUPPRESSIONS = "suppressions.jsonl"
REGROUPEMENTS = "regroupements.jsonl"


def _entries(log_dir: Path, name: str) -> list[dict]:
    """Lignes du journal lues tolérantes : une ligne abîmée est ignorée, jamais fatale."""
    path = log_dir / name
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def _measure(root: Path, rels: list[str]) -> dict:
    """Nombre de fichiers présents et leur volume, relevés sur le disque."""
    count = size = 0
    for rel in dict.fromkeys(rels):  # sans doublon, ordre conservé
        path = root / rel
        if path.is_file():
            count += 1
            size += path.stat().st_size
    return {"files": count, "bytes": size}


def gain(root: Path, log_dir: Path) -> dict:
    """Ce que les suppressions et regroupements ont retiré, moins ce qu'ils ont créé."""
    deletions = _entries(log_dir, SUPPRESSIONS)
    merges = _entries(log_dir, REGROUPEMENTS)
    removed = _measure(root, [e.get("archive", "") for e in deletions]
                       + [a for e in merges for a in e.get("archives", [])])
    created = _measure(root, [e.get("cible", "") for e in merges])
    return {
        "deletions": len(deletions),
        "merges": len(merges),
        "removed": removed,
        "created": created,
        "net": {"files": removed["files"] - created["files"],
                "bytes": removed["bytes"] - created["bytes"]},
    }
