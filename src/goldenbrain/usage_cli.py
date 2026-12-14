"""Commande `orch usage` : restitution locale du journal d'usage, ou purge par période.

Rôle : lire `usage.resumer` (gestes, écrans, parcours, délais, frictions, Manager) et l'imprimer en Markdown
ou en JSON ; `--purger JOURS` retire les événements plus anciens. Frontières : aucun réseau, aucune écriture hors
purge explicite ; ne montre rien que le journal ne contienne. Invariant : INV-USAGE-3 (poste seulement).
"""

from __future__ import annotations

import json

from . import config as configuration
from . import usage


def _tableau(title: str, lines: list[str]) -> list[str]:
    return [f"## {title}", *(lines or ["_aucun événement_"]), ""]


def _md(r: dict) -> str:
    def moy(v, unite):
        return "—" if v is None else f"{v} {unite}"

    sortie = [f"# Usage de GoldenBrain — {r['depuis_jours']} derniers jours", f"{r['evenements']} événement(s).", ""]
    sortie += _tableau("Gestes les plus fréquents", [f"- {n} × `{g}`" for g, n in r["gestes"]])
    sortie += _tableau("Écrans", [f"- `{e['ecran']}` : {e['visites']} visite(s), durée moyenne {moy(e['duree_moy_s'], 's')}" for e in r["ecrans"]])
    sortie += _tableau("Parcours typiques", [f"- {n} × {p}" for p, n in r["parcours"]])
    sortie += _tableau("Délais des gestes d'API", [f"- `{e['geste']}` : {e['appels']} appel(s), moyenne {moy(e['duree_moy_ms'], 'ms')}" for e in r["api_delais"]])
    t = r["tours"]
    sortie += _tableau("Tours d'agents", [f"- {t['nombre']} tour(s), durée moyenne {moy(t['duree_moy_s'], 's')}, attente en file moyenne {moy(t['attente_file_moy_s'], 's')}"])
    f = r["frictions"]
    sortie += _tableau("Frictions", [f"- retours arrière : {f['retours_arriere']}", f"- annulations ou relances : {f['annulations_relances']}"])
    sortie += _tableau("Manager", [f"- {n} × `{g}`" for g, n in r["manager"]])
    return "\n".join(sortie)


def command(a) -> int:
    cfg = configuration.charger(a.config)
    usage_log = usage.UsageLog(cfg.donnees, cfg.usage.mode)
    if a.purge is not None:
        print(f"{usage_log.purge(a.purge)} événement(s) plus anciens que {a.purge} jour(s) supprimé(s).")
        return 0
    r = usage.resumer(usage_log, a.since)
    print(json.dumps(r, ensure_ascii=False, indent=2) if a.format == "json" else _md(r))
    return 0
