"""Session neuve par lot d'intégration (sessions courtes), désactivée par défaut.

Rôle : une tâche dont la fiche porte `session_par_lot: oui` ouvre une conversation neuve à chaque
message qui n'est pas une relance GoldenBrain. L'amorce du lot (branches à intégrer, citées par le
ticket source, et consigne de conclure) est jointe au message hors du texte humain ; un reçu est
tracé à la fin du lot. Le registre passe par la consigne de la conversation neuve, déjà en place.
Frontières : ne lance aucun harnais et n'écrit pas la session (c'est `moteur._tour`) ; ne fusionne
rien ; ne lit que la fiche du ticket source.
Invariants portés : INV-LOT-1.
"""

from __future__ import annotations

import datetime as dt

from . import fiches, integration, langues
from .vault import NonTrouve

LIMIT = 20_000  # INV-LOT-1 : caractères de l'amorce ; au-delà, les branches les plus anciennes sont écartées
SECTION = "Traces"  # même section que les traces de fiche (api_reflexes.SECTION)


def enabled(card: dict) -> bool:
    return str(card.get("session_par_lot") or "").strip().lower() == "oui"


def starts_batch(card: dict, text: str) -> bool:
    """Premier tour d'un lot : jamais une relance GoldenBrain, qui doit reprendre la conversation."""
    return enabled(card) and not text.startswith("[GoldenBrain")


def _source_card(engine, ident: str) -> dict:
    if not ident:
        return {}
    try:
        return fiches.lire_fiche(fiches.lire(engine.vault.tache(ident).chemin))
    except NonTrouve:
        return {}


def _body(cited: list[str], skipped: int) -> str:
    items = "\n".join(f"- {b}" for b in cited) or langues.t("serveur.lot.aucune")
    note = langues.t("serveur.lot.ecartees", n=skipped, limit=LIMIT) if skipped else ""
    return langues.t("serveur.lot.amorce", items=items, skipped=note)


def primer(engine, sending, text: str) -> str:
    """Amorce du lot placée devant le message. Hypothèse : les branches citées sont dans l'ordre
    chronologique, donc on écarte les premières quand l'amorce dépasse le plafond."""
    cited = integration.branches_citees(_source_card(engine, sending.de))
    skipped, body = 0, _body(cited, 0)
    while len(body) > LIMIT and cited:
        cited.pop(0)
        skipped += 1
        body = _body(cited, skipped)
    return f"{body}\n\n{text}"


def receipt(engine, ident: str, ok: bool) -> None:
    """Une ligne horodatée dans les traces de la tâche : la sortie du lot reste lisible sans ouvrir le journal."""
    issue = langues.t("serveur.lot.ok" if ok else "serveur.lot.echec")
    engine.vault.consigner(ident, SECTION, f"- {dt.datetime.now():%Y-%m-%d %H:%M} — "
                           + langues.t("serveur.lot.recu", issue=issue))
