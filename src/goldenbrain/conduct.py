"""Agents de conduite : un persona affecté à une tâche oriente la manière de la produire.

Rôle : résoudre l'agent d'une tâche (`agent:` de sa fiche, sinon `[team] default_agent`) et fournir
le complément de consigne (mandat et focus, courts) ajouté au tour.
Frontières : lit le registre d'équipe, n'écrit rien ; ne choisit ni le harnais ni le modèle (INV-ECO-1 inchangé).
Invariants portés : INV-CONDUCT-1 (agent absent, inactif ou non de conduite : consigne vide, sans erreur ;
un persona de conduite n'est jamais un regard), INV-CONDUCT-2 (la consigne est reconstruite à chaque tour :
un changement d'agent vaut au tour suivant, sans nouvelle session ; pas d'héritage du parent).
"""

from __future__ import annotations

import logging

from . import langues
from .vault import Invalide, NonTrouve

log = logging.getLogger(__name__)


def agent_of(fm: dict, default: str) -> str:
    """Agent demandé par la fiche, sinon le défaut ; chaîne vide = aucun agent (INV-CONDUCT-2)."""
    return str(fm.get("agent") or "").strip() or default.strip()


def of_task(fm: dict, team, default: str) -> dict | None:
    """Persona de conduite effectif de la tâche, ou None (INV-CONDUCT-1)."""
    ident = agent_of(fm, default)
    if not ident:
        return None
    try:
        p = team.lire(ident)
    except (NonTrouve, Invalide):
        log.warning("agent de conduite introuvable, ignoré : %s", ident)
        return None
    return p if p["conduct"] and p["actif"] else None


def instruction(config, fm: dict, team) -> str:
    """Complément de consigne (avec son séparateur) ; vide sans agent de conduite effectif."""
    if not config.interface.actif("equipe"):
        return ""
    p = of_task(fm, team, config.equipe.default_agent)
    if p is None:
        return ""
    lines = [langues.t("serveur.conduct.consigne", nom=p["nom"], mandat=p["mandat"], focus=p["focus"])]
    if p["subagents"]:
        lines.append(langues.t("serveur.conduct.sous_agents"))
    return "\n\n" + "\n".join(lines)
