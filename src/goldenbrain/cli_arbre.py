"""Sortie de `orch arbre` : aperçu borné par défaut, liste complète par `--tout`.

Rôle : ramener la sortie de l'arbre des tâches ouvertes à un aperçu de `PREVIEW_BYTES` (8 Ko) quand l'agent
ne demande pas la liste complète. Une liste de 50 Ko lue en entier coûte ≈ 15 000 jetons à chaque appel
(étude de performance du 11 décembre, rang 1).
Frontières : mise en forme seule, côté CLI ; ne lit ni n'écrit rien, n'appelle pas le serveur.
Invariants portés : aucun (la sortie complète reste accessible par `--tout`, qui ne change rien au contenu).
"""

from __future__ import annotations

PREVIEW_BYTES = 8192


def bound_lines(lines: list[str], everything: bool = False) -> list[str]:
    """Lignes de l'arbre, coupées à `PREVIEW_BYTES` octets sauf avec `everything` ; la coupe dit où voir la suite."""
    if everything:
        return lines
    kept, size = [], 0
    for index, line in enumerate(lines):
        size += len(line.encode("utf-8")) + 1
        if size > PREVIEW_BYTES:
            remainder = len(lines) - index
            return kept + [f"… {remainder} ligne(s) masquée(s) (aperçu de 8 Ko) : `orch arbre --tout` pour la liste complète"]
        kept.append(line)
    return kept
