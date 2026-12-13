"""Fichier du journal sur disque : pose d'une ligne, lecture, clé `journal:` de la fiche.

Rôle : point d'écriture unique du journal d'une tâche (demandes, traces) dans son fichier compagnon
`<projet>/journal/<tâche>.md`, et lecture des traces pour les livrables. Le calcul du text est dans
`logbook` (pur) ; ce module ne fait que les E/S et la clé de lien dans la fiche.
Frontières : n'écrit que le journal et la clé `journal:` de la tâche (le N1 de la tâche est
régénéré par `niveaux.write_task`). Ne lit jamais le journal pour une lecture d'ensemble.
Invariants portés : INV-NIVEAUX-1 (journal hors de la lecture d'office), INV-VAULT-1 (la fiche n'est
modifiée que par sa clé gérée), INV-VAULT-2 (écriture atomique, via `fiches.ecrire_atomique`).
"""

from __future__ import annotations

import datetime
from pathlib import Path

from goldenbrain import fiches, logbook, niveaux


def read_log(task_path: Path) -> str:
    """Texte du journal d'une tâche, ou chaîne vide s'il n'existe pas encore."""
    path = logbook.log_path(task_path)
    return fiches.lire(path) if path.exists() else ""


def read_with_log(task_path: Path) -> str:
    """Fiche et journal bout à bout : ce qu'une lecture de traces ou de demandes doit voir."""
    return fiches.lire(task_path) + read_log(task_path)


def trace_lines(task_path: Path) -> list[str]:
    """Traces de la fiche et du journal, par date : une tâche d'avant le journal en garde dans son corps."""
    lines = [x for text in (fiches.lire(task_path), read_log(task_path)) for x in logbook.section_lines(text, "Traces")]
    return sorted(lines, key=lambda x: x[:18])  # « - AAAA-MM-JJ HH:MM » ; tri stable


def record(task_path: Path, vault_root: Path, section: str, line: str, title: str) -> None:
    """Ajoute une ligne au journal (créé au premier écrit) et pose la clé `journal:` de la fiche."""
    path = logbook.log_path(task_path)
    rel = path.relative_to(vault_root).with_suffix("").as_posix()
    log_text = read_log(task_path) or logbook.new_log(title, task_path.stem, datetime.date.today())
    path.parent.mkdir(parents=True, exist_ok=True)
    fiches.ecrire_atomique(path, logbook.add_log_line(log_text, section, line))
    text = fiches.modifier_cles(fiches.lire(task_path), {logbook.KEY: logbook.wikilink(rel)})
    niveaux.write_task(task_path, text)
