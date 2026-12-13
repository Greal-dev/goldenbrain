"""Sous-agents temporaires d'une tâche de développement (INV-SUBAGENT-1).

Rôle : pour une tâche de nature « développement », la consigne permet des sous-agents parallèles
(modèle explicite) à l'intérieur du tour. Un tour qui en lance doit consigner dans la section
« Traces » ce que chacun a établi ; sinon GoldenBrain le relance une fois, puis le bloque.
Frontières : ce module ne lance aucun sous-agent (c'est le harnais) ; la garde de cohérence (un sous-agent
ne sert jamais un sujet tenu par une autre tâche) reste textuelle, dans la consigne. Le compteur de
sous-agents vit sur le Tour (moteur.py) ; la relance passe par `Moteur.soumettre`.
Invariants portés : INV-SUBAGENT-1 (sous-agents du développement : consigne, trace obligatoire, relance bornée).
"""

from __future__ import annotations

from . import langues, logbook_files, rangement
from .vault import NonTrouve

DEV = "developpement"  # nature de tâche visée (rangement.nature_de)
SECTION = "Traces"  # même nom de structure que api_reflexes.SECTION


def is_dev(task) -> bool:
    return rangement.nature_de(task) == DEV


def guidance(task) -> str:
    """INV-SUBAGENT-1 : règle jointe à la consigne des seules tâches de développement."""
    return "\n" + langues.t("serveur.subagents.consigne") if is_dev(task) else ""


def traces(page: str) -> int:
    """Nombre de lignes de liste sous la section « Traces » de la fiche."""
    count, inside = 0, False
    for line in page.splitlines():
        if line.startswith("## "):
            if inside:
                break
            inside = line.rstrip() == f"## {SECTION}"
        elif inside and line.startswith("- "):
            count += 1
    return count


def traces_of(vault, ident: str) -> int:
    try:
        path = vault.tache(ident).chemin
        return traces(path.read_text(encoding="utf-8")) + traces(logbook_files.read_log(path))  # INV-NIVEAUX-1
    except (NonTrouve, OSError):
        return 0


def note(tour, tracking: dict) -> None:
    """Retient le sous-agent qui démarre dans le tour (sa fin ne le retire pas)."""
    item = tracking.get("sous_agent")
    if isinstance(item, dict) and item.get("id") and not item.get("fin"):
        tour.subagents.add(str(item["id"]))


def retry_message() -> str:
    return langues.t("serveur.subagents.relance")


def block_reason() -> str:
    return langues.t("serveur.subagents.motif")


class Gate:
    """INV-SUBAGENT-1 : tour de développement avec sous-agents et sans nouvelle trace : relance une fois, puis bloque."""

    def __init__(self) -> None:
        self.retried: set[str] = set()

    def verdict(self, vault, ident: str, tour) -> str | None:
        try:
            task = vault.tache(ident)
        except NonTrouve:
            return None
        if not (tour and not tour.arrete and tour.subagents and is_dev(task)) \
                or traces_of(vault, ident) > tour.traces_start:
            self.retried.discard(ident)
            return None
        if ident in self.retried:
            return "block"
        self.retried.add(ident)
        return "retry"

    def redo(self, engine, ident: str) -> None:
        engine.soumettre(ident, retry_message())
