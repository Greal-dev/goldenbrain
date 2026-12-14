"""Documents liés — notes du vault : lesquelles sont des documents, et les chemins cités par la fiche d'une tâche.

Rôle : écarter les fichiers de pilotage et de configuration, qui ne sont pas des documents liés (`ecarte`), et relever à la
lecture les fichiers existants que le bloc géré de la fiche cite (Fait, Résultat, livrables) : chemins absolus ou
relatifs au vault, wikilinks `[[…]]`, nature « cite ».
Frontières : lecture seule (la fiche n'est jamais réécrite, INV-VAULT-1) ; ne dépend pas de `documents.py`, qui l'appelle.
Invariants portés : INV-DOCS-1, INV-VAULT-1.
"""

from __future__ import annotations

import datetime as dt
import fnmatch
import os
import re
from pathlib import Path

from . import documents_web, fiches, notes

NOMS_PILOTAGE = {"claude.md", "agents.md", "gemini.md", "memory.md", "skill.md"}  # registre explicite (INV-DOCS-1), testé
DOSSIERS_PILOTAGE = {"skills", "rules", "memory"}  # où qu'ils soient
DOSSIERS_VAULT = {"taches", "archives", "_meta"}  # dans le vault
_WIKI = re.compile(r"\[\[([^\]|#\n]+)(?:[|#][^\]\n]*)?\]\]")
_TICS = re.compile(r"`([^`\n]+)`")
_ABSOLU = re.compile(r"(?<![\w/.~\-])(/[^\s`'\"<>()\[\]|,;]+)")
_RELATIF = re.compile(r"(?<![\w/.~\-])([\w\-À-ÿ.]+(?:/[\w\-À-ÿ.]+)+\.\w{1,5})(?![\w/])")


def ecarte(config, chemin: str, racine, ecrit: bool = False) -> bool:
    """INV-DOCS-1 : fichier de pilotage ou de configuration, jamais un artefact : CLAUDE.md, AGENTS.md, mémoires, skills,
    règles, `taches/`, `archives/`, `_meta/` du vault, dossiers exclus du vault ; `contexte.md` seulement en lecture."""
    p = Path(chemin)
    nom = p.name.casefold()
    if nom in NOMS_PILOTAGE or {s.casefold() for s in p.parts[:-1]} & DOSSIERS_PILOTAGE:
        return True
    try:
        rel = os.path.relpath(chemin, racine).replace(os.sep, "/")
    except ValueError:
        return False  # autre lecteur (Windows) : hors vault, comme un chemin en `../`
    if rel.startswith("../") or rel == "..":
        return False  # hors vault : seuls les noms et dossiers de pilotage ci-dessus
    if {s.casefold() for s in rel.split("/")[:-1]} & DOSSIERS_VAULT or (nom == config.vault.contexte.casefold() and not ecrit):
        return True
    return (notes.exclu(rel, config.notes.exclure) or any(fnmatch.fnmatch(rel, m) for m in config.vault.exclure))


def _candidats(texte: str) -> list[tuple[str, bool]]:
    """(brut, wikilink ?) de chaque chemin ou lien que le texte cite."""
    sortie = [(m.group(1).strip(), True) for m in _WIKI.finditer(texte)]
    sans = _WIKI.sub(" ", texte)
    sortie += [(m.group(1).strip(), False) for m in _TICS.finditer(sans)]
    sans = _TICS.sub(" ", sans)
    sortie += [(m.group(1).rstrip(".:)"), False) for m in (*_ABSOLU.finditer(sans), *_RELATIF.finditer(sans))]
    return sortie


def _par_nom(racine: Path, nom: str) -> Path | None:
    """Wikilink réduit à un nom : première note de ce nom (dossiers cachés écartés), comme Obsidian."""
    for p in racine.rglob(f"{nom}.md"):
        if not any(s.startswith(".") for s in p.relative_to(racine).parts):
            return p
    return None


def _resoudre(racine: Path, brut: str, wiki: bool) -> str | None:
    if not brut or "\x00" in brut or ".." in Path(brut.replace("\\", "/")).parts:
        return None
    v = os.path.expanduser(brut)
    bases = [Path(v)] if os.path.isabs(v) else [racine / v]
    if wiki or not os.path.splitext(v)[1]:
        bases.append(Path(bases[0].as_posix() + ".md"))
    for p in bases:
        if p.is_file():
            return os.path.normpath(p)
    if wiki and "/" not in brut and (p := _par_nom(racine, brut)):
        return os.path.normpath(p)
    return None


def cites(moteur, t, retires: set[str], regle) -> list[dict]:
    """Fichiers existants cités par le bloc géré de la fiche `t` (nature « cite », date = dernière modification du fichier).
    `regle(chemin)` : la règle « document » appliquée à chaque chemin."""
    try:
        texte = fiches.lire(t.chemin)
    except OSError:
        return []
    fiche = fiches.lire_fiche(texte)
    morceaux = [fiche["fait"], fiche["resultat"]]
    if bornes := fiches.bornes_livrables(texte):
        morceaux.append(texte[bornes[0]:bornes[1]])
    racine, vus, sortie = Path(moteur.vault.racine), set(), []
    for brut, wiki in _candidats("\n".join(morceaux)):
        p = _resoudre(racine, brut, wiki)
        k = p and os.path.normcase(p)
        if not p or k in vus or k in retires or not regle(p):
            continue
        vus.add(k)
        sortie.append({"chemin": p, "nature": "cite",
                       "date": dt.datetime.fromtimestamp(os.path.getmtime(p)).strftime("%Y-%m-%d %H:%M")})
    return sortie


def liens(t, retires: set[str]) -> list[dict]:
    """Liens web des espaces de travail cités par le bloc géré de la fiche `t` (nature « cite », date = dernière
    modification de la fiche). Même périmètre que `cites` : Fait, Résultat et livrables."""
    try:
        texte = fiches.lire(t.chemin)
        date = dt.datetime.fromtimestamp(os.path.getmtime(t.chemin)).strftime("%Y-%m-%d %H:%M")
    except OSError:
        return []
    fiche = fiches.lire_fiche(texte)
    morceaux = [fiche["fait"], fiche["resultat"]]
    if bornes := fiches.bornes_livrables(texte):
        morceaux.append(texte[bornes[0]:bornes[1]])
    return [{"chemin": u, "nature": "cite", "date": date}
            for u in documents_web.extract("\n".join(morceaux)) if u not in retires]
