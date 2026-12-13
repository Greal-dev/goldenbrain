"""Vue par étiquette : tout ce qui porte un mot, avec le dernier résultat de chacun, en une seule lecture.

Rôle : assembler, pour une étiquette, les tâches et routines qui la portent (routines d'abord, ouvertes d'abord,
puis les fermées récentes) : fil d'Ariane, statut, première phrase du résultat de la fiche (sinon du « fait »),
date de mise à jour, autres étiquettes ; pour une routine : programme, pause, dernière et prochaine exécution.
Frontières : lecture seule — index du vault, `etiquettes`, `Routines.public` ; n'exécute rien (les exécutions
passent par `/api/routines/{id}/executer`). Les conversations de conteneur (INV-PILOTAGE-1) en sont exclues.
Invariants portés : INV-ETIQUETTE-4 (la vue d'une étiquette est en lecture seule ; mot inconnu = liste vide ;
fermées bornées à 30 jours et 40 lignes en tout, pour que la page reste lisible). Pour `recent` : INV-RECENT-2.
"""

from __future__ import annotations

import datetime as dt
import re
from contextlib import suppress

from . import etiquettes, recent, routines
from .vault import aujourdhui

CLOSED_DAYS = 30
MAX_LINES = 40
MAX_RESULT = 1500


def premiere_phrase(text: str) -> str:
    text = " ".join(str(text or "").split())
    m = re.search(r"[.!?…](?:\s|$)", text)
    return text[:m.end()].strip() if m else text


def _day(v) -> dt.date | None:
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    try:
        return dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _recent(engine, finished: bool = False) -> dict:
    """Vue « Récent » (INV-RECENT-2) : liste plate sans routine, du dernier message humain le plus récent au plus ancien."""
    vault = engine.vault
    parents = vault._parents(vault.index()[0])
    lines = [{"id": x["id"], "titre": x["tache"].titre, "statut": x["tache"].statut, "etat": x["etat"], "ouverte": x["ouverte"],
               "fil": vault.fil_ariane(x["id"], parents)[-3:], "dernier": x["quand"].isoformat(timespec="seconds"),
               "autres": [m for m in etiquettes.de(x["tache"].fm) if m != recent.MOT], "routine": None}
              for x in recent.selection(engine, terminees=finished)]
    return {"mot": recent.MOT, "consigne": engine.etiquettes.consigne(recent.MOT), "taches": lines[:recent.MAX_LIGNES]}


def assembler(engine, word: str, finished: bool = False) -> dict:
    word = etiquettes.normaliser(word)
    if word == recent.MOT:
        return _recent(engine, finished)
    vault = engine.vault
    taches = vault.index()[0]
    parents = vault._parents(taches)
    limit = aujourdhui() - dt.timedelta(days=CLOSED_DAYS)
    lines, mtime_by_id = [], {}
    for ident, t in taches.items():
        if t.pilotage or word not in etiquettes.de(t.fm):
            continue
        day = _day(t.fm.get("updated"))
        is_open = vault.ouverte(t)
        if not is_open and not (day and day >= limit):
            continue
        result = t.fiche.get("resultat") or t.fiche.get("fait") or ""
        line = {"id": ident, "titre": t.titre, "statut": t.statut, "ouverte": is_open,
                 "fil": vault.fil_ariane(ident, parents)[-3:],
                 "resultat": " ".join(str(result).split())[:MAX_RESULT],
                 "phrase": premiere_phrase(result), "maj": day.isoformat() if day else None,
                 "autres": [m for m in etiquettes.de(t.fm) if m != word], "routine": None}
        if routines.est_routine(t):
            p = engine.routines.public(ident, t)
            line["routine"] = {"programme": p["programme"], "en_pause": p["etat"] == routines.EN_PAUSE,
                                "prochaine": p["prochaine"], "derniere": p["derniere"], "erreur": p["erreur"],
                                "en_cours": engine.etat_de(ident) in routines.OCCUPEE}
        lines.append(line)
        with suppress(OSError):
            mtime_by_id[ident] = t.chemin.stat().st_mtime  # dernière activité : départage les tâches du même jour
    lines.sort(key=lambda x: (x["routine"] is None, not x["ouverte"],
                               -(_day(x["maj"]) or dt.date.min).toordinal(), -mtime_by_id.get(x["id"], 0), x["titre"].casefold()))
    return {"mot": word, "consigne": engine.etiquettes.consigne(word), "taches": lines[:MAX_LINES]}
