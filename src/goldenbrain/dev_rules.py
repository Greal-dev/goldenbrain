"""Règles de développement écartées des tours qui n'en relèvent pas (INV-REGLES-1).

Claude Code charge les règles de `~/.claude/rules` à en-tête `paths:` dès qu'un tour lit un fichier de code,
quel que soit le genre de la tâche : environ 30 000 jetons (mesure du 13/12, claude 2.1.345). Une tâche
d'opération ou de pilotage les écarte par le réglage `claudeMdExcludes` ; les règles sans `paths:` restent.
"""
from __future__ import annotations

from pathlib import Path

from . import rangement

KEY = "excluded_rules"


def path_scoped(root: Path) -> list[str]:
    """Règles de `root` à en-tête `paths:`, sous leur chemin et sous leur cible si elles passent par un lien."""
    found: set[str] = set()
    for path in root.rglob("*.md"):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        head = text.split("\n---", 1)[0] if text.startswith("---") else ""
        if any(line.startswith("paths:") for line in head.splitlines()):
            found |= {str(path), str(path.resolve())}
    return sorted(found)


def for_turn(conf: dict, harness: str, task, root: Path | None = None) -> dict:
    """Conf du tour : les exclusions posées pour un tour Claude local d'une tâche à coup sûr non technique."""
    if harness != "claude" or conf.get("distant"):
        return conf
    if not rangement.non_technique(task.titre, genre=str(task.fm.get("genre") or "")):
        return conf
    excluded = path_scoped(root or Path.home() / ".claude" / "rules")
    return {**conf, KEY: excluded} if excluded else conf
