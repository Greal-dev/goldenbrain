"""Résumé court d'un projet (`Projets/<X>/_RESUME.md`) et agrégat d'une tâche (`orch resume <id>`).

Rôle : composer, à partir de l'index du vault, la synthèse N1 d'un projet (état, tâches ouvertes par statut, décisions en vigueur,
prochain pas, liens sans recopie) en 3 Ko au plus ; l'écrire à côté du `contexte.md` du projet à chaque trace (`orch tracer`) ; le pointer en
tête de la consigne de tour ; agréger pour un agent la situation, le registre et les dernières traces d'une tâche.
Frontières : n'écrit que `_RESUME.md`, fichier généré (type `resume-projet`) ; ne réécrit jamais une fiche
(INV-VAULT-1) ; une erreur ne fait jamais échouer une trace ni un tour (repli silencieux, journal).
Invariants portés : INV-RESUME-1 (3 Ko au plus), INV-RESUME-2 (régénéré à chaque trace, rétabli s'il manque, pointé en
tête de consigne), INV-RESUME-3 (corps = bloc N1 géré, dix lignes au plus), INV-VAULT-1.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
from pathlib import Path

from . import fiches, langues, logbook_files, registre

log = logging.getLogger(__name__)

NAME = "_RESUME.md"
BOUND = 3000  # octets : INV-RESUME-1
SYNTHESIS, SYNTHESIS_END = "<!-- orchestrateur:synthese -->", "<!-- orchestrateur:synthese-fin -->"  # N1 : INV-RESUME-3
MAX_LINES = 10  # N1 : dix lignes au plus à l'intérieur du bloc géré
SECTION = "Traces"  # nom de structure stable (comme api_reflexes.SECTION) : ne dépend pas de la langue réglée
TRACE = re.compile(r"^- (\d{4}-\d{2}-\d{2} \d{2}:\d{2}) — (.*)$")
DECISION = re.compile(r"(?i)^(d[ée]cision|r[ée]sultat)\b")
CHAMPS_FICHE = ("fait", "resultat", "situation", "reste", "prochain_pas")
TITLE_MAX, TEXT_MAX, STEP_MAX = 90, 160, 160
# Paliers (tâches listées, décisions listées) jusqu'à tenir dans BOUND.
PALIERS = ((30, 5), (15, 3), (8, 2), (4, 1), (0, 0))


def project_of(conteneur: str) -> str | None:
    """`Projets/<X>` pour un conteneur de tâche sous `Projets/` ; None ailleurs (casquettes, racine)."""
    parties = conteneur.split("/")
    return "/".join(parties[:2]) if len(parties) >= 2 and parties[0] == "Projets" else None


def traces(text: str) -> list[tuple[str, str]]:
    """(quand, texte) des lignes datées de la section « Traces », dans l'ordre de la fiche."""
    sortie, inside = [], False
    for line in text.split("\n"):
        if line.startswith("## "):
            inside = line[3:].strip() == SECTION
        elif inside and (m := TRACE.match(line.rstrip("\r"))):
            sortie.append((m.group(1), m.group(2).strip()))
    return sortie


def _short(text: str, n: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _shares(counts: dict[str, int], budget: int) -> dict[str, int]:
    """Places par statut, une à la fois à tour de rôle : un statut fourni n'évince pas les autres (INV-RESUME-3)."""
    shares = dict.fromkeys(counts, 0)
    while budget > 0 and (waiting := [k for k in sorted(counts) if shares[k] < counts[k]]):
        for status in waiting[:budget]:
            shares[status] += 1
        budget -= len(waiting)
    return shares


def _render(rel: str, now: str, total: int, open_tasks: dict[str, list], decisions: list,
            next: tuple | None, n_t: int, n_d: int) -> str:
    """Fichier `_RESUME.md` : H1 puis bloc N1 géré (INV-RESUME-3), ≤ MAX_LIGNES lignes dans le bloc."""
    name = rel.split("/")[-1]
    open_count = sum(len(v) for v in open_tasks.values())
    bloc = [f"- État : {total} tâches, {open_count} ouvertes, {total - open_count} closes"]
    shares = _shares({k: len(v) for k, v in open_tasks.items()}, n_t)
    for status in sorted(open_tasks):
        shown = open_tasks[status][:shares[status]]
        items = " ; ".join(f"[[{t.id}]] {_short(t.titre, TITLE_MAX)}" for t in shown)
        remainder = len(open_tasks[status]) - len(shown)
        suite = f" … {remainder} de plus" if items and remainder else ""
        bloc.append(f"- {status} ({len(open_tasks[status])})" + (f" : {items}" if items else "") + suite)
    if open_count > n_t:
        bloc.append(f"- … {open_count - n_t} autre(s) ouverte(s) (`orch chercher`)")
    room = max(0, MAX_LINES - len(bloc) - bool(next))  # le prochain pas garde sa ligne
    bloc += [f"- Décision {when[:10]} [[{ident}]] — {_short(text, TEXT_MAX)}"
             for when, ident, text in decisions[:min(n_d, room)]]
    if next:
        ident, step = next
        bloc.append(f"- Prochain pas : [[{ident}]] {_short(step, STEP_MAX)}")
    bloc = bloc[:MAX_LINES]
    return "\n".join(["---", "type: resume-projet", f"projet: {name}", f'genere: "{now}"', "tags: []", "---", "",
                      f"# Résumé — {name}", "", SYNTHESIS, *bloc, SYNTHESIS_END, ""])


def composer(vault, rel: str, now: str) -> str:
    """Texte de `_RESUME.md` pour le projet `rel` (`Projets/<X>`), 3 Ko au plus (INV-RESUME-1)."""
    taches = sorted((t for t in vault.index()[0].values() if project_of(t.conteneur) == rel), key=lambda t: t.id)
    open_tasks: dict[str, list] = {}
    for t in taches:
        if vault.ouverte(t):
            open_tasks.setdefault(t.statut, []).append(t)
    decisions, last, pas = [], {}, {}
    for t in taches:
        content = fiches.lire(t.chemin)
        tr = traces(logbook_files.read_with_log(t.chemin))  # INV-NIVEAUX-1 : traces au journal
        if tr:
            last[t.id] = max(q for q, _ in tr)
        decisions += [(when, t.id, text) for when, text in tr if DECISION.match(text)]
        if vault.ouverte(t):
            pas[t.id] = (fiches.lire_fiche(content).get("prochain_pas") or "").strip()
    decisions.sort(reverse=True)
    candidates = [i for i in last if pas.get(i)]
    next = None
    if candidates:
        ident = max(candidates, key=lambda i: last[i])
        next = (ident, pas[ident])
    text = ""
    for n_t, n_d in PALIERS:
        text = _render(rel, now, len(taches), open_tasks, decisions, next, n_t, n_d)
        if len(text.encode("utf-8")) <= BOUND:
            return text
    return text.encode("utf-8")[:BOUND].decode("utf-8", errors="ignore")  # garde de sécurité : ne devrait jamais servir


def _now() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M")


def regenerer(vault, ident: str) -> Path | None:
    """INV-RESUME-2 : (ré)écrit `Projets/<X>/_RESUME.md` du projet de la tâche ; None hors projet ou en cas d'erreur."""
    try:
        rel = project_of(vault.tache(ident).conteneur)
        if not rel:
            return None
        p = vault.racine / rel / NAME
        fiches.ecrire_atomique(p, composer(vault, rel, _now()))
        return p
    except Exception:  # noqa: BLE001 — un résumé manqué ne fait jamais échouer une trace ni un tour
        log.exception("résumé de projet non écrit (%s)", ident)
        return None


def instruction(vault, ident: str) -> str:
    """INV-RESUME-2 : mention en tête de la consigne de tour (chemin du résumé, rétabli s'il manque) ; vide hors projet."""
    try:
        rel = project_of(vault.tache(ident).conteneur)
        if not rel:
            return ""
        p = vault.racine / rel / NAME
        if not p.is_file():
            regenerer(vault, ident)
        if not p.is_file():
            return ""
        return "\n" + langues.t("serveur.resume.consigne", chemin=f"{rel}/{NAME}", id=ident)
    except Exception:  # noqa: BLE001 — la consigne ne fait jamais échouer un tour
        log.exception("consigne de résumé ignorée (%s)", ident)
        return ""


def resume_tache(vault, ident: str) -> dict:
    """`orch resume <id>` : situation de la fiche, registre et cinq dernières traces, lus à l'instant (lecture seule)."""
    t = vault.tache(ident)
    text = fiches.lire(t.chemin)
    fiche = fiches.lire_fiche(text)
    return {"id": ident, "titre": t.titre, "statut": t.statut,
            "fiche": {c: fiche.get(c) or "" for c in CHAMPS_FICHE},
            "registre": registre.vue(text),
            "traces": [{"quand": q, "texte": x} for q, x in
                       sorted(traces(logbook_files.read_with_log(t.chemin)), key=lambda x: x[0])[-5:]]}
