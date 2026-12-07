"""Garde des outils MCP d'un tour Claude Code : hook PreToolUse à liste blanche, fermé par défaut.

Rôle : appelé par Claude Code avant chaque appel d'outil d'un connecteur déclaré (`mcp__<serveur>__.*`) ;
lit l'appel sur l'entrée standard (JSON) et répond `allow` seulement si son nom figure dans la liste
blanche du tour (fichier passé en argument, écrit à 0600 par `harnais/claude.py`) ; sinon `deny`.
Frontières : ne décide rien d'autre (ni les arguments de l'appel, ni le contenu de la réponse) ; tout ce
qui ne se lit pas correctement est refusé. Aucun secret ici : la liste ne porte que des noms d'outils.
Invariants portés : INV-CONN-3 (outil inconnu ou nouveau = écriture, donc refusé ; le classement pose par
la personne seule).
Usage : python garde_mcp.py <liste.json>   (sortie : une décision JSON, sur stdout)
"""

from __future__ import annotations

import json
import sys


def decision(liste: str, appel: str) -> dict:
    """La décision de hook pour un appel ; `deny` pour tout ce qui n'est pas explicitement autorisé."""
    try:
        with open(liste, encoding="utf-8") as f:
            autorises = set(json.load(f).get("autorises", []))
        nom = json.loads(appel).get("tool_name", "")
    except (OSError, ValueError, AttributeError):
        return {"permissionDecision": "deny", "permissionDecisionReason": "garde illisible : refus"}
    if isinstance(nom, str) and nom in autorises:
        return {"permissionDecision": "allow"}
    return {"permissionDecision": "deny", "permissionDecisionReason": "outil non autorisé pour ce tour (classé écriture ou inconnu)"}


def main(argv: list[str]) -> int:
    appel = sys.stdin.read()
    sortie = decision(argv[1] if len(argv) > 1 else "", appel)
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", **sortie}}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
