"""Suppression d'une note sur geste humain : aperçu de ce qui la cite, puis rangement dans les archives.

Rôle : décrire ce que la suppression d'une note emporte (`preview`), puis la déplacer intacte sous
`Archives/supprimes/<AAAA-MM-JJ>/<chemin>` (`delete`) et tracer le geste au journal
`<données>/journal/suppressions.jsonl`. Aucune note n'est effacée et aucun texte n'est réécrit : les
citations qui la visaient deviennent des liens morts, et l'aperçu les nomme avant le geste.
Frontières : un seul `rename` sous le verrou d'écriture des notes (`notes._ECRITURE`) ; une tâche
refusée (sa suppression passe par `suppression.py`) ; le refus d'un agent est tenu par `api_notes`
(`api_suppression.humain_seul`).
Invariants portés : INV-SUPPR-2 (rangement, jamais d'effacement ; destination existante refusée,
INV-VAULT-2 ; citations listées avant le geste), INV-SUPPR-1 (geste humain), INV-NOTE-1 (chemin client
déjà validé par `notes.chemin_sur`).
"""

from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path

from . import langues, notes
from .vault import Conflit, NonTrouve, aujourdhui

ARCHIVES = "Archives/supprimes"


def _task_of(vault, p: Path):
    return next((t for t in vault.index()[0].values() if t.chemin == p), None)


def _check(vault, rel: str, p: Path) -> None:
    notes.est_note(rel)
    if not p.is_file():
        raise NonTrouve(langues.t("serveur.notes.introuvable", chemin=rel))
    if _task_of(vault, p) is not None:  # une tâche se supprime depuis sa fiche (INV-SUPPR-1)
        raise Conflit(langues.t("serveur.suppression_notes.est_tache", chemin=rel))


def _stored_path(rel: str) -> str:
    return f"{ARCHIVES}/{aujourdhui().isoformat()}/{rel}"


def preview(index, vault, rel: str, p: Path) -> dict:
    """Ce que le geste fera : chemin d'archive et notes qui citent celle-ci (liens qui deviendront morts)."""
    _check(vault, rel, p)
    return {"chemin": rel, "archive": _stored_path(rel), "cites_par": sorted(index.citant(rel) - {rel})}


def delete(index, vault, rel: str, p: Path, log_dir: Path) -> dict:
    """Range la note sous `Archives/supprimes/<date>/` (jamais d'écrasement) et la trace au journal."""
    _check(vault, rel, p)
    citants = sorted(index.citant(rel) - {rel})
    target = _stored_path(rel)
    q = vault.racine / target
    with notes._ECRITURE:  # même verrou que les écritures et déplacements de notes
        if q.exists():
            raise Conflit(langues.t("serveur.notes.destination_existe", chemin=target))  # INV-VAULT-2
        try:
            q.parent.mkdir(parents=True, exist_ok=True)
            os.rename(p, q)
        except OSError as e:
            raise Conflit(langues.t("serveur.suppression_notes.echec", erreur=e)) from e
        finally:
            vault._index = None
    index.maj(rel)  # la note sort de l'index tout de suite
    log_dir.mkdir(parents=True, exist_ok=True)
    entry = {"quand": dt.datetime.now().isoformat(timespec="seconds"), "qui": "moi", "quoi": "note",
             "cible": rel, "archive": target, "cites_par": citants}
    with (log_dir / "suppressions.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return {"chemin": rel, "archive": target, "cites_par": citants}
