"""Garde des outils MCP d'un tour Claude Code : hook PreToolUse à liste blanche, fermé par défaut.

Rôle : appelé par Claude Code avant chaque appel d'outil d'un connecteur déclaré (`mcp__<serveur>__.*`) ;
lit l'appel sur l'entrée standard (JSON) et répond selon trois classes (fichier passé en argument, écrit à
0600 par `harnais/claude.py`) : `autorises` (lecture) passent ; `soumis` (écriture ou inconnu, vus sur un
connecteur du tour) attendent l'accord de la personne ; tout le reste est refusé d'office.
L'accord passe par un dossier : le hook y écrit `<id>.demande.json` (outil, arguments complets, tâche), puis
attend `<id>.reponse` ; le serveur y répond depuis la page Décisions. Le tour reste en attente tout ce temps.
Frontières : ne décide rien d'autre (ni le contenu de la réponse de l'outil) ; tout ce qui ne se lit pas
correctement est refusé, et un silence passé `DELAI_ACCORD` vaut refus. Aucun secret ici : la liste ne porte
que des noms d'outils, la demande que l'appel que la personne doit juger.
Invariants portés : INV-CONN-3 (outil inconnu ou nouveau = écriture, donc jamais passé seul ; le classement
pose par la personne seule), INV-CONN-4 (accord humain : refus par défaut, délai borné, réponse à usage unique).
Usage : python garde_mcp.py <liste.json>   (sortie : une décision JSON, sur stdout)
"""
from __future__ import annotations

import json
import os
import sys
import time
import uuid

DELAI_ACCORD = 600  # secondes : décision de la personne (10 min, tâche assistant-telegram du 07/12) ; passé ce délai, refus
PAS = 0.5  # sondage du fichier de réponse
LIMITE_ARGUMENTS = 20000  # caractères : au-delà, l'appel n'est pas jugeable par la personne, refus d'office (sans demande)


def _refus(motif: str) -> dict:
    return {"permissionDecision": "deny", "permissionDecisionReason": motif}


def demander(accords: str, appel: dict, delai: float = DELAI_ACCORD, pas: float = PAS) -> bool:
    """Dépose la demande, attend la réponse ; vrai seulement si la personne a répondu `oui` à temps.

    Les deux fichiers sont effacés en toute issue : la réponse sert une fois, une demande abandonnée
    (hook tué par Claude) est purgée par le serveur (`accords.py`).
    """
    identifiant = uuid.uuid4().hex
    demande = os.path.join(accords, f"{identifiant}.demande.json")
    reponse = os.path.join(accords, f"{identifiant}.reponse")
    arguments = json.dumps(appel.get("tool_input", {}), ensure_ascii=False)
    try:
        os.makedirs(accords, mode=0o700, exist_ok=True)
        fd = os.open(demande + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"outil": appel.get("tool_name", ""), "arguments": arguments,
                       "tache": os.environ.get("ORCH_TACHE", ""),
                       "demande_le": time.time(), "delai": delai}, f)
        os.replace(demande + ".tmp", demande)  # publié d'un coup : le serveur ne lit jamais une demande à moitié écrite
        fin = time.monotonic() + delai
        while time.monotonic() < fin:
            if os.path.exists(reponse):
                with open(reponse, encoding="utf-8") as f:
                    return f.read().strip() == "oui"
            time.sleep(pas)
        return False
    except (OSError, ValueError):
        return False
    finally:
        for fichier in (demande + ".tmp", demande, reponse):
            try:
                os.unlink(fichier)
            except OSError:
                pass


def decision(liste: str, entree: str) -> dict:
    try:
        with open(liste, encoding="utf-8") as f:
            contenu = json.load(f)
        autorises, soumis = set(contenu.get("autorises", [])), set(contenu.get("soumis", []))
        accords = contenu.get("accords", "")
        appel = json.loads(entree)
        nom = appel.get("tool_name", "")
    except (OSError, ValueError, AttributeError, TypeError):
        return _refus("garde illisible : refus")
    if not isinstance(nom, str):
        return _refus("appel illisible : refus")
    if nom in autorises:
        return {"permissionDecision": "allow"}
    if nom in soumis and accords:
        if len(json.dumps(appel.get("tool_input", {}), ensure_ascii=False)) > LIMITE_ARGUMENTS:
            return _refus("arguments trop longs pour être jugés : refus")
        if demander(accords, appel):
            return {"permissionDecision": "allow"}
        return _refus("accord refusé ou sans réponse dans le délai : refus")
    return _refus("outil non autorisé pour ce tour (inconnu ou hors de la sélection)")


def main(argv: list[str]) -> int:
    entree = sys.stdin.read()
    sortie = decision(argv[1] if len(argv) > 1 else "", entree)
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", **sortie}}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
